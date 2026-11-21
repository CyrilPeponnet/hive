"""What LRD relies on from Hive, kept working across releases.

LRD (github.com/CyrilPeponnet/lrd-spec) uses Hive's storage core as the library
behind its agents' memory, in its own layout: nodes under entities/, patterns/
and events/, the kind taken from that folder, addressed by path, written with
the fields LRD chooses. These tests do what LRD does, through the same names it
imports, so a change in Hive that would break LRD fails here first.

The list of what LRD imports is in the module docstring of each test group; keep
it in step with `grep -rn "from hive" lrd/` in LRD.
"""

from pathlib import Path

import pytest

from hive import git, store
from hive import map as hive_map
from hive.console import HELP_STYLES, STYLES
from hive.frontmatter import FRONTMATTER_PATTERN, load_node, parse_node, save_node, update_node
from hive.graph import Subgraph, backlinks, subgraph
from hive.keywords import (
    STOPWORDS,
    contains_keywords,
    extract_keywords,
    jaccard_similarity,
    keyword_match_score,
    search_by_keywords,
)
from hive.map import AREA_TARGET, HOT_MAX, MapHealth
from hive.store import Link, Node, iter_nodes


@pytest.fixture
def memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An LRD instance's memory: a git repository LRD fills with its own nodes."""
    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(key, "lrd")
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, "lrd@example.com")
    root = tmp_path / "memory"
    root.mkdir()
    git.init(root)

    def write(address: str, title: str, content: str, **fields: object) -> None:
        node = Node(address=address, title=title, content=content, **fields)  # type: ignore[arg-type]
        with store.writer(root):
            store.save(root, node, store.format_commit("learn", title, [address], "task:1", "observed"))

    write("entities/redis-cache", "Redis cache", "Holds sessions.", description="The session cache",
          tags={"infra"}, keywords={"redis", "sessions"},
          links=[Link(to="patterns/redis-pool-exhaustion", rel="related")])
    write("entities/k8s/ingress", "Ingress", "Routes traffic.", description="The cluster ingress", hot=True)
    write("patterns/redis-pool-exhaustion", "Redis pool exhaustion",
          "When the pool is exhausted, requests queue; raise max connections.",
          description="What happens when the Redis pool runs out")
    write("events/task-42", "Task 42", "Raised the pool size to 50.", description="Pool resized",
          links=[Link(to="entities/redis-cache", rel="part-of")])
    return root


def test_kinds_come_from_the_kind_folders(memory: Path) -> None:
    """store.KINDS, Node.kind, iter_nodes: LRD lays memory out by kind and reads it back by kind."""
    assert store.KINDS == {"entities": "entity", "patterns": "pattern", "events": "event"}
    kinds = {node.address: node.kind for node in iter_nodes(memory)}
    assert kinds == {
        "entities/k8s/ingress": "entity",
        "entities/redis-cache": "entity",
        "events/task-42": "event",
        "patterns/redis-pool-exhaustion": "pattern",
    }
    # LRD's `node.id`: the address without its kind folder
    assert store.load(memory, "entities/k8s/ingress").id == "k8s/ingress"  # type: ignore[union-attr]


def test_nodes_round_trip_with_the_fields_lrd_sets(memory: Path) -> None:
    """store.save and store.load keep what LRD wrote, and add nothing it did not."""
    node = store.load(memory, "entities/redis-cache")
    assert node is not None
    assert (node.title, node.description, node.content.strip()) == ("Redis cache", "The session cache", "Holds sessions.")
    assert node.tags == {"infra"} and node.keywords == {"redis", "sessions"}
    assert [(link.to, link.rel) for link in node.links] == [("patterns/redis-pool-exhaustion", "related")]
    assert store.load(memory, "entities/k8s/ingress").hot  # type: ignore[union-attr]
    assert store.load(memory, "entities/nope") is None
    meta, _ = load_node(store.node_path(memory, "entities/redis-cache"))
    assert set(meta) == {"title", "description", "keywords", "tags", "links"}


def test_addresses_and_bare_names_resolve(memory: Path) -> None:
    """store.resolve: a full address, or a bare name exactly one node has."""
    assert store.resolve(memory, "entities/redis-cache") == "entities/redis-cache"
    assert store.resolve(memory, "redis-cache") == "entities/redis-cache"
    assert store.resolve(memory, "ingress") == "entities/k8s/ingress"
    assert store.resolve(memory, "nothing-like-it") is None


def test_search_ranks_and_filters_by_kind(memory: Path) -> None:
    """store.search(root, query, limit, kinds): LRD's persona looks only at patterns."""
    found = [node.address for node, _ in store.search(memory, "redis pool", 10)]
    assert set(found) >= {"entities/redis-cache", "patterns/redis-pool-exhaustion"}
    patterns = [node.address for node, _ in store.search(memory, "redis pool", 10, {"pattern"})]
    assert patterns == ["patterns/redis-pool-exhaustion"]


def test_commit_messages_keep_their_grammar(memory: Path) -> None:
    """store.format_commit: LRD greps its memory's history by these lines."""
    message = store.format_commit("learn", "Redis cache", ["entities/redis-cache"], "task:1", "observed")
    lines = message.splitlines()
    assert lines[0] == "learn: Redis cache"
    assert "Entities: entities/redis-cache" in lines and "Trigger: task:1" in lines and "Evidence: observed" in lines


def test_graph_follows_links(memory: Path) -> None:
    """graph.subgraph (outgoing links) and graph.backlinks (incoming), on kind-folder addresses."""
    assert [node.address for node in backlinks(memory, "entities/redis-cache")] == ["events/task-42"]
    reached = subgraph(memory, "events/task-42", depth=2)
    assert isinstance(reached, Subgraph)
    assert set(reached.nodes) == {"events/task-42", "entities/redis-cache", "patterns/redis-pool-exhaustion"}
    assert ("entities/redis-cache", "patterns/redis-pool-exhaustion", "related") in reached.edges


def test_map_and_its_health(memory: Path) -> None:
    """map.build_map, map.hot_nodes, map.map_health and their constants."""
    nodes = iter_nodes(memory)
    text = hive_map.build_map(nodes)
    assert "redis-cache" in text and "ingress" in text
    assert [node.address for node in hive_map.hot_nodes(nodes)] == ["entities/k8s/ingress"]
    health = hive_map.map_health(memory)
    assert isinstance(health, MapHealth) and health.nodes == 4 and not health.dead_links
    assert HOT_MAX >= 1 and AREA_TARGET[0] < AREA_TARGET[1]


def test_frontmatter_reads_and_writes_files(tmp_path: Path) -> None:
    """frontmatter: the file format itself."""
    path = tmp_path / "node.md"
    save_node(path, {"title": "T", "tags": ["a"]}, "Body.\n")
    assert FRONTMATTER_PATTERN.match(path.read_text())
    assert load_node(path) == ({"title": "T", "tags": ["a"]}, "Body.\n")
    update_node(path, {"description": "D"})
    assert load_node(path)[0]["description"] == "D"
    assert parse_node("no frontmatter") == ({}, "no frontmatter")


def test_keywords_and_styles() -> None:
    """keywords and console: the helpers LRD's retrieval and its CLI use."""
    words = extract_keywords("Redis connection pool exhaustion under load")
    assert {"redis", "pool"} <= words and "the" in STOPWORDS
    assert jaccard_similarity({"a", "b"}, {"b", "c"}) == pytest.approx(1 / 3)
    assert keyword_match_score("redis pool", ["redis pool sizing", "kafka"])[0][0] == "redis pool sizing"
    assert contains_keywords("the redis pool", {"redis"})
    assert search_by_keywords("redis", [("x", "redis pool"), ("y", "kafka")], lambda item: item[1])
    assert {"ok", "warn", "err", "info", "dim", "accent", "heading"} <= set(STYLES)
    assert "argparse.prog" in HELP_STYLES
