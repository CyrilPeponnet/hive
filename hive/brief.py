"""Text for agents: everything needed, nothing twice.

What an agent reads costs context, so this is written to be short. An item is
named by a handle — `[a3f2]`, four characters derived from its address — which
every tool and command accepts in place of the address. Lines are cut at a
sensible length and the full text is one `read` away. Sections are capped, and
say how much was left out.

The MCP server and the CLI (when its output is not a terminal) both answer
from here, so an agent gets the same words whichever way it asks.
"""

from pathlib import Path

from hive import deps, files, notebook, okf, remote
from hive import review as reviewing
from hive.store import Node, clean_tag, handles, iter_nodes, load, must_load, replacements, search

LINE = 160  # characters of an item's text shown in a list
CAPS = {"todo": 50, "links": 25, "notes": 25, "done": 15}
TITLES = {"todo": "To do", "links": "Links", "notes": "Notes", "done": "Done"}
SUMMARY_AFTER = 8  # items in a subject past which its page asks for a summary
LEGEND = "[id] works wherever an item is asked for · indented = sits under the line above · (agent) = written by an agent"


def _cut(text: str, limit: int = LINE) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class Brief:
    """The hive's nodes and handles, read once for one answer."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.nodes = iter_nodes(root)
        self.by_address = {node.address: node for node in self.nodes}
        self.handle = handles(self.nodes)
        self.replaced = replacements(self.nodes)  # old address → what replaces it now
        self._review: reviewing.Review | None = None

    @property
    def review(self) -> "reviewing.Review":
        """What needs review and what has no source, read the first time it is asked for."""
        if self._review is None:
            self._review = reviewing.review(self.root, self.nodes)
        return self._review

    def flags(self, address: str) -> str:
        """What a reader should know before trusting an item, as a short suffix."""
        out = ""
        if address in self.review.needs:
            out += " (needs review)"
        elif address in self.review.upstream:
            out += " (basis needs review)"
        if address in self.review.unsourced:
            out += " (no source)"
        if address in self.replaced:
            out += f" (replaced by {self.ref(self.replaced[address])})"
        return out

    def ref(self, address: str) -> str:
        return f"[{self.handle[address]}]" if address in self.handle else address

    def name(self, address: str) -> str:
        """An item as another line mentions it: its title and handle."""
        node = self.by_address.get(address)
        if node is None:
            return remote.parse(address)[0].label() if remote.is_external(address) else address
        return f"{_cut(node.title, 60)} {self.ref(address)}"

    def line(self, node: Node, page: "notebook.Page | None" = None, subjects: bool = False) -> str:
        """One item in a list; with `subjects`, the subjects it is filed under."""
        where = notebook.section(node)
        mark = {"todo": "[ ]", "done": "[x]", "links": "link:"}.get(where, "-")
        text = node.title if where in ("todo", "done", "links") else node.description
        out = f"{mark} {_cut(text)}"
        if notebook.is_link(node):
            out += f" <{node.metadata['url']}>"
            if page is not None:
                count = len(page.under.get(node.address, []))
                out += " UNREAD" if page.unread(node) else f" ({count} under it)" if count else " (read)"
        if node.metadata.get("result"):
            out += f" → {_cut(str(node.metadata['result']))}"
        count = len(files.attached(node))
        if count:
            out += f" ({count} file{'s' if count > 1 else ''})"
        if notebook.by_agent(node):
            out += " (agent)"
        count = len(notebook.sources(node))
        if count > 1:
            out += f" ({count} sources)"
        if subjects and node.tags:
            out += " #" + " #".join(sorted(node.tags))
        if node.labels:
            out += " @" + " @".join(sorted(node.labels))
        return f"{out}{self.flags(node.address)} {self.ref(node.address)}"


# ── about ────────────────────────────────────────────────────────────────────


def subjects_text(root: Path) -> str:
    found = notebook.subjects(root)
    if not found:
        return "Nothing is filed yet. Start with hive_note, hive_save or hive_todo."
    rows = []
    for name, c in found.items():
        labels = (("todo", "to do", "to do"), ("unread", "unread", "unread"),
                  ("notes", "note", "notes"), ("done", "done", "done"))
        parts = [f"{c[key]} {one if c[key] == 1 else many}" for key, one, many in labels if c[key]]
        node = load(root, notebook.subject_address(name))
        said = notebook.summary(node).splitlines()[0] if node is not None and notebook.summary(node) else ""
        rows.append(f"- {name}: {', '.join(parts) or 'empty'}" + (f" — {_cut(said, 100)}" if said else ""))
    state = reviewing.review(root)
    extra = []
    if state.needs:
        extra.append(f"{len(state.needs)} need{'s' if len(state.needs) == 1 else ''} review")
    if state.unsourced:
        extra.append(f"{len(state.unsourced)} with no source")
    footer = [f"Also: {', '.join(extra)} (hive_status lists them)."] if extra else []
    return "\n".join(["Subjects:", *rows, *footer])


def about_text(root: Path, subject: str | None = None) -> str:
    """A subject as a map, the list of subjects, or, for `@todo`, `@urgent`…, every current item it picks."""
    if not subject or notebook.kind_named(subject) == "subject":
        return subjects_text(root)
    pick = notebook.picked(subject)
    brief = Brief(root)
    page = notebook.about(root, subject)
    if not page:
        if pick:
            return notebook.none_picked(subject)
        known = ", ".join(notebook.subjects(root)) or "none yet"
        return f"Nothing is filed under '{clean_tag(subject)}'. Subjects: {known}."
    lines = [f"# {page.subject}", *([] if pick else _summary_lines(brief, page))]

    def emit(node: Node, depth: int, seen: frozenset[str]) -> None:
        lines.append("  " * depth + brief.line(node, page, subjects=bool(pick)))
        if node.address in seen or (depth and page.listed_at_top(node)):
            return
        for child in page.under.get(node.address, []):
            if page.listed_at_top(child):
                continue  # an open to-do or link has its own top-level entry; not nested twice
            emit(child, depth + 1, seen | {node.address})

    for key, nodes in page.sections.items():
        if not nodes:
            continue
        cap = CAPS[key]
        lines.append(f"{TITLES[key]} ({len(nodes)})")
        for node in nodes[:cap]:
            emit(node, 0, frozenset())
        if len(nodes) > cap:
            lines.append(f"  … {len(nodes) - cap} more; hive_search finds them")
    lines.append(LEGEND)
    return "\n".join(lines)


def _summary_lines(brief: Brief, page: "notebook.Page") -> list[str]:
    """Where things stand in the subject, as someone last wrote it; or, for a big one, that nobody has."""
    node = brief.by_address.get(notebook.subject_address(page.subject))
    text = notebook.summary(node) if node is not None else ""
    if node is not None and text:
        stamp = str(node.metadata.get("created") or "")[:10]
        by = okf.shown(str(node.metadata.get("by") or ""))
        head = "Summary" + (f" ({stamp}" + (f", {by}" if by else "") + ")" if stamp else "") + ":"
        later = notebook.since_summary(node, brief.nodes)
        tail = [f"({later} item{'s' if later > 1 else ''} added or done since; "
                f"rewrite it with hive_edit item=#{page.subject})"] if later else []
        return [head, *text.splitlines(), *tail]
    filed = sum(
        1 for n in brief.nodes if page.subject in n.tags and not notebook.is_subject(n) and n.address not in brief.replaced
    )
    if filed >= SUMMARY_AFTER:
        return [f"No summary yet: say where things stand with hive_edit item=#{page.subject} content=<summary>"]
    return []


def todo_text(root: Path, subject: str | None = None) -> str:
    """What is open and what is unread."""
    brief = Brief(root)
    found = notebook.todos(root, subject)
    unread = notebook.unread_links(root, subject)
    if not found and not unread:
        return "Nothing to do" + (f" about {subject}." if subject else ".")
    lines = []
    for node in found:
        lines.append(f"[ ] {_cut(node.title)} #{' #'.join(sorted(node.tags))} {brief.ref(node.address)}")
    for node in unread:
        lines.append(f"unread: {_cut(node.title, 80)} <{node.metadata['url']}> {brief.ref(node.address)}")
    return "\n".join(lines)


# ── read, search ─────────────────────────────────────────────────────────────


def read_text(root: Path, ref: str) -> str:
    """One item in full, with only the facts that are not already in its text."""
    brief = Brief(root)
    node = must_load(root, ref)
    meta = node.metadata
    body = node.content.strip()
    # A note's title is its first line: say it once, in the body
    titled = not body.startswith(node.title.rstrip("…"))
    head = [f"{node.title} {brief.ref(node.address)}" if titled else brief.ref(node.address)]
    facts = [f"#{tag}" for tag in sorted(node.tags)]
    facts += ["@pinned"] * node.pinned + [f"@{label}" for label in sorted(node.labels)]
    if meta.get("by"):
        facts.append(f"by {okf.shown(str(meta['by']))} {str(meta.get('created', ''))[:10]}".rstrip())
    for event in meta.get("verified") or []:
        facts.append(f"reviewed by {okf.shown(str(event.get('by', '')))} {str(event.get('at', ''))[:10]}".rstrip())
    if facts:
        head.append(" · ".join(facts))
    if meta.get("url"):
        head.append(f"url: {meta['url']}")
    if meta.get("evidence"):
        head.append(f"evidence: {meta['evidence']}")
        later = [c for c in meta.get("corroborated") or [] if isinstance(c, dict) and c.get("evidence")]
        if later:
            head.append("also: " + "; ".join(
                f"{c['evidence']} ({okf.shown(str(c.get('by', '')))} {str(c.get('at', ''))[:10]})".replace(" ()", "").rstrip()
                for c in later
            ))
    elif node.address in brief.review.unsourced:
        head.append(f"source: none recorded ({brief.review.unsourced[node.address]})")
    kept = files.listing(root, node)
    if kept:
        head.append("files: " + "; ".join(f"{name} ({size}) {where}" for name, size, where in kept))
    if meta.get("status"):
        head.append(f"status: {meta['status']}" + (f" → {meta['result']}" if meta.get("result") else ""))
    if node.description and not node.content.strip().startswith(node.description.rstrip("…")):
        head.append(f"summary: {node.description}")
    if node.address in brief.replaced:
        head.append(f"replaced by: {brief.name(brief.replaced[node.address])}: this is history, read that one")

    states = {dep.target: dep for dep in brief.review.for_item(node.address)}
    parents = [p for p in notebook.parents_of(node) if not notebook.is_subject_address(p)]
    if parents:
        head.append("under: " + ", ".join(brief.name(p) for p in parents))
    others = [link for link in node.links if link.rel != notebook.PARENT]
    if others:
        parts = []
        for link in others:
            dep = states.get(link.to) if link.rel == deps.DEPENDS_ON else None
            note = f" ({_standing(brief, dep)})" if dep else ""
            parts.append(f"{link.rel} → {brief.name(link.to)}{note}")
        head.append("links: " + "; ".join(parts))
    below = notebook.children_by_parent(brief.nodes).get(node.address, [])
    if below:
        head.append(f"under it ({len(below)}): " + "; ".join(brief.name(c.address) for c in below[:10])
                    + (" …" if len(below) > 10 else ""))
    relying = deps.dependents(root, node.address)
    if relying:
        parts = []
        for other in relying:
            dep = next((d for d in brief.review.for_item(other.address) if d.target == node.address), None)
            behind = dep is not None and dep.state != deps.FRESH
            parts.append(brief.name(other.address) + (" (needs review against this version)" if behind else ""))
        further = [address for address, depth in deps.impact(root, node.address) if depth > 1]
        if further:
            parts.append("and through them: " + "; ".join(brief.name(address) for address in further))
        head.append("relied on by: " + "; ".join(parts))
    return "\n".join(head) + "\n\n" + body


def search_text(root: Path, query: str, limit: int = 15) -> str:
    brief = Brief(root)
    found = search(root, query, limit)
    if not found:
        return f"Nothing matches '{query}'."
    lines = []
    for node, _ in found:
        text = node.title if notebook.section(node) in ("todo", "done", "links") else node.description
        tags = " #".join(sorted(node.tags)) or "-"
        lines.append(f"- {_cut(text, 120)} #{tags}{brief.flags(node.address)} {brief.ref(node.address)}")
    return "\n".join(lines)


# ── what relies on what ──────────────────────────────────────────────────────


def _standing(brief: Brief, dep: deps.Dependency) -> str:
    """Where one dependency stands, in words: what changed, and who reviewed it when."""
    state = brief.review.state(dep)
    if state == deps.FRESH:
        return f"unchanged since {reviewing.reviewed_by(dep)}"
    if state == deps.STALE:
        return f"changed since {reviewing.reviewed_by(dep)}"
    if state == deps.UPSTREAM:
        return "unchanged, but it needs review itself"
    if state == deps.REPLACED:
        return f"replaced by {brief.name(dep.replaced_by)} since {reviewing.reviewed_by(dep)}"
    return deps.LABEL[state]


def status_text(root: Path, for_node: str | None = None, diff: bool = True) -> tuple[str, bool]:
    """What needs review, with the difference; then what Hive could not check.

    Returns:
        (text, ok) — ok is False when anything needs review.
    """
    brief = Brief(root)
    state = brief.review
    if for_node:
        target = must_load(root, for_node).address
        scope = {target} | state.basis(target)
        found = [dep for dep in state.found if dep.dependent in scope]
    else:
        scope, found = None, state.found
    lines = []
    attention = [dep for dep in found if dep.state != deps.FRESH]
    for dep in attention:
        lines.append(f"{brief.name(dep.dependent)} relies on {brief.name(dep.target)}: {_standing(brief, dep)}")
        if dep.state == deps.UNREACHABLE and dep.diff:
            lines.append(f"  {dep.diff}")
        elif diff and dep.diff:
            changed = [
                f"  {line}" for line in dep.diff.splitlines()
                if line[:1] in "+-" and not line.startswith(("+++", "---"))
            ]
            lines += changed[:30] + (["  …"] if len(changed) > 30 else [])
    resting = sorted({dep.dependent for dep in found if state.state(dep) == deps.UPSTREAM} - state.needs)
    if resting:
        lines.append("Resting on those: " + "; ".join(brief.name(a) for a in resting))

    gaps = {a: why for a, why in state.unsourced.items() if scope is None or a in scope}
    if gaps:
        lines.append("No source (cannot be checked): "
                     + "; ".join(f"{brief.name(a)}, {why}" for a, why in sorted(gaps.items())))

    if attention:
        needing = sorted({dep.dependent for dep in attention})
        one = len(needing) == 1
        lines.append(
            f"{len(needing)} need{'s' if one else ''} review: something {'it relies' if one else 'they rely'} "
            f"on changed since {'it was' if one else 'they were'} reviewed. Review "
            f"{'it' if one else 'each'}, bring it in line, then hive_confirm with evidence of what you checked."
            + (" Confirming moves a dependency on a replaced item onto what replaced it."
               if any(dep.state == deps.REPLACED for dep in attention) else "")
        )
    elif found:
        lines.append(("The one recorded dependency is unchanged since it was reviewed " if len(found) == 1 else
                      f"None of the {len(found)} recorded dependencies changed since they were reviewed ")
                     + "(only recorded dependencies are checked).")
    else:
        lines.append("No dependencies recorded" + (" for this" if for_node else "")
                     + ", so nothing here can be checked.")
    return "\n".join(lines), not attention
