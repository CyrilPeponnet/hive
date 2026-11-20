"""Files kept with an item: a booking confirmation, a photo, a spreadsheet.

A file is copied into the hive, at `files/<hash>/<its name>`, and the item lists
it under `files:` in its frontmatter. Kept by content, the same file attached
twice is stored once, and an item can move without its files moving. They are
committed with the item, so they are versioned and shared like everything else.

What Hive compares is still the item's text: attaching or removing a file never
makes anything need review, as giving a source doesn't. A file does count as a
source — it is what the claim came from.

Files are for documents, not archives: anything over the limit (10 MB, or
$HIVE_MAX_FILE_MB) is refused with a pointer to `hive save` its link instead,
because git keeps every version of a big file for ever.
"""

import hashlib
import os
import shutil
from pathlib import Path

from hive.store import HiveError, Node, iter_nodes

FILES = "files"


def limit() -> int:
    """The largest file kept in the hive, in bytes."""
    return int(float(os.environ.get("HIVE_MAX_FILE_MB") or 10) * 1024 * 1024)


def size_text(size: int) -> str:
    """84 KB, 1.2 MB."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


def attached(node: Node) -> list[str]:
    """The files an item keeps, as paths inside the hive."""
    value = node.metadata.get("files") or []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def check(paths: list[str]) -> list[Path]:
    """The files to attach, refused before anything is written if one cannot be kept."""
    found = []
    for raw in paths:
        path = Path(raw).expanduser()
        if not path.is_file():
            raise HiveError(f"no such file: {raw}")
        size = path.stat().st_size
        if size > limit():
            raise HiveError(
                f"{path.name} is {size_text(size)}; the hive keeps files up to {size_text(limit())}. "
                "Keep it elsewhere and `hive save` its link."
            )
        found.append(path)
    return found


def store(root: Path, path: Path) -> str:
    """Copy a file into the hive (once, whatever it is called); its path inside the hive."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    clean = path.name.replace("/", "-").lstrip(".") or "file"
    inside = f"{FILES}/{digest}/{clean}"
    target = root / inside
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    return inside


def attach(root: Path, node: Node, paths: list[str]) -> list[str]:
    """Keep these files with the item (written with it); their names."""
    kept = [store(root, path) for path in check(paths)]
    node.metadata["files"] = list(dict.fromkeys(attached(node) + kept))
    return [name(inside) for inside in kept]


def detach(node: Node, names: list[str]) -> list[str]:
    """Stop keeping these files (by name) with the item; the paths let go."""
    current = attached(node)
    gone = []
    for wanted in names:
        match = [p for p in current if name(p) == wanted or p == wanted]
        if not match:
            listed = ", ".join(name(p) for p in current) or "none"
            raise HiveError(f"{node.title} has no file called {wanted!r} (it has: {listed})")
        gone += match
    remaining = [p for p in current if p not in gone]
    if remaining:
        node.metadata["files"] = remaining
    else:
        node.metadata.pop("files", None)
    return gone


def prune(root: Path, nodes: list[Node] | None = None) -> None:
    """Delete the stored files no item keeps any more (the next commit records it)."""
    base = root / FILES
    if not base.exists():
        return
    kept = {inside for node in (iter_nodes(root) if nodes is None else nodes) for inside in attached(node)}
    for path in sorted(base.rglob("*"), reverse=True):
        inside = path.relative_to(root).as_posix()
        if path.is_file() and inside not in kept:
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def listing(root: Path, node: Node) -> list[tuple[str, str, Path]]:
    """(name, size, where it is on disk) for each file the item keeps."""
    rows = []
    for inside in attached(node):
        path = root / inside
        size = size_text(path.stat().st_size) if path.exists() else "missing"
        rows.append((name(inside), size, path))
    return rows
