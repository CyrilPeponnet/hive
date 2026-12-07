"""When a person last looked at a hive, kept beside the list of hives ($HIVE_CONFIG's folder), never in the hive.

A visit within the hour of the last one only moves it on: reloading the page keeps what "since you were
here" compares with. Only a person's visits count; an agent reading the home records none.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from hive.core import hives, okf
from hive.core.store import now

AGAIN = 3600  # seconds: a visit sooner than this after the last is the same visit


@dataclass(frozen=True)
class Visit:
    at: str
    causes: tuple[str, ...] = ()  # what changed in other hives then, to tell what is new since


def _file() -> Path:
    return hives.config_file().parent / "visits.json"


def _read() -> dict[str, dict[str, dict[str, object]]]:
    try:
        data = json.loads(_file().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _seconds(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def _visit(seen: dict[str, object], when: str, causes: str) -> Visit | None:
    stamp = str(seen.get(when) or "")
    return Visit(stamp, tuple(str(c) for c in seen.get(causes) or [])) if stamp else None  # type: ignore[union-attr]


def previous(root: Path, person: str) -> Visit | None:
    """The visit before this one: what "since you were here" compares with."""
    if not okf.is_human(person):
        return None
    return _visit(_read().get(person, {}).get(str(root.resolve()), {}), "before", "before_causes")


def record(root: Path, person: str, causes: list[str]) -> Visit | None:
    """This visit, with what changed elsewhere as of now; the visit before it."""
    if not okf.is_human(person):
        return None
    data = _read()
    seen = data.setdefault(person, {}).setdefault(str(root.resolve()), {})
    at = now()
    if seen.get("last") and _seconds(at) - _seconds(str(seen["last"])) >= AGAIN:
        seen.update(before=seen["last"], before_causes=seen.get("causes") or [])
    seen.update(last=at, causes=sorted(causes))
    file = _file()
    file.parent.mkdir(parents=True, exist_ok=True)
    spare = file.with_suffix(".tmp")
    spare.write_text(json.dumps(data, indent=1, sort_keys=True))
    spare.replace(file)
    return _visit(seen, "before", "before_causes")
