"""Recall: the knowledge an agent should have in front of it right now.

Recall is the page fault of the context manager (hive-research, docs/CONTEXT-MANAGER.md). Given
a goal, it pulls the most relevant items out of the hive — ranked by what the
index knows: full-text relevance, then recency, then the item's subject, then how
closely it is linked to other things in the set — within a character budget, each
item carrying its handle so the caller can page it in (`read`) or evict it to a
handle-reference without losing it.

It reads the index, so it is fast enough to run on every inference. The index is
the difference between "recall on the hot path" and "a re-scan of the tree every
turn"; without it this would cost a full parse per request.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from hive.core import index, store
from hive.model import notebook

_EMPTY = frozenset()


@dataclass
class RecallItem:
    """One item the recall set is built from: enough to list it, its handle to fetch it."""

    address: str
    title: str
    score: float
    subject: str
    snippet: str


def _recency(node: store.Node) -> float:
    """1.0 for today, halving every ~30 days on the item's created date."""
    created = node.metadata.get("created")
    if not created:
        return 0.0
    try:
        then = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if then.tzinfo is None:
        then = then.replace(tzinfo=UTC)
    days = max(0.0, (datetime.now(UTC) - then).total_seconds() / 86400.0)
    return 0.5 ** (days / 30.0)


def recall(
    root: Path,
    query: str,
    *,
    limit: int = 20,
    subjects: list[str] | None = None,
    exclude: frozenset[str] = _EMPTY,
) -> list[RecallItem]:
    """The items most about `query`, ranked, most useful first.

    `subjects` boosts items filed under them; `exclude` drops items already in the
    window (so the manager does not page in what it is already holding). Reads the
    index: FTS relevance, then recency, subject, and links. When the index gives no
    FTS signal it falls back to keyword ranking, so recall always returns something
    when the goal plainly matches the text.
    """
    nodes = {node.address: node for node in store.iter_nodes(root) if node.address not in exclude}
    if not nodes:
        return []
    wanted = {store.clean_tag(s) for s in (subjects or [])}

    # relevance: FTS scores normalized to 0..1 (higher = better), else keyword position
    scored = index.fts_scored(root, query, limit=limit * 4)
    relevance: dict[str, float] = {}
    if scored:
        top = max(score for _, score in scored) or 1.0
        relevance = {address: score / top for address, score in scored if address in nodes}
    else:
        hits = store.search(root, query, limit * 2)
        if hits:
            n = len(hits)
            relevance = {node.address: (n - i) / n for i, (node, _) in enumerate(hits) if node.address in nodes}

    out_links, in_links = index.edges(root)

    def links(address: str) -> int:
        return len(out_links.get(address, ())) + len(in_links.get(address, ()))

    items: list[RecallItem] = []
    for address, node in nodes.items():
        if notebook.kind(node) not in ("note", "todo", "link"):
            continue
        if node.metadata.get("type") == "checkpoint":
            continue  # the active plane has its own resident section, not a finding
        rel = relevance.get(address, 0.0)
        subj = 1.0 if wanted & set(node.tags) else 0.0
        graph = min(1.0, links(address) / 4.0)
        score = 1.0 * rel + 0.5 * subj + 0.3 * _recency(node) + 0.2 * graph
        if rel == 0.0 and subj == 0.0 and score < 0.15:
            continue  # about neither the goal nor a relevant subject: not in the set
        subject = next(iter(sorted(node.tags)), "")
        snippet = (node.description or node.content).strip().replace("\n", " ")
        items.append(RecallItem(address, node.title, round(score, 3), subject, snippet))
    items.sort(key=lambda item: item.score, reverse=True)
    return items[:limit]


def recall_text(
    root: Path,
    query: str,
    *,
    budget: int = 2400,
    subjects: list[str] | None = None,
    exclude: frozenset[str] = _EMPTY,
) -> str:
    """`recall` as agent-facing text, within `budget` characters, handles included.

    This is the "retrieved working knowledge" section of the context: a ranked list
    the model can act on, each line a handle one `hive_read` away. Past the budget
    it says how much more there is, so the model knows what it was not shown.
    """
    from hive.views import brief

    brief_ = brief.Brief(root)
    items = recall(root, query, subjects=subjects, exclude=exclude, limit=50)
    if not items:
        return f"Nothing in the hive matches '{query}'."
    lines = [f"## Recall for: {query} (page in with hive_read)"]
    size = len(lines[0])
    shown = 0
    for item in items:
        node = brief_.by_address.get(item.address)
        if node is None:
            continue
        line = "\n".join([brief_.line(node, subjects=True).strip(),
                          *("  " + change for change in brief_.what_changed(item.address))])
        if size + len(line) + 1 > budget:
            lines.append(f"… {len(items) - shown} more in the recall set (hive_list words= finds them)")
            break
        lines.append(line)
        size += len(line) + 1
        shown += 1
    return "\n".join(lines)
