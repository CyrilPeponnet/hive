"""The verbs: add, edit, link, move, tag, done, delete, keep and undo. Each is one commit, and says what it did."""

import functools
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hive.core import git, hives, okf
from hive.core.commands import command, option
from hive.core.store import (
    BASED_ON,
    CONTRADICTS,
    SOURCE,
    HiveError,
    Link,
    Node,
    batch,
    changes,
    format_commit,
    handles,
    iter_nodes,
    load,
    new_handle,
    node_path,
    now,
    prune_folders,
    replacements,
    restore,
    save,
    settle,
    who,
    writer,
)
from hive.model import items, links, topics
from hive.model.topics import INBOX
from hive.tracking import deps, evidence, textlinks

_DURATION = re.compile(r"^(\d+)(min|[hdwmy])$")
_UNITS = {"min": timedelta(minutes=1), "h": timedelta(hours=1), "d": timedelta(days=1), "w": timedelta(weeks=1),
          "m": timedelta(days=30), "y": timedelta(days=365)}
_STATE_HELP = {  # how each state is set, said when one is typed as a tag
    items.DONE: lambda: f"@done is set by {command('done')}, with what came of it",
    items.RULED_OUT: lambda: f"@ruled-out is set by {command('done', ruled_out=True)}, with why",
    items.UNREAD: lambda: f"a URL alone is a to-do to read it: {command('add', url='https://…')}",
    items.DECIDED_STATE: lambda: f"@decided is set by {command('done', based_on='…')}, with what was decided",
}


@dataclass
class Result:
    node: Node | None = None
    lines: list[str] = field(default_factory=list)
    moved: list[Node] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    based_on: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)  # said once, after: "agent.py is 900 lines: name what you read…"
    topic: str = ""  # where a topic moved to
    change: str = ""  # the commit it made: what undo takes ('' inside a batch)
    against: Node | None = None  # the note it seems to contradict, which its last hint says

    def tail(self) -> str:
        said = [f"source{'s' * (len(self.sources) > 1)}: {', '.join(self.sources)}" if self.sources else "",
                f"based on: {', '.join(self.based_on)}" if self.based_on else "",
                f"replaces {', '.join(self.replaced)}" if self.replaced else ""]
        return "".join(f" · {part}" for part in said if part)


class RepeatError(HiveError):
    """What is already there; each surface says how to add it anyway, in its own words (`hint`)."""
    code = "repeat"

    def __init__(self, node: Node, ref: str) -> None:
        self.node, self.ref = node, ref
        said = f" → {str(node.metadata['result']).rstrip('.')}" if node.metadata.get("result") else ""
        was = "ruled out" if items.is_ruled_out(node) else "done"
        super().__init__(f'this looks like {ref} "{node.title}"' + (f", already {was}{said}" if items.is_done(node) else ""))

    def hint(self, new: str, corroborate: str) -> str:
        if items.is_done(self.node):
            return f"{self}. Pass {new} if it is another one."
        return f"{self}. Pass {new} if it says something else; {corroborate} only if your source says the same thing."


class ForceError(HiveError):
    """Refused unless forced: `why` says what would be lost; the message adds how to force it on the command line."""
    code = "needs-force"

    def __init__(self, why: str, then: str) -> None:
        self.why = why
        super().__init__(f"{why}: {then}")


def _short(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut[limit // 2:] else cut).rstrip(" ,;:") + "…"


def _first_line(text: str) -> str:
    """The first line, as a title: without the marks of a Markdown heading."""
    stripped = text.strip()
    return re.sub(r"^#{1,6}\s+", "", stripped.splitlines()[0].strip()) if stripped else ""


def _ref(nodes: list[Node], address: str) -> str:
    return f"[{handles(nodes).get(address, address)}]"


_CORRECTIONS = re.compile(r"(\n\nCorrected \d{4}-\d\d-\d\d: [^\n]*)+\s*\Z")


def _verdicts(root: Path, topic: str, said: list[str], trigger: str) -> Result:
    """The verdicts a topic takes, in the order its page lists its notes by; none: any."""
    page = topics.page(root, topic)
    with batch(root, f"verdicts of {topic}/", trigger, kind="edit"):
        page = page or topics.write_page(root, topic, "", trigger)
        page.metadata.pop(items.VERDICTS, None)
        if said:
            page.metadata[items.VERDICTS] = said
        save(root, page)
    return Result(node=topics.page(root, topic), lines=[f"Verdicts of {topic}/: {', '.join(said) or 'any'}"])


def _corrected(node: Node, find: str, text: str, why: str) -> str:
    """Its whole new text: the passage found once replaced, and why, dated, under it when it is a correction."""
    if find:
        record = _CORRECTIONS.search(node.content)  # what was corrected stays as it was said: never found again
        body, said = (node.content[:record.start()], record.group()) if record else (node.content, "")
        count = body.count(find)
        if count != 1:
            raise HiveError(f'"{_short(find, 60)}" is ' + ("not in its text: give it as written" if not count else
                            f"in its text {count} times: give more of it, so it is there once"))
        new = body.replace(find, text, 1) + said
    elif text.strip():
        new = text
    else:
        raise HiveError(f"correct what? Give its new text, or {option('find')} the passage and its replacement")
    if why:
        was = f'"{_short(find, 80)}" → "{_short(text, 80)}" ' if find else ""
        new = f"{new.rstrip()}\n\nCorrected {now()[:10]}: {was}({why})"
    return new


def _set_verdict(nodes: list[Node], node: Node, verdict: str) -> None:
    """Where it stands, replacing where it stood; "none" takes it off. One its topic takes, when it says which."""
    verdict = " ".join(verdict.split())
    if verdict == "none":
        node.metadata.pop(items.VERDICT, None)
        return
    taken = topics.verdicts(nodes, topics.topic_of(node.address))
    if taken and verdict not in taken:
        raise HiveError(f"verdict {verdict}? {topics.topic_of(node.address)}/ takes: {', '.join(taken)}")
    node.metadata[items.VERDICT] = verdict


def _set_kind(node: Node, kind: str) -> None:
    """Its kind as said, where how it is written would say another: a finding that also rests on others."""
    if kind not in items.KINDS:
        raise HiveError(f"kind {kind}? One of {', '.join(items.KINDS)}")
    if items.is_todo(node):
        raise HiveError(f"a to-do's kind comes from how it is closed: {command('done', 'ITEM')}")
    if kind == items.FINDING and not items.has_source(node):
        raise HiveError(f"a finding says where it came from: give {option('source')}")
    if kind == items.DECISION and not items.based_on(node):
        raise HiveError(f"a decision says what it rests on: give {option('based_on')}")
    node.metadata.pop(items.KIND, None)
    if items.kind(node) != kind:
        node.metadata[items.KIND] = kind


def _bare_ids(nodes: list[Node], node: Node, result: Result) -> None:
    """Said when its text names a note as [3f2a], words, where [[3f2a]] links it (agents wrote hundreds so)."""
    ids = handles(nodes)
    named = [found for found in textlinks.bare_ids(node.content) if found in set(ids.values()) - {ids.get(node.address)}]
    if named:
        first, more = named[0], f" (and {len(named) - 1} more)" if len(named) > 1 else ""
        result.hints.append(f"[{first}]{more} in the text is words, not a link: [[{first}]] links that note, "
                            f"[[{first}|a name|based-on]] when this rests on it, so a change there flags this")


def _told(root: Path, node: Node, result: Result) -> None:
    """After its words changed: what is now to review because it rests on it, and what only mentions it."""
    from hive.tracking.review import review

    nodes = iter_nodes(root)
    resting = [n.address for n in deps.dependents(root, node.address)]
    state = review(root, nodes, among=set(resting))
    flagged = [a for a in resting if state.flagged(a)]
    if flagged:
        result.hints.append(f"To review now, based on it: {', '.join(_ref(nodes, a) for a in flagged[:8])}"
                            f"{' …' * (len(flagged) > 8)}. Once checked, {command('keep', _ref(nodes, node.address).strip('[]'))}"
                            " keeps them all")
    sharper = [n.address for n in nodes if any(link.rel == REFINES and link.to == node.address for link in n.links)]
    if sharper:
        result.hints.append(f"Refined by {', '.join(_ref(nodes, a) for a in sharper[:8])}: not flagged, see that they still hold")
    mention = [n.address for n in nodes if n.address not in resting and n.address not in sharper and any(
        link.via == textlinks.TEXT and link.to == node.address for link in n.links)]
    if mention:
        result.hints.append(f"Mentioned in {', '.join(_ref(nodes, a) for a in mention[:8])}{' …' * (len(mention) > 8)}: "
                            "not flagged, see that they still hold")


def _locked[**P, R](verb: Callable[P, R]) -> Callable[P, R]:
    """A write verb holds the hive's lock from the moment it looks a note up to its commit: two at once
    (a move and an edit of the same note) cannot act on what the other is changing."""
    @functools.wraps(verb)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with writer(args[0]), changes() as made:  # type: ignore[arg-type]
            before = len(made)
            result = verb(*args, **kwargs)
            for change in made[before:]:
                result.change = change.sha  # type: ignore[attr-defined]
                if change.unpinned:
                    result.hints.append(change.unpinned)  # type: ignore[attr-defined]
            return result
    return run


def version(node: Node) -> str:
    """What a note says, as a short code: another one once its words changed."""
    return hashlib.sha1(f"{node.title}\n{node.content.strip()}".encode()).hexdigest()[:8]  # noqa: S324


class ChangedError(HiveError):
    """The note says something else than what the caller read."""
    code = "changed"


def _as_read(node: Node | None, given: str) -> None:
    now_ = version(node) if node is not None else ""
    if given and given != now_:
        raise ChangedError(f'"{node.title if node else "it"}" changed since you read it (version {given}, now {now_ or "none"}): '
                           "read it again, then edit what it says now")


def _unmoved(root: Path, *nodes: Node) -> None:
    """Before a note is written back where it was read: still there, or it was moved or deleted meanwhile."""
    for node in nodes:
        if not node_path(root, node.address).exists():
            raise HiveError(f'"{node.title}" was moved or deleted while this ran: run it again')


def split_tags(words: list[str]) -> tuple[set[str], bool, bool]:
    own: set[str] = set()
    todo = pinned = False
    for word in words:
        name = topics.slug(word.lstrip("@"))
        if name in (items.TODO, "to-do"):
            todo = True
        elif name == items.PINNED:
            pinned = True
        elif name in _STATE_HELP:
            raise HiveError(_STATE_HELP[name]())
        elif name:
            own.add(name)
    return own, todo, pinned


def remind_at(duration: str) -> str:
    """When an item said to hold for `duration` from now asks again: '' for ever."""
    if duration in ("ever", "forever"):
        return ""
    found = _DURATION.match(duration.strip())
    if not found:
        raise HiveError(f"{option('remind')} {duration}: a number and min, h, d, w, m (months) or y, or ever")
    start = datetime.fromisoformat(now().replace("Z", "+00:00")).astimezone(UTC)
    return okf.instant((start + int(found.group(1)) * _UNITS[found.group(2)]).isoformat())


def _remind(node: Node, duration: str) -> None:
    if not duration:
        return
    when = remind_at(duration)
    node.metadata.pop(items.REMIND_AT, None)
    node.metadata.pop(items.REMIND, None)
    if when:
        node.metadata[items.REMIND_AT] = when
        node.metadata[items.REMIND] = duration


def where(nodes: list[Node], topic: str, default: str = "") -> topics.Resolved:
    if topic:
        return topics.resolve(nodes, topic, create=True)
    if default:
        return topics.Resolved(default, new=default not in topics.all_topics(nodes))
    return topics.Resolved(INBOX)


def shown_url(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")


def _saved(nodes: list[Node], url: str, read: bool = False) -> Node | None:
    """The to-do to read this page (`links.page_key`: however its address is written), if there is one; with
    `read`, else a note that came from it."""
    key = links.page_key(url)
    current = items.current(nodes)
    to_read = (n for n in current if items.is_todo(n) and links.page_key(str(n.metadata.get("resource") or "")) == key)
    came_from = (n for n in current if read and n.kind != "topic" and not items.is_todo(n)
                 and any(links.page_key(said) == key for said in items.said_sources(n) if links.is_url(said)))
    return next(to_read, None) or next(came_from, None)


def _add_said(node: Node, said: list[str], trigger: str) -> list[dict[str, str]]:
    have = items.said_sources(node)
    for source in said:
        if source in have:
            continue
        if not node.metadata.get("evidence"):
            node.metadata["evidence"] = source
        else:
            later = list(node.metadata.get("corroborated") or [])
            node.metadata["corroborated"] = [*later, {"evidence": source, "by": who(trigger), "at": now()}]
        have.append(source)
    pins = evidence.pin(said, trigger=trigger)
    if pins:
        evidence.merge(node, pins)
    return pins


def _track(root: Path, address: str, target: str, rel: str, trigger: str) -> None:
    if target.endswith("/" + topics.PAGE) and load(root, target) is None:
        topics.write_page(root, topics.topic_of(target), "", trigger)
    deps.depend(root, address, target, trigger, rel=rel)


def _quoted(node: Node) -> str:
    return f"{topics.topic_of(node.address)}/" if topics.is_page(node) else f'"{node.title}"'


def _display(root: Path, value: links.Value) -> str:
    node = load(root, value.target) if value.kind == links.ITEM else None
    if node is None:
        return value.shown()
    title = f"{topics.topic_of(node.address)}/" if topics.is_page(node) else node.title
    return f"{title} {_ref(iter_nodes(root), node.address)}"


def _page(node: Node) -> bool:
    return items.is_todo(node) and bool(node.metadata.get("resource"))


def _read(root: Path, todo: Node, finding: Node, trigger: str, result: Result) -> None:
    """A finding came from a page still to read: the to-do to read it is done."""
    todo.metadata.update({"status": items.DONE, "done": now(), "done_by": who(trigger),
                          "result": f"found: {_short(finding.title, 80)}"})
    todo.content = todo.content.rstrip() + "\n\n**Result.** " + todo.metadata["result"]
    save(root, todo)
    result.lines.append(f"Done \"{todo.title}\" {_ref(iter_nodes(root), todo.address)}: a finding came from it")


def _without(nodes: list[Node], skip: frozenset[str]) -> list[Node]:
    return [n for n in nodes if n.address not in skip] if skip else nodes


def attach_sources(root: Path, node: Node, raws: list[str], trigger: str, result: Result,
                   skip: frozenset[str] = frozenset()) -> None:
    """`skip`: what it replaces, never what it comes from, however its words read."""
    said: list[str] = []
    tracked: list[str] = []
    for raw in links.several(raws):
        nodes = iter_nodes(root)  # again for each: reading one marks it read
        value = links.read(_without(nodes, skip), raw, node.address, prefer=_page)
        if value.kind == links.GROUP:
            raise HiveError("a tag groups notes; it is not where something came from")
        saved = _saved(nodes, value.target) if value.kind == links.PAGE else None
        named = load(root, value.target) if value.kind == links.ITEM else saved
        if named is not None and items.is_todo(named) and named.metadata.get("resource"):  # a page to read: now read
            said.append(str(named.metadata["resource"]))
            result.sources.append(shown_url(said[-1]))
            if items.is_open(named):
                _read(root, named, node, trigger, result)
            continue
        if value.kind == links.PAGE:
            said.append(value.target)
            result.sources.append(shown_url(value.target))
            continue
        if value.kind in (links.ITEM, links.HIVE):
            tracked.append(value.target)
        else:
            said.append(value.target)
        result.sources.append(_display(root, value))
    fresh = load(root, node.address) or node
    if said:
        result.hints += evidence.narrower(_add_said(fresh, said, trigger))
        save(root, fresh)
    for target in dict.fromkeys(tracked):
        _track(root, node.address, target, SOURCE, trigger)


def attach_based_on(root: Path, node: Node, raws: list[str], trigger: str, result: Result,
                    skip: frozenset[str] = frozenset()) -> None:
    """What it follows from, each an existing note (or topic/, @tag): a reference that matches none is refused,
    and the batch it is in writes nothing."""
    for raw in links.several(raws):
        nodes = iter_nodes(root)
        value = links.read(_without(nodes, skip), raw, node.address)
        if value.kind in (links.PAGE, links.FILE) or evidence.measured(raw):
            result.lines.append(f"{raw} is where it came from: a source")
            attach_sources(root, node, [raw], trigger, result, skip)
            continue
        if value.kind == links.GROUP:
            targets = [n.address for n in links.group(nodes, value.target)]
            if not targets:
                raise HiveError(f"nothing carrying @{value.target} can be what it is based on (to-dos and sources are skipped)")
            result.based_on += [f"{n.title} {_ref(nodes, n.address)}" for n in links.group(nodes, value.target)]
        elif value.kind == links.TEXT:
            raise HiveError(f"nothing matches {raw!r} to base it on: name an existing note by its [id], its address or "
                            "a few of its words (a new one is added first, then linked)")
        else:
            target = load(root, value.target) if value.kind == links.ITEM else None
            if target is not None and items.is_open(target):
                raise HiveError(f"{target.title} is still open: close it first, then something can be based on it")
            targets = [value.target]
            result.based_on.append(_display(root, value))
        for target_address in targets:
            _track(root, node.address, target_address, BASED_ON, trigger)


def _write(
    root: Path, topic: str, text: str, *, todo: bool = False, tags: set[str] | None = None,
    pinned: bool = False, title: str = "", name: str = "", trigger: str = "", resource: str = "",
    nodes: list[Node] | None = None,
) -> Node:
    """`nodes`: the hive's, when just read: what ids are taken."""
    head = title or _first_line(text)
    if name:
        address = f"{topic}/{topics.slug(name)}"
        if load(root, address) is not None:
            raise HiveError(f"{address} already exists: give it another {option('name')}")
    else:
        address = topics.free_address(root, topic, head)
    metadata = {"handle": new_handle(root, address, nodes), "created": now(), "by": who(trigger)}
    if todo:
        metadata["status"] = items.OPEN
    if resource:
        metadata["resource"] = resource
    node = Node(
        address=address, title=_short(head, 200 if title else 80),  # a title given is said whole, as on an edit
        description=_short(title or _first_line(text), 200), content=text.strip(),
        labels=tags or set(), pinned=pinned, metadata=metadata,
    )
    save(root, node, format_commit("todo" if todo else "note", node.title, trigger))
    return node


def _refuse_repeat(root: Path, nodes: list[Node], text: str, todo: bool, skip: set[str]) -> Node | None:
    """Refused when a note says it already; else the note in the same words that seems to say otherwise, if any."""
    among = items.alike(root, text, todo)
    same = items.similar(nodes, text, todo=todo, skip=skip, among=among)
    if same is not None:
        raise RepeatError(same, _ref(nodes, same.address))
    return None if todo else items.opposite(nodes, text, skip=skip, among=among)


def _named(nodes: list[Node], raws: list[str]) -> set[str]:
    found: set[str] = set()
    for raw in raws:
        try:
            value = links.read(nodes, raw)
        except HiveError:
            continue
        if value.kind == links.ITEM:
            found.add(value.target)
    return found


@_locked
def corroborate(root: Path, text: str, sources: list[str], todo: bool, trigger: str) -> Result:
    nodes = iter_nodes(root)
    among = items.alike(root, text, todo)
    same = items.similar(nodes, text, todo=todo, among=among)
    if same is None:
        other = items.opposite(nodes, text, todo=todo, among=among)
        raise HiveError(f"nothing says this yet: write it without {option('corroborate')}" + (
            f' ({_ref(nodes, other.address)} "{other.title}" seems to say otherwise)' if other else ""))
    if not sources:
        raise HiveError(f"corroborate with what? Give {option('source')}")
    result = Result(node=same)
    with batch(root, same.title, trigger, kind="corroborate"):
        attach_sources(root, same, sources, trigger, result)
    result.node = load(root, same.address)
    result.lines.insert(0, f"Corroborated {same.title} {_ref(iter_nodes(root), same.address)}")
    return result


@_locked
def add(
    root: Path, text: str = "", url: str = "", topic: str = "", tags: list[str] | None = None, *,
    sources: list[str] | None = None, based_on: list[str] | None = None, replaces: list[str] | None = None,
    remind: str = "", title: str = "", name: str = "", new: bool = False, also: bool = False,
    default_topic: str = "", kind: str = "", description: str = "", verdict: str = "", trigger: str = "",
) -> Result:
    own, todo, pinned = split_tags(tags or [])
    sources, based_on = list(sources or []), list(based_on or [])
    if not text.strip() and not url:
        raise HiveError("nothing to add: give text or a URL")
    if not url and links.is_url(text.strip()):  # a web address alone is a page to read, however it is given
        text, url = "", text.strip()
    if url and not links.is_url(url):
        raise HiveError(f"not a URL: {url!r}")
    if also:
        return corroborate(root, text, ([url] if url else []) + sources, todo, trigger)
    nodes = iter_nodes(root)
    spot = where(nodes, topic, default_topic)
    result = Result()
    to_read = bool(url) and (todo or not text.strip())
    saved = _saved(nodes, url, read=True) if to_read and not new else None
    if saved is not None:  # the same page, however its address or its words are written this time
        result.lines.append(f"Already saved: {saved.title} {_ref(nodes, saved.address)} in {topics.topic_of(saved.address)}/")
        result.node = saved
        return result
    if text.strip() and not new:
        result.against = _refuse_repeat(root, nodes, f"{title}\n{text}", todo, _named(nodes, sources + based_on + list(replaces or [])))
    old = frozenset(links.find_item(nodes, ref).address for ref in replaces or [])
    if spot.new:
        result.lines.append(f"New topic {spot.path}/")
    head = title or _first_line(text) or url
    with batch(root, head, trigger, kind="add"):
        body = text.strip() or f"Read: {_short(title or shown_url(url), 74)}"
        node = _write(root, spot.path, body, todo=todo or to_read, tags=own, pinned=pinned,
                      title=title if text.strip() else "", name=name, trigger=trigger, resource=url if to_read else "",
                      nodes=nodes)
        if url and not to_read:
            sources.insert(0, url)
        if sources:
            attach_sources(root, node, sources, trigger, result, old)
        if based_on:
            attach_based_on(root, node, based_on, trigger, result, old)
        node = load(root, node.address) or node
        if remind or kind or description or verdict:
            _remind(node, remind)
            if kind:
                _set_kind(node, kind)
            if verdict:
                _set_verdict(iter_nodes(root), node, verdict)
            if description:
                node.description = _short(description, 200)
            save(root, node)
        if replaces:
            _replace(root, node, replaces, result)
        result.node = load(root, node.address)
    nodes = iter_nodes(root)
    _bare_ids(nodes, result.node, result)
    shown = "To read" if items.to_read(result.node) else items.kind(result.node).replace("-", " ").capitalize()
    result.lines.append(f"{shown} \"{result.node.title}\" {_ref(nodes, result.node.address)} in {spot.path}/"
                        + result.tail())
    if sources and based_on and not kind and items.is_decision(result.node):  # measured: a surprise when unsaid
        result.hints.append("A decision, as it is based on notes; it has a source too. If it is a finding: "
                            + command("edit", _ref(nodes, result.node.address).strip("[]"), kind="finding"))
    if result.against is not None:  # both are kept, for someone to settle
        result.hints.append(f'{_ref(nodes, result.against.address)} "{result.against.title}" seems to say otherwise: if both hold, '
                            "say when each does; if not, link them (contradicts) or replace the wrong one")
    return result


def _replace(root: Path, node: Node, refs: list[str], result: Result) -> None:
    nodes = iter_nodes(root)
    gone = replacements(nodes)
    if items.is_todo(node) and not items.is_decision(node):
        raise HiveError("a to-do is edited or closed, never replaced")
    others = [n for n in nodes if n.address != node.address]
    for ref in refs:
        old = links.find_item(others, ref)
        if old.address in gone:
            raise HiveError(f"{old.title} was already replaced by {gone[old.address]}")
        if items.is_todo(old) and not items.is_decision(old):
            raise HiveError(f"{old.title} is a to-do: a to-do is edited or closed, never replaced")
        if not items.same_kind(node, old):
            listed = ", ".join(items.based_on(old) or items.source_links(old) or items.said_sources(old)) or "none"
            raise HiveError(f"{old.title} is a {items.kind(old)}, this is a {items.kind(node)}: give its links "
                            f"again (it had: {listed})")
        old.metadata["superseded_by"] = node.address
        save(root, old)
        result.replaced.append(f"{old.title} {_ref(nodes, old.address)}")


def closable(nodes: list[Node], ref: str) -> Node:
    current = items.current(nodes)
    pool = [n for n in current if items.is_open(n)]
    found = [n for n in links.match_items(nodes, ref) if n in pool]
    if len(found) == 1:
        return found[0]
    if found:
        raise HiveError(f"{ref!r} matches {len(found)} open notes: " + "; ".join(n.title for n in found[:5]))
    node = links.find_item(nodes, ref)
    raise HiveError(f"{node.title} is {'already done' if items.is_done(node) else 'not a to-do'}")


@_locked
def done(
    root: Path, ref: str, outcome: str = "", *, based_on: list[str] | None = None,
    replaces: list[str] | None = None, ruled_out: bool = False, sources: list[str] | None = None, title: str = "",
    description: str = "", verdict: str = "", trigger: str = "",
) -> Result:
    nodes = iter_nodes(root)
    node = closable(nodes, ref)
    if ruled_out and not outcome.strip():
        raise HiveError("say why it is ruled out, so nobody tries it again")
    url = str(node.metadata.get("resource") or "")
    sources = [s for s in sources or [] if s.strip().rstrip("/") != url.rstrip("/")]  # a page read: a finding from it
    if sources:
        if ruled_out or not outcome.strip():
            raise HiveError("a lead ruled out is no finding: give one of them" if ruled_out
                            else "say what was found: the result is the finding's text")
        return _found(root, node, outcome, sources, title, based_on or [], description, verdict, trigger)
    result = Result()
    with batch(root, node.title, trigger, outcome, kind="ruled-out" if ruled_out else "done"):
        _unmoved(root, node)
        node.metadata.update({"status": items.DONE, "done": now(), "done_by": who(trigger)})
        if verdict:
            _set_verdict(nodes, node, verdict)
        if ruled_out:
            node.labels.add(items.RULED_OUT)
        elif based_on:
            node.labels.add(items.DECIDED_STATE)
        if outcome.strip():
            node.metadata["result"] = outcome.strip()
            node.content = node.content.rstrip() + "\n\n**Result.** " + outcome.strip()
        save(root, node)
        if based_on:
            attach_based_on(root, node, based_on, trigger, result)
        node = load(root, node.address) or node
        if replaces:
            _replace(root, node, replaces, result)
        if url and outcome.strip() and not ruled_out and not based_on and not _cited(nodes, node):
            was = node.title
            _as_finding(node, url, outcome, trigger)
            save(root, node)
            result.node = load(root, node.address)
            return Result(node=result.node, lines=[f"Finding \"{_short(node.title, 80)}\" {_ref(iter_nodes(root), node.address)}"
                                                   f" from {shown_url(url)} (was: {_short(was, 60)})"])
        result.node = load(root, node.address)
    word = "Ruled out" if ruled_out else "Decided" if items.is_decision(result.node) else "Done"
    result.lines.insert(0, f"{word} \"{result.node.title}\" {_ref(iter_nodes(root), node.address)}"
                        + (f" → {_short(outcome, 80)}" if outcome.strip() else "") + result.tail())
    return result


def _found(root: Path, node: Node, outcome: str, sources: list[str], title: str, based_on: list[str],
           description: str, verdict: str, trigger: str) -> Result:
    """A to-do closed with what was found and where from: a finding, the result first, then what was expected,
    dated from when the to-do last changed, before any result. What it rests on (the protocol it was judged by) it
    keeps as it was then: a snapshot, so a later change there flags the to-dos still open, not it."""
    result = Result()
    stamp = git.changed_at(node_path(root, node.address).relative_to(root), root) or str(node.metadata.get("created") or "")
    when = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if stamp else ""
    expected = node.content.strip()
    rests = bool(items.based_on(node) or based_on)
    with batch(root, node.title, trigger, outcome, kind="done"):
        _unmoved(root, node)
        for key in ("resource", "status", "done", "done_by", "result"):
            node.metadata.pop(key, None)
        node.metadata["type"] = okf.TYPES["note"]
        node.labels.discard(items.DECIDED_STATE)
        node.title = _short(title or _first_line(outcome), 200 if title else 80)
        node.description = _short(description or _first_line(outcome), 200)
        if verdict:
            _set_verdict(iter_nodes(root), node, verdict)
        node.content = f"{outcome.strip()}\n\n**Expected**{f', written {when}' if when else ''}, before the result:\n\n{expected}"
        save(root, node)
        attach_sources(root, node, sources, trigger, result)
        if based_on:
            attach_based_on(root, node, based_on, trigger, result)
        if rests:
            node = load(root, node.address) or node
            node.metadata[items.KIND] = items.FINDING
            node.metadata[items.SNAPSHOT] = {"by": who(trigger), "at": now(), "note": "measured: true then"}
            save(root, node)
        result.node = load(root, node.address)
    result.lines.insert(0, f'Finding "{result.node.title}" {_ref(iter_nodes(root), node.address)}, with what was expected'
                        + result.tail())
    if rests:
        result.hints.append("What it rests on is kept as it was then (a snapshot): a change there flags the to-dos "
                            "still open, not this finding")
    return result


def _cited(nodes: list[Node], node: Node) -> bool:
    return any(link.to == node.address and link.rel in deps.TRACKED for other in nodes for link in other.links)


def _as_finding(node: Node, url: str, said: str, trigger: str) -> None:
    """A to-do to read a page, closed with what it said: the same item, now a finding from the page."""
    for key in ("resource", "status", "done", "done_by", "result"):
        node.metadata.pop(key, None)
    node.metadata["type"] = okf.TYPES["note"]
    node.labels.discard(items.DECIDED_STATE)
    node.title, node.description = _short(_first_line(said), 80), _short(_first_line(said), 200)
    node.content = said.strip()
    _add_said(node, [url], trigger)


def _to_review(root: Path, node: Node) -> bool:
    """To review: what it is based on changed, or it is getting old (not a snapshot, not closed)."""
    from hive.tracking.review import ATTENTION

    if items.is_snapshot(node) or (items.is_done(node) and items.kind(node) != items.DECIDED):
        return False
    return items.is_old(node) or any(dep.state in ATTENTION and not dep.quiet for dep in deps.check(root, node))


_FIGURE = re.compile(r"\d+(?:[.,:/-]\d+)*")  # a number, a date, a time, a price


LONG = 4000  # characters: past it, appends have likely made one note of several


@_locked
def edit(
    root: Path, ref: str, text: str = "", *, sources: list[str] | None = None, append: str = "",
    title: str = "", description: str = "", remind: str = "", kind: str = "", find: str = "", correct: str = "",
    verdict: str = "", verdicts: list[str] | None = None, trigger: str = "", as_read: str = "",
) -> Result:
    """Change an item, or a topic's summary. One to review, given new words, is kept: it says what is true now.
    An appended line is not new words for the whole: the item stays to review. `find`: the one passage `text`
    replaces, the rest as it is; `correct`: why, said under the text with the day, so a reader sees what changed.
    `as_read`: the `version` the caller read; refused when the note says something else by now."""
    nodes = iter_nodes(root)
    if topics.is_topic_word(ref):
        spot = topics.resolve(nodes, ref, create=True, shortcut=False)
        page = topics.page(root, spot.path)
        if append.strip() and not text.strip():  # a paragraph more, the rest as it is
            text = f"{page.content.strip()}\n\n{append.strip()}" if page and page.content.strip() else append
        if verdicts is not None and not text.strip():
            return _verdicts(root, spot.path, verdicts, trigger)
        if not text.strip():
            raise HiveError("write its summary: the text is empty")
        _as_read(page, as_read)
        with batch(root, f"summary of {spot.path}/", trigger, kind="edit"):
            topics.write_page(root, spot.path, text, trigger)
            updated = page is not None and _to_review(root, page)
            if updated:
                _keep_item(root, page, UPDATED, trigger)
        lines = ([f"New topic {spot.path}/"] if spot.new else []) + [f"Summary of {spot.path}/" + " · kept" * updated]
        return Result(node=topics.page(root, spot.path), lines=lines)
    node = links.find_item(nodes, ref, replaced=True)
    _as_read(node, as_read)
    if find or correct.strip():
        text = _corrected(node, find, text, correct.strip())
    if not (text.strip() or sources or append.strip() or title or description or remind or kind or verdict):
        raise HiveError(f"edit what? Give the new text, {', '.join(map(option, ('append', 'title', 'description', 'source')))} or {option('remind')}")
    result = Result()
    pending = bool(text.strip() or append.strip()) and _to_review(root, node)
    updated = pending and bool(text.strip())
    if pending and not updated:
        result.hints.append("Still to review: an appended line does not say the rest still holds. "
                            "Keep it once checked, or give its new text")
    with batch(root, node.title, trigger, kind="edit"):
        _unmoved(root, node)
        if text.strip():
            derived = node.title == _short(_first_line(node.content), 200 if items.is_todo(node) else 80)
            if not title and not derived:  # a title given on its own does not follow the text: said, so it is not left wrong
                gone = [n for n in _FIGURE.findall(node.title) if n in _FIGURE.findall(node.content) and n not in _FIGURE.findall(text)]
                if gone:
                    result.hints.insert(0, f"Its title still says {', '.join(gone)}: \"{node.title}\". Change the title too if it should follow")
            node.content = text.strip()
            if not title and derived:
                node.title = _short(_first_line(text), 200 if items.is_todo(node) else 80)
        if append.strip():
            grown = len(node.content) <= LONG
            node.content = node.content.rstrip() + "\n\n" + append.strip()
            if grown and len(node.content) > LONG:
                result.hints.append(f"It is long now ({len(node.content):,} characters): one thing per note. A new result "
                                    f"reads better in a note of its own, {command('add', 'TEXT', topics.topic_of(node.address) + '/', based_on=_ref(nodes, node.address).strip('[]'))}")
        if title:
            if node.description == node.title and not (description or text.strip()):
                node.description = _short(title, 200)
            node.title = _short(title, 200)
        if description or text.strip():
            node.description = _short(description or _first_line(node.content), 200)
            node.described = True
        _remind(node, remind)  # from now: what is based on it keeps its text, so nothing is to review
        if verdict:
            _set_verdict(nodes, node, verdict)
        save(root, node)
        if sources:
            attach_sources(root, node, sources, trigger, result)
        if kind:
            node = load(root, node.address) or node
            _set_kind(node, kind)
            save(root, node)
        if updated:
            _keep_item(root, node, UPDATED, trigger)
        result.node = load(root, node.address)
    if text.strip() or append.strip() or title or verdict:
        _told(root, result.node, result)
        _bare_ids(iter_nodes(root), result.node, result)
    word = "Updated" if updated else "Edited"
    result.lines.insert(0, f"{word} \"{result.node.title}\" {_ref(iter_nodes(root), node.address)}" + " · kept" * updated
                        + result.tail())
    return result


REFINES = "refines"  # a sharper measurement of what an older note measured: shown on both, never flagged
LINKS = ("source", "based-on", CONTRADICTS, REFINES)


@_locked
def link(root: Path, ref: str, rel: str, targets: list[str], remove: bool = False, trigger: str = "") -> Result:
    if rel not in LINKS:
        raise HiveError(f"link {rel}? A note has a source, is based on another, contradicts one or refines one: "
                        + command("link", "NOTE", "|".join(LINKS), "NOTE"))
    nodes = iter_nodes(root)
    node = links.find_item(nodes, ref)
    result = Result()
    with batch(root, f"{rel.replace('-', ' ')}: {node.title}", trigger, kind="link"):
        _unmoved(root, node)
        if remove:
            _unlink(root, node, rel, targets, result)
        elif rel == "source":
            attach_sources(root, node, targets, trigger, result)
        elif rel in (CONTRADICTS, REFINES):
            _beside(root, node, rel, targets, result)
        else:
            attach_based_on(root, node, targets, trigger, result)
        result.node = load(root, node.address)
    if not remove:
        result.lines.insert(0, f"Linked {_quoted(node)} {_ref(iter_nodes(root), node.address)}" + result.tail())
    return result


def _beside(root: Path, node: Node, rel: str, targets: list[str], result: Result) -> None:
    """Two notes each shown with the other: that cannot both hold (until one is replaced or says when it holds), or
    where the newer measures more sharply what the older did, both still true for what they measured."""
    nodes = iter_nodes(root)
    fresh = load(root, node.address) or node
    for raw in links.several(targets):
        other = links.find_item(nodes, raw)
        if other.address == node.address:
            raise HiveError(f"a note cannot {'contradict' if rel == CONTRADICTS else 'refine'} itself")
        if not any(link.to == other.address and link.rel == rel for link in fresh.links):
            fresh.links.append(Link(to=other.address, rel=rel))
        result.lines.append(f"{rel.capitalize()} {_quoted(other)} {_ref(nodes, other.address)}: " + (
            "each is now read with the other" if rel == CONTRADICTS else "shown on both, a change there flags nothing"))
    save(root, fresh)


def _unlink(root: Path, node: Node, rel: str, targets: list[str], result: Result) -> None:
    nodes = iter_nodes(root)
    wanted = {"source": SOURCE, CONTRADICTS: CONTRADICTS, REFINES: REFINES}.get(rel, BASED_ON)
    missing = {"source": "has no source", CONTRADICTS: "does not contradict", REFINES: "does not refine"}.get(rel, "is not based on")
    for raw in targets:
        value = links.read(nodes, raw)
        before = len(node.links)
        node.links = [link for link in node.links if not (link.rel == wanted and link.to == value.target)]
        if rel == "source" and len(node.links) == before:
            kept = [s for s in items.said_sources(node) if s != value.target]
            if len(kept) == len(items.said_sources(node)):
                raise HiveError(f"{node.title} {missing} {raw}")
            node.metadata.pop("evidence", None)
            node.metadata.pop("corroborated", None)
            _add_said(node, kept, "")
        elif len(node.links) == before:
            raise HiveError(f"{node.title} {missing} {raw}")
        result.lines.append(f"{ {'source': 'source taken off', CONTRADICTS: 'no longer contradicts', REFINES: 'no longer refines'}.get(rel, 'no longer based on')}: {value.shown()}")
    save(root, node)


def _picked(nodes: list[Node], ref: str) -> list[Node]:
    if ref.startswith("@"):
        tag = topics.slug(ref[1:])
        found = [n for n in items.current(nodes) if tag in n.labels]
        if not found:
            raise HiveError(f"nothing carries @{tag}")
        return found
    return [links.find_item(nodes, ref, replaced=True)]


@_locked
def move(root: Path, ref: str, to: str, trigger: str = "") -> Result:
    if not topics.is_topic_word(to):
        raise HiveError(f"move it where? A topic ends with /: {command('move', ref, f'{to}/')}")
    nodes = iter_nodes(root)
    if topics.is_topic_word(ref):
        return _move_topic(root, topics.resolve(nodes, ref).path, to, trigger)
    spot = topics.resolve(nodes, to, create=True)
    result = Result(lines=[f"New topic {spot.path}/"] if spot.new else [])
    picked = _picked(nodes, ref)
    with batch(root, f"{f'{len(picked)} notes' if len(picked) > 1 else picked[0].title} to {spot.path}/", trigger,
               kind="move"):
        for node in picked:
            if node.kind == "topic":
                raise HiveError(f"move a topic by its path: {command('move', 'trip/kyoto/', 'trip/kansai/')}")
            target = topics.free_address(root, spot.path, node.address.rsplit("/", 1)[-1])
            if topics.topic_of(node.address) != spot.path:
                topics.relocate(root, node, target)
            result.moved.append(node)
            result.lines.append(f"Moved \"{node.title}\" to {spot.path}/")
    result.node = result.moved[0] if len(result.moved) == 1 else None
    return result


def _move_topic(root: Path, source: str, to: str, trigger: str) -> Result:
    nodes = iter_nodes(root)
    existing = topics.all_topics(nodes)
    try:
        target = topics.resolve(nodes, to).path
    except HiveError:
        target = topics.resolve(nodes, to, create=True).path
    if target == source or topics.under(target, source):
        raise HiveError(f"{source}/ cannot move into itself"
                        + ("" if to.startswith("/") else f" (a top-level topic: /{to.strip('/')}/)"))
    merging = target in existing
    result = Result(lines=[f"{'Merged' if merging else 'Moved'} {source}/ into {target}/"])
    with batch(root, f"{source}/ to {target}/", trigger, kind="move"):
        kept_page = topics.page(root, target) if merging else None
        for node in [n for n in nodes if topics.under(n.address, source)]:
            current = load(root, node.address)
            if current is None:
                continue
            rest = node.address[len(source) + 1:]
            if current.kind == "topic" and rest == topics.PAGE and kept_page is not None:
                if current.content.strip():
                    _write(root, target, f"The summary of {source}/, before it moved here\n\n{current.content.strip()}",
                           trigger=trigger)
                node_path(root, current.address).unlink()
                continue
            destination = f"{target}/{rest}"
            if load(root, destination) is not None:
                destination = topics.free_address(root, topics.topic_of(destination), rest.rsplit("/", 1)[-1])
            topics.relocate(root, current, destination)
        prune_folders(root, root / source)
    result.topic = target
    return result


@_locked
def tag(root: Path, ref: str, add_tags: list[str] | None = None, remove: list[str] | None = None,
        trigger: str = "") -> Result:
    added, _, pin = split_tags(add_tags or [])
    taken, _, unpin = split_tags(remove or [])
    if not (added or taken or pin or unpin):
        raise HiveError(f"which tags? {command('tag', 'ITEM', '@tag…')}, or to take some off: {command('tag', 'ITEM', remove='@tag…')}")
    nodes = iter_nodes(root)
    picked = _picked(nodes, ref)
    result = Result()
    with batch(root, f"{len(picked)} notes" if len(picked) > 1 else picked[0].title, trigger, kind="tag"):
        _unmoved(root, *picked)
        for node in picked:
            node.labels = (node.labels | added) - taken
            if MERGED in taken:
                _settled(node)
            node.pinned = (node.pinned or pin) and not unpin
            save(root, node)
            result.moved.append(node)
    shown = " ".join([*(f"+@{t}" for t in sorted(added)), *(f"-@{t}" for t in sorted(taken)),
                      *(["+@pinned"] if pin else []), *(["-@pinned"] if unpin else [])])
    result.lines.append(f"Tagged {_counted(picked)}: {shown}")
    result.node = picked[0] if len(picked) == 1 else None
    return result


def _counted(picked: list[Node], most: int = 5) -> str:
    """How many notes a change reached, and which: "3 notes (A; B; C)"."""
    said = f"{len(picked)} note{'s' * (len(picked) != 1)}"
    more = f"; +{len(picked) - most} more" if len(picked) > most else ""
    return said + (f" ({'; '.join(n.title for n in picked[:most])}{more})" if len(picked) > 1 else "")


@_locked
def delete(root: Path, ref: str, force: bool = False, trigger: str = "") -> Result:
    nodes = iter_nodes(root)
    if topics.is_topic_word(ref):
        topic = topics.resolve(nodes, ref).path
        inside = [n for n in nodes if topics.under(n.address, topic) and n.kind != "topic"]
        picked = [n for n in nodes if topics.under(n.address, topic)]
        if inside and not force:
            held = {n.address for n in picked}
            linked = sum(n.address not in held and any(link.to in held for link in n.links) for n in nodes)
            raise ForceError(f"{topic}/ holds {_counted(inside)}" + (f"; {linked} outside link to them" if linked else ""),
                             "move them first, or --force to delete them too")
        label = f"{topic}/"
    else:
        picked = _picked(nodes, ref)
        label = picked[0].title if len(picked) == 1 else ref
    gone = {n.address for n in picked}
    inbound = [n for n in nodes if n.address not in gone and any(link.to in gone for link in n.links)]
    if inbound and not force:
        listed = ", ".join(n.title for n in inbound[:5])
        raise ForceError(f"{len(inbound)} note(s) link to it ({listed})", "--force to cut those links")
    with batch(root, label, trigger, kind="delete"):
        for other in inbound:
            other.links = [link for link in other.links if link.to not in gone]
            save(root, other)
        for node in picked:
            path = node_path(root, node.address)
            path.unlink()
            prune_folders(root, path.parent)
    held = [n for n in picked if n.kind != "topic"]
    return Result(lines=[f"Deleted {label}" + (f", {_counted(held)}" if len(held) > 1 else "")
                         + (f" · cut the links to it in {_counted(inbound)}" if inbound else "")
                         + (f": {inbound[0].title}" if len(inbound) == 1 else "")])


def _based_on_change(root: Path, nodes: list[Node], ref: str) -> tuple[str, list[tuple[str, str]]]:
    """A change named by its file (or the end of its path), an item that changed, or an item in another hive,
    and what is to review because of it: (its name, [(item, what it is based on)]); ("", []) when `ref` names none."""
    from hive.tracking.review import ATTENTION, review

    state = review(root, nodes)
    flagged = [dep for dep in state.found if dep.dependent in state.changed | set(state.elsewhere)
               and dep.state in ATTENTION]
    wanted = ref.strip().removeprefix("./")
    files = sorted({state.cause_of(dep) for dep in flagged if evidence.is_target(dep.target)})
    named = [c for c in files if c[len(evidence.PREFIX):].removeprefix("~/") in (wanted, wanted.removeprefix("~/"))
             or c.endswith("/" + wanted)]
    if len(named) > 1:
        raise HiveError(f"{ref} names {len(named)} files: {', '.join(c[len(evidence.PREFIX):] for c in named)}")
    cause, label = (named[0], named[0][len(evidence.PREFIX):]) if named else ("", "")
    if not cause and any(dep.target == hives.expand(ref) for dep in flagged):
        cause, label = hives.expand(ref), ref
    if not cause:
        try:
            node = links.find_item(nodes, ref)
        except HiveError:
            return "", []
        if node.address in state.changed or items.is_old(node):
            return "", []
        cause, label = node.address, node.title
    return label, [(dep.dependent, dep.target) for dep in flagged if state.cause_of(dep) == cause]


UPDATED = "updated after the change"  # the note of a keep that an edit made


@_locked
def keep(root: Path, ref: str, note: str = "", trigger: str = "", snapshot: bool = False, within: str = "") -> Result:
    """Still true: someone looked at an item to review, or at everything based on a change (keep all); `within`, at
    what is in that topic only, the rest still to review in its own. As a snapshot it was true then: what it is
    based on stays as it was, and is never checked again. One commit."""
    note = note.strip()
    said = f": {note}" if note else ""
    nodes = iter_nodes(root)
    if snapshot:
        node = links.find_item(nodes, ref)
        with batch(root, f"{node.title}: a snapshot", trigger, evidence=note, kind="keep"):
            _unmoved(root, node)
            fresh = load(root, node.address) or node
            fresh.metadata[items.SNAPSHOT] = {"by": who(trigger), "at": now(), **({"note": note} if note else {})}
            save(root, fresh)
        return Result(node=load(root, node.address),
                      lines=[f"A snapshot now: {_quoted(node)} was true then, and is never flagged again{said}"])
    label, based = _based_on_change(root, nodes, ref)
    where = within.strip("/")
    if where and based:
        based = [(dependent, target) for dependent, target in based if topics.under(dependent, where)]
        if not based:
            raise HiveError(f"nothing in {where}/ is to review because of {label}")
        label = f"{label} in {where}/"
    if based:
        with batch(root, f"what is based on {label}", trigger, evidence=note, kind="keep"):
            for dependent, target in based:
                deps.confirm(root, dependent, target, trigger, note)
        kept = list(dict.fromkeys(dependent for dependent, _ in based))  # named: a whole set kept is seen, and can be undone
        titles = {n.address: n.title for n in nodes}
        named = ", ".join(f"{_short(titles.get(a, a), 60)} {_ref(nodes, a)}" for a in kept[:8]) + " …" * (len(kept) > 8)
        return Result(lines=[f"Kept {len(kept)} note{'s' * (len(kept) != 1)} based on {label} ({named}){said}"])
    node = links.find_item(nodes, ref)
    looked = list(dict.fromkeys(_display(root, links.Value(dep.target, links.ITEM, dep.target)) if load(root, dep.target)
                                else dep.target.removeprefix(evidence.PREFIX) for dep in _changed_under(root, node)))
    kept = _keep_item(root, node, note, trigger)
    return Result(node=kept, lines=[f"Kept {_quoted(node)}{said}" + (f" · as they are now: {', '.join(looked[:5])}" if looked else "")])


def _changed_under(root: Path, node: Node) -> list[deps.Dependency]:
    return [dep for dep in deps.check(root, node) if dep.state not in (deps.SAME, deps.DELETED)]


def _keep_item(root: Path, node: Node, note: str, trigger: str) -> Node | None:
    """Keep one item: what it is based on as it is now, a person's first look at an agent's note, a reminder
    begun again. The item an edit keeps, even when others are based on it."""
    changed = _changed_under(root, node)
    new = okf.is_human(who(trigger)) and items.is_new(node)
    merged = MERGED in node.labels
    if not changed and not items.is_old(node) and not new and not merged:
        raise HiveError(f'nothing to review on "{node.title}"')
    with batch(root, node.title, trigger, evidence=note, kind="keep"):
        _unmoved(root, node)
        if changed:  # it records that someone looked
            deps.confirm(root, node.address, trigger=trigger, evidence=note)
        fresh = load(root, node.address) or node
        if merged:  # read as it now is: the versions a merge kept are settled
            _settled(fresh)
        if new and not changed:
            fresh.metadata["verified"] = [*fresh.metadata.get("verified", []), {"by": who(trigger), "at": now()}]
        if items.is_old(fresh):
            _remind(fresh, str(fresh.metadata.get(items.REMIND) or "ever"))
        fresh.metadata.pop(items.DEFERRED, None)  # looked at: no longer left for later
        save(root, fresh)
    return load(root, node.address)


DEFER = "1w"


def defer(root: Path, ref: str, why: str, until: str = DEFER, trigger: str = "") -> Result:
    """To review, but later: it leaves the review until `until` (a duration, as --remind takes it), and says why.
    Keeping or editing it ends that sooner."""
    why = why.strip()
    if not why:
        raise HiveError("say why it waits, so whoever sees it next knows")
    if until in ("ever", "forever"):
        raise HiveError("until when? a number and min, h, d, w, m (months) or y: it comes back then")
    when = remind_at(until)
    node = links.find_item(iter_nodes(root), ref)
    with batch(root, node.title, trigger, evidence=why, kind="defer"):
        _unmoved(root, node)
        fresh = load(root, node.address) or node
        fresh.metadata[items.DEFERRED] = {"why": why, "until": when, "by": who(trigger), "at": now()}
        save(root, fresh)
    return Result(node=load(root, node.address), lines=[f"Left for later, until {when[:10]}: {_quoted(node)}: {why}"])


MERGED = "merge-conflict"  # the label a merge gives an item it kept two versions of (hive.core.merge)


def _settled(node: Node) -> None:
    """No longer two versions to read: the label and what the merge recorded go."""
    node.labels.discard(MERGED)
    node.metadata.pop("x-hive-merged", None)


UNDOES = "undoes "  # the evidence of an undo: the change it took back


def _to_undo(history: list[git.Commit], change: str, root: Path, me: str) -> int:
    """Where in the history (newest first) the change to take back is: the one named, else the caller's last
    one that is not taken back already."""
    if change:
        sha = git.commit_of(change, root)
        at = next((i for i, c in enumerate(history) if sha and c.sha == sha), None)
        if at is None:
            raise HiveError(f"{change} is no change to this hive: give a commit from its history")
        if history[at].merge:
            raise HiveError(f"{change} merges two clones' changes: undo the changes it brought in, one by one")
        if history[at].subject.startswith("pin:"):
            return next((i for i, c in enumerate(history) if c.sha == history[at].parent), at)
        return at
    here = git.made_here(root)
    undone: set[str] = set()
    for at, commit in enumerate(history):
        if commit.subject.startswith("undo:"):
            undone.add(commit.evidence.removeprefix(UNDOES))
        elif (commit.who == me and not commit.merge and not commit.subject.startswith("pin:")
              and (here is None or commit.sha in here) and not any(map(commit.sha.startswith, undone))):
            return at
    raise HiveError("nothing of yours to undo here" + (f": name a change made elsewhere ({command('undo', 'CHANGE')})" * (here is not None)))


def _unmerged(root: Path, file: str, last: str, parent: str, now_there: bytes | None) -> bytes | None:
    """A change taken out of a file others changed since (a merge brought it in): the file as it is, without
    that change. None when that cannot be done cleanly: the file is gone, was made by it, or the two meet."""
    from hive.core import merge

    then, before = git.blob(last, file, root), git.blob(parent, file, root) if parent else None
    if now_there is None or then is None or before is None or not file.endswith(".md"):
        return None
    text, records = merge.merge_texts(*(b.decode("utf-8", errors="surrogateescape") for b in (then, now_there, before)))
    return None if records else text.encode("utf-8", errors="surrogateescape")


@_locked
def undo(root: Path, change: str = "", trigger: str = "") -> Result:
    """Take a change back, as a new commit: the caller's last change made in this clone, or the one named (a
    commit of the hive, never a merge), with the commit that pinned what it recorded. Refused while a later change
    made here holds one of its files: that one is named, to undo first. A file only other clones changed since
    loses this change and keeps theirs, when the two do not meet. Only the hive's own files are touched."""
    with writer(root):
        settle(root)
        history = git.log(root)
        at = _to_undo(history, change, root, who(trigger))
        target = history[at]
        if target.subject.startswith("init:"):
            raise HiveError("that change made the hive: there is nothing before it to go back to")
        pin = next((c for c in history[:at] if c.subject.startswith("pin:") and c.parent == target.sha), None)
        last, files = (pin or target).sha, sorted({*target.files, *(pin.files if pin else ())})
        here = git.made_here(root)
        merged: dict[str, bytes] = {}
        for file in files:
            path = root / file
            now_there = path.read_bytes() if path.is_file() else None
            if git.blob(last, file, root) != now_there:
                later = next((c for c in history[:at] if c is not pin and file in c.files
                              and (here is None or c.sha in here)), None)
                kept = None if later or here is None else _unmerged(root, file, last, target.parent, now_there)
                if kept is not None:  # changed since only by other clones: their change stays, this one goes
                    merged[file] = kept
                    continue
                later = later or next((c for c in history[:at] if c is not pin and file in c.files), None)
                said = f'{later.sha[:7]} "{later.subject}" by {okf.shown(later.who) or "someone"}' if later else "a change"
                raise HiveError(f"{file} has changed since: {said}; undo that first")
        with batch(root, target.subject, trigger, evidence=UNDOES + target.sha[:12], kind="undo"):
            for file in files:
                restore(root, file, merged[file] if file in merged
                        else git.blob(target.parent, file, root) if target.parent else None)
    return Result(lines=[f"Undid {target.sha[:7]} {target.subject}"])
