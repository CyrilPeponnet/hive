"""Sharing a hive through a git remote: the merge driver set up, a merge checked, one sync round.

Several clones (people, agents on several machines) push to one remote and merge what the others
pushed; nobody resolves a conflict by hand:

- `setup`: `.gitattributes` (`*.md merge=hive`) in the hive, and `merge.hive.driver` in the
  repository's config (`hive init` does both; `hive sync --setup` on a clone). Without the config,
  git merges as it always does, and `resolve` still finishes the merge.
- `resolve`: after `git merge`, what git left unmerged. A file edited on one side and deleted on the
  other keeps the edit; an item git saw as deleted and added (moved on one side, rewritten on the other,
  or moved to two places) is one item again, found by its `x-hive-handle`; anything left is merged by
  `hive.core.merge`. Two different items sharing a handle (two clones picked the same one) give one of
  them a longer handle.
- `check`: what must hold before a merge is pushed: every changed `.md` reads, has no key twice and no
  conflict marker, and no two items share a handle.
- `sync`: one round: fetch, merge, check, push, again while another clone pushed first. `busy`
  touches neither HEAD nor the working tree: the merge is made in git's objects (or, when it needs
  resolving, in a worktree of its own) and pushed, and the clone catches up when it is idle.
"""

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from hive.core import git, merge
from hive.core.frontmatter import FRONTMATTER_PATTERN, _Loader, parse_node

ATTRIBUTES = ".gitattributes"
RULE = "*.md merge=hive"
NAME = "hive: three-way merge of items"


#: No folder moves guessed: an item moved is moved by itself, and a new one stays where it was written
NO_GUESS = ("-c", "merge.directoryRenames=false")


class SyncError(RuntimeError):
    pass


def _git(top: Path, *args: str, check: bool = False, env: dict[str, str] | None = None,
         data: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    found = subprocess.run(["git", *_who(top), *args], cwd=top, capture_output=True, check=False, input=data,
                           env={**os.environ, **(env or {})})
    if check and found.returncode:
        raise SyncError(f"git {' '.join(args)}: {(found.stderr or found.stdout).decode(errors='replace').strip()}")
    return found


def _out(top: Path, *args: str, check: bool = True) -> str:
    return _git(top, *args, check=check).stdout.decode(errors="replace").strip()


_IDENTITY: dict[Path, list[str]] = {}


def _who(top: Path) -> list[str]:
    """A committer when git has none: a fresh machine or a container must still merge."""
    if top not in _IDENTITY:
        configured = subprocess.run(["git", "config", "user.email"], cwd=top, capture_output=True, check=False)
        _IDENTITY[top] = [] if configured.stdout.strip() else ["-c", "user.name=hive", "-c", "user.email=hive@localhost"]
    return _IDENTITY[top]


# --- set up -----------------------------------------------------------------


def command(python: str = "") -> str:
    """The driver as git runs it: this Python, so it is found whatever git's PATH; once that Python is gone
    (its environment moved or made again), `hive` on the PATH, so a plain `git pull` still merges items."""
    exe, args = shlex.quote(python or sys.executable), "merge-driver %O %A %B %P"
    return f"if [ -x {exe} ]; then {exe} -m hive {args}; else hive {args}; fi"


def write_attributes(root: Path) -> bool:
    """`*.md merge=hive` in the hive's `.gitattributes`; True when the file changed."""
    path = root / ATTRIBUTES
    lines = path.read_text().splitlines() if path.exists() else []
    if RULE in (line.strip() for line in lines):
        return False
    path.write_text("\n".join([*lines, RULE]) + "\n")
    return True


def configure(root: Path) -> None:
    """`merge.hive.name` and `merge.hive.driver` in the repository's own config (a clone needs it once)."""
    git._run("config", "merge.hive.name", NAME, cwd=root)
    git._run("config", "merge.hive.driver", command(), cwd=root)


def configured(root: Path) -> bool:
    return bool(git._run("config", "merge.hive.driver", cwd=root, check=False).stdout.strip())


def setup(root: Path, trigger: str = "") -> bool:
    """Both, with `.gitattributes` committed when it is new; True when anything changed."""
    from hive.core.store import commit, format_commit, writer

    with writer(root):
        was = configured(root) and git._run("config", "merge.hive.driver", cwd=root).stdout.strip() == command()
        configure(root)
        wrote = write_attributes(root)
        if wrote:
            commit(root, format_commit("init", "merge items with hive's merge driver", trigger=trigger or "operator"))
    return wrote or not was


# --- reading a version ------------------------------------------------------


@dataclass
class Tree:
    """The hive's files as some version has them: the working tree (`rev` ''), or a commit or tree."""

    top: Path
    prefix: str  # the hive's folder in the repository, with a trailing / ('' when it is the repository)
    rev: str = ""
    read: dict[str, str | None] = field(default_factory=dict, repr=False)

    def paths(self) -> list[str]:
        """The hive's `.md` files, relative to the repository's top."""
        if self.rev:
            out = _git(self.top, "ls-tree", "-r", "-z", "--name-only", self.rev, "--", self.prefix or ".").stdout
        else:
            out = _git(self.top, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                       self.prefix or ".").stdout
        names = {name for name in out.decode(errors="surrogateescape").split("\0") if name.endswith(".md")}
        return sorted(n for n in names if self.rev or (self.top / n).is_file())

    def text(self, path: str) -> str | None:
        if not self.rev:
            file = self.top / path
            return file.read_bytes().decode("utf-8", errors="surrogateescape") if file.is_file() else None
        if path not in self.read:
            self.load([path])
        return self.read.get(path)

    def load(self, paths: list[str]) -> None:
        """Read these files of a version at once (one `git cat-file --batch`), for `text`."""
        wanted = [p for p in paths if p not in self.read]
        if not self.rev or not wanted:
            return
        out = _git(self.top, "cat-file", "--batch", data="".join(f"{self.rev}:{p}\n" for p in wanted).encode()).stdout
        at = 0
        for path in wanted:
            end = out.index(b"\n", at)
            header = out[at:end].split()
            at = end + 1
            if len(header) != 3 or header[1] != b"blob":
                self.read[path] = None
                continue
            size = int(header[2])
            self.read[path] = out[at:at + size].decode("utf-8", errors="surrogateescape")
            at += size + 1


_HANDLE = re.compile(r"(?m)^x-hive-handle:[ \t]*(['\"]?)(.*?)\1[ \t]*$")
_TYPE = re.compile(r"(?m)^type:[ \t]*\S")


def _handle(text: str | None) -> str:
    """An item's handle, read from its frontmatter as hive writes it; '' when it is not an item."""
    match = FRONTMATTER_PATTERN.match(text.replace("\r\n", "\n")) if text else None
    if not match or not _TYPE.search(match.group(1)):
        return ""
    found = _HANDLE.search(match.group(1))
    return found.group(2).strip() if found else ""


def _handles(tree: Tree, paths: list[str] | None = None) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    paths = tree.paths() if paths is None else paths
    tree.load(paths)
    for path in paths:
        rel = path.removeprefix(tree.prefix)
        if rel in ("index.md", "log.md") or any(part.startswith(".") for part in rel.split("/")):
            continue
        handle = _handle(tree.text(path))
        if handle:
            found.setdefault(handle, []).append(path)
    return found


# --- checking ---------------------------------------------------------------

_MARKER = re.compile(r"^(<{7}|>{7})(?: |$)|^\|{7}(?: |$)", re.M)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")


def _duplicate_keys(text: str) -> list[str]:
    """Keys written twice in one mapping of the frontmatter (YAML reads the last one, silently)."""
    found: list[str] = []
    match = FRONTMATTER_PATTERN.match(text)
    if not match:
        return found
    try:
        node = yaml.compose(match.group(1), Loader=_Loader)
    except yaml.YAMLError:
        return found
    stack = [node] if node is not None else []
    while stack:
        here = stack.pop()
        if isinstance(here, yaml.MappingNode):
            seen: set[str] = set()
            for key, value in here.value:
                name = str(getattr(key, "value", key))
                if name in seen:
                    found.append(name)
                seen.add(name)
                stack.append(value)
        elif isinstance(here, yaml.SequenceNode):
            stack.extend(here.value)
    return found


def markers(text: str) -> bool:
    """True when the text has git's conflict markers, outside a fenced block."""
    fence = ""
    for line in text.splitlines():
        opened = _FENCE.match(line)
        if opened:
            mark = opened.group(1)
            if not fence:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence):
                fence = ""
            continue
        if not fence and _MARKER.match(line):
            return True
    return False


def problems_in(path: str, text: str) -> list[str]:
    """What is wrong with one file after a merge: it does not read, a key twice, a conflict marker."""
    out: list[str] = []
    text = text.replace("\r\n", "\n")
    if markers(text):
        out.append(f"{path}: git's conflict markers")
    if FRONTMATTER_PATTERN.match(text):
        try:
            meta, _ = parse_node(text)
        except Exception as error:  # noqa: BLE001 - what does not read, said
            return [*out, f"{path}: does not read: {str(error).splitlines()[0]}"]
        if not isinstance(meta, dict):
            out.append(f"{path}: its frontmatter is not a mapping")
        out += [f"{path}: {key} written twice" for key in dict.fromkeys(_duplicate_keys(text))]
    return out


def problems(tree: Tree, changed: list[str] | None = None) -> list[str]:
    """What must be fixed before this version is pushed: in the files changed (all when None), and any two
    items sharing a handle."""
    paths = tree.paths()
    looked = paths if changed is None else [p for p in changed if p.endswith(".md")]
    out: list[str] = []
    tree.load(looked)
    for path in looked:
        text = tree.text(path)
        if text is not None:
            out += problems_in(_rel(tree, path), text)
    for handle, where in _handles(tree, paths).items():
        if len(where) > 1 and (changed is None or set(where) & set(changed)):
            out.append(f"[{handle}] is the handle of {len(where)} notes: " + ", ".join(_rel(tree, w) for w in where))
    return out


def _rel(tree: Tree, path: str) -> str:
    return path.removeprefix(tree.prefix)


def kept_versions(tree: Tree, changed: list[str]) -> list[str]:
    """The changed files where a merge kept two versions: to read, then keep (hive keep ITEM)."""
    out = []
    for path in changed:
        text = tree.text(path) if path.endswith(".md") else None
        if text and (merge.OTHER in text or merge.CONFLICT in text):
            out.append(_rel(tree, path))
    return out


def check(root: Path, changed: list[str] | None = None) -> list[str]:
    """`problems` in the hive's working tree; `changed` relative to the hive's root."""
    tree = locate(root)
    return problems(tree, None if changed is None else [tree.prefix + c for c in changed])


def locate(root: Path, rev: str = "") -> Tree:
    top = git.toplevel(root)
    if top is None:
        raise SyncError(f"{root} is not in a git repository")
    prefix = Path(root).resolve().relative_to(top.resolve()).as_posix()
    return Tree(top, "" if prefix == "." else prefix + "/", rev)


# --- resolving a merge ------------------------------------------------------


def _unmerged(top: Path) -> dict[str, dict[int, str]]:
    """What git left unmerged: path → {stage: blob} (1 the ancestor, 2 ours, 3 theirs)."""
    found: dict[str, dict[int, str]] = {}
    for entry in _git(top, "ls-files", "-u", "-z").stdout.decode(errors="surrogateescape").split("\0"):
        if "\t" not in entry:
            continue
        info, path = entry.split("\t", 1)
        _, blob, stage = info.split()
        found.setdefault(path, {})[int(stage)] = blob
    return found


def _blob(top: Path, blob: str) -> str:
    return _git(top, "cat-file", "blob", blob).stdout.decode("utf-8", errors="surrogateescape")


def _write(top: Path, path: str, text: str) -> None:
    file = top / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode("utf-8", errors="surrogateescape"))


def _remove(top: Path, path: str) -> None:
    _git(top, "rm", "-q", "-f", "--cached", "--ignore-unmatch", "--", path)
    file = top / path
    if file.is_file():
        file.unlink()
        folder = file.parent
        while folder != top and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent


def resolve(top: Path, prefix: str = "") -> list[str]:
    """Finish a merge git left unmerged, in the working tree at `top`; the paths it resolved.

    Refused (SyncError) when something outside the hive's folder is unmerged: that is not the hive's to decide.
    """
    left = _unmerged(top)
    outside = [p for p in left if not p.startswith(prefix)]
    if outside:
        raise SyncError("unmerged outside the hive: " + ", ".join(outside[:5]))
    for path, stages in left.items():
        if 2 in stages and 3 in stages:
            base = _blob(top, stages[1]) if 1 in stages else ""
            ours, theirs = _blob(top, stages[2]), _blob(top, stages[3])
            if path.endswith(".md"):
                text, _ = merge.merge_texts(base, ours, theirs)
                _write(top, path, text)
            else:  # not an item: ours stays, theirs is in the history
                _git(top, "checkout", "--ours", "--", path, check=True)
        elif 2 in stages or 3 in stages:  # deleted (or moved) on the other side: the version that is left
            _write(top, path, _blob(top, stages[2] if 2 in stages else stages[3]))
        else:  # deleted on both sides
            _remove(top, path)
            continue
        _git(top, "add", "--", path, check=True)
    return sorted(left)


def one_item(top: Path, prefix: str, ours: str, theirs: str) -> list[str]:
    """Make each item one file again, by its handle, in a merge in progress at `top`; the paths it changed.

    A handle on two files is one item when each side has it once and the ancestor once: git saw a move as a
    delete and an add. Its versions are merged where it was moved to (the first path when both sides
    moved it). Otherwise two items took the same handle: the one that had it first keeps it.
    """
    here = Tree(top, prefix)
    current = _handles(here)
    twice = {handle: paths for handle, paths in current.items() if len(paths) > 1}
    if not twice:
        return []
    base = _out(top, "merge-base", ours, theirs, check=False)
    sides = {name: Tree(top, prefix, rev) for name, rev in (("base", base), ("ours", ours), ("theirs", theirs)) if rev}
    known = {name: _handles(tree) for name, tree in sides.items()}
    changed: list[str] = []
    taken = set(current)
    for handle, paths in twice.items():
        was, mine, yours = (known.get(n, {}).get(handle, []) for n in ("base", "ours", "theirs"))
        if len(was) == 1 and len(mine) <= 1 and len(yours) <= 1 and (mine or yours):
            moved = sorted(p for p in (*mine, *yours) if p != was[0])
            target = moved[0] if moved else was[0]
            text, _ = merge.merge_texts(
                sides["base"].text(was[0]) or "",
                sides["ours"].text(mine[0]) if mine else (here.text(target) or ""),
                sides["theirs"].text(yours[0]) if yours else (here.text(target) or ""))
            _write(top, target, text)
            _git(top, "add", "--", target, check=True)
            changed.append(target)
            for path in paths:
                if path != target:
                    _remove(top, path)
                    changed.append(path)
            continue
        first = was[0] if len(was) == 1 and was[0] in paths else min(paths)
        for path in paths:
            if path == first:
                continue
            fresh = _fresh_handle(path.removeprefix(prefix).removesuffix(".md"), taken)
            taken.add(fresh)
            text = here.text(path) or ""
            _write(top, path, text.replace(f"x-hive-handle: {handle}\n", f"x-hive-handle: {fresh}\n", 1)
                   if f"x-hive-handle: {handle}\n" in text else _rehandled(text, fresh))
            _git(top, "add", "--", path, check=True)
            changed.append(path)
    return changed


def _fresh_handle(address: str, taken: set[str]) -> str:
    digest = hashlib.sha1(address.encode()).hexdigest()  # noqa: S324 - an id, as hive.core.store makes them
    return next(digest[:size] for size in (6, 8, 12, 40) if digest[:size] not in taken or size == 40)


def _rehandled(text: str, handle: str) -> str:
    meta, body = parse_node(text.replace("\r\n", "\n"))
    meta["x-hive-handle"] = handle
    return merge.dump(meta, body)


# --- a sync round -----------------------------------------------------------


@dataclass
class Round:
    """What one sync round did."""

    state: str  # even, pulled, pushed, behind (busy: it catches up when idle), refused
    ahead: int = 0
    behind: int = 0
    merged: bool = False
    kept: list[str] = field(default_factory=list)  # files a merge kept two versions of: to read
    problems: list[str] = field(default_factory=list)
    said: str = ""


def _counts(top: Path, theirs: str) -> tuple[int, int]:
    ahead, behind = _out(top, "rev-list", "--left-right", "--count", f"HEAD...{theirs}").split()
    return int(ahead), int(behind)


def _message(remote: str, branch: str, trigger: str) -> str:
    from hive.core.store import format_commit

    return format_commit("merge", f"changes from {remote}/{branch}", trigger)


def merge_here(top: Path, prefix: str, theirs: str, message: str) -> Round:
    """Merge `theirs` into the working tree at `top`, resolve it, check it and commit it, or leave it as it was."""
    ours = _out(top, "rev-parse", "HEAD")
    theirs = _out(top, "rev-parse", theirs)
    done = _git(top, *NO_GUESS, "merge", "--no-ff", "--no-commit", "-q", theirs)
    if done.returncode and not _unmerged(top):
        _git(top, "merge", "--abort")
        raise SyncError("git merge: " + (done.stderr or done.stdout).decode(errors="replace").strip())
    try:
        resolve(top, prefix)
        one_item(top, prefix, ours, theirs)
    except Exception:
        _git(top, "merge", "--abort")
        raise
    changed = _changed(top, prefix, ours, theirs)
    tree = Tree(top, prefix)
    found = problems(tree, changed)
    if found:
        _git(top, "merge", "--abort")
        return Round("refused", problems=found, said="the merge does not check: nothing pushed")
    _git(top, "commit", "-q", "--no-verify", "-m", message, check=True)
    return Round("merged", merged=True, kept=kept_versions(tree, changed))


def _changed(top: Path, prefix: str, ours: str, theirs: str, rev: str = "") -> list[str]:
    """The hive's files a merge made different from either side."""
    found: set[str] = set()
    for side in (ours, theirs):
        args = ["diff", "--name-only", "-z", "--no-renames", side, *([rev] if rev else []), "--", prefix or "."]
        found.update(n for n in _git(top, *args).stdout.decode(errors="surrogateescape").split("\0") if n)
    if not rev:  # staged and new files too
        found.update(n for n in _git(top, "diff", "--name-only", "-z", "--cached", ours, "--", prefix or ".")
                     .stdout.decode(errors="surrogateescape").split("\0") if n)
    return sorted(found)


def _push(top: Path, remote: str, rev: str, branch: str) -> bool:
    return _git(top, "push", "-q", remote, f"{rev}:refs/heads/{branch}").returncode == 0


def sync(root: Path, busy: bool = False, remote: str = "origin", branch: str = "", trigger: str = "",
         tries: int = 5) -> Round:
    """One round: fetch, merge what others pushed, check, push; again when another clone pushed first."""
    from hive.core.store import settle, writer

    tree = locate(root)
    top, prefix = tree.top, tree.prefix
    branch = branch or _out(top, "symbolic-ref", "--short", "HEAD", check=False) or "main"
    theirs = f"refs/remotes/{remote}/{branch}"
    message = _message(remote, branch, trigger)
    last = Round("refused", said="another clone pushed first every time")
    for _ in range(tries):
        fetched = _git(top, "fetch", "-q", remote)
        if fetched.returncode:
            return Round("refused", said="git fetch: " + fetched.stderr.decode(errors="replace").strip())
        if not _out(top, "rev-parse", "--verify", "--quiet", theirs, check=False):
            return Round("pushed" if _push(top, remote, "HEAD", branch) else "refused", said="first push")
        if busy:
            last = _busy(top, prefix, remote, branch, theirs, message)
        else:
            with writer(root):
                settle(root)
                last = _idle(top, prefix, remote, branch, theirs, message)
        if last.state != "retry":
            return last
    return last


def _idle(top: Path, prefix: str, remote: str, branch: str, theirs: str, message: str) -> Round:
    ahead, behind = _counts(top, theirs)
    if not ahead and not behind:
        return Round("even")
    if not ahead:
        _git(top, "merge", "-q", "--ff-only", theirs, check=True)
        return Round("pulled", behind=behind)
    result = Round("pushed", ahead=ahead, behind=behind)
    if behind:
        made = merge_here(top, prefix, theirs, message)
        if made.state == "refused":
            return made
        result.merged, result.kept = True, made.kept
    if not _push(top, remote, "HEAD", branch):
        return Round("retry")
    return result


def _busy(top: Path, prefix: str, remote: str, branch: str, theirs: str, message: str) -> Round:
    ahead, behind = _counts(top, theirs)
    if not ahead:
        return Round("even" if not behind else "behind", behind=behind)
    head = _out(top, "rev-parse", "HEAD")
    rev = head
    result = Round("pushed", ahead=ahead, behind=behind)
    if behind:
        made = _merge_tree(top, prefix, head, theirs, message)
        if made is None:
            made = _in_worktree(top, prefix, head, theirs, message)
        if isinstance(made, Round):
            return made
        rev, result.merged, result.kept = made[0], True, made[1]
    if not _push(top, remote, rev, branch):
        return Round("retry")
    return result


def _merge_tree(top: Path, prefix: str, head: str, theirs: str, message: str) -> tuple[str, list[str]] | None:
    """The merge in git's objects only: its commit, or None when it needs resolving."""
    made = _git(top, *NO_GUESS, "merge-tree", "--write-tree", head, theirs)
    if made.returncode:
        return None
    tree_id = made.stdout.decode().split()[0]
    tree = Tree(top, prefix, tree_id)
    changed = _changed(top, prefix, head, _out(top, "rev-parse", theirs), tree_id)
    if problems(tree, changed):
        return None
    commit = _git(top, "commit-tree", tree_id, "-p", head, "-p", theirs, data=message.encode(), check=True)
    return commit.stdout.decode().strip(), kept_versions(tree, changed)


def _in_worktree(top: Path, prefix: str, head: str, theirs: str, message: str) -> tuple[str, list[str]] | Round:
    """The merge in a worktree of its own: HEAD and the working tree stay as they are."""
    place = Path(tempfile.mkdtemp(prefix="hive-sync-"))
    try:
        _git(top, "worktree", "add", "-q", "--detach", str(place / "tree"), head, check=True)
        where = place / "tree"
        made = merge_here(where, prefix, _out(top, "rev-parse", theirs), message)
        if made.state == "refused":
            return made
        return _out(where, "rev-parse", "HEAD"), made.kept
    finally:
        _git(top, "worktree", "remove", "--force", str(place / "tree"))
        shutil.rmtree(place, ignore_errors=True)
        _git(top, "worktree", "prune")
