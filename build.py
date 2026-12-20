#!/usr/bin/env python3
"""Build the site: content/ (markdown + site.json) -> static HTML at the repo root.

    pip install markdown==3.9 && python3 build.py
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent
SITE = json.loads((ROOT / "content" / "site.json").read_text())
E = html.escape

ICONS = {
    "linkedin": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zM3 9h4v12H3zM9 9h3.8v1.7h.05c.53-1 1.83-2.05 3.77-2.05C20.6 8.65 21 11.2 21 14.5V21h-4v-5.8c0-1.4 0-3.2-1.95-3.2S12.8 13.5 12.8 15.1V21H9z"/></svg>',
    "github": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 .5a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2.1c-3.3.7-4-1.6-4-1.6-.6-1.4-1.4-1.8-1.4-1.8-1.1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1.1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.8-1.6-2.7-.3-5.5-1.3-5.5-6 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.5.1-3.2 0 0 1-.3 3.3 1.2a11.5 11.5 0 0 1 6 0C17 4.6 18 4.9 18 4.9c.7 1.7.3 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .5z"/></svg>',
    "medium": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13.5 12a6.75 6.75 0 1 1-13.5 0 6.75 6.75 0 0 1 13.5 0zm7.4 0c0 3.5-1.5 6.3-3.4 6.3s-3.4-2.8-3.4-6.3 1.5-6.3 3.4-6.3 3.4 2.8 3.4 6.3zM24 12c0 3.1-.5 5.7-1.2 5.7s-1.2-2.6-1.2-5.7.5-5.7 1.2-5.7S24 8.9 24 12z"/></svg>',
}


def social(cls: str = "social") -> str:
    links = [("linkedin", "LinkedIn"), ("github", "GitHub"), ("medium", "Medium")]
    items = "".join(
        f'<a href="{SITE[k]}" rel="me noopener" target="_blank">{ICONS[k]}<span>{label}</span></a>' for k, label in links
    )
    return f'<nav class="{cls}">{items}</nav>'


def page(title: str, description: str, path: str, body: str, image: str | None = None, kind: str = "website") -> str:
    url = SITE["url"] + path
    og_image = f'<meta property="og:image" content="{SITE["url"]}{image}">' if image else ""
    full_title = title if title == SITE["name"] else f"{title} | {SITE['name']}"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(full_title)}</title>
<meta name="description" content="{E(description)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{kind}">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(description)}">
<meta property="og:url" content="{url}">
{og_image}
<meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="{E(SITE['name'])}" href="/feed.xml">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%230f766e'/%3E%3Ctext x='16' y='22' font-size='16' font-family='system-ui' font-weight='700' text-anchor='middle' fill='white'%3EPA%3C/text%3E%3C/svg%3E">
<link rel="stylesheet" href="/assets/style.css">
</head>
<body>
<header class="top"><a class="brand" href="/">{E(SITE['name'])}</a>{social("social compact")}</header>
<main>
{body}
</main>
<footer>
<p>Questions, ideas or a model my tools get wrong? Message me on <a href="{SITE['linkedin']}" rel="me">LinkedIn</a>.</p>
<p class="muted">Personal site. Views and code are my own. <a href="/feed.xml">RSS</a></p>
</footer>
</body>
</html>
"""


def fmt_date(d: str) -> str:
    return dt.date.fromisoformat(d).strftime("%-d %B %Y")


def load_article(meta: dict) -> tuple[str, str]:
    """Return (title, html body) for a markdown article; the first '# ' line is the title."""
    src = (ROOT / "content" / "writing" / f"{meta['slug']}.md").read_text()
    lines = src.splitlines()
    title = lines[0].lstrip("# ").strip()
    rest = "\n".join(lines[1:])
    rest = re.sub(r"^\*By [^*]+\*\s*\n(---\s*\n)?", "", rest.lstrip(), count=1)  # byline is rendered by the template
    body = markdown.markdown(rest, extensions=["tables", "fenced_code", "toc", "sane_lists"], output_format="html5")
    body = body.replace("<img ", '<img loading="lazy" ')
    return title, body


def build() -> list[str]:
    written: list[str] = []
    articles = sorted(SITE["writing"], key=lambda a: a["date"], reverse=True)

    for a in articles:
        title, body = load_article(a)
        a["title"] = title
        path = f"/writing/{a['slug']}/"
        article = f"""<article class="post">
<p class="meta"><a href="/">{E(SITE['name'])}</a> · {fmt_date(a['date'])}</p>
<h1>{E(title)}</h1>
<p class="also">{f'Also on <a href="{a["medium"]}">Medium</a>. ' if a.get("medium") else ""}Code on <a href="{SITE['github']}/cloud-native">GitHub</a>.</p>
{body}
<aside class="author">
<p><strong>{E(SITE['name'])}</strong>, {E(SITE['role'])}. I build open-source tools for running AI and cloud systems in production, and write about what they show.</p>
{social()}
</aside>
</article>"""
        out = ROOT / "writing" / a["slug"] / "index.html"
        out.write_text(page(title, a["summary"], path, article, f"{path}{a['image']}", "article"))
        written.append(str(out.relative_to(ROOT)))

    projects = "".join(
        f"""<li class="card"><h3><a href="{p['url']}">{E(p['name'])}</a></h3>
<p>{E(p['summary'])}</p>
<pre><code>{E(p['try'])}</code></pre>
<p class="tags">{' '.join(f'<span>{E(t)}</span>' for t in p['tags'])}</p></li>"""
        for p in SITE["projects"]
    )
    writing = "".join(
        f"""<li><a href="/writing/{a['slug']}/"><span class="date">{fmt_date(a['date'])}</span>
<span class="title">{E(a['title'])}</span><span class="summary">{E(a['summary'])}</span></a></li>"""
        for a in articles
    )
    home = f"""<section class="hero">
<p class="eyebrow">{E(SITE['role'])}</p>
<h1>{E(SITE['tagline'])}</h1>
<p class="lede">I'm {E(SITE['name'])}. I've spent nearly six years on the infrastructure side: Kubernetes, cloud,
CI/CD, observability and keeping production up. Now I build open-source tools that answer the
questions every AI deployment runs into: what hardware it needs, what it costs, and how to run it reliably.
Every number I post comes from code you can run.</p>
{social()}
</section>
<section><h2>Projects</h2><ul class="cards">{projects}</ul></section>
<section><h2>Writing</h2><ul class="posts">{writing}</ul></section>"""
    description = f"{SITE['name']}: {SITE['tagline']} Open-source tools and write-ups on AI infrastructure, cost and reliability."
    (ROOT / "index.html").write_text(page(SITE["name"], description, "/", home, f"/writing/{articles[0]['slug']}/{articles[0]['image']}"))
    written.append("index.html")

    nf = '<section class="hero"><h1>Page not found</h1><p class="lede"><a href="/">Back to the home page</a></p></section>'
    (ROOT / "404.html").write_text(page("Page not found", "Page not found", "/404.html", nf))
    written.append("404.html")

    items = "".join(
        f"""<item><title>{E(a['title'])}</title><link>{SITE['url']}/writing/{a['slug']}/</link>
<guid>{SITE['url']}/writing/{a['slug']}/</guid>
<pubDate>{dt.datetime.fromisoformat(a['date']).strftime('%a, %d %b %Y 09:00:00 +0530')}</pubDate>
<description>{E(a['summary'])}</description></item>"""
        for a in articles
    )
    (ROOT / "feed.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>{E(SITE['name'])}</title><link>{SITE['url']}/</link>
<description>{E(SITE['tagline'])}</description>{items}</channel></rss>
""")
    urls = ["/"] + [f"/writing/{a['slug']}/" for a in articles]
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{SITE['url']}{u}</loc></url>\n" for u in urls)
        + "</urlset>\n"
    )
    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE['url']}/sitemap.xml\n")
    written += ["feed.xml", "sitemap.xml", "robots.txt"]
    return written


if __name__ == "__main__":
    for f in build():
        print("wrote", f)
