"""What a note, or every note of a topic, says about some words: the parts of its text that hold them, whole.

Not a search: nothing is ranked or left out. All the words, as search takes them; a phrase in quotes, as written.
A part is a paragraph, with the next one when it ends in a label (a heading, or a short line ending in a colon); in
a table, its head and the rows that match.
"""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from hive.core.store import Node, iter_nodes
from hive.model import items, links, topics
from hive.model.keywords import folded
from hive.views.lines import Names, line

_LABEL = re.compile(r"^(#{1,6}\s.+|.{1,90}:)$")


def _matcher(about: str) -> Callable[[str], bool]:
    said = about.strip()
    if len(said) > 2 and said[0] == said[-1] == '"':
        phrase = " ".join(said[1:-1].split()).casefold()
        return lambda text: phrase in " ".join(text.split()).casefold()
    wanted = folded({word.lower() for word in re.findall(r"\w+", said)})
    return lambda text: bool(wanted) and wanted <= folded({word.lower() for word in re.findall(r"\w+", text)})


def parts(node: Node, about: str) -> list[str]:
    """The parts of its text that say it, in order."""
    match = _matcher(about)
    paragraphs = [p.strip("\n") for p in re.split(r"\n[ \t]*\n", node.content) if p.strip()]
    found = []
    for at, paragraph in enumerate(paragraphs):
        rows = paragraph.splitlines()
        if rows[0].lstrip().startswith("|") and len(rows) > 2:  # a table: its head, and the rows that say it
            hits = rows[2:] if match("\n".join(rows[:2])) else [row for row in rows[2:] if match(row)]
            if hits:
                found.append("\n".join(rows[:2] + hits))
        elif match(paragraph):
            labelled = _LABEL.match(rows[-1].strip()) and at + 1 < len(paragraphs)
            found.append(paragraph + (f"\n\n{paragraphs[at + 1]}" if labelled else ""))
    return found


def answer(root: Path, ref: str, about: str) -> tuple[str, dict[str, Any]]:
    """For a note or a topic (every note in it and under it), with how many notes say it and how many do not."""
    nodes = iter_nodes(root)
    names = Names(nodes)
    if topics.is_topic_word(ref):
        where = topics.resolve(nodes, ref).path
        among = sorted((n for n in items.current(nodes) if n.kind != "topic" and topics.under(n.address, where)),
                       key=lambda n: str(n.metadata.get("created") or ""), reverse=True)
        place = f"{where}/"
    else:
        among = [links.find_item(nodes, ref, replaced=True)]
        place = names.ref(among[0].address)
    said = [(n, found) for n in among if (found := parts(n, about))]
    head = f'About {about.strip()} in {place}: {len(said)} of {len(among)} note{"s" * (len(among) != 1)} say it'
    rows = [head]
    for n, found in said:
        rows += ["", line(n, names, with_rests=False)]
        for at, part in enumerate(found):
            rows += [""] * bool(at) + [f"   {row}" if row.strip() else "" for row in part.splitlines()]
    return "\n".join(rows), {
        "about": about, "in": place, "matched": len(said), "of": len(among),
        "notes": [{"id": names.ids.get(n.address, ""), "title": n.title, "parts": found} for n, found in said]}
