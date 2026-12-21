"""Change propagation: which items are based on a version of something that moved.

A `based-on` or `source` link carries `seen`, the version of its target it was last
reviewed against, and who reviewed it, when, and why. The dependent is **to
review** when the target's title or body has changed since that version.

What this can say, and what it cannot: "same" means the target is still
the version someone reviewed. It does not mean the dependent is still true —
the world may have moved without anyone editing the target, and a dependency
nobody recorded is not checked at all.

A dependency on an item another one has since **replaced** (`supersedes`)
is to review too, against the replacement: the knowledge it rested on is no
longer the current one. Keeping it moves the dependency onto the
replacement.

Only the title and the body are compared, never the rest of the frontmatter.
Keeping a dependency rewrites the dependent's own frontmatter (its pins), and if
that counted as a change, keeping B after C changed would put everything based
on B to review without B's knowledge having moved at all.
"""

import difflib
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from hive.core import git
from hive.core.store import (
    BASED_ON,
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
from hive.model import items
from hive.tracking import evidence as evidence_files
from hive.tracking import remote, textlinks

SAME, CHANGED, NOT_TRACKED, DELETED = "same", "changed", "not-tracked", "deleted"
UNREACHABLE = "unreachable"  # in another hive that cannot be fetched right now
REPLACED = "replaced"  # another item has replaced it since
# Not a state `check` returns: the same, but based on something itself to review,
# worked out by `hive.tracking.review` from the whole graph.
AFTER = "after"

#: What each state is called wherever a person or an agent reads it, as the page says it. Plain
#: about what is known: the "same" as when someone looked, not "true".
LABEL = {
    SAME: "same",
    CHANGED: "changed",
    NOT_TRACKED: "not tracked",
    DELETED: "deleted",
    UNREACHABLE: "can't reach",
    AFTER: "to review",
    REPLACED: "replaced",
}


@dataclass
class Dependency:
    """One `based-on` or `source` edge and where it stands."""

    dependent: str
    target: str
    seen: str
    state: str  # same | changed | not-tracked | deleted | unreachable | replaced (| after, from tracking.review)
    diff: str = ""  # what changed in the target since `seen` (or what replaces it says), when changed or replaced
    reviewed: str = ""  # when it was last reviewed
    by: str = ""  # by whom
    evidence: str = ""  # on what grounds
    replaced_by: str = ""  # the item that replaces the target now, when replaced
    said: str = ""  # what happened to it in other words, when there are some: "moved to …", "deleted in …"
    quiet: str = ""  # a whole file changed elsewhere than what the item names: why it does not need you

    def label(self, state: str = "") -> str:
        """Its state as people read it: "changed", "moved to hive/cli/main.py and changed"."""
        state = state or self.state
        return self.said if self.said and state == self.state else LABEL.get(state, state)


def said(node: Node) -> str:
    """What a note says, as compared and shown when it changes: its text, after its title when the text does not
    start with it (a note of one line is its title), and where it stands, its verdict. Not its headline: the
    numbers of the day, which a pass rewrites."""
    text = node.content.strip()
    said = text if text.startswith(node.title.removesuffix("…")) else f"# {node.title}\n\n{text}"
    return f"{said}\n\nVerdict: {stands}" if (stands := items.verdict(node)) else said


def _body(text: str, address: str) -> str:
    return said(Node.from_text(address, text))


_THEN: dict[tuple[str, str, str], tuple[str | None, float]] = {}
_THEN_MOST = 50_000  # versions kept in a process: a hive's dependencies, many times over
_MISSING_FOR = 60.0  # seconds a version git has not is taken as missing: a sync can bring it


def _said_then(root: Path, seen: str, address: str) -> str | None:
    """What an item said at the version `seen`, or None when that commit or file is not there. A commit and a path
    never change, so each is read from git and parsed once: every read checks every dependency of the hive."""
    key = (str(root), seen, address)
    said, at = _THEN.get(key, (None, -_MISSING_FOR))
    if said is None and time.monotonic() - at >= _MISSING_FOR:
        text = git.show(seen, f"{address}.md", cwd=root)
        said = None if text is None else _body(text, address)
        if len(_THEN) >= _THEN_MOST:
            del _THEN[next(iter(_THEN))]
        _THEN[key] = (said, time.monotonic())
    return said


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
            return Dependency(dependent, link.to, "", NOT_TRACKED)
        now = remote.show(where, latest)
        if now is None:
            return Dependency(dependent, link.to, link.seen, DELETED)
        then = remote.show(where, link.seen)
    except remote.RemoteError as error:
        return Dependency(dependent, link.to, link.seen, UNREACHABLE, diff=str(error))
    if then is None:
        return Dependency(dependent, link.to, link.seen, CHANGED, diff="(the version it was checked against is gone)")
    old, new = _body(then, link.to), _body(now, link.to)
    if old == new:
        return Dependency(dependent, link.to, link.seen, SAME)
    label = where.label()
    return Dependency(
        dependent, link.to, link.seen, CHANGED, diff=_diff(label, old, new, link.seen[:12], latest[:12])
    )


def _check_link(root: Path, dependent: str, link: Link, replaced: dict[str, str],
                find: Callable[[str], Node | None]) -> Dependency:
    if remote.is_external(link.to):
        return _check_external(dependent, link)
    target = find(link.to)
    if target is None:
        return Dependency(dependent, link.to, link.seen, DELETED)
    if not link.seen:
        return Dependency(dependent, link.to, "", NOT_TRACKED)
    if link.seen == PENDING:  # recorded in a batch: as it is now inside it, not reviewed once outside
        return Dependency(dependent, link.to, "", SAME if in_batch(root) else NOT_TRACKED)
    # Where the target was at the reviewed version: it may have moved since
    old = _said_then(root, link.seen, link.seen_path or link.to)
    if link.to in replaced:
        # Show what the replacement says against what was reviewed
        now = find(replaced[link.to])
        new = said(now) if now is not None else ""
        diff = "\n".join(difflib.unified_diff(
            (old or "").splitlines(), new.splitlines(), lineterm="",
            fromfile=f"{link.to} @ {link.seen}", tofile=f"{replaced[link.to]} @ now",
        ))
        return Dependency(dependent, link.to, link.seen, REPLACED, diff=diff, replaced_by=replaced[link.to])
    if old is None:
        # The pin points at a commit or a path that is not there (rewritten
        # history). Not knowing is not the same as agreeing.
        return Dependency(dependent, link.to, link.seen, CHANGED, diff="(the version it was checked against is gone)")
    new = said(target)
    if old == new or textlinks.without_paths(old) == textlinks.without_paths(new):
        # The same words: a link's path changes when what it points to moves, and that says nothing new
        return Dependency(dependent, link.to, link.seen, SAME)
    return Dependency(dependent, link.to, link.seen, CHANGED, diff=_diff(link.to, old, new, link.seen, "now"))


def check(root: Path, node: Node, replaced: dict[str, str] | None = None,
          find: Callable[[str], Node | None] | None = None) -> list[Dependency]:
    """The state of every dependency one node declares, with who last reviewed it. `find`: an item by its address,
    from the nodes already read (each one read from its file otherwise)."""
    if replaced is None:
        replaced = replacements(iter_nodes(root))
    find = find or (lambda address: load(root, address))
    found = []
    for link in node.links:
        if link.rel not in TRACKED:
            continue
        dep = _check_link(root, node.address, link, replaced, find)
        dep.reviewed, dep.by, dep.evidence = link.reviewed, link.by, link.evidence
        found.append(dep)
    # The files its evidence names: a dependency on each, pinned when it was written. One
    # in a repository that is not on this machine is not checked here (hive.evidence).
    for item in evidence_files.check(node):
        if item.state:
            found.append(Dependency(
                node.address, item.name, str(item.pin["blob"])[:12], item.state, diff=item.diff,
                reviewed=str(item.pin.get("at", "")), by=str(item.pin.get("by", "")), said=item.said, quiet=item.quiet,
            ))
    return found


def under(nodes: list[Node], addresses: set[str]) -> set[str]:
    """These items and everything they are based on or come from, however deep."""
    by_address = {node.address: node for node in nodes}
    seen, queue = set(addresses), list(addresses)
    while queue:
        node = by_address.get(queue.pop())
        new = {link.to for link in node.links if link.rel in TRACKED} - seen if node else set()
        seen |= new
        queue += new
    return seen


def check_all(root: Path, among: set[str] | None = None) -> list[Dependency]:
    """The state of every dependency in the hive, except those of replaced items: they are history. `among`: only
    what these items rest on, however deep (each one costs git a look)."""
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    wanted = None if among is None else under(nodes, among)
    by_address = {node.address: node for node in nodes}
    find = lambda address: by_address.get(address) or load(root, address)  # noqa: E731 - not a node: from its file
    return [dep for node in nodes if node.address not in replaced and (wanted is None or node.address in wanted)
            for dep in check(root, node, replaced, find)]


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
    root: Path, dependent: str, target: str, trigger: str = "", evidence: str = "", rel: str = BASED_ON
) -> bool:
    """Record that `dependent` is based on `target` (or has it as a source) as it is now.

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
            raise HiveError(f"{target} has been replaced by {replaced[target]}: base it on that instead")
        if node.link_to(target, rel):
            return False
        if any(address == target for address, _ in impact(root, dependent)):
            raise HiveError(f"{target} is already based on {dependent} — that would be a cycle")
        link = Link(to=target, rel=rel)
        link.mark_reviewed(pin_now(root), trigger, evidence)  # in a batch: its commit, once made
        node.links.append(link)
        target_node = load(root, target)
        title = target_node.title if target_node else target
        message = format_commit(
            "depend", f"{node.title} is based on {title}", trigger, evidence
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
        message = format_commit("depend", f"{node.title} is based on {label}", trigger, evidence)
        save(root, node, message)
        return True


def confirm(
    root: Path, dependent: str, target: str | None = None, trigger: str = "", evidence: str = ""
) -> list[str]:
    """Keep `dependent`: record that it was reviewed against its targets as they are now.

    This is a record that someone looked, by whom and why — not a proof that
    the dependent is right.

    A dependency on an item that has been replaced moves onto the
    replacement: keeping it after what replaced it is what makes the
    dependent current again.

    Args:
        root: The hive.
        dependent: The item that was reviewed.
        target: One thing it is based on (or what replaced it), or None for every
            one that is to review.
        trigger: Who kept it.
        evidence: The note they gave: what they checked or changed.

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
            raise HiveError(f"{dependent} is not based on {target}")
        pin = pin_now(root)
        repinned: list[str] = []
        for link in node.links:
            dep = found.get(link.to)
            if link.rel not in TRACKED or dep is None or dep.state in (SAME, DELETED):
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
            if evidence_files.is_target(name) and dep.state in (CHANGED, DELETED) and target in (None, name)
        }, trigger)
        # Moving onto a replacement it already relied on leaves two links to it: keep the one just reviewed
        node.links = [
            link for link in node.links
            if link.rel not in TRACKED or link.to not in repinned
            or link is max((x for x in node.links if x.rel == link.rel and x.to == link.to), key=lambda x: x.reviewed)
        ]
        if repinned:
            # OKF §5.2: keeping it is a verification event on the item kept
            node.metadata["verified"] = [*node.metadata.get("verified", []), {"by": who(trigger), "at": now()}]
            message = format_commit("keep", f"{node.title}: kept after what changed", trigger, evidence)
            save(root, node, message)
        return repinned
