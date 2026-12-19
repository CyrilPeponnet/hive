"""Which code of Hive a long-running server runs: the code as it was when it started."""

import hashlib
from pathlib import Path

HERE = Path(__file__).parent.parent


def _fingerprint(paths: list[Path]) -> str:
    seen = "|".join(f"{path}:{path.stat().st_mtime_ns}:{path.stat().st_size}" for path in paths)
    return hashlib.sha1(seen.encode()).hexdigest()  # noqa: S324 - a fingerprint, not a secret


def stamp() -> str:
    """Hive's code as it is now: when each of its files last changed (a reinstall or an edit changes it)."""
    return _fingerprint(sorted(HERE.rglob("*.py")))


def page_stamp() -> str:
    """The page's own files as they are now: a tab opened before they changed still runs the old page."""
    web = HERE / "web"
    return _fingerprint([web / "page.html", *sorted((web / "static").glob("*.[jc]s*"))])[:12]


STARTED = stamp()


def changed() -> bool:
    """Whether Hive's code changed since this process started."""
    return stamp() != STARTED
