# Cyber Training 4 All

Static HTML site for GitHub Pages. You edit files in `content/`; GitHub turns them into finished HTML pages, search entries, social preview images, the sitemap, and the RSS feed.

## Add a post

1. Open `content/posts/` on GitHub and choose **Add file > Create new file**.
2. Name it with the date and a short name: `2027-01-15-my-post.md`
3. Paste in the contents of `content/posts/_template.md`, write your post, and commit.

The new post is on the home page, the posts page, search, and RSS in a minute or two. To remove a post, delete its file.

## Add a lab

1. Upload the lab's HTML file to `content/labs/`.
2. Open `content/labs.yml`, copy the example block at the top, and fill it in.
3. Optional: add a 960x600 screenshot to `assets/labs/` and name it in the block.

A new `topic` becomes a filter button by itself. If you skip step 2, the lab still appears, using the title inside its HTML file.

## Edit anything else

| To change | Edit |
|---|---|
| A page's text | the matching file in `content/pages/` |
| Menu, site address, email, analytics | `content/site.yml` |
| Cheat sheets | add the PDF to `students/Cheat_Sheets/`, then name it in `content/cheat-sheets.yml` |
| Colors | the first lines of `assets/css/site.css` |
| Home page layout | `build_home` in `tools/build.py` |

To add a page, create a `.md` file in a `content/pages/` folder. It is listed on that section's page; add it to `menu` in `content/site.yml` to put it in the menu.

Don't edit the generated `.html` files in `labs/`, `posts/`, `students/`, and so on. The next build replaces them.

## First-time setup

1. Replace the contents of the repository with these files, including `.nojekyll` and the `.github` folder (both start with a dot, so they may be hidden on your computer).
   Use git or GitHub Desktop: the website uploader takes only 100 files at a time.
2. In **Settings > Pages**, keep **Deploy from a branch**, with your main branch and `/ (root)`.

If a rebuild fails, open the **Actions** tab and read the "Build site" run. The message names the file and the problem. If the run can't push, set **Settings > Actions > General > Workflow permissions** to **Read and write permissions**.

## Use cybertraining4all.com as the real address

Today the domain forwards to `cybertraining4all.github.io`, so visitors and search engines see the github.io address. To serve the site on your own domain:

1. At your domain registrar, remove the forwarding and add the DNS records from [GitHub's custom domain guide](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site).
2. In **Settings > Pages**, enter `cybertraining4all.com` as the custom domain and turn on **Enforce HTTPS** when it is available.
3. In `content/site.yml`, change `url` to `https://cybertraining4all.com`.

Do step 3 last. Social previews break if `url` points to an address that isn't serving the site yet.

## Preview on your computer

```
pip install -r tools/requirements.txt
python tools/build.py --serve
```

Then open http://localhost:8000.
