"""Evidence files: the files a note names as its source, pinned to the version it was written from.

A note that says where it came from (`evidence="pricing.py:14, config.py"`) is only
as good as those files still being what was read. When a note is written, every
file its evidence names inside a git repository is pinned: its path in the
repository, which repository, and the git blob id of its content. When the note
is checked again, each pin is compared with the file as it is now. A file that
changed makes the note need review, with the difference shown, as a dependency on
another item does; a file that is gone does too. `confirm` re-pins them.

Why the difference and not only a flag: measured on four models, a finding whose
evidence had changed, recalled with no warning, gave the old answer 40 times in 40;
with a warning alone no model got it right; with the diff, 40 in 40
(hive-research, docs/CONTEXT-MANAGER.md, Experiment 1).

What this can say, and what it cannot: "unchanged" means the file still holds the
bytes the note was written from, not that the note is right. A source that is not
a file in a repository (a URL, a command's output, a conversation) is not pinned.
A repository that is not on this machine cannot be checked here: its pins stay,
unchecked, and say so.
"""

import difflib
import hashlib
import json
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from hive.store import Node, now, who

KEY = "evidence_files"  # in a node's metadata; written as `x-hive-evidence-files`
NOT_FOUND = "not_in_evidence"  # values the note quotes that its evidence files do not contain
PREFIX = "file:"  # a pinned file as the target of a dependency: `file:shop/pricing.py`

FRESH, STALE, MISSING = "fresh", "stale", "missing"  # the same words as hive.deps

# A path-like word: segments of letters, digits, `.`, `_`, `-`, joined by `/`, ending in an
# extension; optionally `:14` or `:14-20` after it.
_WORD = re.compile(
    r"(?<![\w/.:-])((?:\.{0,2}/)?(?:[\w.-]+/)*[\w-][\w.-]*\.[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*)(?::\d+(?:-\d+)?)?(?![\w/])"
)  # an extension has a letter: `0.2` is a number, not a file
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
# The version a record says it read, after the path: `pricing.py:14 @ 3f2a9c1` (a blob or a commit)
_AT = re.compile(r"\s*@\s*([0-9a-f]{7,40})\b")


def target(path: str) -> str:
    """A pinned file as the target of a dependency."""
    return PREFIX + path


def is_target(name: str) -> bool:
    return name.startswith(PREFIX)


def shown(name: str) -> str:
    """A pinned file as a line mentions it."""
    return f"{name[len(PREFIX):]} (evidence file)"


def versioned(text: str) -> list[tuple[str, str]]:
    """The path-like words in a source, in order, once each, with the version given after one ('' if none)."""
    text = _URL.sub(" ", text)
    found: dict[str, str] = {}
    for match in _WORD.finditer(text):
        at = _AT.match(text, match.end())
        found.setdefault(match.group(1), at.group(1) if at else "")
    return list(found.items())


def mentioned(text: str) -> list[str]:
    """The path-like words in a source, in order, once each; URLs are not files."""
    return [word for word, _ in versioned(text)]


def blob_id(data: bytes) -> str:
    """The id git gives this content as a blob (SHA-1 repositories)."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's own id


def _git(top: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=top, capture_output=True, check=False)


def _blob_at(top: Path, path: str, version: str) -> str:
    """The blob a given version names for this file: the blob itself, or the file in that commit ('' if neither)."""
    for spec in (f"{version}^{{blob}}", f"{version}:{path}"):
        result = _git(top, "rev-parse", "--verify", "--quiet", spec)
        if result.returncode == 0:
            return result.stdout.decode().strip()
    return ""


@cache
def _toplevel(directory: str) -> Path | None:
    """The top of the git repository `directory` is in, if any."""
    result = _git(Path(directory), "rev-parse", "--show-toplevel")
    return Path(result.stdout.decode().strip()).resolve() if result.returncode == 0 else None


@cache
def identity(top: Path) -> str:
    """A name for a repository that is the same on every machine: its origin, else its folder.

    `git@github.com:o/shop.git` and `https://github.com/o/shop` are both `github.com/o/shop`.
    """
    url = _git(top, "config", "--get", "remote.origin.url").stdout.decode().strip()
    if not url:
        return f"local/{top.name}"
    url = re.sub(r"^[a-z][a-z0-9+.-]*://", "", url, flags=re.I)  # the scheme
    url = re.sub(r"^[^@/]+@", "", url)  # user and password
    url = re.sub(r"^([^/:]+):(?!\d+/)", r"\1/", url)  # scp form: host:path
    return re.sub(r"\.git/?$", "", url).rstrip("/")


# ── where each repository is on this machine ─────────────────────────────────


def _registry() -> Path:
    """Kept in Hive's cache, not in the hive: where a repository is depends on the machine."""
    return Path(os.environ.get("HIVE_CACHE") or Path.home() / ".cache" / "hive") / "repositories.json"


def _known() -> dict[str, str]:
    try:
        data = json.loads(_registry().read_text())
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


KEEP_MAX = 1_000_000  # bytes: a pinned version git does not hold is kept in the cache up to this size


def _kept(blob: str) -> Path:
    return _registry().parent / "evidence" / blob[:2] / blob


def _keep(top: Path, blob: str, data: bytes) -> None:
    """Keep the pinned version when git does not hold it (a file not committed yet), so its diff can be shown.

    In Hive's cache, not in the repository: pinning never writes to someone's repository.
    """
    if len(data) > KEEP_MAX or _git(top, "cat-file", "-e", blob).returncode == 0:
        return
    path = _kept(blob)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _version(top: Path, blob: str) -> bytes | None:
    """The content of a pinned version: from git, else from the cache."""
    found = _git(top, "cat-file", "-p", blob)
    if found.returncode == 0:
        return found.stdout
    path = _kept(blob)
    return path.read_bytes() if path.is_file() else None


def _remember(name: str, top: Path) -> None:
    known = _known()
    if known.get(name) == str(top):
        return
    known[name] = str(top)
    path = _registry()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(known, indent=1, sort_keys=True) + "\n")


def locate(name: str) -> Path | None:
    """Where the repository called `name` is on this machine: the one here, else where it was last seen."""
    here = _toplevel(str(Path.cwd()))
    if here is not None and identity(here) == name:
        return here
    seen = _known().get(name)
    if seen and Path(seen).is_dir():
        top = _toplevel(seen)
        if top is not None and identity(top) == name:
            return top
    return None


# ── pinning ──────────────────────────────────────────────────────────────────


def pin(sources: list[str], start: Path | None = None, trigger: str = "") -> list[dict[str, str]]:
    """Pins for every file the sources name inside a git repository, as they are now.

    A path is looked for from `start` (default: here), then from the top of its
    repository. Words that are not files there are left alone. A path followed by a
    version (`pricing.py:14 @ 3f2a9c1`, a blob or a commit, as a captured record
    gives it) is pinned at that version, so a change made since it was read shows.
    """
    start = (start or Path.cwd()).resolve()
    here = _toplevel(str(start))
    pins: dict[tuple[str, str], dict[str, str]] = {}
    for source in sources:
        for word, version in versioned(source):
            given = Path(word)
            candidates = [given] if given.is_absolute() else [start / given] + ([here / given] if here else [])
            found = next((c.resolve() for c in candidates if c.is_file()), None)
            if found is None:
                continue
            top = _toplevel(str(found.parent))
            if top is None:
                continue
            name, path = identity(top), found.relative_to(top).as_posix()
            if (name, path) in pins:
                continue
            _remember(name, top)
            # The version it says it read, when it says one; else the file as it is now
            blob = _blob_at(top, path, version) if version else ""
            if not blob:
                data = found.read_bytes()
                blob = blob_id(data)
                _keep(top, blob, data)
            pins[(name, path)] = {"path": path, "repo": name, "blob": blob, "at": now(), "by": who(trigger)}
    return list(pins.values())


def pins_of(node: Node) -> list[dict[str, str]]:
    return [p for p in node.metadata.get(KEY) or [] if isinstance(p, dict) and p.get("path") and p.get("blob")]


def merge(node: Node, new: list[dict[str, str]]) -> None:
    """Add pins to a node: a file pinned again takes its new version."""
    fresh = {(p["repo"], p["path"]): p for p in new}
    kept = [p for p in pins_of(node) if (p.get("repo"), p["path"]) not in fresh]
    if kept or fresh:
        node.metadata[KEY] = kept + list(fresh.values())


def prune(node: Node, sources: list[str]) -> None:
    """Drop the pins of files that none of the node's sources names any more."""
    words = [word.lstrip("./") for source in sources for word in mentioned(source)]
    kept = [
        p for p in pins_of(node)
        if any(p["path"] == w or p["path"].endswith("/" + w) or w.endswith("/" + p["path"]) for w in words)
    ]
    if kept:
        node.metadata[KEY] = kept
    else:
        node.metadata.pop(KEY, None)


# ── the admission check ──────────────────────────────────────────────────────

_QUOTED = re.compile(r"`([^`]{2,60})`")
# A decimal, a number of two digits or more, or one written with thousands separators (`147,876`);
# a sentence's last word too (`$75.`)
_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{2,})(?!\w|[.,]\d)")
_ANY_NUMBER = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d]|,\d{3})")


def _value(text: str) -> float:
    """A number as written, as a value: `147,876` is 147876."""
    return float(text.replace(",", ""))
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+Z?)?\b")


def values(text: str) -> list[str]:
    """The exact values a note quotes: `code` in backticks, and numbers (a decimal, or two digits or more).

    Not values: URLs, dates, and file names with their line numbers (`pricing.py:14`).
    """
    text = _DATE.sub(" ", _URL.sub(" ", text))
    quoted = [q for q in _QUOTED.findall(text) if not _WORD.fullmatch(q.strip())]
    plain = _WORD.sub(" ", text)
    return list(dict.fromkeys(quoted + _NUMBER.findall(plain)))


def _pinned_text(p: dict[str, Any]) -> str:
    """A pinned file's text at its pinned version ('' when it cannot be had here)."""
    top = locate(str(p.get("repo", "")))
    if top is None:
        return ""
    path = top / p["path"]
    if path.is_file() and blob_id(path.read_bytes()) == p["blob"]:
        return path.read_text(errors="replace")
    old = _version(top, p["blob"])
    return old.decode(errors="replace") if old is not None else ""


def gone(node: Node, item: "Checked") -> list[str] | None:
    """The values a note quotes that this file held when pinned and no longer holds.

    A change elsewhere in the file leaves them all there ([]); a change to the fact itself takes
    one away (`50.00` after the minimum went to `75.00`), which says where to look first. None when
    the file held none of them then, or it cannot be read here.
    """
    top = locate(str(item.pin.get("repo", "")))
    if top is None or not (top / item.pin["path"]).is_file():
        return None
    old = _version(top, str(item.pin["blob"]))
    if old is None:
        return None

    def holds(text: str) -> "Callable[[str], bool]":
        numbers = {_value(n) for n in _ANY_NUMBER.findall(text)}
        return lambda v: _value(v) in numbers if _NUMBER.fullmatch(v) else v in text

    was = holds(old.decode(errors="replace"))
    held = [v for v in values(f"{node.title}\n{node.content}") if was(v)]
    if not held:
        return None
    now_holds = holds((top / item.pin["path"]).read_text(errors="replace"))
    return [v for v in held if not now_holds(v)]


def admit(node: Node) -> list[str]:
    """Check what a note quotes against the files its evidence names, and mark what is not there.

    Measured in the folded-context prototype, a 9B model that trusted a note it had
    invented went wrong; refusing notes whose values no result contained stopped it
    (hive-research, docs/CONTEXT-EVIDENCE.md). A note is kept either way, since a person may know what no
    file says; the values not found are marked on it, and shown wherever it is.

    Returns:
        The values not found ([] when every one is there, or it names no file).
    """
    texts = [_pinned_text(p) for p in pins_of(node)]
    texts = [t for t in texts if t]
    # A number is the same value however it is written (`50` is `50.00`), and a whole number in the
    # file, never a piece of a longer one (`40` is not in `1405`); code in backticks is matched as written
    numbers = {_value(n) for t in texts for n in _ANY_NUMBER.findall(t)}
    missing = [
        v for v in values(f"{node.title}\n{node.content}")
        if (_value(v) not in numbers if _NUMBER.fullmatch(v) else not any(v in t for t in texts))
    ] if texts else []
    if missing:
        node.metadata[NOT_FOUND] = missing
    else:
        node.metadata.pop(NOT_FOUND, None)
    return missing


# ── checking ─────────────────────────────────────────────────────────────────


@dataclass
class Checked:
    """One pinned file, as it stands now."""

    name: str  # the dependency target: file:<path>
    pin: dict[str, Any]
    state: str = FRESH  # fresh, stale, missing; "" when it cannot be checked here
    diff: str = ""


def _text(data: bytes) -> list[str]:
    return data.decode("utf-8", errors="replace").splitlines()


def check(node: Node) -> list[Checked]:
    """Every pinned file of a node, compared with what it holds now.

    A file in a repository that is not on this machine comes back with no state.
    """
    found = []
    for p in pins_of(node):
        item = Checked(target(p["path"]), p)
        top = locate(str(p.get("repo", "")))
        if top is None:
            item.state = ""
        elif not (top / p["path"]).is_file():
            item.state = MISSING
        else:
            data = (top / p["path"]).read_bytes()
            if blob_id(data) != p["blob"]:
                item.state = STALE
                old = _version(top, p["blob"])
                if old is None:
                    item.diff = "(the pinned version is not in the repository, so there is no diff)"
                else:
                    item.diff = "\n".join(difflib.unified_diff(
                        _text(old), _text(data), lineterm="",
                        fromfile=f"{p['path']} @ {p['blob'][:12]}", tofile=f"{p['path']} now",
                    ))
        found.append(item)
    return found


def repin(node: Node, names: set[str], trigger: str = "") -> list[str]:
    """Pin these files of a node again as they are now; a file that is gone loses its pin.

    Returns:
        The targets re-pinned or dropped.
    """
    done: list[str] = []
    kept: list[dict[str, Any]] = []
    for item in check(node):
        if item.name not in names or item.state not in (STALE, MISSING):
            kept.append(item.pin)
            continue
        done.append(item.name)
        top = locate(str(item.pin.get("repo", "")))
        if item.state == STALE and top is not None:
            data = (top / item.pin["path"]).read_bytes()
            blob = blob_id(data)
            _keep(top, blob, data)
            kept.append({**item.pin, "blob": blob, "at": now(), "by": who(trigger)})
    if done:
        if kept:
            node.metadata[KEY] = kept
        else:
            node.metadata.pop(KEY, None)
    return done
