"""The home: what needs you, the lines of work to continue, and what changed lately."""

from pathlib import Path

from hive.core import git, okf
from hive.core.store import Node, iter_nodes
from hive.model import items, topics
from hive.tracking.review import Review, review
from hive.views.lines import Names, age, columns, short
from hive.views.page import needs_lines

DONE_AS = {"add": "Added", "edit": "Edited", "done": "Done", "move": "Moved", "drop": "Dropped",
           "tag": "Tagged", "link": "Linked", "check": "Checked", "batch": "Changed",
           "ruled-out": "Ruled out", "corroborate": "Corroborated"}


def _counts(work: str, nodes: list[Node], state: Review) -> str:
    inside = [n for n in nodes if topics.under(n.address, work)]
    todos = sum(1 for n in inside if items.is_open(n) and not items.to_read(n))
    unread = sum(1 for n in inside if items.to_read(n))
    flagged = len(state.causes([n.address for n in inside]))
    said = [f"{todos} to do" if todos else "", f"{unread} to read" if unread else "",
            f"{flagged} need{'s' * (flagged == 1)} you" if flagged else ""]
    return " · ".join(part for part in said if part) or f"{len(inside)} item{'s' * (len(inside) != 1)}"


def recent(root: Path, limit: int = 8) -> list[str]:
    rows = []
    for stamp, subject, by in git.recent(root, limit):
        verb, _, what = subject.partition(": ")
        if verb not in DONE_AS:
            continue
        when = age(stamp).replace(" ago", "")
        author = f" · {okf.shown(by)}" if by and not okf.is_human(by) else ""
        rows.append(f"{when:<10} {DONE_AS[verb]} {short(what, 70)}{author}")
    return rows


def home(root: Path) -> str:
    nodes = iter_nodes(root)
    state = review(root, nodes)
    names = Names(nodes)
    current = [n for n in items.current(nodes) if n.kind != "topic"]
    needs = needs_lines(current, names, state)
    inbox = sum(1 for n in current if topics.inside(n.address, topics.INBOX))
    if inbox:
        needs.append(f"○ {inbox} in inbox: hive list inbox/")
    work = [w for w in topics.lines_of_work(nodes) if w != topics.INBOX]
    cont = [columns(w + "/", topics.standing(root, w), _counts(w, current, state), 16) for w in work]
    out: list[str] = []
    for label, rows in (("Needs you", needs), ("Continue", cont), ("Recent", recent(root))):
        if rows:
            out += [*([""] if out else []), label, *[f"  {row}" for row in rows]]
    return "\n".join(out) if out else FIRST


# What an empty hive says: the same three steps as the browser's first visit
_STEPS = (('hive add "what you know, or need to do" my-project/', "the topic is made for you"),
          ("hive serve", "the same, in the browser"),
          ("claude mcp add --scope user hive -- hive mcp", "gives your agents the tools (any MCP client works)"))
FIRST = "\n".join(["An empty hive. Write anything; you can sort it out later.",
                    *(f"  {command:<52} {what}" for command, what in _STEPS)])
