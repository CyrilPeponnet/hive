"""How an item reads in one line, the same for people and agents."""

import re
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property

from hive.core.commands import AGENT
from hive.core.store import Node, handles, now, replacements
from hive.model import items
from hive.tracking import remote
from hive.tracking.review import AFTER, CHANGED, MERGED, OLD, Review

WIDTH = 12
MARKS = {items.TODO_KIND: "○"}


def age(stamp: str, at: str = "") -> str:
    if not stamp:
        return ""
    try:
        then = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        here = datetime.fromisoformat((at or now()).replace("Z", "+00:00"))
    except ValueError:
        return ""
    seconds = max(0, int((here - then).total_seconds()))
    for size, unit in ((86400 * 30, "month"), (86400 * 7, "week"), (86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'s' * (count != 1)} ago"
    return "just now"


def short(text: str, limit: int = 90) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def titled(title: str, limit: int = 90) -> str:
    """A title in a list: whole for an agent, which reads the title as the claim; cut to fit a terminal's line."""
    return " ".join(title.split()) if AGENT.get() else short(title, limit)


@dataclass
class Names:
    nodes: list[Node]

    def __post_init__(self) -> None:
        self.ids = handles(self.nodes)
        self.by_address = {node.address: node for node in self.nodes}

    @cached_property
    def contradicting(self) -> dict[str, set[str]]:
        return items.contradicting(self.nodes)

    @cached_property
    def replaced(self) -> dict[str, str]:
        return replacements(self.nodes)

    def ref(self, address: str) -> str:
        return f"[{self.ids.get(address, address)}]"

    def title(self, address: str) -> str:
        if remote.is_external(address):
            return remote.parse(address)[0].label() if _parses(address) else address
        node = self.by_address.get(address)
        return (f"{node.title}/" if node.kind == "topic" else node.title) if node else address

    def named(self, address: str) -> str:
        return self.title(address) if remote.is_external(address) else f"{self.title(address)} {self.ref(address)}"


def _parses(address: str) -> bool:
    try:
        remote.parse(address)
    except Exception:  # noqa: BLE001
        return False
    return True


def mark(node: Node, flag: str = "") -> str:
    if flag in (CHANGED, AFTER, MERGED):
        return "!"
    if flag == OLD:
        return "⏱"
    if items.is_ruled_out(node):
        return "✗"
    if items.is_done(node) and items.kind(node) != items.DECIDED:
        return "✓"
    if items.is_open(node) and node.metadata.get("resource"):
        return "↗"
    return MARKS.get(items.kind(node), "")


def rests(node: Node, names: Names, limit: int = 2) -> str:
    targets = items.based_on(node) or [*items.source_links(node)]
    said = [] if items.based_on(node) else items.said_sources(node)
    shown = [names.named(t) for t in targets] + [short(re.sub(r"^https?://(www\.)?", "", s).rstrip("/"), 40) for s in said]
    if not shown:
        return ""
    extra = f" +{len(shown) - limit}" if len(shown) > limit else ""
    return " ← " + ", ".join(shown[:limit]) + extra


def line(node: Node, names: Names, review: Review | None = None, with_rests: bool = True, whole: bool = False) -> str:
    """`whole`: its title as written, however long: where the note is read, not listed."""
    flag = review.flagged(node.address) if review else ""
    sign = mark(node, flag)
    stands, numbers = items.verdict(node), items.headline(node)
    text = (f"{sign + ' ' if sign else ''}{stands + ': ' if stands else ''}"
            f"{' '.join(node.title.split()) if whole else titled(node.title)}"
            f"{' — ' + titled(numbers, 60) if numbers else ''} {names.ref(node.address)}")
    if with_rests:
        text += rests(node, names)
    result = str(node.metadata.get("result") or "")
    if result:
        text += f" → {short(result, 70)}"
    return text


def block(label: str, rows: list[str]) -> list[str]:
    return [f"{(label if i == 0 else ''):<{WIDTH}} {row}" for i, row in enumerate(rows)]


def columns(name: str, said: str, counts: str, width: int = 12, said_width: int = 40) -> str:
    said = short(said.split("\n")[0], said_width) if said else ""
    return f"{name:<{width}} {said:<{said_width}} {counts}" if said else f"{name:<{width}} {counts}"
