"""The checkable kernel of the forced-record protocol (docs/design/RECORD-PROTOCOL.md).

The whole context layer depends on the record being good, and a model cannot be
trusted to self-report that. `verify` makes a record *checkable*: it returns the
failures (empty = trustworthy) for a record whose slots must be filled, whose
evidence must resolve, and whose exact values must match their sources. It is the
basis of the record-quality metric, and it is harness-independent — it only reads
hive (evidence items) and the repo (value sources).

Honest limit: `verify` catches the *mechanical* failures (missing slot, dangling
evidence, value that doesn't match its source). It does NOT catch a
confidently-wrong claim that happens to have valid evidence — that is the semantic
limit noted in the doc, and it is why record quality is a measured rate, not a
guarantee.

It lives in hive (not the context manager) because it validates *hive* records, so
the `hive flush` command (the compaction-flush write path) can call it. The context
manager is a consumer, not the owner.
"""
from __future__ import annotations

from pathlib import Path

#: slots a record must not be missing
REQUIRED = ("claim", "evidence")

#: a ref with one of these extensions is a file; anything else is a hive address
_EXTS = (".py", ".md", ".yaml", ".yml", ".toml", ".json", ".txt", ".csv", ".ini", ".cfg")


def _file_part(ref: str) -> str | None:
    """The file part of a ref, if it is a file (a `:line` anchor is allowed)."""
    base = ref.split(":", 1)[0]
    return base if base.endswith(_EXTS) else None


def _resolve_ref(root: Path, hive: Path, ref: str) -> bool:
    base = _file_part(ref)
    if base is not None:
        return (Path(base) if Path(base).is_absolute() else root / base).exists()
    from hive.research import api

    try:
        api.read_text(hive, ref)
        return True
    except Exception:
        return False


def _source_text(root: Path, hive: Path, source: str) -> str:
    base = _file_part(source)
    if base is not None:
        p = Path(base) if Path(base).is_absolute() else root / base
        return p.read_text() if p.exists() else ""
    from hive.research import api

    try:
        return api.read_text(hive, source)
    except Exception:
        return ""


def verify(record: dict, root: Path, *, hive: Path | None = None) -> list[str]:
    """Failures for a record (empty = trustworthy).

    ``record`` is ``{"claim": str, "evidence": [ref], "values": [{key, value, source}]}``.
    A ref/source is a **file** if it carries a file extension (optionally ``:line``), else a
    **hive address**. Files resolve against ``root``; hive addresses against ``hive``
    (default ``root / "hive"``).
    """
    hive = hive if hive is not None else root / "hive"
    failures: list[str] = []
    for slot in REQUIRED:
        if not record.get(slot):
            failures.append(f"missing: {slot}")
    for ref in record.get("evidence", []):
        if not _resolve_ref(root, hive, ref):
            failures.append(f"evidence does not resolve: {ref}")
    for v in record.get("values", []):
        src, val = v.get("source"), v.get("value")
        if src and val and val not in _source_text(root, hive, src):
            failures.append(f"value not in source: {val!r} !in {src}")
    return failures
