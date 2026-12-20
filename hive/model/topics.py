"""Topics: the folders items live in. The top of a path is a line of work; a topic's page is its README."""

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from hive.core.store import (
    BASED_ON,
    PENDING,
    SOURCE,
    HiveError,
    Node,
    handles,
    iter_nodes,
    load,
    node_path,
    now,
    prune_folders,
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


def topic_of(address: str) -> str:
    return address.rsplit("/", 1)[0] if "/" in address else ""


def page_address(topic: str) -> str:
    return f"{topic}/{PAGE}"


def is_page(node: Node) -> bool:
    return node.kind == "topic"


def verdicts(nodes: list[Node], topic: str) -> list[str]:
    """The verdicts a topic takes, in their order: its own, else those of the nearest topic above it that says some."""
    pages = {n.address: n for n in nodes if is_page(n)}
    while topic:
        said = pages[page_address(topic)].metadata.get("x-hive-verdicts") if page_address(topic) in pages else None
        if said:
            return [str(v) for v in said]
        topic = topic_of(topic)
    return []


def is_topic_word(word: str) -> bool:
    return word.endswith("/") and len(word.strip("/")) > 0 and " " not in word


def all_topics(nodes: list[Node]) -> list[str]:
    found: set[str] = set()
    for node in nodes:
        parts = topic_of(node.address).split("/")
        if not parts[0] or parts[0].startswith(_HIDDEN):
            continue
        found |= {"/".join(parts[: i + 1]) for i in range(len(parts))}
    return sorted(found)


def lines_of_work(nodes: list[Node]) -> list[str]:
    return [topic for topic in all_topics(nodes) if "/" not in topic]


def parts_of(topic: str, nodes: list[Node]) -> list[str]:
    depth = topic.count("/") + 1
    return [p for p in all_topics(nodes) if p.startswith(topic + "/") and p.count("/") == depth]


def inside(address: str, topic: str) -> bool:
    return topic_of(address) == topic


def under(address: str, topic: str) -> bool:
    return address.startswith(topic + "/")


def _matches(typed: list[str], topics: list[str], shortcut: bool = True) -> list[str]:
    exact = "/".join(typed)
    if exact in topics:
        return [exact]
    by_start = [p for p in topics if shortcut and len(p.split("/")) == len(typed)
                and all(part.startswith(t) for part, t in zip(p.split("/"), typed, strict=True))]
    if by_start or len(typed) > 1:
        return by_start
    return [p for p in topics if p.rsplit("/", 1)[-1] == typed[0]]


def _ambiguous(typed: str, found: list[str]) -> HiveError:
    return HiveError(f"{typed} matches {len(found)} topics: " + ", ".join(p + "/" for p in found))


def _near(word: str, candidates: list[str]) -> str:
    names = {p.rsplit("/", 1)[-1]: p for p in candidates}
    close = difflib.get_close_matches(word, list(names), n=1, cutoff=_NEAR)
    return names[close[0]] if close else ""


def resolve(nodes: list[Node], typed: str, create: bool = False, shortcut: bool = True) -> Resolved:
    """A topic from what was typed: in full, by its last name, or (shortcut) by the start of each part;
    /a/b/ is that path from the top, nothing else."""
    rooted = typed.strip().startswith("/")
    words = [slug(part) for part in typed.strip().strip("/").split("/")]
    if not all(words):
        raise HiveError(f"not a topic: {typed!r}")
    topics = all_topics(nodes)
    exact = "/".join(words)
    found = ([exact] if exact in topics else []) if rooted else _matches(words, topics, shortcut)
    if len(found) == 1:
        return Resolved(found[0])
    if found:
        raise _ambiguous(typed, found)
    if not create:
        near = _near(words[-1], topics)
        raise HiveError(f"no topic {typed}" + (f": did you mean {near}/?" if near else ""))
    above = ("/" if rooted else "") + "/".join(words[:-1])
    parent = resolve(nodes, above, create=True, shortcut=shortcut).path if len(words) > 1 else ""
    near = _near(words[-1], [p for p in topics if topic_of(p) == parent] if parent or rooted else topics)
    if near:
        raise HiveError(f"{typed} would be a new topic, close to {near}/: did you mean {near}/?")
    return Resolved(f"{parent}/{words[-1]}" if parent else words[-1], new=True)


def page(root: Path, topic: str) -> Node | None:
    return load(root, page_address(topic))


def summary(root: Path, topic: str) -> str:
    node = page(root, topic)
    return node.content.strip() if node else ""


def write_page(root: Path, topic: str, text: str, trigger: str = "") -> Node:
    from hive.core.store import new_handle

    address = page_address(topic)
    node = load(root, address) or Node(
        address=address, title=topic, content="", description=f"Summary of {topic}/",
        metadata={"type": "Topic", "handle": new_handle(root, address)},
    )
    node.content = text.strip()
    node.metadata.update({"created": now(), "by": who(trigger)})
    save(root, node)
    return node


def free_address(root: Path, topic: str, name: str) -> str:
    base = f"{topic}/{slug(name)[:40].strip('-') or 'untitled'}"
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
                if link.rel in (BASED_ON, SOURCE) and link.seen not in ("", PENDING) and not link.seen_path:
                    link.seen_path = old
                link.to = target
        save(root, other)
    gone = node_path(root, old)
    gone.unlink()
    save(root, node)
    prune_folders(root, gone.parent)
    return node

