"""Reading what follows --source and --based-on: a page, a file, another hive's item, an item, or text."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from hive.core import git, hives
from hive.core.commands import command
from hive.core.store import HiveError, Node, NotFoundError, handles
from hive.model import items, topics
from hive.tracking import evidence, remote

PAGE, FILE, HIVE, ITEM, TEXT, GROUP = "page", "file", "hive", "item", "text", "group"
_HANDLE = re.compile(r"^\[?([0-9a-f]{4,8})\]?$")
_FILE = re.compile(r"^(?P<path>[^\s:#@]+\.[A-Za-z0-9]+)(?:[:#].*)?$")


@dataclass(frozen=True)
class Value:
    raw: str
    kind: str
    target: str

    def shown(self) -> str:
        if self.kind == HIVE:
            return remote.parse(self.target)[0].label()
        return {TEXT: self.raw, PAGE: self.raw}.get(self.kind, self.target)


def is_hive_url(raw: str) -> bool:
    try:
        remote.parse(raw)
    except HiveError:
        return False
    return True


def is_url(raw: str) -> bool:
    return bool(re.match(r"^https?://\S+$", raw))


_TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid)$")


def page_key(url: str) -> str:
    """A web address as the page it names: the same for http or https, `www.`, a default port, a `#part`, a
    closing `/` and tracking parameters (`utm_*`, `fbclid`, `gclid`). Every other parameter is kept, in order:
    `?id=1` and `?id=2` are two pages."""
    try:
        parts = urlsplit(url.strip())
        port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    except ValueError:
        return url.strip()
    query = "&".join(p for p in parts.query.split("&") if p and not _TRACKING.match(p.split("=")[0].lower()))
    host = (parts.hostname or "").removeprefix("www.")
    return f"{host}{port}{parts.path.rstrip('/')}" + (f"?{query}" if query else "")


def _file(raw: str) -> str:
    found = _FILE.match(raw)
    if not found or hives.restricted():  # from outside, not even whether a file is here
        return ""
    given = Path(found.group("path")).expanduser()
    path = given if given.is_absolute() else Path.cwd() / given
    if not path.is_file():
        return ""
    if git.toplevel(path.parent) is not None and not given.is_absolute():
        return raw
    stored = evidence.home_relative(path)
    if not stored.startswith("~/"):
        raise HiveError(f"{raw} is outside your home and any repository: Hive keeps no absolute paths")
    return stored + raw[found.end("path"):]


def match_items(nodes: list[Node], raw: str, skip: str = "", replaced: bool = False) -> list[Node]:
    typed = raw.strip()
    pool = [node for node in (nodes if replaced else items.current(nodes)) if node.address != skip]
    by_address = {node.address: node for node in pool}
    short = _HANDLE.match(typed.lower())
    if short:
        ids = {handle: address for address, handle in handles(nodes).items()}
        if short.group(1) in ids and ids[short.group(1)] in by_address:
            return [by_address[ids[short.group(1)]]]
    if typed.removesuffix(".md") in by_address:
        return [by_address[typed.removesuffix(".md")]]
    name = topics.slug(typed)
    named = [node for node in pool if node.address.rsplit("/", 1)[-1] == name]
    if named:
        return named
    words = typed.lower().split()
    if not words:
        return []
    claims = [node for node in pool if node.kind != "topic"]
    titled = [node for node in claims if all(word in f"{node.title} {node.metadata.get('url', '')}".lower()
                                              for word in words)]
    return titled or [node for node in claims if len(words) > 1 and typed.lower() in " ".join(node.content.lower().split())]


def find_item(nodes: list[Node], raw: str, replaced: bool = False) -> Node:
    if topics.is_topic_word(raw):
        topic = topics.resolve(nodes, raw).path
        page = next((n for n in nodes if n.address == topics.page_address(topic)), None)
        if page is None:
            raise HiveError(f"{topic}/ has no summary yet: {command('edit', f'{topic}/', 'its summary')}")
        return page
    found = match_items(nodes, raw) or (match_items(nodes, raw, replaced=True) if replaced else [])
    if len(found) == 1:
        return found[0]
    if found:
        listed = "; ".join(f"{node.title} [{handles(nodes)[node.address]}]" for node in found[:5])
        raise HiveError(f"{raw!r} matches {len(found)} notes: {listed}")
    raise NotFoundError(f"nothing matches {raw!r}")


def several(raws: list[str]) -> list[str]:
    """References as given, a string of ids split into each (`23a6 509f`, `[23a6], [509f]`); words stay whole."""
    out: list[str] = []
    for raw in raws:
        parts = [p for p in re.split(r"[\s,]+", raw.strip()) if p]
        out += parts if len(parts) > 1 and all(_HANDLE.match(p.lower()) for p in parts) else [raw]
    return out


def read(nodes: list[Node], raw: str, skip: str = "", prefer: Callable[[Node], bool] | None = None) -> Value:
    raw = hives.expand(raw.strip())
    if not raw:
        raise HiveError("an empty source, or nothing it is based on")
    if raw.startswith("@"):
        return Value(raw, GROUP, topics.slug(raw[1:]))
    if evidence.measured(raw):
        return Value(raw, TEXT, raw)
    if is_hive_url(raw):
        return Value(raw, HIVE, raw)
    if is_url(raw):
        return Value(raw, PAGE, raw)
    if topics.is_topic_word(raw):
        return Value(raw, ITEM, topics.page_address(topics.resolve(nodes, raw).path))
    stored = _file(raw)
    if stored:
        return Value(raw, FILE, stored)
    found = match_items(nodes, raw, skip)
    preferred = [node for node in found if prefer(node)] if prefer and len(found) > 1 else []
    if len(preferred) == 1:
        found = preferred
    if len(found) == 1:
        return Value(raw, ITEM, found[0].address)
    if found:
        find_item(nodes, raw)
    return Value(raw, TEXT, raw)


def group(nodes: list[Node], tag: str) -> list[Node]:
    return [node for node in items.current(nodes)
            if tag in node.labels and not items.is_todo(node)
            and node.kind != "topic"]
