"""A topic as one page, and any selection of items as the same groups: what to act on first."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hive.core import visits
from hive.core.commands import command, option
from hive.core.store import HiveError, Node, handles, iter_nodes, load, now, who
from hive.model import items, links, topics
from hive.model.keywords import fold
from hive.tracking import deps, evidence
from hive.tracking.review import OLD, Review, based_on_it, review
from hive.views import where
from hive.views.lines import WIDTH, Names, age, block, columns, line, short, titled
from hive.views.where import target_name

CAP = 10
PAGE = 100  # notes at a time, when a list is asked for whole
GROUPS = ("Pinned", "To do", "To read", "Decisions", "Findings", "Notes", "Done", "Ruled out")
NEVER_CUT = ("Ruled out",)
TO_REVIEW = "To review"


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


def cutoff(nodes: list[Node], when: str) -> str:
    """The moment `--since` names: 7d, a date, or when an item last changed."""
    when = when.strip()
    found = re.fullmatch(r"(\d+)([hdw])", when)
    if found:
        step = {"h": timedelta(hours=1), "d": timedelta(days=1), "w": timedelta(weeks=1)}[found.group(2)]
        start = datetime.fromisoformat(now().replace("Z", "+00:00")) - int(found.group(1)) * step
        return start.isoformat().replace("+00:00", "Z")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", when):
        return when
    return _stamp(links.find_item(nodes, when))


def has_words(text: str, words: list[str]) -> bool:
    """Every word is in the text as a word (`3` is not in `130`), in the singular or the plural."""
    low = text.lower()
    return all(_has(low, word.lower()) for word in words)


def _has(low: str, word: str) -> bool:
    if not re.fullmatch(r"\w+", word):
        return bool(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low))
    one = fold(word)
    start = one[:-1] or one  # what every form of it starts with: memor- of memory and memories
    return start in low and any(fold(found) == one for found in re.findall(rf"(?<!\w){re.escape(start)}\w*", low))


def picker(nodes: list[Node], tags: list[str], words: list[str], since: str) -> Callable[[Node], bool]:
    wanted = [topics.slug(tag.lstrip("@")) for tag in tags]
    state = {items.TODO: items.is_open, items.DONE: items.is_done, items.RULED_OUT: items.is_ruled_out,
             items.PINNED: lambda n: n.pinned, items.UNREAD: items.to_read}
    start = cutoff(nodes, since) if since else ""

    def keep(node: Node) -> bool:
        if any(not (state[t](node) if t in state else t in node.labels) for t in wanted):
            return False
        said = (node.title, node.content, *(str(node.metadata.get(key) or "") for key in ("url", "resource", "handle")))
        if words and not has_words(" ".join(said), words):
            return False
        return not start or _stamp(node) >= start

    return keep


@dataclass
class Page:
    topic: str
    summary: str = ""
    summary_age: str = ""
    block: list[str] = field(default_factory=list)  # under the summary: decided, open, to review, new
    review: list[str] = field(default_factory=list)
    groups: dict[str, list[str]] = field(default_factory=dict)
    hidden: dict[str, int] = field(default_factory=dict)
    topics: list[str] = field(default_factory=list)
    filtered: bool = False
    more: str = ""  # which of the notes these are, when they are given a page at a time

    def sections(self) -> list[tuple[str, list[str]]]:
        head: list[str] = []
        if self.topic:
            when = f"updated {self.summary_age}" if self.summary_age else ""
            head = [f"{self.topic}/" + (f"{' ' * max(2, 80 - len(self.topic) - 1 - len(when))}{when}" if when else "")]
        head += [row for row in self.summary.splitlines() if row.strip()] + self.block
        out = [("", head)] if head else []
        out.append((TO_REVIEW, block(TO_REVIEW, self.review)))
        more = f"the same with {option('all', on=True)}" if self.filtered else command("list", *[f"{self.topic}/"] * bool(self.topic), all=True)
        for name in GROUPS:
            rows = list(self.groups.get(name) or [])
            if self.hidden.get(name):
                rows.append(f"+{self.hidden[name]} more: {more}")
            out.append((name, block(name, rows)))
        out.append(("Topics", block("Topics", self.topics)))
        return [(name, rows) for name, rows in out if rows]

    def text(self) -> str:
        rows = [row for _, rows in self.sections() for row in rows]
        if self.filtered and not (self.review or self.groups):
            return f"Nothing matches in {self.topic}/ or its topics." if self.topic else "Nothing matches."
        return "\n".join(rows + ([self.more] if self.more else [])) or "Nothing here yet."


def after_it(names: Names, behind: list[str]) -> str:
    """What comes after an item to review: named when one or two, else counted."""
    if not behind:
        return ""
    if len(behind) <= 2:
        return f" · {' and '.join(short(names.title(a), 40) for a in behind)} after it"
    return f" · {len(behind)} more after it"


def why_text(names: Names, state: Review, address: str) -> str:
    """Why it is to review, with what changed named in full."""
    return where.why(names, state, address, target_name)


def _hunks(diff: str) -> str:
    """A diff without its header: two notes pinned at different versions may still see the same change."""
    return "\n".join(line for line in diff.splitlines() if not line.startswith(("--- ", "+++ ")))


def _once(diffs: list[str]) -> list[str]:
    """Each change once, however many notes saw it."""
    seen: dict[str, str] = {}
    for diff in filter(None, diffs):
        seen.setdefault(_hunks(diff), diff)
    return list(seen.values())


def _diffs(deps_: list[deps.Dependency]) -> list[str]:
    seen = _once([dep.diff for dep in deps_ if dep.state != deps.SAME])
    return [f"    {text}" for diff in seen for text in diff.splitlines()]


def cause_of(cause: str, roots: list[str], names: Names, state: Review) -> dict[str, object]:
    """One change and the items to review because of it, as the terminal and the page say it."""
    found = [dep for a in roots for dep in state.what_changed(a) if state.cause_of(dep) == cause]
    return {"id": cause, "name": target_name(names, cause), "said": found[0].label(), "items": roots,
            "after": sorted({w for a in roots for w in state.behind(a)} - set(roots)),
            "keep": cause[len(evidence.PREFIX):] if evidence.is_target(cause) else cause,
            "diff": "\n".join(_once([dep.diff for dep in found]))}


def _cause_rows(cause: str, roots: list[str], names: Names, state: Review, diff: bool) -> list[str]:
    """One change and every item to review because of it: said once, its items under it."""
    said = cause_of(cause, roots, names, state)
    behind = said["after"]
    more = f" · {len(behind)} more after it" if behind else ""
    rows = [f"! {said['name']} {said['said']} · {based_on_it(len(roots))}{more}"]
    for address in roots:
        others = sorted({where.said(target_name(names, dep.target), dep) for dep in state.what_changed(address)
                         if state.cause_of(dep) != cause})
        also = f" · also {short('; '.join(others), 60)}" if others else ""
        rows.append(f"    {titled(names.title(address))} {names.ref(address)}{also}")
    return rows + ([f"    {text}" for text in str(said["diff"]).splitlines()] if diff else [])


def review_lines(selected: list[Node], names: Names, state: Review, diff: bool = False) -> list[str]:
    """What is to review among these: an entry per change, its items under it when there are several; an
    entry's own lines start with a space."""
    rows: list[str] = []
    shown = state.causes([n.address for n in selected])
    groups = state.groups(shown)
    said: set[str] = set()
    for address in shown:
        head = f"{titled(names.title(address))} {names.ref(address)}"
        if state.flagged(address) == OLD:
            rows.append(f"⏱ {head} {why_text(names, state, address)}")
            continue
        mine = [cause for cause, roots in groups.items() if address in roots]
        if mine:
            for cause in mine:
                if cause not in said:
                    said.add(cause)
                    rows += _cause_rows(cause, groups[cause], names, state, diff)
            continue
        rows.append(f"! {head} {why_text(names, state, address)}" + after_it(names, state.behind(address)))
        if diff:
            rows += _diffs(state.for_item(address))
    return rows


def entries(rows: list[str]) -> int:
    """How many entries are to review in these lines: an entry's own lines do not count."""
    return sum(1 for row in rows if not row.startswith(" "))


def build(
    root: Path, topic: str = "", tags: list[str] | None = None, words: list[str] | None = None,
    since: str = "", whole: bool = False, nodes: list[Node] | None = None, state: Review | None = None, at: int = 0,
) -> Page:
    """A topic as it stands; or, with tags, words or since, the notes that match, in the topic and every one under it.
    `whole`: no group is cut; `at`: then this page of `PAGE` notes (from 1), 0 for all of them."""
    nodes = iter_nodes(root) if nodes is None else nodes
    state = review(root, nodes) if state is None else state
    names = Names(nodes)
    keep = picker(nodes, tags or [], words or [], since)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    filtered = bool(tags or words or since)
    if filtered or (whole and not topic):
        here, below = [n for n in current if keep(n) and (not topic or topics.under(n.address, topic))], []
    elif topic:
        here = [n for n in current if topics.inside(n.address, topic)]
        below = [n for n in current if topics.under(n.address, topic) and not topics.inside(n.address, topic)]
    else:
        here, below = [], []
    page = Page(topic=topic, filtered=filtered)
    if topic and not filtered:
        node = topics.page(root, topic)
        page.summary = node.content.strip() if node else ""
        if node and page.summary:
            stamp = str(node.metadata.get("created") or "")
            page.summary_age = age(stamp)
    if topic and not filtered and (page.summary or topics.parts_of(topic, nodes)):  # it says more than its groups below
        visit = visits.previous(root, who())
        found = where.status(root, topic, nodes, state, where.cutoff_of(visit), who())
        page.block = [f"{r.mark + ' ' + r.label:<{WIDTH}} {r.text}" + (f"   +{r.more} more" if r.more else "")
                       for r in where.block(found, names, state, visit)]
    pages = [] if filtered else [n for n in nodes if topics.is_page(n) and (not topic or topics.under(n.address, topic))]
    page.review = review_lines(pages + here + below, names, state)
    suffix = (lambda n: f" · {topics.topic_of(n.address)}/") if filtered or not topic else (lambda n: "")
    by_group: dict[str, list[Node]] = {}
    for node in here:
        name = group_of(node, nodes)
        if name:
            by_group.setdefault(name, []).append(node)
    order = {v: at for at, v in enumerate(topics.verdicts(nodes, topic))} if topic else {}
    for members in by_group.values():
        members.sort(key=_stamp, reverse=True)
        if order:  # a topic that says its verdicts lists its notes by them, in its order
            members.sort(key=lambda n: order.get(items.verdict(n), len(order)))
    if whole and at:
        by_group, page.more = _paged(by_group, at)
    for name, members in by_group.items():
        shown = members if whole or name in NEVER_CUT else members[:CAP]
        page.groups[name] = [line(n, names, state) + suffix(n) for n in shown]
        if len(members) > len(shown):
            page.hidden[name] = len(members) - len(shown)
    if topic and not filtered:
        for part in topics.parts_of(topic, nodes):
            inside = [n for n in current if topics.under(n.address, part)]
            flagged = len(state.causes([n.address for n in [*inside, *pages] if topics.under(n.address, part)]))
            counts = f"({len(inside)}" + (f", {flagged} to review" if flagged else "") + ")"
            page.topics.append(columns(part.rsplit("/", 1)[-1] + "/", topics.summary(root, part), counts, said_width=50))
    return page


def _paged(groups: dict[str, list[Node]], at: int) -> tuple[dict[str, list[Node]], str]:
    """One page of the notes, in the order they are listed, and what says where it is."""
    flat = [(name, node) for name in GROUPS for node in groups.get(name, [])]
    start = (max(at, 1) - 1) * PAGE
    out: dict[str, list[Node]] = {}
    for name, node in flat[start:start + PAGE]:
        out.setdefault(name, []).append(node)
    last = min(start + PAGE, len(flat))
    if len(flat) <= PAGE:
        return out, ""
    return out, f"({start + 1} to {last} of {len(flat)} notes" + (f": page={at + 1} for the next)" if last < len(flat) else ")")


def rows(nodes: list[Node], topic: str = "", tags: list[str] | None = None, words: list[str] | None = None,
         since: str = "") -> list[dict[str, object]]:
    """The notes picked, in the topic and every one under it, for a program."""
    keep, ids = picker(nodes, tags or [], words or [], since), handles(nodes)
    return [{"id": ids.get(n.address, ""), "address": n.address, "title": n.title, "kind": items.kind(n),
             "topic": topics.topic_of(n.address), "group": group_of(n, nodes), "tags": items.tags(n)}
            for n in items.current(nodes)
            if n.kind != "topic" and (not topic or topics.under(n.address, topic)) and keep(n)]


def data(nodes: list[Node], topic: str, tags: list[str], words: list[str], since: str, at: int = 1) -> dict[str, object]:
    """One page of `rows`, grouped as the text is, the latest first."""
    stamps = {n.address: _stamp(n) for n in nodes}
    found = sorted(rows(nodes, topic, tags, words, since), key=lambda r: stamps[str(r["address"])], reverse=True)
    found.sort(key=lambda r: GROUPS.index(str(r["group"])) if r["group"] in GROUPS else len(GROUPS))
    last = at * PAGE
    return {"topic": f"{topic}/" if topic else "", "notes": found[last - PAGE:last], "total": len(found), "page": at,
            "next_page": at + 1 if last < len(found) else None}


def topic_text(root: Path, typed: str, **options: object) -> str:
    nodes = iter_nodes(root)
    topic = topics.resolve(nodes, typed).path
    if load(root, topics.page_address(topic)) is None and not any(topics.under(n.address, topic) for n in nodes):
        raise HiveError(f"no topic {typed}")
    return build(root, topic, nodes=nodes, **options).text()  # type: ignore[arg-type]
