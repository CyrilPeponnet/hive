"""hive check: what needs you, then what to tidy up."""

from dataclasses import dataclass
from pathlib import Path

from hive.core.store import iter_nodes
from hive.model import items, places
from hive.tracking import deps
from hive.tracking.review import review
from hive.views.lines import Names, age, short
from hive.views.page import CAP, group_of, needs_lines


@dataclass
class Check:
    text: str
    needs: int


def check(root: Path, place: str = "", diff: bool = False, budget: int = 0) -> Check:
    nodes = iter_nodes(root)
    state = review(root, nodes)
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "place"]
    flaggable = [n for n in items.current(nodes) if n.kind == "place"] + current
    if place:
        flaggable.sort(key=lambda n: not places.under(n.address, place))
    needs = needs_lines(flaggable, names, state)
    count = len(needs)
    if diff:
        detailed = []
        shown = set(state.causes([n.address for n in flaggable]))
        for row, node in zip(needs, [n for n in flaggable if n.address in shown], strict=True):
            detailed.append(row)
            for dep in state.for_item(node.address):
                detailed += [f"    {text}" for text in dep.diff.splitlines() if dep.state != deps.FRESH]
        needs = detailed
    tidy = [f"· {short(names.title(a))} {names.ref(a)} has no source: {why}" for a, why in state.unsourced.items()]
    for work in places.all_places(nodes):
        page = places.page(root, work)
        if page is None or not page.content.strip():
            continue
        stamp = str(page.metadata.get("created") or "")
        later = sum(1 for n in current if places.under(n.address, work)
                    and max(str(n.metadata.get("created") or ""), str(n.metadata.get("done") or "")) > stamp)
        if later >= 5:
            tidy.append(f"· {work}/ where things stand is {age(stamp)}, {later} changes since: hive edit {work}/ \"…\"")
    for work in places.all_places(nodes):
        groups: dict[str, int] = {}
        for node in current:
            if places.inside(node.address, work):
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
