"""What an item is, inferred from how it is written, and the states commands give it."""

from datetime import UTC, datetime

from hive.core import okf
from hive.core.store import DEPENDS_ON, SOURCE, Node, now, replacements
from hive.model.keywords import likeness, terms

OPEN, DONE = "open", "done"
TODO, PINNED, DEAD_END, UNREAD, DECIDED_STATE = "todo", "pinned", "dead-end", "unread", "decided"
STATES = (DONE, DEAD_END, UNREAD, DECIDED_STATE)
SAME = 0.4

NOTE, FINDING, DECISION, TODO_KIND, DECIDED, SOURCE_KIND, TOPIC = (
    "note", "finding", "decision", "to-do", "decided", "source", "topic",
)


def reasons(node: Node) -> list[str]:
    return [link.to for link in node.links if link.rel == DEPENDS_ON]


def source_links(node: Node) -> list[str]:
    return [link.to for link in node.links if link.rel == SOURCE]


def said_sources(node: Node) -> list[str]:
    first = [str(node.metadata["evidence"])] if node.metadata.get("evidence") else []
    later = [str(c["evidence"]) for c in node.metadata.get("corroborated") or []
             if isinstance(c, dict) and c.get("evidence")]
    return first + later


def has_source(node: Node) -> bool:
    return bool(said_sources(node) or source_links(node))


def is_source(node: Node) -> bool:
    return bool(node.metadata.get("url"))


def is_todo(node: Node) -> bool:
    return not is_source(node) and node.metadata.get("status") in (OPEN, DONE)


def is_open(node: Node) -> bool:
    return is_todo(node) and node.metadata.get("status") == OPEN


def is_done(node: Node) -> bool:
    return node.metadata.get("status") == DONE


def is_dead_end(node: Node) -> bool:
    return DEAD_END in node.labels


def is_decision(node: Node) -> bool:
    if is_todo(node):
        return is_done(node) and DECIDED_STATE in node.labels
    return node.kind == "note" and bool(reasons(node))


RECORD = "x-hive-record"  # {by, at, why}: it says what was, so what it came from is not checked any more


def is_record(node: Node) -> bool:
    return bool(node.metadata.get(RECORD))


def unreviewed(node: Node) -> bool:
    """Written by an agent and not yet verified by a person."""
    by = str(node.metadata.get("by") or "")
    return bool(by) and not okf.is_human(by) and not any(
        okf.is_human(str(e.get("by", ""))) for e in node.metadata.get("verified", []))


def kind(node: Node) -> str:
    if node.kind == "topic":
        return TOPIC
    if is_source(node):
        return SOURCE_KIND
    if is_todo(node):
        if is_decision(node):
            return DECIDED
        return TODO_KIND
    if reasons(node):
        return DECISION
    return FINDING if has_source(node) else NOTE


def same_kind(a: Node, b: Node) -> bool:
    groups = {DECIDED: DECISION}
    return groups.get(kind(a), kind(a)) == groups.get(kind(b), kind(b))


def tags(node: Node) -> list[str]:
    return sorted(node.labels - set(STATES))


def stale(node: Node, at: str = "") -> bool:
    when = str(node.metadata.get("stale_after") or "")
    if not when:
        return False
    try:
        due = datetime.fromisoformat(okf.instant(when).replace("Z", "+00:00"))
        here = datetime.fromisoformat((at or now()).replace("Z", "+00:00"))
    except ValueError:
        return True
    return here >= due.astimezone(UTC)


def current(nodes: list[Node]) -> list[Node]:
    gone = replacements(nodes)
    return [node for node in nodes if node.address not in gone]


def unread(node: Node, nodes: list[Node]) -> bool:
    if not is_source(node) or is_done(node):
        return False
    return not any(node.address in source_links(other) for other in nodes)


def to_read(node: Node, nodes: list[Node]) -> bool:
    """A to-do with an address, still open, or a source saved before nothing came from yet."""
    return (is_open(node) and bool(node.metadata.get("resource"))) or unread(node, nodes)


def similar(nodes: list[Node], text: str, todo: bool = False, skip: set[str] | None = None) -> Node | None:
    first = text.strip().splitlines()[0] if text.strip() else ""
    mine = terms(first if todo else text)
    if not mine:
        return None
    best, score = None, SAME if len(mine) >= 3 else 1.0  # a short one: only the same words
    for node in current(nodes):
        if node.address in (skip or set()) or is_source(node) or node.kind == "topic" or is_todo(node) != todo:
            continue
        same = likeness(mine, terms(node.title if todo else f"{node.title}\n{node.content}"))
        if same >= score:
            best, score = node, same
    return best
