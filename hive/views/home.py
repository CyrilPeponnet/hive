"""The home: what needs you, the lines of work to continue, and what changed lately."""

from pathlib import Path

from hive.core import git, okf
from hive.core.store import Node, iter_nodes
from hive.model import items, places
from hive.tracking.review import Review, review
from hive.views.lines import Names, age, columns, short
from hive.views.page import needs_lines

DONE_AS = {"add": "Added", "edit": "Edited", "done": "Done", "move": "Moved", "drop": "Dropped",
           "tag": "Tagged", "link": "Linked", "review": "Reviewed", "confirm": "Reviewed", "batch": "Changed",
           "dead-end": "Ruled out", "corroborate": "Corroborated"}


def _counts(work: str, nodes: list[Node], state: Review) -> str:
    inside = [n for n in nodes if places.under(n.address, work)]
    questions = sum(1 for n in inside if items.is_open(n) and items.is_question(n))
    todos = sum(1 for n in inside if items.is_open(n) and not items.is_question(n))
    unread = sum(1 for n in inside if items.unread(n, nodes))
    flagged = sum(1 for n in inside if state.flagged(n.address))
    said = [f"{questions} open question{'s' * (questions != 1)}" if questions else "",
            f"{todos} to do" if todos else "", f"{unread} to read" if unread else "",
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
    current = [n for n in items.current(nodes) if n.kind != "place"]
    needs = needs_lines(current, names, state)
    inbox = sum(1 for n in current if places.inside(n.address, places.INBOX))
    if inbox:
        needs.append(f"○ {inbox} in inbox: hive list inbox/")
    work = [w for w in places.lines_of_work(nodes) if w != places.INBOX]
    cont = [columns(w + "/", places.standing(root, w), _counts(w, current, state), 16) for w in work]
    out: list[str] = []
    for label, rows in (("Needs you", needs), ("Continue", cont), ("Recent", recent(root))):
        if rows:
            out += [*([""] if out else []), label, *[f"  {row}" for row in rows]]
    return "\n".join(out) if out else 'An empty hive. Start with: hive add "what you know" place/'
