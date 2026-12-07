"""hive check: what needs you, then what to tidy up."""

import re
from dataclasses import dataclass
from pathlib import Path

from hive.core.store import iter_nodes
from hive.model import items, topics
from hive.tracking import evidence
from hive.tracking.review import Review, review
from hive.views.lines import Names, age, short
from hive.views.page import CAP, entries, group_of, needs_lines, target_name

# A date in what an item says, and a file it cites changed: a run's results, what was built, a record of what was
DATED = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\b")


@dataclass
class Check:
    text: str
    needs: int


def quiet_lines(addresses: list[str], names: Names, state: Review, diff: bool = False) -> list[str]:
    """The items changed only elsewhere in a whole file they cite, each with what it names."""
    rows = []
    for address in addresses:
        files = ", ".join(sorted({target_name(names, dep.target) for dep in state.changed(address)}))
        rows.append(f"· {short(names.title(address))} {names.ref(address)}: {files} changed, "
                    f"{state.elsewhere[address]}")
        if diff:
            rows += [f"    {text}" for dep in state.changed(address) for text in dep.diff.splitlines()]
    return rows


@dataclass
class Tidy:
    """One thing to tidy up: an item with no source (`address`), a topic whose "where things stand" is behind
    (`topic`, `count` changes since `said`), a group that overflows (`topic`, `group`, `count`), or pins over
    the budget (`count`)."""
    kind: str
    address: str = ""
    topic: str = ""
    group: str = ""
    count: int = 0
    said: str = ""


def dated_ones(flaggable: list, state: Review) -> list[str]:
    """What needs you, says a date and cites a file that changed: maybe a record of what was."""
    return [n.address for n in flaggable if n.address in state.needs and DATED.search(f"{n.title}\n{n.content}")
            and any(evidence.is_target(dep.target) for dep in state.changed(n.address))]


def tidy_up(root: Path, nodes: list, state: Review, budget: int = 0) -> list[Tidy]:
    """What to tidy up, as `hive check` lists it after what needs you."""
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    out = [Tidy("source", address=a, said=why) for a, why in state.unsourced.items()]
    for work in topics.all_topics(nodes):
        page = topics.page(root, work)
        if page is None or not page.content.strip():
            continue
        stamp = str(page.metadata.get("created") or "")
        later = sum(1 for n in current if topics.under(n.address, work)
                    and max(str(n.metadata.get("created") or ""), str(n.metadata.get("done") or "")) > stamp)
        if later >= 5:
            out.append(Tidy("stands", topic=work, count=later, said=stamp))
    for work in topics.all_topics(nodes):
        groups: dict[str, int] = {}
        for node in current:
            if topics.inside(node.address, work):
                name = group_of(node, nodes)
                groups[name] = groups.get(name, 0) + 1
        out += [Tidy("overflow", topic=work, group=name, count=count) for name, count in groups.items()
                if name in ("To do", "Findings", "Notes") and count > 3 * CAP]
    pins = [n for n in current if n.pinned]
    if budget and sum(len(n.content) for n in pins) > budget // 2:
        out.append(Tidy("pins", count=len(pins)))
    return out


def tidy_line(t: Tidy, names: Names) -> str:
    if t.kind == "source":
        return f"· {short(names.title(t.address))} {names.ref(t.address)} has no source: {t.said}"
    if t.kind == "stands":
        return f"· {t.topic}/ where things stand is {age(t.said)}, {t.count} changes since: hive edit {t.topic}/ \"…\""
    if t.kind == "overflow":
        return f"· {t.topic}/ {t.group}: {t.count} lines, more than {CAP} show: make a sub-topic?"
    return f"· {t.count} pinned: they no longer fit in full; unpin what does not hold everywhere"


def check(root: Path, topic: str = "", diff: bool = False, budget: int = 0, elsewhere: bool = False) -> Check:
    nodes = iter_nodes(root)
    state = review(root, nodes)
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    flaggable = [n for n in items.current(nodes) if n.kind == "topic"] + current
    if topic:
        flaggable.sort(key=lambda n: not topics.under(n.address, topic))
    quiet = [n.address for n in flaggable if n.address in state.elsewhere]
    if elsewhere:
        rows = quiet_lines(quiet, names, state, diff)
        return Check("\n".join(["Changed elsewhere in the file they cite", *[f"  {r}" for r in rows]]) if rows
                     else "Nothing changed elsewhere in a file it cites.", 0)
    needs = needs_lines(flaggable, names, state, diff)
    count = entries(needs)
    dated = [names.ref(a).strip("[]") for a in dated_ones(flaggable, state)]
    if dated:
        needs.append(f"? {len(dated)} {'is' if len(dated) == 1 else 'are'} dated, maybe a record of what was "
                     f"({', '.join(dated[:6])}{', …' * (len(dated) > 6)}): hive check {dated[0]} --record \"why\" "
                     "stops one flagging")
    tidy = [tidy_line(t, names) for t in tidy_up(root, nodes, state, budget)]
    out = []
    calm = (f"{len(quiet)} changed elsewhere in the file they cite, nothing they name: hive check --elsewhere"
            if quiet else "")
    if needs:
        out += ["Needs you", *[f"  {row}" for row in needs], *([f"  · {calm}"] if calm else [])]
    elif calm:
        out.append(f"Nothing needs you; {calm}")
    if tidy:
        out += [*([""] if out else []), "Tidy up", *[f"  {row}" for row in tidy]]
    return Check("\n".join(out) if out else "Nothing needs you.", count)
