"""Change propagation: which items rely on a version of something that moved.

A `depends-on` link carries `seen`, the version of its target it was last
reviewed against, and who reviewed it, when, and why. The dependent **needs
review** when the target's body has changed since that version.

What this can say, and what it cannot: "unchanged" means the target is still
the version someone reviewed. It does not mean the dependent is still true —
the world may have moved without anyone editing the target, and a dependency
nobody recorded is not checked at all.

A dependency on an item another one has since **replaced** (`supersedes`)
needs review too, against the replacement: the knowledge it rested on is no
longer the current one. Confirming it moves the dependency onto the
replacement.

Only the body is compared, never the frontmatter. Confirming a dependency
rewrites the dependent's own frontmatter (its pins), and if that counted as a
change, confirming B against C would mark everything that depends on B stale
without B's knowledge having moved at all.
"""

import difflib
from dataclasses import dataclass
from pathlib import Path

from hive.core import git
from hive.core.store import (
    DEPENDS_ON,
    PENDING,
    TRACKED,
    HiveError,
    Link,
    Node,
    format_commit,
    in_batch,
    iter_nodes,
    load,
    now,
    pin_now,
    replacements,
    save,
    settle,
    who,
    writer,
)
from hive.tracking import evidence as evidence_files
from hive.tracking import remote, textlinks

FRESH, STALE, UNPINNED, MISSING = "fresh", "stale", "unpinned", "missing"
UNREACHABLE = "unreachable"  # in another hive that cannot be fetched right now
REPLACED = "replaced"  # another item has replaced it since
# Not a state `check` returns: an unchanged dependency on something that itself
# is to check, worked out by `hive.review` from the whole graph.
UPSTREAM = "upstream"

#: What each state is called wherever a person or an agent reads it. Plain
#: about what is known: "unchanged" since someone checked it, not "fresh".
LABEL = {
    FRESH: "unchanged",
    STALE: "changed",
    UNPINNED: "not checked",
    MISSING: "missing",
    UNREACHABLE: "unreachable",
    UPSTREAM: "to check",
    REPLACED: "replaced",
}


@dataclass
class Dependency:
    """One `depends-on` edge and where it stands."""

    dependent: str
    target: str
    seen: str
    state: str  # fresh | stale | unpinned | missing | unreachable | replaced (| upstream, from hive.review)
    diff: str = ""  # what changed in the target since `seen` (or what replaces it says), when stale or replaced
    reviewed: str = ""  # when it was last reviewed
    by: str = ""  # by whom
    evidence: str = ""  # on what grounds
    replaced_by: str = ""  # the item that replaces the target now, when replaced
    said: str = ""  # what happened to it in other words, when there are some: "moved to …", "deleted in …"

    def label(self, state: str = "") -> str:
        """Its state as people read it: "changed", "moved to hive/cli/main.py and changed"."""
        state = state or self.state
        return self.said if self.said and state == self.state else LABEL.get(state, state)


def _said(node: Node) -> str:
    if node.kind == "link":  # reading a source adds what it said: the source itself did not change
        return node.content.split("\n\n**Result.** ")[0].strip()
    return node.content.strip()


def _body(text: str) -> str:
    return _said(Node.from_text("x", text))


def _diff(target: str, old: str, new: str, was: str, now: str) -> str:
    return "\n".join(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=f"{target} @ {was}",
            tofile=f"{target} @ {now}",
            lineterm="",
        )
    )


def _check_external(dependent: str, link: Link) -> Dependency:
    """A dependency on an item in another hive: compare it at the pin and at its branch now."""
    try:
        where, _ = remote.parse(link.to)
        latest = remote.head(where)
        if not link.seen:
            return Dependency(dependent, link.to, "", UNPINNED)
        now = remote.show(where, latest)
        if now is None:
            return Dependency(dependent, link.to, link.seen, MISSING)
        then = remote.show(where, link.seen)
    except remote.RemoteError as error:
        return Dependency(dependent, link.to, link.seen, UNREACHABLE, diff=str(error))
    if then is None:
        return Dependency(dependent, link.to, link.seen, STALE, diff="(the version it was checked against is gone)")
    old, new = _body(then), _body(now)
    if old == new:
        return Dependency(dependent, link.to, link.seen, FRESH)
    label = where.label()
    return Dependency(
        dependent, link.to, link.seen, STALE, diff=_diff(label, old, new, link.seen[:12], latest[:12])
    )


def _check_link(root: Path, dependent: str, link: Link, replaced: dict[str, str]) -> Dependency:
    if remote.is_external(link.to):
        return _check_external(dependent, link)
    target = load(root, link.to)
    if target is None:
        return Dependency(dependent, link.to, link.seen, MISSING)
    if not link.seen:
        return Dependency(dependent, link.to, "", UNPINNED)
    if link.seen == PENDING:  # recorded in a batch: as it is now inside it, not reviewed once outside
        return Dependency(dependent, link.to, "", FRESH if in_batch(root) else UNPINNED)
    # Where the target was at the reviewed version: it may have moved since
    then = git.show(link.seen, f"{link.seen_path or link.to}.md", cwd=root)
    if link.to in replaced:
        # Show what the replacement says against what was reviewed
        now = load(root, replaced[link.to])
        old = _body(then) if then is not None else ""
        new = now.content.strip() if now is not None else ""
        diff = "\n".join(difflib.unified_diff(
            old.splitlines(), new.splitlines(), lineterm="",
            fromfile=f"{link.to} @ {link.seen}", tofile=f"{replaced[link.to]} @ now",
        ))
        return Dependency(dependent, link.to, link.seen, REPLACED, diff=diff, replaced_by=replaced[link.to])
    if then is None:
        # The pin points at a commit or a path that is not there (rewritten
        # history). Not knowing is not the same as agreeing.
        return Dependency(dependent, link.to, link.seen, STALE, diff="(the version it was checked against is gone)")
    old, new = _body(then), _said(target)
    if old == new or textlinks.without_paths(old) == textlinks.without_paths(new):
        # The same words: a link's path changes when what it points to moves, and that says nothing new
        return Dependency(dependent, link.to, link.seen, FRESH)
    return Dependency(dependent, link.to, link.seen, STALE, diff=_diff(link.to, old, new, link.seen, "now"))


def check(root: Path, node: Node, replaced: dict[str, str] | None = None) -> list[Dependency]:
    """The state of every dependency one node declares, with who last reviewed it."""
    if replaced is None:
        replaced = replacements(iter_nodes(root))
    found = []
    for link in node.links:
        if link.rel not in TRACKED:
            continue
        dep = _check_link(root, node.address, link, replaced)
        dep.reviewed, dep.by, dep.evidence = link.reviewed, link.by, link.evidence
        found.append(dep)
    # The files its evidence names: a dependency on each, pinned when it was written. One
    # in a repository that is not on this machine is not checked here (hive.evidence).
    for item in evidence_files.check(node):
        if item.state:
            found.append(Dependency(
                node.address, item.name, str(item.pin["blob"])[:12], item.state, diff=item.diff,
                reviewed=str(item.pin.get("at", "")), by=str(item.pin.get("by", "")), said=item.said,
            ))
    return found


def check_all(root: Path) -> list[Dependency]:
    """The state of every dependency in the hive, except those of replaced items: they are history."""
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    return [dep for node in nodes if node.address not in replaced for dep in check(root, node, replaced)]


def dependents(root: Path, target: str) -> list[Node]:
    """Current nodes that declare a dependency on `target` (a replaced one is history)."""
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    return [
        node
        for node in nodes
        if node.address not in replaced and any(link.rel in TRACKED and link.to == target for link in node.links)
    ]


def impact(root: Path, target: str) -> list[tuple[str, int]]:
    """Everything that depends on `target`, directly or through others.

    Returns:
        (address, depth) pairs, breadth first; depth 1 is a direct dependent.
    """
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    reverse: dict[str, list[str]] = {}
    for node in nodes:
        if node.address in replaced:
            continue
        for link in node.links:
            if link.rel in TRACKED:
                reverse.setdefault(link.to, []).append(node.address)
    seen = {target}
    queue = [(target, 0)]
    found: list[tuple[str, int]] = []
    while queue:
        address, depth = queue.pop(0)
        for dependent in sorted(reverse.get(address, [])):
            if dependent not in seen:
                seen.add(dependent)
                found.append((dependent, depth + 1))
                queue.append((dependent, depth + 1))
    return found


def depend(
    root: Path, dependent: str, target: str, trigger: str = "", evidence: str = "", rel: str = DEPENDS_ON
) -> bool:
    """Record that `dependent` relies on `target` as it is now.

    An existing dependency is left alone, pin included: reading a node again
    is not the same as having brought the work back in line with it.

    Returns:
        True if a new dependency was recorded.
    """
    if dependent == target:
        raise HiveError("a node cannot depend on itself")
    if remote.is_external(target):
        return _depend_external(root, dependent, target, trigger, evidence, rel)
    with writer(root):
        settle(root)
        node = load(root, dependent)
        if node is None or load(root, target) is None:
            raise HiveError(f"both nodes must exist: {dependent}, {target}")
        replaced = replacements(iter_nodes(root))
        if target in replaced:
            raise HiveError(f"{target} has been replaced by {replaced[target]}: rely on that instead")
        if node.link_to(target, rel):
            return False
        if any(address == target for address, _ in impact(root, dependent)):
            raise HiveError(f"{target} already depends on {dependent} — that would be a cycle")
        link = Link(to=target, rel=rel)
        link.mark_reviewed(pin_now(root), trigger, evidence)  # in a batch: its commit, once made
        node.links.append(link)
        target_node = load(root, target)
        title = target_node.title if target_node else target
        message = format_commit(
            "depend", f"{node.title} relies on {title}", trigger, evidence
        )
        save(root, node, message)
        return True


def external_link(target: str, rel: str) -> Link:
    """A link to an item in another hive, pinned to the commit it is read at now.

    Fails, rather than recording a link that leads nowhere, when the item
    cannot be fetched.
    """
    where, sha, _ = remote.fetch(target)
    return Link(to=where.url(), rel=rel, seen=sha)


def _depend_external(root: Path, dependent: str, target: str, trigger: str, evidence: str, rel: str) -> bool:
    link = external_link(target, rel)  # fetch before taking the lock: it can be slow
    with writer(root):
        settle(root)
        node = load(root, dependent)
        if node is None:
            raise HiveError(f"no node {dependent}")
        if node.link_to(link.to, rel):
            return False
        link.mark_reviewed(link.seen, trigger, evidence)
        node.links.append(link)
        label = remote.parse(link.to)[0].label()
        message = format_commit("depend", f"{node.title} relies on {label}", trigger, evidence)
        save(root, node, message)
        return True


def confirm(
    root: Path, dependent: str, target: str | None = None, trigger: str = "", evidence: str = ""
) -> list[str]:
    """Record that `dependent` was reviewed against its targets as they are now.

    This is a record that someone looked, by whom and why — not a proof that
    the dependent is right.

    A dependency on an item that has been replaced moves onto the
    replacement: reviewing it against what replaced it is what makes the
    dependent current again.

    Args:
        root: The hive.
        dependent: The item that was reviewed.
        target: One thing it relies on (or what replaced it), or None for every
            one that needs review.
        trigger: Who reviewed it.
        evidence: What they checked or changed.

    Returns:
        The targets it was reviewed against (for a replaced one, its replacement).
    """
    with writer(root):
        settle(root)
        node = load(root, dependent)
        if node is None:
            raise HiveError(f"no node {dependent}")
        found = {dep.target: dep for dep in check(root, node)}
        if target is not None and target not in found and evidence_files.target(target) in found:
            target = evidence_files.target(target)  # a file its evidence names, given by its path
        if target is not None and not any(target in (t, d.replaced_by) for t, d in found.items()):
            raise HiveError(f"{dependent} does not depend on {target}")
        pin = pin_now(root)
        repinned: list[str] = []
        for link in node.links:
            dep = found.get(link.to)
            if link.rel not in TRACKED or dep is None or dep.state in (FRESH, MISSING):
                continue
            if target is None or target in (link.to, dep.replaced_by):
                if dep.state == REPLACED:
                    link.to, link.seen_path = dep.replaced_by, ""
                # An item in another hive is pinned to that hive's commit, not ours
                version = remote.head(remote.parse(link.to)[0]) if remote.is_external(link.to) else pin
                link.mark_reviewed(version, trigger, evidence)
                repinned.append(link.to)
        # The files its evidence names, pinned again as they are now (a file that is gone loses its pin)
        repinned += evidence_files.repin(node, {
            name for name, dep in found.items()
            if evidence_files.is_target(name) and dep.state in (STALE, MISSING) and target in (None, name)
        }, trigger)
        # Moving onto a replacement it already relied on leaves two links to it: keep the one just reviewed
        node.links = [
            link for link in node.links
            if link.rel not in TRACKED or link.to not in repinned
            or link is max((x for x in node.links if x.rel == link.rel and x.to == link.to), key=lambda x: x.reviewed)
        ]
        if repinned:
            # OKF §5.2: the review is a verification event on the item reviewed
            node.metadata["verified"] = [*node.metadata.get("verified", []), {"by": who(trigger), "at": now()}]
            message = format_commit(
                "check",
                f"{node.title}: checked against what changed",
                trigger,
                evidence,
            )
            save(root, node, message)
        return repinned
