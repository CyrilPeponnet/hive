"""Clones of one hive around a bare remote, for the merge and sync tests: driven through hive's verbs."""

import os
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hive.core import sync
from hive.core.frontmatter import parse_node
from hive.core.store import Node, init_hive, iter_nodes

START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def git(where: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True, check=False)
    if check and done.returncode:
        raise RuntimeError(f"git {' '.join(args)} in {where.name}: {done.stdout}{done.stderr}")
    return done.stdout.strip()


class Clock:
    """HIVE_NOW, a minute later at every tick: the same times on every run, so two runs compare."""

    def __init__(self) -> None:
        self.at = START

    def tick(self) -> None:
        self.at += timedelta(minutes=1)
        os.environ["HIVE_NOW"] = self.at.isoformat().replace("+00:00", "Z")


class Hives:
    """A bare remote and clones of it, each a hive (`a`, `b`, `c`, …)."""

    def __init__(self, place: Path, names: str = "ab", driver: bool = True) -> None:
        self.place = place
        self.up = place / "up.git"
        self.clock = Clock()
        self.names = names
        git(place, "init", "-q", "--bare", "-b", "main", str(self.up))
        first = place / names[0]
        init_hive(first)
        self._identify(first, names[0])
        git(first, "remote", "add", "origin", str(self.up))
        git(first, "push", "-q", "-u", "origin", "main")
        for name in names[1:]:
            git(place, "clone", "-q", str(self.up), name)
            self._identify(place / name, name)
            if driver:
                sync.configure(place / name)
        if not driver:
            git(first, "config", "--unset", "merge.hive.driver")

    @staticmethod
    def _identify(where: Path, name: str) -> None:
        git(where, "config", "user.name", f"kev-{name}")
        git(where, "config", "user.email", f"kev-{name}@localhost")

    def __getitem__(self, name: str) -> Path:
        return self.place / name

    def who(self, name: str) -> str:
        return f"kev-{name}/1.0"

    def sync(self, name: str, busy: bool = False) -> sync.Round:
        self.clock.tick()
        return sync.sync(self[name], busy=busy, trigger=self.who(name))

    def even(self) -> None:
        """Sync every clone until all are at the remote's head."""
        for _ in range(4 * len(self.names)):
            for name in self.names:
                done = self.sync(name)
                assert done.state != "refused", (name, done)
            heads = {git(self[n], "rev-parse", "HEAD") for n in self.names}
            if len(heads) == 1 and heads == {git(self.up, "rev-parse", "main")}:
                return
        raise AssertionError("the clones never got even")

    def nodes(self, name: str) -> list[Node]:
        return iter_nodes(self[name])

    def by_handle(self, name: str, handle: str) -> list[Node]:
        return [n for n in self.nodes(name) if n.metadata.get("handle") == handle]


def problems(root: Path) -> list[str]:
    """Everything the check finds over the whole hive, and every file read back."""
    found = sync.check(root)
    for path in root.rglob("*.md"):
        if ".git" in path.parts:
            continue
        text = path.read_text()
        assert not sync.markers(text), path
        if text.startswith("---"):
            meta, _ = parse_node(text)
            assert isinstance(meta, dict), path
    return found


#: Commits unsigned: a signing agent asked by many clones at once is what fails, not the merge
UNSIGNED = {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
            "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0"}


@contextmanager
def environment() -> Iterator[None]:
    """HIVE_NOW and git's settings for these tests, put back afterwards."""
    names = ["HIVE_NOW", *UNSIGNED]
    saved = {name: os.environ.get(name) for name in names}
    os.environ.update(UNSIGNED)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def copy_hives(template: Hives, place: Path) -> Hives:
    """A copy of a set of clones, fast: the remote and the clones copied, the remote repointed."""
    shutil.copytree(template.place, place, symlinks=True)
    new = object.__new__(Hives)
    new.place, new.up, new.names, new.clock = place, place / "up.git", template.names, Clock()
    new.clock.at = template.clock.at
    for name in template.names:
        git(place / name, "remote", "set-url", "origin", str(new.up))
    return new
