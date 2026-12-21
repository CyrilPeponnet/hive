"""The hive in a browser: one page, served live by `hive serve`, with its script, style and libraries (static/).

In the middle, two drawings of the same hive:

- **Map**: one item at a time. The item in the middle, its topic above, what it is based on and its sources
  to the left, what is based on it to the right, what a topic holds below. A click moves there.
- **Whole hive**: every topic a hub inside an area (a bubble set), its items around it. *Live* lays it
  out with forces (fcose), positions kept per hive; *Trees* draws a tree per top topic (dagre).

On the left the topics and tags (each shown or hidden in the drawing), on the right an inspector for
whatever is selected: an item, a topic, a list (what is to review, what is open), or home. Served, the
page writes as the person, through the verbs. What an item is gives its shape and colour; what is
wrong with it is a ring and a badge, with a word beside it, never colour alone.
"""

import html
import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from hive.core import git, hives, index, okf
from hive.core.store import (
    BASED_ON,
    CONTRADICTS,
    SOURCE,
    HiveError,
    Node,
    batch,
    describe,
    handles,
    hive_inside,
    init_hive,
    is_hive,
    iter_nodes,
    load,
    node_path,
    replacements,
)
from hive.model import items, links, topics, verbs, words
from hive.tracking import deps, evidence, remote
from hive.tracking.review import Review, review
from hive.views import context, home, recall, where
from hive.views import page as topic_page
from hive.views import review as listing
from hive.views.item import item_text
from hive.views.lines import WIDTH, Names, age

_ID = re.compile(r"\[([0-9a-f]{4,8})\]")
_TOPIC = re.compile(r"(?<![\w/.@-])([a-z0-9][a-z0-9._-]*(?:/[a-z0-9._-]+)*)/(?=[\s:)]|$)")
PERSON = "operator"  # every write from the page is the person's: at this machine, or signed in (human:NAME)
_MARK = {"!": "flag", "⏱": "old", "✓": "done", "✗": "out", "○": "open", "↗": "read"}


def _linked(text: str, known: set[str], base: str) -> str:
    def topic(found: re.Match[str]) -> str:
        path = found.group(1)
        full = path if path in known else f"{base}/{path}" if f"{base}/{path}" in known else ""
        return f'<a href="#/p/{full}">{path}/</a>' if full else found.group(0)

    escaped = _TOPIC.sub(topic, html.escape(text, quote=False))
    escaped = _ID.sub(r'<a class="id" href="#/i/\1">[\1]</a>', escaped)
    mark = escaped[:1]
    return f'<b class="{_MARK[mark]}">{mark}</b>{escaped[1:]}' if mark in _MARK and escaped[1:2] == " " else escaped


def to_html(text: str, known: set[str], base: str = "") -> str:
    rows: list[str] = []
    for n, raw in enumerate(text.splitlines()):
        label, rest = raw[:WIDTH].strip(), raw[WIDTH + 1:]
        if not raw.strip():
            rows.append('<div class="gap"></div>')
        elif n == 0 and not re.fullmatch(r"[A-Z][a-z]+(?: [a-z]+)?", raw.strip()):
            rows.append(f'<div class="head">{_linked(raw, known, base)}</div>')
        elif len(raw) > WIDTH and raw[WIDTH] == " " and (not label or label[0].isupper()) and rest.strip():
            rows.append(f'<div class="row"><span class="label">{html.escape(label)}</span>'
                        f"<span>{_linked(rest, known, base)}</span></div>")
        elif raw.startswith("  "):
            rows.append(f'<div class="row"><span class="label"></span><span>{_linked(raw.strip(), known, base)}</span></div>')
        elif re.fullmatch(r"[A-Z][a-z]+(?: [a-z]+)?", raw.strip()):
            rows.append(f"<h2>{html.escape(raw.strip())}</h2>")
        else:
            rows.append(f"<div>{_linked(raw, known, base)}</div>")
    return "\n".join(rows)


def view(root: Path, at: str) -> dict[str, str]:
    nodes = iter_nodes(root)
    known = set(topics.all_topics(nodes))
    kind, _, what = at.strip("/").partition("/")
    if kind == "p" and what:
        topic = topics.resolve(nodes, what).path
        return {"title": f"{topic}/", "topic": topic,
                "html": to_html(topic_page.build(root, topic, nodes=nodes).text(), known, topic)}
    if kind == "i" and what:
        node = links.find_item(nodes, what)
        base = topics.topic_of(node.address)
        return {"title": node.title, "topic": base, "html": to_html(item_text(root, node.address), known, base)}
    return {"title": "Home", "topic": "", "html": to_html(home.home(root), known)}


def _history_page(cwd: Path, limit: int, skip: int) -> list[tuple[str, str, str, str, list[str]]]:
    """Apply the browser's offset to visible changes, not to raw Git commits."""
    head = git.head(cwd)  # keep the raw offsets on one history during this request
    if not head or limit <= 0:
        return []
    size = 100
    offset = 0
    made = []
    while len(made) < limit:
        batch = git.recent(cwd, size, offset, ref=head)
        visible = [row for row in batch if not row[1].startswith("pin:")]
        made.extend(visible[skip:skip + limit - len(made)])
        skip = max(0, skip - len(visible))
        if len(batch) < size:
            break
        offset += len(batch)
    return made


def history(root: Path, topic: str, limit: int = 50, item: str = "", skip: int = 0, person: str = PERSON) -> list[dict[str, str]]:
    """The newest visible commits touching a topic after skipping `skip` visible changes, or one item
    (followed through moves); `person`'s are "You"."""
    if item:
        node = links.find_item(iter_nodes(root), _ref(item))
        path = node_path(root, node.address).relative_to(root).as_posix()
        out = git._run("log", f"-{limit}", "--format=%x1e%cI%x1f%s%x1f%(trailers:key=Trigger,valueonly,separator=%x2c)%x1f",
                       "--name-status", "--follow", "--", path, cwd=root, check=False).stdout
        made = []
        for record in out.split("\x1e")[1:]:
            stamp, subject, by, status = (record.split("\x1f") + ["", "", "", ""])[:4]
            if not subject.startswith("pin:"):
                made.append((stamp, subject, by.strip(), "", []))
            if status.strip().startswith("C"):  # written as a copy of another item: its history is not this one's
                break
    else:
        where = (root / topic).resolve() if topic else root
        if topic and (Path(topic).is_absolute() or not where.is_relative_to(root.resolve())):
            raise HiveError(f"no topic {topic} here")
        made = _history_page(where, limit, skip)
    me = okf.actor(person)
    base = f"{topic}/" if topic else ""
    now = _moved(root, git.head(root) if made else "")
    return [{"when": age(stamp), "at": stamp, "what": subject, "by": shown_by(by, me), "change": change, **said(subject),
             "items": [now.get(base + f, base + f).removesuffix(".md") for f in files if f.endswith(".md")]}
            for stamp, subject, by, change, files in made]


SHOWN = 8  # a change's notes shown with what changed in them; the rest are counted


def change(root: Path, commit: str) -> dict[str, Any]:
    """What one change did to each note it touched: added, updated, moved or deleted, and its text before and after."""
    if not re.fullmatch(r"[0-9a-f]{4,40}", commit):
        raise HiveError("name a change by its commit")
    now = _moved(root, git.head(root))
    import difflib

    notes = []
    for status, before, after in [t for t in git.touched(commit, root) if t[2].endswith(".md")]:
        if len(notes) == SHOWN:
            break
        then = git.show(commit + "^", before, root) if status != "A" else ""
        text = git.show(commit, after, root) if status != "D" else ""
        diff = difflib.unified_diff(_body(then or "", before.removesuffix(".md")), _body(text or "", after.removesuffix(".md")), lineterm="", n=1)
        notes.append({"id": now.get(after, after).removesuffix(".md"), "did": {"A": "added", "D": "deleted", "R": "moved"}.get(status, "updated"),
                      "diff": "\n".join(diff)})
    total = sum(t[2].endswith(".md") for t in git.touched(commit, root))
    return {"notes": notes, "more": total - len(notes)}


@lru_cache(maxsize=8)
def _moved(root: Path, head: str) -> dict[str, str]:
    return git.moved(root) if head else {}


DID = {"add": "Added", "todo": "Added", "corroborate": "Seen again", "done": "Done", "ruled-out": "Ruled out",
       "edit": "Updated", "summary": "Updated", "replace": "Replaced", "link": "Linked", "depend": "Linked",
       "move": "Moved", "tag": "Tagged", "delete": "Deleted", "drop": "Deleted", "keep": "Kept", "confirm": "Kept", "defer": "Left for later",
       "check": "Kept", "review": "Kept", "undo": "Undid", "note": "Added", "save": "Saved", "batch": "Changed",
       "migrate": "Upgraded", "init": "Started"}


def said(subject: str) -> dict[str, str]:
    """A change in words: what was done (Added, Updated…) and to what; a commit not made by Hive, as it was written."""
    kind, _, rest = subject.partition(": ")
    return {"did": DID[kind], "text": rest} if kind in DID and rest else {"did": "", "text": subject}


def shown_by(who: str, me: str) -> str:
    """Who did it, as the page says it: You for the person at this machine, an agent without its version."""
    return "You" if who and okf.is_human(who) and who in (me, "human:you") else where.actor(who) if who else ""


TEMPLATE = Path(__file__).with_name("page.html")
RELS = (BASED_ON, SOURCE)


def _home_path(root: Path) -> str:
    if hives.restricted():  # served outside (hive mcp --public): no folder of this machine
        return ""
    try:
        return "~/" + root.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return str(root)


def _since_unwatched(node: Node | None) -> str:
    """When it was made a snapshot, so no longer watched; "" while it is."""
    said = node.metadata.get(items.SNAPSHOT) if node else None
    return str(said.get("at") or "unknown") if isinstance(said, dict) else ("unknown" if said else "")


def where_data(root: Path, nodes: list[Node], state: Review, visit: bool = False, person: str = PERSON) -> dict[str, object]:
    """Home, as the page draws it; every topic's own block too. `visit`: the page opening counts as one."""
    me = okf.actor(person)
    found = home.look(root, visit, nodes, state, me)

    def topic(s: where.Status) -> dict[str, object]:
        first = lambda found: {"id": found[0].address, "text": where.decision_text(found[0], 120)} if found else None  # noqa: E731
        return {"path": s.path, "id": topics.page_address(s.path), "name": s.name, "sentence": s.sentence,
                "marks": s.marks(200), "last": age(s.last), "weeks": s.weeks, "size": s.size, "rank": s.rank,
                "decided": first(s.decided), "decisions": len(s.decided), "next": first([s.next] if s.next else []),
                "open": len(s.open), "review": len(s.review), "old": len(s.old), "new": len(s.new)}

    return {"date": found.date, "since": found.since, "cutoff": found.cutoff[:10],
            "review": [vars(n) for n in found.review], "changes": [vars(c) for c in found.changes],
            "topics": [topic(s) for s in found.topics], "quiet": [topic(s) for s in found.quiet],
            "inbox": found.inbox, "todo": found.todo, "read": found.read}


@index.reads
def graph_data(root: Path, visit: bool = False, person: str = PERSON) -> dict[str, object]:
    """Topics, items, and what is based on what with whether it changed, as plain data; `person`'s are "You"."""
    nodes = iter_nodes(root)
    state = review(root, nodes)
    ids, gone = handles(nodes), replacements(nodes)
    me = okf.actor(person)
    by_address = {n.address: n for n in nodes}
    hubs = topics.all_topics(nodes)
    known = set(hubs)
    claims = [n for n in items.current(nodes)
              if n.kind != "topic" and (topics.topic_of(n.address) in known or "/" not in n.address)]
    dated = listing.dated_ones(items.current(nodes), state)

    def facts(n: Node | None) -> dict[str, object]:
        meta = n.metadata if n else {}
        by = str(meta.get("by") or "")
        return {
            "ref": f"[{ids[n.address]}]" if n and n.address in ids else "",
            "description": n.description if n else "", "content": n.content.strip() if n else "",
            "pinned": bool(n and n.pinned), "url": str(meta.get("resource") or ""),
            "when": str(meta.get("done") or meta.get("created") or ""), "written": str(meta.get("created") or ""),
            "remind": str(meta.get(items.REMIND) or ""), "remind_at": str(meta.get(items.REMIND_AT) or ""),
            "result": str(meta.get("result") or ""), "by": shown_by(by, me), "agent": bool(by) and not okf.is_human(by),
            "new": bool(n and items.is_new(n)), "flag": state.flagged(n.address) if n else "",
            "unknown_source": state.unknown_source.get(n.address, "") if n else "",
            "elsewhere": state.elsewhere.get(n.address, "") if n else "", "snapshot": _since_unwatched(n),
            "deferred": ({**later, "by": shown_by(later.get("by", ""), me)} if n and (later := state.deferred.get(n.address)) else None),
            "dated": dated.get(n.address, "") if n else "",
            "sources": items.said_sources(n) if n else [],
            "replaces": sorted(by_address[old].title for old, new in gone.items() if n and new == n.address),
            "tags": items.tags(n) if n else [], "external": False,
        }

    shown: list[dict[str, object]] = []
    for p in hubs:
        own = by_address.get(topics.page_address(p))
        parent = topics.topic_of(p)
        shown.append({**facts(own), "id": topics.page_address(p), "title": p.rsplit("/", 1)[-1] + "/", "path": p,
                      "topic": parent if parent in known else "", "kind": "topic",
                      "group": "topic", "summary": own.content.strip() if own else "", "page": own is not None})
    for n in claims:
        here = topics.topic_of(n.address)
        shown.append({**facts(n), "id": n.address, "title": n.title, "topic": here,
                      "kind": items.kind(n), "open": items.is_open(n), "done": items.is_done(n),
                      "ruled_out": items.is_ruled_out(n), "unread": items.to_read(n),
                      "group": topic_page.group_of(n, nodes) or "Notes"})

    drawn = {str(x["id"]) for x in shown}
    found = {(d.dependent, d.target): d for d in state.found}
    edges: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    mentions: list[dict[str, str]] = []
    said: set[tuple[str, str, bool]] = set()

    def edge(source: str, target: str, rel: str) -> None:
        dep = found.get((source, target))
        if (source, target) in seen or (target not in drawn and dep is None):
            return
        seen.add((source, target))
        edges.append({"s": source, "t": target, "rel": rel, "state": dep.state if dep else "",
                      "seen": dep.seen if dep else "", "diff": dep.diff if dep else "",
                      "reviewed": dep.reviewed if dep else "", "by": shown_by(dep.by, me) if dep else "",
                      "evidence": dep.evidence if dep else "", "said": dep.said if dep else ""})

    for n in [*claims, *(by_address[a] for a in drawn if a in by_address and by_address[a].kind == "topic")]:
        for link in n.links:
            if link.rel in RELS:
                edge(n.address, link.to, link.rel)
            elif link.to in drawn and link.to != n.address and (n.address, link.to, link.rel == CONTRADICTS) not in said:
                said.add((n.address, link.to, link.rel == CONTRADICTS))  # a note its text names too is both
                mentions.append({"s": n.address, "t": link.to, "rel": link.rel})
    for dep in state.found:
        if dep.dependent in drawn:
            edge(dep.dependent, dep.target, "source")
    for x in shown:
        up = str(x["topic"])
        if up in known:
            edges.append({"s": x["id"], "t": topics.page_address(up), "rel": "tree"})

    outside = sorted({str(e["t"]) for e in edges} - drawn)
    for target in outside:
        listed: tuple[str, str] | None = None
        if remote.is_external(target):
            where = remote.parse(target)[0]
            label, listed = where.label(), hives.located(where.repo, where.path)
            kind, said = "external", f"In another hive: {label}"
        elif evidence.is_target(target):
            label = target[len(evidence.PREFIX):]
            kind, said = "file", f"A file: {label}"
        else:
            continue
        shown.append({**facts(None), "id": target, "title": label, "description": said, "kind": kind,
                      "group": kind, "topic": "", "external": True, "hive": listed or "",
                      "url": target.replace(Path.home().as_posix(), "~") if kind == "external" else ""})
    names, needing = Names(nodes), state.causes([n.address for n in nodes])
    causes = [topic_page.cause_of(cause, roots, names, state) for cause, roots in state.groups(needing).items()]
    here = hives.name_of(root)
    return {"path": _home_path(root), "name": here or root.resolve().name, "generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "nodes": shown,
            "edges": edges, "mentions": mentions, "causes": causes,
            "cleanup": [vars(t) for t in listing.cleanup(root, nodes, state, context.budget_of(root))], "where": where_data(root, nodes, state, visit, person), "hive": here, "hives": [{"name": name, "path": _home_path(path), "here": name == here}
                                                    for name, path in hives.listed().items()]}


def render(root: Path, extra: dict[str, object] | None = None, visit: bool = False, person: str = PERSON) -> str:
    """The page, with the data embedded; `extra` joins it (`live`, `head`: the page follows the hive). `visit`: the
    person opened it."""
    payload = json.dumps({**graph_data(root, visit, person), **(extra or {})}, ensure_ascii=False).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/", payload)


# ── what the page does ───────────────────────────────────────────────────────


class ChangedError(HiveError):
    """The item changed since the page loaded it: what changed, as a diff."""

    def __init__(self, title: str, diff: str) -> None:
        super().__init__(f"{title} changed since you opened it: read what changed, then try again")
        self.diff = diff


def version_of(root: Path, address: str) -> str:
    """An item's version: the git blob id of its file as it is now."""
    path = node_path(root, address)
    return evidence.blob_id(path.read_bytes()) if path.is_file() else ""


def _body(text: str, address: str) -> list[str]:
    """A version of a note as its changes are shown: its title, then its text."""
    return deps.said(Node.from_text(address, text)).splitlines() if text else []


def _ref(ref: str) -> str:
    """What the page names an item by; a topic's page is named by its topic, as the verbs take it."""
    return ref.removesuffix(topics.PAGE) if ref.endswith("/" + topics.PAGE) else ref


VERSION = re.compile(r"[0-9a-f]{40}")


def _unchanged_since(root: Path, ref: str, version: str) -> None:
    """Refused when the item changed since `version`; the diff only from a version the item's file had."""
    if not version:
        return
    node = links.find_item(iter_nodes(root), ref)
    if version_of(root, node.address) == version:
        return
    import difflib

    path = node_path(root, node.address).relative_to(root).as_posix()
    held = git._run("log", "--format=", "--raw", "--no-abbrev", "--", path, cwd=root, check=False).stdout.split()
    then = git._run("cat-file", "blob", version, cwd=root, check=False).stdout if VERSION.fullmatch(version) and version in held else ""
    now = node_path(root, node.address).read_text(encoding="utf-8")
    diff = "\n".join(difflib.unified_diff(_body(then, node.address), _body(now, node.address), "as you opened it", "now", lineterm="")) if then else ""
    raise ChangedError(node.title, diff)


def item(root: Path, ref: str) -> dict[str, Any]:
    """One item, as the page needs it to change it: its text and its version."""
    ref = _ref(ref)
    nodes = iter_nodes(root)
    if topics.is_topic_word(ref) and load(root, topics.page_address(topics.resolve(nodes, ref).path)) is None:
        return {"id": topics.page_address(topics.resolve(nodes, ref).path), "title": ref, "content": "", "version": ""}
    node = links.find_item(nodes, ref)
    return {"id": node.address, "title": node.title, "content": node.content.strip(),
            "version": version_of(root, node.address)}


def _typed(line: str) -> words.Typed:
    return words.read_words(line.split())


def preview(root: Path, line: str, default: str = "") -> dict[str, Any]:
    """What `hive add <line>` would make, read as the command reads it, `default` the topic when none is
    typed (where the person is); nothing is written."""
    out: dict[str, Any] = {"text": "", "url": "", "topic": "", "new_topic": False, "tags": [], "kind": "",
                           "todo": False, "same": None, "error": ""}
    try:
        typed = _typed(line)
        own, todo, pinned = verbs.split_tags(typed.tags)
        nodes = iter_nodes(root)
        spot = verbs.where(nodes, typed.topic, default.strip("/") if default.strip("/") in topics.all_topics(nodes) else "")
    except HiveError as error:
        out["error"] = str(error)
        return out
    text = typed.text.strip()
    kind = items.TODO_KIND if todo or (typed.url and not text) else items.FINDING if text and typed.url else \
        items.NOTE if text else ""
    out.update(text=text, url=typed.url, topic=spot.path, new_topic=spot.new, typed_topic=bool(typed.topic),
               tags=sorted(own), kind=kind, todo=todo, pinned=pinned)
    if text:
        same = items.similar(nodes, text, todo=todo, among=items.alike(root, text, todo))
        if same is not None:
            out["same"] = {"id": same.address, "title": same.title, "ref": handles(nodes).get(same.address, ""),
                           "done": items.is_done(same)}
    return out


def ask(root: Path, question: str, more: bool = False) -> dict[str, Any]:
    """What the notes say of a question, best match first: what hive_context(about=) answers, as data."""
    question = question.strip()[:500]
    if not question:
        raise HiveError("ask what?")
    with index.reading(root):
        return recall.recall(root, question, iter_nodes(root), *((24_000, 30) if more else (5_000, 8)))[1]


def first_read(root: Path) -> dict[str, Any]:
    """What a new assistant reads first (hive_context, as `hive context` prints it), and its rough size in tokens."""
    text = context.context(root)
    return {"text": text, "tokens": round(len(text) / 4)}


def act(root: Path, action: str, data: dict[str, Any], person: str = PERSON) -> dict[str, Any]:
    """One action from the page, through the verb its command calls, as `person`: what came of it, the item,
    and the change it made (its commit), for Undo to take back."""
    def text(key: str) -> str:
        return str(data.get(key) or "").strip()

    def many(key: str) -> list[str]:
        value = data.get(key) or []
        return [str(x).strip() for x in (value if isinstance(value, list) else [value]) if str(x).strip()]

    def topic(key: str) -> str:
        return text(key).strip("/") + "/" if text(key).strip("/") else ""

    before = git.head(root)
    if action == "undo":
        made = verbs.undo(root, text("change"), trigger=person)
    elif action == "add" and text("line"):  # as `hive add` takes it, in the topic the person is if none is typed
        typed = _typed(text("line"))
        default = text("default").strip("/")
        # the first visit's answer to "what are you working on?" makes the topic, and is its summary
        start = topics.slug(text("start"))
        default = default if default in topics.all_topics(iter_nodes(root)) else start
        # with details, the line is the note's title and the details its text
        body, title = (text("details"), typed.text) if text("details") else (typed.text, "")
        made = verbs.add(root, body, typed.url, typed.topic, typed.tags, sources=many("source"), title=title,
                         based_on=many("based_on"), new=bool(data.get("new")), default_topic=default, trigger=person)
        if start and not typed.topic and any(line == f"New topic {start}/" for line in made.lines):
            verbs.edit(root, start + "/", text("start"), trigger=person)
    elif action == "add":
        made = verbs.add(root, text("text"), text("url"), topic("topic"), many("tags"), sources=many("source"),
                         based_on=many("based_on"), replaces=many("replaces"), remind=text("remind"), title=text("title"),
                         new=bool(data.get("new")), trigger=person)
    else:
        ref = _ref(text("item"))
        if not ref:
            raise HiveError("act on what? Select a note first")
        _unchanged_since(root, ref, text("version"))
        if todo := text("todo"):  # what the change leaves to do: a to-do based on the note, in the same change
            node = links.find_item(iter_nodes(root), ref)
            where_ = topics.topic_of(node.address)
            with batch(root, node.title, person, kind=action):
                made = act(root, action, {**data, "todo": ""}, person)
                verbs.add(root, todo, topic=f"{where_}/" if where_ else "", tags=["todo"], based_on=[node.address],
                          trigger=person)
            return {**made, "change": git.head(root)[:12]}
        if action == "done":
            made = verbs.done(root, ref, text("result"), based_on=many("based_on"), ruled_out=bool(data.get("ruled_out")),
                              trigger=person)
        elif action == "edit":
            made = verbs.edit(root, ref, text("text"), sources=many("source"), append=text("append"),
                              title=text("title"), remind=text("remind"), trigger=person)
        elif action == "move":
            made = verbs.move(root, ref, topic("to"), trigger=person)
        elif action == "link":
            made = verbs.link(root, ref, text("rel"), many("targets"), remove=bool(data.get("remove")), trigger=person)
        elif action == "delete":
            made = verbs.delete(root, ref, force=bool(data.get("force")), trigger=person)
        elif action == "tag":
            made = verbs.tag(root, ref, many("add"), many("remove"), trigger=person)
        elif action == "keep":
            made = verbs.keep(root, ref, text("note"), trigger=person, snapshot=bool(data.get("snapshot")), within=text("within"))
        elif action == "defer":
            made = verbs.defer(root, ref, text("why"), text("until") or verbs.DEFER, trigger=person)
        else:
            raise HiveError(f"no action {action!r}: add, done, edit, move, link, delete, tag, keep, defer, undo")
    node = made.node or (made.moved[0] if made.moved else None)
    shown = topics.page_address(made.topic) if made.topic else node.address if node else ""
    after = git.head(root)
    against = {"id": made.against.address, "title": made.against.title} if made.against else None  # the page asks of it itself
    return {"done": made.lines[0] if made.lines else "done", "id": shown, "against": against,
            "hints": made.hints[:-1] if against else made.hints,
            "change": after[:12] if after != before and action != "undo" else ""}


class CreateError(HiveError):
    """A folder to list that is no hive yet: the page offers to make it one."""


def change_hives(action: str, data: dict[str, Any]) -> dict[str, Any]:
    """Your list of hives from the page: add one (made a hive first when asked), or forget one; no files go."""
    name = hives.check_name(str(data.get("name") or "").strip())
    if action == "remove":
        return {"done": f"{name} is off your list; {_home_path(hives.remove(name))} is not touched"}
    if action != "add":
        raise HiveError(f"no {action!r} for your hives: add, remove")
    path, said = str(data.get("path") or "").strip(), " ".join(str(data.get("about") or "").split())
    if not path:
        raise HiveError("which folder? Its path, like ~/notes")
    if len(said) > 300:
        raise HiveError("say what it is for in 300 characters at most: one or two sentences")
    where = Path(path).expanduser().absolute()
    if not is_hive(where) and hive_inside(where) is None:
        if not data.get("create"):
            raise CreateError(f"{_home_path(where)} is not a hive yet")
        init_hive(where)
    root = hives.add(name, path)
    if said:  # what it is for, when said: kept otherwise, a hive added as it is
        describe(root, said)
    return {"done": f"{name}: {_home_path(root)}"}
