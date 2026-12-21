"""An answer of many pieces within one budget, in pages: each piece said once, in order, and what to know of its note
said again before it on every page. A page is cut the same way each time it is asked for, so the next call goes on
where the last one ended, and its last line, the call for the next page, always has its room."""

from collections.abc import Callable
from dataclasses import dataclass

from hive.core.commands import command

Shown = list[tuple[int, list[int]]]  # on a page: each unit, and which of its pieces


@dataclass
class Unit:
    """A note, or an error in its place. `head` is said before its first piece, `again` before its others on a page
    of their own (None: the head again)."""

    head: list[str]
    pieces: list[str]
    again: list[str] | None = None


@dataclass
class Paged:
    text: str
    shown: Shown
    page: int
    pages: int


def capped(rows: list[str], room: int, more: str) -> list[str]:
    """As many of the rows as fit in `room`, then `more`, which says how to see the rest."""
    kept: list[str] = []
    for row in rows:
        if len("\n".join([*kept, row, more])) > room:
            return [*kept, more]
        kept.append(row)
    return kept


def fit(text: str, room: int) -> str:
    """Cut at a line, else a word, with … where it is cut."""
    if len(text) <= room:
        return text
    return _split(text, max(room - 2, 1))[0] + " …"


def said(units: list[Unit], shown: Shown, sep: str = "\n\n") -> str:
    return sep.join("\n".join([*(units[u].head if ps[0] == 0 or units[u].again is None else units[u].again),
                               *(units[u].pieces[p] for p in ps)]) for u, ps in shown)


def _split(text: str, room: int) -> tuple[str, str]:
    """What fits in `room`, cut at a line (else a word), and the rest."""
    at = text.rfind("\n", 0, room)
    at = at if at > room // 2 else text.rfind(" ", 0, room)
    at = at if at > room // 2 else room
    return text[:at].rstrip(), text[at:].lstrip("\n ")


def pages(units: list[Unit], room: int, sep: str = "\n\n") -> list[Shown]:
    """The pieces in pages of at most `room` characters, in order, none twice; 0: all on one. A piece too long for
    a page of its own is split there, and the rest goes on the next."""
    out: list[Shown] = [[]]

    def adding(u: int, p: int) -> Shown:
        now = out[-1]
        return [*now[:-1], (u, [*now[-1][1], p])] if now and now[-1][0] == u else [*now, (u, [p])]

    for u, unit in enumerate(units):
        p = 0
        while p < len(unit.pieces):
            trial = adding(u, p)
            over = len(said(units, trial, sep)) - room if room else 0
            alone = len(said(units, [(u, [p])], sep)) <= room
            if over > 0 and out[-1] and (alone or len(unit.pieces[p]) - over < 400):  # whole on the next page
                out.append([])
                trial = adding(u, p)
                over = len(said(units, trial, sep)) - room
            if over > 0:  # too long for any page: what fits here, the rest on the next
                unit.pieces[p:p + 1] = _split(unit.pieces[p], max(len(unit.pieces[p]) - over, 80))
            out[-1] = trial
            p += 1
    return out


def paged(units: list[Unit], room: int, page: int, head: list[str], next_call: Callable[[int], str], note: str = "",
          parts: bool = True, sep: str = "\n\n") -> Paged:
    """Page `page` (from 1) of `units` under `head`, ending with what it shows of all and how to go on, all of it
    within `room` (0: no end); `note`: said at the end of every page."""
    def end(at: int, of: int, shown: Shown) -> str:
        if of == 1:
            return f"({note})" if note else ""
        first, last = shown[0][0] + 1, shown[-1][0] + 1
        count = (f": notes {first}–{last} of {len(units)}" if last > first else f": note {first} of {len(units)}") + (
            f", {sum(len(ps) for _, ps in shown)} of {sum(len(u.pieces) for u in units)} parts" if parts else "")
        then = f" Next: {next_call(at + 1)}." if at < of else " The last page."
        return f"(Page {at} of {of}{count}.{then}{' ' + note if note else ''})"

    widest = len(end(9998, 9999, [(9997, [0] * 9999), (9998, [])])) + 4  # no page's end is longer
    cut = pages(units, max(room - len("\n".join(head)) - widest - 4, 400) if room else 0, sep)
    at = min(max(page, 1), len(cut))
    text, last = said(units, cut[at - 1], sep), end(at, len(cut), cut[at - 1])
    return Paged("\n\n".join(filter(None, ["\n".join(head), text, last])), cut[at - 1], at, len(cut))


def call(verb: str, words: list[object], options: dict[str, object]) -> Callable[[int], str]:
    """The same call at another page: its words, hive and flags kept."""
    return lambda page: command(verb, *words, **{k: v for k, v in options.items() if v}, page=page)  # type: ignore[arg-type]
