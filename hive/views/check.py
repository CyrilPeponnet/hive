"""hive check: what needs you, then what to tidy up."""

import re
from dataclasses import dataclass
from pathlib import Path

from hive.core.store import iter_nodes
from hive.model import items, topics
from hive.tracking import evidence
from hive.tracking.review import review
from hive.views.lines import Names, age, short
from hive.views.page import CAP, entries, group_of, needs_lines

# A date in what an item says, and a file it cites changed: a run's results, what was built, a record of what was
DATED = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\b")


@dataclass
class Check:
    text: str
    needs: int


def check(root: Path, topic: str = "", diff: bool = False, budget: int = 0) -> Check:
    nodes = iter_nodes(root)
    state = review(root, nodes)
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    flaggable = [n for n in items.current(nodes) if n.kind == "topic"] + current
    if topic:
        flaggable.sort(key=lambda n: not topics.under(n.address, topic))
    needs = needs_lines(flaggable, names, state, diff)
    count = entries(needs)
    dated = [names.ref(n.address).strip("[]") for n in flaggable
             if DATED.search(f"{n.title}\n{n.content}")
             and any(evidence.is_target(dep.target) for dep in state.changed(n.address))]
    if dated:
        needs.append(f"? {len(dated)} {'is' if len(dated) == 1 else 'are'} dated, maybe a record of what was "
                     f"({', '.join(dated[:6])}{', …' * (len(dated) > 6)}): hive check {dated[0]} --record \"why\" "
                     "stops one flagging")
    tidy = [f"· {short(names.title(a))} {names.ref(a)} has no source: {why}" for a, why in state.unsourced.items()]
    for work in topics.all_topics(nodes):
        page = topics.page(root, work)
        if page is None or not page.content.strip():
            continue
        stamp = str(page.metadata.get("created") or "")
        later = sum(1 for n in current if topics.under(n.address, work)
                    and max(str(n.metadata.get("created") or ""), str(n.metadata.get("done") or "")) > stamp)
        if later >= 5:
            tidy.append(f"· {work}/ where things stand is {age(stamp)}, {later} changes since: hive edit {work}/ \"…\"")
    for work in topics.all_topics(nodes):
        groups: dict[str, int] = {}
        for node in current:
            if topics.inside(node.address, work):
                name = group_of(node, nodes)
                groups[name] = groups.get(name, 0) + 1
        tidy += [f"· {work}/ {name}: {count} lines, more than {CAP} show: make a sub-topic?"
                 for name, count in groups.items() if name in ("To do", "Findings", "Notes") and count > 3 * CAP]
    pins = [n for n in current if n.pinned]
    if budget and sum(len(n.content) for n in pins) > budget // 2:
        tidy.append(f"· {len(pins)} pinned: they no longer fit in full; unpin what does not hold everywhere")
    out = []
    if needs:
        out += ["Needs you", *[f"  {row}" for row in needs]]
    if tidy:
        out += [*([""] if out else []), "Tidy up", *[f"  {row}" for row in tidy]]
    return Check("\n".join(out) if out else "Nothing needs you.", count)
