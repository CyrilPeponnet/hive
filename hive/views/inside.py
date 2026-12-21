"""What a note, or every note of a topic, says about some words: the parts of its text that hold them, whole.

Not a search: nothing is ranked or left out. All the words, as search takes them; a phrase in quotes, as written.
A part is a paragraph, with the next one when it ends in a label (a heading, or a short line ending in a colon); in
a table, its head and the rows that match.
"""

import re
from collections.abc import Callable
from itertools import combinations
from pathlib import Path
from typing import Any

from hive.core import index
from hive.core.commands import HUB, command
from hive.core.store import Node, iter_nodes
from hive.model import items, links, topics
from hive.model.keywords import STOPWORDS, folded
from hive.tracking.review import review
from hive.views.item import signals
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


ASKING = {"know", "known", "tell", "say", "says", "think", "learn", "learned", "anything", "something"}  # how a question asks


def meaningful(about: str) -> list[str]:
    """Its words that say something, once each, in order: not "what", "do", "we", "know"."""
    return list(dict.fromkeys(w for w in re.findall(r"\w+", about.lower()) if len(w) > 2 and w not in STOPWORDS | ASKING))


def proven(node: Node, about: str, rarity: dict[str, float] | None = None) -> str:
    """The words of `about` that find a part of this note together, as about= and hive_list(words=) take them: those
    that tell notes apart the most (`rarity`, else the most words); '' when not one does. A question asked of all the
    hive is ranked, where a part holds all its words: what found the note may find no part of it."""
    have = [w for w in meaningful(about) if parts(node, w)][:6]
    together = (c for size in range(len(have), 0, -1) for c in combinations(have, size) if parts(node, " ".join(c)))
    return " ".join(max(together, key=lambda c: sum((rarity or {}).get(w, 1.0) for w in c), default=()))


def _instead(root: Path, among: list[Node], about: str, place: str, names: Names) -> str:
    """When no part has all the words: those that do find one (a question asked of all the hive is ranked, where a
    part holds all its words), else all of it."""
    rarity, scope = index.rarity(root, meaningful(about)), {"hive": HUB.get()} if HUB.get() else {}
    terms = max((proven(n, about, rarity) for n in among[:40]), key=lambda t: sum(rarity.get(w, 1.0) for w in t.split()), default="")
    named = place if place.endswith("/") else names.ids.get(among[0].address, place)
    return ("No part has all of these words. " + (f"{command('read', named, about=terms, **scope)} finds {terms}; " if terms else "")
            + f"{command('read', named, **scope)} gives all of it.")


def answer(root: Path, ref: str, about: str, diff: bool = False) -> tuple[str, dict[str, Any]]:
    """For a note or a topic (every note in it and under it), with how many notes say it and how many do not. Each
    note shown says first what a full read warns of: to review, a source changed (how, on `diff`), contradicted,
    replaced."""
    nodes = iter_nodes(root)
    names, state = Names(nodes), review(root, nodes)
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
    instead = _instead(root, among, about, place, names) if among and not said else ""
    rows, warned = [head, *[instead] * bool(instead)], {n.address: signals(n, nodes, names, state, diff) for n, _ in said}
    for n, found in said:
        rows += ["", line(n, names, state, with_rests=False), *warned[n.address]]
        for at, part in enumerate(found):
            rows += [""] * bool(at) + [f"   {row}" if row.strip() else "" for row in part.splitlines()]
    return "\n".join(rows), {
        "about": about, "in": place, "matched": len(said), "of": len(among), **({"instead": instead} if instead else {}),
        "notes": [{"id": names.ids.get(n.address, ""), "title": n.title, "warnings": warned[n.address], "parts": found}
                  for n, found in said]}
