"""What needs you: what is to check after a change, what waits on it, what is to refresh, what has no source.

None of this says whether anything is true: "unchanged since checked" means someone looked at that
version, and nothing recorded has moved since.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from hive.core import okf
from hive.core.store import Node, iter_nodes, replacements
from hive.model import items
from hive.tracking import deps, evidence, remote

TO_CHECK, WAITS, TO_REFRESH = "to check", "waits on", "to refresh"
ATTENTION = (deps.STALE, deps.MISSING, deps.UNPINNED, deps.UNREACHABLE, deps.REPLACED)


def sourced(node: Node) -> bool:
    return items.has_source(node) or bool(items.reasons(node))


def is_claim(node: Node) -> bool:
    return items.kind(node) in (items.NOTE, items.FINDING)


@dataclass
class Review:
    found: list[deps.Dependency] = field(default_factory=list)
    needs: set[str] = field(default_factory=set)
    elsewhere: dict[str, str] = field(default_factory=dict)  # changed only elsewhere in a whole file: why it is quiet
    upstream: set[str] = field(default_factory=set)
    stale: set[str] = field(default_factory=set)
    unsourced: dict[str, str] = field(default_factory=dict)
    relied_on: dict[str, int] = field(default_factory=dict)

    def state(self, dep: deps.Dependency) -> str:
        if dep.state == deps.FRESH and dep.target in self.needs | self.upstream:
            return deps.UPSTREAM
        return dep.state

    def attention(self) -> list[deps.Dependency]:
        return [dep for dep in self.found if dep.state in ATTENTION]

    def for_item(self, address: str) -> list[deps.Dependency]:
        return [dep for dep in self.found if dep.dependent == address]

    def basis(self, address: str) -> set[str]:
        by_dependent: dict[str, list[str]] = {}
        for dep in self.found:
            by_dependent.setdefault(dep.dependent, []).append(dep.target)
        seen: set[str] = set()
        queue = [address]
        while queue:
            for target in by_dependent.get(queue.pop(), []):
                if target not in seen:
                    seen.add(target)
                    queue.append(target)
        seen.discard(address)
        return seen

    def roots(self, address: str) -> set[str]:
        """What a waiting item waits on: the items under it whose own change is to check."""
        return self.basis(address) & self.needs

    def waiting(self, address: str) -> list[str]:
        """The items that wait on this one: they clear once it is checked."""
        return sorted(other for other in self.upstream if address in self.roots(other))

    def causes(self, addresses: list[str]) -> list[str]:
        """The flagged ones to show: an item that waits folds under what it waits on, when that is shown."""
        shown = set(addresses)
        return [a for a in addresses if self.flagged(a) and not (a in self.upstream and self.roots(a) & shown)]

    def changed(self, address: str) -> list[deps.Dependency]:
        """What changed under an item to check: the dependencies that make it so (only the quiet ones for an item
        changed elsewhere in the files it cites)."""
        quiet = address in self.elsewhere
        return [dep for dep in self.for_item(address) if dep.state in ATTENTION and bool(dep.quiet) == quiet]

    @staticmethod
    def cause_of(dep: deps.Dependency) -> str:
        """What changed, as one cause: a file whatever part of it is cited, an item, an item in another hive."""
        return evidence.whole(dep.target) if evidence.is_target(dep.target) else dep.target

    def groups(self, addresses: list[str]) -> dict[str, list[str]]:
        """The causes two items or more are to check for, among these, each with its items in order. An item
        goes under one only: the cause most items share."""
        found: dict[str, list[str]] = {}
        for address in addresses:
            if address in self.needs:
                for cause in dict.fromkeys(self.cause_of(dep) for dep in self.changed(address)):
                    found.setdefault(cause, []).append(address)
        taken: set[str] = set()
        out: dict[str, list[str]] = {}
        for cause, roots in sorted(found.items(), key=lambda pair: -len(pair[1])):
            mine = [a for a in roots if a not in taken]
            if len(mine) > 1:
                out[cause] = mine
                taken.update(mine)
        return out

    def flagged(self, address: str) -> str:
        if address in self.needs:
            return TO_CHECK
        if address in self.upstream:
            return WAITS
        return TO_REFRESH if address in self.stale else ""


def review(root: Path, nodes: list[Node] | None = None) -> Review:
    nodes = iter_nodes(root) if nodes is None else nodes
    closed = {n.address for n in nodes if (items.is_done(n) and items.kind(n) != items.DECIDED) or items.is_record(n)}
    result = Review(found=[dep for dep in deps.check_all(root) if dep.dependent not in closed])
    result.needs = {dep.dependent for dep in result.found if dep.state in ATTENTION and not dep.quiet}
    result.elsewhere = {dep.dependent: dep.quiet for dep in result.found
                        if dep.state in ATTENTION and dep.quiet and dep.dependent not in result.needs}
    changed = True
    while changed:
        changed = False
        for dep in result.found:
            if (dep.state == deps.FRESH and dep.target in result.needs | result.upstream
                    and dep.dependent not in result.needs | result.upstream):
                result.upstream.add(dep.dependent)
                changed = True
    for dep in result.found:
        if not remote.is_external(dep.target):
            result.relied_on[dep.target] = result.relied_on.get(dep.target, 0) + 1
    replaced = replacements(nodes)
    for node in nodes:
        if node.address in replaced:
            continue
        if items.stale(node):
            result.stale.add(node.address)
        if not is_claim(node) or sourced(node):
            continue
        count = result.relied_on.get(node.address, 0)
        if count:
            result.unsourced[node.address] = f"{count} item{'s' * (count != 1)} rest{'s' * (count == 1)} on it"
        elif node.metadata.get("by") and not okf.is_human(str(node.metadata["by"])):
            result.unsourced[node.address] = "written by an agent"
    return result


def day(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).strftime("%-d %b")
    except ValueError:
        return stamp[:10]


def checked_by(dep: deps.Dependency) -> str:
    who = (" by you" if okf.is_human(dep.by) else f" by {okf.shown(dep.by)}") if dep.by else ""
    return f"checked{who}" + (f", {day(dep.reviewed)}" if dep.reviewed else "") + (f": {dep.evidence}" if dep.evidence else "")
