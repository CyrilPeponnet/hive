"""Terminal output: one console, one look.

The palette and the primitives are the ones LRD's CLI uses, and LRD imports
`STYLES` and `HELP_STYLES` from here, so the two tools cannot drift apart in
colour. Rich handles the commodity concerns: colours switch off when piped or
under NO_COLOR, and markup degrades to plain text.

Two rules, because breaking either is invisible until someone pipes the
output somewhere:

- **Machine-readable output bypasses rich.** `json_out` and `raw_out` write to
  `sys.stdout` directly; rich would wrap a long line, and wrapped JSON is not
  JSON.
- **Diagnostics go to stderr.** `warn` and `err` do, so a command whose stdout
  is being consumed never mixes a warning into the payload.
"""

import json
import os
import sys
from typing import Any

from rich.console import Console
from rich.markup import escape as escape  # noqa: F401  (re-export: escape user text)
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

#: The semantic styles shared with LRD.
STYLES: dict[str, str] = {
    "ok": "green",
    "warn": "yellow",
    "err": "red bold",
    "info": "cyan",
    "dim": "grey58",
    "accent": "magenta",
    "heading": "bold magenta",
}

#: rich-argparse styles, kept next to the theme they have to match. Without
#: this, `--help` is the one surface with its own colour scheme.
HELP_STYLES: dict[str, str] = {
    "argparse.prog": "bold magenta",
    "argparse.groups": "bold magenta",
    "argparse.args": "cyan",
    "argparse.metavar": "grey58",
    "argparse.help": "default",
    "argparse.text": "default",
    "argparse.syntax": "bold cyan",
}

_THEME = Theme(
    {
        **STYLES,
        # Where a dependency stands
        "fresh": "green",
        "stale": "red bold",
        "unpinned": "yellow",
        "missing": "red bold",
        "unreachable": "yellow",
        "upstream": "yellow",
        # Diff lines
        "added": "green",
        "removed": "red",
    }
)

# Piped output is read by grep and by agents: wrapping it at 80 columns breaks
# addresses in half. A terminal keeps its own width.
_WIDTH = int(os.environ.get("HIVE_WIDTH", 0)) or (None if sys.stdout.isatty() else 200)
_ERR_WIDTH = int(os.environ.get("HIVE_WIDTH", 0)) or (None if sys.stderr.isatty() else 200)

console = Console(theme=_THEME, highlight=False, emoji=False, width=_WIDTH)
error_console = Console(theme=_THEME, highlight=False, emoji=False, stderr=True, width=_ERR_WIDTH)

#: One symbol per dependency state, the same everywhere it is shown.
STATE_MARK = {"fresh": "✓", "stale": "✗", "unpinned": "?", "missing": "∅", "unreachable": "~", "upstream": "!"}

#: What each state is called on screen (the same words as `hive.deps.LABEL`).
STATE_LABEL = {
    "fresh": "unchanged",
    "stale": "changed",
    "unpinned": "not reviewed",
    "missing": "missing",
    "unreachable": "unreachable",
    "upstream": "basis changed",
}


def plain() -> bool:
    """True when the reader is a program — an agent, a script, a pipe — not a person.

    Then reading commands print the compact text agents get over MCP instead of
    trees and tables. $HIVE_PLAIN=1 or 0 decides it either way.
    """
    forced = os.environ.get("HIVE_PLAIN")
    if forced is not None:
        return forced not in ("", "0", "false", "no")
    return not sys.stdout.isatty()


def hang(prefix: str, text: str, out: Console | None = None) -> None:
    """Print `prefix`, then `text` wrapped under itself rather than under the prefix.

    In a narrow terminal a long line then still reads as one entry, instead of
    carrying on from the left edge. Both arguments are rich markup.
    """
    out = out or console
    head, body = Text.from_markup(prefix), Text.from_markup(text)
    room = out.width - head.cell_len
    if room < 24:
        out.print(head + body)
        return
    pad = Text(" " * head.cell_len)
    for i, line in enumerate(body.wrap(out, room)):
        line.rstrip()
        out.print(head + line if i == 0 else pad + line, soft_wrap=True)


def ok(message: str) -> None:
    hang("[ok]✓[/ok] ", message)


def info(message: str) -> None:
    hang("[info]›[/info] ", message)


def warn(message: str) -> None:
    hang("[warn]![/warn] ", message, error_console)


def err(message: str) -> None:
    hang("[err]✗[/err] ", message, error_console)


def nothing(message: str, hint: str = "") -> int:
    """The empty state, said once and the same way.

    Returns 0: finding nothing is an answer, not a failure.
    """
    console.print(f"[dim]{escape(message)}[/dim]")
    if hint:
        console.print(f"[dim]{escape(hint)}[/dim]")
    return 0


def state_markup(state: str, label: bool = True, width: int = 0) -> str:
    """A dependency state with its symbol and colour.

    Args:
        state: fresh | stale | unpinned | missing | unreachable | upstream.
        label: Include the word after the symbol.
        width: Pad the visible text to this many columns, so a column of
            states lines up (markup would throw off an ordinary format spec).
    """
    mark = STATE_MARK.get(state, "·")
    text = (f"{mark} {STATE_LABEL.get(state, state)}" if label else mark).ljust(width)
    return f"[{state}]{text}[/{state}]" if state in STATE_MARK else text


def table(*columns: str, title: str = "") -> Table:
    """A consistently styled table.

    Cells fold rather than truncate — addresses must stay copyable.
    """
    t = Table(title=title or None, header_style="heading", border_style="dim", title_justify="left")
    for column in columns:
        t.add_column(column, overflow="fold")
    return t


def one_line(markup: str) -> Text:
    """Rich markup that truncates to the terminal instead of wrapping."""
    text = Text.from_markup(markup)
    text.no_wrap = True
    text.overflow = "ellipsis"
    return text


def plural(count: int, noun: str) -> str:
    """'1 node' / '2 nodes' — footers read as prose, not as log lines."""
    return f"{count} {noun}{'' if count == 1 else 's'}"


def json_out(payload: Any) -> int:
    """Machine-readable output, straight to stdout, keys sorted."""
    sys.stdout.write(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
    return 0


def raw_out(text: str) -> int:
    """Text exactly as it is, for prompts and pipes."""
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return 0
