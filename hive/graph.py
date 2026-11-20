"""Following links between nodes."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hive.store import Node, iter_nodes, link_resolver, resolve


@dataclass
class Subgraph:
    """Nodes reached from a starting point, with the typed edges between them."""

    nodes: dict[str, Node] = field(default_factory=dict)  # by address
    edges: list[tuple[str, str, str]] = field(default_factory=list)  # (from, to, rel)

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": {address: node.frontmatter() for address, node in self.nodes.items()},
            "edges": self.edges,
        }


def subgraph(root: Path, start: str, depth: int = 2, max_nodes: int = 50) -> Subgraph:
    """The nodes within `depth` links of `start`, following links outward.

    Args:
        root: The hive.
        start: An address, or a bare name when exactly one node has it.
        depth: How many links to follow.
        max_nodes: Stop collecting past this many nodes.

    Returns:
        Nodes keyed by address and (from, to, rel) edges, addresses throughout.
    """
    nodes = iter_nodes(root)
    by_address = {node.address: node for node in nodes}
    resolve_link = link_resolver(nodes)
    found = Subgraph()
    first = resolve(root, start)
    queue: list[tuple[str, int]] = [(first, 0)] if first else []
    while queue and len(found.nodes) < max_nodes:
        address, level = queue.pop(0)
        if address in found.nodes:
            continue
        node = by_address[address]
        found.nodes[address] = node
        if level >= depth:
            continue
        for link in node.links:
            target = resolve_link(link.to)
            if target is None:
                continue
            edge = (address, target, link.rel)
            if edge not in found.edges:
                found.edges.append(edge)
            if target not in found.nodes:
                queue.append((target, level + 1))
    return found


def backlinks(root: Path, target: str) -> list[Node]:
    """Nodes that link to `target` (an address or a bare name).

    The target need not exist: asking who points at a missing node is how a
    dead link gets traced back.
    """
    nodes = iter_nodes(root)
    address = resolve(root, target)
    if address is not None:
        resolve_link = link_resolver(nodes)
        return [n for n in nodes if any(resolve_link(link.to) == address for link in n.links)]
    return [
        n
        for n in nodes
        if any(link.to == target or link.to.rsplit("/", 1)[-1] == target for link in n.links)
    ]
