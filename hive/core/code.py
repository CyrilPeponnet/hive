"""Which code of Hive a long-running server runs: the code as it was when it started."""

import hashlib
from pathlib import Path


def stamp() -> str:
    """Hive's code as it is now: when each of its files last changed (a reinstall or an edit changes it)."""
    here = Path(__file__).parent.parent
    seen = "|".join(f"{path}:{path.stat().st_mtime_ns}" for path in sorted(here.rglob("*.py")))
    return hashlib.sha1(seen.encode()).hexdigest()  # noqa: S324 - a fingerprint, not a secret


STARTED = stamp()


def changed() -> bool:
    """Whether Hive's code changed since this process started."""
    return stamp() != STARTED
