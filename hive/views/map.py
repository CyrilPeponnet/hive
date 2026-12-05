"""The map: every node's address and one-line description, and what needs tidying.

`map_health` says what is worth fixing (`hive review` lists it): a
crowded folder, a dead link, an item with no description, more items pinned
than `hive context` shows (pinned by hand: Hive refuses a pin past the limit).
"""

from dataclasses import dataclass, field
from pathlib import Path

from hive.core.store import HiveError, Node, handles, iter_nodes, link_resolver, not_items
from hive.tracking.remote import is_external

# Every pinned node is paid for in every session that loads the context, so the
# shelf is small by construction: a pin past it is refused (`check_pin`), and
# one made by hand is reported rather than dropped silently — a truncated
# pinned set is knowledge an agent believes it has and does not.
PINNED_MAX = 5
# Target number of nodes per directory. Past the upper bound the map stops
# being scannable and the area is due a split.
AREA_TARGET = (15, 25)


def build_map(nodes: list[Node]) -> str:
    """One line per node: address, pinned marker, description."""
    return "\n".join(
        f"- {node.address}{' [pinned]' if node.pinned else ''} — {node.description}" for node in nodes
    )


def pinned_nodes(nodes: list[Node], limit: int = PINNED_MAX) -> list[Node]:
    """Nodes pinned, in address order, capped — the same ones every time."""
    return [node for node in sorted(nodes, key=lambda n: n.address) if node.pinned][:limit]


def check_pin(nodes: list[Node], address: str) -> None:
    """Refuse to pin `address` when as many items are pinned as every session loads.

    Past the limit a pin would push another out of every session without
    anyone noticing, so it is refused, for people and agents alike: unpin one
    first.
    """
    others = [node for node in sorted(nodes, key=lambda n: n.address) if node.pinned and node.address != address]
    if len(others) >= PINNED_MAX:
        refs = handles(nodes)
        listed = "; ".join(f"[{refs[node.address]}] {node.title}" for node in others)
        raise HiveError(f"{len(others)} items are pinned, as many as every session loads: unpin one first ({listed})")


@dataclass
class MapHealth:
    """What the map says about the hive's shape."""

    nodes: int = 0
    pinned: int = 0
    pinned_tokens: int = 0  # cost of the pinned set, which `hive context` shows in full
    pinned_dropped: list[str] = field(default_factory=list)  # pinned past PINNED_MAX (by hand)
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
        lines += [f"pinned but not loaded (limit {PINNED_MAX}): {address}" for address in self.pinned_dropped]
        if self.orphans:
            lines.append(f"{len(self.orphans)} item{'s' if len(self.orphans) != 1 else ''} with no links in or out")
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
        # an item that carries a section (a tag besides its folder's) is grouped by it: only the rest crowd a folder
        grouped = any(tag != area.rsplit("/", 1)[-1] for tag in node.tags)
        areas[area] = areas.get(area, 0) + (0 if grouped else 1)
        for link in node.links:
            target = resolve_link(link.to)
            if target:
                linked.update((node.address, target))
            elif is_external(link.to):
                linked.add(node.address)
            else:
                health.dead_links.append((node.address, link.to))
    all_pinned = sorted(node.address for node in nodes if node.pinned)
    health.pinned = len(all_pinned)
    health.pinned_dropped = all_pinned[PINNED_MAX:]
    # ~4 chars/token is close enough to size a budget without a tokenizer
    health.pinned_tokens = sum(len(node.content) for node in pinned_nodes(nodes)) // 4
    health.areas = dict(sorted(areas.items()))
    health.crowded = [(area, n) for area, n in sorted(areas.items()) if n > AREA_TARGET[1]]
    health.undescribed = [node.address for node in nodes if not node.described]
    health.orphans = [node.address for node in nodes if node.address not in linked]
    health.not_items = not_items(root)
    return health
