"""hive review: what is to review, then what to clean up."""

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from hive.core.commands import AGENT, command
from hive.core.store import iter_nodes
from hive.model import items, topics
from hive.tracking import evidence
from hive.tracking.review import Review, review
from hive.views.home import UP_TO_DATE
from hive.views.lines import Names, titled
from hive.views.page import CAP, TO_REVIEW, entries, group_of, review_lines, target_name
from hive.views.recall import brief

# A date in what an item says, and a file it cites changed: a run's results, what was built, true then
DATED = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\b")
CLEAN_UP = "Clean up"


@dataclass
class Listing:
    text: str
    count: int  # the entries to review
    data: dict[str, object] = field(default_factory=dict)  # the same for a program


def quiet_lines(addresses: list[str], names: Names, state: Review, diff: bool = False) -> list[str]:
    """The items changed only elsewhere in a whole file they cite, each with what it names."""
    rows = []
    for address in addresses:
        files = ", ".join(sorted({target_name(names, dep.target) for dep in state.what_changed(address)}))
        rows.append(f"· {titled(names.title(address))} {names.ref(address)}: {files} changed, "
                    f"{state.elsewhere[address]}")
        if diff:
            rows += [f"    {text}" for dep in state.what_changed(address) for text in dep.diff.splitlines()]
    return rows


@dataclass
class Cleanup:
    """One thing to clean up: an item whose source is unknown (`address`, why in `said`), a group that
    overflows (`topic`, `group`, `count`), pins over the budget (`count`), or one note in several files
    (`address`, every file in `said`)."""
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
    groups: dict[str, Counter[str]] = {}  # each topic's notes by group, in one pass
    for node in current:
        groups.setdefault(topics.topic_of(node.address), Counter())[group_of(node, nodes)] += 1
    out += [Cleanup("overflow", topic=work, group=name, count=count) for work in topics.all_topics(nodes)
            for name, count in groups.get(work, Counter()).items()
            if name in ("To do", "Findings", "Notes") and count > 3 * CAP]
    files: dict[str, list[str]] = {}
    for node in nodes:
        if node.metadata.get("handle"):
            files.setdefault(str(node.metadata["handle"]), []).append(node.address)
    out += [Cleanup("twice", address=where[0], count=len(where), said=", ".join(f"{a}.md" for a in where))
            for where in files.values() if len(where) > 1]
    pins = [n for n in current if n.pinned]
    if budget and sum(len(n.content) for n in pins) > budget // 2:
        out.append(Cleanup("pins", count=len(pins)))
    return out


def cleanup_line(c: Cleanup, names: Names) -> str:
    if c.kind == "source":
        return f"· {titled(names.title(c.address))} {names.ref(c.address)} source unknown · {c.said}"
    if c.kind == "twice":
        return (f"· {titled(names.title(c.address))} is in {c.count} files ({c.said}): a change reaches one of them;"
                f" keep the right one and delete the others, {command('delete', 'PATH')}")
    if c.kind == "overflow":
        return f"· {c.topic}/ {c.count} {c.group.lower()}: too many to read in one go, split some into a sub-topic"
    return f"· {c.count} pinned: every assistant reads them in full first, and they no longer fit; unpin the ones not true everywhere"


def _urgent(rows: list[str], most: int, room: int) -> tuple[list[str], int]:
    """The entries most to review first, a changed source before what is only getting old: as many as `most` and
    `room` allow, and how many are left out."""
    groups: list[list[str]] = []
    for row in rows:
        if row.startswith(" ") and groups:
            groups[-1].append(row)
        else:
            groups.append([row])
    groups.sort(key=lambda group: group[0].startswith("⏱"))
    kept: list[list[str]] = []
    used = 0
    for group in groups:
        size = sum(len(row) + 3 for row in group)
        if (most and len(kept) >= most) or (room and kept and used + size > room):
            break
        kept.append(group)
        used += size
    return [row for group in kept for row in group], len(groups) - len(kept)


def listing(root: Path, topic: str = "", diff: bool = False, budget: int = 0, elsewhere: bool = False,
            only: bool = False, most: int = 0, room: int = 0) -> Listing:
    """What is under `topic` first, or (`only`) nothing else; with `most` or `room` (characters), only that many, the
    most urgent first, and how many more."""
    nodes = iter_nodes(root)
    state = review(root, nodes)
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    flaggable = [n for n in items.current(nodes) if n.kind == "topic"] + current
    if topic and only:
        flaggable = [n for n in flaggable if topics.under(n.address, topic)]
    elif topic:
        flaggable.sort(key=lambda n: not topics.under(n.address, topic))
    quiet = [n.address for n in flaggable if n.address in state.elsewhere]
    if elsewhere:
        rows = quiet_lines(quiet, names, state, diff)
        return Listing("\n".join(["Changed elsewhere in the file they cite", *[f"  {r}" for r in rows]]) if rows
                       else "Nothing changed elsewhere in a file it cites.", 0,
                       {"elsewhere": [brief(n, names, state) for n in flaggable if n.address in state.elsewhere]})
    rows = review_lines(flaggable, names, state, diff)
    count = entries(rows)
    if most or room:
        rows, left = _urgent(rows, most, room)
        if left:
            rows.append(f"… {left} more: {command('review', full=True)} shows them all, or topic= one topic")
    dated = [names.ref(a).strip("[]") for a in dated_ones(flaggable, state)]
    if dated:
        rows.append(f"? {len(dated)} say{'s' * (len(dated) == 1)} a date, maybe true then "
                    f"({', '.join(dated[:6])}{', …' * (len(dated) > 6)}): {command('keep', dated[0], snapshot=True)} "
                    "stops one flagging")
    to_clean = [c for c in cleanup(root, nodes, state, budget)
                if not (topic and only) or topics.under(c.address or f"{c.topic}/", topic)]
    cleaning = [cleanup_line(c, names) for c in to_clean]
    calm = (f"{len(quiet)} changed elsewhere in the file they cite, nothing they name"
            + ("" if AGENT.get() else f": {command('review', elsewhere=True)}") if quiet else "")
    if rows:
        out = [f"{TO_REVIEW} · {count}", *[f"  {row}" for row in rows], *([f"  · {calm}"] if calm else [])]
    else:
        out = [UP_TO_DATE + (f"; {calm}" if calm else "")]
    if cleaning:
        out += ["", CLEAN_UP, *[f"  {row}" for row in cleaning]]
    return Listing("\n".join(out), count, {
        "to_review": [brief(n, names, state) for n in flaggable if state.flagged(n.address)],
        "clean_up": [{"kind": c.kind, "id": names.ids.get(c.address, ""), "said": cleanup_line(c, names).removeprefix("· ")} for c in to_clean]})
