"""What needs review, and what cannot be checked.

Hive can only check what was recorded. This module says, from one reading of
the whole hive, both halves of that honestly:

- **Needs review**: an item relies on something whose text changed since it was
  last reviewed (or that is missing, never reviewed, or out of reach).
- **Basis needs review**: an item relies, through unchanged dependencies, on an
  item that needs review. Its own dependencies look fine; what they rest on does not.
- **No source**: a claim with nothing behind it — no evidence, no file, no link
  it came from, nothing it relies on — that matters: written by an agent, or relied on
  by something else. Hive cannot tell whether such a claim was ever right. An item
  others sit under is a heading that groups them ("Competitors"), not a claim.

None of this says whether anything is *true*. "Unchanged since reviewed" means
someone looked at that version, and nothing recorded has moved since.
"""

from dataclasses import dataclass, field
from pathlib import Path

from hive.core import files, okf
from hive.core.store import DEPENDS_ON, Node, iter_nodes, replacements
from hive.model import notebook
from hive.model.project import is_project
from hive.tracking import deps, remote

ATTENTION = (deps.STALE, deps.MISSING, deps.UNPINNED, deps.UNREACHABLE, deps.REPLACED)


def sourced(node: Node) -> bool:
    """True when something says where this came from or what it rests on."""
    if node.metadata.get("evidence") or node.metadata.get("url") or files.attached(node):
        return True
    for link in node.links:
        if link.rel in (DEPENDS_ON, "evidence"):
            return True
        if link.rel == notebook.PARENT and not notebook.is_subject_address(link.to):
            return True
    return False


def is_claim(node: Node) -> bool:
    """Something that states a fact or a conclusion — not a to-do, a link, a subject or a project."""
    if is_project(node.address):
        return False
    return notebook.section(node) == "notes"


@dataclass
class Review:
    """The whole hive's standing, read once."""

    found: list[deps.Dependency] = field(default_factory=list)  # every recorded dependency
    needs: set[str] = field(default_factory=set)  # items with a dependency that needs review
    upstream: set[str] = field(default_factory=set)  # items resting on one of those
    unsourced: dict[str, str] = field(default_factory=dict)  # address → why it matters
    relied_on: dict[str, int] = field(default_factory=dict)  # address → how many rely on it

    def state(self, dep: deps.Dependency) -> str:
        """A dependency's state, with `upstream` for an unchanged one resting on a review."""
        if dep.state == deps.FRESH and dep.target in self.needs | self.upstream:
            return deps.UPSTREAM
        return dep.state

    def attention(self) -> list[deps.Dependency]:
        return [dep for dep in self.found if dep.state in ATTENTION]

    def for_item(self, address: str) -> list[deps.Dependency]:
        return [dep for dep in self.found if dep.dependent == address]

    def basis(self, address: str) -> set[str]:
        """Everything `address` relies on, directly or not (its own address excluded)."""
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


def review(root: Path, nodes: list[Node] | None = None) -> Review:
    """Read the hive once and work out what needs review and what has no source."""
    nodes = iter_nodes(root) if nodes is None else nodes
    result = Review(found=deps.check_all(root))
    result.needs = {dep.dependent for dep in result.found if dep.state in ATTENTION}

    # Through unchanged dependencies, what rests on something that needs review
    changed = True
    while changed:
        changed = False
        for dep in result.found:
            if (
                dep.state == deps.FRESH
                and dep.target in result.needs | result.upstream
                and dep.dependent not in result.needs | result.upstream
            ):
                result.upstream.add(dep.dependent)
                changed = True

    for dep in result.found:
        if not remote.is_external(dep.target):
            result.relied_on[dep.target] = result.relied_on.get(dep.target, 0) + 1
    replaced = replacements(nodes)
    heading = set(notebook.children_by_parent(nodes))  # an item others sit under groups them: a heading, not a claim
    for node in nodes:
        if not is_claim(node) or sourced(node) or node.address in replaced or node.address in heading:
            continue
        count = result.relied_on.get(node.address, 0)
        if count:
            result.unsourced[node.address] = f"relied on by {count}"
        elif notebook.by_agent(node):
            result.unsourced[node.address] = "written by an agent"
    return result


def when(stamp: str) -> str:
    """A review time as a date: 2026-11-02."""
    return stamp[:10]


def reviewed_by(dep: deps.Dependency) -> str:
    """'reviewed 2026-11-02 by agent', or 'reviewed' when the details were not recorded."""
    parts = ["reviewed"]
    if dep.reviewed:
        parts.append(when(dep.reviewed))
    if dep.by:
        parts.append(f"by {okf.shown(dep.by)}")
    return " ".join(parts)
