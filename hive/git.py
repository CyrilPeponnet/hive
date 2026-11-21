"""The handful of git operations the hive needs.

Trimmed from LRD's `core/git.py`: the hive commits, reads HEAD and reads a
file as it was at an older commit. Nothing else.
"""

import subprocess
from pathlib import Path


def _run(*args: str, cwd: str | Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def init(path: str | Path) -> None:
    """Create a repository on `main` at `path` (which must exist)."""
    _run("init", "-b", "main", cwd=path)


def is_repo(path: str | Path) -> bool:
    """True when `path` is the top of a git repository."""
    return (Path(path) / ".git").exists()


def head(cwd: str | Path) -> str:
    """Current HEAD commit hash, or '' if the repo has no commits."""
    result = _run("rev-parse", "HEAD", cwd=cwd, check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def dirty(cwd: str | Path) -> bool:
    """True when the working tree differs from HEAD (a human mid-edit)."""
    return bool(_run("status", "--porcelain", cwd=cwd, check=False).stdout.strip())


def _identity(cwd: str | Path) -> list[str]:
    """Options naming a committer when git has none configured.

    A fresh machine or a container often has no user.name; refusing to write
    a note because of it would be the wrong failure.
    """
    configured = _run("config", "user.email", cwd=cwd, check=False).stdout.strip()
    return [] if configured else ["-c", "user.name=hive", "-c", "user.email=hive@localhost"]


def discard(cwd: str | Path) -> None:
    """Put the working tree back as HEAD has it: changed files restored, new ones removed."""
    _run("reset", "--hard", "HEAD", cwd=cwd)
    _run("clean", "-fdq", cwd=cwd)


def commit(message: str, cwd: str | Path) -> str:
    """Stage everything and commit.

    Returns:
        The new commit hash, or '' when there was nothing to commit.
    """
    _run("add", "-A", cwd=cwd)
    result = _run(*_identity(cwd), "commit", "-m", message, cwd=cwd, check=False)
    if result.returncode != 0:
        if "nothing to commit" in result.stdout:
            return ""
        raise subprocess.CalledProcessError(
            result.returncode, "git commit", result.stdout, result.stderr
        )
    return head(cwd)


def show(rev: str, relpath: str, cwd: str | Path) -> str | None:
    """A file's text as of `rev`, or None if the commit or the file is not there."""
    result = _run("show", f"{rev}:{relpath}", cwd=cwd, check=False)
    return result.stdout if result.returncode == 0 else None


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # what a repository held before its first commit


def last_before(stamp: str, cwd: str | Path) -> str:
    """The last commit made at or before `stamp` (a date or a time), or the empty tree if none was."""
    result = _run("rev-list", "-1", f"--before={stamp}", "HEAD", cwd=cwd, check=False)
    return result.stdout.strip() or EMPTY_TREE


def commit_of(ref: str, cwd: str | Path) -> str:
    """The commit `ref` names (a hash, a tag), or '' if it names none."""
    result = _run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=cwd, check=False)
    return result.stdout.strip()


def changed(base: str, cwd: str | Path) -> list[tuple[str, str, str]]:
    """What changed from `base` to HEAD, file by file: (status A/M/D/R, old path, new path)."""
    out = _run("diff", "--name-status", "-M", "-z", base, "HEAD", cwd=cwd, check=False).stdout
    fields = out.split("\0")
    found: list[tuple[str, str, str]] = []
    i = 0
    while i < len(fields) - 1:
        status = fields[i][:1]
        if status in "RC":
            found.append((status, fields[i + 1], fields[i + 2]))
            i += 3
        else:
            found.append((status, fields[i + 1], fields[i + 1]))
            i += 2
    return found


def last_changed(base: str, cwd: str | Path) -> dict[str, str]:
    """For every file changed since `base`, when it last changed (its newest commit's date)."""
    rng = "HEAD" if base == EMPTY_TREE else f"{base}..HEAD"
    out = _run("log", "--format=%x00%cI", "--name-only", rng, cwd=cwd, check=False).stdout
    found: dict[str, str] = {}
    for block in out.split("\0")[1:]:
        lines = block.strip("\n").splitlines()
        if not lines:
            continue
        for path in lines[1:]:
            if path.strip():
                found.setdefault(path.strip(), lines[0].strip())
    return found
