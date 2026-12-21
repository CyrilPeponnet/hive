"""Home, as facts: what is to review and what it affects, what came of the work since a moment, and each
topic as it stands.

Built from the items and their history only, nothing invented: an entry to review ranks by what rests on it
(a decision, then open work, then two versions kept, then the rest); an outcome's headline is what was
recorded (a decision's or a to-do's result, why a lead was ruled out). A person's briefing and an agent's
overview say them each their own way.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hive.core import git, okf
from hive.core.store import Node, now
from hive.core.visits import Visit
from hive.model import items, topics
from hive.tracking import deps, evidence, remote
from hive.tracking.review import AFTER, CHANGED, MERGED, OLD, WORDS, Review, based_on_it
from hive.views.lines import Names, age, short

SHOWN = 5  # to review and changes: then "+N more"
TOPICS = 8  # active topics on the home: then "+N more topics"
WEEKS = 4
KINDS = {items.FINDING: "finding", items.NOTE: "note", items.DECISION: "decision", items.DECIDED: "decision",
         items.TODO_KIND: "to-do"}


def _stamps(node: Node) -> list[str]:
    return [str(node.metadata[k]) for k in ("created", "done", "updated") if node.metadata.get(k)]


def stamp(node: Node) -> str:
    """When an item last changed: made, closed or edited."""
    return max(_stamps(node), default="")


def _at(when: str) -> datetime:
    return datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone()  # days are the reader's days


def name_of(topic: str, page: Node | None = None) -> str:
    """A topic as people read it: its page's title when written in words, else its folder's name in words."""
    written = page.title.strip() if page and " " in page.title.strip() else ""  # words, not a path
    words = written or topic.rsplit("/", 1)[-1].replace("-", " ").replace("_", " ")
    return words[:1].upper() + words[1:]


def decision_text(node: Node, limit: int = 60) -> str:
    result = str(node.metadata.get("result") or "")
    return short(f"{node.title} → {result}" if result else node.title, limit)


def day_of(when: str, at: str = "") -> str:
    """A past moment as a day: today, yesterday, a weekday within the week, else its date."""
    then, here = _at(when), _at(at or now())
    days = (here.date() - then.date()).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    return then.strftime("%A") if days < 7 else f"{then.day} {then.strftime('%B')}"


def today(at: str = "") -> str:
    here = _at(at or now())
    return f"{here.strftime('%A')} {here.day} {here.strftime('%B')}"


@dataclass
class Status:
    """A topic as it stands, from its items only; the newest first in each list."""
    path: str
    name: str
    sentence: str = ""
    written: str = ""  # when the sentence was written
    decided: list[Node] = field(default_factory=list)
    open: list[Node] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    old: list[str] = field(default_factory=list)
    new: list[Node] = field(default_factory=list)
    last: str = ""
    weeks: list[int] = field(default_factory=list)
    size: int = 0

    @property
    def quiet(self) -> bool:
        return not (self.open or self.review or self.old or self.new)

    @property
    def next(self) -> Node | None:
        """What is next: the newest to-do still open, before a page still to read."""
        return next((n for n in self.open if not items.to_read(n)), self.open[0] if self.open else None)

    @property
    def rank(self) -> int:
        """Where it comes among the topics: something to review, something new, open work, the rest; why it is first
        is what it shows."""
        return 0 if self.review or self.old else 1 if self.new else 2 if self.open else 3

    def marks(self, width: int = 78) -> list[tuple[str, str]]:
        """The built line: (mark, words); the latest decision takes the room the counts leave."""
        counts = [(mark, f"{len(many)} {word}") for mark, many, word in (
            ("○", self.open, "open"), ("!", self.review, "to review"), ("⏱", self.old, WORDS[OLD]),
            ("+", self.new, "new")) if many]
        room = width - sum(len(words) + 5 for _, words in counts) - 2
        return ([("✓", decision_text(self.decided[0], max(20, room)))] if self.decided else []) + counts

    def line(self, width: int = 78) -> str:
        return " · ".join(f"{mark} {words}" for mark, words in self.marks(width))


def status(root: Path, topic: str, nodes: list[Node], state: Review, since: str, me: str = "",
           current: list[Node] | None = None) -> Status:
    """Where a topic stands. `current`: the hive's current items, when they are worked out once for many topics."""
    if current is None:
        current = [n for n in items.current(nodes) if n.kind != "topic"]
    current = [n for n in current if topics.under(n.address, topic)]
    page = topics.page(root, topic)
    flagged = state.causes([n.address for n in current] + ([page.address] if page else []))
    newest = sorted(current, key=stamp, reverse=True)
    said = page.content.strip() if page else ""
    written = str(page.metadata.get("created") or "") if page and said else ""
    here = _at(now())

    def week(n: Node, back: int) -> bool:
        return any(here - timedelta(weeks=back + 1) < _at(s) <= here - timedelta(weeks=back) for s in _stamps(n))

    return Status(
        topic, name_of(topic, page), said.split("\n")[0].strip(), written,
        decided=[n for n in newest if items.kind(n) in (items.DECISION, items.DECIDED) and not items.is_ruled_out(n)],
        open=[n for n in newest if items.is_open(n)],
        review=[a for a in flagged if state.flagged(a) != OLD],
        old=[a for a in flagged if state.flagged(a) == OLD],
        new=[n for n in newest if str(n.metadata.get("created") or "") > since and n.metadata.get("by") != me],
        last=max([written, *(stamp(n) for n in current)]),
        weeks=[sum(1 for n in current if week(n, back)) for back in reversed(range(WEEKS))],
        size=len(current))


# What an entry to review rests under, most to look at first: the order is what rests on it, never a score
CONCERNS = ("decision", "open", "merged", "check", "old")


@dataclass
class Entry:
    """One line of To review: a change, or an item, and why; what is to review because of it, and what it rests
    under (`CONCERNS`); the first line the change took out and put in, when it is a change of text."""
    mark: str
    what: str
    why: str
    address: str
    concern: str = "check"
    affects: list[str] = field(default_factory=list)
    was: str = ""
    now: str = ""


def concern_of(nodes: list[Node | None], flag: str = "") -> str:
    """What rests on it, as `CONCERNS` names it: a current decision first, then open work."""
    if flag == MERGED:
        return "merged"
    found = [n for n in nodes if n is not None]
    if any(items.kind(n) in (items.DECISION, items.DECIDED) and not items.is_ruled_out(n) for n in found):
        return "decision"
    if any(items.is_open(n) for n in found):
        return "open"
    return "old" if flag == OLD else "check"


def first_change(diffs: list[str]) -> tuple[str, str]:
    """The first line a change took out and the first it put in: what a person reads first of it."""
    lines = [line for diff in diffs for line in diff.splitlines() if not line.startswith(("---", "+++", "@@"))]
    pick = lambda mark: next((line[1:].strip(" -*•") for line in lines if line.startswith(mark) and line[1:].strip()), "")  # noqa: E731
    return _plain(pick("-")), _plain(pick("+"))


def _plain(text: str) -> str:
    """A line of markdown as words: its heading, emphasis and code marks off."""
    return re.sub(r"\*\*|__|`", "", re.sub(r"^#+\s+", "", text))


def said(name: str, dep: deps.Dependency) -> str:
    """What happened to what it is based on: "fares.md", "hive/cli.py moved to hive/cli/main.py and changed"."""
    label = dep.label()
    return name if label == deps.LABEL[deps.CHANGED] else f"{name} {label}"


def getting_old(node: Node | None) -> str:
    made = age(str(node.metadata.get("created") or "")) if node else ""
    return f"{WORDS[OLD]}: written {made}" if made else WORDS[OLD]


def merged(node: Node | None) -> str:
    """What a merge kept two versions of: "two versions kept by a merge: title, text"."""
    records = node.metadata.get("x-hive-merged") if node else None
    keys = [str(r.get("key")) for r in records if isinstance(r, dict)] if isinstance(records, list) else []
    return WORDS[MERGED] + (f": {', '.join(dict.fromkeys(keys))}" if keys else "") + " · read it, then keep it"


def why(names: Names, state: Review, address: str, name: Callable[[Names, str], str] | None = None) -> str:
    """Why it is to review: "source changed: fares.md", "after Itinerary", "getting old: written 3 months ago"."""
    flag = state.flagged(address)
    if flag == MERGED:
        return merged(names.by_address.get(address))
    if flag == AFTER:
        return "after " + ", ".join(short(names.title(a), 40) for a in sorted(state.roots(address)))
    if flag == OLD:
        return getting_old(names.by_address.get(address))
    name = name or named
    changes = "; ".join(sorted({said(name(names, dep.target), dep) for dep in state.what_changed(address)}))
    return f"{WORDS[CHANGED]}: {short(changes, 80)}" if changes else WORDS.get(flag, flag)


def to_review(selected: list[Node], names: Names, state: Review) -> list[Entry]:
    """What is to review, one line each: a change several items are based on is one, with all of them; the ones
    a decision rests on first, then open work, then two versions kept; more of them first, within each."""
    shown = state.causes([n.address for n in selected])
    groups = state.groups(shown)
    node = names.by_address.get
    out: list[Entry] = []
    for cause, roots in groups.items():
        found = [dep for a in roots for dep in state.what_changed(a) if state.cause_of(dep) == cause]
        label = found[0].label() if found else deps.LABEL[deps.CHANGED]
        affects = [*roots, *sorted({w for a in roots for w in state.behind(a)} - set(roots))]
        out.append(Entry("!", named(names, cause), f"{label} · {based_on_it(len(roots))}", cause,
                         concern_of([node(a) for a in affects]), affects, *first_change([d.diff for d in found])))
    grouped = {a for roots in groups.values() for a in roots}
    for address in shown:
        if address not in grouped:
            flag = state.flagged(address)
            affects = [address, *state.behind(address)]
            out.append(Entry("⏱" if flag == OLD else "!", names.title(address), why(names, state, address), address,
                             concern_of([node(a) for a in affects], flag), affects,
                             *first_change([d.diff for d in state.what_changed(address)])))
    out.sort(key=lambda e: (CONCERNS.index(e.concern), -len(e.affects)))
    return out


def target_name(names: Names, target: str) -> str:
    return target[len(evidence.PREFIX):] if evidence.is_target(target) else names.title(target)


def named(names: Names, target: str) -> str:
    """What changed, short: an item in another hive by its name there and the hive's."""
    said = target_name(names, target)
    if remote.is_external(target) and ":" in said and "://" not in said:
        hive, _, address = said.partition(":")
        return f"{address.rstrip('/').rsplit('/', 1)[-1]} ({hive})"
    return said


@dataclass
class Change:
    """One thing that came of the work: its line, the items it is about, and what was recorded of it."""
    mark: str
    text: str
    topic: str = ""
    address: str = ""
    when: str = ""
    action: str = ""
    who: str = ""
    items: list[str] = field(default_factory=list)
    result: str = ""

    @property
    def outcome(self) -> bool:
        """A decision, a to-do done or a lead ruled out: what the work came to, not what it touched."""
        return self.action in OUTCOMES


OUTCOMES = ("decided", "closed", "ruled out")
ORDER = (*OUTCOMES, "added", "kept", "changed")  # what came of it first, what it touched after


_DONE = {"added": "+", "decided": "✓", "closed": "✓", "ruled out": "✗", "kept": "✓", "changed": "·"}


def _action(subject: str, node: Node | None, cutoff: str) -> str:
    verb = subject.partition(":")[0]
    if node is None:  # gone since: nothing to show of it
        return ""
    if verb == "keep":
        return "kept"
    if str(node.metadata.get("done") or "") > cutoff and verb not in ("add", "note", "todo"):
        return "ruled out" if items.is_ruled_out(node) else "decided" if items.kind(node) == items.DECIDED else "closed"
    return "added" if str(node.metadata.get("created") or "") > cutoff else "changed"


def _kinds(nodes: list[Node]) -> str:
    """How many of what: "a finding", "3 findings and 2 notes", "8 notes"."""
    counts: dict[str, int] = {}
    for node in nodes:
        word = KINDS.get(items.kind(node), "note")
        counts[word] = counts.get(word, 0) + 1
    if len(counts) > 2:
        return f"{len(nodes)} notes"
    return " and ".join(f"{n} {word}s" if n != 1 else f"a {word}" for word, n in sorted(counts.items(), key=lambda p: -p[1]))


ASSISTANTS = {"claude-code": "Claude Code", "claude": "Claude", "codex": "Codex", "cursor": "Cursor", "agent": "An assistant"}


def actor(who: str) -> str:
    """Who as people read it, without a version: a person by name, Claude Code for claude-code/2.1."""
    if not who:
        return "someone"
    name = okf.shown(who)
    if okf.is_human(who) or ":" in name:
        return name
    name = name.split("/")[0]
    return ASSISTANTS.get(name, name.replace("-", " ").title())


def changes(root: Path, nodes: list[Node], names: Names, state: Review, cutoff: str, me: str,
            visit: Visit | None) -> list[Change]:
    """What changed after a moment, newest first: what others did (grouped by who, what and where), your own
    decisions, and what changed in other hives since the visit."""
    by_address = {n.address: n for n in nodes}
    seen: dict[tuple[str, str], tuple[str, str]] = {}  # (who, address) → (action, when)
    for when, subject, who, files in git.since(root, cutoff):
        when = _at(when).astimezone(UTC).isoformat().replace("+00:00", "Z")
        if subject.startswith("pin:"):
            continue
        for file in files:
            address = file.removesuffix(".md")
            if not file.endswith(".md") or address in ("index", "log"):
                continue
            node = by_address.get(address)
            action = _action(subject, node, cutoff)
            by = str(node.metadata.get("by") or who) if node and action == "added" else who  # who wrote it
            if action and (actor(by) != actor(me) or action == "decided"):  # me in any version of it
                seen.setdefault((by, address), (action, when))  # the newest commit says what came of it
    groups: dict[tuple[str, str, str], list[tuple[str, str]]] = {}
    for (who, address), (action, when) in seen.items():
        node = by_address.get(address)
        if node is None or node.kind == "topic":
            continue
        groups.setdefault((who, address if action == "decided" else topics.topic_of(address).split("/")[0], action),
                          []).append((address, when))
    out: list[Change] = []
    for (who, where, action), found in groups.items():
        latest = max(when for _, when in found)
        if action == "decided":
            person = "You" if who == me else actor(who)
            result = str(by_address[where].metadata.get("result") or by_address[where].title)
            out.append(Change("✓", f"{person} decided: {short(result, 60)}", topics.topic_of(where), where, latest,
                              action, who, [where], result))
            continue
        members = [by_address[a] for a, _ in found]
        told = [m for m in members if action in OUTCOMES and m.metadata.get("result")]
        for one in told:  # a to-do done or a lead ruled out says what came of it, each its own line
            result = str(one.metadata["result"])
            verb = "finished" if action == "closed" else action
            out.append(Change(_DONE[action], f"{actor(who)} {verb} “{short(one.title, 40)}”: {short(result, 50)}",
                              topics.topic_of(one.address), one.address,
                              max(when for a, when in found if a == one.address), action, who, [one.address], result))
        members = [m for m in members if m not in told]
        if not members:
            continue
        what = f"“{short(members[0].title, 50)}”" if len(members) == 1 else _kinds(members)
        place = f" in {where}/" if where else ""
        out.append(Change(_DONE[action], f"{actor(who)} {action} {what}{place}", where,
                          members[0].address if len(members) == 1 else "", latest, action, who,
                          [m.address for m in members]))
    out.sort(key=lambda c: c.when, reverse=True)
    out.sort(key=lambda c: ORDER.index(c.action))
    before = set(visit.causes) if visit else set()
    for cause, roots in _elsewhere(state, nodes).items():
        if cause not in before:
            out.append(Change("!", f"Another hive changed {short(named(names, cause), 50)} · {based_on_it(len(roots))}",
                              "", cause, action="elsewhere", items=sorted(roots)))
    return out


def _elsewhere(state: Review, nodes: list[Node]) -> dict[str, list[str]]:
    """What changed in other hives, each with the items here to review because of it."""
    found: dict[str, list[str]] = {}
    for node in nodes:
        for dep in state.what_changed(node.address) if node.address in state.changed else []:
            if remote.is_external(dep.target):
                found.setdefault(state.cause_of(dep), []).append(node.address)
    return found


def elsewhere(state: Review, nodes: list[Node]) -> list[str]:
    return sorted(_elsewhere(state, nodes))


@dataclass
class Where:
    date: str
    review: list[Entry]
    since: str  # "Since you were here · Thursday", or "This week"
    cutoff: str  # the moment it is since
    changes: list[Change]
    topics: list[Status]
    quiet: list[Status]
    inbox: int
    todo: int
    read: int
    visit: Visit | None = None


def last_change(root: Path, who: str) -> str:
    """When this agent (any version of it) last changed the hive: what is new to it is what came after."""
    name = actor(who)
    return next((_at(when).astimezone(UTC).isoformat().replace("+00:00", "Z")
                 for when, by in git.written_by(root) if by and actor(by) == name), "")


def cutoff_of(visit: Visit | None) -> str:
    """What is new is what came after this: the visit before this one, else a week ago."""
    return visit.at if visit else (_at(now()) - timedelta(weeks=1)).isoformat().replace("+00:00", "Z")


def build(root: Path, nodes: list[Node], state: Review, me: str, visit: Visit | None, since: str = "") -> Where:
    """Home for `me`: what is new since their visit (a person), or since `since` (an agent's last change)."""
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    pages = [n for n in nodes if topics.is_page(n)]
    cutoff = since or cutoff_of(visit)
    label = (f"Since your last change here · {day_of(since)}" if since
             else f"Since you were here · {day_of(visit.at)}" if visit else "This week")
    work = [w for w in topics.lines_of_work(nodes) if w != topics.INBOX]
    def newest(found: Iterable[Status]) -> list[Status]:  # what needs you, then the newest
        return sorted(sorted(found, key=lambda s: (s.last, s.path), reverse=True), key=lambda s: s.rank)

    statuses = newest(status(root, w, nodes, state, cutoff, me, current) for w in work)
    if len(work) < 3:  # few lines of work: each with its parts, which are what to see
        statuses = [s for line in statuses for s in
                    [line, *newest(status(root, p, nodes, state, cutoff, me, current) for p in topics.parts_of(line.path, nodes))]]
    return Where(
        date=today(), review=to_review(pages + current, names, state), since=label, cutoff=cutoff,
        changes=changes(root, nodes, names, state, cutoff, me, visit),
        topics=[s for s in statuses if not s.quiet], quiet=[s for s in statuses if s.quiet],
        inbox=sum(1 for n in current if topics.inside(n.address, topics.INBOX)),
        todo=sum(1 for n in current if items.is_open(n) and not items.to_read(n)),
        read=sum(1 for n in current if items.to_read(n)), visit=visit,
    )


@dataclass
class Row:
    """One line of the block under a topic's summary: the newest of its kind, and how many more."""
    mark: str
    label: str
    text: str
    address: str = ""
    more: int = 0


def block(found: Status, names: Names, state: Review, visit: Visit | None) -> list[Row]:
    """A topic's own block, under its summary: decided, open, to review, getting old, new; one line each."""
    rows: list[Row] = []
    if found.decided:
        rows.append(Row("✓", "Decided", decision_text(found.decided[0], 90), found.decided[0].address,
                        len(found.decided) - 1))
    if found.open:
        rows.append(Row("○", "To do", short(found.open[0].title, 90), found.open[0].address, len(found.open) - 1))
    if found.review:
        first = found.review[0]
        changes = "; ".join(sorted({said(named(names, d.target), d) for d in state.what_changed(first)}))
        label = "Source changed" if state.flagged(first) == CHANGED else "To review"
        rows.append(Row("!", label, short(f"{names.title(first)}: {changes or why(names, state, first)}", 90), first,
                        len(found.review) - 1))
    if found.old:
        rows.append(Row("⏱", "Getting old", short(names.title(found.old[0]), 90), found.old[0], len(found.old) - 1))
    if found.new:
        when = f"since you were here ({day_of(visit.at)})" if visit else "this week"
        one = found.new[0]
        text = f"{short(one.title, 70)}, {when}" if len(found.new) == 1 else f"{_kinds(found.new)} {when}"
        rows.append(Row("+", "New", text, one.address if len(found.new) == 1 else ""))
    return rows
