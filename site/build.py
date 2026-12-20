#!/usr/bin/env python3
"""The website: site/ as it is, and the guides of docs/ as pages under docs/.

    python3 site/build.py OUT     # needs markdown-it-py and pygments

The guides stay the Markdown files GitHub shows; this gives them a menu, a contents list, pictures that
open large and code that copies. A link between guides becomes a link between pages, a link to anything
else in the repository goes to GitHub, and a link to nothing stops the build.
"""

import html
import re
import shutil
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

ROOT = Path(__file__).resolve().parent.parent
DOCS, SITE = ROOT / "docs", ROOT / "site"
REPO = "https://github.com/CyrilPeponnet/hive"
DEMO = "https://tryhive.peponnet.fr"


@dataclass(frozen=True)
class Page:
    source: str  # under docs/
    slug: str  # docs/<slug>.html
    name: str  # in the menu
    about: str  # on its card


SECTIONS: list[tuple[str, str, list[Page]]] = [
    ("Learn Hive", "How it works on one page, then four short lessons in the browser, following a house move.", [
        Page("learn/how-it-works.md", "how-it-works", "How Hive works", "One picture, four things you do, and what stays with you."),
        Page("learn/1-start.md", "learn-1", "1. Save what matters", "Facts, links and things to do for one project, each with where it came from."),
        Page("learn/2-assistant.md", "learn-2", "2. Pick up with your assistant", "Let an assistant do the legwork, and continue in a new conversation."),
        Page("learn/3-based-on.md", "learn-3", "3. Review what changed", "One date moves, and Hive shows the plans that were based on it."),
        Page("learn/4-clean-up.md", "learn-4", "4. Keep a topic useful", "A summary, what is pinned, and what can go."),
    ]),
    ("By example", "Longer stories, with every output real.", [
        Page("DEVELOPERS.md", "developers", "For coding agents", "A security fix across two repositories: research, the build, an incident, and the next session told."),
        Page("GUIDE.md", "trip", "A trip, with an assistant", "Planning two weeks in Japan: everything Hive does, one step at a time."),
        Page("HIVE-BY-HIVE.md", "hive-by-hive", "Hive, explained by Hive", "How Hive works, as a hive you can open."),
    ]),
    ("Set up", "Hive runs on your machine or on a server of your own.", [
        Page("AGENTS.md", "assistants", "Connect your assistants", "Claude Code, Claude Desktop, Cursor, claude.ai, ChatGPT: one command or one address."),
        Page("DOCKER.md", "docker", "Hive in Docker", "One container, your notes in a volume, and the demo for anyone."),
        Page("OUTSIDE.md", "online", "Put Hive online, safely", "Reach your hive from your phone and share it, with passkeys."),
        Page("MANAGE.md", "manage", "Manage: who can use what", "People, groups, hives, toolboxes and assistants: who gets what, and how."),
        Page("GITHUB.md", "github", "Sync with GitHub", "Keep each hive in a repository, as a GitHub App."),
    ]),
    ("Look up", "When you know what you are looking for.", [
        Page("CHEATSHEET.md", "cheatsheet", "Cheat sheet", "Every command on one page."),
        Page("REFERENCE.md", "reference", "Reference", "Notes, sources, topics, sync and the tools, in full."),
    ]),
]
WRITING = ("Research", "What building Hive taught us.")  # docs/articles/*.md, when there are any

# The pictures of the tour on the docs' first page, in order
TOUR = [
    ("learn-welcome.png", "Start with one box", "Save an idea, a link or something to do. A single note is a good start."),
    ("learn-topic.png", "One topic per subject", "What was decided, what was found and what is left to do, in the order to act."),
    ("learn-agent.png", "Your assistants write here too", "Each note says who wrote it: you, a teammate or an agent."),
    ("learn-to-review.png", "It shows what changed", "Something changed: Hive shows the notes that were based on it."),
    ("dev-decision.png", "A decision keeps its reasons", "What it is based on, and what was built on it."),
    ("dev-map.png", "The Map, across repositories", "One decision, and every note that rests on it."),
]

CALL = re.compile(r"^hive_\w+\(")
md = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])


def anchor(text: str, seen: dict[str, int]) -> str:
    """The id GitHub gives a heading, so links written for GitHub land here too."""
    slug = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
    count = seen.get(slug, 0)
    seen[slug] = count + 1
    return f"{slug}-{count}" if count else slug


def size(picture: Path) -> tuple[int, int] | None:
    if picture.suffix == ".svg":
        box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', picture.read_text(encoding="utf-8")[:400])
        return (round(float(box[1])), round(float(box[2]))) if box else None
    if picture.suffix != ".png":
        return None
    with picture.open("rb") as handle:
        return struct.unpack(">II", handle.read(24)[16:24])


def fence(_renderer, tokens, idx, _options, _env) -> str:
    """Commands in the dark, copied with one click; what they print in the light; an agent's calls as a transcript."""
    token = tokens[idx]
    lang, code = (token.info.split() or [""])[0], token.content.rstrip("\n")
    if lang:
        try:
            body = highlight(code, get_lexer_by_name(lang), HtmlFormatter(nowrap=True, classprefix="t-")).rstrip("\n")
        except ClassNotFound:
            body = html.escape(code)
        return f'<div class="code cmd"><button class="copy" type="button">Copy</button><pre><code>{body}</code></pre></div>\n'
    lines = code.split("\n")
    agent = any(CALL.match(line) for line in lines)
    shown = []
    for line in lines:
        said = html.escape(line)
        if agent and CALL.match(line):
            said = f'<b class="call">{said}</b>'
        elif "error:" in line:
            said = f'<span class="err">{said}</span>'
        elif line.lstrip().startswith(("!", "To review")):
            said = f'<span class="warn">{said}</span>'
        shown.append(said)
    return f'<div class="code {"agent" if agent else "out"}"><pre><code>{"\n".join(shown)}</code></pre></div>\n'


md.add_render_rule("fence", fence)


class Site:
    def __init__(self) -> None:
        self.sections = [(title, about, list(pages)) for title, about, pages in SECTIONS]
        articles = sorted((DOCS / "articles").glob("*.md")) if (DOCS / "articles").is_dir() else []
        if articles:
            self.sections.append((*WRITING, [
                Page(f"articles/{path.name}", path.stem, first_line(path).split(". ")[0].rstrip(".") + ".", opening(path)) for path in articles]))
        self.pages = [page for _, _, pages in self.sections for page in pages]
        self.by_source = {(DOCS / page.source).resolve(): page for page in self.pages}
        self.pictures: set[str] = {name for name, _, _ in TOUR}

    def link(self, href: str, source: Path) -> str:
        """Where a link written in a guide leads on the site."""
        if re.match(r"^(\w+:|#|//)", href):
            return href
        path, _, fragment = href.partition("#")
        target = (source.parent / path).resolve()
        tail = f"#{fragment}" if fragment else ""
        if target in self.by_source:
            return f"{self.by_source[target].slug}.html{tail}"
        if target.parent == DOCS / "img":
            if not target.is_file():
                raise SystemExit(f"{source.relative_to(ROOT)}: no picture {href}")
            self.pictures.add(target.name)
            return f"img/{target.name}"
        if not target.exists() or not target.is_relative_to(ROOT):
            raise SystemExit(f"{source.relative_to(ROOT)}: {href} leads nowhere")
        kind = "tree" if target.is_dir() else "blob"
        return f"{REPO}/{kind}/main/{target.relative_to(ROOT)}{tail}"

    def body(self, page: Page) -> tuple[str, str, str, list[tuple[str, str]]]:
        """A guide as HTML, with its title, its first words and its sections."""
        source = DOCS / page.source
        tokens = md.parse(source.read_text(encoding="utf-8"))
        seen: dict[str, int] = {}
        title, first, contents = page.name, "", []
        for i, token in enumerate(tokens):
            if token.type == "heading_open":
                text = "".join(c.content for c in tokens[i + 1].children or [] if c.type in ("text", "code_inline"))
                token.attrSet("id", anchor(text, seen))
                if token.tag == "h1":
                    title = text
                elif token.tag == "h2":
                    contents.append((str(token.attrGet("id")), text))
            elif token.type == "paragraph_open" and not first and token.level == 0:
                first = "".join(c.content for c in tokens[i + 1].children or [] if c.type in ("text", "code_inline", "softbreak")) or first
            elif token.type == "inline":
                for child in token.children or []:
                    if child.type == "link_open":
                        child.attrSet("href", self.link(str(child.attrGet("href")), source))
                    elif child.type == "image":
                        self.picture(child, source)
            elif token.type in ("html_block", "html_inline"):
                token.content = re.sub(r'(src|href)="([^"]+)"', lambda m: f'{m[1]}="{self.link(m[2], source)}"', token.content)
        out = md.renderer.render(tokens, md.options, {})
        out = re.sub(r"<p>(<img [^>]+>)</p>", r'<figure class="shot">\1</figure>', out)
        out = out.replace("<table>", '<div class="table"><table>').replace("</table>", "</table></div>")
        out = re.sub(r"<td>.*?</td>", lambda cell: re.sub(r"<code>(?=[^<\s]+</code>)", '<code class="word">', cell[0]), out, flags=re.S)
        out = re.sub(r"<blockquote>\s*<p><em>([^<]+)</em></p>\s*</blockquote>", r'<blockquote class="ask"><p>\1</p></blockquote>', out)
        return out, title, " ".join(first.split()), contents

    def picture(self, token, source: Path) -> None:
        token.attrSet("src", self.link(str(token.attrGet("src")), source))
        token.attrSet("loading", "lazy")
        token.attrSet("decoding", "async")
        if dims := size(DOCS / "img" / Path(str(token.attrGet("src"))).name):
            token.attrSet("width", str(dims[0]))
            token.attrSet("height", str(dims[1]))

    def menu(self, current: Page | None) -> str:
        parts = []
        for title, _, pages in self.sections:
            rows = "".join(f'<li><a href="{p.slug}.html"{" aria-current=\"page\"" if p == current else ""}>{html.escape(p.name)}</a></li>' for p in pages)
            parts.append(f"<h2>{title}</h2><ul>{rows}</ul>")
        return "".join(parts)

    def shell(self, title: str, about: str, main: str, current: Page | None = None, aside: str = "") -> str:
        said = html.escape(title, quote=True)
        return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{said} · Hive</title>
<meta name="description" content="{html.escape(about[:200], quote=True)}">
<meta property="og:title" content="{said} · Hive">
<meta property="og:image" content="https://raw.githubusercontent.com/CyrilPeponnet/hive/main/docs/img/social-preview.png">
<meta name="theme-color" content="#ffb70f">
<link rel="icon" href="../logo.png">
<link rel="preload" href="../gabarito.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="../docs.css">
</head>
<body>
<div class="progress" aria-hidden="true"></div>
<header class="top"><div>
  <a class="name" href="../"><img src="../logo.png" alt="">Hive</a>
  <a href="index.html"{' aria-current="page"' if current is None else ''}>Docs</a>
  <a class="wide" href="{DEMO}">Try the demo</a>
  <a class="wide" href="{REPO}">GitHub</a>
  <button class="menu" type="button" aria-expanded="false" aria-controls="menu">Menu</button>
</div></header>
<div class="frame">
<nav id="menu" aria-label="Guides">{self.menu(current)}</nav>
<main>{main}</main>
{aside}
</div>
<div class="zoom" hidden><img alt=""></div>
<script src="../docs.js"></script>
</body>
</html>
"""

    def page(self, page: Page) -> str:
        body, title, about, contents = self.body(page)
        at = self.pages.index(page)
        before, after = (self.pages[at - 1] if at else None), (self.pages[at + 1] if at + 1 < len(self.pages) else None)
        turn = "".join(
            f'<a class="{side}" href="{p.slug}.html"><span>{word}</span>{html.escape(p.name)}</a>'
            for side, word, p in (("prev", "Before", before), ("next", "Next", after)) if p)
        foot = (f'<div class="turn">{turn}</div><p class="source"><a href="{REPO}/blob/main/docs/{page.source}">'
                "This page on GitHub</a></p>")
        aside = ""
        if len(contents) > 1:
            rows = "".join(f'<li><a href="#{ref}">{html.escape(text)}</a></li>' for ref, text in contents)
            aside = f'<aside aria-label="On this page"><h2>On this page</h2><ul>{rows}</ul></aside>'
        return self.shell(title, about, f'<article class="guide">{body}{foot}</article>', page, aside)

    def home(self) -> str:
        frames = "".join(
            f'<figure{"" if i else " class=\"on\""}><img src="img/{name}" alt="{html.escape(title)}" width="2880" height="1800"'
            f'{"" if i else " fetchpriority=\"high\""}{" loading=\"lazy\"" if i else ""}></figure>'
            for i, (name, title, _) in enumerate(TOUR))
        steps = "".join(
            f'<button type="button" aria-pressed="{"true" if not i else "false"}"><b>{html.escape(title)}</b><span>{html.escape(about)}</span></button>'
            for i, (_, title, about) in enumerate(TOUR))
        cards = ""
        for title, about, pages in self.sections:
            rows = "".join(f'<a class="card" href="{p.slug}.html"><b>{html.escape(p.name)}</b><span>{html.escape(p.about)}</span></a>' for p in pages)
            cards += f'<section class="group"><h2>{title}</h2><p>{about}</p><div class="cards">{rows}</div></section>'
        main = f"""<div class="home">
<h1>Learn Hive</h1>
<p class="lead">One memory for you and all your AI agents. It shows you when the reasons change. Start with how it works on one page, or go straight to the story closest to your work.</p>
<p class="row"><a class="btn" href="how-it-works.html">How Hive works</a><a class="btn light" href="developers.html">I work with coding agents</a></p>
<div class="tour" aria-label="Hive in six pictures"><div class="window"><div class="bar" aria-hidden="true"><i></i><i></i><i></i></div><div class="frames">{frames}</div></div>
<div class="steps">{steps}</div></div>
{cards}
</div>"""
        return self.shell("Learn Hive", "Guides for Hive: how it works, four short lessons, a story for coding agents, set-up and reference.", main)

    def build(self, out: Path) -> None:
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(SITE, out, ignore=shutil.ignore_patterns("build.py", "__pycache__"))
        (out / "docs" / "img").mkdir(parents=True)
        for page in self.pages:
            (out / "docs" / f"{page.slug}.html").write_text(self.page(page), encoding="utf-8")
        (out / "docs" / "index.html").write_text(self.home(), encoding="utf-8")
        for name in sorted(self.pictures):
            shutil.copy(DOCS / "img" / name, out / "docs" / "img" / name)


def first_line(path: Path) -> str:
    return path.read_text(encoding="utf-8").lstrip().splitlines()[0].lstrip("# ").strip()


def opening(path: Path) -> str:
    """An article's first sentences, for its card."""
    blocks = [" ".join(b.split()) for b in path.read_text(encoding="utf-8").split("\n\n")]
    said = next(b for b in blocks if b and not b.startswith(("#", "*")))
    return said if len(said) <= 190 else said[:190].rsplit(" ", 1)[0] + "…"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    site = Site()
    site.build(Path(sys.argv[1]))
    print(f"{len(site.pages) + 1} pages and {len(site.pictures)} pictures in {sys.argv[1]}/docs")
