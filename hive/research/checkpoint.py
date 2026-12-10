"""The active plane: where a project stands right now.

A checkpoint is not a finding (a fact, kept forever) and not a note (a scratch
pad). It is the *current state* of a project: the objective, where it stands, what
was tried and why it failed, what is open, the next concrete step, and the working
set (the items an agent needs to resume). There is one active checkpoint per
project; writing a new one replaces the old, and git keeps the history of each.

It is the thing a disposable agent reads to resume cold, so its schema is rigid:
a weaker model must be able to pick the work up with no judgment about what
mattered. That is the checkpoint-as-API idea from docs/design/VISION.md made concrete.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from hive.core import okf, store

PLANE = "_checkpoints"  # the reserved subject that holds the active checkpoints


@dataclass
class Checkpoint:
    """The active state of one project, as an agent leaves it and the next reads it."""

    project: str
    objective: str
    current_state: str
    next_action: str
    tried: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    working_set: list[str] = field(default_factory=list)
    address: str = ""
    created: str = ""


def address_of(project: str) -> str:
    """The canonical address of a project's active checkpoint."""
    return f"{PLANE}/{store.clean_tag(project) or 'default'}"


def write(
    root: Path,
    project: str,
    *,
    objective: str,
    current_state: str,
    next_action: str,
    tried: list[str] | None = None,
    open_questions: list[str] | None = None,
    working_set: list[str] | None = None,
    who: str = "",
    evidence: str = "",
) -> str:
    """Record (or replace) the active checkpoint for `project`; returns its address.

    Replacing — not appending — is the point: the active plane holds *the* current
    state, not a log. Every prior state stays in git history, so "what did we think
    last week" is a `git log` away, not a growing file.
    """
    address = address_of(project)
    metadata = {
        "type": "checkpoint",
        "project": project,
        "objective": objective,
        "current_state": current_state,
        "next_action": next_action,
        "tried": list(tried or []),
        "open_questions": list(open_questions or []),
        "working_set": list(working_set or []),
        "created": okf.timestamp(),
        "by": okf.actor(who),
    }
    if evidence:
        metadata["evidence"] = evidence
    node = store.Node(
        address=address,
        title=f"Checkpoint: {project}",
        description=current_state.strip().splitlines()[0][:120] if current_state.strip() else objective,
        content=current_state.strip() + "\n",
        metadata=metadata,
    )
    store.save(root, node, f"checkpoint {project}: {next_action.strip().splitlines()[0][:60] if next_action.strip() else ''}")
    return address


def read(root: Path, project: str) -> Checkpoint | None:
    """The active checkpoint for `project`, or None when the project has none."""
    node = store.load(root, address_of(project))
    if node is None or node.metadata.get("type") != "checkpoint":
        return None
    meta = node.metadata
    return Checkpoint(
        project=str(meta.get("project") or project),
        objective=str(meta.get("objective") or ""),
        current_state=str(meta.get("current_state") or node.content.strip()),
        next_action=str(meta.get("next_action") or ""),
        tried=[str(t) for t in meta.get("tried") or []],
        open_questions=[str(q) for q in meta.get("open_questions") or []],
        working_set=[str(w) for w in meta.get("working_set") or []],
        address=node.address,
        created=str(meta.get("created") or ""),
    )


def text(root: Path, project: str) -> str:
    """The checkpoint as a cold-start brief: what a fresh agent reads to resume.

    Rigid on purpose — the sections are always present (or explicitly empty), so a
    small model does not have to decide what to look for. The working set is listed
    with handles, ready to page in.
    """
    ck = read(root, project)
    if ck is None:
        return f"No checkpoint for '{project}' yet."
    lines = [
        f"# Checkpoint: {ck.project} (updated {ck.created[:10] if ck.created else '—'})",
        f"Objective: {ck.objective}",
        f"Now: {ck.current_state}",
    ]
    lines.append("Tried (and why it failed):")
    if ck.tried:
        lines.extend(f"  - {t}" for t in ck.tried)
    else:
        lines.append("  - (nothing yet)")
    lines.append("Open questions:")
    if ck.open_questions:
        lines.extend(f"  - {q}" for q in ck.open_questions)
    else:
        lines.append("  - (none)")
    lines.append(f"Next action: {ck.next_action}")
    if ck.working_set:
        lines.append("Working set (page in before resuming):")
        lines += [f"  - {w}" for w in ck.working_set]
    return "\n".join(lines)
