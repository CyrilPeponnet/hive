"""The home, "Where we are", as text: the same for the terminal and an agent (hive/views/where.py builds it)."""

from pathlib import Path

from hive.core import visits
from hive.core.store import Node, iter_nodes, who
from hive.tracking.review import Review, review
from hive.views import where
from hive.views.lines import age, short

WIDE = 80


def _ends(left: str, right: str, width: int = WIDE) -> str:
    """A line with its end on the right."""
    gap = max(2, width - len(left) - len(right))
    return f"{left}{' ' * gap}{right}" if right else left


def _pair(what: str, why: str, width: int = 32) -> str:
    return f"{short(what, width):<{width}}  {why}" if why else short(what, width)


def look(root: Path, visit: bool = False, nodes: list[Node] | None = None, state: Review | None = None,
         me: str = "") -> where.Where:
    """Where we are; `visit`: as the person looking now, which counts as their visit."""
    nodes = iter_nodes(root) if nodes is None else nodes
    state = review(root, nodes) if state is None else state
    me = me or who()
    seen = (visits.record(root, me, where.elsewhere(state, nodes)) if visit else visits.previous(root, me))
    return where.build(root, nodes, state, me, seen)


def text(found: where.Where) -> str:
    out = [_ends("Where we are", found.date)]
    if not found.needs:
        out.append("Nothing needs you")
    else:
        out += ["", f"Needs you · {len(found.needs)}"]
        out += [f"  {n.mark} {_pair(n.what, short(n.why, WIDE - 38))}" for n in found.needs[:where.SHOWN]]
        if len(found.needs) > where.SHOWN:
            out.append(f"  +{len(found.needs) - where.SHOWN} more: hive check")
    if found.changes:
        out += ["", found.since]
        out += [f"  {c.mark} {short(c.text, WIDE - 4)}" for c in found.changes[:where.SHOWN]]
        if len(found.changes) > where.SHOWN:
            out.append(f"  +{len(found.changes) - where.SHOWN} more: hive list --since {found.after[:10]}")
    if found.topics:
        out.append("")
    for topic in found.topics[:where.TOPICS]:
        out.append(_ends(topic.name, age(topic.last)))
        if topic.sentence:
            out.append(f"  {short(topic.sentence, WIDE - 2)}")
        out.append(f"  {topic.line(WIDE - 2)}")
    hidden = found.topics[where.TOPICS:]
    if hidden:
        out.append(f"+{len(hidden)} more topics: " + ", ".join(t.path + "/" for t in hidden[:6]) + (" …" if len(hidden) > 6 else ""))
    if found.quiet:
        names = ", ".join(t.path + "/" for t in found.quiet[:6]) + (" …" if len(found.quiet) > 6 else "")
        out += ["", f"{len(found.quiet)} quiet topic{'s' * (len(found.quiet) != 1)}: {names}"]
    if found.inbox:
        out += ["", _ends(f"Inbox · {found.inbox}", "sort them: hive list inbox/")]
    return "\n".join(out)


def home(root: Path, visit: bool = False) -> str:
    nodes = iter_nodes(root)
    return text(look(root, visit, nodes)) if nodes else FIRST


# What an empty hive says: the same three steps as the browser's first visit
_STEPS = (('hive add "what you know, or need to do" my-project/', "the topic is made for you"),
          ("hive serve", "the same, in the browser"),
          ("claude mcp add --scope user hive -- hive mcp", "gives your agents the tools (any MCP client works)"))
FIRST = "\n".join(["An empty hive. Write anything; you can sort it out later.",
                    *(f"  {command:<52} {what}" for command, what in _STEPS)])
