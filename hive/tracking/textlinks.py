"""Links written in an item's text: a Markdown link to another item is a typed link.

An item's body links to another item the way any Markdown file links to another, by its
path relative to this one:

    The trust test ([2293](trust-test.md)) quotes the note instead.
    It is based on [the threshold rule](../context/reset-only-past-b.md "based-on").

The link is a relation as soon as it is in the text, whoever wrote it: Hive reads it when it
reads the item, so a link added or removed by hand (in an editor, in Obsidian) counts at once.
Its type rides in the link's title, which a viewer does not show; with no title, or any other,
it is `related`. A link to a URL, an anchor, an image or a file outside the hive is not a
relation, and nothing inside code (fenced or between backticks) is read.

When Hive writes an item it also takes a short form, `[[ref]]`, `[[ref|label]]` or
`[[ref|label|type]]`, where `ref` is a handle (`2293`), an address or a bare name, and
rewrites it into the Markdown form, so the files stay ordinary Markdown any viewer follows.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterator
from urllib.parse import unquote

#: The link types a text link may carry in its title (`evidence` and `supersedes` change
#: other items, so they stay commands: `hive link`, `--replaces`)
RELS = ("related", "part-of", "uses", "caused-by", "contradicts", "based-on", "refines")
RELATED = "related"
#: `Link.via` for a link that lives in the text, not in the frontmatter
TEXT = "text"

_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*\1[^\n]*$|\Z)", re.M | re.S)
_CODE = re.compile(r"(`+)[^`\n].*?\1")
_LINK = re.compile(r"(?<!!)\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?(?:\s+[\"']([^\"'\n]*)[\"'])?\s*\)")
_SHORT = re.compile(r"\[\[([^\]\n]+?)\]\]")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_BARE = re.compile(r"(?<![\[\w])\[([0-9a-f]{4,8})\](?![\[(\]])")  # [3f2a]: an id written as words


def segments(body: str) -> Iterator[tuple[bool, str]]:
    """The body in order, as (is_code, text): fenced blocks and inline code apart from prose."""
    at = 0
    for fence in _FENCE.finditer(body):
        yield from _inline(body[at:fence.start()])
        yield True, fence.group(0)
        at = fence.end()
    yield from _inline(body[at:])


def bare_ids(body: str) -> list[str]:
    """The ids written as `[3f2a]`, words where `[[3f2a]]` would link the note: once each, outside code."""
    return list(dict.fromkeys(found for code, text in segments(body) if not code for found in _BARE.findall(text)))


def _inline(text: str) -> Iterator[tuple[bool, str]]:
    at = 0
    for code in _CODE.finditer(text):
        if code.start() > at:
            yield False, text[at:code.start()]
        yield True, code.group(0)
        at = code.end()
    if at < len(text):
        yield False, text[at:]


def to_address(href: str, here: str) -> str | None:
    """The address a link from the item at `here` points to, or None when it is not an item."""
    if _SCHEME.match(href) or href.startswith(("#", "/")):
        return None  # a URL, an anchor in this item, a path from the filesystem's root
    path = unquote(href.split("#", 1)[0].split("?", 1)[0])
    if not path.endswith(".md"):
        return None
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(here), path))
    if joined == ".." or joined.startswith("../"):
        return None  # outside the hive
    return joined[: -len(".md")]


def href(here: str, target: str) -> str:
    """The relative path from the item at `here` to the item at `target`, as a Markdown link writes it."""
    return posixpath.relpath(f"{target}.md", posixpath.dirname(here) or ".")


def links_in(body: str, here: str) -> list[tuple[str, str]]:
    """(address, type) of each item the text links to, in order, each pair once; never `here` itself."""
    found: list[tuple[str, str]] = []
    for is_code, text in segments(body):
        if is_code:
            continue
        for match in _LINK.finditer(text):
            target = to_address(match.group(2), here)
            if target is None or target == here:
                continue
            rel = (match.group(3) or "").strip().lower()
            pair = (target, rel if rel in RELS else RELATED)
            if pair not in found:
                found.append(pair)
    return found


def expand(body: str, here: str, resolve: Callable[[str], tuple[str, str] | None]) -> tuple[str, list[str]]:
    """Rewrite each `[[ref]]`, `[[ref|label]]`, `[[ref|label|type]]` outside code into a Markdown link.

    `resolve(ref)` gives the item's (address, title), or None. A reference that resolves to
    nothing is left as written and returned, so the writer can say so.
    """
    unresolved: list[str] = []

    def rewrite(match: re.Match[str]) -> str:
        parts = [part.strip() for part in match.group(1).split("|")]
        ref, label = parts[0], parts[1] if len(parts) > 1 else ""
        rel = parts[2].lower() if len(parts) > 2 else ""
        hit = resolve(ref)
        if hit is None or hit[0] == here:
            unresolved.append(ref)
            return match.group(0)
        address, title = hit
        text = (label or title or address).replace("[", "(").replace("]", ")")
        kind = f' "{rel}"' if rel in RELS and rel != RELATED else ""
        return f"[{text}]({href(here, address)}{kind})"

    out = "".join(text if is_code else _SHORT.sub(rewrite, text) for is_code, text in segments(body))
    return out, unresolved


def plain(text: str, resolve: Callable[[str], tuple[str, str] | None]) -> str:
    """A title or a description with each short link as words: its label, else the item's title."""

    def words(match: re.Match[str]) -> str:
        parts = [part.strip() for part in match.group(1).split("|")]
        hit = resolve(parts[0])
        if hit is None:  # not a link to anything here (someone writing about the syntax): as written
            return match.group(0)
        return parts[1] if len(parts) > 1 and parts[1] else hit[1]

    return "".join(piece if is_code else _SHORT.sub(words, piece) for is_code, piece in segments(text))


def retarget(body: str, here: str, moved: dict[str, str], now: str = "") -> str:
    """The text with its links following moved items: a link to an address in `moved` points to where it went,
    and, when the item itself moved from `here` to `now`, every relative link is written from `now`."""
    where = now or here

    def rewrite(match: re.Match[str]) -> str:
        target = to_address(match.group(2), here)
        if target is None:
            return match.group(0)
        new = moved.get(target, target)
        if new == target and where == here:
            return match.group(0)
        fragment = "#" + match.group(2).split("#", 1)[1] if "#" in match.group(2) else ""
        title = f' "{match.group(3)}"' if match.group(3) is not None else ""
        return f"[{match.group(1)}]({href(where, new)}{fragment}{title})"

    return "".join(text if is_code else _LINK.sub(rewrite, text) for is_code, text in segments(body))


def without_paths(body: str) -> str:
    """The text with each link to an item reduced to its words and its type: where it points is left out,
    so moving the item it points to, which rewrites the path, does not change what the text says."""

    def words(match: re.Match[str]) -> str:
        path = match.group(2).split("#", 1)[0].split("?", 1)[0]
        if _SCHEME.match(match.group(2)) or match.group(2).startswith(("#", "/")) or not path.endswith(".md"):
            return match.group(0)
        return f"[{match.group(1)}]" + (f'("{match.group(3)}")' if match.group(3) else "")

    return "".join(text if is_code else _LINK.sub(words, text) for is_code, text in segments(body))
