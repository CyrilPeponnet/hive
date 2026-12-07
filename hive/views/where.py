"""Where we are: what needs you, what changed since you were here, and each topic as it stands.

Built from the items only, nothing invented: a topic's line is its latest decision, what is open, what is
to check or to refresh and what is new. The terminal, the browser and an agent read the same.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hive.core import git, okf
from hive.core.store import Node, now
from hive.core.visits import Visit
from hive.model import items, topics
from hive.tracking import evidence, remote
from hive.tracking.review import TO_REFRESH, WAITS, Review
from hive.views.lines import Names, age, short

SHOWN = 5  # needs and changes: then "+N more"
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
    check: list[str] = field(default_factory=list)
    refresh: list[str] = field(default_factory=list)
    new: list[Node] = field(default_factory=list)
    last: str = ""
    weeks: list[int] = field(default_factory=list)
    size: int = 0

    @property
    def quiet(self) -> bool:
        return not (self.open or self.check or self.refresh or self.new)

    def marks(self, width: int = 78) -> list[tuple[str, str]]:
        """The built line: (mark, words); the latest decision takes the room the counts leave."""
        counts = [(mark, f"{len(many)} {word}") for mark, many, word in (
            ("○", self.open, "open"), ("!", self.check, "to check"), ("⏱", self.refresh, "to refresh"),
            ("+", self.new, "new")) if many]
        room = width - sum(len(words) + 5 for _, words in counts) - 2
        return ([("✓", decision_text(self.decided[0], max(20, room)))] if self.decided else []) + counts

    def line(self, width: int = 78) -> str:
        return " · ".join(f"{mark} {words}" for mark, words in self.marks(width))


def status(root: Path, topic: str, nodes: list[Node], state: Review, since: str, me: str = "") -> Status:
    current = [n for n in items.current(nodes) if n.kind != "topic" and topics.under(n.address, topic)]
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
        check=[a for a in flagged if state.flagged(a) != TO_REFRESH],
        refresh=[a for a in flagged if state.flagged(a) == TO_REFRESH],
        new=[n for n in newest if str(n.metadata.get("created") or "") > since and n.metadata.get("by") != me],
        last=max([written, *(stamp(n) for n in current)]),
        weeks=[sum(1 for n in current if week(n, back)) for back in reversed(range(WEEKS))],
        size=len(current))


@dataclass
class Need:
    mark: str
    what: str
    why: str
    address: str


def needs(selected: list[Node], names: Names, state: Review) -> list[Need]:
    """What needs you, one line each: a change several items rest on is one."""
    shown = state.causes([n.address for n in selected])
    groups = state.groups(shown)
    out: list[Need] = []
    for cause, roots in groups.items():
        found = [dep for a in roots for dep in state.changed(a) if state.cause_of(dep) == cause]
        said = found[0].label() if found else "changed"
        out.append(Need("!", named(names, cause), f"{said} · {len(roots)} items rest on it", cause))
    grouped = {a for roots in groups.values() for a in roots}
    for address in shown:
        if address in grouped:
            continue
        node = names.by_address.get(address)
        flag = state.flagged(address)
        if flag == TO_REFRESH:
            made = age(str(node.metadata.get("created") or "")) if node else ""
            why = f"to refresh, {made.replace(' ago', ' old')}" if made else "to refresh"
        elif flag == WAITS:
            why = "waits on " + ", ".join(short(names.title(a), 40) for a in sorted(state.roots(address)))
        else:
            why = "; ".join(sorted({f"{named(names, dep.target)} {dep.label()}" for dep in state.changed(address)})) or flag
        out.append(Need("⏱" if flag == TO_REFRESH else "!", names.title(address), why, address))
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
    mark: str
    text: str
    topic: str = ""
    address: str = ""
    when: str = ""


_DONE = {"added": "+", "decided": "✓", "closed": "✓", "ruled out": "✗", "checked": "✓", "changed": "·"}


def _action(subject: str, node: Node | None, after: str) -> str:
    verb = subject.partition(":")[0]
    if node is None:  # gone since: nothing to show of it
        return ""
    if verb == "check":
        return "checked"
    if str(node.metadata.get("done") or "") > after and verb not in ("add", "note", "todo"):
        return "ruled out" if items.is_ruled_out(node) else "decided" if items.kind(node) == items.DECIDED else "closed"
    return "added" if str(node.metadata.get("created") or "") > after else "changed"


def _kinds(nodes: list[Node]) -> str:
    """How many of what: "a finding", "3 findings and 2 notes", "8 items"."""
    counts: dict[str, int] = {}
    for node in nodes:
        word = KINDS.get(items.kind(node), "item")
        counts[word] = counts.get(word, 0) + 1
    if len(counts) > 2:
        return f"{len(nodes)} items"
    return " and ".join(f"{n} {word}s" if n != 1 else f"a {word}" for word, n in sorted(counts.items(), key=lambda p: -p[1]))


def actor(who: str) -> str:
    """Who as people read it, without a version: claude-code, not claude-code/2.1."""
    return okf.shown(who).split("/")[0] if who else "someone"


def changes(root: Path, nodes: list[Node], names: Names, state: Review, after: str, me: str,
            visit: Visit | None) -> list[Change]:
    """What changed after a moment, newest first: what others did (grouped by who, what and where), your own
    decisions, and what changed in other hives since the visit."""
    by_address = {n.address: n for n in nodes}
    seen: dict[tuple[str, str], tuple[str, str]] = {}  # (who, address) → (action, when)
    for when, subject, who, files in git.since(root, after):
        when = _at(when).astimezone(UTC).isoformat().replace("+00:00", "Z")
        if subject.startswith("pin:"):
            continue
        for file in files:
            address = file.removesuffix(".md")
            if not file.endswith(".md") or address in ("index", "log"):
                continue
            node = by_address.get(address)
            action = _action(subject, node, after)
            by = str(node.metadata.get("by") or who) if node and action == "added" else who  # who wrote it
            if action and (by != me or action == "decided"):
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
            out.append(Change("✓", f"{person} decided: {short(str(by_address[where].metadata.get('result') or by_address[where].title), 60)}",
                              topics.topic_of(where), where, latest))
            continue
        members = [by_address[a] for a, _ in found]
        what = f"“{short(members[0].title, 50)}”" if len(members) == 1 else _kinds(members)
        place = f" in {where}/" if where else ""
        out.append(Change(_DONE[action], f"{actor(who)} {action} {what}{place}", where,
                          members[0].address if len(members) == 1 else "", latest))
    out.sort(key=lambda c: c.when, reverse=True)
    before = set(visit.causes) if visit else set()
    for cause, roots in _elsewhere(state, nodes).items():
        if cause not in before:
            out.append(Change("!", f"Another hive changed {short(named(names, cause), 50)} · "
                                   f"{len(roots)} item{'s' * (len(roots) != 1)} rest{'s' * (len(roots) == 1)} on it",
                              "", cause))
    return out


def _elsewhere(state: Review, nodes: list[Node]) -> dict[str, list[str]]:
    """What changed in other hives, each with the items here to check because of it."""
    found: dict[str, list[str]] = {}
    for node in nodes:
        for dep in state.changed(node.address) if node.address in state.needs else []:
            if remote.is_external(dep.target):
                found.setdefault(state.cause_of(dep), []).append(node.address)
    return found


def elsewhere(state: Review, nodes: list[Node]) -> list[str]:
    return sorted(_elsewhere(state, nodes))


@dataclass
class Where:
    date: str
    needs: list[Need]
    since: str  # "Since you were here · Thursday", or "This week"
    after: str
    changes: list[Change]
    topics: list[Status]
    quiet: list[Status]
    inbox: int
    todo: int
    read: int
    visit: Visit | None = None


def after_of(visit: Visit | None) -> str:
    """What is new is what came after this: the visit before this one, else a week ago."""
    return visit.at if visit else (_at(now()) - timedelta(weeks=1)).isoformat().replace("+00:00", "Z")


def build(root: Path, nodes: list[Node], state: Review, me: str, visit: Visit | None) -> Where:
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    pages = [n for n in nodes if topics.is_page(n)]
    after = after_of(visit)
    label = f"Since you were here · {day_of(visit.at)}" if visit else "This week"
    work = [w for w in topics.lines_of_work(nodes) if w != topics.INBOX]
    newest = lambda found: sorted(found, key=lambda s: (s.last, s.path), reverse=True)  # noqa: E731
    statuses = newest(status(root, w, nodes, state, after, me) for w in work)
    if len(work) < 3:  # few lines of work: each with its parts, which are what to see
        statuses = [s for line in statuses for s in
                    [line, *newest(status(root, p, nodes, state, after, me) for p in topics.parts_of(line.path, nodes))]]
    return Where(
        date=today(), needs=needs(pages + current, names, state), since=label, after=after,
        changes=changes(root, nodes, names, state, after, me, visit),
        topics=[s for s in statuses if not s.quiet], quiet=[s for s in statuses if s.quiet],
        inbox=sum(1 for n in current if topics.inside(n.address, topics.INBOX)),
        todo=sum(1 for n in current if items.is_open(n) and not items.to_read(n)),
        read=sum(1 for n in current if items.to_read(n)), visit=visit,
    )


@dataclass
class Row:
    """One line of a topic's "where things stand" block: the newest of its kind, and how many more."""
    mark: str
    label: str
    text: str
    address: str = ""
    more: int = 0


def block(found: Status, names: Names, state: Review, visit: Visit | None) -> list[Row]:
    """A topic's own block, under its sentence: decided, open, changed, to refresh, new; one line each."""
    rows: list[Row] = []
    if found.decided:
        rows.append(Row("✓", "Decided", decision_text(found.decided[0], 90), found.decided[0].address,
                        len(found.decided) - 1))
    if found.open:
        rows.append(Row("○", "Open", short(found.open[0].title, 90), found.open[0].address, len(found.open) - 1))
    if found.check:
        first = found.check[0]
        said = "; ".join(sorted({f"{named(names, d.target)} {d.label()}" for d in state.changed(first)}))
        rows.append(Row("!", "Changed", short(f"{names.title(first)}: {said or state.flagged(first)}", 90), first,
                        len(found.check) - 1))
    if found.refresh:
        rows.append(Row("⏱", "To refresh", short(names.title(found.refresh[0]), 90), found.refresh[0],
                        len(found.refresh) - 1))
    if found.new:
        when = f"since you were here ({day_of(visit.at)})" if visit else "this week"
        one = found.new[0]
        text = f"{short(one.title, 70)}, {when}" if len(found.new) == 1 else f"{_kinds(found.new)} {when}"
        rows.append(Row("+", "New", text, one.address if len(found.new) == 1 else ""))
    return rows
