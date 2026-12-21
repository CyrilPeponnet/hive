"""What a note, or every note of a topic, says about some words: the parts of its text that hold them.

Not a search: nothing is ranked. All the words, as search takes them; a phrase in quotes, as written. A part is a
paragraph (a block of code whole), with the next one when it ends in a label (a heading, or a short line ending in a
colon); in a table, its head and the rows that match. For an agent, within a budget: a long part cut around what
says it, and the rest in pages.
"""

import re
from collections.abc import Callable
from itertools import combinations
from pathlib import Path
from textwrap import dedent
from typing import Any

from hive.core import index
from hive.core.commands import HUB, command
from hive.core.store import HiveError, Node, iter_nodes
from hive.model import items, links, topics
from hive.model.keywords import STOPWORDS, folded
from hive.model.verbs import version
from hive.tracking.review import review
from hive.views import paged
from hive.views.item import signals
from hive.views.lines import Names, line

READ, READ_FULL = 6_000, 16_000  # an answer's characters, all of it: headers, warnings and the call for the rest
EXCERPT, EXCERPT_FULL = 1_600, 4_000  # a part longer than this is cut around what says it
_LABEL = re.compile(r"^(#{1,6}\s.+|.{1,90}:)$")


def _matcher(about: str) -> Callable[[str], bool]:
    said = about.strip()
    if len(said) > 2 and said[0] == said[-1] == '"':
        phrase = " ".join(said[1:-1].split()).casefold()
        return lambda text: phrase in " ".join(text.split()).casefold()
    wanted = folded({word.lower() for word in re.findall(r"\w+", said)})
    return lambda text: bool(wanted) and wanted <= folded({word.lower() for word in re.findall(r"\w+", text)})


_FENCE = ("```", "~~~")
_HEADING = re.compile(r"^#{1,6}\s")
_BULLET = re.compile(r"^\s*([-*+]|\d+[.)])\s")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[*_`A-Z0-9])")
# What says when it holds: a part of its own, kept beside any part of the note that says it
KEEP = re.compile(r"^\W*(applies|holds|not (when|for|if)|only (when|if|for)|unless|except|caveats?\b|limits?\b|"
                  r"limitations?|corrected \d{4}-\d\d-\d\d|expected\b|conditions?\b)", re.I)
# And in a sentence: one beside a sentence that says it is kept with it
QUALIFIES = re.compile(r"\b(not|never|no longer|only|unless|except|but|however|although|though|instead|rather|"
                       r"corrected|cannot|without)\b|n't\b", re.I)


def _blocks(text: str) -> list[str]:
    """Its paragraphs; a fenced block of code whole, with its blank lines."""
    out, rows, fenced = [], [], False
    for row in text.strip("\n").splitlines():
        if row.lstrip().startswith(_FENCE):
            fenced = not fenced
        if row.strip() or fenced:
            rows.append(row)
        elif rows:
            out, rows = [*out, "\n".join(rows)], []
    return out + (["\n".join(rows)] if rows else [])


def _table(rows: list[str]) -> bool:
    return rows[0].lstrip().startswith("|") and len(rows) > 2


def _saying(block: str, match: Callable[[str], bool]) -> str:
    """What of a block says it: all of it, or of a table its head and the rows that do; '' when nothing does."""
    rows = block.splitlines()
    if _table(rows):
        hits = rows[2:] if match("\n".join(rows[:2])) else [row for row in rows[2:] if match(row)]
        return "\n".join(rows[:2] + hits) if hits else ""
    return block if match(block) else ""


def parts(node: Node, about: str) -> list[str]:
    """The parts of its text that say it, in order, whole."""
    match = _matcher(about)
    return [said for block in _blocks(node.content) if (said := _saying(block, match))]


def _any(about: str) -> Callable[[str], bool]:
    """One of its words: where no sentence has all of them."""
    each = [_matcher(w) for w in re.findall(r"\w+", about) if w.lower() not in STOPWORDS] if '"' not in about else []
    return lambda text: any(m(text) for m in each)


def _joined(units: list[str], keep: list[int], join: str) -> str:
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append("…")
        out.append(units[i])
        last = i
    return join.join(out + (["…"] if last < len(units) - 1 else []))


def _trim(block: str, about: str, room: int) -> tuple[str, bool]:
    """The block within `room` characters (0: whole), and whether some is left out: what says it, each with what
    qualifies it beside it (not, only, unless, but…), then what is nearest it while there is room. Code: those lines
    in its fences. A list or a table: its lead and the rows that say it, each with the row it is under. Prose: those
    sentences."""
    if not room or len(block) <= room:
        return block, False
    rows = block.splitlines()
    if _HEADING.match(rows[0]) and len(rows) > 1:  # a heading, then its text: the heading whole
        rest, cut = _trim("\n".join(rows[1:]), about, room - len(rows[0]) - 1)
        return f"{rows[0]}\n{rest}", cut
    match = _matcher(about)
    fences = [i for i, row in enumerate(rows) if row.lstrip().startswith(_FENCE)]
    if fences or _table(rows) or sum(bool(_BULLET.match(row)) for row in rows) >= 2:
        units, join, around = rows if fences or _table(rows) else _items(rows), "\n", len(rows) if fences else 0
        fixed = [*range(2)] if _table(rows) else [*range(fences[0]), *fences] if fences else [
            *range(next(i for i, unit in enumerate(units) if _BULLET.match(unit)))]
    else:
        units, join, fixed = _SENTENCE.split(" ".join(block.split())), " ", []
        around = len(units)
    hits = [i for i, unit in enumerate(units) if match(unit)] or [i for i, unit in enumerate(units) if _any(about)(unit)]
    order = [*fixed]
    for i in hits:  # each with the row it is under, and what qualifies it beside it
        order += [*([_parent(units, i)] if join == "\n" else []), i,
                  *(j for j in (i - 1, i + 1) if 0 <= j < len(units) and QUALIFIES.search(units[j]))]
    order += [j for d in range(1, around + 1) for i in hits for j in (i - d, i + d) if 0 <= j < len(units)]  # then nearer first
    keep: list[int] = []
    for i in dict.fromkeys(j for j in order if j is not None):
        if len(_joined(units, [*keep, i], join)) > room:
            break
        keep.append(i)
    if not set(keep) & set(hits):  # not one fits whole: the first, cut
        return paged.fit(_joined(units, [*keep, *hits[:1]], join), room), True
    return _joined(units, keep, join), True


def _items(rows: list[str]) -> list[str]:
    """A list's items, each with the lines it goes on in."""
    out: list[str] = []
    for row in rows:
        if out and row[:1].isspace() and not _BULLET.match(row):
            out[-1] += "\n" + row
        else:
            out.append(row)
    return out


def _parent(rows: list[str], at: int) -> int | None:
    """The row a list's row is under: the nearest one above it that starts further left."""
    depth = len(rows[at]) - len(rows[at].lstrip())
    return next((i for i in range(at - 1, -1, -1) if rows[i].strip() and len(rows[i]) - len(rows[i].lstrip()) < depth), None)


def excerpts(node: Node, about: str, room: int = 0) -> list[tuple[str, bool]]:
    """What of its text says it, in order, each with whether some of it is left out: the parts that say it, with the
    part a label leads to, the heading they are under, and what says when it holds (KEEP); parts side by side in one
    excerpt; each within `room` characters (0: whole)."""
    match = _matcher(about)
    blocks = _blocks(node.content)
    said = {i: text for i, block in enumerate(blocks) if (text := _saying(block, match))}
    if not said:
        return []
    labelled = {i + 1 for i in said if i + 1 < len(blocks) and _LABEL.match(blocks[i].splitlines()[-1].strip())}
    heads = [max((j for j in range(i + 1) if _HEADING.match(blocks[j])), default=None) for i in range(len(blocks))]
    out: list[tuple[str, bool, int]] = []
    for i in sorted({*said, *labelled, *(i for i, block in enumerate(blocks) if KEEP.match(block))}):
        head = heads[i] if heads[i] is not None and heads[i] != i and not (out and out[-1][2] >= heads[i]) else None
        lead = f"{blocks[head].splitlines()[0]}\n" if head is not None else ""
        text, cut = _trim(said.get(i, blocks[i]), about, room - len(lead) if room else 0)
        if out and out[-1][2] == i - 1 and (not room or len(out[-1][0]) + len(text) + 2 <= room):
            out[-1] = (f"{out[-1][0]}\n\n{text}", out[-1][1] or cut, i)
        else:
            out.append((lead + text, cut, i))
    return [(text, cut) for text, cut, _ in out]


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


def _instead(root: Path, among: list[Node], about: str, place: str, names: Names, scope: dict[str, str]) -> str:
    """When no part has all the words: those that do find one (a question asked of all the hive is ranked, where a
    part holds all its words), else all of it."""
    rarity = index.rarity(root, meaningful(about))
    terms = max((proven(n, about, rarity) for n in among[:40]), key=lambda t: sum(rarity.get(w, 1.0) for w in t.split()), default="")
    named = place if place.endswith("/") else names.ids.get(among[0].address, place)
    return ("No part has all of these words. " + (f"{command('read', named, about=terms, **scope)} finds {terms}; " if terms else "")
            + f"{command('read', named, **scope)} gives all of it.")


def _among(nodes: list[Node], names: Names, refs: list[str]) -> tuple[list[Node], list[str], list[str], list[str]]:
    """The notes `refs` name, each once (a topic: every note in it and under it, newest first), where they are, and,
    of several, those that name none and those that could not be read (why)."""
    among: list[Node] = []
    places, missing, other = [], [], []
    for ref in refs:
        try:
            if topics.is_topic_word(ref):
                where = topics.resolve(nodes, ref).path
                found = sorted((n for n in items.current(nodes) if n.kind != "topic" and topics.under(n.address, where)),
                               key=lambda n: str(n.metadata.get("created") or ""), reverse=True)
                places.append(f"{where}/")
            else:
                found = [links.find_item(nodes, ref, replaced=True)]
                places.append(names.ref(found[0].address))
        except HiveError as error:
            if len(refs) == 1:
                raise
            missing.append(ref) if error.code == "not-found" else other.append(f"{ref} ({error})")
            continue
        among += [n for n in found if n not in among]
    return among, places, missing, other


def answer(root: Path, refs: list[str] | str, about: str, diff: bool = False, full: bool = False, page: int = 0,
           bounded: bool = False, hive: str = "", versioned: bool = False) -> tuple[str, dict[str, Any]]:
    """For notes and topics, with how many notes say it and how many do not. Each note shown says first what a full
    read warns of (to review, a source changed and how on `diff`, contradicted, replaced), on every page it is on.
    `bounded` (an agent): within READ characters (READ_FULL on `full`), a long part cut around what says it, and
    the rest on the next pages; `hive`: kept in the calls it gives."""
    refs = [refs] if isinstance(refs, str) else refs
    nodes = iter_nodes(root)
    names, state = Names(nodes), review(root, nodes)
    among, places, missing, other = _among(nodes, names, refs)
    place, scope = ", ".join(places), {"hive": hive} if hive else {}
    room = (READ_FULL if full else READ) - (len(f"In {HUB.get()}:\n") if HUB.get() else 0) if bounded else 0
    said = [(n, found) for n in among if (found := excerpts(n, about, (EXCERPT_FULL if full else EXCERPT) if bounded else 0))]
    gone = (f" Missing: {', '.join(missing)}." if missing else "") + (f" Not read: {'; '.join(other)}." if other else "")
    head = f'About {about.strip()} in {place}: {len(said)} of {len(among)} note{"s" * (len(among) != 1)} say it.{gone}'
    data: dict[str, Any] = {"about": about, "in": place, "matched": len(said), "of": len(among),
                            **({"missing": missing, "not_read": other} if gone else {})}
    if not said:
        instead = _instead(root, among, about, place, names, scope) if among else ""
        return "\n".join([head, *[instead] * bool(instead)]), {**data, **({"instead": instead} if instead else {}), "notes": []}

    def unit(n: Node, found: list[tuple[str, bool]]) -> paged.Unit:
        more = f"(What it rests on goes on: {command('read', names.ids.get(n.address, ''), diff=diff, **scope)} shows all of it.)"
        top = [line(n, names, state, with_rests=False) + (f" · version {version(n)}" if versioned else ""),
               *signals(n, nodes, names, state, diff)]
        return paged.Unit(paged.capped(top, room // 3, more) if room else top,
                          ["\n" + "\n".join(f"   {row}" if row.strip() else "" for row in text.splitlines()) for text, _ in found])

    units = [unit(n, found) for n, found in said]
    note = ("Long parts are cut around what says it: " + ("" if full else "full=true shows more of each; ")
            + f"{command('read', 'ID', **scope)} reads a note whole.") if any(cut for _, found in said for _, cut in found) else ""
    where = [refs[0] if len(refs) == 1 else refs]
    shown = paged.paged(units, room, page, [head + " Only the parts that say it: read a note whole before you replace all its text."],
                        paged.call("read", where, {"about": about, "diff": diff, "full": full, **scope}), note)
    return shown.text, {**data, "page": shown.page, "pages": shown.pages, "notes": [
        {"id": names.ids.get(said[u][0].address, ""), "title": said[u][0].title, "version": version(said[u][0]),
         "warnings": signals(said[u][0], nodes, names, state, diff), "parts": [dedent(units[u].pieces[p]).strip("\n") for p in ps]}
        for u, ps in shown.shown]}
