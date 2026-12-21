"""What an item is, inferred from how it is written, and the states commands give it."""

import re
from datetime import UTC, datetime
from pathlib import Path

from hive.core import index, okf
from hive.core.store import BASED_ON, CONTRADICTS, SOURCE, Node, now, replacements
from hive.model.keywords import SIDES, likeness, opposed, terms

OPEN, DONE = "open", "done"
TODO, PINNED, RULED_OUT, UNREAD, DECIDED_STATE = "todo", "pinned", "ruled-out", "unread", "decided"
STATES = (DONE, RULED_OUT, UNREAD, DECIDED_STATE)
SAME = 0.4

NOTE, FINDING, DECISION, TODO_KIND, DECIDED, TOPIC = "note", "finding", "decision", "to-do", "decided", "topic"
KIND, KINDS = "x-hive-kind", (FINDING, DECISION, NOTE)  # a kind said, where how it is written would say another


def based_on(node: Node) -> list[str]:
    return [link.to for link in node.links if link.rel == BASED_ON]


def source_links(node: Node) -> list[str]:
    return [link.to for link in node.links if link.rel == SOURCE]


def said_sources(node: Node) -> list[str]:
    first = [str(node.metadata["evidence"])] if node.metadata.get("evidence") else []
    later = [str(c["evidence"]) for c in node.metadata.get("corroborated") or []
             if isinstance(c, dict) and c.get("evidence")]
    return first + later


def has_source(node: Node) -> bool:
    return bool(said_sources(node) or source_links(node))


def is_todo(node: Node) -> bool:
    return node.metadata.get("status") in (OPEN, DONE)


def is_open(node: Node) -> bool:
    return is_todo(node) and node.metadata.get("status") == OPEN


def is_done(node: Node) -> bool:
    return node.metadata.get("status") == DONE


def is_ruled_out(node: Node) -> bool:
    return RULED_OUT in node.labels


def is_decision(node: Node) -> bool:
    if is_todo(node):
        return is_done(node) and DECIDED_STATE in node.labels
    return node.kind == "note" and kind(node) == DECISION


VERDICT, VERDICTS = "x-hive-verdict", "x-hive-verdicts"  # where a note stands; on a topic, the verdicts it takes, in order


def verdict(node: Node) -> str:
    """Where it stands, one word or a few (promising, confirmed): one at a time, and its change is a change of claim."""
    return str(node.metadata.get(VERDICT) or "")


def headline(node: Node) -> str:
    """Its one line beside the title (the numbers, where the title is the claim): '' when it only repeats them."""
    said, text = " ".join(node.description.split()), " ".join(node.content.split())
    plain = said.removesuffix("…")
    words, titled = re.findall(r"\w+", plain.lower()), set(re.findall(r"\w+", node.title.lower()))
    again = len(words) and sum(w in titled for w in words) / len(words) >= 0.6  # the title in other words
    return "" if not said or said == node.title or text.startswith(plain) or node.title.startswith(plain) or again else said


SNAPSHOT = "x-hive-snapshot"  # {by, at, note}: true then, so what it is based on is not checked any more
REMIND, REMIND_AT = "x-hive-remind", "x-hive-remind-at"  # how long until it asks again (`3m`), and when
DEFERRED = "x-hive-deferred"  # {why, until, by, at}: to review, but not before `until`, for `why`


def is_snapshot(node: Node) -> bool:
    return bool(node.metadata.get(SNAPSHOT))


def is_new(node: Node) -> bool:
    """Written by an agent and not yet kept by a person."""
    by = str(node.metadata.get("by") or "")
    return bool(by) and not okf.is_human(by) and not any(
        okf.is_human(str(e.get("by", ""))) for e in node.metadata.get("verified", []))


def kind(node: Node) -> str:
    if node.kind == "topic":
        return TOPIC
    if is_todo(node):
        if is_decision(node):
            return DECIDED
        return TODO_KIND
    if (said := node.metadata.get(KIND)) in KINDS:
        return str(said)
    if based_on(node):
        return DECISION
    return FINDING if has_source(node) else NOTE


def same_kind(a: Node, b: Node) -> bool:
    groups = {DECIDED: DECISION}
    return groups.get(kind(a), kind(a)) == groups.get(kind(b), kind(b))


def tags(node: Node) -> list[str]:
    return sorted(node.labels - set(STATES))


def deferred(node: Node, at: str = "") -> dict[str, str] | None:
    """Left for later with a reason, until a date: what it says, while that date has not come."""
    said = node.metadata.get(DEFERRED)
    if not isinstance(said, dict) or not said.get("until"):
        return None
    try:
        due = datetime.fromisoformat(okf.instant(str(said["until"])).replace("Z", "+00:00"))
        here = datetime.fromisoformat((at or now()).replace("Z", "+00:00"))
    except ValueError:
        return None
    return {k: str(v) for k, v in said.items()} if here < due.astimezone(UTC) else None


def is_old(node: Node, at: str = "") -> bool:
    """Getting old: the time it was to hold for has run out, so it asks again."""
    when = str(node.metadata.get(REMIND_AT) or "")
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


def to_read(node: Node) -> bool:
    """A to-do with an address, still open: a page to read."""
    return is_open(node) and bool(node.metadata.get("resource"))


def contradicting(nodes: list[Node]) -> dict[str, set[str]]:
    """Each note and the notes that cannot hold with it, whichever of the two says so."""
    found: dict[str, set[str]] = {}
    for node in nodes:
        for link in node.links:
            if link.rel == CONTRADICTS:
                found.setdefault(node.address, set()).add(link.to)
                found.setdefault(link.to, set()).add(node.address)
    return found


def _said(text: str, todo: bool) -> str:
    """What is compared of a text: a to-do by its first line, as by its title."""
    return (text.strip().splitlines() or [""])[0] if todo else text


def alike(root: Path, text: str, todo: bool = False) -> set[str] | None:
    """The notes worth comparing a text with (`similar`, `opposite`): those that share its words, from the hive's
    index, not every note; None when the index cannot say."""
    return index.alike(root, _said(text, todo))


def _closest(nodes: list[Node], text: str, todo: bool, skip: set[str] | None, against: bool,
             among: set[str] | None) -> Node | None:
    said = _said(text, todo)
    apart = SIDES if against else frozenset()  # what two opposite claims differ by: not held against their likeness
    mine = terms(said) - apart
    if not mine:
        return None
    best, score = None, SAME if len(mine) >= 3 else 1.0  # a short one: only the same words
    for node in current(nodes):
        if (among is not None and node.address not in among) or node.address in (skip or set()) \
                or node.kind == "topic" or is_todo(node) != todo:
            continue
        head = node.title.rstrip("…")  # cut from the text, most often: not counted twice
        has = node.title if todo else node.content if node.content.lstrip("# ").startswith(head) else f"{head}\n{node.content}"
        texts = [(node.title if todo else f"{node.title}\n{node.content}", has)]
        if against:  # the claim is in its title, whatever its text goes on to say
            texts.append((node.title, node.title))
        for words, claim in texts:
            same = likeness(mine, terms(words) - apart)
            if same >= score and opposed(said.strip(), claim.strip()) == against:
                best, score = node, same
    return best


def similar(nodes: list[Node], text: str, todo: bool = False, skip: set[str] | None = None,
            among: set[str] | None = None) -> Node | None:
    """The note that says this already; one that says the opposite in the same words is not it (`opposite`).
    `among`: only these notes (`alike`), every one otherwise."""
    return _closest(nodes, text, todo, skip, against=False, among=among)


def opposite(nodes: list[Node], text: str, todo: bool = False, skip: set[str] | None = None,
             among: set[str] | None = None) -> Node | None:
    """The note that has the same words and seems to say otherwise."""
    return _closest(nodes, text, todo, skip, against=True, among=among)
