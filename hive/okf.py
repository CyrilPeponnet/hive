"""The Open Knowledge Format (OKF v0.3): how an item is written on disk.

A hive is an OKF bundle (github.com/open-knowledge-format, SPEC.md v0.3): a
directory of Markdown files, each a concept with YAML frontmatter, and a
bundle-root `index.md` declaring `okf_version`. Every item says what it is
(`type`), who wrote it and when (`generated`), what backs it (`sources`), who
reviewed it (`verified`), and what replaced it (`status: deprecated`,
`superseded_by`). What only Hive needs — short ids, to-do state, typed links,
dependency pins, kept files — is under `x-hive-` keys, which the spec leaves
to producers; keys Hive does not know are kept as they are, at every level.

The rest of Hive works with the same fields it always had; this module is
the one place that turns them into OKF and back:

    type                    the kind: Note, To-do, Link, Subject, Project
    resource                a link's URL
    generated {by, at}      `by` (an actor) and `created` (the last meaningful change)
    sources [{resource}]    `evidence`, then each source that corroborated it,
                            then each item it relies on (with its pin)
    status, superseded_by   `superseded_by`, for a replaced item
    verified [{by, at}]     reviews recorded with `hive confirm`
    x-hive-*                handle, hot, state, result, done, files, links, keywords
"""

import contextlib
import os
import re
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

OKF_VERSION = "0.3"
INDEX, LOG = "index.md", "log.md"  # reserved: never items (§3.1)

#: Hive's kinds as OKF types, and back (a type Hive does not know is read as a note)
TYPES = {"note": "Note", "todo": "To-do", "link": "Link", "subject": "Subject", "project": "Project"}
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

_DEPENDS = "depends-on"


#: Hive fields written as `x-hive-<name>` with their value as it is
_PLAIN = {"handle": "handle", "result": "result", "done": "done", "done_by": "done-by", "files": "files"}


def read(raw: dict[str, Any], here: str = "") -> dict[str, Any]:
    """OKF frontmatter as Hive's fields: title, description, tags, hot, keywords, links, metadata, original.

    `original` keeps the OKF mappings as read, so writing the item back keeps
    whatever another producer put in them (§4.1).
    """
    raw = dict(raw or {})
    meta: dict[str, Any] = {}
    links: list[dict[str, Any]] = []
    original: dict[str, Any] = {}

    kind = str(raw.pop("type", "") or "")
    meta["type"] = kind
    if KINDS.get(kind.lower()) == "subject":
        meta["subject"] = True
    resource = raw.pop("resource", None)
    if resource:
        meta["url" if KINDS.get(kind.lower()) == "link" else "resource"] = _text(resource)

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
        if entry.get(f"{X}relies"):
            link = {"to": address(resource, here), "rel": _DEPENDS}
            for key in ("seen", "reviewed", "by", "evidence", "seen-path"):
                if entry.get(f"{X}{key}"):
                    link[key] = address(_text(entry[f"{X}{key}"]), here) if key == "seen-path" else _text(
                        entry[f"{X}{key}"]
                    )
            links.append(link)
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

    hot = bool(raw.pop(f"{X}hot", False))
    keywords = raw.pop(f"{X}keywords", None) or []
    for key, name in _PLAIN.items():
        if raw.get(f"{X}{name}") not in (None, ""):
            value = raw.pop(f"{X}{name}")
            meta[key] = value if key == "files" else _text(value)
        else:
            raw.pop(f"{X}{name}", None)
    state = raw.pop(f"{X}state", None)
    if state:
        meta["status"] = str(state)
    for link in raw.pop(f"{X}links", None) or []:
        if isinstance(link, dict) and link.get("to"):
            links.append({**link, "to": address(_text(link["to"]), here)})

    title = raw.pop("title", None)
    description = raw.pop("description", None)
    tags = raw.pop("tags", None) or []
    meta.update(raw)  # keys Hive does not know, kept as they are
    return {
        "title": _text(title) if title is not None else None,
        "description": _text(description) if description is not None else "",
        "tags": [tags] if isinstance(tags, str) else list(tags),
        "hot": hot,
        "keywords": list(keywords),
        "links": links,
        "metadata": meta,
        "original": original,
    }


#: Hive fields that are written as OKF or `x-hive-` keys, never as themselves
OWN = {"type", "subject", "url", "resource", "by", "created", "evidence", "corroborated", "superseded_by",
       "verified", "handle", "status", "result", "done", "done_by", "files"}


def write(node: Any, kind: str) -> dict[str, Any]:
    """Hive's fields as OKF frontmatter, in a stable order; what another producer wrote is kept."""
    meta: dict[str, Any] = node.metadata
    original: dict[str, Any] = getattr(node, "original", {}) or {}
    out: dict[str, Any] = {"type": str(meta.get("type") or TYPES.get(kind, "Note"))}
    out["title"] = node.title
    if node.described:
        out["description"] = node.description
    if node.tags:
        out["tags"] = sorted(node.tags)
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
    others = []
    for link in node.links:
        if link.rel == _DEPENDS:
            entry = {**kept.get(path(link.to), {}), "resource": path(link.to), f"{X}relies": True}
            for key in ("seen", "reviewed", "by", "evidence"):
                if getattr(link, key):
                    entry[f"{X}{key}"] = getattr(link, key)
            if link.seen_path:
                entry[f"{X}seen-path"] = path(link.seen_path)
            sources.append(entry)
        else:
            others.append({"to": path(link.to), "rel": link.rel})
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
    if node.hot:
        out[f"{X}hot"] = True
    if node.keywords:
        out[f"{X}keywords"] = sorted(node.keywords)
    if meta.get("status"):
        out[f"{X}state"] = meta["status"]
    for key, name in _PLAIN.items():
        if key != "handle" and meta.get(key):
            out[f"{X}{name}"] = meta[key]
    if others:
        out[f"{X}links"] = others
    for key, value in meta.items():  # what Hive does not know
        if key not in OWN and key not in out:
            out[key] = value
    return out
