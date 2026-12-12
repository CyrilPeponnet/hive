"""Items in another hive, linked one at a time by URL.

A hive is a git repository, so an item in someone else's hive already has a
name that works everywhere: the repository, the file, and a commit. A link to
it is written as the URL a person would copy from their browser:

    https://github.com/someone/heatpumps-hive/blob/main/heating/sizing.md
    https://gitlab.com/team/hive/-/blob/main/heating/sizing.md
    git+https://git.example.com/hive.git#heating/sizing.md
    git+file:///home/me/other-hive#heating/sizing.md

The link stores the branch to follow (`main`, or `HEAD` when the URL named a
commit) and pins the commit it was last checked against, so the usual
check of what changed works across hives: the item is out of date when its body
differs between the pinned commit and the branch now.

Only the item is fetched — a shallow, blob-less fetch into a cache under
~/.cache/hive (or $HIVE_CACHE), then the one file. Nothing of the other hive
is merged into this one, and nothing is ever written back to it.

What comes from another hive is someone else's writing. It is shown marked as
external and is never loaded into an agent's context unless asked for.
"""

import hashlib
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from hive.core import git, hives
from hive.core.store import HiveError

_FORGE = re.compile(
    r"^https?://(?P<host>[^/]+)/(?P<owner>[^/]+)/(?P<name>[^/]+?)(?:\.git)?"
    r"/(?:-/)?blob/(?P<ref>[^/]+)/(?P<path>.+?)$"
)
_SHA = re.compile(r"^[0-9a-f]{40}$")
# How long a branch's head, once fetched, is taken as current. Long enough that
# one `status` does not fetch the same repository twice; short enough that a
# long-running MCP server notices changes.
_FRESH_FOR = 60.0
_TIMEOUT = 60


class RemoteError(HiveError):
    """The other hive could not be reached, or does not have what was asked for."""


@dataclass(frozen=True)
class Remote:
    """Where an item in another hive lives."""

    repo: str  # what git fetches from
    ref: str  # the branch or tag to follow; HEAD for the default branch
    path: str  # the file inside that repository
    base: str = ""  # the forge's web address for the repository, when there is one

    def url(self) -> str:
        """The link as stored: following `ref`, not pinned to a commit."""
        if self.base:
            return f"{self.base}/blob/{self.ref}/{self.path}"
        return f"git+{self.repo}#{self.path}"

    def at(self, sha: str) -> str:
        """A link a person can open, pinned to one commit."""
        return f"{self.base}/blob/{sha}/{self.path}" if self.base else f"{self.url()} @ {sha[:12]}"

    def label(self) -> str:
        """Short, for lists: where it is, then which file; a listed hive by its name (`research:x`)."""
        named = hives.short(self.repo, self.path)
        if named:
            return named
        if self.base:
            where = self.base.split("://", 1)[-1]
        elif self.repo.startswith("file://") or self.repo.startswith("/"):
            where = Path(self.repo.removeprefix("file://")).name  # a folder: its name is enough
        else:
            where = self.repo.split("://", 1)[-1]
        return f"{where}: {self.path.removesuffix('.md')}"


def is_external(target: str) -> bool:
    """True when a link points outside this hive."""
    return target.startswith(("https://", "http://", "git+"))


def parse(target: str) -> tuple[Remote, str]:
    """Read a link to an item in another hive.

    Returns:
        (where it lives, the commit the URL named or '').
    """
    found = _FORGE.match(target.strip())
    if found:
        host, owner, name = found["host"], found["owner"], found["name"]
        ref = found["ref"]
        pinned = ref if _SHA.match(ref) else ""
        return (
            Remote(
                repo=f"https://{host}/{owner}/{name}.git",
                ref="HEAD" if pinned else ref,
                path=found["path"],
                base=f"https://{host}/{owner}/{name}",
            ),
            pinned,
        )
    if target.startswith("git+"):
        repo, sep, path = target[4:].partition("#")
        if sep and repo and path:
            return Remote(repo=repo, ref="HEAD", path=path.lstrip("/")), ""
    raise RemoteError(
        f"not a link to an item in another hive: {target!r}. Expected "
        "https://<host>/<owner>/<repo>/blob/<branch>/<path>.md or git+<repository>#<path>.md"
    )


def _cache(repo: str) -> Path:
    root = Path(os.environ.get("HIVE_CACHE") or Path.home() / ".cache" / "hive") / "remotes"
    path = root / hashlib.sha1(repo.encode()).hexdigest()[:16]  # noqa: S324 - a cache key
    if not (path / "HEAD").exists():
        path.mkdir(parents=True, exist_ok=True)
        _git(path, "init", "--quiet", "--bare")
        _git(path, "remote", "add", "origin", repo)
    return path


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},  # never stop to ask for a password
        )
    except subprocess.TimeoutExpired:
        raise RemoteError(f"git {args[0]} took more than {_TIMEOUT}s") from None
    if check and result.returncode != 0:
        lines = (result.stderr or result.stdout).strip().splitlines()
        raise RemoteError(lines[-1] if lines else f"git {args[0]} failed")
    return result


_HEADS: dict[tuple[str, str], tuple[float, str]] = {}


def _reachable(remote: Remote) -> None:
    """From outside (hive mcp --public), only the hives the caller may read: no other repository, no forge."""
    if hives.restricted() and not (remote.repo.startswith(("file://", "/")) and hives.located(remote.repo, remote.path)):
        raise RemoteError(f"{remote.label()} is not one of the hives you can read")


def head(remote: Remote) -> str:
    """The commit the followed branch points at now."""
    _reachable(remote)
    key = (remote.repo, remote.ref)
    cache = _cache(remote.repo)
    seen = cache / f"head-{hashlib.sha1(remote.ref.encode()).hexdigest()[:12]}"  # noqa: S324 - a cache key
    cached = _HEADS.get(key) or (None if remote.repo.startswith("file:") else _seen(seen))  # a hive here: cheap to ask
    if cached and time.time() - cached[0] < _FRESH_FOR:
        return cached[1]
    try:
        _git(cache, "fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", remote.ref)
    except RemoteError as error:
        raise RemoteError(f"cannot reach {remote.repo}: {error}") from None
    sha = _git(cache, "rev-parse", "FETCH_HEAD").stdout.strip()
    _HEADS[key] = (time.time(), sha)
    seen.write_text(f"{time.time()} {sha}")
    return sha


def _seen(path: Path) -> tuple[float, str] | None:
    """The head fetched by an earlier command, and when: one CLI call each, they would fetch every time."""
    try:
        stamp, sha = path.read_text().split()
        return float(stamp), sha
    except (OSError, ValueError):
        return None


def show(remote: Remote, sha: str) -> str | None:
    """The item's text at a commit, or None when the file is not there."""
    _reachable(remote)
    cache = _cache(remote.repo)
    if git.read(f"{sha}^{{commit}}", cache) is None:
        try:
            _git(cache, "fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", sha)
        except RemoteError:
            raise RemoteError(f"version {sha[:12]} is not available from {remote.repo}") from None
    data = git.read(f"{sha}:{remote.path}", cache)
    return data.decode("utf-8", errors="replace") if data is not None else None


def fetch(target: str) -> tuple[Remote, str, str]:
    """An item from another hive: where it is, the commit read, and its text.

    The commit is the one the URL named, else the followed branch's head.
    """
    remote, pinned = parse(target)
    sha = pinned or head(remote)
    text = show(remote, sha)
    if text is None:
        raise RemoteError(f"{remote.path} does not exist in {remote.repo} at {sha[:12]}")
    return remote, sha, text
