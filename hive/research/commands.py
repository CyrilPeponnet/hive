"""hive flush and hive interpret: records from the context-management research, verified, then written."""

import json
import sys
from pathlib import Path

from hive.core.store import HiveError


def write_record(doc: dict, root: Path, cwd: Path, *, dry_run: bool = False) -> dict:
    """Verify and write a record (checkpoint + findings) — the shared write path.

    Used by both `flush` (harness-shaped records) and `interpret` (model-refined
    findings). Findings that fail `verify` are reported, not written. Findings carry a
    stable `key`/`address`, so a re-write supersedes in place. The checkpoint is
    replaced in place (one per project), so a re-write never bloats.
    """
    import re

    from hive.research import checkpoint as cp
    from hive.research import record as rec
    from hive.research import write

    project = doc.get("project") or "default"

    def slug(name: str) -> str:
        return re.sub(r"[^a-z0-9._-]+", "-", str(name).lower()).strip("-") or "project"

    report: dict = {
        "project": project, "dry_run": bool(dry_run), "verified": 0, "failed": 0,
        "failures": [], "written": [], "updated": [], "checkpoint": None,
    }
    for i, f in enumerate(doc.get("findings", []) or []):
        # Stable identity: an explicit `key` (or `address`) is the finding's id across
        # writes, so a re-write supersedes in place instead of duplicating.
        address = f.get("key") or f.get("address") or f"captures/{slug(project)}/{i}"
        failures = rec.verify(f, cwd, hive=root)
        if failures:
            report["failed"] += 1
            report["failures"].append({"address": address, "errors": failures})
            continue
        report["verified"] += 1
        if dry_run:
            continue
        values_txt = "\n".join(
            f"- {v.get('key')}: {v.get('value')} (from {v.get('source')})" for v in f.get("values", [])
        )
        claim = (f.get("claim") or "").strip()
        content = claim + (("\n\nvalues:\n" + values_txt) if values_txt else "")
        title = claim[:60] or address.rsplit("/", 1)[-1]
        try:
            _, created = write.upsert(
                root, address, title, f.get("description") or title, content,
                tags=[project], trigger="flush", evidence="; ".join(f.get("evidence", [])), start=cwd,
            )
            report["written"].append(address)
            if not created:
                report["updated"].append(address)
        except HiveError as e:
            report["verified"] -= 1
            report["failed"] += 1
            report["failures"].append({"address": address, "errors": [str(e)]})

    cpdoc = doc.get("checkpoint", {}) or {}
    if not dry_run and (cpdoc.get("objective") or cpdoc.get("current_state") or cpdoc.get("next_action")):
        report["checkpoint"] = cp.write(
            root, project,
            objective=cpdoc.get("objective", ""), current_state=cpdoc.get("current_state", ""),
            next_action=cpdoc.get("next_action", ""), tried=cpdoc.get("tried", []),
            open_questions=cpdoc.get("open_questions", []), working_set=cpdoc.get("working_set", []),
            who="flush",
        )
    return report


def flush(args, root: Path) -> int:
    """Verify and write a record (checkpoint + findings) from JSON.

    The compaction-flush write path (docs/design/RECORD-PROTOCOL.md): the harness captures the
    working set, the model shapes it into a record, `verify` checks it, and what passes is
    written. Findings that fail verification are reported, not written.
    """
    raw = Path(args.json).read_text() if args.json else sys.stdin.read()
    if not raw.strip():
        raise HiveError("no record: pipe JSON on stdin or give --json <file>")
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HiveError(f"the record is not valid JSON: {e}") from None

    doc.setdefault("project", "default")
    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd()
    print(json.dumps(write_record(doc, root, cwd, dry_run=bool(args.dry_run)), indent=2))
    return 0


def interpret_records(args, root: Path) -> int:
    """Tier 2b INTERPRET (docs/design/RECORD-PROTOCOL.md): the model refines captures into
    checkable findings, then the same verify + write path stores what passes.

    Reads a record of deterministic captures (the ones the harness flushes) on stdin or
    via --json, reads their evidence files (bounded), asks a small model to state the
    exact values + claims, and writes the findings that `verify` accepts. Harness-
    independent: a plain `hive interpret`, the model via an OpenAI-compatible endpoint
    (defaults to the local llama-swap `flint`).
    """
    from hive.research import interpret

    raw = Path(args.json).read_text() if args.json else sys.stdin.read()
    if not raw.strip():
        raise HiveError("no captures: pipe JSON on stdin or give --json <file>")
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HiveError(f"the record is not valid JSON: {e}") from None

    doc.setdefault("project", "default")
    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd()
    call = interpret.openai_call_model(args.model_url, args.model)
    findings = interpret.interpret(
        doc.get("findings", []) or [], cwd, call_model=call, max_bytes=args.max_bytes
    )
    doc["findings"] = findings
    print(json.dumps(write_record(doc, root, cwd, dry_run=bool(args.dry_run)), indent=2))
    return 0
