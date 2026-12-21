"""The handful of git operations the hive needs.

Trimmed from LRD's `core/git.py`: the hive commits, reads HEAD and reads a
file as it was at an older commit. Nothing else.

Every operation is limited to the hive's own folder (`cwd`, with the pathspec
`.`), so a hive can be a folder inside a larger repository, next to code: it
stages, commits, restores and reads only its own files. Where the hive is the
whole repository, `.` is everything, as before.
"""

import atexit
import contextlib
import functools
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path


def _run(*args: str, cwd: str | Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def init(path: str | Path) -> None:
    """Create a repository on `main` at `path` (which must exist)."""
    _run("init", "-b", "main", cwd=path)


def is_repo(path: str | Path) -> bool:
    """True when `path` is the top of a git repository."""
    return (Path(path) / ".git").exists()


def toplevel(path: str | Path) -> Path | None:
    """The top of the repository `path` is in, or None when it is in none."""
    if not Path(path).is_dir():
        return None
    result = _run("rev-parse", "--show-toplevel", cwd=path, check=False)
    return Path(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip() else None


def head(cwd: str | Path) -> str:
    """Current HEAD commit hash, or '' if the repo has no commits."""
    result = _run("rev-parse", "HEAD", cwd=cwd, check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def dirty(cwd: str | Path) -> bool:
    """True when the working tree differs from HEAD (a human mid-edit)."""
    return bool(_run("status", "--porcelain", "--", ".", cwd=cwd, check=False).stdout.strip())


def _identity(cwd: str | Path) -> list[str]:
    """Options naming a committer when git has none configured.

    A fresh machine or a container often has no user.name; refusing to write
    a note because of it would be the wrong failure.
    """
    configured = _run("config", "user.email", cwd=cwd, check=False).stdout.strip()
    return [] if configured else ["-c", "user.name=hive", "-c", "user.email=hive@localhost"]


def discard(cwd: str | Path) -> None:
    """Put the hive's folder back as HEAD has it: changed files restored, new ones removed.

    Only the hive's folder: in a larger repository, the rest of the working tree is someone's work.
    """
    _run("reset", "-q", "HEAD", "--", ".", cwd=cwd, check=False)  # unstage what the batch staged
    _run("checkout", "HEAD", "--", ".", cwd=cwd, check=False)  # tracked files as HEAD has them
    _run("clean", "-fdq", "--", ".", cwd=cwd)


def pending(cwd: str | Path) -> list[tuple[str, str]]:
    """What the next commit of this folder would change: (status A/M/D, path relative to it). A move is both."""
    _run("add", "-A", "--", ".", cwd=cwd)
    return _statuses(_run("diff", "--cached", "--name-status", "--no-renames", "-z", "--relative", "HEAD", "--", ".", cwd=cwd).stdout)


def changed_since(since: str, cwd: str | Path) -> set[str]:
    """The files of this folder that differ between a commit and HEAD."""
    out = _run("diff", "--name-status", "--no-renames", "-z", "--relative", since, "HEAD", "--", ".", cwd=cwd).stdout
    return {path for _, path in _statuses(out)}


def _statuses(out: str) -> list[tuple[str, str]]:
    fields = out.split("\0")
    return [(status[:1], path) for status, path in zip(fields[::2], fields[1::2], strict=False) if status]


def keyed(key: str, cwd: str | Path) -> str:
    """The commit a caller made under this key (its `Key:` trailer), or ''."""
    out = _run("log", "--fixed-strings", f"--grep=Key: {key}",
               "--format=%H%x1f%(trailers:key=Key,valueonly,separator=%x2c)", "--", ".", cwd=cwd, check=False).stdout
    return next((sha for sha, _, said in (row.partition("\x1f") for row in out.splitlines()) if said.strip() == key), "")


class GitError(RuntimeError):
    pass


def commit(message: str, cwd: str | Path) -> str:
    """Stage everything and commit.

    Returns:
        The new commit hash, or '' when there was nothing to commit.
    """
    _run("add", "-A", "--", ".", cwd=cwd)
    if _run("diff", "--cached", "--quiet", "--", ".", cwd=cwd, check=False).returncode == 0:
        return ""  # nothing of the hive's changed (whatever else did)
    # `-- .` commits the hive's folder only, leaving whatever else is staged in a larger repository
    result = _run(*_identity(cwd), "commit", "-m", message, "--", ".", cwd=cwd, check=False)
    if result.returncode != 0:
        if "nothing to commit" in result.stdout:
            return ""
        said = (result.stderr or result.stdout).strip().splitlines()
        if any("gpg" in line or "sign" in line for line in said):  # commit.gpgsign, and no signer found
            raise GitError("git could not sign the commit: is gpg on this server's PATH? "
                           "hive serve --install again gives the service the one this shell finds")
        raise GitError(f"git commit failed: {said[-1] if said else result.returncode}")
    return head(cwd)


_READERS: dict[str, tuple[subprocess.Popen[bytes], str, threading.Lock]] = {}
_READERS_MOST = 16  # repositories kept open: a server of many hives does not hold a process for each
_READING = threading.RLock()  # the readers opened and closed one at a time; each answers one question at a time


@functools.lru_cache(maxsize=256)
def _where(cwd: str) -> str:
    """A folder as one name, its links followed: once for each, not for each of the thousands of reads of a review."""
    return str(Path(cwd).resolve())


def _reader(cwd: str | Path) -> tuple[subprocess.Popen[bytes], str, threading.Lock]:
    """One `git cat-file --batch` per repository for the whole process, the hive's folder in it, and its lock: the
    server answers several requests at once, each hive's reads beside the others'."""
    key = _where(str(cwd))
    with _READING:
        if key not in _READERS or _READERS[key][0].poll() is not None or _READERS[key][0].stdin.closed:  # type: ignore[union-attr]  # gone, or going
            prefix = _run("rev-parse", "--show-prefix", cwd=cwd, check=False).stdout.strip()
            process = subprocess.Popen(["git", "cat-file", "--batch"], cwd=cwd, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            while len(_READERS) >= _READERS_MOST:
                _close(next(iter(_READERS)))
            _READERS[key] = (process, prefix, threading.Lock())
        return _READERS[key]


def _close(key: str) -> None:
    process, _, asking = _READERS.pop(key)
    with asking:  # not in the middle of an answer
        process.kill()
        for pipe in (process.stdin, process.stdout):
            with contextlib.suppress(BrokenPipeError):  # closed already when git stopped by itself
                pipe.close()  # type: ignore[union-attr]
    process.wait()  # no zombie left


@atexit.register
def _close_readers() -> None:
    for process, _, _ in _READERS.values():
        process.kill()
    _READERS.clear()


def read(name: str, cwd: str | Path) -> bytes | None:
    """An object by any name git takes (`<rev>:<path>`, `<sha>^{commit}`), or None when there is none."""
    process, _, asking = _reader(cwd)
    with asking:
        assert process.stdin is not None and process.stdout is not None
        try:
            process.stdin.write(name.encode() + b"\n")
            process.stdin.flush()
        except BrokenPipeError:  # git stopped already: not in a repository
            with contextlib.suppress(BrokenPipeError):
                process.stdin.close()
            return None
        header = process.stdout.readline().split()
        if len(header) != 3 or header[1] in (b"missing", b"ambiguous"):
            return None
        data = process.stdout.read(int(header[2]))
        process.stdout.read(1)
        return data


def blob(rev: str, relpath: str, cwd: str | Path) -> bytes | None:
    """A file of this folder as of `rev`, or None if the commit or the file is not there."""
    return read(f"{rev}:{_reader(cwd)[1]}{relpath}", cwd)


def show(rev: str, relpath: str, cwd: str | Path) -> str | None:
    """A file's text as of `rev`, or None if the commit or the file is not there."""
    data = blob(rev, relpath, cwd)
    return data.decode("utf-8", errors="replace") if data is not None else None


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # what a repository held before its first commit


@dataclass(frozen=True)
class Commit:
    """A commit as Hive reads it: its parent, subject, `Trigger:` and `Evidence:`, and the files of this folder it
    touched (both sides of a move)."""

    sha: str
    parent: str
    subject: str
    who: str
    evidence: str
    files: tuple[str, ...]
    parents: tuple[str, ...] = ()  # all of them: two for a merge

    @property
    def merge(self) -> bool:
        return len(self.parents) > 1


def log(cwd: str | Path) -> list[Commit]:
    """The commits touching this folder, newest first."""
    trailer = "%(trailers:key={},valueonly,separator=%x2c)"
    out = _run(
        "log", "--no-renames", "--relative", "--name-only",
        f"--format=%x1e%H%x1f%P%x1f%s%x1f{trailer.format('Trigger')}%x1f{trailer.format('Evidence')}%x1f",
        "--", ".", cwd=cwd, check=False,
    ).stdout
    found = []
    for record in out.split("\x1e")[1:]:
        sha, parents, subject, who, evidence, files = (record.split("\x1f") + [""] * 6)[:6]
        found.append(Commit(sha, (parents.split() or [""])[0], subject, who.strip(), evidence.strip(),
                            tuple(line for line in files.splitlines() if line), tuple(parents.split())))
    return found


_MADE = ("commit", "cherry-pick", "revert", "rebase (pick)", "rebase (reword)", "rebase (squash)", "rebase (fixup)")


def made_here(cwd: str | Path) -> set[str] | None:
    """The commits made in this clone (its reflog says so), or None when that cannot tell: no remote, no reflog.

    A clone that shares its hive also has the commits others pushed, under the same names when the same agent
    runs on several machines; "your last change" is one made here.
    """
    if not _run("remote", cwd=cwd, check=False).stdout.strip():
        return None
    out = _run("log", "-g", "--format=%H%x1f%gs", "HEAD", cwd=cwd, check=False).stdout
    rows = [line.partition("\x1f") for line in out.splitlines() if line]
    if not rows:
        return None
    return {sha for sha, _, said in rows if said.startswith(_MADE)}


def last_before(stamp: str, cwd: str | Path) -> str:
    """The last commit made at or before `stamp` (a date or a time), or the empty tree if none was."""
    result = _run("rev-list", "-1", f"--before={stamp}", "HEAD", "--", ".", cwd=cwd, check=False)
    return result.stdout.strip() or EMPTY_TREE


def commit_of(ref: str, cwd: str | Path) -> str:
    """The commit `ref` names (a hash, a tag), or '' if it names none."""
    result = _run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=cwd, check=False)
    return result.stdout.strip()


def commits(base: str, head: str, cwd: str | Path) -> list[tuple[str, str, str]]:
    """The commits after `base` up to `head` that touch this folder, oldest first: (hash, subject, who). A merge
    is not one: the changes it brings in are.

    Who is the commit's `Trigger:` (`claude-code/2.1`, `human:you`); '' for a commit Hive did not make.
    """
    out = _run(
        "log", "--reverse", "--no-merges", "--format=%H%x1f%s%x1f%(trailers:key=Trigger,valueonly,separator=%x2c)%x1e",
        f"{base}..{head}", "--", ".", cwd=cwd, check=False,
    ).stdout
    found: list[tuple[str, str, str]] = []
    for record in out.split("\x1e"):
        fields = record.strip("\n").split("\x1f")
        if len(fields) == 3 and fields[0]:
            found.append((fields[0], fields[1], fields[2].strip()))
    return found


def changed(base: str, cwd: str | Path) -> list[tuple[str, str, str]]:
    """What changed from `base` to HEAD, file by file: (status A/M/D/R, old path, new path)."""
    out = _run("diff", "--name-status", "-M", "-z", "--relative", base, "HEAD", "--", ".", cwd=cwd, check=False).stdout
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


def changes_by(who: str, cwd: str | Path, most: int = 10) -> list[tuple[str, str]]:
    """The last changes one actor made here, newest first: when, and what (the commit's subject)."""
    out = _run("log", "-n", "2000", "--format=%x1e%cI%x1f%s%x1f%(trailers:key=Trigger,valueonly,separator=%x2c)",
               "--", ".", cwd=cwd, check=False).stdout
    found = []
    for record in out.split("\x1e")[1:]:
        when, subject, by = (record.split("\x1f") + ["", "", ""])[:3]
        if by.strip() == who:
            found.append((when, subject))
            if len(found) == most:
                break
    return found


def changed_at(path: str | Path, cwd: str | Path) -> str:
    """When a file last changed: its newest commit's date ('' when it has none)."""
    return _run("log", "-1", "--format=%cI", "--", str(path), cwd=cwd, check=False).stdout.strip()


def last_changed(base: str, cwd: str | Path) -> dict[str, str]:
    """For every file changed since `base`, when it last changed (its newest commit's date)."""
    rng = "HEAD" if base == EMPTY_TREE else f"{base}..HEAD"
    out = _run("log", "--format=%x00%cI", "--name-only", "--relative", rng, "--", ".", cwd=cwd, check=False).stdout
    found: dict[str, str] = {}
    for block in out.split("\0")[1:]:
        lines = block.strip("\n").splitlines()
        if not lines:
            continue
        for path in lines[1:]:
            if path.strip():
                found.setdefault(path.strip(), lines[0].strip())
    return found


def since(cwd: str | Path, after: str, limit: int = 400) -> list[tuple[str, str, str, list[str]]]:
    """The commits touching this folder after a moment, newest first: (date, subject, who, files under it)."""
    out = _run(
        "log", f"-{limit}", f"--since={after}", "--no-merges", "--relative", "--name-only",
        "--format=%x1e%cI%x1f%s%x1f%(trailers:key=Trigger,valueonly,separator=%x2c)%x1f", "--", ".", cwd=cwd, check=False,
    ).stdout
    rows = [record.split("\x1f") for record in out.split("\x1e")[1:]]
    return [(r[0], r[1], r[2].strip(), r[3].split()) for r in rows if len(r) == 4]


def written_by(cwd: str | Path, limit: int = 2000) -> list[tuple[str, str]]:
    """Who made the commits touching this folder, newest first: (date, who)."""
    out = _run("log", f"-{limit}", "--no-merges", "--relative",
               "--format=%cI%x1f%(trailers:key=Trigger,valueonly,separator=%x2c)", "--", ".", cwd=cwd, check=False).stdout
    return [(when, who.strip()) for when, _, who in (line.partition("\x1f") for line in out.splitlines()) if when]


def touched(commit: str, cwd: str | Path) -> list[tuple[str, str, str]]:
    """What a commit did to the files of this folder: (A, M, D or R, path before, path after)."""
    out = _run("show", "-M", "--format=", "--name-status", "--relative", commit, "--", ".", cwd=cwd, check=False).stdout
    found = []
    for line in out.splitlines():
        status, *paths = line.split("\t")
        if paths:
            found.append((status[:1], paths[0], paths[-1]))
    return found


def moved(cwd: str | Path) -> dict[str, str]:
    """Where each file of this folder that was ever renamed is now: {path then: path now}, through every move."""
    out = _run("log", "-M", "--diff-filter=R", "--name-status", "--relative", "--format=", "--", ".", cwd=cwd, check=False).stdout
    now: dict[str, str] = {}
    for line in out.splitlines():  # newest first: a later move is known before the one that led to it
        status, *paths = line.split("\t")
        if status.startswith("R") and len(paths) == 2:
            now.setdefault(paths[0], now.get(paths[1], paths[1]))
    return now


def recent(cwd: str | Path, limit: int = 10, skip: int = 0, *, ref: str = "HEAD") -> list[tuple[str, str, str, str, list[str]]]:
    """The commits touching this folder from `ref`, after the `skip` newest: (date, subject, who, commit, files)."""
    out = _run(
        "log", f"-{limit}", f"--skip={skip}", "--no-merges", "--relative", "--name-only",
        "--format=%x1e%cI%x1f%s%x1f%(trailers:key=Trigger,valueonly,separator=%x2c)%x1f%h%x1f", ref, "--", ".", cwd=cwd,
        check=False,
    ).stdout
    rows = [record.split("\x1f") for record in out.split("\x1e")[1:]]
    return [(r[0], r[1], r[2].strip(), r[3], r[4].split()) for r in rows if len(r) == 5]
