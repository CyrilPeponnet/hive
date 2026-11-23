"""The map: every node's address and one-line description, and what needs tidying.

`hive map` shows it as a tree; `map_health` says what is worth fixing: a
crowded folder, a dead link, an item with no description, more items marked
hot than `hive context` shows.
"""

from dataclasses import dataclass, field
from pathlib import Path

from hive.remote import is_external
from hive.store import Node, iter_nodes, link_resolver, not_items

# Every hot node is paid for in every session that loads the context, so the
# shelf is small by construction and the overflow is reported rather than
# dropped silently — a truncated hot set is knowledge an agent believes it
# has and does not.
HOT_MAX = 5
# Target number of nodes per directory. Past the upper bound the map stops
# being scannable and the area is due a split.
AREA_TARGET = (15, 25)


def build_map(nodes: list[Node]) -> str:
    """One line per node: address, hot marker, description."""
    return "\n".join(
        f"- {node.address}{' [hot]' if node.hot else ''} — {node.description}" for node in nodes
    )


def hot_nodes(nodes: list[Node], limit: int = HOT_MAX) -> list[Node]:
    """Nodes flagged hot, in address order, capped — the same ones every time."""
    return [node for node in sorted(nodes, key=lambda n: n.address) if node.hot][:limit]


@dataclass
class MapHealth:
    """What the map says about the hive's shape."""

    nodes: int = 0
    hot: int = 0
    hot_tokens: int = 0  # cost of the hot set, which `hive context` shows in full
    hot_dropped: list[str] = field(default_factory=list)  # marked hot past HOT_MAX
    areas: dict[str, int] = field(default_factory=dict)
    crowded: list[tuple[str, int]] = field(default_factory=list)
    dead_links: list[tuple[str, str]] = field(default_factory=list)  # (from, target)
    undescribed: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)
    not_items: list[str] = field(default_factory=list)  # markdown files with no `type`: not read as items

    def problems(self) -> list[str]:
        """One line per thing worth tidying."""
        lines = [
            f"{area + '/' if area else 'the top level'} holds {n} nodes — split it (target {AREA_TARGET[0]}–{AREA_TARGET[1]})"
            for area, n in self.crowded
        ]
        lines += [f"dead link: {source} → {target}" for source, target in self.dead_links]
        lines += [f"no authored description: {address}" for address in self.undescribed]
        lines += [f"hot but not loaded (limit {HOT_MAX}): {address}" for address in self.hot_dropped]
        if self.orphans:
            lines.append(f"{len(self.orphans)} node(s) with no links in or out")
        if self.not_items:
            shown = ", ".join(self.not_items[:3]) + (", …" if len(self.not_items) > 3 else "")
            lines.append(f"{len(self.not_items)} markdown file(s) with no type, not read as items: {shown}")
        return lines


def map_health(root: Path, nodes: list[Node] | None = None) -> MapHealth:
    """Read the map and report what needs tidying: in `nodes`, or the whole hive.

    A link resolves against the whole hive: an item's link to its subject is
    not dead when the subjects are left off the map.
    """
    everything = iter_nodes(root)
    nodes = everything if nodes is None else nodes
    resolve_link = link_resolver(everything)
    areas: dict[str, int] = {}
    linked: set[str] = set()
    health = MapHealth(nodes=len(nodes))
    for node in nodes:
        # An area is the folder a node sits in: a subject, or one a person made
        area = node.address.rpartition("/")[0]  # "" for a node at the top level
        areas[area] = areas.get(area, 0) + 1
        for link in node.links:
            target = resolve_link(link.to)
            if target:
                linked.update((node.address, target))
            elif is_external(link.to):
                linked.add(node.address)
            else:
                health.dead_links.append((node.address, link.to))
    all_hot = sorted(node.address for node in nodes if node.hot)
    health.hot = len(all_hot)
    health.hot_dropped = all_hot[HOT_MAX:]
    # ~4 chars/token is close enough to size a budget without a tokenizer
    health.hot_tokens = sum(len(node.content) for node in hot_nodes(nodes)) // 4
    health.areas = dict(sorted(areas.items()))
    health.crowded = [(area, n) for area, n in sorted(areas.items()) if n > AREA_TARGET[1]]
    health.undescribed = [node.address for node in nodes if not node.described]
    health.orphans = [node.address for node in nodes if node.address not in linked]
    health.not_items = not_items(root)
    return health
