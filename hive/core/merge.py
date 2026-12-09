"""A git merge driver for hive items: `hive merge-driver %O %A %B %P`.

Several clones of one hive (people, agents, one per machine) pull, push and merge without anyone resolving
a conflict by hand. Git calls the driver for every `.md` file both sides changed (`.gitattributes`:
`*.md merge=hive`, set up by `hive init` and `hive sync --setup`) with the common ancestor (%O, empty for
an add/add), ours (%A, where the result goes), theirs (%B) and the file's path (%P). It always exits 0:
a change it cannot combine is kept, both versions, and the item is tagged `@merge-conflict`, which
`hive review` lists as to review until someone keeps it (`hive keep ITEM`).

The frontmatter is merged key by key, three ways. A key only one side changed takes that side's value; a
key both sides set to the same value takes it. When both changed it differently:

    tags                    a set: what either side added is in, what either side removed is out;
                            written as hive does, @pinned and @done first, then the rest sorted
    sources, x-hive-links,  lists of entries: entries either side added are kept, entries either side
    x-hive-evidence-files,  removed go (unless the other side changed that entry: a change beats a
    x-hive-under, verified, removal); an entry both changed is merged as a dict; an entry is known by its
    and any other list      `resource` (sources), `to` and `rel` (links), `repo`, `path` and `section`
                            (evidence files), else by its whole value; new entries in a stable order
    generated {by, at}      the pair from the later `at`; other keys of `generated` merged as a dict
    x-hive-closed,          {by, at}, {by, at, note}: the whole one with the later `at`
    x-hive-snapshot
    a pin                   `x-hive-based-on`/`x-hive-source` in a source, the pin keys of an x-hive-link
                            (seen, reviewed, by, evidence, seen-path): the whole pin with the later
                            `reviewed` (the last review is what a pin records)
    x-hive-added-by/at      the pair with the earlier `added-at`: who added that source first
    x-hive-evidence-files   an entry's version (blob, at, by, moved): the one with the later `at`
    x-hive-remind, -at      the pair with the earlier `x-hive-remind-at`: it asks again the sooner; a date
                            beats `ever` (no date)
    x-hive-handle           the smaller: one id, the same on every clone (a text link holds the path)
    okf_version             the higher
    a timestamp             (any other value that reads as one, `updated`) the later
    a dict                  merged key by key, the same rules
    removed vs changed      the change: an edit is never lost to a removal
    any other value         (type, title, description, resource, status, superseded_by, keys Hive does
                            not know) ours is kept, theirs is recorded under `x-hive-merged` as
                            {key, kept, other}, and the item tagged @merge-conflict

The text (after the frontmatter, line endings and the final newline aside):

    one side changed        that side's
    both appended           to the same text: the text, theirs' new paragraphs, then ours' not already in
    one side appended       the other side's text, then the paragraphs appended not already in it
    otherwise               `git merge-file`; when that conflicts, ours, then **Other version, kept by a
                            merge:** and theirs, recorded as {key: text} and tagged @merge-conflict
    **Result.**             (what `hive done` writes last) stays last; two different results keep ours
                            last and theirs before it, tagged
    add/add                 (no base) the same text is kept once, one that extends the other is the
                            longer, two different texts are both kept as above

A file without frontmatter is merged as text only (it cannot be tagged); an unreadable side (bad YAML, a
frontmatter that is not a mapping) is kept whole, fenced, under **Other version** in the readable one,
tagged. Nothing is lost: the only things dropped are what a rule above says (an older pin, an earlier
close, a later added-by, a removed entry). The result is the same whichever side merges, except for the
order of appended paragraphs (upstream's first) and which value a conflict keeps (ours).
"""

import contextlib
import re
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from hive.core.frontmatter import FRONTMATTER_PATTERN, _Dumper, parse_node

CONFLICT = "@merge-conflict"
LABEL = CONFLICT[1:]  # as a label, without the @
RECORD = "x-hive-merged"  # {key, kept, other} for every value a merge could not combine
OTHER = "**Other version, kept by a merge:**"
OTHER_RESULT = "**Other result, kept by a merge:**"
TEXT = "text"  # the key a text conflict is recorded under

#: The order hive writes its keys in (hive.core.okf.write); other keys follow
ORDER = ("okf_version", "type", "title", "description", "tags", "resource", "generated", "sources", "status",
         "superseded_by", "verified", "x-hive-handle", "x-hive-closed", "x-hive-under", "x-hive-links",
         "x-hive-files", "x-hive-evidence-files", "x-hive-remind-at", "x-hive-remind", "x-hive-snapshot")
PIN = ("seen", "reviewed", "by", "evidence", "seen-path")
FIRST_TAGS = ("@pinned", "@done")
_RESULT = re.compile(r"(?:^|\n\n)(\*\*Result\.\*\* .+)\Z", re.S)
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$")


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"


MISSING: Any = _Missing()


# --- values -----------------------------------------------------------------


def _when(value: Any) -> datetime | None:
    """A value as a moment, when it is one (a YAML timestamp, or text that reads as one)."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, str) and _STAMP.match(value.strip()):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _canon(value: Any) -> str:
    """A stable text for any value: what orders and identifies entries the same way on every clone."""
    return yaml.dump(value, Dumper=_Dumper, sort_keys=True, default_flow_style=True, allow_unicode=True, width=10**9)


def _pick(o: Any, t: Any, stamp: str, later: bool = True) -> Any:
    """Of two versions of a unit, the one with the later (or earlier) `stamp`; a present one beats a missing one."""
    if o is MISSING or o in ({}, None):
        return t
    if t is MISSING or t in ({}, None):
        return o
    ow, tw = _when(o.get(stamp)) if isinstance(o, dict) else None, _when(t.get(stamp)) if isinstance(t, dict) else None
    if ow and tw and ow != tw:
        return o if (ow > tw) == later else t
    if bool(ow) != bool(tw):
        return o if bool(ow) == later else t  # a dated one is later than none, and none is earliest
    return o if _canon(o) >= _canon(t) else t  # the same moment: either, but the same one everywhere


class Merge:
    """One three-way merge of a file's frontmatter: the values it could not combine are in `conflicts`."""

    def __init__(self) -> None:
        self.conflicts: list[dict[str, Any]] = []

    def value(self, b: Any, o: Any, t: Any, path: tuple[str, ...]) -> Any:
        if o == t:
            return o
        if o == b:
            return t
        if t == b:
            return o
        if path == ("tags",):
            return tags(b, o, t)
        if path in (("x-hive-closed",), ("x-hive-snapshot",)) or (
                len(path) == 3 and path[0] == "sources" and path[2] in ("x-hive-based-on", "x-hive-source")):
            return _pick(o, t, "at" if len(path) == 1 else "reviewed")
        if isinstance(o, dict) and isinstance(t, dict):
            return self.mapping(b if isinstance(b, dict) else {}, o, t, path)
        if isinstance(o, list) and isinstance(t, list):
            return self.sequence(b if isinstance(b, list) else [], o, t, path)
        if o is MISSING or t is MISSING:
            return t if o is MISSING else o  # removed on one side, changed on the other: the change
        ow, tw = _when(o), _when(t)
        if ow and tw:
            return o if ow >= tw else t
        if path == ("x-hive-handle",):
            return min(str(o), str(t))
        if path == ("okf_version",):
            return max(o, t, key=lambda v: [int(p) if p.isdigit() else 0 for p in str(v).split(".")])
        self.conflicts.append({"key": ".".join(path) or "value", "kept": o, "other": t})
        return o

    def unit(self, b: dict, o: dict, t: dict, keys: tuple[str, ...], stamp: str, later: bool) -> dict[str, Any]:
        """The keys of a unit, from one side: the side that changed them, or the one with the later `stamp`."""
        part = [{k: d[k] for k in keys if k in d} for d in (b, o, t)]
        if part[1] == part[2] or part[1] == part[0]:
            return part[2]
        if part[2] == part[0]:
            return part[1]
        return _pick(part[1], part[2], stamp, later)

    def mapping(self, b: dict, o: dict, t: dict, path: tuple[str, ...]) -> dict[str, Any]:
        units: list[tuple[tuple[str, ...], str, bool]] = []
        if path == ():
            units.append((("x-hive-remind", "x-hive-remind-at"), "x-hive-remind-at", False))
        elif path == ("generated",):
            units.append((("by", "at"), "at", True))
        elif len(path) == 2 and path[0] == "sources":
            units.append((("x-hive-added-by", "x-hive-added-at"), "x-hive-added-at", False))
        elif len(path) == 2 and path[0] == "x-hive-links":
            units.append((PIN, "reviewed", True))
        elif len(path) == 2 and path[0] == "x-hive-evidence-files":
            units.append((tuple(k for k in {*o, *t, *b} if k not in ("repo", "path", "section")), "at", True))
        out: dict[str, Any] = {}
        held: set[str] = set()
        for keys, stamp, later in units:
            out.update(self.unit(b, o, t, keys, stamp, later))
            held.update(keys)
        for key in dict.fromkeys([*o, *t, *b]):
            if key in held:
                continue
            merged = self.value(b.get(key, MISSING), o.get(key, MISSING), t.get(key, MISSING), (*path, str(key)))
            if merged is not MISSING:
                out[key] = merged
        return _ordered(out, b, top=path == ())

    def sequence(self, b: list, o: list, t: list, path: tuple[str, ...]) -> list[Any]:
        ident = _identity(path)
        sides = [{} for _ in range(3)]
        for side, items in zip(sides, (b, o, t), strict=True):
            for item in items:
                side.setdefault(ident(item), item)
        base, ours, theirs = sides
        out: list[Any] = []
        for key, was in base.items():
            here, there = ours.get(key, MISSING), theirs.get(key, MISSING)
            if (here is MISSING and there in (MISSING, was)) or (there is MISSING and here == was):
                continue  # removed on one side, not changed on the other
            out.append(self.value(was, here, there, (*path, "*")))
        new = [key for key in dict.fromkeys([*ours, *theirs]) if key not in base]
        new.sort(key=lambda key: _order_key(ours.get(key, theirs.get(key))))
        for key in new:
            out.append(self.value(MISSING, ours.get(key, MISSING), theirs.get(key, MISSING), (*path, "*")))
        return [item for item in out if item is not MISSING]


def _identity(path: tuple[str, ...]):  # noqa: ANN202 - a key function
    def ident(item: Any) -> Any:
        if isinstance(item, dict):
            if path == ("sources",) and "resource" in item:
                return ("resource", _canon(item["resource"]))
            if path == ("x-hive-links",) and "to" in item:
                return ("to", _canon(item["to"]), _canon(item.get("rel")))
            if path == ("x-hive-evidence-files",) and "path" in item:
                return ("file", str(item.get("repo", "")), str(item["path"]), str(item.get("section") or ""))
        return ("value", _canon(item))
    return ident


def _order_key(item: Any) -> tuple[int, str, str]:
    """New entries in a stable order: undated ones first, then by when, then by what they are."""
    found = ""
    if isinstance(item, dict):
        stack: list[Any] = [item]
        while stack and not found:
            here = stack.pop(0)
            for value in here.values() if isinstance(here, dict) else []:
                if _when(value):
                    found = _when(value).isoformat()  # type: ignore[union-attr]
                    break
                if isinstance(value, dict):
                    stack.append(value)
    return (1 if found else 0, found, _canon(item))


def _ordered(out: dict[str, Any], base: dict, top: bool) -> dict[str, Any]:
    """Keys in a stable order: hive's own first (at the top), then the base's order, then new ones sorted."""
    known = [str(k) for k in base]

    def rank(key: Any) -> tuple[int, int, str]:
        name = str(key)
        if top and name in ORDER:
            return (0, ORDER.index(name), name)
        if name in known:
            return (1, known.index(name), name)
        return (2, 0, name)
    return {key: out[key] for key in sorted(out, key=rank)}


def _tag(value: Any) -> str:
    text = str(value).strip()
    return "@" + text[1:].strip().lower() if text.startswith("@") else text


def _tags_of(value: Any) -> list[str]:
    if value is MISSING or value is None:
        return []
    return [_tag(v) for v in ([value] if isinstance(value, str) else value if isinstance(value, list) else [value])]


def sort_tags(found: list[str]) -> list[str]:
    """Tags as hive writes them: @pinned, @done, then the rest sorted."""
    unique = list(dict.fromkeys(found))
    return [t for t in FIRST_TAGS if t in unique] + sorted(t for t in unique if t not in FIRST_TAGS)


def tags(b: Any, o: Any, t: Any) -> list[str] | Any:
    base, ours, theirs = (set(_tags_of(v)) for v in (b, o, t))
    kept = (ours | theirs) - ((base - ours) | (base - theirs))
    return sort_tags(list(kept)) if kept or MISSING not in (o, t) else MISSING


# --- text -------------------------------------------------------------------


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n[ \t]*\n", text.strip()) if p.strip()]


def _tail(base: str, text: str) -> list[str] | None:
    """The paragraphs `text` adds after `base`, when it only adds after it; None when it changes it."""
    b, x = base.strip(), text.strip()
    if not b:
        return _paragraphs(x)
    if x.startswith(b) and (len(x) == len(b) or x[len(b)] == "\n"):
        return _paragraphs(x[len(b):])
    return None


def _join(*parts: str) -> str:
    return "\n\n".join(p.strip() for p in parts if p.strip())


def _with(text: str, added: list[str]) -> str:
    have = set(_paragraphs(text))
    return _join(text, *[p for p in added if p not in have])


def _merge_file(b: str, o: str, t: str) -> str | None:
    """`git merge-file` on three texts: the merge, or None when it conflicts (or git cannot run)."""
    with tempfile.TemporaryDirectory(prefix="hive-merge-") as folder:
        paths = []
        for name, text in (("ours", o), ("base", b), ("theirs", t)):
            path = Path(folder) / name
            path.write_text(text, encoding="utf-8", errors="surrogateescape")
            paths.append(str(path))
        try:
            done = subprocess.run(["git", "merge-file", "-p", *paths], capture_output=True, check=False)
        except OSError:
            return None
    return done.stdout.decode("utf-8", errors="surrogateescape") if done.returncode == 0 else None


def _same(a: str, b: str) -> bool:
    return a.strip() == b.strip()


def merge_text(b: str, o: str, t: str) -> tuple[str, bool]:
    """Three versions of a text as one, and whether both had to be kept (a conflict)."""
    if _same(o, t) or _same(t, b):
        return o, False
    if _same(o, b):
        return t, False
    if not b.strip():  # added on both sides
        if _tail(o, t) is not None:
            return t, False
        if _tail(t, o) is not None:
            return o, False
        return _join(o, OTHER, t), True
    ours, theirs = _tail(b, o), _tail(b, t)
    if ours is not None and theirs is not None:
        return _with(_join(b, *theirs), ours), False
    if theirs is not None:
        return _with(o, theirs), False
    if ours is not None:
        return _with(t, ours), False
    merged = _merge_file(_end(b), _end(o), _end(t))
    if merged is not None:
        return merged, False
    return _join(o, OTHER, t), True


def _end(text: str) -> str:
    return text.rstrip("\n") + "\n" if text.strip() else ""


def _result(text: str) -> tuple[str, str]:
    """A text and the **Result.** paragraph it ends with ('' when none)."""
    found = _RESULT.search(text.strip())
    if not found:
        return text, ""
    return text.strip()[: found.start()], found.group(1).strip()


def merge_body(b: str, o: str, t: str) -> tuple[str, bool]:
    """The text of an item merged: its **Result.** kept last."""
    (bt, br), (ot, orr), (tt, tr) = _result(b), _result(o), _result(t)
    text, conflict = merge_text(bt, ot, tt)
    result = orr
    if orr != tr:
        if orr == br or not orr:
            result = tr
        elif tr and tr != br:
            text, conflict = _join(text, OTHER_RESULT + " " + tr.removeprefix("**Result.** ")), True
    merged = _join(text, result)
    return (merged + "\n" if merged else ""), conflict


# --- files ------------------------------------------------------------------


def _parse(text: str) -> tuple[dict[str, Any], str, bool] | None:
    """(frontmatter, text, has frontmatter), or None when the frontmatter cannot be read."""
    if text.startswith("---") and not text.endswith("\n"):
        text += "\n"
    try:
        meta, body = parse_node(text)
    except Exception:  # noqa: BLE001 - any YAML that does not read
        return None
    if not isinstance(meta, dict):
        return None
    return meta, body, FRONTMATTER_PATTERN.match(text) is not None


def dump(meta: dict[str, Any], body: str) -> str:
    """A file as hive writes it: the frontmatter, then the text."""
    if not meta:
        return body
    head = yaml.dump(meta, Dumper=_Dumper, default_flow_style=False, allow_unicode=True, sort_keys=False)
    return f"---\n{head}---\n{body}"


def _fenced(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text.rstrip()}\n{fence}"


def _flag(meta: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    """The item tagged @merge-conflict, with what could not be combined recorded under it."""
    meta = dict(meta)
    meta["tags"] = sort_tags([*_tags_of(meta.get("tags")), CONFLICT])
    kept = meta.get(RECORD) if isinstance(meta.get(RECORD), list) else []
    seen = {_canon(r) for r in kept}
    meta[RECORD] = [*kept, *[r for r in records if _canon(r) not in seen]]
    return _ordered(meta, meta, top=True)


def merge_texts(base: str, ours: str, theirs: str) -> tuple[str, list[dict[str, Any]]]:
    """Three versions of a file as one, and what could not be combined (kept, and recorded in the file)."""
    crlf = "\r\n" in ours
    bom = ours.startswith("﻿")
    b, o, t = (x.lstrip("﻿").replace("\r\n", "\n") for x in (base, ours, theirs))
    pb, po, pt = _parse(b), _parse(o), _parse(t)
    if pb is None:
        pb = ({}, "", False)  # an unreadable ancestor: as if both sides added the file
    if any(p and p[2] for p in (pb, po, pt)):  # an item that lost its frontmatter is unreadable, not emptied
        po, pt = (p if p is None or p[2] else None for p in (po, pt))
    if po is not None and pt is not None:
        job = Merge()
        meta = job.mapping(pb[0], po[0], pt[0], ())
        body, conflict = merge_body(pb[1], po[1], pt[1])
        records = job.conflicts + ([{"key": TEXT}] if conflict else [])
        if records and (meta or po[2] or pt[2]):
            meta = _flag(meta, records)
        out = dump(meta, body)
    elif po is not None or pt is not None:
        good, bad = (po, t) if po is not None else (pt, o)
        assert good is not None
        records = [{"key": "file", "other": "unreadable, kept whole under the text"}]
        body = _join(good[1], OTHER, _fenced(bad)) + "\n"
        out = dump(_flag(good[0], records), body)
    else:
        records = [{"key": "file", "other": "unreadable on both sides"}]
        out = _join(o, OTHER, _fenced(t)) + "\n"
    if crlf:
        out = out.replace("\n", "\r\n")
    return ("﻿" if bom else "") + out, records


def _kept_whole(ours: str, theirs: str, why: str) -> tuple[str, list[dict[str, Any]]]:
    """Ours, theirs fenced under it, and the item tagged so review lists it: when the merge itself failed."""
    records = [{"key": "file", "other": why}]
    try:
        parsed = _parse(ours)
        if parsed and parsed[2]:
            return dump(_flag(parsed[0], records), _join(parsed[1], OTHER, _fenced(theirs)) + "\n"), records
    except Exception:  # noqa: BLE001, S110 - kept as text below
        pass
    return _join(ours, OTHER, _fenced(theirs)) + "\n", records


def _read(path: str) -> str:
    try:
        return Path(path).read_bytes().decode("utf-8", errors="surrogateescape")
    except OSError:
        return ""


def driver(base: str, ours: str, theirs: str, path: str = "") -> int:
    """Run as git's merge driver: the merge written to `ours`. 0 always, unless `ours` cannot be written."""
    o, t = _read(ours), _read(theirs)
    try:
        out, records = merge_texts(_read(base), o, t)
    except Exception as error:  # noqa: BLE001 - a merge must never stop on a file
        out, records = _kept_whole(o, t, str(error))
    if records:
        with contextlib.suppress(OSError, ValueError):
            print(f"hive merge {path}: kept both for " + ", ".join(str(r.get("key")) for r in records), file=sys.stderr)
    try:
        Path(ours).write_bytes(out.encode("utf-8", errors="surrogateescape"))
    except OSError:
        return 1  # nothing written: git keeps the file as a conflict
    return 0


def main(argv: list[str]) -> int:
    """`hive merge-driver %O %A %B [%P]`."""
    if len(argv) < 3:
        print("hive merge-driver BASE OURS THEIRS [PATH]: git's %O %A %B %P", file=sys.stderr)
        return 2
    return driver(argv[0], argv[1], argv[2], argv[3] if len(argv) > 3 else "")
