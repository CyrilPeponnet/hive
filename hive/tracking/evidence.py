"""Evidence files: the files a note names as its source, pinned to the version it was written from.

A note that says where it came from (`evidence="pricing.py:14, config.py"`) is only
as good as those files still being what was read. When a note is written, every
file its evidence names inside a git repository is pinned: its path in the
repository, which repository, and the git blob id of its content. When the note
is checked again, each pin is compared with the file as it is now. A file that
changed puts the note to review, with the difference shown, as a dependency on
another item does; a file that is gone does too. `confirm` re-pins them.

A source may name a part of a file: `design.md#the-cost-law` (a Markdown heading,
with what sits under it) or `pricing.py:14-20` (a range of lines). Only a change to
that part makes the note need review, wherever in the file the part has moved; a
long document cited by many notes no longer flags them all on every edit. A
single line (`pricing.py:14`) says where to look, and pins the whole file.

Why the difference and not only a flag: measured on four models, a finding whose
evidence had changed, recalled with no warning, gave the old answer 40 times in 40;
with a warning alone no model got it right; with the diff, 40 in 40
(hive-research, notebook/write-up/design/, Experiment 1).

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
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from hive.core import git, hives
from hive.core.store import Node, now, who

HOME = "~"  # the repo of a file outside any repository: stored home-relative, never as an absolute path
KEY = "evidence_files"  # in a node's metadata; written as `x-hive-evidence-files`
PREFIX = "file:"  # a pinned file as the target of a dependency: `file:shop/pricing.py`

SAME, CHANGED, DELETED = "same", "changed", "deleted"  # the same words as hive.tracking.deps

# A path-like word: segments of letters, digits, `.`, `_`, `-`, joined by `/`, ending in an
# extension; optionally `:14`, `:14-20` or `#a-heading` after it.
_WORD = re.compile(
    r"(?<![\w/.:~-])((?:~/|\.{0,2}/)?(?:[\w.-]+/)*[\w-][\w.-]*\.[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*)"
    r"(?::(\d+)(?:-(\d+))?|#([\w-]+))?(?![\w/])"
)  # an extension has a letter: `0.2` is a number, not a file
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t#]*$")
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
# The version a record says it read, after the path: `pricing.py:14 @ 3f2a9c1` (a blob or a commit)
_AT = re.compile(r"\s*@\s*([0-9a-f]{7,40})\b")


RUN = "run:"  # a source that is a measurement (`run: batch 4, 22 runs`): said, never a file to watch nor a note


def measured(source: str) -> bool:
    return source.strip().lower().startswith(RUN)


def target(path: str) -> str:
    """A pinned file (or part of one: `doc.md#heading`) as the target of a dependency."""
    return PREFIX + path


def label(pin: dict[str, Any]) -> str:
    """A pin as a source names it: the file's path, and the part of it when it is a part."""
    home = "~/" if pin.get("repo") == HOME else ""
    return home + str(pin["path"]) + str(pin.get("section") or "")


def is_target(name: str) -> bool:
    return name.startswith(PREFIX)


def whole(name: str) -> str:
    """The file a target names, without the part: `file:doc.md#cost` is `file:doc.md`."""
    return re.sub(r"(#[\w-]+|:\d+(-\d+)?)$", "", name)


def shown(name: str) -> str:
    """A pinned file as a line mentions it."""
    return f"{name[len(PREFIX):]} (evidence file)"


def cited(text: str) -> list[tuple[str, str, str]]:
    """The files a source names, in order, once each: (path, part, version given after it).

    The part is `#heading`, `:14-20` or `:14`, '' for the whole file; the version '' when none is given.
    """
    if measured(text):
        return []
    text = _URL.sub(" ", text)
    found: dict[tuple[str, str], str] = {}
    for match in _WORD.finditer(text):
        path, first, last, heading = match.groups()
        part = f"#{heading.lower()}" if heading else f":{first}-{last}" if last else f":{first}" if first else ""
        at = _AT.match(text, match.end())
        found.setdefault((path, part), at.group(1) if at else "")
    return [(path, part, version) for (path, part), version in found.items()]


def mentioned(text: str) -> list[str]:
    """The path-like words in a source, in order, once each; URLs are not files."""
    return list(dict.fromkeys(path for path, _, _ in cited(text)))


# ── a part of a file ─────────────────────────────────────────────────────────


def slug(heading: str) -> str:
    """A heading's anchor, as GitHub writes it: `## The cost law (J)` is `the-cost-law-j`."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def span(lines: list[str], part: str) -> tuple[int, int] | None:
    """Where a part is among a file's lines, as [start, end); None when the file has no such part.

    A heading's part runs to the next heading of the same level or higher, so it holds its
    subsections; a heading inside a fenced code block is not one.
    """
    if part.startswith(":"):
        lines_ = [int(n) for n in part[1:].split("-")]
        first, last = min(lines_), max(lines_)
        return (first - 1, min(last, len(lines))) if 1 <= first <= len(lines) else None
    want, start, level, fence = part.lstrip("#"), -1, 0, ""
    for i, line in enumerate(lines):
        opened = _FENCE.match(line)
        if opened and (not fence or opened.group(1).startswith(fence)):
            fence = "" if fence else opened.group(1)
            continue
        heading = None if fence else _HEADING.match(line)
        if heading is None:
            continue
        if start < 0:
            if slug(heading.group(2)) == want:
                start, level = i, len(heading.group(1))
        elif len(heading.group(1)) <= level:
            return start, i
    return (start, len(lines)) if start >= 0 else None


def _holds(lines: list[str], block: list[str]) -> bool:
    """Whether these lines hold the block, in one piece, anywhere."""
    size = len(block)
    return any(lines[i:i + size] == block for i in range(len(lines) - size + 1))


def _counterpart(old: list[str], new: list[str], start: int, end: int) -> tuple[int, int]:
    """Where lines [start, end) of the old version are in the new one, as [start, end) there.

    Lines inserted inside the range are in it; lines inserted just before or after it are not.
    """
    ops = [op for op in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes() if op[1] < op[2]]

    def at(k: int, closing: bool) -> int:
        for tag, i1, i2, j1, j2 in ops:
            if (i1 < k <= i2) if closing else (i1 <= k < i2):
                return j1 + (k - i1) if tag == "equal" else (j2 if closing else j1)
        return len(new) if closing else 0

    return at(start, False), at(end, True)


def compare_part(pin: dict[str, Any], old: bytes, new: bytes, where: str = "") -> tuple[str, str]:
    """How a pinned part of a file stands now, as (state, diff).

    A heading's part is found again by its heading, wherever it now is: unchanged, changed
    (the diff of the two), or gone. A range of lines is unchanged while the file still holds
    those lines in one piece, wherever they moved; else the diff is of those lines and what they became.
    """
    part, path, blob = str(pin["section"]), str(pin["path"]), str(pin["blob"])
    here = where or path
    was, now_ = _text(old), _text(new)
    found = span(was, part)
    if found is None:  # the pinned version has no such part (pinned by hand): the whole file
        return CHANGED, "\n".join(difflib.unified_diff(was, now_, lineterm="", fromfile=f"{path} @ {blob[:12]}",
                                                      tofile=f"{here} now"))
    block = was[found[0]:found[1]]
    if part.startswith(":"):
        if _holds(now_, block):
            return SAME, ""
        there, until = _counterpart(was, now_, *found)
        now_at = f"{here}:{there + 1}-{until} now" if until > there else f"{here}: these lines are gone"
        return CHANGED, "\n".join(difflib.unified_diff(block, now_[there:until], lineterm="",
                                                      fromfile=f"{path}{part} @ {blob[:12]}", tofile=now_at))
    there = span(now_, part)
    current = now_[there[0]:there[1]] if there else []
    if current == block:
        return SAME, ""
    diff = "\n".join(difflib.unified_diff(block, current, lineterm="", fromfile=f"{path}{part} @ {blob[:12]}",
                                          tofile=f"{here}{part} now" if there else f"{here}: no such heading now"))
    return (CHANGED if there else DELETED), diff


def part_text(pin: dict[str, Any], data: bytes, pinned: bool) -> str:
    """The text of a pin's part in this version of the file (the whole of it for a whole-file pin).

    For a range of lines, the pinned version's lines; the file as it is now, whole, since they may have moved.
    """
    text = data.decode(errors="replace")
    part = str(pin.get("section") or "")
    if not part or (part.startswith(":") and not pinned):
        return text
    lines = text.splitlines()
    found = span(lines, part)
    return "\n".join(lines[found[0]:found[1]]) if found else ""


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
    """Keep the pinned version of a file in a repository, not ignored, when git does not hold it (not committed
    yet), so its diff can be shown.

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
    found = git.read(blob, top)
    if found is not None:
        return found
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


def home_relative(path: Path) -> str:
    try:
        return "~/" + path.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return str(path)


def locate(name: str) -> Path | None:
    """Where the repository called `name` is on this machine: the one here, else where it was last seen."""
    if name == HOME:
        return Path.home().resolve()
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

    From outside (hive serve --public), none: the files here are not the caller's to read, and a pin's diff
    would show them, another hive's included.
    """
    if hives.restricted():
        return []
    start = (start or Path.cwd()).resolve()
    here = _toplevel(str(start))
    pins: dict[tuple[str, str, str], dict[str, str]] = {}
    for source in sources:
        for word, part, version in cited(source):
            given = Path(word).expanduser()
            candidates = [given] if given.is_absolute() else [start / given] + ([here / given] if here else [])
            found = next((c.resolve() for c in candidates if c.is_file()), None)
            if found is None:
                continue
            top = _toplevel(str(found.parent))
            if top is None:
                home = Path.home().resolve()
                if not found.is_relative_to(home):
                    continue
                top, name, path = home, HOME, found.relative_to(home).as_posix()
            else:
                name, path = identity(top), found.relative_to(top).as_posix()
            if (name, path, part) in pins:
                continue
            if name != HOME:
                _remember(name, top)
            # The version it says it read, when it says one; else the file as it is now. A file outside any
            # repository, or one git ignores (.env, secrets): its fingerprint only, never what it holds
            held = name != HOME and _git(top, "check-ignore", "-q", "--", path).returncode != 0
            blob = _blob_at(top, path, version) if version and held else ""
            if not blob:
                data = found.read_bytes()
                blob = blob_id(data)
                if held:
                    _keep(top, blob, data)
            if part:  # a heading the file does not have, or lines past its end: the whole file
                held = _version(top, blob)
                if held is None or span(_text(held), part) is None:
                    part = ""
                    if (name, path, part) in pins:
                        continue
            pins[(name, path, part)] = {
                "path": path, **({"section": part} if part else {}), "repo": name, "blob": blob,
                "at": now(), "by": who(trigger),
            }
    return list(pins.values())


def pins_of(node: Node) -> list[dict[str, str]]:
    return [p for p in node.metadata.get(KEY) or [] if isinstance(p, dict) and p.get("path") and p.get("blob")]


def _key(pin: dict[str, Any]) -> tuple[str, str, str]:
    return str(pin.get("repo", "")), str(pin["path"]), str(pin.get("section") or "")


def merge(node: Node, new: list[dict[str, str]]) -> None:
    """Add pins to a node: a file (or a part of one) pinned again takes its new version."""
    fresh = {_key(p): p for p in new}
    kept = [p for p in pins_of(node) if _key(p) not in fresh]
    if kept or fresh:
        node.metadata[KEY] = kept + list(fresh.values())


def prune(node: Node, sources: list[str]) -> None:
    """Drop the pins of files (or parts of files) that none of the node's sources names any more."""
    named = [(word.lstrip("./"), part) for source in sources for word, part, _ in cited(source)]
    kept = [
        p for p in pins_of(node)
        if any(
            (p["path"] == w or p["path"].endswith("/" + w) or w.endswith("/" + p["path"]))
            and part in ("", str(p.get("section") or ""))
            for w, part in named
        )
    ]
    if kept:
        node.metadata[KEY] = kept
    else:
        node.metadata.pop(KEY, None)


# ── the values a note quotes, for when its evidence changes ─────────────────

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


def gone(node: Node, item: "Checked") -> list[str] | None:
    """The values a note quotes that this file held when pinned and no longer holds.

    Only values the file held count: a number the note derived, measured or took from elsewhere
    is not looked for. (Hive once also marked, when a note was written, every value its files did
    not contain; in practice every mark was such a number, so the check was taken out.)

    A change elsewhere in the file leaves them all there ([]); a change to the fact itself takes
    one away (`50.00` after the minimum went to `75.00`), which says where to look first. None when
    the file held none of them then, or it cannot be read here.
    """
    top = locate(str(item.pin.get("repo", "")))
    if top is None or not (top / item.now).is_file():
        return None
    old = _version(top, str(item.pin["blob"]))
    if old is None:
        return None

    def holds(text: str) -> "Callable[[str], bool]":
        numbers = {_value(n) for n in _ANY_NUMBER.findall(text)}
        return lambda v: _value(v) in numbers if _NUMBER.fullmatch(v) else v in text

    was = holds(part_text(item.pin, old, pinned=True))
    held = [v for v in values(f"{node.title}\n{node.content}") if was(v)]
    if not held:
        return None
    now_holds = holds(part_text(item.pin, (top / item.now).read_bytes(), pinned=False))
    return [v for v in held if not now_holds(v)]


# ── a change elsewhere in a whole file ───────────────────────────────────────

# A name a note gives of what it read: `pin_of`, `fetchAll`, `D45`, `h2o`, a call `confirm(`
_NAMED = re.compile(r"\b([A-Za-z_]\w*_\w+|[a-z]+[A-Z]\w*|[A-Za-z]+\d\w*)\b|\b([A-Za-z_]\w{2,})\(")
LONG = 150  # a whole file longer than this is better cited by its lines or a heading


def _holder(text: str) -> "Callable[[str], bool]":
    numbers = {_value(n) for n in _ANY_NUMBER.findall(text)}
    return lambda v: _value(v) in numbers if _NUMBER.fullmatch(v) else v in text


def _headings(lines: list[str]) -> list[str]:
    fence, found = "", []
    for line in lines:
        opened = _FENCE.match(line)
        if opened and (not fence or opened.group(1).startswith(fence)):
            fence = "" if fence else opened.group(1)
        elif not fence and (heading := _HEADING.match(line)):
            found.append(heading.group(2))
    return found


def named(text: str) -> list[str]:
    """What a note names that a file can hold: quoted values, numbers, names like `pin_of`, the files it names."""
    plain = _DATE.sub(" ", _URL.sub(" ", text))
    words = [a or b for a, b in _NAMED.findall(_WORD.sub(" ", plain))]
    files = [Path(path).name for path in mentioned(text)]
    return list(dict.fromkeys(values(text) + words + files))


def elsewhere(text: str, path: str, old: bytes, new: bytes) -> str:
    """Why a change to a whole file a note cites leaves what it names alone: "nothing it names changed: a, b";
    '' when a changed line (or one of the two around it) holds one of them, or the note names nothing the file held,
    so that Hive cannot tell. Numbers alone are not enough to tell."""
    was, now_ = _text(old), _text(new)
    before = _holder("\n".join(was))
    held = [w for w in named(text) if w != Path(path).name and before(w)]
    lowered = text.lower()
    parts = [h for h in _headings(was) if len(h) > 3 and h.lower() in lowered]
    if not parts and all(_NUMBER.fullmatch(w) for w in held):  # numbers alone say too little: it may be about them
        return ""
    def section(lines: list[str], heading: str) -> list[str]:
        found = span(lines, "#" + slug(heading))
        return lines[slice(*found)] if found else []

    if any(section(was, h) != section(now_, h) for h in parts):  # a part it names changed
        return ""
    near = [line[1:] for line in difflib.unified_diff(was, now_, lineterm="", n=2)
            if line[:1] in "+- " and not line.startswith(("+++", "---"))]
    touched = _holder("\n".join(near))
    if any(touched(w) for w in held):
        return ""
    shown = held + parts
    return "nothing it names changed: " + ", ".join(shown[:4]) + (", …" if len(shown) > 4 else "")


def long_files(pins: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """The whole files among these pins longer than LONG lines, with their length: better cited by a part."""
    found = []
    for p in pins:
        top = locate(str(p.get("repo", "")))
        data = _version(top, str(p["blob"])) if top is not None and not p.get("section") else None
        if data is not None and len(_text(data)) > LONG:
            found.append((label(p), len(_text(data))))
    return found


def narrower(pins: list[dict[str, Any]]) -> list[str]:
    """A hint for each whole long file cited: name what was read, so only a change there flags it."""
    return [f"{name} is {count} lines: name what you read, {name}:120-160 or {name}#a-heading, so only a change "
            "there flags it" for name, count in long_files(pins)]


# ── checking ─────────────────────────────────────────────────────────────────


@dataclass
class Checked:
    """One pinned file, as it stands now."""

    name: str  # the dependency target: file:<path>, or file:<path>#<heading> for a part
    pin: dict[str, Any]
    state: str = SAME  # same, changed, deleted; "" when it cannot be checked here
    diff: str = ""
    now: str = ""  # where the file is now: its path, or where git moved it
    said: str = ""  # what happened to it, when more than changed or missing: "moved to …", "deleted in …"
    quiet: str = ""  # a whole file that changed elsewhere than what the note names: why it does not need you


def _text(data: bytes) -> list[str]:
    return data.decode("utf-8", errors="replace").splitlines()


_HEADS: dict[Path, tuple[float, str]] = {}


def _head(top: Path) -> str:
    """The repository's HEAD, asked at most every two seconds: a check asks it for every file it follows."""
    when, sha = _HEADS.get(top, (0.0, ""))
    if time.monotonic() - when > 2:
        sha = _git(top, "rev-parse", "HEAD").stdout.decode().strip()
        _HEADS[top] = (time.monotonic(), sha)
    return sha


def _history(top: Path) -> dict[str, tuple[str, str]]:
    """What git last did to each path it added, renamed or deleted: (where it went, '') when renamed, ('', "a1b2c3d:
    its subject") when deleted, ('', '') when it is still there. One walk of the history per repository, kept while
    HEAD stays where it is."""
    return _walk(top, _head(top))


@cache
def _walk(top: Path, head: str) -> dict[str, tuple[str, str]]:
    kept = _registry().parent / "moves" / f"{hashlib.sha1(str(top).encode()).hexdigest()[:12]}.json"  # noqa: S324
    try:
        cached = json.loads(kept.read_text())
        if cached.get("head") == head:
            return {k: (v[0], v[1]) for k, v in cached["moves"].items()}
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    out = _git(top, "log", "-M", "--name-status", "--format=%x00%h%x1f%s", "--diff-filter=DRA", "HEAD").stdout
    found: dict[str, tuple[str, str]] = {}
    for commit in out.decode(errors="replace").split("\0")[1:]:
        head_line, *changes = commit.strip("\n").splitlines()
        sha, _, subject = head_line.partition("\x1f")
        for fields in (change.split("\t") for change in changes if change):
            if fields[0].startswith("R") and len(fields) == 3:
                found.setdefault(fields[2], ("", ""))
                found.setdefault(fields[1], (fields[2], ""))
            elif fields[0] == "D" and len(fields) == 2:
                found.setdefault(fields[1], ("", f"{sha}: {subject}"))
            elif len(fields) == 2:
                found.setdefault(fields[1], ("", ""))
    try:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps({"head": head, "moves": found}))
    except OSError:
        pass
    return found


def _followed(top: Path, path: str) -> tuple[str, str]:
    """Where git moved a file no longer at `path`: (its path now, ''), or (where it last was, "a1b2c3d: why
    it went") when deleted; ('', '') when its history does not say (never committed, or deleted only here)."""
    history, at, seen = _history(top), path, {path}
    while at in history:
        moved, deleted = history[at]
        if deleted or not moved or moved in seen:
            return ("" if at == path else at), deleted
        at = moved
        seen.add(at)
        if (top / at).is_file():
            return at, ""
    return ("", "") if at == path else (at, "")


def _compare(item: Checked, top: Path, data: bytes, text: str = "") -> None:
    p = item.pin
    if blob_id(data) == p["blob"]:
        return
    item.state = CHANGED
    old = _version(top, p["blob"])
    if old is not None and p.get("section"):  # only the part it names counts
        item.state, item.diff = compare_part(p, old, data, item.now)
    elif old is None:
        item.diff = "(the version it was based on was never committed, so what changed cannot be shown)"
    else:
        item.diff = "\n".join(difflib.unified_diff(
            _text(old), _text(data), lineterm="", fromfile=f"{p['path']} @ {p['blob'][:12]}", tofile=f"{item.now} now",
        ))
        item.quiet = elsewhere(text, item.now, old, data) if text and item.now == p["path"] else ""


def check(node: Node) -> list[Checked]:
    """Every pinned file of a node, compared with what it holds now, where git moved it if it moved.

    A file in a repository that is not on this machine comes back with no state.
    """
    found = []
    for p in pins_of(node):
        item = Checked(target(label(p)), p, now=str(p.get("moved") or p["path"]))
        top = locate(str(p.get("repo", "")))
        if top is None:
            item.state = ""
            found.append(item)
            continue
        if not (top / item.now).is_file() and p.get("repo") != HOME:
            moved, deleted = _followed(top, item.now)
            if moved and not deleted:
                item.now = moved
                item.said = f"moved to {moved}"
            elif deleted:
                item.said = (f"moved to {moved}, " if moved else "") + f"deleted in {deleted}"
        if not (top / item.now).is_file():
            item.state = DELETED if p.get("repo") != HOME or (top / item.now).parent.is_dir() else ""
        else:
            _compare(item, top, (top / item.now).read_bytes(), f"{node.title}\n{node.content}")
            if item.said and item.state == CHANGED:
                item.said += " and changed"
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
        if item.name not in names or item.state not in (CHANGED, DELETED):
            kept.append(item.pin)
            continue
        done.append(item.name)
        top = locate(str(item.pin.get("repo", "")))
        if item.state == CHANGED and top is not None:
            data = (top / item.now).read_bytes()
            blob = blob_id(data)
            _keep(top, blob, data)
            moved = {"moved": item.now} if item.now != item.pin["path"] else {}
            kept.append({**{k: v for k, v in item.pin.items() if k != "moved"}, **moved, "blob": blob, "at": now(),
                         "by": who(trigger)})
    if done:
        if kept:
            node.metadata[KEY] = kept
        else:
            node.metadata.pop(KEY, None)
    return done
