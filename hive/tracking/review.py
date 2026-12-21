"""To review: what changed under an item (source changed), what comes after one to review, what is getting old,
what a merge kept two versions of (`@merge-conflict`), and what has no source (source unknown).

None of this says whether anything is true: "the same" means someone looked at that version, and nothing recorded
has moved since.
"""

from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path

from hive.core import okf
from hive.core.store import Node, iter_nodes, replacements
from hive.model import items
from hive.tracking import deps, evidence, remote

#: Why an item is to review: what it is based on changed, it comes after one that did, it is getting old, or a
#: merge kept two versions of it (hive.core.merge)
CHANGED, AFTER, OLD, MERGED = "changed", "after", "old", "merged"
WORDS = {CHANGED: "source changed", AFTER: "after", OLD: "getting old", MERGED: "two versions kept by a merge"}
MERGE_LABEL = "merge-conflict"  # hive.core.merge.LABEL
ATTENTION = (deps.CHANGED, deps.DELETED, deps.NOT_TRACKED, deps.UNREACHABLE, deps.REPLACED)


def based_on_it(count: int) -> str:
    """How many notes are based on something: "2 notes based on it"."""
    return f"{count} note{'s' * (count != 1)} based on it"


def sourced(node: Node) -> bool:
    return items.has_source(node) or bool(items.based_on(node))


def is_claim(node: Node) -> bool:
    return items.kind(node) in (items.NOTE, items.FINDING)


@dataclass
class Review:
    found: list[deps.Dependency] = field(default_factory=list)
    changed: set[str] = field(default_factory=set)
    elsewhere: dict[str, str] = field(default_factory=dict)  # changed only elsewhere in a whole file: why it is quiet
    after: set[str] = field(default_factory=set)
    old: set[str] = field(default_factory=set)
    merged: set[str] = field(default_factory=set)
    unknown_source: dict[str, str] = field(default_factory=dict)
    used_by: dict[str, int] = field(default_factory=dict)
    deferred: dict[str, dict[str, str]] = field(default_factory=dict)  # to review later, with why: not now

    def state(self, dep: deps.Dependency) -> str:
        if dep.state == deps.SAME and (dep.target in self.changed or dep.target in self.after):
            return deps.AFTER
        return dep.state

    def attention(self) -> list[deps.Dependency]:
        return [dep for dep in self.found if dep.state in ATTENTION]

    # Asked of one item at a time, of every item a page shows: what follows is worked out once, once the review is
    # made (`review`), and kept.

    @cached_property
    def _of(self) -> dict[str, list[deps.Dependency]]:
        found: dict[str, list[deps.Dependency]] = {}
        for dep in self.found:
            found.setdefault(dep.dependent, []).append(dep)
        return found

    @cached_property
    def _roots(self) -> dict[str, set[str]]:
        return {}

    @cached_property
    def _behind(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for other in sorted(self.after):
            for root in self.roots(other):
                found.setdefault(root, []).append(other)
        return found

    def for_item(self, address: str) -> list[deps.Dependency]:
        return list(self._of.get(address, []))

    def basis(self, address: str) -> set[str]:
        seen: set[str] = set()
        queue = [address]
        while queue:
            for dep in self._of.get(queue.pop(), []):
                if dep.target not in seen:
                    seen.add(dep.target)
                    queue.append(dep.target)
        seen.discard(address)
        return seen

    def roots(self, address: str) -> set[str]:
        """What an item after one to review comes after: the items under it whose own source changed."""
        if address not in self._roots:
            self._roots[address] = self.basis(address) & self.changed
        return self._roots[address]

    def behind(self, address: str) -> list[str]:
        """The items after this one: they clear once it is kept."""
        return list(self._behind.get(address, []))

    def causes(self, addresses: list[str]) -> list[str]:
        """The ones to review to show: an item after another folds under it, when that one is shown."""
        shown = set(addresses)
        return [a for a in addresses if self.flagged(a) and not (a in self.after and self.roots(a) & shown)]

    def what_changed(self, address: str) -> list[deps.Dependency]:
        """What changed under an item to review: the dependencies that make it so (only the quiet ones for an item
        changed elsewhere in the files it cites)."""
        quiet = address in self.elsewhere
        return [dep for dep in self.for_item(address) if dep.state in ATTENTION and bool(dep.quiet) == quiet]

    @staticmethod
    def cause_of(dep: deps.Dependency) -> str:
        """What changed, as one cause: a file whatever part of it is cited, an item, an item in another hive."""
        return evidence.whole(dep.target) if evidence.is_target(dep.target) else dep.target

    def groups(self, addresses: list[str]) -> dict[str, list[str]]:
        """The causes two items or more are to review for, among these, each with its items in order. An item
        goes under one only: the cause most items share."""
        found: dict[str, list[str]] = {}
        for address in addresses:
            if address in self.changed:
                for cause in dict.fromkeys(self.cause_of(dep) for dep in self.what_changed(address)):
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
        """Why it is to review: MERGED, CHANGED, AFTER or OLD; '' when it is not."""
        if address in self.merged:
            return MERGED
        if address in self.changed:
            return CHANGED
        if address in self.after:
            return AFTER
        return OLD if address in self.old else ""

    def waiting(self, address: str) -> str:
        """Why it is left for later, and until when; '' when it is not: not settled either way."""
        said = self.deferred.get(address)
        return f"not settled, left for later until {said['until'][:10]}: {said['why']}" if said else ""


def review(root: Path, nodes: list[Node] | None = None, among: set[str] | None = None) -> Review:
    """What is to review in the hive; `among`: right for these items alone, and much less to check."""
    nodes = iter_nodes(root) if nodes is None else nodes
    closed = {n.address for n in nodes if (items.is_done(n) and items.kind(n) != items.DECIDED) or items.is_snapshot(n)}
    result = Review(found=[dep for dep in deps.check_all(root, among) if dep.dependent not in closed])
    result.deferred = {n.address: said for n in nodes if (said := items.deferred(n))}
    result.changed = {dep.dependent for dep in result.found if dep.state in ATTENTION and not dep.quiet
                      and dep.dependent not in result.deferred}
    result.elsewhere = {dep.dependent: dep.quiet for dep in result.found
                        if dep.state in ATTENTION and dep.quiet and dep.dependent not in result.changed}
    grew = True
    while grew:
        grew = False
        for dep in result.found:
            if (dep.state == deps.SAME and (dep.target in result.changed or dep.target in result.after)
                    and not any(dep.dependent in held for held in (result.changed, result.after, result.deferred))):
                result.after.add(dep.dependent)
                grew = True
    for dep in result.found:
        if not remote.is_external(dep.target):
            result.used_by[dep.target] = result.used_by.get(dep.target, 0) + 1
    result.merged = {n.address for n in nodes if MERGE_LABEL in n.labels}
    replaced = replacements(nodes)
    for node in nodes:
        if node.address in replaced:
            continue
        if items.is_old(node) and node.address not in result.deferred:
            result.old.add(node.address)
        if not is_claim(node) or sourced(node):
            continue
        count = result.used_by.get(node.address, 0)
        if count:
            result.unknown_source[node.address] = based_on_it(count)
        elif node.metadata.get("by") and not okf.is_human(str(node.metadata["by"])):
            result.unknown_source[node.address] = "written by an assistant"
    return result


def day(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).strftime("%-d %b")
    except ValueError:
        return stamp[:10]


def kept_by(dep: deps.Dependency) -> str:
    who = (" by you" if okf.is_human(dep.by) else f" by {okf.shown(dep.by)}") if dep.by else ""
    return f"kept{who}" + (f", {day(dep.reviewed)}" if dep.reviewed else "") + (f": {dep.evidence}" if dep.evidence else "")
