"""What changed since: a date, a span, an item (the last report), or a commit.

A reporter writing this week's report needs last week's changes, not the
whole hive; a session coming back after a fortnight needs the same. This
reads them from git, comparing the hive as it was then with the hive now,
so it sees every change — an edit, a source added, a to-do closed, a note
folded into another, a file moved, an item dropped — including those made
by hand or before Hive recorded when.

An item is listed once, under what happened to it first in this order:
dropped, added, done, edited, corroborated, moved, re-sourced; a subject's
rewritten summary has a section of its own. Changes to its pins and links
alone (a review recorded, a dependency added) are not listed: what an item
says did not change.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from hive.core import git
from hive.core.frontmatter import parse_node
from hive.core.store import HiveError, Node, clean_tag, find, iter_nodes, now
from hive.model import notebook

if TYPE_CHECKING:
    from hive.views import brief

ORDER = ("dropped", "added", "done", "edited", "corroborated", "moved", "sourced", "summary")
TITLES = {
    "dropped": "Dropped", "added": "Added", "done": "Done", "edited": "Edited",
    "corroborated": "Corroborated", "moved": "Moved", "sourced": "Source given", "summary": "Descriptions",
}
_SPAN = re.compile(r"^(\d+)\s*([dw])$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?$")


@dataclass
class Change:
    """One item, and what happened to it since."""

    kind: str  # one of ORDER
    address: str
    title: str
    when: str  # the date of its last change
    node: Node | None = None  # as it is now (None when dropped)
    before: Node | None = None  # as it was then (None when added)
    also: list[str] = field(default_factory=list)  # what else happened to it: "done", "edited", ...


@dataclass
class Changes:
    """Everything that changed since a point, and how that point was named."""

    since: str  # in words: "2026-11-14", "Weekly report [a3f2] (2026-11-14)"
    base: str  # the commit compared against
    found: list[Change] = field(default_factory=list)

    def by_kind(self) -> dict[str, list[Change]]:
        out: dict[str, list[Change]] = {kind: [] for kind in ORDER}
        for change in self.found:
            out[change.kind].append(change)
        return {kind: sorted(items, key=lambda c: (c.when, c.address)) for kind, items in out.items() if items}


def resolve(root: Path, since: str) -> tuple[str, str, str]:
    """Where `since` points: (the commit to compare with, how to say it, an item to leave out).

    `7d`, `2w`: that long ago. A date or a time: then. An item (`[a3f2]`, its
    address or a few words): when it was written, the item itself left out —
    "since the last report". A commit hash: that commit.
    """
    text = since.strip()
    if not text:
        raise HiveError("since when? Give a date (2026-11-14), a span (7d, 2w) or an item ([id] of the last report)")
    span = _SPAN.match(text)
    if span:
        days = int(span.group(1)) * (7 if span.group(2) == "w" else 1)
        stamp = (datetime.fromisoformat(now()) - timedelta(days=days)).isoformat(timespec="seconds")
        return git.last_before(stamp, root), stamp[:10], ""
    if _DATE.match(text):
        # a date is the start of that day; git would read it at this time of day
        stamp = text if len(text) > 10 else f"{text}T00:00:00"
        return git.last_before(stamp, root), text, ""
    try:
        node = find(root, text)
    except HiveError:
        node = None
    if node is not None:
        created = str(node.metadata.get("created") or "")
        if not created:
            raise HiveError(f"{node.title} does not say when it was written; give a date instead")
        return git.last_before(created, root), f"{node.title} ({created[:10]})", node.address
    commit = git.commit_of(text, root)
    if commit:
        return commit, commit[:12], ""
    raise HiveError(f"{since!r} is not a date (2026-11-14), a span (7d, 2w), an item or a commit")


def _then(root: Path, base: str, path: str) -> Node | None:
    """The item at `path` as it was at `base`; None if it was not there, or was not an item (no `type`)."""
    text = git.show(base, path, cwd=root)
    if text is None:
        return None
    try:
        if not str(parse_node(text)[0].get("type") or "").strip():
            return None
        return Node.from_text(path.removesuffix(".md"), text)
    except Exception:  # noqa: BLE001 - a file that cannot be read as an item was not one
        return None


def _said(node: Node) -> str:
    """What an item says, without the result `done` wrote under it."""
    return node.content.split("\n\n**Result.** ")[0].strip()


def _facets(before: Node, after: Node, moved: bool) -> list[str]:
    """What happened to an item between two versions of it, most telling first."""
    out: list[str] = []
    if before.metadata.get("status") != notebook.DONE and after.metadata.get("status") == notebook.DONE:
        out.append("done")
    if _said(before) != _said(after):
        out.append("edited")
    if len(notebook.sources(after)) > len(notebook.sources(before)):
        out.append("corroborated")
    if moved or before.tags != after.tags:
        out.append("moved")
    if before.metadata.get("evidence") != after.metadata.get("evidence") and "corroborated" not in out:
        out.append("sourced")
    return out


def changes(root: Path, since: str, subject: str | None = None) -> Changes:
    """Every item that changed since `since` (see `resolve`), in one subject or all."""
    base, said, leave_out = resolve(root, since)
    return changes_from(root, base, said, leave_out, subject)


def changes_from(
    root: Path, base: str, said: str = "", leave_out: str = "", subject: str | None = None
) -> Changes:
    """Every item that changed since the commit `base`; `said` names that point, `leave_out` an item not to list."""
    said = said or base[:12]
    pick = notebook.picked(subject) if subject else None
    wanted = clean_tag(subject) if subject and not pick else ""
    current = {node.address: node for node in iter_nodes(root)}
    dates = git.last_changed(base, root)
    result = Changes(since=said, base=base)
    for status, old_path, new_path in git.changed(base, root):
        if not new_path.endswith(".md") or new_path.startswith("_files/"):
            continue
        address = new_path.removesuffix(".md")
        if address == leave_out:
            continue
        after = current.get(address) if status != "D" else None
        before = _then(root, base, old_path) if status != "A" else None
        node = after or before
        if node is None:
            continue
        if wanted and wanted not in node.tags | (before.tags if before else set()):
            continue
        if pick and not pick(node):
            continue
        when = (dates.get(new_path) or dates.get(old_path) or "")[:10]
        if notebook.is_subject(node):
            said_now = notebook.summary(after) if after else ""
            said_then = notebook.summary(before) if before else ""
            if said_now and said_now != said_then:
                result.found.append(Change("summary", address, node.title, when, after, before))
            continue
        if status == "D":
            result.found.append(Change("dropped", address, node.title, when, None, before))
        elif status == "A" or before is None:
            result.found.append(Change("added", address, node.title, when, after, None))
        elif after is not None:
            facets = _facets(before, after, status == "R")
            if facets:
                result.found.append(Change(facets[0], address, after.title, when, after, before, facets[1:]))
    return result


def changes_text(root: Path, since: str, subject: str | None = None) -> str:
    """`changes`, as compact text for an agent: one line per item, grouped by what happened."""
    from hive.views import brief

    found = changes(root, since, subject)
    names = brief.Brief(root)
    where = (f" in {subject.strip()}" if subject.strip().startswith("@") else f" in @{clean_tag(subject)}") if subject else ""
    if not found.found:
        return f"Nothing changed{where} since {found.since}."
    lines = [f"Changed{where} since {found.since}: {len(found.found)}"]
    for kind, items in found.by_kind().items():
        lines.append(f"{TITLES[kind]} ({len(items)})")
        for change in items:
            lines.append("  " + _line(names, change))
    return "\n".join(lines)


def _line(names: "brief.Brief", change: Change) -> str:
    from hive.views.brief import _cut

    tail = f" {change.when}" if change.when else ""
    if change.also:
        tail += " (also " + ", ".join(change.also) + ")"
    if change.kind == "dropped":
        return f"- {_cut(change.title, 120)} ({change.address}){tail}"
    if change.kind == "summary":
        said = notebook.summary(change.node) if change.node else ""
        return f"@{change.title}{tail}: {_cut(said, 160)}"
    node = change.node
    assert node is not None
    line = names.line(node, subjects=True)
    if change.kind == "moved" and change.before is not None and change.before.tags != node.tags:
        line += " — was @" + " @".join(sorted(change.before.tags))
    replaced = notebook.replaces(names.nodes, node.address)
    if change.kind == "added" and replaced:
        line += " — replaces " + " ".join(names.ref(a) for a in replaced)
    return line + tail
