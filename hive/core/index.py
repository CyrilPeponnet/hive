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
what and what is based on what is a query, not a scan), and `fts` (full-text
search, `search`) — so `search` and `impact` need not touch every item. Within
one command (`reading`), the hive is reconciled and read once.

It lives in Hive's cache, one file per hive (`$HIVE_CACHE/index/<id>.sqlite`,
defaulting under `~/.cache/hive`), where caches are kept: building or
rebuilding it is never a commit, and a clone's cache is not the team's history.
"""

import contextlib
import functools
import hashlib
import json
import math
import os
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hive.core.store import Node, _parsed, locked, markdown_files, node_path
from hive.model.keywords import STOPWORDS

SCHEMA_VERSION = 3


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
            mtime INTEGER, size INTEGER, data TEXT,
            kind TEXT NOT NULL DEFAULT '', handle TEXT NOT NULL DEFAULT '', replaced_by TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS node_subject(subject TEXT NOT NULL, address TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_subject ON node_subject(subject, address);
        CREATE TABLE IF NOT EXISTS edge(src TEXT NOT NULL, dst TEXT NOT NULL, rel TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_edge_src ON edge(src);
        CREATE INDEX IF NOT EXISTS idx_edge_dst ON edge(dst);
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
            title, description, body, names, tags, tokenize='porter unicode61');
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
        "metadata": node.metadata, "labels": sorted(node.labels),
        "original": node.original,
    })


def _from_data(address: str, data: str) -> Node:
    d = json.loads(data)
    return Node(
        address=address, title=d["title"], content=d["content"], description=d["description"],
        pinned=d.get("pinned", False), links=d.get("links", []), metadata=d.get("metadata", {}),
        described=d.get("described", True), labels=set(d.get("labels", [])) | set(d.get("tags", [])),
        original=d.get("original", {}),
    )


def _handle(node: Node) -> str:
    """Its handle: the one stored in the file, else the one derived from its address (`store.handles`)."""
    return str(node.metadata.get("handle") or hashlib.sha1(node.address.encode()).hexdigest()[:4])  # noqa: S324


def _upsert(con: sqlite3.Connection, node: Node, mtime: int, size: int) -> None:
    handle = _handle(node)
    row = con.execute(
        "INSERT INTO node(address, mtime, size, data, kind, handle, replaced_by) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(address) DO UPDATE SET mtime=excluded.mtime, size=excluded.size, data=excluded.data, "
        "kind=excluded.kind, handle=excluded.handle, replaced_by=excluded.replaced_by RETURNING id",
        (node.address, mtime, size, _to_data(node), node.kind, handle,
         str(node.metadata.get("superseded_by") or "")),
    ).fetchone()
    node_id = row[0]
    con.execute("DELETE FROM node_subject WHERE address=?", (node.address,))
    for subject in sorted("@" + label for label in node.labels):
        con.execute("INSERT INTO node_subject(subject, address) VALUES(?,?)", (subject, node.address))
    con.execute("DELETE FROM edge WHERE src=?", (node.address,))
    for link in node.links:
        con.execute("INSERT INTO edge(src, dst, rel) VALUES(?,?,?)", (node.address, link.to, link.rel))
    con.execute("DELETE FROM fts WHERE rowid=?", (node_id,))
    said = [str(node.metadata.get(key) or "") for key in ("resource", "url", "evidence")]
    said += [str(c.get("evidence") or "") for c in node.metadata.get("corroborated") or [] if isinstance(c, dict)]
    names = " ".join([node.address, handle, *filter(None, said)])
    con.execute("INSERT INTO fts(rowid, title, description, body, names, tags) VALUES(?,?,?,?,?,?)",
                (node_id, node.title, node.description, node.content, names, " ".join(sorted(node.labels))))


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
    on_disk: dict[str, tuple[int, int, str]] = {}
    for file, address in markdown_files(root):
        st = os.stat(file)  # noqa: PTH116 - a Path per file is most of the cost of a large hive
        on_disk[address] = (st.st_mtime_ns, st.st_size, file)

    def changes() -> tuple[set[str], list[str], list[str]]:
        stored = {row[0]: (row[1], row[2]) for row in con.execute("SELECT address, mtime, size FROM node")}
        return (set(stored), [a for a, (mtime, size, _file) in on_disk.items() if stored.get(a) != (mtime, size)],
                [a for a in stored if a not in on_disk])

    if not any(changes()[1:]):
        return
    # One process at a time brings it up to date: the others wait for it, then find little or nothing left to do,
    # instead of each parsing the same files and waiting on the database to write them
    with path(root).with_suffix(".lock").open("w") as handle:
        locked(handle, timeout=300)
        stored, to_check, gone = changes()
        with con:  # one transaction: a crash mid-way leaves the index as it was
            for address in gone:
                _delete(con, address)
            for address in to_check:
                mtime, size, name = on_disk[address]
                file = Path(name)
                metadata, _content = _parsed(file)
                if not str(metadata.get("type") or "").strip():
                    if address in stored:  # a node that lost its `type` is no longer one
                        _delete(con, address)
                    continue
                _upsert(con, Node.from_file(root, file), mtime, size)


def sync(root: Path) -> None:
    """Reconcile the index with the files, without reading every node back."""
    with cursor(root):
        pass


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


@dataclass
class _Held:
    """What `reading` keeps for one command: its reconciled connection, and the nodes once read."""

    con: sqlite3.Connection
    nodes: list[Node] | None = None


_held: ContextVar[dict[Path, "_Held"] | None] = ContextVar("hive_index_held", default=None)


@contextmanager
def reading(root: Path) -> Iterator[None]:
    """One read-only command: the hive reconciled once and its nodes read once, for every read inside.

    Nothing inside may write to the hive: what it reads is the hive as it was when it began.
    """
    key = root.resolve()
    outer = _held.get() or {}
    if key in outer:
        yield
        return
    con = None
    try:
        con = connect(root)
        _reconcile(con, root)
    except Exception:  # noqa: BLE001 - the cache cannot be used: each read falls back on its own
        if con is not None:
            con.close()
        con = None
    if con is None:
        yield
        return
    token = _held.set({**outer, key: _Held(con)})
    try:
        yield
    finally:
        _held.reset(token)
        con.close()


def reads[T](fn: Callable[..., T]) -> Callable[..., T]:
    """A read-only command on the hive its first argument names: the hive reconciled and read once for all of it."""
    @functools.wraps(fn)
    def once(root: Path, *args: Any, **kwargs: Any) -> T:
        with reading(root):
            return fn(root, *args, **kwargs)
    return once


@contextmanager
def cursor(root: Path) -> Iterator[sqlite3.Connection]:
    """A reconciled connection: the one `reading` holds, else a new one, reconciled first."""
    held = (_held.get() or {}).get(root.resolve())
    if held is not None:
        yield held.con
        return
    con = connect(root)
    try:
        _reconcile(con, root)
        yield con
    finally:
        con.close()


def read_nodes(root: Path) -> list[Node]:
    """Every node, in address order, from the index (reconciled against the files)."""
    held = (_held.get() or {}).get(root.resolve())
    if held is not None and held.nodes is not None:
        return list(held.nodes)
    with cursor(root) as con:
        nodes = [_from_data(address, data) for address, data in con.execute("SELECT address, data FROM node")]
    nodes.sort(key=lambda node: node.address)
    if held is not None:
        held.nodes = nodes
    return list(nodes)


def nodes(con: sqlite3.Connection, addresses: list[str]) -> dict[str, Node]:
    """The named nodes, read from the index alone: not the rest."""
    found: dict[str, Node] = {}
    for at in range(0, len(addresses), 500):
        chunk = addresses[at:at + 500]
        rows = con.execute(f"SELECT address, data FROM node WHERE address IN ({','.join('?' * len(chunk))})", chunk)
        found.update((address, _from_data(address, data)) for address, data in rows)
    return found


# ── the views over the nodes ─────────────────────────────────────────────────


def subject_addresses(root: Path, subject: str) -> list[str]:
    """The addresses filed under `subject` (or, for `@label`, carrying that label)."""
    with cursor(root) as con:
        return [row[0] for row in con.execute(
            "SELECT address FROM node_subject WHERE subject=? ORDER BY address", (subject,))]


_TERM = re.compile(r"[^\s\"'`()\[\]{}<>,;!?*^]+")
#: How much a match counts in each column: title, description, body, names (address, id, URL, sources), tags
WEIGHTS = (10.0, 3.0, 1.0, 6.0, 4.0)
_CURRENT = "NOT EXISTS (SELECT 1 FROM node r WHERE r.address = n.replaced_by AND r.address != n.address)"


def terms(query: str, most: int = 12) -> list[str]:
    """What a free-text query searches for: its words but the common ones, and names as typed (`llama.cpp`,
    `Q4_K_M`, `api-ingress`), each matched as a phrase so its parts stay together; its first `most`."""
    found: list[str] = []
    for raw in _TERM.findall(query.lower()):
        term = raw.strip(".:-/@#+")
        if not re.search(r"\w", term) or (term.isalpha() and (len(term) < 3 or term in STOPWORDS)):
            continue
        if term not in found:
            found.append(term)
    return found[:most]


def _phrase(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _rarity(con: sqlite3.Connection, words: list[str]) -> dict[str, float]:
    """How much each word tells the notes apart: near 0 for one most of them have (`hive` in a hive about Hive)."""
    count = con.execute("SELECT count(*) FROM node").fetchone()[0]
    found = {w: con.execute("SELECT count(*) FROM fts WHERE fts MATCH ?", (_phrase(w),)).fetchone()[0] for w in words}
    return {w: math.log(1 + (count - n + 0.5) / (n + 0.5)) for w, n in found.items()}


def rarity(root: Path, words: list[str]) -> dict[str, float]:
    """How much each word tells this hive's notes apart; nothing when the index cannot be read."""
    try:
        with cursor(root) as con:
            return _rarity(con, words) if words else {}
    except sqlite3.Error:
        return {}


def _names_it(query: str, telling: list[str], handle: str, title: str) -> float:
    """What a query gains a note it names inside longer words: its id (`what did [7db0] decide`), its whole title,
    or one of its telling words where a title says what it is about: at its start, or as the label it ends with
    (`… (D58)`)."""
    said = query.lower()
    title = title.lower().strip(" .?!…")
    if f"[{handle}]" in said or (re.search(r"\d", handle) and re.search(rf"(?<!\w){re.escape(handle)}(?!\w)", said)):
        return 2.0
    if " " in title and title in said:
        return 1.0
    first = re.match(r"[\w.-]+", title)
    return 0.75 if any((first and first.group(0) == word) or title.endswith(f"({word})") for word in telling) else 0.0


def search(con: sqlite3.Connection, query: str, limit: int, least: float = 0.0) -> list[tuple[str, float]]:
    """`(address, score)` of the current items about `query`, best first; a replaced one is history, not here.

    BM25 over the words, a title counting most; then, among those, one that has more of the query's words, each
    counting by how rare it is, the whole of it as written, or is named by it (its id, address or title) comes
    first. `least`: the share of the query, by rarity, an item must have: below it, it only shares common words.
    """
    words = terms(query)
    if not words:
        return []
    weights = ", ".join(map(str, WEIGHTS))
    rows = con.execute(
        f"SELECT n.id, n.address, n.handle, fts.title, -bm25(fts, {weights}) AS rank "
        f"FROM fts JOIN node n ON n.id = fts.rowid WHERE fts MATCH ? AND {_CURRENT} ORDER BY rank DESC LIMIT ?",
        (" OR ".join(map(_phrase, words)), max(limit * 5, 50)),
    ).fetchall()
    if not rows:
        return []
    ids = [row[0] for row in rows]
    among = f"rowid IN ({','.join('?' * len(ids))})"

    def matching(match: str) -> set[int]:
        return {r[0] for r in con.execute(f"SELECT rowid FROM fts WHERE fts MATCH ? AND {among}", (match, *ids))}

    rarity = _rarity(con, words)
    total = sum(rarity.values()) or 1.0
    rare = 0.6 * max(rarity.values())  # a word that tells notes apart, or a name like D58, however often it is cited
    telling = [w for w in words if rarity[w] >= rare or re.fullmatch(r"[a-z]+-?\d+", w)]
    has = {word: matching(_phrase(word)) for word in words}
    whole = matching(_phrase(" ".join(words))) if len(words) > 1 else set()
    typed = query.strip().strip("[]").lower()
    top = max(row[4] for row in rows) or 1.0
    scored = []
    for node_id, address, handle, title, rank in rows:
        share = sum(rarity[word] for word in words if node_id in has[word]) / total
        exact = typed in (handle, address, address.rsplit("/", 1)[-1], title.lower())
        named = 2.0 if exact else _names_it(query, telling, handle, title)
        if share >= least or named >= 1:
            scored.append((address, rank / top + share + 0.5 * (node_id in whole) + named))
    scored.sort(key=lambda pair: (-pair[1], pair[0]))
    return scored[:limit]


def containing(root: Path, text: str) -> list[str] | None:
    """The items whose stored data has `text` in it, to look at closely (a quick filter, never a whole answer);
    None when the index cannot be read."""
    try:
        with cursor(root) as con:
            return [row[0] for row in con.execute("SELECT address FROM node WHERE instr(data, ?) ORDER BY address", (text,))]
    except sqlite3.Error:
        return None


def alike(root: Path, text: str, most: int = 64) -> set[str] | None:
    """The current items that share the most telling words with `text`: the only ones worth comparing it with whole
    when it is added, however large the hive. None when the index cannot be read: then every item is."""
    words = terms(text, 48)
    try:
        with cursor(root) as con:
            return {row[0] for row in con.execute(
                f"SELECT n.address FROM fts JOIN node n ON n.id = fts.rowid WHERE fts MATCH ? AND {_CURRENT} "
                "ORDER BY bm25(fts) LIMIT ?", (" OR ".join(map(_phrase, words)), most))} if words else set()
    except sqlite3.Error:
        return None


def fts_addresses(root: Path, query: str, limit: int) -> list[str] | None:
    """Addresses of the current items about `query`, best first; None when the index cannot be searched."""
    try:
        with cursor(root) as con:
            return [address for address, _ in search(con, query, limit)]
    except sqlite3.Error:
        return None


def fts_scored(root: Path, query: str, limit: int) -> list[tuple[str, float]]:
    """`search`, higher is better; empty when nothing matches or the index cannot be searched (the caller then
    ranks by keywords): a miss and an unavailable index both mean "no FTS signal"."""
    try:
        with cursor(root) as con:
            return search(con, query, limit)
    except sqlite3.Error:
        return []


def edges(root: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The links, as forward and reverse adjacency: {node: [targets]}, {node: [sources]}."""
    with cursor(root) as con:
        forward: dict[str, list[str]] = {}
        reverse: dict[str, list[str]] = {}
        for src, dst, _ in con.execute("SELECT src, dst, rel FROM edge"):
            forward.setdefault(src, []).append(dst)
            reverse.setdefault(dst, []).append(src)
        return forward, reverse


def count(root: Path) -> int:
    """How many items the index holds (after reconciling)."""
    with cursor(root) as con:
        return con.execute("SELECT count(*) FROM node").fetchone()[0]


def node_path_of(root: Path, address: str) -> Path:  # re-exported for callers
    return node_path(root, address)
