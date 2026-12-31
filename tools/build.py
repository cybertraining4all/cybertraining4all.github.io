#!/usr/bin/env python3
"""Builds the site: reads content/ and writes plain static HTML into the repo.

    pip install -r tools/requirements.txt
    python tools/build.py           build once
    python tools/build.py --serve   build, then preview at http://localhost:8000

GitHub runs this for you after every push (see .github/workflows/build.yml).
"""
import datetime as dt
import hashlib
import html
import json
import re
import sys
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote

import markdown
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
MANIFEST = ROOT / "tools" / ".generated.json"
esc = lambda s: html.escape(str(s), quote=True)
written = {}      # path -> text of every generated file
pages = []        # url, title, description, lastmod, for the sitemap
search = []       # search index


def fail(msg):
    sys.exit(f"\nBUILD STOPPED: {msg}\n")


def load_yaml(name):
    path = CONTENT / name
    try:
        return yaml.safe_load(path.read_text("utf-8")) or {}
    except yaml.YAMLError as e:
        fail(f"content/{name} has a formatting problem.\n{e}\n"
             "Tip: if a value contains a colon followed by a space, put the value in quotes.")


SITE = load_yaml("site.yml")
SITE["url"] = SITE["url"].rstrip("/")
NAV_LABELS = {}
for item in SITE["menu"]:
    NAV_LABELS[item["link"]] = item["label"]


# ---------------------------------------------------------------- helpers
def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def strip_tags(s):
    s = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def as_list(v):
    if isinstance(v, list):
        return [str(x).strip() for x in v]
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


def read_md(path):
    """Front matter is simple 'key: value' lines, so colons in titles are fine."""
    text = path.read_text("utf-8-sig").replace("\r\n", "\n")
    m = re.match(r"---\n([\s\S]*?)\n---\n?([\s\S]*)", text)
    where = path.relative_to(ROOT)
    if not m:
        fail(f"{where} must start with a block between two --- lines. Copy one from content/posts/_template.md.")
    meta = {}
    for line in m[1].split("\n"):
        if ":" in line and not line.lstrip().startswith("#"):
            k, v = line.split(":", 1)
            v = v.strip()
            if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            meta[k.strip()] = v
    if not meta.get("title"):
        fail(f"{where} needs a title.")
    return meta, m[2]


def render_md(text):
    out = markdown.markdown(text, extensions=["extra", "sane_lists", "toc"],
                            extension_configs={"toc": {"slugify": lambda v, s: slugify(v)}})
    out = re.sub(r"<table>", '<div class="table-wrap"><table>', out).replace("</table>", "</table></div>")

    # Give list items and table rows that start with a link their own address, so search can point at them.
    seen = set()

    def tag(m):
        s = base = "r-" + slugify(strip_tags(m[3]))
        n = 2
        while s in seen:
            s, n = f"{base}-{n}", n + 1
        seen.add(s)
        return f'<{m[1]} id="{s}">{m[2]}'
    out = re.sub(r"<(li)>((?:\s*<p>)?\s*<a [^>]*>(.*?)</a>)", tag, out)
    out = re.sub(r"<(tr)>(\s*<td[^>]*>\s*<a [^>]*>(.*?)</a>)", tag, out)
    return out


def date_long(d):
    return f"{d:%B} {d.day}, {d.year}"


def image_size(rel):
    from PIL import Image
    with Image.open(ROOT / rel) as im:
        return im.size


# ---------------------------------------------------------------- social cards
CARD_VERSION = "1"
card_cache_path = ROOT / "assets" / "social" / ".cache.json"
card_cache = json.loads(card_cache_path.read_text()) if card_cache_path.exists() else {}
card_used = {}


def social_card(name, title, label, shot=None):
    """Draws the 1200x630 preview image. Redrawn only when its text or screenshot changes."""
    out = ROOT / "assets" / "social" / f"{name}.jpg"
    key = CARD_VERSION + title + label
    if shot:
        key += hashlib.md5((ROOT / shot).read_bytes()).hexdigest()
    key = hashlib.md5(key.encode()).hexdigest()
    card_used[name] = key
    url = f"/assets/social/{name}.jpg"
    if card_cache.get(name) == key and out.exists():
        return url
    from PIL import Image, ImageDraw, ImageFont
    fonts = ROOT / "tools" / "fonts"
    W, H, P = 1200, 630, 72
    im = Image.new("RGB", (W, H), "#101C40")
    d = ImageDraw.Draw(im)
    text_w = W - 2 * P
    if shot:
        with Image.open(ROOT / shot) as s:
            s = s.convert("RGB")
            h = H - 150
            s = s.resize((int(s.width * h / s.height), h), Image.LANCZOS)
            im.paste(s, (690, 75))
            d.rectangle([688, 73, W, 75 + h + 1], outline="#4A5D9C", width=2)
        text_w = 690 - P - 44
    for size in range(76, 33, -2):
        f = ImageFont.truetype(str(fonts / "bitter-bold.ttf"), size)
        lines, line = [], ""
        for w in title.split():
            t = (line + " " + w).strip()
            if d.textlength(t, font=f) <= text_w or not line:
                line = t
            else:
                lines.append(line)
                line = w
        lines.append(line)
        if len(lines) * size * 1.2 <= 330 and max(d.textlength(x, font=f) for x in lines) <= text_w:
            break
    lf = ImageFont.truetype(str(fonts / "source-sans-medium.ttf"), 30)
    lw = d.textlength(label, font=lf)
    d.rectangle([P, P, P + lw + 28, P + 48], fill="#FFD23F")
    d.text((P + 14, P + 24), label, font=lf, fill="#101C40", anchor="lm")
    y = P + 48 + 44
    for x in lines:
        d.text((P, y), x, font=f, fill="#F2F5FF")
        y += int(size * 1.2)
    bf = ImageFont.truetype(str(fonts / "bitter-bold.ttf"), 32)
    x, by = P, H - P - 22
    for part, tile in (("Cyber Training", 0), ("4", 1), ("All", 0)):
        pw = d.textlength(part, font=bf)
        if tile:
            d.rectangle([x, by - 24, x + pw + 20, by + 22], fill="#FFD23F")
            d.text((x + 10, by), part, font=bf, fill="#101C40", anchor="lm")
            x += pw + 20 + 10
        else:
            d.text((x, by), part, font=bf, fill="#F2F5FF", anchor="lm")
            x += pw + 10
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=88, optimize=True)
    return url


# ---------------------------------------------------------------- page shell
def relativize(doc, url):
    """Turns /site/paths into relative ones so the site works from any folder or address."""
    up = "../" * (url.count("/") - 1) or "./"
    return re.sub(r'((?:href|src|action|data-root)=")/(?!/)', lambda m: m[1] + up, doc).replace('="./"', '="./"')


def json_ld(*objs):
    data = json.dumps({"@context": "https://schema.org", "@graph": list(objs)}, ensure_ascii=False)
    return '<script type="application/ld+json">' + data.replace("</", "<\\/") + "</script>"


PUBLISHER = {"@type": "Organization", "@id": SITE["url"] + "/#org", "name": SITE["name"], "url": SITE["url"] + "/",
             "logo": SITE["url"] + "/assets/icon-512.png"}
AUTHOR = {"@type": "Person", "name": SITE["author"], "url": SITE["url"] + "/about/"}


def crumbs_ld(trail):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE["url"] + u} for i, (n, u) in enumerate(trail)]}


def crumbs_html(trail):
    if len(trail) < 3:
        return ""
    links = "".join(f'<li><a href="{esc(u)}">{esc(n)}</a></li>' for n, u in trail[1:-1])
    return f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{links}</ol></nav>'


LOGO = 'Cyber Training <b>4</b> All'
SEARCH_ICON = '<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="m13 13 5 5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'


def menu_html(url):
    out = []
    for m in SITE["menu"]:
        here = url.startswith(m["link"])
        cur = ' aria-current="page"' if url == m["link"] else (' class="here"' if here else "")
        kids = m.get("children")
        if not kids:
            out.append(f'<li><a href="{m["link"]}"{cur}>{esc(m["label"])}</a></li>')
            continue
        sid = "menu-" + slugify(m["label"])
        sub = "".join('<li><a href="{}"{}>{}</a></li>'.format(
            k["link"], ' aria-current="page"' if url == k["link"] else "", esc(k["label"])) for k in kids)
        out.append(f'<li class="has-sub"><a href="{m["link"]}"{cur}>{esc(m["label"])}</a>'
                   f'<button type="button" class="sub-toggle" aria-expanded="false" aria-controls="{sid}" aria-label="Show {esc(m["label"])} pages">'
                   f'<svg viewBox="0 0 12 8" width="12" height="8" aria-hidden="true"><path d="m1 1 5 5 5-5" fill="none" stroke="currentColor" stroke-width="2"/></svg></button>'
                   f'<ul id="{sid}">{sub}</ul></li>')
    return "".join(out)


def head(url, title, description, image, ld="", kind="website", noindex=False, extra=""):
    full = title if SITE["name"] in title or len(title) > 50 else f"{title} | {SITE['name']}"
    canon = SITE["url"] + url
    img = SITE["url"] + image
    ga = SITE.get("google_analytics")
    host = SITE["url"].split("//")[1]
    analytics = "" if not ga else f"""<script>
if(location.hostname==="{host}"){{var s=document.createElement("script");s.async=true;s.src="https://www.googletagmanager.com/gtag/js?id={ga}";document.head.appendChild(s);window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}gtag("js",new Date());gtag("config","{ga}")}}
</script>"""
    robots = '<meta name="robots" content="noindex,follow">' if noindex else f'<link rel="canonical" href="{canon}">'
    return f"""<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full)}</title>
<meta name="description" content="{esc(description)}">
{robots}
<meta property="og:site_name" content="{esc(SITE['name'])}">
<meta property="og:type" content="{kind}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{canon}">
<meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(title)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(description)}">
<meta name="twitter:image" content="{img}">
{extra}<meta name="theme-color" content="#101C40">
<meta name="color-scheme" content="dark">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/favicon.ico" sizes="32x32">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="{esc(SITE['name'])} posts" href="/feed.xml">
<link rel="preload" href="/assets/fonts/bitter.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/css/site.css?v={CSS_V}">
{ld}
{analytics}"""


def ver(rel):
    return hashlib.md5((ROOT / rel).read_bytes()).hexdigest()[:8]


CSS_V, JS_V = ver("assets/css/site.css"), ver("assets/js/site.js")


def shell(url, title, description, main, image, ld="", kind="website", noindex=False, extra=""):
    foot_cols = "".join(
        f'<div><h2><a href="{m["link"]}">{esc(m["label"])}</a></h2><ul>' +
        "".join(f'<li><a href="{k["link"]}">{esc(k["label"])}</a></li>' for k in m["children"]) + "</ul></div>"
        for m in SITE["menu"] if m.get("children"))
    return f"""<!DOCTYPE html>
<html lang="en" data-root="/">
<head>
{head(url, title, description, image, ld, kind, noindex, extra)}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top">
<div class="wrap top-in">
<a class="logo" href="/">{LOGO}</a>
<button type="button" class="menu-btn" aria-expanded="false" aria-controls="menu">Menu</button>
<nav id="menu" aria-label="Main"><ul>{menu_html(url)}</ul></nav>
<a class="search-btn" href="/search/">{SEARCH_ICON}<span>Search</span></a>
</div>
</header>
<main id="main">
{main}
</main>
<footer class="foot">
<div class="wrap foot-in">
<div class="foot-about"><a class="logo" href="/">{LOGO}</a><p>{esc(SITE['mission'])}</p>
<p><a href="mailto:{SITE['email']}">{SITE['email']}</a></p><p><a href="/feed.xml">RSS feed</a></p></div>
{foot_cols}
</div>
</footer>
<script src="/assets/js/site.js?v={JS_V}" defer></script>
</body>
</html>
"""


def emit(url, doc, title=None, description="", lastmod=None, sitemap=True):
    path = url.lstrip("/")
    if path.endswith("/") or not path:
        path += "index.html"
    if path in written:
        fail(f"Two pages want the same address: {url}. Rename one of them.")
    written[path] = doc if url == "/404.html" else relativize(doc, url)
    if title and sitemap:
        pages.append({"url": url, "lastmod": lastmod})


def redirect(old, new):
    path = old.lstrip("/") + ("index.html" if old.endswith("/") else "")
    target = new if new.startswith("http") else SITE["url"] + new
    up = "../" * path.count("/") or "./"
    rel = new if new.startswith("http") else up + new.lstrip("/")
    written[path] = (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>This page has moved</title>'
                     f'<link rel="canonical" href="{target}"><meta name="robots" content="noindex">'
                     f'<meta http-equiv="refresh" content="0; url={rel}"></head>'
                     f'<body><p>This page has moved. <a href="{rel}">Go to the new page</a>.</p></body></html>\n')


def index_page(url, title, description, kind, body_html="", extra=""):
    """Adds a page, its linked resources, and its section text to the search index."""
    first = re.split(r"<h2", body_html, maxsplit=1)[0]
    search.append({"t": title, "u": url, "k": kind, "d": description, "x": (extra + " " + strip_tags(first)).strip()[:1200]})
    for m in re.finditer(r'<h2 id="([^"]+)">(.*?)</h2>([\s\S]*?)(?=<h2|$)', body_html):
        txt = strip_tags(m[3])
        search.append({"t": strip_tags(m[2]), "u": f"{url}#{m[1]}", "k": kind, "d": f"In {title}", "x": txt[:1500], "s": 1})
    for m in re.finditer(r'<(li|tr) id="(r-[^"]+)">([\s\S]*?)</\1>', body_html):
        name = strip_tags(re.search(r"<a [^>]*>(.*?)</a>", m[3])[1])
        rest = strip_tags(m[3])[len(name):].lstrip(": ").strip()
        search.append({"t": name, "u": f"{url}#{m[2]}", "k": "Resource", "d": rest[:180] or f"In {title}", "x": title})


# ---------------------------------------------------------------- components
PHISH = """<section class="phish" aria-label="Phishing practice">
<p class="phish-ask" id="phish-ask">This email has four warning signs. Select the parts that look wrong.</p>
<div class="mail">
<div class="mail-row"><span>From</span><button type="button" data-tell="sender">IT Service Desk &lt;helpdesk@northfie1d-support.example&gt;</button></div>
<div class="mail-row"><span>To</span><button type="button" data-ok="Your address is correct. Attackers often have it from an old breach.">you@northfield.example</button></div>
<div class="mail-row"><span>Subject</span><button type="button" data-ok="Subjects can be alarming and still be real. Look for proof elsewhere.">Your mailbox is full</button></div>
<div class="mail-body">
<p><button type="button" data-ok="A vague greeting is a weak clue. Many real messages have one, and many fake ones use your name.">Hello,</button></p>
<p><button type="button" data-tell="rush">Your mailbox will be permanently deleted at 5:00 PM today</button> unless you confirm your account.</p>
<p><button type="button" class="mail-link" data-tell="link">https://mail.northfield.example/confirm</button></p>
<p><button type="button" class="mail-file" data-tell="file">Mailbox_Form.pdf.html</button></p>
</div>
<p class="mail-status">Link opens: northfield.mail-confirm.example/login</p>
</div>
<div class="phish-out" role="status" aria-live="polite">
<p class="phish-count">0 of 4 found</p><p class="phish-note"></p></div>
<ul class="phish-key">
<li data-key="sender"><strong>The sender.</strong> The address spells Northfield with the number 1 in place of the letter l.</li>
<li data-key="rush"><strong>The deadline.</strong> Threats and short deadlines are there to stop you from checking.</li>
<li data-key="link"><strong>The link.</strong> The text shows one address, but the link opens another. Compare it with the line at the bottom of the email.</li>
<li data-key="file"><strong>The attachment.</strong> It says PDF but ends in .html, so it opens a web page, often a fake sign-in form.</li>
</ul>
<p class="phish-done" hidden>You found all four. <a href="/employees/phishing/">See what to do when you get one of these</a></p>
<button type="button" class="phish-reveal textbtn" hidden>Show me the answers</button>
</section>"""


def lab_thumb(lab, eager=False):
    if lab["image"]:
        w, h = image_size(lab["image"].lstrip("/"))
        return (f'<img src="{lab["image"]}" alt="Screenshot of the {esc(lab["title"])}" width="{w}" height="{h}"'
                + ("" if eager else ' loading="lazy"') + ">")
    return f'<div class="no-shot" aria-hidden="true">{esc(lab["title"])}</div>'


def lab_card(lab, big=False, level="h3"):
    return f"""<article class="lab{' lab-big' if big else ''}" data-topic="{esc(lab['topic'])}">
<a class="shot" href="{lab['url']}" tabindex="-1" aria-hidden="true">{lab_thumb(lab)}</a>
<div class="lab-text"><{level}><a href="{lab['url']}">{esc(lab['title'])}</a></{level}>
<p>{esc(lab['summary'])}</p>
<ul class="facts"><li>{esc(lab['topic'])}</li>{f"<li>{esc(lab['level'])}</li>" if lab['level'] else ""}{f"<li>{esc(lab['size'])}</li>" if lab['size'] else ""}</ul>
<a class="button" href="{lab['url']}play/" aria-label="Start the {esc(lab['title'])}">Start lab</a></div>
</article>"""


def post_item(p, level="h3"):
    tags = "".join(f"<li>{esc(t)}</li>" for t in p["tags"])
    return f"""<article class="post" data-tags="{esc('|'.join(p['tags']))}">
<time datetime="{p['date']}">{date_long(p['date'])}</time>
<div><{level}><a href="{p['url']}">{esc(p['title'])}</a></{level}><p>{esc(p['description'])}</p>{f'<ul class="facts">{tags}</ul>' if tags else ''}</div>
</article>"""


def filters(label, values, attr):
    btns = "".join(f'<button type="button" aria-pressed="false" data-value="{esc(v)}">{esc(v)}</button>' for v in values)
    return f'<div class="filters" role="group" aria-label="{label}" data-filter="{attr}" hidden><button type="button" aria-pressed="true" data-value="">All</button>{btns}</div>'


def cheat_sheets():
    folders = [ROOT / "students" / "Cheat_Sheets", ROOT / "students" / "Training_Materials"]
    files = {p.name: p for f in folders if f.exists() for p in f.iterdir() if p.suffix.lower() == ".pdf"}
    groups = {}
    for g, items in load_yaml("cheat-sheets.yml").items():
        for name, title in (items or {}).items():
            if name in files:
                groups.setdefault(g, []).append((title, files.pop(name)))
            else:
                print(f"  note: content/cheat-sheets.yml lists {name}, which is not in the folder. Skipped.")
    for name, p in sorted(files.items()):
        groups.setdefault("More", []).append((re.sub(r"[_\s]+", " ", p.stem), p))
    out = ""
    for g, items in groups.items():
        lis = ""
        for title, p in items:
            url = "/" + quote(str(p.relative_to(ROOT).as_posix()))
            mb = p.stat().st_size / 1e6
            size = f"{mb:.1f} MB" if mb >= 1 else f"{max(1, round(mb * 1000))} KB"
            lis += f'<li><a href="{url}">{esc(title)}</a> <span class="size">PDF, {size}</span></li>'
            search.append({"t": title, "u": url, "k": "Cheat sheet", "d": f"PDF, {size}", "x": f"{g} {p.stem}"})
        out += f'<h2 id="{slugify(g)}">{esc(g)}</h2><ul class="sheets">{lis}</ul>'
    return out


# ---------------------------------------------------------------- load labs
def load_labs():
    labs, folder = [], CONTENT / "labs"
    entries = load_yaml("labs.yml") or []
    listed = {e.get("file") for e in entries}
    for p in sorted(folder.glob("*.html")):
        if p.name not in listed:
            t = p.read_text("utf-8", "ignore")
            title = re.search(r"<title>(.*?)</title>", t, re.S | re.I)
            desc = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', t, re.I)
            title = html.unescape(title[1].strip()) if title else p.stem.replace("-", " ").title()
            print(f"  note: {p.name} is not in content/labs.yml. Listed as \"{title}\"; add an entry to describe it.")
            entries.append({"file": p.name, "title": title,
                            "summary": html.unescape(desc[1]) if desc else f"{title}. Runs in your browser with nothing to install."})
    for i, e in enumerate(entries, 1):
        for need in ("file", "title", "summary"):
            if not e.get(need):
                fail(f"Lab number {i} in content/labs.yml is missing '{need}'.")
        if not (folder / e["file"]).exists():
            fail(f"content/labs.yml lists {e['file']}, but that file is not in content/labs/.")
        slug = e.get("slug") or slugify(Path(e["file"]).stem)
        img = e.get("image")
        if img and not (ROOT / "assets" / "labs" / img).exists():
            fail(f"The lab '{e['title']}' uses the image {img}, but it is not in assets/labs/.")
        labs.append({"title": e["title"], "summary": e["summary"], "slug": slug, "url": f"/labs/{slug}/",
                     "src": "/content/labs/" + quote(e["file"]), "topic": e.get("topic") or "Other", "level": e.get("level") or "",
                     "size": e.get("size") or "", "image": f"/assets/labs/{img}" if img else "",
                     "learn": e.get("learn") or [], "tags": as_list(e.get("tags"))})
    return labs


def load_posts():
    posts = []
    for p in sorted((CONTENT / "posts").glob("*.md"), reverse=True):
        if p.name.startswith("_"):
            continue
        m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)\.md$", p.name)
        if not m:
            fail(f"content/posts/{p.name} needs a name like 2027-01-15-my-post.md.")
        meta, body = read_md(p)
        try:
            date = dt.date.fromisoformat(m[1])
        except ValueError:
            fail(f"content/posts/{p.name}: {m[1]} is not a real date.")
        body = render_md(body)
        desc = meta.get("description")
        if not desc:
            desc = strip_tags((re.search(r"<p>([\s\S]*?)</p>", body) or [0, ""])[1])
            desc = desc if len(desc) < 160 else desc[:157].rsplit(" ", 1)[0] + "..."
        slug = slugify(m[2])
        posts.append({"title": meta["title"], "description": desc, "date": date, "slug": slug, "url": f"/posts/{slug}/",
                      "tags": as_list(meta.get("tags")), "author": meta.get("author") or SITE["author"], "body": body,
                      "old": as_list(meta.get("redirect_from"))})
    return posts


# ---------------------------------------------------------------- build pages
def build_labs(labs):
    topics = list(dict.fromkeys(l["topic"] for l in labs))
    title = "Free hands-on cybersecurity labs"
    desc = f"{len(labs)} free cybersecurity labs that run in your browser: SOC analysis, phishing, Linux, networking, Docker, PowerShell, and more. Nothing to install."
    main = f"""<div class="wrap page-head"><h1>{title}</h1>
<p class="lede">Every lab runs in your browser. There is nothing to install, no account to create, and nothing real to break.</p></div>
<div class="wrap">{filters("Filter labs by topic", topics, "topic")}
<div class="labs">{"".join(lab_card(l, level="h2") for l in labs)}</div></div>"""
    ld = json_ld(crumbs_ld([("Home", "/"), ("Labs", "/labs/")]), {"@type": "ItemList", "name": title, "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": SITE["url"] + l["url"], "name": l["title"]} for i, l in enumerate(labs)]})
    emit("/labs/", shell("/labs/", title, desc, main, social_card("labs", title, "Labs"), ld), title, desc)
    index_page("/labs/", title, desc, "Page")
    for i, l in enumerate(labs):
        img = social_card("lab-" + l["slug"], l["title"], "Hands-on lab", l["image"].lstrip("/") or None)
        trail = [("Home", "/"), ("Labs", "/labs/"), (l["title"], l["url"])]
        learn = "".join(f"<li>{esc(x)}</li>" for x in l["learn"])
        facts = "".join(f"<div><dt>{k}</dt><dd>{esc(v)}</dd></div>" for k, v in
                        (("Topic", l["topic"]), ("Level", l["level"]), ("Length", l["size"]), ("Cost", "Free")) if v)
        rest = labs[i + 1:] + labs[:i]
        others = sorted(rest, key=lambda o: o["topic"] != l["topic"])[:3]   # same topic first
        main = f"""<div class="wrap lab-page"><div class="lab-intro">{crumbs_html(trail)}
<h1>{esc(l['title'])}</h1><p class="lede">{esc(l['summary'])}</p>
<a class="button" href="{l['url']}play/">Start lab</a>
<dl class="lab-facts">{facts}</dl></div>
<a class="shot" href="{l['url']}play/" tabindex="-1" aria-hidden="true">{lab_thumb(l, True)}</a></div>
<div class="wrap lab-more">{f'<section class="prose"><h2>What you will practice</h2><ul>{learn}</ul></section>' if learn else ''}
<section class="prose"><h2>Before you start</h2><ul><li>Everything is simulated inside the page. Nothing you type reaches a real network or system.</li><li>A laptop or desktop with a keyboard works best.</li><li>Use what you learn only on systems you own or have written permission to test.</li></ul></section></div>
<div class="wrap"><h2 class="next-h">Try another lab</h2><ul class="next-labs">{"".join(f'<li><a href="{o["url"]}">{esc(o["title"])}</a><p>{esc(o["topic"])}{", " + esc(o["level"].lower()) if o["level"] else ""}</p></li>' for o in others)}</ul></div>"""
        res = {"@type": "LearningResource", "name": l["title"], "description": l["summary"], "url": SITE["url"] + l["url"],
               "learningResourceType": "Interactive lab", "isAccessibleForFree": True, "inLanguage": "en", "about": l["topic"],
               "image": SITE["url"] + img, "provider": {"@id": PUBLISHER["@id"]}, "author": AUTHOR}
        if l["level"]:
            res["educationalLevel"] = l["level"]
        if l["learn"]:
            res["teaches"] = l["learn"]
        emit(l["url"], shell(l["url"], l["title"], l["summary"], main, img, json_ld(PUBLISHER, res, crumbs_ld(trail))), l["title"])
        index_page(l["url"], l["title"], l["summary"], "Lab", extra=" ".join(l["tags"] + l["learn"] + [l["topic"], l["level"], "lab"]))
        u = l["url"] + "play/"
        emit(u, f"""<!DOCTYPE html>
<html lang="en" data-root="/">
<head>
{head(u, l['title'], l['summary'], img, noindex=True)}
</head>
<body class="play">
<header class="play-bar"><a class="logo" href="/" aria-label="{esc(SITE['name'])} home">{LOGO}</a>
<h1>{esc(l['title'])}</h1><a href="{l['url']}">About this lab</a><a href="/labs/">All labs</a></header>
<iframe id="lab" title="{esc(l['title'])}" src="{l['src']}" allow="clipboard-read; clipboard-write; fullscreen"></iframe>
<script>document.getElementById("lab").addEventListener("load",function(){{this.focus()}})</script>
</body>
</html>
""")


def build_posts(posts):
    title = "Cybersecurity news and posts"
    desc = "Short posts on cybersecurity news, threats, phishing, and encryption, with links to the full story."
    tags = sorted({t for p in posts for t in p["tags"]})
    main = f"""<div class="wrap page-head"><h1>{title}</h1><p class="lede">{desc}</p></div>
<div class="wrap">{filters("Filter posts by tag", tags, "tags")}<div class="posts">{"".join(post_item(p, "h2") for p in posts)}</div></div>"""
    emit("/posts/", shell("/posts/", title, desc, main, social_card("posts", title, "Posts"),
         json_ld(crumbs_ld([("Home", "/"), ("Posts", "/posts/")]))), title, lastmod=posts[0]["date"] if posts else None)
    index_page("/posts/", title, desc, "Page")
    for i, p in enumerate(posts):
        img = social_card("post-" + p["slug"], p["title"], date_long(p["date"]))
        trail = [("Home", "/"), ("Posts", "/posts/"), (p["title"], p["url"])]
        newer = posts[i - 1] if i else None
        older = posts[i + 1] if i + 1 < len(posts) else None
        nav = "".join(f'<li><span>{k}</span> <a href="{o["url"]}">{esc(o["title"])}</a></li>' for k, o in (("Newer", newer), ("Older", older)) if o)
        tl = "".join(f'<li><a href="/posts/?tags={quote(t)}">{esc(t)}</a></li>' for t in p["tags"])
        main = f"""<article class="wrap page">{crumbs_html(trail)}<h1>{esc(p['title'])}</h1>
<p class="byline">By {esc(p['author'])}, <time datetime="{p['date']}">{date_long(p['date'])}</time></p>
<div class="prose">{p['body']}</div>{f'<ul class="facts">{tl}</ul>' if tl else ''}
{f'<ul class="post-nav">{nav}</ul>' if nav else ''}</article>"""
        ld = json_ld(PUBLISHER, {"@type": "BlogPosting", "headline": p["title"], "description": p["description"], "datePublished": str(p["date"]),
                     "author": {"@type": "Person", "name": p["author"], "url": SITE["url"] + "/about/"}, "publisher": {"@id": PUBLISHER["@id"]},
                     "image": SITE["url"] + img, "mainEntityOfPage": SITE["url"] + p["url"], "keywords": ", ".join(p["tags"])}, crumbs_ld(trail))
        extra = f'<meta property="article:published_time" content="{p["date"]}">\n' + "".join(f'<meta property="article:tag" content="{esc(t)}">\n' for t in p["tags"])
        emit(p["url"], shell(p["url"], p["title"], p["description"], main, img, ld, "article", extra=extra), p["title"], lastmod=p["date"])
        index_page(p["url"], p["title"], p["description"], "Post", p["body"], " ".join(p["tags"]))
        for o in p["old"]:
            redirect(o, p["url"])


def load_pages():
    out = []
    base = CONTENT / "pages"
    for path in sorted(base.rglob("*.md")):
        if path.name.startswith("_"):
            continue
        meta, body = read_md(path)
        rel = path.relative_to(base).with_suffix("").as_posix()
        url = "/" + (rel[:-5] if rel.endswith("index") else rel + "/")
        if not meta.get("description"):
            fail(f"content/pages/{rel}.md needs a description.")
        out.append({"url": url, "meta": meta, "body": body, "title": meta["title"], "menu": meta.get("menu_title") or meta["title"],
                    "description": meta["description"], "order": float(meta.get("order") or 99)})
    return out


def build_pages(all_pages):
    names = {p["url"]: p["menu"] for p in all_pages}
    for p in all_pages:
        body = render_md(p["body"])
        if "{{children}}" in body:
            kids = sorted((c for c in all_pages if c["url"] != p["url"] and c["url"].startswith(p["url"])), key=lambda c: (c["order"], c["menu"]))
            cards = "".join(f'<li><h2><a href="{c["url"]}">{esc(c["menu"])}</a></h2><p>{esc(c["description"])}</p></li>' for c in kids)
            body = body.replace("<p>{{children}}</p>", f'<ul class="children">{cards}</ul>')
        if "{{cheat-sheets}}" in body:
            body = body.replace("<p>{{cheat-sheets}}</p>", cheat_sheets())
        body = body.replace("<p>{{phish-demo}}</p>", PHISH)
        parts = [x for x in p["url"].split("/") if x]
        trail = [("Home", "/")]
        for n in range(1, len(parts) + 1):
            u = "/" + "/".join(parts[:n]) + "/"
            trail.append((names.get(u, parts[n - 1]), u))
        table = ' data-filter-table' if p["meta"].get("filter_table") else ""
        main = f"""<article class="wrap page">{crumbs_html(trail)}<h1>{esc(p['title'])}</h1><div class="prose"{table}>{body}</div></article>"""
        img = social_card("page-" + "-".join(parts), p["title"], NAV_LABELS.get(f"/{parts[0]}/", "Guide"))
        node = {"@type": "WebPage", "name": p["title"], "description": p["description"], "url": SITE["url"] + p["url"], "publisher": {"@id": PUBLISHER["@id"]}}
        if p["url"] == "/about/":
            node = {"@type": "ProfilePage", "url": SITE["url"] + "/about/", "mainEntity": {**AUTHOR, "email": SITE["email"],
                    "jobTitle": "Cyber Security Engineering Manager", "image": SITE["url"] + "/assets/author.jpg"}}
        emit(p["url"], shell(p["url"], p["title"], p["description"], main, img, json_ld(PUBLISHER, node, crumbs_ld(trail))), p["title"])
        clean = re.sub(r'<section class="phish"[\s\S]*?</section>|<ul class="(?:children|sheets)">[\s\S]*?</ul>', "", body)
        if "{{cheat-sheets}}" in p["body"]:
            clean = ""
        index_page(p["url"], p["title"], p["description"], "Page", clean)


def build_home(labs, posts, all_pages):
    by = {p["url"]: p for p in all_pages}
    tracks = ""
    intro = {"/students/": ("Students", "Build technical skills and a career in security."),
             "/employees/": ("Employees", "Recognize an attack and know who to tell."),
             "/executive/": ("Leadership", "Set direction, fund the right things, and ask better questions.")}
    for m in SITE["menu"]:
        if not m.get("children"):
            continue
        name, blurb = intro.get(m["link"], (m["label"], by.get(m["link"], {}).get("description", "")))
        tracks += (f'<section><h3><a href="{m["link"]}">{esc(name)}</a></h3><p>{esc(blurb)}</p><ul>'
                   + "".join(f'<li><a href="{k["link"]}">{esc(k["label"])}</a></li>' for k in m["children"]) + "</ul></section>")
    rows = "".join(f'<li><a class="shot" href="{l["url"]}" tabindex="-1" aria-hidden="true">{lab_thumb(l)}</a><div><h3><a href="{l["url"]}">{esc(l["title"])}</a></h3>'
                   f'<p>{esc(", ".join(x for x in (l["topic"], l["level"].lower(), l["size"].lower()) if x))}</p></div></li>' for l in labs[1:5])
    main = f"""<div class="wrap hero"><div class="hero-text"><h1>Learn to spot an attack before it works</h1>
<p class="lede">Free cybersecurity training for students, employees, and leadership. Start with the email on this page, then move on to hands-on labs.</p>
<div class="actions"><a class="button" href="/labs/">Browse the labs</a><a class="button quiet" href="#tracks">Find your track</a></div></div>
{PHISH}</div>
<section class="band"><div class="wrap"><div class="sec-head"><h2>Hosted labs</h2><p>Real commands and real mistakes, on systems that exist only in your browser.</p></div>
<div class="home-labs">{lab_card(labs[0], True) if labs else ''}<ul class="lab-rows">{rows}</ul></div>
<p class="more"><a href="/labs/">See all {len(labs)} labs</a></p></div></section>
<section class="wrap tracks-sec" id="tracks"><div class="sec-head"><h2>Find your track</h2></div><div class="tracks">{tracks}</div></section>
<section class="wrap home-posts"><div class="sec-head"><h2>Latest posts</h2></div><div class="posts">{"".join(post_item(p) for p in posts[:4])}</div>
<p class="more"><a href="/posts/">See all posts</a></p></section>"""
    title = f"{SITE['name']}: free cybersecurity training and labs"
    ld = json_ld(PUBLISHER, {"@type": "WebSite", "name": SITE["name"], "url": SITE["url"] + "/", "description": SITE["description"],
                 "publisher": {"@id": PUBLISHER["@id"]}, "potentialAction": {"@type": "SearchAction",
                 "target": {"@type": "EntryPoint", "urlTemplate": SITE["url"] + "/search/?q={search_term_string}"}, "query-input": "required name=search_term_string"}})
    img = social_card("home", SITE["tagline"], "Labs, guides, and cheat sheets")
    emit("/", shell("/", title, SITE["description"], main, img, ld), title, lastmod=posts[0]["date"] if posts else None)


def build_utility(posts):
    main = f"""<div class="wrap page"><h1>Search</h1>
<form class="search-form" action="/search/" role="search"><label for="q">Search labs, guides, tools, cheat sheets, and posts</label>
<input id="q" name="q" type="search" autocomplete="off" autofocus></form>
<div id="search-page-results" class="results" aria-live="polite"></div>
<noscript><p>Search needs JavaScript. You can also use the menu to browse <a href="/labs/">labs</a>, <a href="/students/">student resources</a>, or <a href="/posts/">posts</a>.</p></noscript></div>"""
    img = "/assets/social/home.jpg"
    emit("/search/", shell("/search/", "Search", "Search Cyber Training 4 All.", main, img, noindex=True))
    main = """<div class="wrap page"><h1>We can't find that page</h1><p class="lede">It may have moved, or the address may have a typo. Checking the address was a good instinct either way.</p>
<div class="actions"><a class="button" href="/">Go to the home page</a><a class="button quiet" href="/labs/">Browse the labs</a><a class="button quiet" href="/search/">Search the site</a></div></div>"""
    emit("/404.html", shell("/404.html", "Page not found", "This page does not exist.", main, img, noindex=True))

    written["search-index.js"] = "window.SEARCH_INDEX=" + json.dumps(search, ensure_ascii=False, separators=(",", ":")) + ";\n"
    urls = "".join(f"<url><loc>{esc(SITE['url'] + p['url'])}</loc>{'<lastmod>%s</lastmod>' % p['lastmod'] if p['lastmod'] else ''}</url>\n" for p in pages)
    written["sitemap.xml"] = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'
    written["robots.txt"] = f"User-agent: *\nDisallow: /content/\nDisallow: /tools/\n\nSitemap: {SITE['url']}/sitemap.xml\n"
    items = ""
    for p in posts[:20]:
        when = format_datetime(dt.datetime(p["date"].year, p["date"].month, p["date"].day, 12, tzinfo=dt.timezone.utc))
        items += (f"<item><title>{esc(p['title'])}</title><link>{SITE['url'] + p['url']}</link><guid>{SITE['url'] + p['url']}</guid>"
                  f"<pubDate>{when}</pubDate><description>{esc(p['description'])}</description></item>\n")
    written["feed.xml"] = (f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{esc(SITE["name"])}</title>'
                           f'<link>{SITE["url"]}/</link><description>{esc(SITE["description"])}</description><language>en-us</language>'
                           f'<atom:link href="{SITE["url"]}/feed.xml" rel="self" type="application/rss+xml"/>\n{items}</channel></rss>\n')


def main():
    labs, posts, all_pages = load_labs(), load_posts(), load_pages()
    build_labs(labs)
    build_pages(all_pages)
    build_posts(posts)
    build_home(labs, posts, all_pages)
    # Labs used to live at /students/<file>.html
    for l in labs:
        old = "students/" + l["src"].rsplit("/", 1)[1]
        if old.split("/")[1] in LEGACY_LABS:
            redirect("/" + old, l["url"])
    for old, new in (SITE.get("redirects") or {}).items():
        redirect(old, new)
    build_utility(posts)

    before = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else []
    for rel in before:                      # remove pages whose source is gone
        p = ROOT / rel
        if rel not in written and p.is_file():
            p.unlink()
            for d in p.parents:
                if d == ROOT or any(d.iterdir()):
                    break
                d.rmdir()
    for rel, text in written.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8", newline="\n")
    MANIFEST.write_text(json.dumps(sorted(written), indent=0) + "\n")
    for name in set(card_cache) - set(card_used):
        (ROOT / "assets" / "social" / f"{name}.jpg").unlink(missing_ok=True)
    card_cache_path.write_text(json.dumps(card_used, indent=0, sort_keys=True) + "\n")
    print(f"Built {len(pages)} pages, {len(labs)} labs, {len(posts)} posts, {len(search)} search entries.")


LEGACY_LABS = {"assembly-lab.html", "cisco-advanced-simulator.html", "cisco-simulator.html", "linux-networking-lab.html",
               "nmap-lab.html", "shell-simulator.html", "sqli-lab.html"}

if __name__ == "__main__":
    main()
    if "--serve" in sys.argv:
        import functools
        import http.server
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
        print("Preview: http://localhost:8000  (Ctrl+C to stop)")
        http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler).serve_forever()
