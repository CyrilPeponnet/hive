"""A disposable index of the hive, in the cache, that keeps reads from parsing the tree.

The markdown files and git are the source of truth. The index is a rebuildable
cache: if it is missing, stale, or corrupt, a read scans the files and rebuilds
it, and every command falls back to that scan if the index cannot be used.
Nothing about what a hive *is* changes — it is still an Open Knowledge Format
bundle in a git repository, and any OKF reader is unaffected.

What it is for: `store.iter_nodes` used to walk every file and parse its
frontmatter on each cold process, which is the cost of every `about`, `search`
and `status` (and it grows linearly — measured at about half a millisecond and
five kilobytes per item, so a million items is minutes, not seconds). The index
remembers each file's mtime and size and the node it parsed to, so a read
re-parses only the files that changed and reads the rest back from the database.
It also carries three views over the nodes — `node_subject` (which items sit
under a subject or carry a label), `edge` (the typed links, so what sits under
what and what relies on what is a query, not a scan), and `fts` (full-text
search) — so `search` and `impact` need not touch every item.

It lives in Hive's cache, one file per hive (`$HIVE_CACHE/index/<id>.sqlite`,
defaulting under `~/.cache/hive`), the same place usage is kept: building or
rebuilding it is never a commit, and a clone's cache is not the team's history.
"""

import contextlib
import hashlib
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from hive.core.store import Node, _markdown, _parsed, node_path

SCHEMA_VERSION = 1


def _digest(root: Path) -> str:
    return hashlib.sha1(str(root.resolve()).encode()).hexdigest()[:16]  # noqa: S324


def path(root: Path) -> Path:
    """Where this hive's index lives: the cache, one SQLite file per hive."""
    cache = Path(os.environ.get("HIVE_CACHE") or Path.home() / ".cache" / "hive")
    return cache / "index" / f"{_digest(root)}.sqlite"


def _create_tables(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS node(
            id INTEGER PRIMARY KEY, address TEXT UNIQUE NOT NULL,
            mtime INTEGER, size INTEGER, data TEXT);
        CREATE TABLE IF NOT EXISTS node_subject(subject TEXT NOT NULL, address TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_subject ON node_subject(subject, address);
        CREATE TABLE IF NOT EXISTS edge(src TEXT NOT NULL, dst TEXT NOT NULL, rel TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_edge_src ON edge(src);
        CREATE INDEX IF NOT EXISTS idx_edge_dst ON edge(dst);
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(title, description, body);
        """
    )


def connect(root: Path) -> sqlite3.Connection:
    """Open (creating) the index, in WAL mode so a read never blocks a write."""
    target = path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(target, timeout=10.0)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:  # fresh, or an old layout: rebuild it
        for table in ("node", "node_subject", "edge"):
            con.execute(f"DROP TABLE IF EXISTS {table}")
        with contextlib.suppress(sqlite3.OperationalError):  # not a fts5 table, when fresh
            con.execute("DROP TABLE IF EXISTS fts")
        _create_tables(con)
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    else:
        _create_tables(con)
    return con


# ── serializing a node to and from the database ──────────────────────────────


def _to_data(node: Node) -> str:
    """A node as the index stores it: enough to rebuild it without re-reading the file."""
    return json.dumps({
        "title": node.title, "content": node.content, "description": node.description,
        "pinned": node.pinned, "described": node.described,
        "links": [link.to_dict() for link in node.links],
        "metadata": node.metadata, "tags": sorted(node.tags), "labels": sorted(node.labels),
        "original": node.original,
    })


def _from_data(address: str, data: str) -> Node:
    d = json.loads(data)
    return Node(
        address=address, title=d["title"], content=d["content"], description=d["description"],
        pinned=d.get("pinned", False), links=d.get("links", []), metadata=d.get("metadata", {}),
        described=d.get("described", True), tags=set(d.get("tags", [])), labels=set(d.get("labels", [])),
        original=d.get("original", {}),
    )


def _upsert(con: sqlite3.Connection, node: Node, mtime: int, size: int) -> None:
    row = con.execute(
        "INSERT INTO node(address, mtime, size, data) VALUES(?,?,?,?) "
        "ON CONFLICT(address) DO UPDATE SET mtime=excluded.mtime, size=excluded.size, data=excluded.data "
        "RETURNING id",
        (node.address, mtime, size, _to_data(node)),
    ).fetchone()
    node_id = row[0]
    con.execute("DELETE FROM node_subject WHERE address=?", (node.address,))
    for subject in sorted(set(node.tags) | {"@" + label for label in node.labels}):
        con.execute("INSERT INTO node_subject(subject, address) VALUES(?,?)", (subject, node.address))
    con.execute("DELETE FROM edge WHERE src=?", (node.address,))
    for link in node.links:
        con.execute("INSERT INTO edge(src, dst, rel) VALUES(?,?,?)", (node.address, link.to, link.rel))
    con.execute("DELETE FROM fts WHERE rowid=?", (node_id,))
    con.execute("INSERT INTO fts(rowid, title, description, body) VALUES(?,?,?,?)",
                (node_id, node.title, node.description, node.content))


def _delete(con: sqlite3.Connection, address: str) -> None:
    row = con.execute("SELECT id FROM node WHERE address=?", (address,)).fetchone()
    if row is not None:
        con.execute("DELETE FROM fts WHERE rowid=?", (row[0],))
    con.execute("DELETE FROM node WHERE address=?", (address,))
    con.execute("DELETE FROM node_subject WHERE address=?", (address,))
    con.execute("DELETE FROM edge WHERE src=?", (address,))


# ── keeping it in sync with the files ────────────────────────────────────────


def _reconcile(con: sqlite3.Connection, root: Path) -> None:
    """Make the database agree with the files: parse what changed, drop what is gone.

    A file counts as changed when its mtime or size differs from what is stored —
    the same test `store._parsed` uses in-process, now carried across processes.
    """
    on_disk: dict[str, tuple[int, int, Path]] = {}
    for file in _markdown(root):
        st = file.stat()
        on_disk[file.relative_to(root).with_suffix("").as_posix()] = (st.st_mtime_ns, st.st_size, file)
    stored = {row[0]: (row[1], row[2]) for row in con.execute("SELECT address, mtime, size FROM node")}
    to_check = [a for a, (mtime, size, _file) in on_disk.items() if stored.get(a) != (mtime, size)]
    gone = [a for a in stored if a not in on_disk]
    with con:  # one transaction: a crash mid-way leaves the index as it was
        for address in gone:
            _delete(con, address)
        for address in to_check:
            mtime, size, file = on_disk[address]
            metadata, _content = _parsed(file)
            if not str(metadata.get("type") or "").strip():
                if address in stored:  # a node that lost its `type` is no longer one
                    _delete(con, address)
                continue
            _upsert(con, Node.from_file(root, file), mtime, size)


def sync(root: Path) -> None:
    """Reconcile the index with the files, without reading every node back."""
    con = connect(root)
    try:
        _reconcile(con, root)
    finally:
        con.close()


def rebuild(root: Path) -> int:
    """Throw the index away and build it from the files. Returns how many items it holds."""
    con = connect(root)
    try:
        with con:
            for table in ("node", "node_subject", "edge"):
                con.execute(f"DELETE FROM {table}")
            con.execute("DELETE FROM fts")
        _reconcile(con, root)
        return con.execute("SELECT count(*) FROM node").fetchone()[0]
    finally:
        con.close()


def read_nodes(root: Path) -> list[Node]:
    """Every node, in address order, from the index (reconciled against the files)."""
    con = connect(root)
    try:
        _reconcile(con, root)
        nodes = [_from_data(address, data) for address, data in con.execute("SELECT address, data FROM node")]
        nodes.sort(key=lambda node: node.address)
        return nodes
    finally:
        con.close()


def nodes(root: Path, addresses: list[str] | set[str]) -> list[Node]:
    """The named nodes, from the index (reconciled first), in address order."""
    con = connect(root)
    try:
        _reconcile(con, root)
        wanted = set(addresses)
        found = [
            _from_data(address, data)
            for address, data in con.execute("SELECT address, data FROM node")
            if address in wanted
        ]
        found.sort(key=lambda node: node.address)
        return found
    finally:
        con.close()


# ── the views over the nodes ─────────────────────────────────────────────────


def subject_addresses(root: Path, subject: str) -> list[str]:
    """The addresses filed under `subject` (or, for `@label`, carrying that label)."""
    con = connect(root)
    try:
        _reconcile(con, root)
        return [row[0] for row in con.execute(
            "SELECT address FROM node_subject WHERE subject=? ORDER BY address", (subject,))]
    finally:
        con.close()


def fts_addresses(root: Path, query: str, limit: int) -> list[str] | None:
    """Addresses whose title, description or body match `query`, best first.

    Returns None when the query cannot be run (nothing the caller can do about):
    the caller then scores the whole hive the slow way. Terms are OR-joined so the
    set is a superset the caller's own ranking can narrow.
    """
    terms = [t for t in query.split() if t]
    if not terms:
        return []
    match = " OR ".join('"' + t.replace('"', '') + '"' for t in terms)
    con = connect(root)
    try:
        _reconcile(con, root)
        rows = con.execute(
            "SELECT n.address FROM fts JOIN node n ON n.id = fts.rowid "
            "WHERE fts MATCH ? ORDER BY bm25(fts) LIMIT ?",
            (match, max(limit, 1)),
        ).fetchall()
        return [row[0] for row in rows]
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()


def fts_scored(root: Path, query: str, limit: int) -> list[tuple[str, float]]:
    """`(address, score)` for what matches `query`, most relevant first.

    The score is BM25, sign-flipped so **higher is better** and comparable across
    one call. Empty when nothing matches, or when the query cannot be run (the
    caller then falls back to keyword ranking) — the two are indistinguishable on
    purpose: a miss and an unavailable index both mean "no FTS signal".
    """
    terms = [t for t in query.split() if t]
    if not terms:
        return []
    match = " OR ".join('"' + t.replace('"', '') + '"' for t in terms)
    con = connect(root)
    try:
        _reconcile(con, root)
        rows = con.execute(
            "SELECT n.address, -bm25(fts) AS score FROM fts JOIN node n ON n.id = fts.rowid "
            "WHERE fts MATCH ? ORDER BY score DESC LIMIT ?",
            (match, max(limit, 1)),
        ).fetchall()
        return [(str(address), float(score)) for address, score in rows]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def edges(root: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The links, as forward and reverse adjacency: {node: [targets]}, {node: [sources]}."""
    con = connect(root)
    try:
        _reconcile(con, root)
        forward: dict[str, list[str]] = {}
        reverse: dict[str, list[str]] = {}
        for src, dst, _ in con.execute("SELECT src, dst, rel FROM edge"):
            forward.setdefault(src, []).append(dst)
            reverse.setdefault(dst, []).append(src)
        return forward, reverse
    finally:
        con.close()


@contextmanager
def cursor(root: Path) -> Iterator[sqlite3.Connection]:
    """A reconciled connection for a command that wants several views at once."""
    con = connect(root)
    try:
        _reconcile(con, root)
        yield con
    finally:
        con.close()


def count(root: Path) -> int:
    """How many items the index holds (after reconciling)."""
    con = connect(root)
    try:
        _reconcile(con, root)
        return con.execute("SELECT count(*) FROM node").fetchone()[0]
    finally:
        con.close()


def node_path_of(root: Path, address: str) -> Path:  # re-exported for callers
    return node_path(root, address)
