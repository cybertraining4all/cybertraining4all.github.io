(function () {
  "use strict";
  var doc = document, html = doc.documentElement;
  html.classList.add("js");
  var root = html.getAttribute("data-root") || "/";
  var $ = function (s, c) { return (c || doc).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || doc).querySelectorAll(s)); };
  function el(tag, props, kids) {
    var n = Object.assign(doc.createElement(tag), props || {});
    (kids || []).forEach(function (k) { n.append(k); });
    return n;
  }

  /* ---------- menu ---------- */
  var menuBtn = $(".menu-btn"), menu = $("#menu");
  menuBtn.addEventListener("click", function () {
    menuBtn.setAttribute("aria-expanded", menu.classList.toggle("open"));
  });
  function closeSubs(except) {
    $$(".has-sub.open").forEach(function (li) {
      if (li === except) return;
      li.classList.remove("open");
      $(".sub-toggle", li).setAttribute("aria-expanded", "false");
    });
  }
  $$(".sub-toggle").forEach(function (b) {
    b.addEventListener("click", function () {
      var li = b.parentNode;
      closeSubs(li);
      b.setAttribute("aria-expanded", li.classList.toggle("open"));
    });
  });
  doc.addEventListener("click", function (e) { if (!e.target.closest(".has-sub")) closeSubs(); });
  doc.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    var open = $(".has-sub.open");
    if (open) { closeSubs(); $(".sub-toggle", open).focus(); }
  });

  /* ---------- filters on the labs and posts pages ---------- */
  $$(".filters[data-filter]").forEach(function (box) {
    var key = box.dataset.filter, items = $$("[data-" + key + "]");
    function apply(v) {
      var known = $$("button", box).some(function (b) { return b.dataset.value === v; });
      if (!known) v = "";
      $$("button", box).forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.value === v); });
      items.forEach(function (i) { i.hidden = v && i.dataset[key].split("|").indexOf(v) < 0; });
    }
    box.hidden = false;
    box.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      apply(b.dataset.value);
      try { history.replaceState(null, "", b.dataset.value ? "?" + key + "=" + encodeURIComponent(b.dataset.value) : location.pathname); } catch (x) {}
    });
    apply(new URLSearchParams(location.search).get(key) || "");
  });

  /* ---------- filterable tables (filter_table: yes) ---------- */
  $$("[data-filter-table]").forEach(function (box) {
    var table = $("table", box);
    if (!table) return;
    var rows = $$("tbody tr", table), last = function (r) { return r.lastElementChild.textContent.trim(); };
    var cats = rows.map(last).filter(function (v, i, a) { return a.indexOf(v) === i; }), cat = "";
    var input = el("input", { type: "search", placeholder: "Filter this table" });
    input.setAttribute("aria-label", "Filter this table");
    var chips = el("div", { className: "filters" });
    chips.setAttribute("role", "group");
    chips.setAttribute("aria-label", "Filter by category");
    var none = el("p", { textContent: "No tools match. Clear the filter to see them all.", hidden: true });
    [""].concat(cats).forEach(function (c) {
      var b = el("button", { type: "button", textContent: c || "All" });
      b.setAttribute("aria-pressed", !c);
      b.onclick = function () {
        cat = c;
        $$("button", chips).forEach(function (x) { x.setAttribute("aria-pressed", x === b); });
        run();
      };
      chips.append(b);
    });
    function run() {
      var q = input.value.toLowerCase(), n = 0;
      rows.forEach(function (r) {
        r.hidden = (cat && last(r) !== cat) || r.textContent.toLowerCase().indexOf(q) < 0;
        if (!r.hidden) n++;
      });
      none.hidden = n > 0;
    }
    input.addEventListener("input", run);
    table.parentNode.before(el("div", { className: "table-tools" }, [chips, input]));
    table.parentNode.after(none);
  });

  /* ---------- copy buttons on code ---------- */
  $$(".prose pre").forEach(function (pre) {
    if (!navigator.clipboard) return;
    var code = pre.textContent, b = el("button", { type: "button", className: "copy", textContent: "Copy" });
    b.onclick = function () {
      navigator.clipboard.writeText(code).then(function () {
        b.textContent = "Copied";
        setTimeout(function () { b.textContent = "Copy"; }, 1500);
      });
    };
    pre.append(b);
  });

  /* ---------- phishing practice ---------- */
  $$(".phish").forEach(function (box) {
    var tells = $$("[data-tell]", box), found = 0;
    var count = $(".phish-count", box), note = $(".phish-note", box), reveal = $(".phish-reveal", box);
    reveal.hidden = false;
    function done() { $(".phish-done", box).hidden = false; reveal.hidden = true; }
    box.addEventListener("click", function (e) {
      var b = e.target.closest(".mail button");
      if (!b) return;
      if (b.dataset.ok) { b.classList.add("fine"); note.textContent = b.dataset.ok; return; }
      if (!b.classList.contains("found")) { b.classList.add("found"); found++; }
      note.innerHTML = $('[data-key="' + b.dataset.tell + '"]', box).innerHTML;
      count.textContent = found + " of " + tells.length + " found";
      if (found === tells.length) done();
    });
    reveal.addEventListener("click", function () {
      tells.forEach(function (t) { t.classList.add("found"); });
      box.classList.add("revealed");
      done();
      $(".phish-done", box).firstChild.textContent = "Those are the four signs. ";
    });
  });

  /* ---------- search ---------- */
  var loading;
  function loadIndex() {
    return loading = loading || new Promise(function (ok, no) {
      if (window.SEARCH_INDEX) return ok(window.SEARCH_INDEX);
      doc.head.append(el("script", { src: root + "search-index.js", onload: function () { ok(window.SEARCH_INDEX); }, onerror: function () { loading = null; no(); } }));
    });
  }
  var norm = function (s) { return (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); };
  var esc = function (s) { return s.replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  function find(index, q) {
    var words = norm(q).split(/[^a-z0-9+#.]+/).filter(Boolean), whole = words.join(" ");
    if (!words.length) return [];
    var hits = [];
    index.forEach(function (it) {
      if (!it.n) it.n = [norm(it.t), norm(it.d), norm(it.x)];
      var score = 0;
      for (var i = 0; i < words.length; i++) {
        var w = words[i], start = new RegExp("(^|[^a-z0-9])" + w.replace(/[.+#]/g, "\\$&")), s = 0;
        if (start.test(it.n[0])) s = 12; else if (w.length > 2 && it.n[0].indexOf(w) >= 0) s = 7;
        if (start.test(it.n[1])) s += 4;
        if (start.test(it.n[2])) s += 2;
        if (!s) return;
        score += s;
      }
      if (it.n[0].indexOf(whole) === 0) score += 8;
      if (it.k === "Lab") score += 4;
      if (it.s) score -= 3;
      hits.push([score, it]);
    });
    hits.sort(function (a, b) { return b[0] - a[0]; });
    var seen = {};
    return hits.map(function (h) { return h[1]; }).filter(function (it) {
      var k = it.t + "|" + it.k + "|" + it.d; if (seen[k]) return false; return seen[k] = true;
    });
  }
  function mark(text, q) {
    var ws = q.trim().split(/\s+/).filter(Boolean).map(function (w) { return esc(w).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
    return ws.length ? esc(text).replace(new RegExp("(" + ws.join("|") + ")(?![^&;\\s]*;)", "gi"), "<mark>$1</mark>") : esc(text);
  }
  function show(box, input, max) {
    var q = input.value;
    if (!q.trim()) {
      box.innerHTML = '<p class="msg">Try <button type="button">nmap</button><button type="button">phishing</button><button type="button">forensics</button><button type="button">subnetting</button></p>';
      return;
    }
    loadIndex().then(function (index) {
      if (input.value !== q) return;
      var r = find(index, q);
      if (!r.length) { box.innerHTML = '<p class="msg">Nothing matches “' + esc(q) + '”. Try a shorter word or a tool name.</p>'; return; }
      box.innerHTML = r.slice(0, max).map(function (it, i) {
        return '<a href="' + esc(root + it.u.slice(1)) + '"' + (i === 0 && max < 20 ? ' class="on"' : "") + '><span class="kind">' + it.k + "</span><strong>" + mark(it.t, q) + "</strong><p>" + mark(it.d, q) + "</p></a>";
      }).join("") + (r.length > max ? '<a href="' + root + "search/?q=" + encodeURIComponent(q) + '">See all ' + r.length + " results</a>" : "");
    }, function () { box.innerHTML = '<p class="msg">Search did not load. Check your connection and try again.</p>'; });
  }
  function wire(box, input, max) {
    input.addEventListener("input", function () { show(box, input, max); });
    box.addEventListener("click", function (e) {
      if (e.target.matches(".msg button")) { input.value = e.target.textContent; input.focus(); show(box, input, max); }
    });
    show(box, input, max);
  }

  var dlg, dInput;
  function openSearch() {
    if (!dlg) {
      var res = el("div", { className: "results" });
      dInput = el("input", { type: "search", placeholder: "Search labs, tools, guides, and posts", autocomplete: "off" });
      dInput.setAttribute("aria-label", "Search the site");
      var x = el("button", { type: "button", textContent: "Close", onclick: function () { dlg.close(); } });
      dlg = el("dialog", { className: "search" }, [el("div", { className: "search-top" }, [dInput, x]), res]);
      dlg.setAttribute("aria-label", "Search");
      doc.body.append(dlg);
      dlg.addEventListener("click", function (e) { if (e.target === dlg || e.target.closest(".results a")) dlg.close(); });
      dInput.addEventListener("keydown", function (e) {
        var links = $$("a", res), i = links.findIndex(function (a) { return a.classList.contains("on"); });
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          if (!links.length) return;
          if (links[i]) links[i].classList.remove("on");
          i = (i + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length;
          links[i].classList.add("on");
          links[i].scrollIntoView({ block: "nearest" });
        } else if (e.key === "Enter" && links[i]) { e.preventDefault(); links[i].click(); }
      });
      wire(res, dInput, 8);
    }
    loadIndex().catch(function () {});
    dlg.showModal();
    dInput.select();
  }
  var page = $("#search-page-results");
  $$(".search-btn").forEach(function (b) {
    b.title = "Search (press / or Ctrl+K)";
    b.addEventListener("click", function (e) {
      if (page || e.ctrlKey || e.metaKey) return;
      e.preventDefault();
      openSearch();
    });
  });
  doc.addEventListener("keydown", function (e) {
    var typing = /^(input|textarea|select)$/i.test(e.target.tagName) || e.target.isContentEditable;
    if ((e.key === "/" && !typing && !e.ctrlKey && !e.metaKey) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) {
      e.preventDefault();
      if (page) $("#q").focus(); else if (!dlg || !dlg.open) openSearch();
    }
  });
  if (page) {
    var q = $("#q");
    q.value = new URLSearchParams(location.search).get("q") || "";
    wire(page, q, 60);
    $(".search-form").addEventListener("submit", function (e) {
      e.preventDefault();
      try { history.replaceState(null, "", "?q=" + encodeURIComponent(q.value)); } catch (x) {}
    });
  }
})();
