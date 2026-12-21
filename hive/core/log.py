"""What Hive says while it serves: a line per event on stderr, never in a file (the service manager or Docker keeps
them). Each part has a level of its own: calls (each tool an agent calls), access (sign-ins, assistants allowed),
sync (each sync round), toolbox (toolbox servers), github, server.

$HIVE_LOG sets them at the start: a level alone is every part's, PART=LEVEL one part's, the later one wins
(error,calls=info unless told). `hive log` changes them while it runs: kept in log.yaml beside hives.yaml, read again
within seconds. $HIVE_LOG_FORMAT=json writes JSON lines. The last lines stay in memory, for the Manage page.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections import deque
from functools import partial
from pathlib import Path
from typing import Any, TextIO

import yaml

from hive.core import hives
from hive.core.store import HiveError

PARTS = ("calls", "access", "sync", "toolbox", "github", "server")
LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING, "error": logging.ERROR,
          "off": logging.CRITICAL + 10}
SERVED = "error,calls=info"  # a server's levels unless told
QUIET = "error"  # hive mcp over stdio: its client shows what it says
KEPT = 2000  # lines kept in memory
EVERY = 2.0  # seconds between two looks at log.yaml

_HIVE = logging.getLogger("hive")
_QUIET = logging.NullHandler()  # until set up (hive serve, hive mcp): nothing said, not even through another's handler
_HIVE.handlers[:], _HIVE.propagate = [_QUIET], False
_default = SERVED
_watching: threading.Thread | None = None
_stopping = threading.Event()


def file() -> Path:
    return hives.config_file().parent / "log.yaml"


def parse(spec: str, where: str = "HIVE_LOG") -> dict[str, str]:
    """'error,calls=info' → {'': 'error', 'calls': 'info'}, '' standing for every part; a level alone drops the
    parts named before it."""
    said: dict[str, str] = {}
    for word in filter(None, (w.strip().lower() for w in spec.split(","))):
        part, _, level = word.rpartition("=")
        part, level = part.strip(), level.strip()
        if part and part not in PARTS:
            raise HiveError(f"{where}: {part!r} is not a part: {', '.join(PARTS)}")
        if level not in LEVELS:
            raise HiveError(f"{where}: {level!r} is not a level: {', '.join(LEVELS)}")
        if not part:
            said.clear()
        said[part] = level
    return said


def written(said: dict[str, str]) -> str:
    return ",".join(level if not part else f"{part}={level}" for part, level in said.items())


def changed() -> str:
    """What `hive log` set, on top of $HIVE_LOG: '' when nothing."""
    try:
        return str((yaml.safe_load(file().read_text()) or {}).get("levels") or "")
    except FileNotFoundError:
        return ""
    except (OSError, yaml.YAMLError, AttributeError) as error:
        raise HiveError(f"{file()} cannot be read: {error}") from None


def in_effect(default: str | None = None) -> dict[str, str]:
    """Each part's level: `default`, then $HIVE_LOG, then what `hive log` set, read as one."""
    given, kept = os.environ.get("HIVE_LOG", ""), changed()
    parse(given), parse(kept, str(file()))  # a mistake said where it is
    said = parse(",".join([default or _default, given, kept]))
    return {part: said.get(part, said.get("", "error")) for part in PARTS}


def change(given: str) -> dict[str, str]:
    """`given` on top of what `hive log` set before, kept in log.yaml; the levels now in effect."""
    said = parse(f"{changed()},{given}", "hive log")
    _write(written(said))
    apply()
    return in_effect()


def reset() -> dict[str, str]:
    """Back to $HIVE_LOG: what `hive log` set is gone."""
    _write("")
    apply()
    return in_effect()


def _write(levels: str) -> None:
    if "pytest" in sys.modules and not os.environ.get("HIVE_CONFIG"):
        raise HiveError("a test may not change the person's log levels: set HIVE_CONFIG to a scratch file")
    if not levels:
        file().unlink(missing_ok=True)
        return
    file().parent.mkdir(parents=True, exist_ok=True)
    file().write_text(yaml.safe_dump({"levels": levels}, sort_keys=False))


def apply() -> None:
    for part, level in in_effect().items():
        logging.getLogger(f"hive.{part}").setLevel(LEVELS[level])


# ── the lines ────────────────────────────────────────────────────────────────


def _say(severity: int, part: str, text: str = "", /, trace: bool = False, **fields: Any) -> None:
    """A line of `part`: what happened, then its fields (name=value); `trace`: the error being handled, in full."""
    logger = logging.getLogger(f"hive.{part}")
    if logger.isEnabledFor(severity):
        logger.log(severity, text, exc_info=trace, extra={"fields": {k: v for k, v in fields.items() if v is not None and v != ""}})


debug, info, warning, error = (partial(_say, level) for level in (logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR))


def _value(value: Any) -> str:
    text = str(value)
    return json.dumps(text, ensure_ascii=False) if not text or any(c in text for c in ' ="\n\t') else text


def _line(record: logging.LogRecord) -> tuple[dict[str, str], dict[str, Any]]:
    """When, how bad, which part, what it says; and its fields, the error's trace last."""
    said = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)), "level": record.levelname.lower(),
            "part": record.name.removeprefix("hive."), "msg": record.getMessage()}
    fields = dict(getattr(record, "fields", {}))
    if record.exc_info:
        fields["trace"] = logging.Formatter().formatException(record.exc_info)
    return said, fields


def _text(said: dict[str, str], fields: dict[str, Any]) -> str:
    """After the part: what it says, then each field as name=value."""
    pairs = " ".join(f"{k}={_value(v)}" for k, v in fields.items() if k != "trace")
    return " ".join(filter(None, [said["msg"], pairs])) + (f"\n{fields['trace']}" if "trace" in fields else "")


class _Text(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        said, fields = _line(record)
        return f"{said['time']} {said['level'].upper()} {said['part']} {_text(said, fields)}"


class _Json(logging.Formatter):
    """A field named as one of the line's own (level, part) gets a _ after its name."""

    def format(self, record: logging.LogRecord) -> str:
        said, fields = _line(record)
        return json.dumps({**said, **{f"{k}_" if k in said else k: v for k, v in fields.items()}}, ensure_ascii=False, default=str)


class _Out(logging.StreamHandler):  # type: ignore[type-arg]
    """`stream`, or stderr as it is when a line is written."""

    def __init__(self, stream: TextIO | None) -> None:
        super().__init__(stream)
        self.given = stream

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = self.given or sys.stderr
        super().emit(record)


class _Recent(logging.Handler):
    """The last lines, as the Manage page shows them."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: deque[dict[str, Any]] = deque(maxlen=KEPT)
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        said, fields = _line(record)
        self.count += 1
        self.lines.append({"n": self.count, "time": said["time"], "level": said["level"], "part": said["part"], "text": _text(said, fields)})


_RECENT = _Recent()


def recent(part: str = "", level: str = "", most: int = KEPT, after: int = 0) -> list[dict[str, Any]]:
    """The last lines kept, the latest last, each numbered: of one part, at `level` or above, after line `after`."""
    least = LEVELS.get(level, 0)
    found = [line for line in list(_RECENT.lines)
             if line["n"] > after and (not part or line["part"] == part) and LEVELS.get(line["level"], 0) >= least]
    return found[-most:]


def setup(default: str = SERVED, stream: TextIO | None = None, watch: bool = True) -> None:
    """Hive's lines on stderr (or `stream`) and kept in memory, at the levels in effect; `watch`: log.yaml read again
    whenever it changes."""
    global _default, _watching
    _default = default
    apply()
    out = _Out(stream)
    out.setFormatter(_Json() if os.environ.get("HIVE_LOG_FORMAT", "").strip().lower() == "json" else _Text())
    _HIVE.handlers[:] = [out, _RECENT]
    logging.getLogger("mcp").setLevel(logging.WARNING)  # the MCP library's own lines: its problems only
    if watch and _watching is None:
        _watching = threading.Thread(target=_watch, name="hive-log", daemon=True)
        _watching.start()


def _stamp() -> tuple[int, int] | None:
    try:
        seen = file().stat()
    except OSError:
        return None
    return seen.st_mtime_ns, seen.st_size


def stop() -> None:
    """As before setup: no line of Hive's written or kept, log.yaml no longer looked at."""
    global _watching
    _HIVE.handlers[:] = [_QUIET]
    for part in PARTS:
        logging.getLogger(f"hive.{part}").setLevel(logging.NOTSET)
    _RECENT.lines.clear()
    if _watching is not None:
        _stopping.set()
        _watching.join()
        _stopping.clear()
        _watching = None


def _watch() -> None:
    seen = _stamp()
    while not _stopping.wait(EVERY):
        seen = _looked(seen)


def _looked(seen: tuple[int, int] | None) -> tuple[int, int] | None:
    """log.yaml looked at: its levels applied when it changed since `seen`."""
    if (now := _stamp()) != seen:
        try:
            apply()
        except HiveError as problem:
            error("server", "log levels not changed", why=str(problem))
    return now
