# Scaling the hive

The hive is a git repository of markdown files, and **every command re-reads and re-parses the
whole tree.** This document records what that costs, evaluates the two candidates for a persistent
index (SQLite and DuckDB), and describes the index we build on top of the files without changing
what the files are. The index is implemented (`hive/index.py`); this is the record of why it is
shaped the way it is.

## Where the cost is

`store.iter_nodes()` walks every `.md` file and parses its frontmatter; it is called from fifty-
eight places, and `Brief` (built for most read commands) then holds every node in memory. There is
no index and no cache that survives a process, so each `hive` invocation pays the full cost:

| items | one read (`about`/`todo`/`search`, since folded into `list`) | peak memory |
|---|---|---|
| 10,000 | ~1.8 s | ~50 MB |
| 30,000 | ~13 s | ~150 MB |
| 100,000 | ~50 s | ~520 MB |

The curve is linear — about **0.5 ms and 5.2 KB per item** — so it extrapolates to roughly
**8 minutes and 5 GB for a million items**. The comfortable ceiling is therefore tens of thousands
of items, which is the human/agent scale the tool is aimed at. Two things sit on top of the parse
cost and get worse on their own:

- **git is the substrate.** `commit` runs `git add -A` and the write path checks `git status
  --porcelain`; both are full-tree scans that degrade on repositories with more than ~100 k
  files. A single git repository with millions of files is slow even before Hive's Python.
- **transitive work.** `deps.impact` and the "basis needs review" check in `review` traverse the
  whole dependency graph (O(N+E)), which is worse on dense graphs.

One mitigant already exists: the **MCP server is a long-lived process**, so its in-process parse
cache *does* amortise across an agent's tool calls. The agent path scales far better than the CLI
path — but it is still O(N) in resident memory and O(N) `stat()` calls per call.

## The fix: a disposable index

Add an index that answers the questions the commands ask — *which items carry this tag*,
*which match these words*, *what sits under / depends on this* — without parsing the tree.
The markdown files and git stay the **source of truth**; the index is a **rebuildable cache**. If it
is missing, stale, or corrupt, the tool falls back to scanning the files and rebuilds it. Nothing
about what a hive *is* (an Open Knowledge Format bundle in a git repository) changes, and any tool
that reads OKF is unaffected.

The index turns a read from O(N parse) into an index query. Measured with a 200 k-item / 195 k-edge
synthetic hive, the queries a command needs are all sub-millisecond once the index exists:

| operation | time |
|---|---|
| subject filter (≈5 k rows) | < 10 ms |
| full-text search (top 100) | < 1 ms |
| transitive `impact` (depth 40) | < 5 ms |

A full rebuild of 200 k items takes ~1.5 s; in practice the index is updated **incrementally** from
the files that changed since the last commit, so a write touches a handful of rows.

## Choosing the engine: SQLite vs DuckDB

Both are embedded, single-file, and dependency-light enough to sit next to the repository. We
benchmarked them on the operations above.

| | SQLite 3.46 | DuckDB 2.0 |
|---|---|---|
| build 200 k items + edges + index | 1.6 s | 1.2 s |
| subject filter (5 k) | 0.01 s | 0.00 s |
| full-text search | built-in (FTS5) | extension (`INSTALL fts`) |
| transitive `impact` (depth 40) | 0.00 s | 0.01 s |
| in the Python standard library | **yes** (`sqlite3`) | no — large binary wheel |

At the query level the two are indistinguishable at this scale; DuckDB's vectorised engine only
pulls ahead on large *analytical* scans (aggregating millions of rows), which is not what these
commands do. The decision comes from the surroundings:

- **Dependencies.** SQLite is in the standard library — the index adds **zero** new dependencies.
  DuckDB ships as a tens-of-megabytes binary wheel. The project keeps the CLI to a single
  dependency on purpose (the MCP server is an *optional* extra); SQLite is the only choice that
  stays true to that.
- **Full-text search.** SQLite's FTS5 is built in, needs no download, and works offline. DuckDB's
  FTS is a separate extension that must be installed (network) — and in an offline environment the
  `full_text_search` function was simply not present. For a tool that runs in arbitrary machines,
  built-in FTS is the safer default.
- **Write pattern.** The index is updated a few rows at a time, many times a day, by short-lived
  CLI processes that mostly *read*. That is exactly SQLite's shape. DuckDB is optimised for bulk
  analytical loads and has more per-connection overhead for tiny writes.
- **Access model.** SQLite's single-file, file-locked model is the canonical fit for a local index
  shared by many short-lived readers.

**Recommendation: SQLite.** It is the right tool for a low-volume, read-heavy, single-file index
with offline full-text search and no new dependency. DuckDB becomes worth revisiting only if Hive
grows a genuinely analytical layer (reporting and aggregation over millions of rows) that SQLite
serves poorly.

## The index, concretely

A single SQLite file in Hive's cache (next to where usage is already kept, so looking at an item
never commits it): `$HIVE_CACHE/index/<hive>.sqlite`, one per hive, defaulting under
`~/.cache/hive`.

```
node(id INTEGER PRIMARY KEY, address TEXT UNIQUE, mtime INT, size INT, data TEXT)
node_subject(subject TEXT, address TEXT)   -- one row per (item, subject-or-@label); indexed
edge(src TEXT, dst TEXT, rel TEXT)         -- typed links and depends-on; indexed both ends
fts(FTS5(title, description, body))        -- full-text; rowid = node.id
```

`data` is the whole node as JSON (title, content, description, links, subjects, labels, metadata,
and the OKF `original`), so a node is read back without touching its file. `mtime`/`size` per node
is what makes the index cheap to keep fresh.

**Keeping it in sync.** After a write, `iter_nodes` is replaced by: read the index, and for the
files whose `mtime`/`size` differs from what is recorded, re-parse *just those* and upsert them;
drop rows for files that are gone. A command that only reads therefore never parses an unchanged
file. Because the files are the truth, the sync is a one-way *reconciliation*, and a full rebuild
(`hive reindex`, or automatically when the file is missing, the schema version mismatches, or the
database fails to open) is always available and idempotent.

**What each command becomes.** The transparent change is in `store.iter_nodes`, the function every
read goes through: it now reads from the index, re-parsing only the files whose `mtime`/`size`
changed, and falls back to a full scan (rebuilding the index) if the index cannot be used. So
`list`, `review`, the browser page, and completion all stop re-parsing unchanged
files with no change to their behaviour. `read`, `edit`, `tag`, `done` were already point lookups
by address. Word search (`list <words>`) keeps its exact keyword ranking over the (now cached) node set, and `impact`
keeps its graph traversal — the `fts` and `edge` tables are maintained in the index so that the
progressive, graph-aware retrieval described in *Hive as a context manager* can use them without a
re-scan, rather than rewiring those two commands and risking a change to their results.

**What the index does not fix, and the next steps.**
- The **git substrate** is the remaining wall at true millions: `git add -A` and `git status` over
  a million files are slow regardless of the index. The write path should `git add <changed paths>`
  and scope `review` to touched paths. Beyond a certain size, a single repository of a million
  small files is simply a poor fit for git and would need sharding — a separate, larger decision.
- **Transitive reachability** is still a graph traversal. It is cheap at human scale; if dense
  million-edge graphs become common, materialise a reachability table updated on write.

## Status

Implemented. `hive/index.py` holds the schema and the reconciliation; `store.iter_nodes` reads from
it with a scan fallback that also repairs a corrupt index; `hive reindex` rebuilds it by hand. The
index is built on the first read of a hive and kept fresh by the `mtime`/`size` reconciliation on
every read — a write needs no special handling, because the next read sees the changed file.

Measured on a 100 k-item hive (the parse was ~20 s on every cold read):

| read | time |
|---|---|
| first read (builds the index) | ~30 s, once |
| every later read, nothing changed | **~2.4 s** |
| read after one item was edited | **~2.1 s** (only that file re-parsed) |

The warm read is sub-linear in the tree, because it is an `os.walk` + `stat` + a read back from the
database — not a frontmatter parse — so it keeps improving in relative terms as the hive grows
(extrapolating to ~25 s at a million items, against the ~8 minutes the scan would take). The
one-time build is slower than a single scan because it parses *and* writes the database; it is paid
once per hive, not per read. The git-substrate and dense-graph limits above still stand, and scoping
the write path to `git add <changed paths>` is the next step for the largest hives.
