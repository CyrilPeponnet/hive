"""The home, "Where we are", as a person reads it in the terminal (hive/views/where.py builds it; an agent's
overview is hive/views/context.py)."""

from pathlib import Path

from hive.core import okf, visits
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
    return where.build(root, nodes, state, me, seen, "" if okf.is_human(me) else where.last_change(root, me))


UP_TO_DATE = "All up to date"


def review_rows(found: where.Where) -> list[str]:
    if not found.review:
        return [UP_TO_DATE]
    rows = [f"To review · {len(found.review)}"]
    rows += [f"  {n.mark} {_pair(n.what, short(n.why, WIDE - 38))}" for n in found.review[:where.SHOWN]]
    more = len(found.review) - where.SHOWN
    return rows + ([f"  +{more} more: hive review"] if more > 0 else [])


def changes_rows(found: where.Where) -> list[str]:
    rows = [found.since, *(f"  {c.mark} {short(c.text, WIDE - 4)}" for c in found.changes[:where.SHOWN])]
    more = len(found.changes) - where.SHOWN
    return rows + ([f"  +{more} more: hive list --since {found.cutoff[:10]}"] if more > 0 else [])


def topic_rows(topic: where.Status, path: bool = False) -> list[str]:
    """A topic in three lines: its name and age, the first line of its summary, what it holds."""
    name = f"{topic.name} · {topic.path}/" if path else topic.name
    return [_ends(name, age(topic.last)), *([f"  {short(topic.sentence, WIDE - 2)}"] if topic.sentence else []),
            f"  {topic.line(WIDE - 2)}"]


def listed(found: list[where.Status], shown: int = 6) -> str:
    return ", ".join(t.path + "/" for t in found[:shown]) + (" …" if len(found) > shown else "")


def quiet_row(found: where.Where) -> str:
    return f"{len(found.quiet)} quiet topic{'s' * (len(found.quiet) != 1)}: {listed(found.quiet)}"


def text(found: where.Where) -> str:
    out = [_ends("Where we are", found.date), *([""] if found.review else []), *review_rows(found)]
    if found.changes:
        out += ["", *changes_rows(found)]
    if found.topics:
        out.append("")
    for topic in found.topics[:where.TOPICS]:
        out += topic_rows(topic)
    hidden = found.topics[where.TOPICS:]
    if hidden:
        out.append(f"+{len(hidden)} more topics: {listed(hidden)}")
    if found.quiet:
        out += ["", quiet_row(found)]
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
