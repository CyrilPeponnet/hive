"""hive review: what is to review, then what to clean up."""

import re
from dataclasses import dataclass
from pathlib import Path

from hive.core.store import iter_nodes
from hive.model import items, topics
from hive.tracking import evidence
from hive.tracking.review import Review, review
from hive.views.home import UP_TO_DATE
from hive.views.lines import Names, age, short
from hive.views.page import CAP, TO_REVIEW, entries, group_of, review_lines, target_name

# A date in what an item says, and a file it cites changed: a run's results, what was built, true then
DATED = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\b")
CLEAN_UP = "Clean up"


@dataclass
class Listing:
    text: str
    count: int  # the entries to review


def quiet_lines(addresses: list[str], names: Names, state: Review, diff: bool = False) -> list[str]:
    """The items changed only elsewhere in a whole file they cite, each with what it names."""
    rows = []
    for address in addresses:
        files = ", ".join(sorted({target_name(names, dep.target) for dep in state.what_changed(address)}))
        rows.append(f"· {short(names.title(address))} {names.ref(address)}: {files} changed, "
                    f"{state.elsewhere[address]}")
        if diff:
            rows += [f"    {text}" for dep in state.what_changed(address) for text in dep.diff.splitlines()]
    return rows


@dataclass
class Cleanup:
    """One thing to clean up: an item whose source is unknown (`address`), a topic whose summary is behind
    (`topic`, `count` changes since `said`), a group that overflows (`topic`, `group`, `count`), or pins over
    the budget (`count`)."""
    kind: str
    address: str = ""
    topic: str = ""
    group: str = ""
    count: int = 0
    said: str = ""


def dated_ones(flaggable: list, state: Review) -> dict[str, str]:
    """What is to review, says a date and cites a file that changed, with the date it says: maybe it was true then."""
    found = {n.address: DATED.search(f"{n.title}\n{n.content}") for n in flaggable if n.address in state.changed}
    return {a: day.group(0) for a, day in found.items()
            if day and any(evidence.is_target(dep.target) for dep in state.what_changed(a))}


def cleanup(root: Path, nodes: list, state: Review, budget: int = 0) -> list[Cleanup]:
    """What to clean up, as `hive review` lists it after what is to review."""
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    out = [Cleanup("source", address=a, said=why) for a, why in state.unknown_source.items()]
    for work in topics.all_topics(nodes):
        page = topics.page(root, work)
        if page is None or not page.content.strip():
            continue
        stamp = str(page.metadata.get("created") or "")
        later = sum(1 for n in current if topics.under(n.address, work)
                    and max(str(n.metadata.get("created") or ""), str(n.metadata.get("done") or "")) > stamp)
        if later >= 5:
            out.append(Cleanup("summary", topic=work, count=later, said=stamp))
    for work in topics.all_topics(nodes):
        groups: dict[str, int] = {}
        for node in current:
            if topics.inside(node.address, work):
                name = group_of(node, nodes)
                groups[name] = groups.get(name, 0) + 1
        out += [Cleanup("overflow", topic=work, group=name, count=count) for name, count in groups.items()
                if name in ("To do", "Findings", "Notes") and count > 3 * CAP]
    pins = [n for n in current if n.pinned]
    if budget and sum(len(n.content) for n in pins) > budget // 2:
        out.append(Cleanup("pins", count=len(pins)))
    return out


def cleanup_line(c: Cleanup, names: Names) -> str:
    if c.kind == "source":
        return f"· {short(names.title(c.address))} {names.ref(c.address)} source unknown · {c.said}"
    if c.kind == "summary":
        return f"· {c.topic}/ summary written {age(c.said)}, {c.count} changes since: hive edit {c.topic}/ \"…\""
    if c.kind == "overflow":
        return f"· {c.topic}/ {c.count} {c.group.lower()}: too many to read in one go, split some into a sub-topic"
    return f"· {c.count} pinned: every agent reads them in full first, and they no longer fit; unpin the ones not true everywhere"


def listing(root: Path, topic: str = "", diff: bool = False, budget: int = 0, elsewhere: bool = False) -> Listing:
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
        return Listing("\n".join(["Changed elsewhere in the file they cite", *[f"  {r}" for r in rows]]) if rows
                       else "Nothing changed elsewhere in a file it cites.", 0)
    rows = review_lines(flaggable, names, state, diff)
    count = entries(rows)
    dated = [names.ref(a).strip("[]") for a in dated_ones(flaggable, state)]
    if dated:
        rows.append(f"? {len(dated)} say{'s' * (len(dated) == 1)} a date, maybe true then "
                    f"({', '.join(dated[:6])}{', …' * (len(dated) > 6)}): hive keep {dated[0]} --snapshot "
                    "stops one flagging")
    cleaning = [cleanup_line(c, names) for c in cleanup(root, nodes, state, budget)]
    calm = (f"{len(quiet)} changed elsewhere in the file they cite, nothing they name: hive review --elsewhere"
            if quiet else "")
    if rows:
        out = [f"{TO_REVIEW} · {count}", *[f"  {row}" for row in rows], *([f"  · {calm}"] if calm else [])]
    else:
        out = [UP_TO_DATE + (f"; {calm}" if calm else "")]
    if cleaning:
        out += ["", CLEAN_UP, *[f"  {row}" for row in cleaning]]
    return Listing("\n".join(out), count)
