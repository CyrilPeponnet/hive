"""`list`: the items some tags pick, as the outline they make.

One way to look at a hive, whatever is asked: `list @heating` is a topic as an
outline, `list @todo` every open to-do, `list @heating quote` the items of a
topic with those words, `list` on its own the tags with what each holds.

An outline follows the items' parents: what sits under an item is indented
under it, what is left to do first. Its top-level items are grouped by the
tags they carry besides the ones asked for, so a topic's sections are its
items' own tags (`@feature`, `@competitor`) and nobody declares them. An item
with to-dos under it says how far they got (`1 open · 1 done · 1 dead end`);
the links between items are shown both ways (`→ covers Extraction`, `← covers:
Otter`). `against` compares: each item against those with another tag, and
says which of those nothing links to.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hive.core.store import HiveError, Node, iter_nodes, replacements, search
from hive.model import notebook, project

CAP = 40  # top-level items shown in a group, the newest; all=True shows every one
UNGROUPED = ""


@dataclass
class View:
    """What `list` picked, and how it sits."""

    own: list[str]  # the person's own tags asked for
    reserved: set[str]  # the ones Hive acts on: todo, unread, done, dead-end, pinned…
    words: str
    items: list[Node]
    nodes: list[Node]  # every node, for names and backlinks
    under: dict[str, list[Node]] = field(default_factory=dict)  # parent → the picked items under it
    groups: list[tuple[str, list[Node]]] = field(default_factory=list)  # (tag, top-level items); "" ungrouped
    read: set[str] = field(default_factory=set)  # links picked up

    @property
    def outline(self) -> bool:
        """A topic is an outline; a selection by state, or by words, is a list."""
        return bool(self.own) and not self.reserved and not self.words

    def __bool__(self) -> bool:
        return bool(self.items)

    def unread(self, node: Node) -> bool:
        return notebook.is_link(node) and node.address not in self.read

    @staticmethod
    def listed_at_top(node: Node) -> bool:  # the outline nests everything once
        return False

    def tally(self, node: Node) -> str:
        """How far the to-dos under an item got: '1 open · 2 done · 1 dead end'; '' when none sit under it."""
        kids = [kid for kid in self.under.get(node.address, []) if notebook.is_todo(kid)]
        if not kids:
            return ""
        opened = sum(1 for kid in kids if kid.metadata.get("status") == notebook.OPEN)
        dead = sum(1 for kid in kids if notebook.is_dead_end(kid))
        closed = len(kids) - opened - dead
        parts = [f"{opened} open"] * bool(opened) + [f"{closed} done"] * bool(closed)
        return " · ".join(parts + [f"{dead} dead end{'s' if dead > 1 else ''}"] * bool(dead))

    def links_out(self, node: Node) -> list[tuple[str, str]]:
        """(type, address) of what it links to: not where it sits, nor a source it gives."""
        return [(link.rel, link.to) for link in node.links if link.rel != notebook.PARENT]

    def links_in(self, node: Node) -> dict[str, list[str]]:
        """What links to it, by type: the backlinks."""
        found: dict[str, list[str]] = {}
        for other, rel in notebook.linked_from(self.nodes, node.address):
            found.setdefault(rel, []).append(other.address)
        return found

    def against(self, tag: str, rel: str = "") -> tuple[list[Node], list[Node], dict[tuple[str, str], str]]:
        """The items compared, the items with `tag`, and how each row links to each column: the link's type.

        Only a row's own links count (Otter covers Extraction), not one from the column back to it (a plan
        relying on Otter says nothing of what Otter does); `rel` keeps only links of that type.
        """
        name = notebook.tag_name(tag)
        if name in notebook.RESERVED:  # @pinned, @link…: what Hive's own tag picks
            everything_under = notebook.children_by_parent(self.nodes)
            unread = {n.address for n in _current(self.nodes)
                      if notebook.is_link(n) and not notebook.picked_up(n, everything_under)}
            pick = _picks(name, unread)
        else:
            def pick(n: Node) -> bool:
                return notebook.has_tag(n, name)
        columns = [n for n in _current(self.nodes) if pick(n) and (name == notebook.TODO or not notebook.is_todo(n))]
        across = {c.address for c in columns}
        rows = [n for n in self.items if not notebook.is_todo(n) and n.address not in across]
        if self.outline:  # an outline's items under another one are part of it, not compared on their own
            inside = {n.address for n in self.items}
            rows = [n for n in rows if not any(p in inside for p in notebook.parents_of(n))]
        cells: dict[tuple[str, str], str] = {}
        for row in rows:
            for column in columns:
                ways = [link.rel for link in row.links if link.to == column.address and link.rel != notebook.PARENT
                        and (not rel or link.rel == rel)]
                if ways:
                    cells[(row.address, column.address)] = ways[0]
        return rows, columns, cells


def _current(nodes: list[Node]) -> list[Node]:
    """The items a list can show: not a tag's own item, not one replaced by another."""
    replaced = replacements(nodes)
    return [n for n in nodes if not notebook.is_subject(n) and n.address not in replaced]


def _rank(node: Node) -> int:
    """Open to-dos first, then what was found, then what is finished, dead ends last."""
    if notebook.is_todo(node):
        if node.metadata.get("status") == notebook.OPEN:
            return 0
        return 3 if notebook.is_dead_end(node) else 2
    return 1


def _made(node: Node) -> tuple[str, str]:
    return (str(node.metadata.get("created", "")), node.address)


def _picks(name: str, unread: set[str]) -> Callable[[Node], bool]:
    if name == notebook.TODO:
        return lambda n: notebook.is_todo(n) and n.metadata.get("status") == notebook.OPEN
    if name == notebook.DONE:
        return lambda n: n.metadata.get("status") == notebook.DONE and not notebook.is_dead_end(n)
    if name == notebook.DEAD_END:
        return notebook.is_dead_end
    if name == notebook.UNREAD:
        return lambda n: n.address in unread
    if name == notebook.PINNED:
        return lambda n: n.pinned
    if name == "project":
        return lambda n: project.is_project(n.address)
    if name == "link":
        return notebook.is_link
    if name == "note":
        return lambda n: notebook.section(n) == "notes" and not project.is_project(n.address)
    raise HiveError(f"@{name} is not something to list by")


def select(root: Path, tags: list[str] | None = None, words: list[str] | None = None) -> View:
    """The items carrying every tag given, and with the words given, laid out as `list` shows them."""
    own, reserved = notebook.split_tags(tags)
    if "subject" in reserved:
        raise HiveError("the tags are what `list` with nothing else shows")
    nodes = iter_nodes(root)
    current = _current(nodes)
    everything_under = notebook.children_by_parent(nodes)  # a finding folded into another note was still read
    read = {n.address for n in current if notebook.is_link(n) and notebook.picked_up(n, everything_under)}
    unread = {n.address for n in current if notebook.is_link(n)} - read
    chosen = [n for n in current if all(notebook.has_tag(n, tag) for tag in own)]
    if "project" not in reserved:
        chosen = [n for n in chosen if not project.is_project(n.address)]
    for name in sorted(reserved):
        pick = _picks(name, unread)
        chosen = [n for n in chosen if pick(n)]
    text = " ".join(words or []).strip()
    if text:
        ranked = [node.address for node, _ in search(root, text, 1000)]
        keep = set(ranked)
        order = {address: i for i, address in enumerate(ranked)}
        chosen = sorted((n for n in chosen if n.address in keep), key=lambda n: order[n.address])
    else:
        chosen.sort(key=lambda n: (_rank(n), *_made(n)) if not own else _made(n))
    view = View(own, reserved, text, chosen, nodes, read=read)
    inside = {n.address for n in chosen}
    top: list[Node] = []
    for node in chosen:
        parents = [p for p in notebook.parents_of(node) if p in inside]
        if parents and view.outline:
            view.under.setdefault(parents[0], []).append(node)
        else:
            top.append(node)
        if not view.outline:  # a list still knows what sits under each item, for its tally
            for parent in parents:
                view.under.setdefault(parent, []).append(node)
    for kids in view.under.values():
        kids.sort(key=lambda n: (_rank(n), *_made(n)))
    if not view.outline:
        view.groups = [(UNGROUPED, top)]
        return view
    asked = set(own) | {notebook.INBOX}
    first_seen: dict[str, tuple[str, str]] = {}
    for node in top:
        for tag in sorted(node.tags - asked):
            first_seen[tag] = min(first_seen.get(tag, _made(node)), _made(node))
    order = sorted(first_seen, key=lambda tag: first_seen[tag])
    grouped: dict[str, list[Node]] = {tag: [] for tag in [*order, UNGROUPED]}
    for node in top:
        mine = [tag for tag in order if tag in node.tags]
        grouped[mine[0] if mine else UNGROUPED].append(node)
    for kids in grouped.values():
        kids.sort(key=lambda n: (_rank(n), *_made(n)))
    view.groups = [(tag, kids) for tag, kids in grouped.items() if kids]
    return view


def cap(items: list[Node], whole: bool) -> tuple[list[Node], int]:
    """The items of a group to show, the newest when there are too many; and how many were left out."""
    if whole or len(items) <= CAP:
        return items, 0
    kept = {n.address for n in sorted(items, key=_made)[-CAP:]}
    return [n for n in items if n.address in kept], len(items) - CAP
