"""A topic as one page, and any selection of items as the same groups: what to act on first."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hive.core import visits
from hive.core.store import HiveError, Node, iter_nodes, load, now, who
from hive.model import items, links, topics
from hive.tracking import deps, evidence
from hive.tracking.review import TO_REFRESH, WAITS, Review, review
from hive.views import where
from hive.views.lines import WIDTH, Names, age, block, columns, line, short
from hive.views.where import target_name

CAP = 10
GROUPS = ("Pinned", "To do", "To read", "Decisions", "Findings", "Notes", "Done", "Ruled out")
NEVER_CUT = ("Ruled out",)


def group_of(node: Node, nodes: list[Node]) -> str:
    kind = items.kind(node)
    if items.is_ruled_out(node):
        return "Ruled out"
    if node.pinned and not items.is_done(node):
        return "Pinned"
    if kind in (items.DECISION, items.DECIDED):
        return "Decisions"
    if items.to_read(node):
        return "To read"
    if kind == items.TODO_KIND:
        return "To do" if items.is_open(node) else "Done"
    return {items.FINDING: "Findings", items.NOTE: "Notes"}.get(kind, "")


def _stamp(node: Node) -> str:
    return max(str(node.metadata.get("created") or ""), str(node.metadata.get("done") or ""))


def since(nodes: list[Node], when: str) -> str:
    when = when.strip()
    found = re.fullmatch(r"(\d+)([hdw])", when)
    if found:
        step = {"h": timedelta(hours=1), "d": timedelta(days=1), "w": timedelta(weeks=1)}[found.group(2)]
        start = datetime.fromisoformat(now().replace("Z", "+00:00")) - int(found.group(1)) * step
        return start.isoformat().replace("+00:00", "Z")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", when):
        return when
    return _stamp(links.find_item(nodes, when))


def picker(nodes: list[Node], tags: list[str], words: list[str], after: str) -> Callable[[Node], bool]:
    wanted = [topics.slug(tag.lstrip("@")) for tag in tags]
    state = {items.TODO: items.is_open, items.DONE: items.is_done, items.RULED_OUT: items.is_ruled_out,
             items.PINNED: lambda n: n.pinned, items.UNREAD: items.to_read}
    cutoff = since(nodes, after) if after else ""
    lowered = [word.lower() for word in words]

    def keep(node: Node) -> bool:
        if any(not (state[t](node) if t in state else t in node.labels) for t in wanted):
            return False
        text = f"{node.title} {node.content} {node.metadata.get('url', '')}".lower()
        if any(word not in text for word in lowered):
            return False
        return not cutoff or _stamp(node) >= cutoff

    return keep


@dataclass
class Page:
    topic: str
    standing: str = ""
    standing_age: str = ""
    changes_since: int = 0
    stands: list[str] = field(default_factory=list)  # the block under the sentence: decided, open, changed, new
    needs: list[str] = field(default_factory=list)
    groups: dict[str, list[str]] = field(default_factory=dict)
    hidden: dict[str, int] = field(default_factory=dict)
    topics: list[str] = field(default_factory=list)

    def sections(self) -> list[tuple[str, list[str]]]:
        head: list[str] = []
        if self.topic:
            count = self.changes_since
            since = f" · {count} change{'s' * (count != 1)} since" if count else ""
            when = f"updated {self.standing_age}{since}" if self.standing_age else ""
            head = [f"{self.topic}/" + (f"{' ' * max(2, 80 - len(self.topic) - 1 - len(when))}{when}" if when else "")]
        head += [row for row in self.standing.splitlines() if row.strip()] + self.stands
        out = [("", head)] if head else []
        out.append(("Needs you", block("Needs you", self.needs)))
        more = f"hive list {self.topic}/ --all" if self.topic else "hive list --all"
        for name in GROUPS:
            rows = list(self.groups.get(name) or [])
            if self.hidden.get(name):
                rows.append(f"+{self.hidden[name]} more: {more}")
            out.append((name, block(name, rows)))
        out.append(("Topics", block("Topics", self.topics)))
        return [(name, rows) for name, rows in out if rows]

    def text(self) -> str:
        return "\n".join(row for _, rows in self.sections() for row in rows) or "Nothing here yet."


def waits_on(names: Names, waiting: list[str]) -> str:
    """Who waits on an item: named when one or two, else counted."""
    if not waiting:
        return ""
    if len(waiting) <= 2:
        return f" · {' and '.join(short(names.title(a), 40) for a in waiting)} wait{'s' * (len(waiting) == 1)} on it"
    return f" · {len(waiting)} more wait on it"


def flag_text(names: Names, state: Review, address: str) -> str:
    """Its flag with why: "to check: fares changed", "waits on Itinerary", "to refresh"."""
    flag = state.flagged(address)
    if flag == WAITS:
        return f"{flag} " + ", ".join(short(names.title(a), 40) for a in sorted(state.roots(address)))
    changed = state.changed(address) if flag != TO_REFRESH else []
    said = "; ".join(sorted({f"{target_name(names, dep.target)} {dep.label()}" for dep in changed}))
    return f"{flag}: {short(said, 80)}" if said else flag


def _diffs(deps_: list[deps.Dependency]) -> list[str]:
    seen = dict.fromkeys(dep.diff for dep in deps_ if dep.state != deps.FRESH and dep.diff)
    return [f"    {text}" for diff in seen for text in diff.splitlines()]


def cause_of(cause: str, roots: list[str], names: Names, state: Review) -> dict[str, object]:
    """One change and the items to check because of it, as the terminal and the page say it."""
    found = [dep for a in roots for dep in state.changed(a) if state.cause_of(dep) == cause]
    return {"id": cause, "name": target_name(names, cause), "said": found[0].label(), "items": roots,
            "waits": sorted({w for a in roots for w in state.waiting(a)} - set(roots)),
            "check": cause[len(evidence.PREFIX):] if evidence.is_target(cause) else cause,
            "diff": "\n".join(dict.fromkeys(dep.diff for dep in found if dep.diff))}


def _cause_rows(cause: str, roots: list[str], names: Names, state: Review, diff: bool) -> list[str]:
    """One change and every item to check because of it: said once, its items under it."""
    said = cause_of(cause, roots, names, state)
    waiting = said["waits"]
    more = f" · {len(waiting)} more wait" if waiting else ""
    rows = [f"! {said['name']} {said['said']} · {len(roots)} items rest on it{more}"]
    for address in roots:
        others = sorted({f"{target_name(names, dep.target)} {dep.label()}" for dep in state.changed(address)
                         if state.cause_of(dep) != cause})
        also = f" · also {short('; '.join(others), 60)}" if others else ""
        rows.append(f"    {short(names.title(address))} {names.ref(address)}{also}")
    return rows + ([f"    {text}" for text in str(said["diff"]).splitlines()] if diff else [])


def needs_lines(selected: list[Node], names: Names, state: Review, diff: bool = False) -> list[str]:
    """What needs you among these: an entry per change, its items under it when there are several; an
    entry's own lines start with a space."""
    rows: list[str] = []
    shown = state.causes([n.address for n in selected])
    groups = state.groups(shown)
    said: set[str] = set()
    for address in shown:
        head = f"{short(names.title(address))} {names.ref(address)}"
        if state.flagged(address) == TO_REFRESH:
            rows.append(f"⏱ {head} is to refresh")
            continue
        mine = [cause for cause, roots in groups.items() if address in roots]
        if mine:
            for cause in mine:
                if cause not in said:
                    said.add(cause)
                    rows += _cause_rows(cause, groups[cause], names, state, diff)
            continue
        rows.append(f"! {head} {flag_text(names, state, address)}" + waits_on(names, state.waiting(address)))
        if diff:
            rows += _diffs(state.for_item(address))
    return rows


def entries(rows: list[str]) -> int:
    """How many entries need you in these lines: an entry's own lines do not count."""
    return sum(1 for row in rows if not row.startswith(" "))


def build(
    root: Path, topic: str = "", tags: list[str] | None = None, words: list[str] | None = None,
    after: str = "", whole: bool = False, nodes: list[Node] | None = None, state: Review | None = None,
) -> Page:
    nodes = iter_nodes(root) if nodes is None else nodes
    state = review(root, nodes) if state is None else state
    names = Names(nodes)
    keep = picker(nodes, tags or [], words or [], after)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    filtered = bool(tags or words or after)
    if topic:
        here = [n for n in current if topics.inside(n.address, topic) and keep(n)]
        below = [n for n in current if topics.under(n.address, topic) and not topics.inside(n.address, topic)]
    else:
        here, below = [n for n in current if keep(n)] if filtered else [], []
    page = Page(topic=topic)
    if topic:
        node = topics.page(root, topic)
        page.standing = node.content.strip() if node else ""
        if node and page.standing:
            stamp = str(node.metadata.get("created") or "")
            page.standing_age = age(stamp)
            page.changes_since = sum(1 for n in current if topics.under(n.address, topic) and _stamp(n) > stamp)
    if topic and (page.standing or topics.parts_of(topic, nodes)):  # it says more than its groups below
        visit = visits.previous(root, who())
        found = where.status(root, topic, nodes, state, where.after_of(visit), who())
        page.stands = [f"{r.mark + ' ' + r.label:<{WIDTH}} {r.text}" + (f"   +{r.more} more" if r.more else "")
                       for r in where.block(found, names, state, visit)]
    pages = [n for n in nodes if topics.is_page(n) and (not topic or topics.under(n.address, topic))]
    page.needs = needs_lines(pages + here + below, names, state)
    suffix = (lambda n: f" · {topics.topic_of(n.address)}/") if not topic else (lambda n: "")
    by_group: dict[str, list[Node]] = {}
    for node in here:
        name = group_of(node, nodes)
        if name:
            by_group.setdefault(name, []).append(node)
    for name, members in by_group.items():
        members.sort(key=_stamp, reverse=True)
        shown = members if whole or name in NEVER_CUT else members[:CAP]
        page.groups[name] = [line(n, names, state) + suffix(n) for n in shown]
        if len(members) > len(shown):
            page.hidden[name] = len(members) - len(shown)
    if topic:
        for part in topics.parts_of(topic, nodes):
            inside = [n for n in current if topics.under(n.address, part)]
            flagged = len(state.causes([n.address for n in [*inside, *pages] if topics.under(n.address, part)]))
            counts = f"({len(inside)}" + (f", {flagged} need{'s' * (flagged == 1)} you" if flagged else "") + ")"
            page.topics.append(columns(part.rsplit("/", 1)[-1] + "/", topics.standing(root, part), counts, said_width=50))
    return page


def topic_text(root: Path, typed: str, **options: object) -> str:
    nodes = iter_nodes(root)
    topic = topics.resolve(nodes, typed).path
    if load(root, topics.page_address(topic)) is None and not any(topics.under(n.address, topic) for n in nodes):
        raise HiveError(f"no topic {typed}")
    return build(root, topic, nodes=nodes, **options).text()  # type: ignore[arg-type]
