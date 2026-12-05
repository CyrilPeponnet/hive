"""Nodes: markdown files with YAML frontmatter in a git repository.

A node has a title, a one-line description, subjects, labels and typed links.
What it is to a reader (a note, a link, a to-do, a subject) is the notebook's
business (`hive.notebook.kind`), worked out from its fields.

- A node's **address** is its path in the repository without the extension:
  `trip/dates`. Folders carry no meaning here: every markdown file with
  frontmatter is a node, wherever it sits. The notebook files an item in its
  subject's folder; a person may arrange files however they like.
- Its **handle**, the short id people and agents use (`[1dc6]`), is stored in
  the file when Hive creates it, so it stays the same when the file moves.
  A node with none (one written by hand, say) gets one derived from its address.
- A link may carry `seen`: the commit at which the linking node was last
  reviewed against its target. That pin is what `hive.deps` checks.
- `superseded_by` says a node was **replaced**: the old one stays, readable
  and in history, but is no longer current (`replacements`).
- Its `tags` are its subjects; those starting `@` are labels instead:
  `@pinned` (loaded in full by `hive context`), `@done`, and any of a
  person's own (`@urgent`).
- Every change is a commit (`commit`), except inside a `batch`, which makes
  all of its changes one commit, or none if any of them fails.
"""

import hashlib
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX
    fcntl = None  # type: ignore[assignment]

from hive.core import git, okf
from hive.core.frontmatter import load_node, parse_node, save_node
from hive.model.keywords import extract_keywords, folded
from hive.tracking import textlinks

DEPENDS_ON = "depends-on"
SOURCE = "source"
TRACKED = (DEPENDS_ON, SOURCE)  # pinned links: a change to the target flags the item
SUPERSEDES = "supersedes"
PART_OF = "part-of"
# Labels Hive acts on; any other `@word` is a person's own
PINNED, DONE = "pinned", "done"

# Folders Hive keeps for itself. A subject can never be called this: subjects
# are cleaned to start with a letter or a digit.
SUBJECTS = "_subjects"  # one node per subject
PROJECTS = "_projects"  # one node per project directory
FILES = "_files"  # files kept with items

_ADDRESS = re.compile(r"^(?!_files(/|$))[a-z0-9_][a-z0-9._-]*(/[a-z0-9_][a-z0-9._-]*)*(/README)?$")
_SKIP_DIRS = {FILES}


class HiveError(Exception):
    """Something the caller asked for cannot be done; the message says why."""


def hive_root(explicit: str | Path | None = None) -> Path:
    """Where the hive lives: explicit path, then $HIVE_HOME, then ~/.hive."""
    return Path(explicit or os.environ.get("HIVE_HOME") or Path.home() / ".hive").expanduser()


def _is_index(path: Path) -> bool:
    """True for Hive's own `index.md` (it carries `okf_version`)."""
    if not path.is_file():
        return False
    try:
        metadata, _ = load_node(path)
    except Exception:  # noqa: BLE001 - an index.md that is not ours
        return False
    return "okf_version" in metadata


def hive_inside(root: Path) -> Path | None:
    """A hive in a folder of `root` when `root` itself is not one: a repository that keeps its notebook in `notebook/`."""
    if _is_index(root / okf.INDEX) or not root.is_dir():
        return None
    return next((child for child in sorted(root.iterdir()) if child.is_dir() and _is_index(child / okf.INDEX)), None)


def is_hive(root: Path) -> bool:
    """True when `root` is a hive: a repository of its own, or a folder of a larger one with Hive's `index.md`.

    Not a repository that only holds a hive in one of its folders: read from there, every item's
    links (written from the hive's own root) would point at nothing.
    """
    if git.is_repo(root):
        return hive_inside(root) is None
    index = root / okf.INDEX
    if not index.is_file() or git.toplevel(root) is None:
        return False
    try:
        metadata, _ = load_node(index)
    except Exception:  # noqa: BLE001 - an index.md that is not ours
        return False
    return "okf_version" in metadata


def require_hive(root: Path) -> Path:
    """Return `root`, or fail with what to do about it."""
    if not is_hive(root):
        inside = hive_inside(root)
        if inside is not None:
            raise HiveError(f"{root} is not a hive: the hive in it is {inside} — set HIVE_HOME={inside} (or --hive {inside})")
        raise HiveError(f"no hive at {root} — run `hive init`, or set HIVE_HOME")
    return root


_ABOUT = """A notebook shared by people and their agents, kept by [Hive](https://github.com/CyrilPeponnet/hive) as an
[Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format) bundle.

- Each folder is a subject; each Markdown file in it is an item: a note, a link or a to-do.
- `_subjects/` holds one file per subject, `_projects/` one per project, `_files/` the files
  kept with items.
- Every change is a commit saying who made it and why: `git log` is the history of why.

Read it with `hive list`, or open it in the browser with `hive serve`."""


def init_hive(root: Path, in_repo: bool = False) -> None:
    """Create the hive with its bundle-root `index.md` (OKF §8.1): a repository of its own, or,
    with `in_repo`, a folder of the repository it is in, next to whatever else that holds."""
    if in_repo:
        made = not root.exists()
        root.mkdir(parents=True, exist_ok=True)
        top = git.toplevel(root)
        problem = (
            f"{root} is not inside a git repository: create the hive without --in-repo" if top is None
            else f"{root} is the top of its repository: a hive there is the whole repository"
            if root.resolve() == top.resolve()
            else f"a hive already exists at {root}" if is_hive(root)
            else f"{root} is not empty: give the hive a folder of its own" if any(root.iterdir())
            else ""
        )
        if problem:
            if made:
                root.rmdir()
            raise HiveError(problem)
    else:
        if is_hive(root):
            raise HiveError(f"a hive already exists at {root}")
        root.mkdir(parents=True, exist_ok=True)
        git.init(root)
    write_index(root, [])
    commit(root, format_commit("init", "new hive", trigger="operator"))


def write_index(root: Path, subjects: list[tuple[str, str]]) -> None:
    """The bundle-root `index.md`: `okf_version`, the hive's name, and its subjects (OKF §8).

    Its frontmatter is kept as it is (§8.1): only `okf_version`, `title` and
    `description` are filled in when missing. The body lists each subject with
    its one line, linked to the subject's item.

    Args:
        root: The hive.
        subjects: (name, one line) for each subject.
    """
    path = root / okf.INDEX
    meta, _ = parse_node(path.read_text()) if path.exists() else ({}, "")
    meta = dict(meta)
    meta.setdefault("okf_version", okf.OKF_VERSION)
    meta.setdefault("title", root.resolve().name)
    meta.setdefault("description", "A notebook shared by people and their agents.")
    lines = [f"# {meta['title']}", "", _ABOUT, ""]
    if subjects:
        lines += ["## Subjects", ""]
        lines += [f"- [{name}](/{SUBJECTS}/{name}.md)" + (f" — {line}" if line else "") for name, line in subjects]
    save_node(path, meta, "\n".join(lines).rstrip() + "\n")


def valid_address(address: str) -> bool:
    """True for a lowercase relative path: `trip/dates`, `house/heating/survey`."""
    return bool(_ADDRESS.match(address))


def now() -> str:
    """The time to stamp on a change, RFC 3339 in UTC: $HIVE_NOW when set (imports, examples), else now."""
    given = os.environ.get("HIVE_NOW")
    return okf.instant(given) if given else okf.timestamp()


def who(trigger: str = "") -> str:
    """Who is acting, as an OKF actor: the trigger given, else $HIVE_TRIGGER, else the agent whose
    shell this is (`okf.environment_agent`), else the person here.

    An agent using the CLI is recorded as itself, not as the person: what it writes stays
    "not reviewed by a person" until one does.
    """
    return okf.actor(trigger or os.environ.get("HIVE_TRIGGER") or okf.environment_agent() or "operator")


@dataclass
class Link:
    """A typed link to another node.

    Core rel vocabulary (open): related, part-of, uses, caused-by, contradicts,
    depends-on. `depends-on` is the edge along which a change makes the linking
    node need review; `part-of` is where it sits. (`evidence` and `supersedes`
    are not links: they are written as a source and as `superseded_by`.)

    A `depends-on` link also says when it was last reviewed: `seen` is the
    version of the target it was reviewed against, and `reviewed`, `by` and
    `evidence` say when, by whom, and on what grounds. Reviewed means someone
    looked at that version — not that the dependent is still true.
    """

    to: str
    rel: str = "related"
    seen: str = ""  # the target's version (commit) it was last reviewed against
    reviewed: str = ""  # when
    by: str = ""  # who
    evidence: str = ""  # what they checked
    seen_path: str = ""  # where the target was at that version, when it has moved since
    via: str = ""  # "text": written in the item's text as a Markdown link (`hive.textlinks`), not in its frontmatter

    @classmethod
    def parse(cls, raw: Any) -> "Link":
        """Parse a frontmatter link: dict {to, rel, seen} or bare string (related)."""
        if isinstance(raw, Link):
            return raw
        if isinstance(raw, dict):
            return cls(
                to=str(raw.get("to", "")),
                rel=str(raw.get("rel", "related")),
                seen=str(raw.get("seen", "") or ""),
                reviewed=str(raw.get("reviewed", "") or ""),
                by=str(raw.get("by", "") or ""),
                evidence=str(raw.get("evidence", "") or ""),
                seen_path=str(raw.get("seen-path", "") or ""),
                via=str(raw.get("via", "") or ""),
            )
        return cls(to=str(raw))

    def to_dict(self) -> dict[str, str]:
        data = {"to": self.to, "rel": self.rel}
        for key in ("seen", "reviewed", "by", "evidence"):
            if getattr(self, key):
                data[key] = getattr(self, key)
        if self.seen_path:
            data["seen-path"] = self.seen_path
        if self.via:
            data["via"] = self.via
        return data

    def mark_reviewed(self, version: str, trigger: str = "", evidence: str = "") -> None:
        """Record a review against `version`: when, by whom, and on what grounds."""
        self.seen = version
        self.seen_path = ""  # reviewed where it is now
        self.reviewed = now()
        self.by = who(trigger)
        self.evidence = evidence


@dataclass
class Node:
    """One piece of knowledge."""

    address: str
    title: str
    content: str
    description: str = ""  # One-line summary; required — it is what the map shows
    pinned: bool = False  # @pinned: loaded in full by `hive context`
    links: list[Link] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    described: bool = True  # False → description was derived, not authored
    tags: set[str] = field(default_factory=set)  # its subjects; what `scope` selects on
    labels: set[str] = field(default_factory=set)  # its own `@` labels, without the `@` (`urgent`)
    original: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)  # OKF mappings as read

    def __post_init__(self) -> None:
        self.links = [Link.parse(link) for link in self.links]
        self.tags = {clean for clean in map(clean_tag, self.tags) if clean}
        self.labels = {clean for clean in map(clean_tag, self.labels) if clean}
        if not self.description:
            # A fallback so no node is invisible on the map; flagged so the
            # health report can ask for a real one.
            stripped = self.content.strip()
            first_line = stripped.splitlines()[0] if stripped else ""
            self.description = (first_line or self.title)[:120]
            self.described = False

    @classmethod
    def from_text(cls, address: str, text: str) -> "Node":
        metadata, content = parse_node(text)
        return cls._build(address, metadata, content)

    @classmethod
    def from_file(cls, root: Path, path: Path) -> "Node":
        metadata, content = _parsed(path)
        return cls._build(path.relative_to(root).with_suffix("").as_posix(), metadata, content)

    @classmethod
    def _build(cls, address: str, metadata: dict[str, Any], content: str) -> "Node":
        fields = okf.read(metadata, here=address, body=content)
        links = fields["links"]
        subjects = {clean for clean in map(clean_tag, fields["tags"]) if clean}
        is_subject = okf.KINDS.get(str(fields["metadata"].get("type") or "").lower()) == "subject"
        if not is_subject and not any(link["rel"] == PART_OF for link in links):
            # Not written down, since its tags say it: an item sits under its subjects
            links += [{"to": f"{SUBJECTS}/{name}", "rel": PART_OF} for name in sorted(subjects)]
        # Links in the text are read with the text, so a hand edit counts at once; one also
        # in the frontmatter (a pinned dependency) is that one. Not written back: the text has it.
        held = {(link["to"], link["rel"]) for link in links}
        links += [{"to": to, "rel": rel, "via": textlinks.TEXT}
                  for to, rel in textlinks.links_in(content, address) if (to, rel) not in held]
        return cls(
            address=address,
            title=fields["title"] or address.rsplit("/", 1)[-1],
            content=content,
            description=fields["description"],
            pinned=fields["pinned"],
            links=links,
            metadata=fields["metadata"],
            tags=subjects,
            labels=set(fields["labels"]),
            original=fields["original"],
        )

    @property
    def kind(self) -> str:
        """What it is: note, todo, link, subject or project — as its `type` says, else from its fields."""
        written = okf.KINDS.get(str(self.metadata.get("type") or "").lower())
        if written:
            return written
        if self.metadata.get("subject"):
            return "subject"
        if self.address.startswith(PROJECTS + "/"):
            return "project"
        if self.metadata.get("url"):
            return "link"
        return "todo" if self.metadata.get("status") in ("open", "done") else "note"

    def frontmatter(self) -> dict[str, Any]:
        """The item's OKF frontmatter (`hive.okf`)."""
        return okf.write(self, self.kind)

    def link_to(self, target: str, rel: str) -> Link | None:
        return next((link for link in self.links if link.to == target and link.rel == rel), None)


# Parsed files, keyed on what `stat` says about them. YAML parsing is the cost
# of every map, search and status (LRD measured it at two thirds of a search),
# and most files do not change between two reads. Keying on mtime and size
# rather than on git HEAD keeps this right when a human edits a file by hand.
_PARSE_CACHE: dict[Path, tuple[int, int, dict[str, Any], str]] = {}


def _parsed(path: Path) -> tuple[dict[str, Any], str]:
    stat = path.stat()
    hit = _PARSE_CACHE.get(path)
    if hit and hit[0] == stat.st_mtime_ns and hit[1] == stat.st_size:
        return hit[2], hit[3]
    metadata, content = load_node(path)
    if len(_PARSE_CACHE) > 10_000:
        _PARSE_CACHE.clear()
    _PARSE_CACHE[path] = (stat.st_mtime_ns, stat.st_size, metadata, content)
    return metadata, content


def link_resolver(nodes: list["Node"]) -> Callable[[str], str | None]:
    """A function turning a link target into the address it means.

    Links are normally full addresses. Older nodes link by bare name
    ('redis-cache'), which resolves when exactly one node has that name.
    """
    addresses = {node.address for node in nodes}
    bare: dict[str, str | None] = {}
    for node in nodes:
        name = node.address.rsplit("/", 1)[-1]
        bare[name] = None if name in bare else node.address

    def resolve_link(target: str) -> str | None:
        if target in addresses:
            return target
        return bare.get(target.rsplit("/", 1)[-1]) if "/" not in target else None

    return resolve_link


def clean_tag(raw: object) -> str:
    """A tag as stored: lowercase, no leading '#', dashes for anything odd."""
    return re.sub(r"[^a-z0-9._-]+", "-", str(raw).lower().lstrip("#")).strip("-")


def scope(
    nodes: list[Node], tags: set[str], also: Callable[[Node], bool] | None = None
) -> tuple[set[str], set[str], set[str]]:
    """The sub-graph a set of tags selects, and whatever `also` picks (`@project`, `@urgent`).

    - **core**: every node carrying one of the tags, or that `also` picks.
    - **linked**: everything the core links to, and what those link to in
      turn — the knowledge it relies on and the parents it is part of. Kept
      whether or not tagged, because they connect the tagged nodes together.
    - **dependents**: everything that depends on a core node, directly or
      through other dependents — what has to follow when the scope changes.

    A dependent's *other* links are not followed: a project that relies on
    one tagged node does not bring the rest of what it relies on with it.

    Returns:
        (core, linked, dependents) as disjoint sets of addresses.
    """
    by_address = {node.address: node for node in nodes}
    resolve_link = link_resolver(nodes)
    core = {node.address for node in nodes if node.tags & tags or (also is not None and also(node))}

    linked: set[str] = set()
    queue = list(core)
    while queue:
        for link in by_address[queue.pop()].links:
            target = resolve_link(link.to)
            if target and target not in core and target not in linked:
                linked.add(target)
                queue.append(target)

    reverse: dict[str, list[str]] = {}
    for node in nodes:
        for link in node.links:
            if link.rel in TRACKED:
                reverse.setdefault(link.to, []).append(node.address)
    dependents: set[str] = set()
    queue = list(core)
    while queue:
        for address in reverse.get(queue.pop(), []):
            if address not in core and address not in dependents:
                dependents.add(address)
                queue.append(address)
    return core, linked - dependents, dependents


def replacements(nodes: list[Node]) -> dict[str, str]:
    """Every replaced node, and what replaces it now: the end of the `superseded_by` chain (OKF §5.4).

    A note that replaces another is itself replaced when a later one
    supersedes it; what is current is the last one. A replacement that is
    no longer there does not count: its item is current again.
    """
    present = {node.address for node in nodes}
    direct: dict[str, str] = {}
    for node in nodes:
        by = str(node.metadata.get("superseded_by") or "")
        if by and by != node.address and by in present:
            direct[node.address] = by
    current: dict[str, str] = {}
    for old in direct:
        at, seen = direct[old], {old}
        while at in direct and at not in seen:  # a cycle stops where it closes
            seen.add(at)
            at = direct[at]
        current[old] = at
    return current


def node_path(root: Path, address: str) -> Path:
    return root / f"{address}.md"


def _markdown(root: Path) -> list[Path]:
    """Every Markdown file of the bundle that could be an item (OKF §3): not hidden, not reserved."""
    paths: list[Path] = []
    for here, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(here) == root and d in _SKIP_DIRS)]
        paths += [
            Path(here) / name for name in names
            if name.endswith(".md") and not name.startswith(".") and name not in (okf.INDEX, okf.LOG)
        ]
    return sorted(paths)


def not_items(root: Path) -> list[str]:
    """Markdown files that are not items: no frontmatter, or no `type` (OKF §3.2). Worth a warning."""
    out = []
    for path in _markdown(root):
        try:
            metadata, _ = _parsed(path)
        except Exception:  # noqa: BLE001 - unreadable is not an item either
            metadata = {}
        if not str(metadata.get("type") or "").strip():
            out.append(path.relative_to(root).as_posix())
    return out


def _scan_nodes(root: Path) -> list[Node]:
    """Every node, in address order: a full walk and parse of the files.

    A node is an OKF concept (§3.2): a Markdown file whose frontmatter has a
    `type`. Hidden files and folders (`.git`), the folder of kept files and the
    reserved `index.md` and `log.md` are not looked at; a Markdown file with no
    `type` (a README, a file from before) is not a node. This is the slow path:
    it is what `iter_nodes` falls back to when the index cannot be used, and what
    the index is built from.
    """
    nodes: list[Node] = []
    for path in _markdown(root):
        try:
            metadata, _ = _parsed(path)
            if not str(metadata.get("type") or "").strip():
                continue
            nodes.append(Node.from_file(root, path))
        except Exception:  # noqa: BLE001 - one unreadable file must not hide the rest
            continue
    nodes.sort(key=lambda node: node.address)
    return nodes


def iter_nodes(root: Path) -> list[Node]:
    """Every node, in address order, wherever it sits.

    Reads from the cache index when it can (`hive.index`): a read then re-parses
    only the files that changed since the last read, instead of the whole tree on
    every cold process. The index is disposable — when it is missing, stale,
    corrupt, or the cache is not writable, this falls back to scanning the files.
    """
    try:
        from hive.core import index

        return index.read_nodes(root)
    except Exception:  # noqa: BLE001 - the index is a cache, never a reason a read fails
        nodes = _scan_nodes(root)
        _heal_index(root)
        return nodes


def _heal_index(root: Path) -> None:
    """After a read fell back to the files: drop the index it cannot use and rebuild it.

    Best-effort, and quiet — a read that just now got its answer from the files must
    not fail, slow down, or print because the cache is in a place it cannot reach.
    """
    try:
        from hive.core import index

        target = index.path(root)
        for side in (target, Path(str(target) + "-wal"), Path(str(target) + "-shm")):
            if side.exists():
                side.unlink()
        index.rebuild(root)
    except Exception:  # noqa: BLE001 - nothing to do if the cache is not writable
        pass


def resolve(root: Path, ref: str) -> str | None:
    """Turn what someone typed into an address.

    Accepts a full address, or a bare name when exactly one node has it.
    """
    ref = ref.strip().removesuffix(".md")
    if node_path(root, ref).exists() and valid_address(ref):
        return ref
    matches = [n.address for n in iter_nodes(root) if n.address.rsplit("/", 1)[-1] == ref]
    return matches[0] if len(matches) == 1 else None


def load(root: Path, address: str) -> Node | None:
    path = node_path(root, address)
    return Node.from_file(root, path) if path.exists() else None


def handles(nodes: list[Node]) -> dict[str, str]:
    """A short handle for every node: address → 4 hex characters (longer on a clash).

    The handle stored in the file when there is one, so it survives a move;
    otherwise derived from the address, the same every time. It is what
    agent-facing text shows instead of the address: a handle costs two tokens
    where an address costs fifteen.
    """
    found = {node.address: str(node.metadata["handle"]) for node in nodes if node.metadata.get("handle")}
    taken = set(found.values())
    pending = [node.address for node in nodes if node.address not in found]
    for size in (4, 6, 8, 40):
        by_handle: dict[str, list[str]] = {}
        for address in pending:
            by_handle.setdefault(hashlib.sha1(address.encode()).hexdigest()[:size], []).append(address)  # noqa: S324
        pending = []
        for handle, addresses in by_handle.items():
            if (len(addresses) == 1 and handle not in taken) or size == 40:
                found[addresses[0]] = handle
            else:
                pending += addresses
        if not pending:
            break
    return found


def new_handle(root: Path, address: str) -> str:
    """The handle to store in a node Hive is creating at `address`: the derived one, unless taken."""
    taken = set(handles(iter_nodes(root)).values())
    digest = hashlib.sha1(address.encode()).hexdigest()  # noqa: S324
    return next(digest[:size] for size in (4, 6, 8, 40) if digest[:size] not in taken or size == 40)


_HANDLE = re.compile(r"^\[?#?([0-9a-f]{4,8})\]?$")


def find(root: Path, ref: str, pool: list[Node] | None = None) -> Node:
    """A node by address, by name, or by a few words of it.

    Words are looked for in the title and address first (what lists show),
    then anywhere in the node. Exactly one node must match.

    Args:
        root: The hive.
        ref: An address, a unique bare name, `#subject` for a subject's own
            item, or words to look for.
        pool: The nodes the words may match (default: all of them).
    """
    if ref.strip().startswith("#"):  # a subject's own item: its summary
        name = clean_tag(ref.strip())
        subject = load(root, f"{SUBJECTS}/{name}")
        if subject is None:
            raise HiveError(f"no subject {name!r}: nothing is filed under it")
        return subject
    address = resolve(root, ref)
    node = load(root, address) if address else None
    if node is not None:
        return node
    everything = iter_nodes(root)
    short = _HANDLE.match(ref.strip().lower())
    if short:
        by_handle = {handle: address for address, handle in handles(everything).items()}
        if short.group(1) in by_handle:
            return load(root, by_handle[short.group(1)])  # type: ignore[return-value]
    if pool is None:
        pool = everything
    words = ref.lower().split()

    def text(n: Node) -> str:
        url = n.metadata.get("url", "")
        return f"{n.address} {n.title} {n.description} {url} {n.content}".lower()

    for haystack in (lambda n: f"{n.address} {n.title}".lower(), text):
        matches = [n for n in pool if words and all(w in haystack(n) for w in words)]
        if len(matches) == 1:
            return matches[0]
        if matches:
            listed = "; ".join(f"{n.title} [{n.address}]" for n in matches[:5])
            raise HiveError(f"{ref!r} matches {len(matches)} items — be more specific: {listed}")
    near = sorted(pool, key=lambda n: -sum(w in text(n) for w in words))[:3]
    hint = "; ".join(f"{n.title} [{n.address}]" for n in near if any(w in text(n) for w in words))
    raise HiveError(f"nothing matches {ref!r}" + (f" — closest: {hint}" if hint else ""))


def exact_item(root: Path, ref: str) -> str | None:
    """The address `ref` names exactly, as an address with its folder or as an [id]; None otherwise.

    Not a bare name nor words: those may be part of a phrase.
    """
    ref = ref.strip().removesuffix(".md")
    if "/" in ref and valid_address(ref) and node_path(root, ref).exists():
        return ref
    short = _HANDLE.match(ref.lower())
    if short is None:
        return None
    return {handle: address for address, handle in handles(iter_nodes(root)).items()}.get(short.group(1))


def must_load(root: Path, ref: str) -> Node:
    """Load by address, unique bare name, or a few words — or fail saying what was close."""
    return find(root, ref)


_writer_lock = threading.RLock()
_writer_depth = 0


@contextmanager
def writer(root: Path, timeout: float = 30.0) -> Iterator[None]:
    """Serialize a write across threads and processes.

    Several sessions share one hive — agents, a daemon, a person at a
    terminal — and concurrent `git commit` fails on `index.lock`.

    The lock file lives in the system temp directory, named after the hive's
    path: the working tree stays clean, and it works where `.git` is a file
    (a worktree) or absent (a directory that is not a repository yet).

    After `timeout` seconds the write proceeds unlocked rather than hanging:
    a wedged holder must not stop everyone else for good.
    """
    global _writer_depth
    with _writer_lock:
        handle = None
        if _writer_depth == 0 and fcntl is not None:
            digest = hashlib.sha1(str(root.resolve()).encode()).hexdigest()[:16]  # noqa: S324
            # Held open deliberately: the lock lives until the `finally` below
            handle = (Path(tempfile.gettempdir()) / f"hive-{digest}.lock").open("w")  # noqa: SIM115
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        handle.close()
                        handle = None
                        break
                    time.sleep(0.05)
        _writer_depth += 1
        try:
            yield
        finally:
            _writer_depth -= 1
            if handle is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)
                handle.close()


def _shorten(text: str, limit: int) -> str:
    """`text` in at most `limit` characters, cut between words and marked with '…'."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut[limit // 2 :]:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,.:;—-") + "…"


def format_commit(
    commit_type: str, summary: str, trigger: str = "", evidence: str = "", details: list[str] | None = None
) -> str:
    """Commit message: the log is the record of why.

    `Trigger:` (what caused the change) and `Evidence:` (why we believe it)
    are always present, so `git log --grep` over them is an index. Which
    items changed is the commit's own list of files.

    Args:
        commit_type: note, save, todo, done, edit, move, drop, depend, confirm, batch, ...
        summary: One line; truncated to 50 characters.
        trigger: Who or what caused this, written as an OKF actor (`human:you`,
            `claude-code/2.1`; see `okf.actor`). Defaults to $HIVE_TRIGGER, then the person here.
        evidence: Why we believe it; truncated to 200 characters.
        details: Lines listed before the trailers: what a batch did, one change each.
    """
    return "\n".join([
        f"{commit_type}: {_shorten(summary, 50)}",
        "",
        *[f"- {line}" for line in details or []],
        *([""] if details else []),
        f"Trigger: {who(trigger)}",
        f"Evidence: {(evidence or 'none')[:200]}",
    ])


def settle(root: Path) -> None:
    """Commit anything a human left uncommitted, so HEAD equals the tree.

    Pins are commits; a pin taken over a dirty tree would point at content
    that is not what the reader saw. Inside a batch the tree is the batch's
    own work, settled when it started: nothing to do.
    """
    if not in_batch(root) and git.dirty(root):
        commit(root, format_commit("edit", "uncommitted changes", trigger="operator"))


# Batches in progress, by hive: the first line of every change made inside one
_batches: dict[Path, "Changes"] = {}

#: What a dependency recorded inside a batch is pinned to until the batch has a commit of its own
PENDING = "batch"


class Changes(list[str]):
    """The first line of each change a batch made, and how many dependencies it pinned to its commit."""

    pinned: int = 0


def pin_now(root: Path) -> str:
    """The version a dependency recorded now is pinned to: the commit at HEAD, or, inside a batch,
    the batch's own commit once it is made (`PENDING` until then)."""
    return PENDING if in_batch(root) else git.head(root)[:12]


def in_batch(root: Path) -> bool:
    """True while a `batch` is collecting this hive's changes."""
    return root.resolve() in _batches


def commit(root: Path, message: str) -> str:
    """Commit everything pending with `message`, or, inside a batch, add it to the batch.

    Returns:
        The commit hash; '' when nothing was committed (or the batch will commit it).
    """
    if in_batch(root):
        _batches[root.resolve()].append(message.splitlines()[0])
        return ""
    return git.commit(message, cwd=root)


@contextmanager
def batch(
    root: Path, summary: str, trigger: str = "", evidence: str = "", kind: str = "batch"
) -> Iterator[list[str]]:
    """Make every change inside one commit, or none of them if anything fails.

    Folding several notes and rewriting a subject's summary is one change to
    whoever reads the history; so is a session tidying a subject. The commit
    says what the batch was for and lists each change it made. If anything
    inside raises, the tree goes back to what it was before the batch, and
    the error goes on.

    A batch inside a batch is part of the outer one. A dependency recorded
    inside a batch relies on what the batch leaves, so it is pinned to the
    batch's commit: a pin cannot name the commit it is part of, so a second
    commit, right after, writes that commit into each one (`pinned` says how
    many). Should that step fail, they read as not reviewed until confirmed.

    Yields:
        The first line of each change, as it is made.
    """
    key = root.resolve()
    if key in _batches:
        yield _batches[key]
        return
    with writer(root):
        settle(root)
        done = Changes()
        _batches[key] = done
        try:
            yield done
        except BaseException:
            _batches.pop(key, None)
            git.discard(root)
            raise
        _batches.pop(key, None)
        if done or git.dirty(root):
            details = done if kind == "batch" or len(done) > 1 else None
            made = git.commit(format_commit(kind, summary, trigger, evidence, details=details), cwd=root)
            if made:
                done.pinned = _pin_to_batch(root, made[:12], summary, trigger)


def _pin_to_batch(root: Path, made: str, summary: str, trigger: str) -> int:
    """Pin the dependencies a batch recorded to the batch's commit, in one more commit; how many."""
    waiting = [n.address for n in iter_nodes(root) if any(link.seen == PENDING for link in n.links)]
    pairs: list[str] = []
    for address in waiting:
        node = load(root, address)
        if node is None:
            continue
        for link in node.links:
            if link.seen == PENDING:
                link.seen = made
                pairs.append(f"{node.title} relies on {link.to}")
        save(root, node)
    if pairs:
        git.commit(format_commit("pin", f"what relies on what, as of {summary}", trigger, details=pairs), cwd=root)
    return len(pairs)


def save(root: Path, node: Node, message: str | None = None) -> str:
    """Write a node and, given a message, commit it.

    The commit takes everything pending in the tree with it, so a file a
    person or an agent edited directly is recorded by the next write.
    Without a message the file is written and left for a later commit.

    Returns:
        The commit hash, or '' when nothing was committed.
    """
    with writer(root):
        _text_links(root, node)
        path = node_path(root, node.address)
        save_node(path, node.frontmatter(), node.content.rstrip() + "\n")
        # Two writes of the same size inside one timestamp tick would look unchanged
        _PARSE_CACHE.pop(path, None)
        return commit(root, message) if message else ""


def _text_links(root: Path, node: Node) -> None:
    """Before a write: rewrite the text's `[[ref]]` short links into Markdown links, take the links
    the text now has, and pin each `depends-on` among them to the version of its target now, as
    `hive link --type depends-on` does. A text link to nothing stays as written; `hive review` lists it as a dead link."""
    if "[[" in node.content or "[[" in node.title or "[[" in node.description:
        nodes = iter_nodes(root)
        titles = {n.address: n.title for n in nodes}
        by_handle = {handle: address for address, handle in handles(nodes).items()}
        bare: dict[str, str | None] = {}
        for address in titles:
            name = address.rsplit("/", 1)[-1]
            bare[name] = None if name in bare else address

        def resolve_short(ref: str) -> tuple[str, str] | None:
            key = ref.strip().lstrip("#").removesuffix(".md").strip("[]").lower()
            address = key if key in titles else by_handle.get(key) or bare.get(key)
            return (address, titles[address]) if address else None

        node.content, _ = textlinks.expand(node.content, node.address, resolve_short)
        node.title = textlinks.plain(node.title, resolve_short)
        node.description = textlinks.plain(node.description, resolve_short)
    # The links as the text now says: drop those it no longer has, add those it now has
    written = textlinks.links_in(node.content, node.address)
    kept = [link for link in node.links if link.via != textlinks.TEXT or (link.to, link.rel) in written]
    held = {(link.to, link.rel) for link in kept}
    kept += [Link(to=to, rel=rel, via=textlinks.TEXT) for to, rel in written if (to, rel) not in held]
    node.links = kept
    head = ""
    for link in node.links:
        if link.rel != DEPENDS_ON or link.seen or link.via != textlinks.TEXT or not node_path(root, link.to).exists():
            continue
        head = head or pin_now(root)  # inside a batch: the batch's own commit, once it is made
        if head:
            link.mark_reviewed(head, evidence="linked in its text")


def search(
    root: Path, query: str, limit: int = 20, keep: Callable[[Node], bool] | None = None
) -> list[tuple[Node, float]]:
    """Nodes ranked by the share of the query's terms they contain.

    Args:
        root: The hive.
        query: Free text.
        limit: Maximum results.
        keep: Only the nodes it says yes to (default: all).
    """
    terms = folded(extract_keywords(query))
    if not terms:
        return []
    results: list[tuple[Node, float]] = []
    for node in iter_nodes(root):
        if keep is not None and not keep(node):
            continue
        text = f"{node.address} {node.title} {node.description} {node.content}"
        have = folded(extract_keywords(text, max_keywords=100_000))
        score = len(terms & have) / len(terms)
        if score > 0:
            results.append((node, score))
    results.sort(key=lambda pair: (-pair[1], pair[0].address))
    return results[:limit]
