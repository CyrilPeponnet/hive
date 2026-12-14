"""The page's Sync: one `hive sync` round on demand, or every few minutes while hive serve runs.

How often is this clone's choice, kept in its git config (`hive.syncEvery`, in seconds), not in the hive.
"""

import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hive.core import git, github, sync
from hive.core.store import HiveError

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
        self.started = float("-inf")  # due at once: time.monotonic() may start near 0, at boot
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
        """Share the hive through the remote at `url`: added, then synced; taken off again if it cannot be reached
        or holds something else. git asks the GitHub App for github.com when it reaches the repository, else
        whatever this machine has (an SSH key, a saved token)."""
        url = url.strip()
        repo = github.repo_of(url)
        if repo and not url.startswith(("https://", "/", ".")):
            url = github.address(*repo)  # owner/name, as the picker and people write it
        if not url or url.startswith("-") or any(c.isspace() for c in url) or "::" in url:
            raise ValueError("Give the address of a git remote, such as git@github.com:you/hive.git")
        if not self.lock.acquire(blocking=False):
            raise ValueError("A sync is running: try again in a moment")
        try:
            shared = f"This hive is shared already, through {REMOTE}"
            if self.shared() or git._run("remote", "add", REMOTE, url, cwd=self.root, check=False).returncode:
                raise ValueError(shared)
            app = False

            def undo() -> None:
                git._run("remote", "remove", REMOTE, cwd=self.root, check=False)
                if app:
                    github.unwire(self.root)

            try:
                try:
                    app = github.reaches(url)
                except HiveError:
                    app = False
                if app:
                    github.wire(self.root)
                problem = self._fits()
            except BaseException:
                undo()
                raise
            if problem:
                undo()
                raise ValueError(problem)
        finally:
            self.lock.release()
        return self.run()

    def _fits(self) -> str:
        """Why the remote just added is no place for this hive: unreachable, or holding something else; else ''."""
        fetched = git._run("fetch", "-q", REMOTE, cwd=self.root, check=False)
        if fetched.returncode:
            said = (fetched.stderr.strip().splitlines() or ["git fetch failed"])[-1].removeprefix("fatal: ")
            return f"It could not be reached: {said}"
        heads = git._run("for-each-ref", "--format=%(refname)", f"refs/remotes/{REMOTE}/", cwd=self.root).stdout.split()
        if not heads:
            return ""  # empty: the first sync pushes the hive there
        branch = git._run("symbolic-ref", "--short", "HEAD", cwd=self.root, check=False).stdout.strip() or "main"
        theirs = f"refs/remotes/{REMOTE}/{branch}"
        if theirs in heads and git._run("merge-base", "HEAD", theirs, cwd=self.root, check=False).returncode == 0:
            return ""  # this hive, as another clone pushed it
        return "It holds something else already: share this hive through an empty repository"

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
        return {"shared": self.shared(), "github": github.ready(), "every": self.every, "choices": list(EVERY), "running": self.lock.locked(),
                "last": self.last}
