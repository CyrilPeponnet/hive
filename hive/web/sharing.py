"""The page's Sync: one `hive sync` round on demand, or every few minutes while hive serve runs.

How often is this clone's choice, kept in its git config (`hive.syncEvery`, in seconds), not in the hive.
"""

import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hive.core import git, sync

EVERY = (0, 60, 300, 600, 3600, 7200)  # Off, 1 min, 5 min, 10 min, 1 hour, 2 hours
KEY = "hive.syncEvery"
REMOTE = "origin"
TRIGGER = "operator"  # a sync from the page is the person's


class Sharing:
    """One hive's syncs: one at a time, the last one remembered, the next one due after `every` seconds."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()
        self.last: dict[str, Any] | None = None
        self.started = 0.0
        raw = git._run("config", "--get", KEY, cwd=root, check=False).stdout.strip()
        self.every = int(raw) if raw.isdigit() and int(raw) in EVERY else 0

    def shared(self) -> bool:
        return git._run("remote", "get-url", REMOTE, cwd=self.root, check=False).returncode == 0

    def set_every(self, seconds: int) -> None:
        if seconds not in EVERY:
            raise ValueError(f"sync every {seconds} seconds: choose one of {', '.join(map(str, EVERY))}")
        if seconds:
            git._run("config", KEY, str(seconds), cwd=self.root)
        else:
            git._run("config", "--unset", KEY, cwd=self.root, check=False)
        self.every = seconds

    def connect(self, url: str) -> dict[str, Any]:
        """Share the hive through the remote at `url`: added, then synced; taken off again if it cannot be reached."""
        url = url.strip()
        if not url or url.startswith("-") or any(c.isspace() for c in url) or "::" in url:
            raise ValueError("Give the address of a git remote, such as git@github.com:you/hive.git")
        if self.shared():
            raise ValueError(f"This hive is shared already, through {REMOTE}")
        git._run("remote", "add", REMOTE, url, cwd=self.root)
        state = self.run()
        if state["last"] and state["last"]["said"].startswith("git fetch"):
            git._run("remote", "remove", REMOTE, cwd=self.root, check=False)
            said, self.last = state["last"]["said"].removeprefix("git fetch: ").splitlines()[0].removeprefix("fatal: "), None
            raise ValueError(f"It could not be reached: {said}")
        return state

    def due(self, now: float | None = None) -> bool:
        return bool(self.every) and not self.lock.locked() and (now or time.monotonic()) - self.started >= self.every \
            and self.shared()

    def run(self) -> dict[str, Any]:
        """One round, unless one is running already; what the page shows either way."""
        if not self.lock.acquire(blocking=False):
            return self.state()
        try:
            self.started = time.monotonic()
            if not self.shared():
                return self.state()
            try:
                sync.setup(self.root, TRIGGER)
                done = sync.sync(self.root, remote=REMOTE, trigger=TRIGGER)
                self.last = {"state": done.state, "got": done.behind, "sent": done.ahead, "kept": done.kept,
                             "problems": done.problems, "said": done.said}
            except (sync.SyncError, git.GitError, OSError) as error:
                self.last = {"state": "refused", "got": 0, "sent": 0, "kept": [], "problems": [], "said": str(error)}
            self.last["at"] = datetime.now(UTC).isoformat(timespec="seconds")
        finally:
            self.lock.release()
        return self.state()

    def state(self) -> dict[str, Any]:
        return {"shared": self.shared(), "every": self.every, "choices": list(EVERY), "running": self.lock.locked(),
                "last": self.last}
