"""Usage: which items were put in front of a reader, and which were opened.

A note nobody has looked at in months is a candidate to fold into another
or into the subject's summary. Hive cannot tell whether an item is still
true, but it can tell whether anyone still uses it.

Kept outside the hive, in Hive's cache (`~/.cache/hive/usage/`, or
`$HIVE_CACHE`), one file per hive: looking at an item must not be a commit,
and how often one clone looks at something is not the team's history. Each
line is one event: when, how (`shown` in a list or a brief, `read` in full),
through what (`context`, `about`, `read`, ...), and the items, by their short
ids, which stay the same when an item moves.

It is a signal, never a rule: nothing is dropped because nobody read it, and
writing it never stops the command that reads.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from hive.core.store import handles, iter_nodes, now

SHOWN, READ = "shown", "read"
DAYS = 90  # the window `hive usage` looks back over by default


def _file(root: Path) -> Path:
    cache = Path(os.environ.get("HIVE_CACHE") or Path.home() / ".cache" / "hive")
    digest = hashlib.sha1(str(root.resolve()).encode()).hexdigest()[:16]  # noqa: S324
    return cache / "usage" / f"{digest}.jsonl"


def log_file(root: Path) -> Path:
    """Where this hive's usage is logged: one JSON line per event, appended."""
    return _file(root)


def record(root: Path, how: str, addresses: list[str], via: str) -> None:
    """Note that the items at `addresses` were shown or read, through `via`."""
    known = handles(iter_nodes(root))
    _write(root, how, [known[a] for a in addresses if a in known], via)


def _write(root: Path, how: str, items: list[str], via: str) -> None:
    """Append one event. Never fails the caller: usage is a signal, not a record."""
    items = sorted(set(items))
    if not items:
        return
    try:
        path = _file(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps({"at": now(), "how": how, "via": via, "items": items}) + "\n")
    except OSError:
        pass


_REF = re.compile(r"\[([0-9a-f]{4,40})\]")


def shown_in(root: Path, text: str, via: str) -> None:
    """Note every item a text names by its short id (`[2ea8]`) as shown."""
    found = set(_REF.findall(text))
    if found:
        known = set(handles(iter_nodes(root)).values())
        _write(root, SHOWN, [h for h in found if h in known], via)


@dataclass
class Use:
    """How much one item was used in the window."""

    shown: int = 0
    read: int = 0
    last: str = ""  # when it was last shown or read

    @property
    def seen(self) -> bool:
        return bool(self.shown or self.read)


def since(days: int = DAYS) -> str:
    """The start of a window of `days` ending now, as a timestamp."""
    return (datetime.fromisoformat(now()) - timedelta(days=days)).isoformat(timespec="seconds")


def tally(root: Path, start: str = "") -> dict[str, Use]:
    """Every item used since `start` (default: ever), by address, with how often and when last."""
    by_handle = {handle: address for address, handle in handles(iter_nodes(root)).items()}
    found: dict[str, Use] = {}
    try:
        lines = _file(root).read_text(encoding="utf-8").splitlines()
    except OSError:
        return found
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        at = str(event.get("at", ""))
        if at < start:
            continue
        for handle in event.get("items", []):
            if handle not in by_handle:
                continue  # an item since dropped
            use = found.setdefault(by_handle[handle], Use())
            if event.get("how") == READ:
                use.read += 1
            else:
                use.shown += 1
            use.last = max(use.last, at)
    return found
