"""The Open Knowledge Format (OKF v0.3): how an item is written on disk.

A hive is an OKF bundle (github.com/open-knowledge-format, SPEC.md v0.3): a
directory of Markdown files, each a concept with YAML frontmatter, and a
bundle-root `index.md` declaring `okf_version`. Every item says what it is
(`type`), who wrote it and when (`generated`), what backs it (`sources`), who
reviewed it (`verified`), and what replaced it (`status: deprecated`,
`superseded_by`). Its `tags` are its subjects, and, starting with `@`, its
labels: `@pinned`, `@done` and a person's own. What only Hive needs — short
ids, who closed a to-do, where an item sits, typed links, dependency pins,
kept files — is under `x-hive-` keys, which the spec leaves to producers;
keys Hive does not know are kept as they are, at every level.

The rest of Hive works with the same fields it always had; this module is
the one place that turns them into OKF and back:

    type                    the kind: Note, To-do, Link, Subject, Project
    tags                    the subjects, then `@pinned`, `@done` and own labels
    resource                a link's URL
    generated {by, at}      `by` (an actor) and `created` (the last meaningful change)
    sources [{resource}]    `evidence`, then each source that corroborated it,
                            then each item it relies on (`x-hive-relies`: its pin)
    status, superseded_by   `superseded_by`, for a replaced item
    verified [{by, at}]     reviews recorded with `hive review <item> '<why>'`
    x-hive-handle           the short id, kept across moves
    x-hive-closed {by, at}  who closed a to-do or a link, and when (the result
                            is written under its text)
    x-hive-under            the items it sits under
    x-hive-links            other typed links (related, uses...), with their pins
    x-hive-files            the files kept with it
"""

import contextlib
import os
import re
import subprocess
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

OKF_VERSION = "0.3"
INDEX, LOG = "index.md", "log.md"  # reserved: never items (§3.1)

#: Hive's kinds as OKF types, and back (a type Hive does not know is read as a note)
TYPES = {"note": "Note", "todo": "To-do", "link": "Link", "subject": "Subject", "project": "Project", "place": "Place"}
KINDS = {name.lower(): kind for kind, name in TYPES.items()}

X = "x-hive-"
_ACTOR = re.compile(r"^(?:[a-z][a-z0-9+.-]*:\S.*|[^\s/:]+/\S+)$")


# --- actors and timestamps --------------------------------------------------


def actor(who: str) -> str:
    """Whoever is acting, as an OKF actor (§7): `human:<id>`, `<producer>/<version>`, `team:`, `process:`.

    An actor given as one already is kept. `operator` (or nothing) is the person
    at this machine, `human:` and their git name. `agent` alone is an agent
    nobody named: `agent/unknown`. Any other plain word is a person's name.
    """
    who = (who or "").strip()
    if _ACTOR.match(who):
        return who
    if who in ("", "operator"):
        return f"human:{_person()}"
    if who == "agent":
        return "agent/unknown"
    return f"human:{_slug(who)}"


def environment_agent(env: Mapping[str, str] | None = None) -> str:
    """The agent whose shell this is, as an actor, when its environment says so ('' when it does not).

    `AI_AGENT` names one as `<name>_<version, dashed>_<role>` (`claude-code_2-1-332_agent` is
    `claude-code/2.1.332`); Claude Code also sets `CLAUDECODE`. A person typing in that shell
    is taken for the agent, which errs on the side of "not reviewed"; `--trigger operator` says otherwise.
    """
    env = os.environ if env is None else env
    named = str(env.get("AI_AGENT", "")).strip()
    if named:
        name, _, rest = named.partition("_")
        version = rest.split("_")[0].replace("-", ".")
        return f"{_slug(name) or 'agent'}/{version or 'unknown'}"
    if env.get("CLAUDECODE"):
        return "claude-code/unknown"
    return ""


def is_human(who: str) -> bool:
    """True for an actor that is a person (`human:`); only a person's review is human-reviewed (§5.3)."""
    return str(who or "").startswith("human:")


def shown(who: str) -> str:
    """An actor as people read it: a person by name, an agent nobody named as `agent`, anyone else as written."""
    if who == "agent/unknown":
        return "agent"
    return who.removeprefix("human:") if is_human(who) else who


def _person() -> str:
    """The person at this machine, as git would name them as an author."""
    name = os.environ.get("GIT_AUTHOR_NAME", "")
    if not name:
        with contextlib.suppress(OSError):
            name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=False).stdout
    return _slug(name.strip() or os.environ.get("USER") or "someone")


def _slug(text: str) -> str:
    return re.sub(r"\s+", "-", text.strip()) or "someone"


def timestamp(when: datetime | None = None) -> str:
    """An RFC 3339 date-time with its offset (§5), in UTC: `2026-11-20T17:00:00Z`."""
    moment = (when or datetime.now(UTC)).astimezone(UTC)
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def instant(text: str) -> str:
    """A time as written by anyone — `2026-11-20`, local `2026-11-20T09:00:00`, or with an offset — in Hive's form."""
    parsed = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()  # a time without an offset is this machine's
    return timestamp(parsed)


def _text(value: Any) -> str:
    """A YAML value as text; a YAML-native timestamp in Hive's form."""
    if isinstance(value, datetime):
        return timestamp(value if value.tzinfo else value.replace(tzinfo=UTC))
    if isinstance(value, date):
        return value.isoformat()
    return "" if value is None else str(value)


# --- paths ------------------------------------------------------------------


def external(target: str) -> bool:
    return "://" in target or target.startswith("git+")


def path(address: str) -> str:
    """An item's address as an OKF path field (§6.2): `trip/dates` → `/trip/dates.md`."""
    return address if external(address) else f"/{address}.md"


def address(value: str, here: str = "") -> str:
    """A path field as an address: from the bundle root (`/a/b.md`) or from the file's folder (`b.md`)."""
    value = str(value).strip()
    if external(value) or not value.endswith(".md"):
        return value
    if value.startswith("/"):
        return value[1:].removesuffix(".md")
    folder = Path(here).parent if here else Path()
    parts: list[str] = []
    for part in (folder / value).parts:
        if part == "..":
            if parts:
                parts.pop()
        elif part not in (".", ""):
            parts.append(part)
    return "/".join(parts).removesuffix(".md")


# --- reading and writing ----------------------------------------------------

_DEPENDS, _SOURCE, _PART_OF = "depends-on", "source", "part-of"
_SUBJECTS = "_subjects/"  # `store.SUBJECTS`: an item's link to its subject is not written; its tags say it
LABEL = "@"  # a tag starting with it is a label, not a subject
PINNED, DONE = "pinned", "done"  # the labels Hive acts on
_PIN_KEYS = ("seen", "reviewed", "by", "evidence")  # what a pinned link records, with `seen-path`
_RESULT = re.compile(r"(?:^|\n\n)\*\*Result\.\*\* (.+)\Z", re.S)


def read(raw: dict[str, Any], here: str = "", body: str = "") -> dict[str, Any]:
    """OKF frontmatter as Hive's fields: title, description, tags, labels, pinned, links, metadata, original.

    `tags` are the subjects; those starting with `@` are labels: `@pinned`,
    `@done`, and a person's own, which come back in `labels` without the `@`.
    `original` keeps the OKF mappings as read, so writing the item back keeps
    whatever another producer put in them (§4.1).
    """
    raw = dict(raw or {})
    meta: dict[str, Any] = {}
    links: list[dict[str, Any]] = []
    original: dict[str, Any] = {}

    kind = str(raw.pop("type", "") or "")
    meta["type"] = kind
    known = KINDS.get(kind.lower())
    if known == "subject":
        meta["subject"] = True
    resource = raw.pop("resource", None)
    if resource:
        meta["url" if known == "link" else "resource"] = _text(resource)

    generated = raw.pop("generated", None)
    if isinstance(generated, dict):
        original["generated"] = dict(generated)
        if generated.get("by"):
            meta["by"] = _text(generated["by"])
        if generated.get("at"):
            meta["created"] = _text(generated["at"])

    sources = raw.pop("sources", None)
    sources = [sources] if isinstance(sources, dict) else sources or []
    original["sources"] = [dict(s) for s in sources if isinstance(s, dict)]
    later = []
    for entry in sources:
        if not isinstance(entry, dict) or not entry.get("resource"):
            continue
        resource = _text(entry["resource"])
        relies, source = entry.get(f"{X}relies"), entry.get(f"{X}source")
        if isinstance(relies, dict):
            links.append({"to": address(resource, here), "rel": _DEPENDS, **_pins(relies, here)})
        elif isinstance(source, dict):
            links.append({"to": address(resource, here), "rel": _SOURCE, **_pins(source, here)})
        elif "evidence" not in meta:
            meta["evidence"] = resource
        else:
            later.append({"evidence": resource, "by": _text(entry.get(f"{X}added-by")), "at": _text(entry.get(f"{X}added-at"))})
    if later:
        meta["corroborated"] = [{k: v for k, v in c.items() if v} for c in later]

    status = raw.pop("status", None)
    superseded = raw.pop("superseded_by", None)
    if superseded and str(status or "") == "deprecated":
        meta["superseded_by"] = address(_text(superseded), here)  # Hive's own: replaced
    else:  # another producer's: kept as it is
        if status is not None:
            original["status"] = status
        if superseded:
            original["superseded_by"] = superseded
    verified = raw.pop("verified", None)
    if verified:
        events = [verified] if isinstance(verified, dict) else verified
        meta["verified"] = [{k: _text(v) for k, v in e.items()} for e in events if isinstance(e, dict)]

    tags = raw.pop("tags", None) or []
    subjects, labels, pinned, done = [], [], False, False
    for tag in [tags] if isinstance(tags, str) else tags:
        text = _text(tag).strip()
        if text.startswith(LABEL):
            name = text[len(LABEL):].strip().lower()
            if name == PINNED:
                pinned = True
            elif name == DONE:
                done = True
            elif name:
                labels.append(name)
        elif text:
            subjects.append(text)
    if known == "todo" or done:
        meta["status"] = DONE if done else "open"
    closed = raw.pop(f"{X}closed", None)
    if isinstance(closed, dict):
        if closed.get("at"):
            meta["done"] = _text(closed["at"])
        if closed.get("by"):
            meta["done_by"] = _text(closed["by"])
    said = _RESULT.search(body.strip()) if done else None
    if said:
        meta["result"] = said.group(1).strip()  # written under the text by `done`

    if raw.get(f"{X}handle") not in (None, ""):
        meta["handle"] = _text(raw.pop(f"{X}handle"))
    if raw.get(f"{X}files"):
        meta["files"] = raw.pop(f"{X}files")
    if raw.get(f"{X}evidence-files"):
        meta["evidence_files"] = raw.pop(f"{X}evidence-files")  # see hive.evidence
    raw.pop(f"{X}not-in-evidence", None)  # a check Hive no longer makes: the next save drops its mark
    under = raw.pop(f"{X}under", None) or []
    for target in [under] if isinstance(under, str) else under:
        if target:
            links.append({"to": address(_text(target), here), "rel": _PART_OF})
    for link in raw.pop(f"{X}links", None) or []:
        if isinstance(link, dict) and link.get("to"):
            entry = {k: v for k, v in link.items() if k not in _PIN_KEYS and k != "seen-path"}
            links.append({**entry, "to": address(_text(link["to"]), here), **_pins(link, here)})

    title = raw.pop("title", None)
    description = raw.pop("description", None)
    meta.update(raw)  # keys Hive does not know, kept as they are
    return {
        "title": _text(title) if title is not None else None,
        "description": _text(description) if description is not None else "",
        "tags": subjects,
        "labels": labels,
        "pinned": pinned,
        "links": links,
        "metadata": meta,
        "original": original,
    }


def _pins(entry: dict[str, Any], here: str) -> dict[str, str]:
    """What a pinned link records: the version it was reviewed against, when, by whom, why, and where it was."""
    out = {key: _text(entry[key]) for key in _PIN_KEYS if entry.get(key)}
    if entry.get("seen-path"):
        out["seen-path"] = address(_text(entry["seen-path"]), here)
    return out


def _pinned(link: Any) -> dict[str, str]:
    out = {key: getattr(link, key) for key in _PIN_KEYS if getattr(link, key)}
    if link.seen_path:
        out["seen-path"] = path(link.seen_path)
    return out


#: Hive fields that are written as OKF or `x-hive-` keys, never as themselves
OWN = {"type", "subject", "url", "resource", "by", "created", "evidence", "corroborated", "superseded_by",
       "verified", "handle", "status", "result", "done", "done_by", "files", "evidence_files"}


def write(node: Any, kind: str) -> dict[str, Any]:
    """Hive's fields as OKF frontmatter, in a stable order; what another producer wrote is kept."""
    meta: dict[str, Any] = node.metadata
    original: dict[str, Any] = getattr(node, "original", {}) or {}
    done = meta.get("status") == DONE
    out: dict[str, Any] = {"type": str(meta.get("type") or TYPES.get(kind, "Note"))}
    out["title"] = node.title
    if node.described:
        out["description"] = node.description
    tags = sorted(node.tags) + [LABEL + PINNED] * node.pinned + [LABEL + DONE] * done
    tags += sorted(LABEL + label for label in node.labels)
    if tags:
        out["tags"] = tags
    resource = meta.get("url") or meta.get("resource")
    if resource:
        out["resource"] = resource
    if meta.get("by") or meta.get("created"):
        generated = {k: v for k, v in (original.get("generated") or {}).items() if k not in ("by", "at")}
        if meta.get("by"):
            generated["by"] = meta["by"]
        if meta.get("created"):
            generated["at"] = meta["created"]
        out["generated"] = generated

    # What another producer put in a source entry is kept; Hive's own keys are written afresh
    kept = {
        str(s.get("resource")): {k: v for k, v in s.items() if k != "resource" and not str(k).startswith(X)}
        for s in original.get("sources") or []
    }
    sources: list[dict[str, Any]] = []
    if meta.get("evidence"):
        sources.append({**kept.get(str(meta["evidence"]), {}), "resource": meta["evidence"]})
    for c in meta.get("corroborated") or []:
        if isinstance(c, dict) and c.get("evidence"):
            entry = {**kept.get(str(c["evidence"]), {}), "resource": c["evidence"]}
            if c.get("by"):
                entry[f"{X}added-by"] = c["by"]
            if c.get("at"):
                entry[f"{X}added-at"] = c["at"]
            sources.append(entry)
    under: list[str] = []
    others: list[dict[str, Any]] = []
    for link in node.links:
        if getattr(link, "via", "") == "text" and not link.seen:
            continue  # it is in the text (hive.textlinks); a pinned dependency is kept here for its pin
        pins = _pinned(link)
        if link.rel in (_DEPENDS, _SOURCE):
            key = f"{X}relies" if link.rel == _DEPENDS else f"{X}source"
            sources.append({**kept.get(path(link.to), {}), "resource": path(link.to), key: pins})
        elif link.rel == _PART_OF and link.to.startswith(_SUBJECTS):
            continue  # its tags say it
        elif link.rel == _PART_OF and not pins:
            under.append(path(link.to))
        else:
            others.append({"to": path(link.to), "rel": link.rel, **pins})
    if sources:
        out["sources"] = sources

    if meta.get("superseded_by"):
        out["status"] = "deprecated"
        out["superseded_by"] = path(str(meta["superseded_by"]))
    else:
        if "status" in original:
            out["status"] = original["status"]
        if "superseded_by" in original:
            out["superseded_by"] = original["superseded_by"]
    if meta.get("verified"):
        out["verified"] = meta["verified"]

    if meta.get("handle"):
        out[f"{X}handle"] = meta["handle"]
    if done and (meta.get("done_by") or meta.get("done")):
        out[f"{X}closed"] = {k: v for k, v in (("by", meta.get("done_by")), ("at", meta.get("done"))) if v}
    if under:
        out[f"{X}under"] = under
    if others:
        out[f"{X}links"] = others
    if meta.get("files"):
        out[f"{X}files"] = meta["files"]
    if meta.get("evidence_files"):
        out[f"{X}evidence-files"] = meta["evidence_files"]
    for key, value in meta.items():  # what Hive does not know
        if key not in OWN and key not in out:
            out[key] = value
    return out
