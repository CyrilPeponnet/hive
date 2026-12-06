"""Places: the folders items live in. The top of a path is a line of work; a place's page is its README."""

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from hive.core.store import (
    DEPENDS_ON,
    PENDING,
    SOURCE,
    HiveError,
    Node,
    handles,
    iter_nodes,
    load,
    node_path,
    now,
    save,
    who,
)
from hive.tracking import textlinks

INBOX = "inbox"
PAGE = "README"
_HIDDEN = ("_",)
_NEAR = 0.8


@dataclass(frozen=True)
class Resolved:
    path: str
    new: bool = False


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def place_of(address: str) -> str:
    return address.rsplit("/", 1)[0] if "/" in address else ""


def page_address(place: str) -> str:
    return f"{place}/{PAGE}"


def is_page(node: Node) -> bool:
    return node.kind == "place"


def is_place_word(word: str) -> bool:
    return word.endswith("/") and len(word.strip("/")) > 0 and " " not in word


def all_places(nodes: list[Node]) -> list[str]:
    found: set[str] = set()
    for node in nodes:
        parts = place_of(node.address).split("/")
        if not parts[0] or parts[0].startswith(_HIDDEN):
            continue
        found |= {"/".join(parts[: i + 1]) for i in range(len(parts))}
    return sorted(found)


def lines_of_work(nodes: list[Node]) -> list[str]:
    return [place for place in all_places(nodes) if "/" not in place]


def parts_of(place: str, nodes: list[Node]) -> list[str]:
    depth = place.count("/") + 1
    return [p for p in all_places(nodes) if p.startswith(place + "/") and p.count("/") == depth]


def inside(address: str, place: str) -> bool:
    return place_of(address) == place


def under(address: str, place: str) -> bool:
    return address.startswith(place + "/")


def _matches(typed: list[str], places: list[str], shortcut: bool = True) -> list[str]:
    exact = "/".join(typed)
    if exact in places:
        return [exact]
    by_start = [p for p in places if shortcut and len(p.split("/")) == len(typed)
                and all(part.startswith(t) for part, t in zip(p.split("/"), typed, strict=True))]
    if by_start or len(typed) > 1:
        return by_start
    return [p for p in places if p.rsplit("/", 1)[-1] == typed[0]]


def _ambiguous(typed: str, found: list[str]) -> HiveError:
    return HiveError(f"{typed} matches {len(found)} places: " + ", ".join(p + "/" for p in found))


def _near(word: str, candidates: list[str]) -> str:
    names = {p.rsplit("/", 1)[-1]: p for p in candidates}
    close = difflib.get_close_matches(word, list(names), n=1, cutoff=_NEAR)
    return names[close[0]] if close else ""


def resolve(nodes: list[Node], typed: str, create: bool = False, shortcut: bool = True) -> Resolved:
    """A place from what was typed: in full, by its last name, or (shortcut) by the start of each part."""
    words = [slug(part) for part in typed.strip().strip("/").split("/")]
    if not all(words):
        raise HiveError(f"not a place: {typed!r}")
    places = all_places(nodes)
    found = _matches(words, places, shortcut)
    if len(found) == 1:
        return Resolved(found[0])
    if found:
        raise _ambiguous(typed, found)
    if not create:
        near = _near(words[-1], places)
        raise HiveError(f"no place {typed}" + (f": did you mean {near}/?" if near else ""))
    parent = resolve(nodes, "/".join(words[:-1]), create=True, shortcut=shortcut).path if len(words) > 1 else ""
    near = _near(words[-1], [p for p in places if place_of(p) == parent] if parent else places)
    if near:
        raise HiveError(f"{typed} would be a new place, close to {near}/: did you mean {near}/?")
    return Resolved(f"{parent}/{words[-1]}" if parent else words[-1], new=True)


def page(root: Path, place: str) -> Node | None:
    return load(root, page_address(place))


def standing(root: Path, place: str) -> str:
    node = page(root, place)
    return node.content.strip() if node else ""


def write_page(root: Path, place: str, text: str, trigger: str = "") -> Node:
    from hive.core.store import new_handle

    address = page_address(place)
    node = load(root, address) or Node(
        address=address, title=place, content="", description=f"Where things stand in {place}/",
        metadata={"type": "Place", "handle": new_handle(root, address)},
    )
    node.content = text.strip()
    node.metadata.update({"created": now(), "by": who(trigger)})
    save(root, node)
    return node


def free_address(root: Path, place: str, name: str) -> str:
    base = f"{place}/{slug(name)[:40].strip('-') or 'untitled'}"
    address, n = base, 2
    while load(root, address) is not None:
        address, n = f"{base}-{n}", n + 1
    return address


def relocate(root: Path, node: Node, target: str, nodes: list[Node] | None = None) -> Node:
    """Move an item's file to `target`, keeping its id and rewriting every link to it."""
    old = node.address
    if old == target:
        return node
    nodes = iter_nodes(root) if nodes is None else nodes
    node.metadata.setdefault("handle", handles(nodes)[old])
    node.address = target
    node.content = textlinks.retarget(node.content, old, {}, now=target)
    for other in nodes:
        replaced = other.metadata.get("superseded_by") == old
        if other.address == old or not (replaced or any(link.to == old for link in other.links)):
            continue
        if replaced:
            other.metadata["superseded_by"] = target
        other.content = textlinks.retarget(other.content, other.address, {old: target})
        for link in other.links:
            if link.to == old:
                if link.rel in (DEPENDS_ON, SOURCE) and link.seen not in ("", PENDING) and not link.seen_path:
                    link.seen_path = old
                link.to = target
        save(root, other)
    gone = node_path(root, old)
    gone.unlink()
    save(root, node)
    prune_folders(root, gone.parent)
    return node


def prune_folders(root: Path, folder: Path) -> None:
    while folder != root and folder.exists() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent
