"""Hive's stable API for a context manager.

This is the surface a context manager (hive-research, docs/CONTEXT-MANAGER.md) builds against.
Hive is the disk; the context manager is the per-agent runtime. The manager
imports *only* from here, so the contract is explicit and the internals
(`store`, `okf`, the `_`-prefixed helpers) can change without breaking it.

The rule the whole design rests on: everything the manager needs is **fast,
read-mostly, and index-backed**, so it can run on the hot path of an inference.
Writes are the exceptions and are few.

What is stable (the manager may rely on these):

Read (the page table and the page fault):
    recall, recall_text   — ranked, budget-aware retrieval; the page fault
    checkpoint, checkpoint_text, Checkpoint
    load, read_text       — page one item in by address
    subjects_text, about_text

Write (the exceptions):
    save_checkpoint       — replace the active plane for a project
    add                   — record a finding (the `remember` path)
    verify                — is a record trustworthy? (slots + evidence + values)

Index (keep it warm out of band, never on the hot path):
    warm, count           — `warm` reconciles the index so the first read is fast
"""
from __future__ import annotations

from pathlib import Path

from hive.core import index, store
from hive.model import notebook
from hive.model.actions import add
from hive.research.checkpoint import Checkpoint
from hive.research.checkpoint import read as checkpoint
from hive.research.checkpoint import text as checkpoint_text
from hive.research.checkpoint import write as save_checkpoint
from hive.research.recall import RecallItem, recall, recall_text
from hive.research.record import verify
from hive.views.brief import about_text, read_text, search_text, subjects_text

__all__ = [
    "RecallItem",
    "Checkpoint",
    # read
    "recall",
    "recall_text",
    "checkpoint",
    "checkpoint_text",
    "load",
    "read_text",
    "search_text",
    "subjects_text",
    "about_text",
    # write
    "save_checkpoint",
    "add",
    # the checkable record (forced-record protocol, docs/RECORD-PROTOCOL.md)
    "verify",
    # index
    "warm",
    "count",
    "subjects",
]

load = store.load
count = index.count
subjects = notebook.subjects


def warm(root: Path) -> int:
    """Reconcile the index so the first hot-path read is fast; returns the node count.

    Call this out of band (a daemon, a session start) — not in the middle of an
    inference. A cold index would otherwise force a full tree build on the first
    request.
    """
    index.sync(root)
    return index.count(root)
