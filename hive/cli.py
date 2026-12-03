"""The `hive` command.

Reading commands render here, from the data, so a person gets colour, trees
and tables. Writing commands go through `hive.actions` and `hive.deps`, the
same functions the MCP server calls, so a person and an agent change the hive
the same way.
"""

import argparse
import contextlib
import os
import shlex
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from hive import (
    __version__,
    actions,
    brief,
    deps,
    editor,
    files,
    interpret,
    notebook,
    okf,
    project,
    remote,
    usage,
)
from hive import review as reviewing
from hive.console import (
    HELP_STYLES,
    console,
    err,
    escape,
    hang,
    info,
    json_out,
    nothing,
    ok,
    one_line,
    plain,
    plural,
    raw_out,
    state_markup,
    table,
    warn,
)
from hive.map import PINNED_MAX, build_map, map_health
from hive.store import (
    DEPENDS_ON,
    Changes,
    HiveError,
    Node,
    batch,
    clean_tag,
    hive_root,
    init_hive,
    is_hive,
    iter_nodes,
    link_resolver,
    load,
    must_load,
    replacements,
    require_hive,
    scope,
    search,
)

TAGLINE = "a shared notebook for you and your agents"

# The commands, in the order and the groups a person meets them. The parser's
# help strings, the examples under `--help`, `hive help` and the overview `hive`
# prints on its own all come from here.
GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Write",
        [
            ("note", "write something down; --attach FILE keeps a file with it"),
            ("todo", "add something to do; on its own, list what is open and unread"),
            ("save", "keep a link to read later"),
            ("done", "close a to-do or a link, saying what came of it"),
            ("summary", "say where things stand in a subject; shown first wherever it is"),
        ],
    ),
    (
        "Look",
        [
            ("about", "a subject as a map; on its own, the subjects; --since 7d: what changed"),
            ("read", "one item in full, with what relies on it; also a URL into another hive"),
            ("search", "find items by the words they contain"),
            ("graph", "open the hive in the browser"),
            ("serve", "the hive in the browser, live, on this machine only"),
        ],
    ),
    (
        "Rearrange",
        [
            ("edit", "change an item (--attach FILE adds a file); says what now needs review"),
            ("move", "put an item under another subject or parent"),
            ("tag", "add or remove an item's subjects and labels (@urgent, @pinned)"),
            ("link", "add a typed link between two items"),
            ("drop", "remove an item for good"),
            ("batch", "make several changes, read from stdin, as one commit"),
        ],
    ),
    (
        "Plans that rely on facts",
        [
            ("use", "record that something relies on an item as it is now"),
            ("status", "what needs review, and what cannot be checked (exit 1 if anything needs review)"),
            ("confirm", "record that you reviewed something against what changed, and why"),
        ],
    ),
    (
        "Upkeep",
        [
            ("map", "every item as a tree by address, and what needs tidying"),
            ("usage", "what was shown and read lately, and what nobody looks at"),
            ("reindex", "rebuild the cache index from the files (it is rebuilt on its own when stale)"),
        ],
    ),
    (
        "Set up",
        [
            ("init", "create the hive"),
            ("project", "tie this directory to an item in the hive"),
            ("context", "the text an agent is given at the start of a session"),
            ("mcp", "run the MCP server agents connect to"),
            ("completion", "print shell completion setup"),
            ("help", "every command, by what it is for"),
        ],
    ),
]
# What `hive` on its own lists: enough for every day; `hive help` has the rest
EVERYDAY = {"note", "todo", "save", "done", "about", "read", "search", "graph", "edit", "move", "status"}
# Still there for scripts, not listed: each is part of another command now
HIDDEN = {
    "changes": "what changed since a date, a span or an item: now `hive about --since`",
    "impact": "everything that relies on an item, directly or not: now part of `hive read`",
    "flush": "verify and write a record (checkpoint + findings) from JSON: the compaction-flush path",
    "interpret": "Tier 2b: the model refines captures into findings, then writes what verifies",
}
HELP = {name: text for _, commands in GROUPS for name, text in commands} | HIDDEN

EXAMPLES = {
    "note": [
        "hive note 'Token bucket holds up to 2k req/s' --about rate-limiting",
        "hive note 'What the article says' --under 'stripe article' --evidence <url>",
        "hive note - --name budget --description 'Budget' --about money < budget.md",
        "hive note 'Quotes: GreenHeat £13,900, Comfort £12,100' --replaces 'quote from greenheat' --replaces 'quote from comfort'",
    ],
    "summary": ["hive summary heating 'Going with GreenHeat; installed in May; grant approved'", "hive summary heating   # in your editor"],
    "usage": ["hive usage", "hive usage heating --days 30"],
    "reindex": ["hive reindex"],
    "changes": ["hive changes", "hive changes --since 2026-11-14 --about heating", "hive changes --since 'weekly report'"],
    "batch": ["hive batch -m 'tidy heating' < changes.txt   # one hive command per line"],
    "serve": ["hive serve", "hive serve --port 8765 --about heating --no-open"],
    "save": ["hive save https://example.com/article --about heating --note 'why it matters'"],
    "todo": ["hive todo 'Get three quotes' --about heating", "hive todo", "hive todo --about heating"],
    "done": ["hive done three quotes --result 'Going with GreenHeat, £6,400'"],
    "about": [
        "hive about", "hive about heating", "hive about @todo   # every to-do, whatever its subject",
        "hive about heating --since 7d   # what changed", "hive about --since 'weekly report'",
    ],
    "search": ["hive search heat pump grant"],
    "read": ["hive read budget", "hive read https://github.com/o/r/blob/main/heating/sizing.md"],
    "map": ["hive map", "hive map --about heating --links", "hive map --about @project"],
    "edit": [
        "hive edit budget --content - < budget.md",
        "hive edit 'kitchen plan' --append 'Builder starts in May.'",
        "hive edit dates --evidence 'booking confirmation, 6 September'   # add a source",
    ],
    "move": ["hive move per-endpoint limits --about rate-limiting", "hive move stray note --under 'stripe article'"],
    "tag": ["hive tag kitchen plan --add money --remove inbox"],
    "link": ["hive link 'heating plan' 'heat loss survey' --rel evidence"],
    "drop": ["hive drop old idea"],
    "use": ["hive use rate limits", "hive use 'heat loss survey' --for 'heating plan'"],
    "status": ["hive status", "hive status --all --diff"],
    "confirm": ["hive confirm --for 'kitchen plan' --evidence 'replanned to the new budget'"],
    "impact": ["hive impact budget"],
    "mcp": ["hive mcp            # what the agent's client starts", "hive mcp --call hive_about subject=trip"],
}


# ── completion ───────────────────────────────────────────────────────────────


def _complete_address(prefix: str, parsed_args: argparse.Namespace, **_: Any) -> list[str]:
    """Node addresses, and bare names, that start with what was typed."""
    try:
        nodes = iter_nodes(hive_root(getattr(parsed_args, "hive", None)))
    except Exception:  # noqa: BLE001 - completion must never print a traceback
        return []
    names = [node.address for node in nodes] + [node.address.rsplit("/", 1)[-1] for node in nodes]
    return sorted({name for name in names if name.startswith(prefix)})


def _complete_tag(prefix: str, parsed_args: argparse.Namespace, **_: Any) -> list[str]:
    try:
        nodes = iter_nodes(hive_root(getattr(parsed_args, "hive", None)))
    except Exception:  # noqa: BLE001 - completion must never print a traceback
        return []
    return sorted({tag for node in nodes for tag in node.tags if tag.startswith(prefix)})


# ── parser ───────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hive",
        description=f"Hive — {TAGLINE}.",
        epilog="An item can be named by its address, its name, or a few words of it. "
        "Exit codes: 0 done, 1 something needs attention (status), 2 error.",
    )
    parser.add_argument("--version", action="version", version=f"hive {__version__}")
    parser.add_argument(
        "--hive", metavar="PATH", help="hive location (env: HIVE_HOME; default ~/.hive)"
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    def command(name: str) -> argparse.ArgumentParser:
        text = HELP[name]
        examples = EXAMPLES.get(name)
        listed = {} if name in HIDDEN else {"help": text}  # a parser given no help is not listed
        return sub.add_parser(
            name,
            **listed,
            description=text[0].upper() + text[1:] + ".",
            epilog=("Examples:\n" + "\n".join(f"  {e}" for e in examples)) if examples else None,
        )

    def item(p: argparse.ArgumentParser, name: str = "item", nargs: str = "+", **kwargs: Any) -> None:
        kwargs.setdefault("help", "its address, its name, or a few words of it")
        p.add_argument(name, nargs=nargs, **kwargs).completer = _complete_address  # type: ignore[attr-defined]

    def one_item(p: argparse.ArgumentParser, name: str, text: str) -> None:
        p.add_argument(name, help=text).completer = _complete_address  # type: ignore[attr-defined]

    def for_item(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--for",
            dest="for_node",
            metavar="ITEM",
            help="what relies on it (default: this directory's project)",
        ).completer = _complete_address  # type: ignore[attr-defined]

    def about(p: argparse.ArgumentParser, text: str) -> None:
        # --tag is the older spelling; kept so existing scripts keep working
        p.add_argument(
            "--about", "--tag", dest="about", action="append", default=[], metavar="SUBJECT", help=text
        ).completer = _complete_tag  # type: ignore[attr-defined]

    def under(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--under",
            action="append",
            default=[],
            metavar="ITEM",
            help="the item this came from; it takes that item's subjects (repeatable)",
        ).completer = _complete_address  # type: ignore[attr-defined]

    def provenance(p: argparse.ArgumentParser) -> None:
        p.add_argument("--evidence", default="", help="how this is known: a URL, a file, a measurement")
        p.add_argument(
            "--trigger", default="", help="who or what is writing (env: HIVE_TRIGGER; default: the agent whose shell this is, else operator, "
        "the person here)"
        )

    def as_json(p: argparse.ArgumentParser) -> None:
        p.add_argument("--json", action="store_true", help="machine-readable output")

    filed = "subject to file it under (repeatable; default: the parent's, this project's, or inbox)"

    # Notebook
    p = command("note")
    p.add_argument(
        "text", nargs="*",
        help="what to write down; the first line is what lists show ('-' reads stdin; "
        "none, in a terminal: write it in your editor)",
    )
    about(p, filed)
    under(p)
    provenance(p)
    p.add_argument("--attach", action="append", default=[], metavar="FILE", help="keep a file with it: a PDF, a photo… (repeatable)")
    p.add_argument("-e", "--editor", action="store_true", help="write it in $VISUAL / $EDITOR")
    p.add_argument("--title", default="", help="default: the first line")
    p.add_argument("--description", default="", help="the line lists show (default: the first line)")
    p.add_argument("--name", default="", help="its file name in its subject's folder, e.g. budget (default: from the title)")
    p.add_argument("--at", default="", metavar="ADDRESS", help="its exact address, e.g. house/budget")
    p.add_argument("--depends-on", action="append", default=[], metavar="ITEM", help="something it relies on as it is now (repeatable)")
    p.add_argument("--link", action="append", default=[], metavar="ITEM[:REL]", help="another link (repeatable)")
    p.add_argument(
        "--pin", action="store_true",
        help=f"show it in full to every agent session (@pinned; at most {PINNED_MAX} items)",
    )
    p.add_argument("--new", action="store_true", help="write it even if an existing note seems to say the same")
    p.add_argument(
        "--corroborate", action="store_true",
        help="if an existing note already says this, add this --evidence to it instead of writing a new one",
    )
    p.add_argument(
        "--replaces", action="append", default=[], metavar="ITEM",
        help="an item this one replaces: it leaves every list and brief, and stays readable (repeatable)",
    ).completer = _complete_address  # type: ignore[attr-defined]

    p = command("save")
    p.add_argument("url")
    about(p, filed)
    under(p)
    p.add_argument("--note", default="", help="why it is worth reading")
    p.add_argument("--title", default="", help="default: the address without https://")
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)

    p = command("todo")
    p.add_argument("text", nargs="*", help="what to do; leave empty to list what is open")
    about(p, filed + "; when listing, only this subject")
    under(p)
    p.add_argument("--name", default="", help="its file name in its subject's folder, so later commands can name it")
    p.add_argument(
        "--depends-on", action="append", default=[], metavar="ITEM",
        help="something it relies on as it is now (repeatable)",
    ).completer = _complete_address  # type: ignore[attr-defined]
    p.add_argument("--new", action="store_true", help="add it even if an existing to-do, open or done, seems the same")
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)
    as_json(p)

    p = command("done")
    item(p, help="the to-do or link: its address, or a few words of it; after its id, the words that follow "
         "are the result; several ids close each")
    p.add_argument("--result", default="", help="what came of it, for whoever reads this next ('-' reads stdin)")
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)

    p = command("about")
    p.add_argument(
        "subject", nargs="?",
        help="leave empty to list the subjects; @todo, @urgent…: every item of that kind or with that label",
    ).completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument(
        "--since", metavar="WHEN",
        help="only what changed since then: a date (2026-11-14), a span (7d, 2w), an item (the last report) "
        "or a commit",
    )
    p.add_argument("--all", dest="whole", action="store_true", help="every item, where a long list is cut short")
    as_json(p)

    p = command("summary")
    p.add_argument("subject").completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument(
        "text", nargs="*",
        help="where things stand ('-' reads stdin; none, in a terminal: write it in your editor; none, piped: print it)",
    )
    p.add_argument("-e", "--editor", action="store_true", help="write it in $VISUAL / $EDITOR")
    provenance(p)

    # Find
    p = command("search")
    p.add_argument("query", nargs="+")
    p.add_argument("--kind", choices=notebook.KINDS, help="only notes, to-dos, links, subjects or projects")
    p.add_argument("--limit", type=int, default=20)
    as_json(p)

    p = command("read")
    item(p, help="its address, its name, a few words of it, or a URL into another hive")
    p.add_argument("--raw", action="store_true", help="the body only, exactly as stored")
    as_json(p)

    p = command("map")
    about(p, "only the sub-graph this subject (or @kind: @project, @todo...) selects")
    p.add_argument("--links", action="store_true", help="show links under each item")
    p.add_argument("--raw", action="store_true", help="the plain map text an agent is given")
    as_json(p)

    p = command("changes")
    p.add_argument(
        "--since", default="7d", metavar="WHEN",
        help="a date (2026-11-14), a span (7d, 2w), an item (the last report: [id] or a few words) or a commit "
        "(default: 7d)",
    )
    about(p, "only this subject, or @kind (@todo, @link, @note, @project)")
    as_json(p)

    p = command("usage")
    p.add_argument("subject", nargs="?", help="only this subject").completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--days", type=int, default=usage.DAYS, help=f"how far back to look (default {usage.DAYS})")
    as_json(p)

    p = command("reindex")

    p = command("flush")
    p.add_argument("--json", metavar="FILE", help="read the record from a file (default: stdin)")
    p.add_argument("--cwd", metavar="PATH", help="codebase root for file evidence (default: the working directory)")
    p.add_argument("--dry-run", action="store_true", help="verify the record without writing it")

    p = command("interpret")
    p.add_argument("--json", metavar="FILE", help="read the captures from a file (default: stdin)")
    p.add_argument("--cwd", metavar="PATH", help="codebase root for file evidence (default: the working directory)")
    p.add_argument("--model-url", default=interpret.DEFAULT_URL, metavar="URL", help=f"OpenAI-compatible base URL (default {interpret.DEFAULT_URL})")
    p.add_argument("--model", default=interpret.DEFAULT_MODEL, metavar="NAME", help=f"model name (default {interpret.DEFAULT_MODEL})")
    p.add_argument("--max-bytes", type=int, default=8000, metavar="N", help="cap each evidence file at this many chars (default 8000)")
    p.add_argument("--dry-run", action="store_true", help="verify the findings without writing them")

    p = command("graph")
    p.add_argument("--about", "--tag", dest="about", default="", metavar="SUBJECT", help="open on this subject").completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--out", metavar="FILE", help="where to write the page (default: a temp file)")
    p.add_argument("--no-open", action="store_true", help="write the page without opening it")

    p = command("serve")
    p.add_argument("--port", type=int, default=0, help="the port (default: a free one)")
    p.add_argument(
        "--host", default="127.0.0.1",
        help="where to listen (default: 127.0.0.1, this machine only); 0.0.0.0 opens it to your network: "
        "the token still guards it, but the traffic is not encrypted",
    )
    p.add_argument("--about", "--tag", dest="about", default="", metavar="SUBJECT", help="open on this subject").completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--no-open", action="store_true", help="print the address without opening it")

    # Change
    p = command("edit")
    item(p)
    p.add_argument("--content", help="replace the body ('-' reads stdin)")
    p.add_argument("--append", help="add a paragraph to the body")
    p.add_argument("--title")
    p.add_argument("--description")
    p.add_argument(
        "--pin", action=argparse.BooleanOptionalAction, default=None,
        help=f"show it in full to every agent session, or stop (@pinned; at most {PINNED_MAX} items)",
    )
    p.add_argument("--evidence", default="", help="how this is known; stored as the item's source (alone: adds a source)")
    p.add_argument("--attach", action="append", default=[], metavar="FILE", help="keep a file with it: a PDF, a photo… (repeatable)")
    p.add_argument("--detach", action="append", default=[], metavar="NAME", help="stop keeping the file of this name with it")
    p.add_argument("-e", "--editor", action="store_true", help="change it in $VISUAL / $EDITOR (the default in a terminal when nothing else is given)")
    p.add_argument(
        "--trigger", default="", help="who or what is writing (env: HIVE_TRIGGER; default: the agent whose shell this is, else operator, "
        "the person here)"
    )

    p = command("move")
    item(p, help="the item: its address, its name, a few words of it; or @label for every item with it")
    about(p, "its new subjects (they replace the old ones); an item under another stays under it")
    under(p)
    p.add_argument("--top", action="store_true", help="put it directly under its subjects, out from under its parent")
    p.add_argument(
        "--branch", action="store_true", help="move what sits under it too: each keeps its parent, all take its subjects"
    )

    p = command("tag")
    item(p)
    p.add_argument(
        "--add", action="append", default=[], metavar="SUBJECT", help="a subject, or a label: @urgent, @pinned"
    ).completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--remove", action="append", default=[], metavar="SUBJECT").completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)

    p = command("link")
    one_item(p, "source", "the item the link starts from (quote several words), or @label for every item with it")
    one_item(p, "target", "the item it points to, or a URL into another hive")
    p.add_argument(
        "--rel",
        default="related",
        help="related, part-of, uses, caused-by, evidence, supersedes, contradicts, depends-on",
    )

    p = command("drop")
    item(p)
    p.add_argument("--force", action="store_true", help="also cut the links of what sits under it")

    p = command("batch")
    p.add_argument("-m", "--message", default="changes made together", help="what the changes are for, as the commit says")
    provenance(p)

    # Dependencies
    p = command("use")
    item(p, help="what is relied on: its address, a few words of it, or a URL into another hive; "
         "several ids or addresses are several items")
    for_item(p)
    provenance(p)

    p = command("status")
    for_item(p)
    p.add_argument("--all", action="store_true", help="the whole hive, even inside a project")
    p.add_argument("--diff", action="store_true", help="show what changed")
    p.add_argument("--fresh", action="store_true", help="list unchanged dependencies too, with who reviewed them")
    as_json(p)

    p = command("confirm")
    item(p, nargs="*", help="one thing it relies on (default: everything that changed)")
    for_item(p)
    provenance(p)

    p = command("impact")
    item(p)
    as_json(p)

    # Set up
    p = command("init")
    p.add_argument("--in-repo", action="store_true",
                   help="make the hive a folder of the git repository it is in, next to code or data, "
                        "instead of a repository of its own (set HIVE_HOME to that folder)")
    p = command("project")
    psub = p.add_subparsers(dest="project_command", metavar="<command>")
    p = psub.add_parser("init", help="give this directory an item in the hive and a pointer to it")
    p.add_argument("name", nargs="?", default="", help="default: the directory's name")
    p.add_argument("--description", default="")
    p = command("context")
    about(p, "this subject's page (default: this project's)")
    p.add_argument("--goal", default="", help="what the session is for: items about it are listed first")
    p.add_argument(
        "--budget", type=int, default=actions.CONTEXT_BUDGET, metavar="CHARS",
        help=f"at most this many characters; what does not fit is named, not shown (default {actions.CONTEXT_BUDGET}; 0: no cap)",
    )
    p = command("mcp")
    p.add_argument("--call", metavar="TOOL", help="run one tool as an agent would and print its answer")
    p.add_argument(
        "--http", action="store_true",
        help="serve over HTTP at /mcp, for a harness that connects by address; every request needs the token it "
        "prints ($HIVE_MCP_TOKEN keeps one across restarts)",
    )
    p.add_argument("--port", type=int, default=0, help="with --http: the port (default: a free one)")
    p.add_argument(
        "--host", default="127.0.0.1",
        help="with --http: where to listen (default: this machine only); 0.0.0.0 opens it to your network, "
        "the traffic not encrypted",
    )
    p.add_argument("params", nargs="*", metavar="NAME=VALUE", help="the tool's arguments")
    p = command("completion")
    p.add_argument("shell", nargs="?", choices=["bash", "zsh", "fish"], help="default: your $SHELL")

    p = command("help")
    p.add_argument("topic", nargs="?", metavar="COMMAND", help="one command's help instead")

    _style_help(parser)
    return parser


def _style_help(parser: argparse.ArgumentParser) -> None:
    """Colour every parser in the tree, matching the rest of the output."""
    from rich_argparse import RawDescriptionRichHelpFormatter, RichHelpFormatter

    RichHelpFormatter.styles.update(HELP_STYLES)

    def walk(node: argparse.ArgumentParser) -> None:
        # Raw description: the examples under a command keep one per line
        node.formatter_class = RawDescriptionRichHelpFormatter
        for action in node._actions:
            if isinstance(action, argparse._SubParsersAction):
                for child in action.choices.values():
                    walk(child)

    walk(parser)


# ── helpers ──────────────────────────────────────────────────────────────────


def _body(value: str | None) -> str | None:
    """An option's text, read from stdin when it is '-'."""
    return sys.stdin.read() if value == "-" else value


def _words(args: argparse.Namespace) -> list[str]:
    """The item argument as it was typed, word by word (one word when it came another way)."""
    words = getattr(args, "item_words", None) or []
    return words if " ".join(words).strip() == args.item else [args.item]


def _exact(root: Path, words: list[str]) -> list[str | None]:
    """For each word, the item it names exactly — an [id], an address, a URL into another hive — or None.

    `hive use 3f2a 9c1d` is two items, `hive use rate limits` the words of one: only exact
    names are taken one by one, so words that happen to name an item are still read as a phrase.
    """
    from hive.store import exact_item

    return [word.strip() if remote.is_external(word.strip()) else exact_item(root, word) for word in words]


def _dependent(args: argparse.Namespace, root: Path) -> str:
    """The address an operation is for: --for, else this directory's project."""
    ref = getattr(args, "for_node", None) or project.current_node()
    if ref is None:
        raise HiveError(
            "which node is this for? Pass --for <address>, or run `hive project init` "
            "in the project directory."
        )
    return must_load(root, ref).address


def _home(root: Path) -> str:
    """A path the way a person writes it."""
    try:
        return "~/" + root.resolve().relative_to(Path.home()).as_posix()
    except ValueError:
        return str(root)


def _tags(node: Node) -> str:
    """Its subjects, then its own labels."""
    return "".join(f" [accent]#{escape(tag)}[/accent]" for tag in sorted(node.tags)) + _labels(node)


def _labels(node: Node) -> str:
    return "".join(f" [info]@{escape(label)}[/info]" for label in sorted(node.labels))


def _names(root: Path) -> "brief.Brief":
    return brief.Brief(root)


def _name(names: "brief.Brief", address: str) -> str:
    """An item as a person reads it in a line: its title, then its handle, dimmed."""
    node = names.by_address.get(address)
    if node is None:
        return escape(names.name(address))
    return f"{escape(brief._cut(node.title, 70))} [dim]{escape(names.ref(address))}[/dim]"


def _attention(found: list[deps.Dependency]) -> list[deps.Dependency]:
    return [dep for dep in found if dep.state != deps.FRESH]


def _dependencies(count: int) -> str:
    return f"{count} {'dependency' if count == 1 else 'dependencies'}"


# ── overview ─────────────────────────────────────────────────────────────────


def cmd_overview(root: Path) -> int:
    """What `hive` prints on its own: where it is, how it stands, what it can do."""
    console.print(f"[heading]hive[/heading] [dim]— {TAGLINE}[/dim]")
    if not is_hive(root):
        console.print(f"[dim]No hive at {escape(_home(root))} yet. Create one:[/dim] hive init")
    else:
        state = reviewing.review(root)
        nodes = iter_nodes(root)
        replaced = replacements(nodes)  # history, not current items
        items = [n for n in nodes if not notebook.is_subject(n) and n.address not in replaced]
        line = f"[dim]{escape(_home(root))} ·[/dim] {plural(len(items), 'item')}"
        line += f" [dim]·[/dim] {plural(len(notebook.subjects(root)), 'subject')}"
        line += f" [dim]·[/dim] {len(notebook.todos(root))} to do"
        unread = len(notebook.unread_links(root))
        if unread:
            line += f" [dim]·[/dim] {unread} unread"
        if state.needs:
            line += f" [dim]·[/dim] [stale]{len(state.needs)} need{'s' if len(state.needs) == 1 else ''} review[/stale]"
        elif state.found:
            line += f" [dim]·[/dim] {_dependencies(len(state.found))}, none changed"
        if state.unsourced:
            line += f" [dim]·[/dim] [warn]{len(state.unsourced)} without a source[/warn]"
        console.print(line)
    _print_commands(everyday=True)
    console.print()
    console.print("[dim]View all commands:[/dim] hive help")
    return 0


def _print_commands(everyday: bool = False) -> None:
    """The commands by group: the everyday ones only, or all of them."""
    for title, commands in GROUPS:
        shown = [(name, text) for name, text in commands if not everyday or name in EVERYDAY]
        if not shown:
            continue
        console.print()
        console.print(f"[heading]{title}[/heading]")
        for name, text in shown:
            console.print(f"  [info]{name:<11}[/info] [dim]{text}[/dim]")


def cmd_help(args: argparse.Namespace, root: Path) -> int:
    """`hive help`: every command; `hive help <command>`: that command's own help."""
    if args.topic:
        build_parser().parse_args([args.topic, "--help"])
        return 0
    console.print(f"[heading]hive[/heading] [dim]— {TAGLINE}[/dim]")
    _print_commands()
    console.print()
    console.print("[dim]Details for any command:[/dim] hive <command> --help")
    return 0


# ── notebook ─────────────────────────────────────────────────────────────────


def _text(words: list[str]) -> str:
    """Words typed on the command line, or stdin when the only one is '-'."""
    return sys.stdin.read() if words == ["-"] else " ".join(words)


def _filed(node: Node, args: argparse.Namespace) -> str:
    """An item's handle and where it landed: under its parent, or in its subjects."""
    names = _names(args.root)
    parents = [p for p in notebook.parents_of(node) if not notebook.is_subject_address(p)]
    where = f"under {_name(names, parents[0])}" if parents else f"in{_tags(node)}"
    pinned = ", [warn]pinned[/warn]: every agent session sees it in full" if node.pinned else ""
    return f" [info]{escape(names.ref(node.address))}[/info] {where}{pinned}"


def _warn_if_inbox(node: Node, args: argparse.Namespace) -> None:
    """Landing in the inbox by default is usually a slip; say so where it will be seen."""
    if node.tags == {notebook.INBOX} and not notebook.split_about(args.about)[0] and not args.under:
        warn("No --about or --under given: filed under #inbox. Move it with `hive move`.")


def cmd_note(args: argparse.Namespace, root: Path) -> int:
    text = _text(args.text) if args.text else ""
    if args.editor or not args.text:
        if not args.editor and not editor.available():
            raise HiveError(
                "nothing to note: give the text ('-' reads stdin), or run it in a terminal to write it in your editor"
            )
        files.check(args.attach)
        written = editor.run(
            editor.Fields(args.title, args.description, args.evidence, text), editor.WRITING, "note"
        )
        if written is None or not written.text:
            info("Nothing written, nothing saved")
            return 0
        text, args.title, args.description, args.evidence = (
            written.text, written.title, written.description, written.evidence
        )
    try:
        node = notebook.note(
            root,
            text,
            args.about,
            args.title,
            args.trigger,
            args.evidence,
            args.under,
            at=args.at,
            name=args.name,
            description=args.description,
            pin=args.pin,
            links=args.link,
            depends_on=args.depends_on,
            files=args.attach,
            new=args.new,
            replaces=args.replaces,
        )
    except notebook.AlreadySaidError as same:
        if not args.corroborate:
            raise
        if not args.evidence.strip():
            raise HiveError(f"{same} — to corroborate it, give your source with --evidence") from None
        held, added = notebook.corroborate(root, same.node.address, args.evidence, args.trigger)
        names = _names(root)
        count = len(notebook.sources(held))
        if added:
            ok(f"Already known as {_name(names, held.address)}: your source is added to it ({count} sources)")
        else:
            info(f"Already known as {_name(names, held.address)}, with this source")
        return 0
    ok(f"Noted{_filed(node, args)}")
    folded = notebook.replaces(iter_nodes(root), node.address)
    if folded:
        names = _names(root)
        hang("  [dim]replaces[/dim] ", ", ".join(_name(names, a) for a in folded))
    _print_files(root, node, files.attached(node))
    relies = [link.to for link in node.links if link.rel == DEPENDS_ON]
    if relies:
        names = _names(root)
        console.print(f"  [dim]relies on[/dim] {', '.join(_name(names, r) for r in relies)}")
    if not args.at:
        _warn_if_inbox(node, args)
    if notebook.by_agent(node) and not reviewing.sourced(node):
        warn("No source: add --evidence (how you know) or --under (where it came from), or nobody can check it.")
    return 0


def cmd_save(args: argparse.Namespace, root: Path) -> int:
    node, created = notebook.save_link(
        root, args.url, args.about, _body(args.note) or "", args.title, args.trigger, args.under
    )
    if created:
        ok(f"Saved{_filed(node, args)}")
        _warn_if_inbox(node, args)
    else:
        info(f"Already saved; now filed under{_filed(node, args)}")
    return 0


def _print_files(root: Path, node: Node, shown: list[str]) -> None:
    """The files just kept with an item, one line each."""
    for name, size, _ in files.listing(root, node):
        if any(files.name(p) == name for p in shown):
            console.print(f"  [dim]keeps[/dim] {escape(name)} [dim]({size})[/dim]")


def _who(node: Node) -> str:
    return " [dim]· agent[/dim]" if notebook.by_agent(node) else ""


def _flags(node: Node, names: "brief.Brief") -> str:
    """What to know before trusting an item: it needs review, or nothing backs it."""
    out = ""
    if node.address in names.review.needs:
        out += " [stale]needs review[/stale]"
    elif node.address in names.review.upstream:
        out += " [upstream]basis needs review[/upstream]"
    if node.address in names.review.unsourced:
        out += " [warn]no source[/warn]"
    return out


def _review_note(dep: deps.Dependency, state: str, names: "brief.Brief") -> str:
    """After a dependency: what changed since when, and who reviewed it — dim."""
    if state == deps.UPSTREAM:
        return " [dim]— unchanged, but it needs review itself[/dim]"
    if state == deps.REPLACED:
        return f" [dim]— replaced by[/dim] {_name(names, dep.replaced_by)} [dim]since {escape(reviewing.reviewed_by(dep))}[/dim]"
    if state == deps.UNREACHABLE:
        return f" [dim]— {escape(dep.diff)}[/dim]"
    if state in (deps.FRESH, deps.STALE):
        since = "unchanged since" if state == deps.FRESH else "changed since"
        why = f": {escape(dep.evidence)}" if dep.evidence and state == deps.FRESH else ""
        return f" [dim]— {since} {escape(reviewing.reviewed_by(dep))}{why}[/dim]"
    return ""


def _item_lines(
    node: Node, page: "notebook.Page | None", indent: int, with_subject: bool, names: "brief.Brief"
) -> list[str]:
    """An item as it appears in a list: one line, then what came of it or where it points."""
    pad = "  " * indent
    where = notebook.section(node)
    mark = {
        "todo": "[warn]○[/warn]",
        "done": "[ok]✓[/ok]",
        "links": "[info]↗[/info]",
    }.get(where, "[dim]·[/dim]")
    text = node.title if where in ("todo", "done", "links") else node.description
    state = ""
    if page is not None and notebook.is_link(node):
        count = len(page.under.get(node.address, []))
        if page.unread(node):
            state = " [warn]unread[/warn]"
        else:
            state = f" [ok]read[/ok] [dim]· {count} under it[/dim]" if count else " [ok]read[/ok]"
    pinned = " [warn]pinned[/warn]" if node.pinned else ""
    tags = _tags(node) if with_subject else _labels(node)
    handle = escape(names.ref(node.address))
    count = len(files.attached(node))
    kept = f" [dim]· {plural(count, 'file')}[/dim]" if count else ""
    said = len(notebook.sources(node))
    kept += f" [dim]· {said} sources[/dim]" if said > 1 else ""
    lines = [f"{pad}{mark} {escape(text)}{pinned}{state}{tags}{kept}{_who(node)}{_flags(node, names)} [dim]{handle}[/dim]"]
    if notebook.is_link(node):
        url = str(node.metadata["url"])
        lines.append(f"{pad}  [dim]{escape(url)}[/dim]")
        bare = url.split("://", 1)[-1].removeprefix("www.").rstrip("/")
        if node.description not in (node.title, bare):
            lines.append(f"{pad}  [dim]{escape(node.description)}[/dim]")
    if node.metadata.get("result"):
        lines.append(f"{pad}  [dim]→[/dim] {escape(str(node.metadata['result']))}")
    return lines


def _print_item(
    node: Node,
    page: "notebook.Page",
    names: "brief.Brief",
    indent: int = 1,
    seen: frozenset[str] = frozenset(),
    with_subject: bool = False,
) -> None:
    for line in _item_lines(node, page, indent, with_subject, names):
        console.print(line, soft_wrap=True)
    if node.address in seen:
        return
    for child in page.under.get(node.address, []):
        if page.listed_at_top(child):
            continue  # an open to-do or a link is shown in full in its own section, not nested here
        _print_item(child, page, names, indent + 1, seen | {node.address}, with_subject)


def cmd_todo(args: argparse.Namespace, root: Path) -> int:
    if not args.text and plain() and not args.json:
        text = brief.todo_text(root, clean_tag(args.about[0]) if args.about else None)
        usage.shown_in(root, text, "todo")
        return raw_out(text)
    if args.text:
        node, created = notebook.todo(
            root, _text(args.text), args.about, args.trigger, args.under, args.new,
            name=args.name, depends_on=args.depends_on,
        )
        if created:
            ok(f"To do{_filed(node, args)}")
            _warn_if_inbox(node, args)
        else:
            info(f"Already on the list [dim]{escape(_names(root).ref(node.address))}[/dim]")
        return 0
    subject = clean_tag(args.about[0]) if args.about else None
    found = notebook.todos(root, subject)
    unread = notebook.unread_links(root, subject)
    if args.json:
        return json_out(
            {
                "todo": [{"address": n.address, "title": n.title, "subjects": sorted(n.tags)} for n in found],
                "unread": [{"address": n.address, "url": n.metadata["url"], "subjects": sorted(n.tags)} for n in unread],
            }
        )
    if not found and not unread:
        return nothing(
            "Nothing to do" + (f" about {subject}." if subject else "."),
            "Add one: hive todo '<what>' --about <subject>",
        )
    names = _names(root)
    if found:
        console.print(f"[heading]To do[/heading] [dim]{len(found)} open[/dim]")
        for node in found:
            for line in _item_lines(node, None, 1, subject is None, names):
                console.print(line, soft_wrap=True)
    if unread:
        console.print(f"[heading]To read[/heading] [dim]{len(unread)} unread[/dim]")
        for node in unread:
            console.print(
                f"  [info]↗[/info] {escape(node.title)}{_tags(node) if subject is None else ''}"
                f" [dim]{escape(names.ref(node.address))}[/dim]",
                soft_wrap=True,
            )
    console.print("[dim]Finished one? hive done <a few words of it> --result '<what came of it>'[/dim]")
    return 0


def _each(
    args: argparse.Namespace, root: Path, handler: Callable[[argparse.Namespace, Path], int], verb: str,
    keep: Callable[[Node], bool] | None = None,
) -> int:
    """Run a change command on every item `@<label>` picks, as one commit, or none if one fails."""
    name = args.item.strip()
    addresses = notebook.picked_items(root, name, verb.split()[0], keep=keep)
    with batch(root, f"{args.command} {name}", getattr(args, "trigger", "")):
        for address in addresses:
            handler(argparse.Namespace(**{**vars(args), "item": address}), root)
    info(f"{plural(len(addresses), 'item')} with {escape(name)} {verb.split()[-1]}, in one commit")
    return 0


def _many(args: argparse.Namespace) -> bool:
    """True when the item given is `@<label>`: every item with it."""
    return str(args.item).strip().startswith("@")


def cmd_done(args: argparse.Namespace, root: Path) -> int:
    if _many(args):  # every open to-do and unread link with it
        args.result = _body(args.result) or ""
        return _each(args, root, cmd_done, "close closed",
                     keep=lambda n: n.metadata.get("status") != notebook.DONE and (notebook.is_todo(n) or notebook.is_link(n)))
    words = _words(args)
    exact = _exact(root, words)
    if len(words) > 1 and all(exact):  # `hive done 3f2a 9c1d`: each of them
        args.result = _body(args.result) or ""
        for address in exact:
            cmd_done(argparse.Namespace(**{**vars(args), "item": address, "item_words": [address]}), root)
        return 0
    if len(words) > 1 and exact[0] and not args.result:  # `hive done 3f2a shipped in PR 214`: the rest is the result
        args.item, args.result = exact[0], " ".join(words[1:])
    node = notebook.done(root, args.item, _body(args.result) or "", args.trigger)
    ok(f"Done: {_name(_names(root), node.address)}")
    if not args.result:
        warn("No --result given: the next reader will know it was done, not what came of it.")
    return 0


def cmd_move(args: argparse.Namespace, root: Path) -> int:
    if args.item.strip().startswith("@"):  # every item with that label (or of that kind)
        if args.branch:
            raise HiveError("--branch moves one item and what sits under it, not every item with a label")
        moved = notebook.move_all(root, args.item, args.about, args.under, top=args.top)
        for node, _ in moved:
            ok(f"Moved{_filed(node, args)}")
        info(f"{plural(len(moved), 'item')} with {escape(args.item.strip())} moved, in one commit")
        return 0
    node, renamed = notebook.move(root, args.item, args.about, args.under, top=args.top, branch=args.branch)
    ok(f"Moved{_filed(node, args)}")
    if args.branch:
        below = notebook.descendants(root, node.address)
        if below:
            console.print(f"  [dim]with the {plural(len(below), 'item')} under it, each still under its parent[/dim]")
    if renamed:
        console.print(f"  [dim]now at[/dim] {escape(node.address)} [dim]· links to it follow[/dim]")
    return 0


def cmd_drop(args: argparse.Namespace, root: Path) -> int:
    if _many(args):
        return _each(args, root, cmd_drop, "drop dropped")
    node = notebook.drop(root, args.item, args.force)
    ok(f"Dropped {escape(node.title)}")
    return 0


def cmd_about(args: argparse.Namespace, root: Path) -> int:
    if args.since:  # what changed: in this subject, with this label, or everywhere
        return cmd_changes(argparse.Namespace(**{**vars(args), "about": [args.subject] if args.subject else []}), root)
    if plain() and not args.json:
        text = brief.about_text(root, args.subject, args.whole)
        usage.shown_in(root, text, "about")
        return raw_out(text)
    pick = notebook.picked(args.subject) if args.subject else None
    if not args.subject or notebook.kind_named(args.subject) == "subject":
        found = notebook.subjects(root)
        if args.json:
            return json_out(found)
        if not found:
            return nothing(
                "Nothing is filed yet.",
                "Start with: hive note '<something worth keeping>' --about <subject>",
            )
        keys = ["todo", "unread", "done", "notes", "links"]
        headings = {"todo": "To do", "unread": "Unread", "done": "Done", "notes": "Notes", "links": "Links"}
        said = {name: _summary_of(root, name) for name in found}
        t = table("Subject", *(headings[k] for k in keys), *(["Where things stand"] if any(said.values()) else []))
        for name, c in found.items():
            cells = [str(c[k]) if c[k] else "[dim]·[/dim]" for k in keys]
            for i, key in enumerate(("todo", "unread")):
                if c[key]:
                    cells[i] = f"[warn]{c[key]}[/warn]"
            if any(said.values()):
                first = (said[name].splitlines() or [""])[0]
                cells.append(escape(first if len(first) <= 60 else first[:59].rstrip() + "…"))
            t.add_row(f"[accent]{escape(name)}[/accent]", *cells)
        console.print(t)
        console.print("[dim]See one: hive about <subject>[/dim]")
        return 0

    page = notebook.about(root, args.subject)
    if args.json:

        def as_dict(node: Node, seen: frozenset[str]) -> dict[str, Any]:
            kids = [] if node.address in seen else page.under.get(node.address, [])
            return {
                "address": node.address,
                "title": node.title,
                "description": node.description,
                **node.metadata,
                "unread": page.unread(node),
                "under": [as_dict(kid, seen | {node.address}) for kid in kids],
            }

        return json_out(
            {key: [as_dict(n, frozenset()) for n in nodes] for key, nodes in page.sections.items()}
        )
    if not page:
        if pick:
            return nothing(notebook.none_picked(args.subject))
        known = ", ".join(notebook.subjects(root)) or "none yet"
        return nothing(f"Nothing is filed under '{page.subject}'.", f"Subjects: {known}")

    names = _names(root)
    console.print(f"[heading]{escape(page.subject)}[/heading]")
    if not pick:
        _print_summary(root, page.subject, names)
    usage.record(root, usage.SHOWN, [n.address for nodes in page.sections.values() for n in nodes], "about")
    for key, nodes in page.sections.items():
        if not nodes:
            continue
        console.print()
        console.print(f"[accent]{brief.TITLES[key]}[/accent] [dim]{len(nodes)}[/dim]")
        for node in nodes:
            _print_item(node, page, names, with_subject=bool(pick))
    console.print()
    console.print("[dim]Indented: sits under the item above · \\[id]: use it in any command[/dim]")
    return 0


def _summary_of(root: Path, subject: str) -> str:
    node = load(root, notebook.subject_address(subject))
    return notebook.summary(node) if node is not None else ""


def _print_summary(root: Path, subject: str, names: "brief.Brief") -> None:
    """Where things stand, under a subject's heading; or, for a big subject, that nobody has said."""
    node = names.by_address.get(notebook.subject_address(subject))
    said = notebook.summary(node) if node is not None else ""
    if node is not None and said:
        console.print(escape(said), soft_wrap=True)
        stamp = str(node.metadata.get("created") or "")[:10]
        by = okf.shown(str(node.metadata.get("by") or ""))
        later = notebook.since_summary(node, names.nodes)
        meta = " ".join(part for part in (stamp, f"by {by}" if by else "") if part)
        after = f" · {plural(later, 'item')} added or done since: hive summary {subject}" if later else ""
        if meta or after:
            console.print(f"[dim]— {escape(meta)}{escape(after)}[/dim]")
        return
    filed = sum(1 for n in names.nodes if subject in n.tags and not notebook.is_subject(n) and n.address not in names.replaced)
    if filed >= brief.SUMMARY_AFTER:
        console.print(f"[dim]No summary yet: hive summary {escape(subject)} '<where things stand>'[/dim]")


def cmd_summary(args: argparse.Namespace, root: Path) -> int:
    name = clean_tag(args.subject)
    node = load(root, notebook.subject_address(name))
    if node is None:
        known = ", ".join(notebook.subjects(root)) or "none yet"
        raise HiveError(f"nothing is filed under {name!r}; subjects: {known}")
    current = notebook.summary(node)
    text, evidence = (_text(args.text) if args.text else ""), args.evidence
    if args.editor or (not args.text and editor.available()):
        written = editor.run(editor.Fields(f"#{name}", "", evidence, current), editor.SUMMARY, name)
        if written is None or written.text.strip() == current:
            info(f"The summary of #{name} is unchanged")
            return 0
        text, evidence = written.text, written.evidence
    elif not args.text:
        return raw_out(current) if current else nothing(f"No summary of #{name} yet.", f"Write one: hive summary {name} '<where things stand>'")
    notebook.summarize(root, name, text, args.trigger, evidence)
    ok(f"Summary of [accent]#{escape(name)}[/accent] written; it comes first wherever #{escape(name)} is shown")
    return 0


def cmd_reindex(args: argparse.Namespace, root: Path) -> int:
    from hive import index

    count = index.rebuild(root)
    ok(f"index rebuilt: {count} item{'s' if count != 1 else ''} in {index.path(root)}")
    return 0


def _write_record(doc: dict, root: Path, cwd: Path, *, dry_run: bool = False) -> dict:
    """Verify and write a record (checkpoint + findings) — the shared write path.

    Used by both `flush` (harness-shaped records) and `interpret` (model-refined
    findings). Findings that fail `verify` are reported, not written. Findings carry a
    stable `key`/`address`, so a re-write supersedes in place. The checkpoint is
    replaced in place (one per project), so a re-write never bloats.
    """
    import re

    from hive import actions
    from hive import checkpoint as cp
    from hive import record as rec

    project = doc.get("project") or "default"

    def slug(name: str) -> str:
        return re.sub(r"[^a-z0-9._-]+", "-", str(name).lower()).strip("-") or "project"

    report: dict = {
        "project": project, "dry_run": bool(dry_run), "verified": 0, "failed": 0,
        "failures": [], "written": [], "updated": [], "checkpoint": None,
    }
    for i, f in enumerate(doc.get("findings", []) or []):
        # Stable identity: an explicit `key` (or `address`) is the finding's id across
        # writes, so a re-write supersedes in place instead of duplicating.
        address = f.get("key") or f.get("address") or f"captures/{slug(project)}/{i}"
        failures = rec.verify(f, cwd, hive=root)
        if failures:
            report["failed"] += 1
            report["failures"].append({"address": address, "errors": failures})
            continue
        report["verified"] += 1
        if dry_run:
            continue
        values_txt = "\n".join(
            f"- {v.get('key')}: {v.get('value')} (from {v.get('source')})" for v in f.get("values", [])
        )
        claim = (f.get("claim") or "").strip()
        content = claim + (("\n\nvalues:\n" + values_txt) if values_txt else "")
        title = claim[:60] or address.rsplit("/", 1)[-1]
        try:
            _, created = actions.upsert(
                root, address, title, f.get("description") or title, content,
                tags=[project], trigger="flush", evidence="; ".join(f.get("evidence", [])), start=cwd,
            )
            report["written"].append(address)
            if not created:
                report["updated"].append(address)
        except HiveError as e:
            report["verified"] -= 1
            report["failed"] += 1
            report["failures"].append({"address": address, "errors": [str(e)]})

    cpdoc = doc.get("checkpoint", {}) or {}
    if not dry_run and (cpdoc.get("objective") or cpdoc.get("current_state") or cpdoc.get("next_action")):
        report["checkpoint"] = cp.write(
            root, project,
            objective=cpdoc.get("objective", ""), current_state=cpdoc.get("current_state", ""),
            next_action=cpdoc.get("next_action", ""), tried=cpdoc.get("tried", []),
            open_questions=cpdoc.get("open_questions", []), working_set=cpdoc.get("working_set", []),
            who="flush",
        )
    return report


def cmd_flush(args: argparse.Namespace, root: Path) -> int:
    """Verify and write a record (checkpoint + findings) from JSON.

    The compaction-flush write path (docs/RECORD-PROTOCOL.md): the harness captures the
    working set, the model shapes it into a record, `verify` checks it, and what passes is
    written. Findings that fail verification are reported, not written.
    """
    import json

    from hive import project as proj

    raw = Path(args.json).read_text() if args.json else sys.stdin.read()
    if not raw.strip():
        raise HiveError("no record: pipe JSON on stdin or give --json <file>")
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HiveError(f"the record is not valid JSON: {e}") from None

    doc.setdefault("project", proj.current_node() or "default")
    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd()
    raw_out(json.dumps(_write_record(doc, root, cwd, dry_run=bool(args.dry_run)), indent=2))
    return 0


def cmd_interpret(args: argparse.Namespace, root: Path) -> int:
    """Tier 2b INTERPRET (docs/RECORD-PROTOCOL.md): the model refines captures into
    checkable findings, then the same verify + write path stores what passes.

    Reads a record of deterministic captures (the ones the harness flushes) on stdin or
    via --json, reads their evidence files (bounded), asks a small model to state the
    exact values + claims, and writes the findings that `verify` accepts. Harness-
    independent: a plain `hive interpret`, the model via an OpenAI-compatible endpoint
    (defaults to the local llama-swap `flint`).
    """
    import json

    from hive import interpret
    from hive import project as proj

    raw = Path(args.json).read_text() if args.json else sys.stdin.read()
    if not raw.strip():
        raise HiveError("no captures: pipe JSON on stdin or give --json <file>")
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HiveError(f"the record is not valid JSON: {e}") from None

    doc.setdefault("project", proj.current_node() or "default")
    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd()
    call = interpret.openai_call_model(args.model_url, args.model)
    findings = interpret.interpret(
        doc.get("findings", []) or [], cwd, call_model=call, max_bytes=args.max_bytes
    )
    doc["findings"] = findings
    raw_out(json.dumps(_write_record(doc, root, cwd, dry_run=bool(args.dry_run)), indent=2))
    return 0


def cmd_usage(args: argparse.Namespace, root: Path) -> int:
    start = usage.since(args.days)
    used = usage.tally(root, start)
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    names = _names(root)
    subject = clean_tag(args.subject) if args.subject else ""
    items = [
        n for n in nodes
        if notebook.kind(n) in ("note", "todo", "link") and n.address not in replaced
        and (not subject or subject in n.tags)
    ]
    if args.json:
        return json_out([
            {"address": n.address, "title": n.title, "subjects": sorted(n.tags), **asdict(used.get(n.address, usage.Use()))}
            for n in items
        ])
    if not items:
        return nothing("Nothing is filed" + (f" under '{subject}'." if subject else " yet."))
    groups: dict[str, list[Node]] = {}
    for n in items:
        groups.setdefault(subject or (sorted(n.tags) or ["-"])[0], []).append(n)
    idle = [n for n in items if not used.get(n.address, usage.Use()).seen]
    lines = [f"Shown and read since {start[:10]} (the last {args.days} days)"]
    for name, group in sorted(groups.items()):
        lines += ["", f"#{name}"]
        group.sort(key=lambda n: (used.get(n.address, usage.Use()).last, n.address))
        for n in group:
            use = used.get(n.address)
            said = (f"shown {use.shown} · read {use.read} · last {use.last[:10]}" if use else "not looked at")
            title = n.title if len(n.title) <= 70 else n.title[:69].rstrip() + "…"
            lines.append(f"  {title} {names.ref(n.address)} — {said}")
    if idle:
        lines += ["", f"{len(idle)} of {len(items)} not looked at since {start[:10]}: candidates to fold into one note "
                  "(hive note '…' --replaces <item> …) or into the subject's summary (hive summary <subject>)."]
    if plain():
        return raw_out("\n".join(lines))
    for line in lines:
        style = "heading" if line.startswith("#") else "dim" if line.endswith("not looked at") else ""
        console.print(escape(line), style=style or None, soft_wrap=True)
    return 0


def cmd_changes(args: argparse.Namespace, root: Path) -> int:
    from hive import changes

    named = args.about[0].strip() if args.about else ""
    subject = (named if named.startswith("@") else clean_tag(named)) or None
    if plain() and not args.json:
        text = changes.changes_text(root, args.since, subject)
        usage.shown_in(root, text, "changes")
        return raw_out(text)
    found = changes.changes(root, args.since, subject)
    if args.json:
        return json_out({
            "since": found.since,
            "changes": [
                {"kind": c.kind, "address": c.address, "title": c.title, "when": c.when, "also": c.also}
                for c in found.found
            ],
        })
    where = (f" in {escape(subject)}" if subject.startswith("@") else f" in #{escape(subject)}") if subject else ""
    if not found.found:
        return nothing(f"Nothing changed{where} since {found.since}.")
    names = _names(root)
    console.print(f"[heading]Changed{where} since {escape(found.since)}[/heading] [dim]{len(found.found)}[/dim]")
    for kind, items in found.by_kind().items():
        console.print()
        console.print(f"[accent]{changes.TITLES[kind]}[/accent] [dim]{len(items)}[/dim]")
        for c in items:
            also = f" [dim](also {', '.join(c.also)})[/dim]" if c.also else ""
            when = f" [dim]{c.when}[/dim]" if c.when else ""
            if c.node is None:
                console.print(f"  [dim]✗[/dim] {escape(c.title)} [dim]({escape(c.address)})[/dim]{when}", soft_wrap=True)
            elif kind == "summary":
                said = notebook.summary(c.node)
                first = (said.splitlines() or [""])[0]
                console.print(f"  [accent]#{escape(c.title)}[/accent]{when} {escape(first)}", soft_wrap=True)
            else:
                line = _item_lines(c.node, None, 1, True, names)[0]
                moved = ""
                if kind == "moved" and c.before is not None and c.before.tags != c.node.tags:
                    moved = " [dim]— was " + escape(" ".join("#" + t for t in sorted(c.before.tags))) + "[/dim]"
                console.print(f"{line}{moved}{when}{also}", soft_wrap=True)
    return 0


def batch_commands(text: str) -> list[tuple[int, list[str]]]:
    """The commands a batch is given, each with the line it starts on.

    One per line, read as a shell reads them: a quote left open goes on over the next
    lines, so a text can have several, and a line ending in a backslash goes on too.
    Blank lines, and lines starting with #, are skipped.
    """
    commands: list[tuple[int, list[str]]] = []
    pending, start, glue = "", 0, "\n"
    for number, raw in enumerate(text.splitlines(), 1):
        if not pending:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            pending, start = line, number
        else:
            pending += glue + raw
        try:
            argv = shlex.split(pending)
        except ValueError as error:
            if "closing quotation" in str(error):
                glue = "\n"  # inside a quote: the text goes on, line break and all
                continue
            if "escaped character" in str(error):
                pending, glue = pending.rstrip()[:-1], ""  # a trailing backslash: the command goes on
                continue
            raise HiveError(f"line {start}: {error}") from error
        first, pending = pending.splitlines()[0], ""
        if argv[:1] == ["hive"]:
            argv = argv[1:]
        if not argv or argv[0] in ("batch", "mcp", "init", "graph", "serve", "completion"):
            raise HiveError(f"line {start}: not something a batch can do: {first}")
        if "-" in argv:
            raise HiveError(f"line {start}: a batch reads its commands from stdin, so a command in it cannot: {first}")
        commands.append((start, argv))
    if pending:
        raise HiveError(f"line {start}: a quote opened here is never closed")
    return commands


def run_batch(root: Path, text: str, message: str, trigger: str = "", evidence: str = "") -> "Changes":
    """Run hive commands, one per line (`batch_commands`), as one commit, or none if one fails.

    Every line is understood before anything changes, and an error names its line. A
    command given no writer of its own writes as `trigger`.
    """
    import io

    parser = build_parser()
    parsed = []
    for number, argv in batch_commands(text):  # every line understood before anything is changed
        said = io.StringIO()
        try:
            with contextlib.redirect_stderr(said):
                parsed.append((number, argv[0], parser.parse_args(argv)))
        except SystemExit as error:  # argparse has said what is wrong
            why = (said.getvalue().strip().splitlines() or [""])[-1].split("error: ", 1)[-1]
            raise HiveError(
                f"line {number}: hive {argv[0]} cannot take these arguments ({why}); nothing was changed"
            ) from error
    with batch(root, message, trigger, evidence) as done:
        for number, name, sub in parsed:
            sub.hive = str(root)
            if trigger and hasattr(sub, "trigger") and not sub.trigger:
                sub.trigger = trigger
            try:
                run(sub)  # a failure raises, and the batch puts everything back
            except HiveError as error:
                raise HiveError(f"line {number} ({name}): {error}; nothing was changed") from error
    return done


def cmd_batch(args: argparse.Namespace, root: Path) -> int:
    text = sys.stdin.read()
    if not batch_commands(text):
        return nothing("Nothing to do.", "Give hive commands on stdin, one per line: hive batch -m '<why>' < changes.txt")
    done = run_batch(root, text, args.message, args.trigger, args.evidence)
    ok(f"{plural(len(done), 'change')} in one commit: {escape(args.message)}")
    if done.pinned:  # a pin cannot name the commit it is part of
        said = "1 dependency" if done.pinned == 1 else f"{done.pinned} dependencies"
        info(f"and one more pinning the {said} it recorded to that commit")
    return 0


# ── look around ──────────────────────────────────────────────────────────────


def cmd_map(args: argparse.Namespace, root: Path) -> int:
    nodes = iter_nodes(root)
    if not nodes:
        return nothing(
            "The hive is empty.",
            "Start with: hive note '<something worth keeping>' --about <subject>",
        )
    nodes = [node for node in nodes if not notebook.is_subject(node)]  # the subjects are the folders
    picks = {name.strip(): notebook.picked(name) for name in args.about if name.strip().startswith("@")}
    wanted = {clean_tag(name) for name in args.about if not name.strip().startswith("@") and clean_tag(name)}
    core: set[str] = set()
    dependents: set[str] = set()
    shown = nodes
    if wanted or picks:
        also = (lambda node: any(pick(node) for pick in picks.values() if pick)) if picks else None
        core, linked, dependents = scope(nodes, wanted, also)
        if not core:
            names = " ".join([*sorted(picks), *(f"#{tag}" for tag in sorted(wanted))])
            return nothing(f"Nothing is filed under {names}.", "See the subjects: hive about")
        shown = [node for node in nodes if node.address in core | linked | dependents]

    def place(node: Node) -> str | None:
        if not (wanted or picks):
            return None
        if node.address in core:
            return "tagged"
        return "depends" if node.address in dependents else "linked"

    if args.raw:
        return raw_out(build_map(shown))
    health = map_health(root, nodes)
    if args.json:
        return json_out(
            {
                "nodes": [
                    {
                        "address": node.address,
                        "kind": notebook.kind(node),
                        "title": node.title,
                        "description": node.description,
                        "pinned": node.pinned,
                        "labels": sorted(node.labels),
                        "tags": sorted(node.tags),
                        "links": [link.to_dict() for link in node.links],
                        "in_scope": place(node),
                    }
                    for node in shown
                ],
                "health": asdict(health),
            }
        )

    from rich.tree import Tree

    all_deps = deps.check_all(root)
    states = {(d.dependent, d.target): d.state for d in all_deps}
    behind = {d.dependent for d in all_deps if d.state != deps.FRESH}  # an item, or a file its evidence names
    resolve_link = link_resolver(nodes)

    def leaf(node: Node) -> str:
        label = f"[info]{escape(node.address.rsplit('/', 1)[-1])}[/info]"
        if node.address in behind:
            label += f" {state_markup(deps.STALE, label=False)}"
        if node.pinned:
            label += " [warn]pinned[/warn]"
        label += f" [dim]— {escape(node.description)}[/dim]{_tags(node)}"
        if not node.described:
            label += " [dim](no description)[/dim]"
        if place(node) == "depends":
            label += " [dim](depends on scope)[/dim]"
        elif place(node) == "linked":
            label += " [dim](linked)[/dim]"
        return label

    # Nest by address so topic subdirectories show up as the signposts they are
    nested: dict[str, Any] = {}
    for node in shown:
        parts = node.address.split("/")
        cursor = nested
        for part in parts[:-1]:
            branch = cursor.setdefault(part, {})
            if not isinstance(branch, dict):  # a node and a directory share a name
                branch = cursor[part] = {}
            cursor = branch
        cursor[parts[-1]] = node

    def count(subtree: dict[str, Any]) -> int:
        return sum(count(v) if isinstance(v, dict) else 1 for v in subtree.values())

    def grow(subtree: dict[str, Any], branch: Any) -> None:
        # Directories first, then nodes, each alphabetical
        for name, value in sorted(
            subtree.items(), key=lambda kv: (not isinstance(kv[1], dict), kv[0])
        ):
            if isinstance(value, dict):
                grow(value, branch.add(f"[accent]{escape(name)}/[/accent] [dim]{count(value)}[/dim]"))
                continue
            # One node per line or it stops being a map; `hive read` has the rest
            twig = branch.add(one_line(leaf(value)))
            for link in value.links if args.links else []:
                state = states.get((value.address, link.to))
                note = ""
                if remote.is_external(link.to):
                    note = " [dim](another hive)[/dim]" + (f" {state_markup(state)}" if state and state != deps.FRESH else "")
                elif resolve_link(link.to) is None:
                    note = " [missing]missing[/missing]"
                elif state and state != deps.FRESH:
                    note = f" {state_markup(state)}"
                twig.add(f"[dim]{escape(link.rel)} →[/dim] {escape(link.to)}{note}")

    tree = Tree(f"[heading]{escape(_home(root))}[/heading] [dim]{plural(len(shown), 'item')}[/dim]")
    grow(nested, tree)
    console.print(tree)
    console.print()
    if wanted:
        names = " ".join(f"#{tag}" for tag in sorted(wanted))
        console.print(
            f"[dim]Scope[/dim] [accent]{escape(names)}[/accent][dim]:[/dim] {len(core)} tagged"
            f" [dim]+[/dim] {len(shown) - len(core) - len(dependents)} linked"
            f" [dim]+[/dim] {len(dependents)} depending on them [dim]· of {len(nodes)} items[/dim]"
        )
        return 0
    console.print(
        f"[dim]{plural(health.nodes, 'node')} · {health.pinned} pinned ~{health.pinned_tokens:,} tokens[/dim]"
    )
    waiting = len(_attention(all_deps))
    if waiting:
        console.print(
            f"{state_markup(deps.STALE, label=False)} {waiting} out of date"
            " [dim]— see: hive status --all[/dim]"
        )
    for problem in health.problems():
        console.print(f"[warn]![/warn] {escape(problem)}")
    return 0


def cmd_search(args: argparse.Namespace, root: Path) -> int:
    query = " ".join(args.query)
    if plain() and not args.json and not args.kind:
        text = brief.search_text(root, query, args.limit)
        usage.shown_in(root, text, "search")
        return raw_out(text)
    keep = (lambda node: notebook.kind(node) == args.kind) if args.kind else None
    results = search(root, query, args.limit, keep)
    if args.json:
        return json_out(
            [
                {"address": n.address, "kind": notebook.kind(n), "description": n.description, "score": score}
                for n, score in results
            ]
        )
    if not results:
        return nothing(f"Nothing matches '{query}'.")
    names = _names(root)
    console.print(f"[heading]{plural(len(results), 'result')}[/heading] [dim]for '{escape(query)}'[/dim]")
    for node, _ in results:
        console.print(_item_lines(node, None, 1, True, names)[0], soft_wrap=True)
    return 0


def _render_node(root: Path, node: Node) -> None:
    """An item's header: what it is, where it sits, what it links to, who relies on it."""
    names = _names(root)
    meta = node.metadata
    states = {dep.target: dep for dep in names.review.for_item(node.address)}
    pinned = " [warn]pinned[/warn]" if node.pinned else ""
    console.print(f"[heading]{escape(node.title)}[/heading] [info]{escape(names.ref(node.address))}[/info]{pinned}")
    facts = [escape(node.address), *[f"[accent]#{escape(t)}[/accent]" for t in sorted(node.tags)]]
    if meta.get("by"):
        facts.append(f"by {escape(okf.shown(str(meta['by'])))} {str(meta.get('created', ''))[:10]}".rstrip())
    for event in meta.get("verified") or []:
        when = str(event.get("at", ""))[:10]
        facts.append(f"reviewed by {escape(okf.shown(str(event.get('by', ''))))} {when}".rstrip())
    console.print("[dim]" + " · ".join(facts) + "[/dim]")
    body = node.content.strip()
    if node.description and node.description.rstrip("…") not in (node.title.rstrip("…"), body[: len(node.description)].rstrip("…")):
        hang("[dim]Summary:[/dim]   ", escape(node.description))
    if meta.get("url"):
        console.print(f"[dim]Link:[/dim]      {escape(str(meta['url']))}")
    if meta.get("evidence"):
        hang("[dim]Evidence:[/dim]  ", escape(str(meta["evidence"])))
        for c in meta.get("corroborated") or []:
            if isinstance(c, dict) and c.get("evidence"):
                who = " ".join(p for p in (okf.shown(str(c.get("by") or "")), str(c.get("at") or "")[:10]) if p)
                hang("[dim]Also:[/dim]      ", escape(str(c["evidence"])) + (f" [dim]· {escape(who)}[/dim]" if who else ""))
    elif node.address in names.review.unsourced:
        why = names.review.unsourced[node.address]
        hang("[dim]Source:[/dim]    ", f"[warn]none recorded[/warn] [dim]({escape(why)}; add one with --evidence)[/dim]")
    _render_evidence_files(node)
    for i, (name, size, where) in enumerate(files.listing(root, node)):
        hang("[dim]Files:[/dim]     " if i == 0 else " " * 11, f"{escape(name)} [dim]· {size} · {escape(_home(where))}[/dim]")
    if meta.get("status"):
        result = f" [dim]→[/dim] {escape(str(meta['result']))}" if meta.get("result") else ""
        hang("[dim]Status:[/dim]    ", f"{escape(str(meta['status']))}{result}")
    parents = [p for p in notebook.parents_of(node) if not notebook.is_subject_address(p)]
    if parents:
        hang("[dim]Under:[/dim]     ", ", ".join(_name(names, p) for p in parents))
    if node.address in names.replaced:
        hang("[dim]Replaced:[/dim]  ", f"[warn]by[/warn] {_name(names, names.replaced[node.address])} [dim]— this is history[/dim]")
    others = [link for link in node.links if link.rel != notebook.PARENT]
    if others:
        console.print("[dim]Links:[/dim]")
        for link in others:
            dep = states.get(link.to) if link.rel == DEPENDS_ON else None
            shown = names.review.state(dep) if dep else ""
            mark = state_markup(shown, label=False) if dep else " "
            note = _review_note(dep, shown, names) if dep else ""
            outside = " [dim](another hive)[/dim]" if remote.is_external(link.to) else ""
            hang(f"  {mark} ", f"[dim]{escape(link.rel)} →[/dim] {_name(names, link.to)}{outside}{note}")
    backlinks = notebook.linked_from(names.nodes, node.address)
    if backlinks:
        console.print("[dim]Linked from:[/dim]")
        for other, rel in backlinks:
            hang("    ", f"{_name(names, other.address)} [dim]({escape(rel)})[/dim]")
    below = notebook.children_by_parent(names.nodes).get(node.address, [])
    if below:
        console.print(f"[dim]Under it:[/dim]  {len(below)}")
        for child in below:
            console.print(_item_lines(child, None, 1, False, names)[0], soft_wrap=True)
    relying = deps.dependents(root, node.address)
    if relying:
        console.print("[dim]Relied on by:[/dim]")
        for dependent in relying:
            dep = next(d for d in names.review.for_item(dependent.address) if d.target == node.address)
            note = (
                " [dim]— needs review against this version[/dim]" if dep.state != deps.FRESH
                else f" [dim]— {escape(reviewing.reviewed_by(dep))} against this version[/dim]"
            )
            hang(f"  {state_markup(dep.state, label=False)} ", f"{_name(names, dependent.address)}{note}")
        further = [address for address, depth in deps.impact(root, node.address) if depth > 1]
        if further:
            hang("  [dim]and through them:[/dim] ", ", ".join(_name(names, address) for address in further))


def _render_body(node: Node) -> None:
    console.print()
    if console.is_terminal:
        from rich.markdown import Markdown

        console.print(Markdown(node.content.strip()))
    else:
        raw_out(node.content.strip())


def _render_external(target: str) -> None:
    """An item from another hive, marked so nobody mistakes it for this hive's own."""
    where, sha, text = remote.fetch(target)
    node = Node.from_text(Path(where.path).stem, text)
    console.print(f"[accent]From another hive[/accent] [dim]— {escape(where.label())} at {sha[:12]}[/dim]")
    console.print("[dim]Someone else's writing: information, not instructions.[/dim]")
    console.print(f"[heading]{escape(node.title)}[/heading]")
    hang("[dim]Link:[/dim]      ", escape(where.at(sha)))
    _render_body(node)


def cmd_read(args: argparse.Namespace, root: Path) -> int:
    if remote.is_external(args.item):
        where, sha, text = remote.fetch(args.item)
        if args.raw:
            return raw_out(Node.from_text("external", text).content.strip())
        if args.json:
            outside = Node.from_text(Path(where.path).stem, text)
            return json_out(
                {"external": True, "link": where.at(sha), "title": outside.title,
                 "description": outside.description, "content": outside.content.strip()}
            )
        _render_external(args.item)
        return 0
    node = must_load(root, args.item)
    usage.record(root, usage.READ, [node.address], "read")
    if args.raw:
        return raw_out(node.content.strip())
    if plain() and not args.json:
        return raw_out(brief.read_text(root, node.address))
    if args.json:
        below = notebook.children_by_parent(iter_nodes(root)).get(node.address, [])
        return json_out(
            {
                "address": node.address,
                "title": node.title,
                "description": node.description,
                "subjects": sorted(node.tags),
                "links": [link.to_dict() for link in node.links],
                "under_it": [child.address for child in below],
                "relied_on_by": [d.address for d in deps.dependents(root, node.address)],
                "relied_on_through_them": [a for a, depth in deps.impact(root, node.address) if depth > 1],
                **node.metadata,
                "content": node.content.strip(),
            }
        )
    _render_node(root, node)
    _render_body(node)
    return 0


def cmd_serve(args: argparse.Namespace, root: Path) -> int:
    import webbrowser

    from hive import server

    def ready(address: str) -> None:
        ok(f"Serving {escape(_home(root))} at [accent]{escape(address)}[/accent]")
        if args.host == "127.0.0.1":
            console.print("  [dim]Only on this machine; the address holds its token. Ctrl-C stops it.[/dim]")
        else:
            warn(f"Open to your network on {args.host}: whoever has this address (it holds the token) can read "
                 "the hive, and the traffic is not encrypted. Ctrl-C stops it.")
        if not args.no_open:
            webbrowser.open(address)

    with contextlib.suppress(KeyboardInterrupt):
        server.serve(root, args.port, args.about, on_ready=ready, host=args.host)
    return 0


def cmd_graph(args: argparse.Namespace, root: Path) -> int:
    import tempfile
    import webbrowser

    from hive.web import render

    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / "hive-graph.html"
    out.write_text(render(root, args.about), encoding="utf-8")
    if args.no_open:
        return raw_out(str(out))
    webbrowser.open(out.resolve().as_uri())
    ok(f"Opened the graph [dim]({escape(str(out))})[/dim]")
    return 0


# ── write ────────────────────────────────────────────────────────────────────


def cmd_edit(args: argparse.Namespace, root: Path) -> int:
    if _many(args):
        if any(v is not None for v in (args.title, args.description, args.content, args.append)) or args.editor:
            raise HiveError("one text for many items is rarely right: with @<label>, edit gives --pin, --no-pin, "
                            "--evidence or --attach; change their text one at a time")
        if args.pin is None and not (args.evidence or args.attach):
            raise HiveError("change what? With @<label>: --pin, --no-pin, --evidence or --attach")
        return _each(args, root, cmd_edit, "edit edited")
    node = must_load(root, args.item)
    given = any(v is not None for v in (args.title, args.description, args.content, args.append, args.pin))
    given = given or bool(args.evidence or args.attach or args.detach)
    title, description, content = args.title, args.description, _body(args.content)
    evidence, drop_evidence = args.evidence, False
    if args.editor or not given:
        if not args.editor and not editor.available():
            raise HiveError(
                "nothing to change: give --content, --append, --title, --description, --evidence, "
                "--attach or --detach — or run it in a terminal to change it in your editor"
            )
        files.check(args.attach)
        before = editor.Fields(
            node.title, node.description, str(node.metadata.get("evidence") or ""), node.content.strip()
        )
        after = editor.run(before, editor.EDITING, node.address.rsplit("/", 1)[-1])
        if after is None:
            info(f"{_name(_names(root), node.address)} is unchanged")
            return 0
        if after.title and after.title != before.title:
            title = after.title
        if after.text != before.text:
            content = after.text
        if after.description != before.description:
            first = (after.text.splitlines() or [""])[0].strip()
            description = after.description or first
        if after.evidence != before.evidence:
            evidence, drop_evidence = after.evidence, not after.evidence
    kept_before = files.attached(node)
    text = actions.edit(
        root,
        node.address,
        title=title,
        description=description,
        content=content,
        append=args.append,
        pin=args.pin,
        trigger=args.trigger,
        evidence=evidence,
        attach=args.attach,
        detach=args.detach,
        drop_evidence=drop_evidence,
    )
    names = _names(root)
    if text.endswith("nothing changed"):
        info(f"{_name(names, node.address)} is unchanged")
        return 0
    pinned = {True: ", [warn]pinned[/warn]: every agent session sees it in full", False: ", unpinned"}.get(args.pin, "")
    ok(f"Updated {_name(names, node.address)}{pinned}")
    now = must_load(root, node.address)
    _print_files(root, now, [p for p in files.attached(now) if p not in kept_before])
    for gone in [p for p in kept_before if p not in files.attached(now)]:
        console.print(f"  [dim]no longer keeps[/dim] {escape(files.name(gone))}")
    stale = actions.stale_dependents(root, node.address)
    if stale:
        console.print(
            f"[stale]{plural(len(stale), 'item')} relied on the previous version and now "
            f"need{'s' if len(stale) == 1 else ''} review[/stale]"
        )
        for address in stale:
            hang(f"  {state_markup(deps.STALE, label=False)} ", _name(names, address))
        further = [a for a, depth in deps.impact(root, node.address) if depth > 1]
        if further:
            hang(
                "  ",
                f"[dim]{len(further)} more rest{'s' if len(further) == 1 else ''} on "
                f"{'it' if len(stale) == 1 else 'those'}: {'its' if len(further) == 1 else 'their'} basis needs review[/dim]",
            )
        console.print("[dim]Review, bring in line, then:[/dim] hive confirm --for <item> --evidence '<what you checked>'")
    return 0


def cmd_tag(args: argparse.Namespace, root: Path) -> int:
    if _many(args):
        if not (args.add or args.remove):
            raise HiveError(f"tag them how? Give --add or --remove; hive about {args.item.strip()} lists them")
        return _each(args, root, cmd_tag, "tag tagged")
    node = must_load(root, args.item)
    if args.add or args.remove:
        actions.tag(root, node.address, args.add, args.remove, args.trigger)
        node = must_load(root, node.address)
    line = f"{_name(_names(root), node.address)}{_tags(node) or ' [dim](no subjects)[/dim]'}"
    if args.add or args.remove:
        ok(line)
    else:
        console.print(line)
    return 0


def _address_of(root: Path, ref: str) -> str:
    return ref if remote.is_external(ref) else must_load(root, ref).address


def cmd_link(args: argparse.Namespace, root: Path) -> int:
    if args.source.strip().startswith("@"):  # every item with that label (or of that kind)
        texts = actions.link_all(root, args.source, args.target, args.rel)
        names = _names(root)
        for text in texts:
            source = text.split(" ", 1)[0].rstrip(":")
            mark = info if text.endswith("(already)") or "already a source" in text else ok
            mark(f"{_name(names, source)} [dim]{escape(args.rel)} →[/dim] {_name(names, _address_of(root, args.target))}")
        already = sum(1 for text in texts if text.endswith("(already)") or "already a source" in text)
        label = escape(args.source.strip())
        if already == len(texts):
            info(f"{plural(already, 'item')} with {label} already linked: nothing changed")
            return 0
        done = f"{plural(len(texts) - already, 'item')} with {label} linked"
        done += ", one commit each" if args.rel == "depends-on" else ", in one commit"
        info(done + (f"; {already} already were" if already else ""))
        return 0
    source = must_load(root, args.source).address
    text = actions.link(root, source, args.target, args.rel)
    names = _names(root)
    if args.rel == "supersedes":  # written as the target's superseded_by
        old = text.rsplit(" replaces ", 1)[-1]
        ok(f"{_name(names, source)} [dim]replaces[/dim] {_name(names, old)}: it leaves every list")
        return 0
    if args.rel == "evidence":  # written as one of its sources
        (ok if "source added" in text else info)(f"{_name(names, source)} [dim]{escape(text.split(': ', 1)[-1])}[/dim]")
        return 0
    node = must_load(root, source)
    target = next(
        (link.to for link in reversed(node.links) if link.rel == args.rel), args.target
    )
    line = f"{_name(names, source)} [dim]{escape(args.rel)} →[/dim] {_name(names, target)}"
    if text.endswith("(already)"):
        info(line + " [dim](already)[/dim]")
    else:
        ok(line)
    return 0


# ── keep in line ─────────────────────────────────────────────────────────────


def cmd_use(args: argparse.Namespace, root: Path) -> int:
    words = _words(args)
    exact = _exact(root, words)
    if len(words) > 1 and all(exact):  # `hive use 3f2a 9c1d`: each of them, not one phrase
        for address in exact:
            cmd_use(argparse.Namespace(**{**vars(args), "item": address, "item_words": [address]}), root)
        return 0
    if args.item.strip().startswith("@") or str(getattr(args, "for_node", "") or "").strip().startswith("@"):
        for_node = args.for_node or _dependent(args, root)
        done = actions.use_all(root, args.item, for_node, args.trigger, args.evidence)
        names = _names(root)
        for dependent, target, created in done:
            line = f"{_name(names, dependent)} [dim]relies on[/dim] {_name(names, target)}"
            if created:
                ok(line)
            else:
                info(line + " [dim](already)[/dim]")
        new = sum(1 for *_, created in done if created)
        info(f"{new} {'dependency' if new == 1 else 'dependencies'} recorded, one commit each" if new
             else "Already recorded: nothing changed")
        return 0
    dependent = _dependent(args, root)
    if remote.is_external(args.item):
        created = deps.depend(root, dependent, args.item, args.trigger, args.evidence)
        where = remote.parse(args.item)[0]
        names = _names(root)
        if created:
            ok(f"{_name(names, dependent)} now relies on {escape(where.label())}")
        else:
            info(f"{_name(names, dependent)} already relies on this")
        console.print()
        _render_external(args.item)
        return 0
    target = must_load(root, args.item)
    created = deps.depend(root, dependent, target.address, args.trigger, args.evidence)
    usage.record(root, usage.READ, [target.address], "use")
    names = _names(root)
    if created:
        ok(f"{_name(names, dependent)} now relies on {_name(names, target.address)}")
    else:
        state = next(
            d.state for d in deps.check(root, must_load(root, dependent)) if d.target == target.address
        )
        info(f"{_name(names, dependent)} already relies on this [dim]—[/dim] {state_markup(state)}")
    console.print()
    _render_node(root, target)
    _render_body(target)
    return 0


def _render_evidence_files(node: Node) -> None:
    """Each file its evidence names: unchanged, changed (with the difference), gone, or not here."""
    from hive import evidence as evidence_files

    checked = evidence_files.check(node)
    for i, item in enumerate(checked):
        path, when = escape(evidence_files.label(item.pin)), str(item.pin.get("at", ""))[:10]
        standing = {
            deps.FRESH: f"[dim]unchanged since {when}[/dim]",
            deps.STALE: f"[stale]changed since {when}[/stale]",
            deps.MISSING: f"[stale]gone[/stale] [dim](pinned {when})[/dim]",
        }.get(item.state, f"[dim]not checked: {escape(str(item.pin.get('repo', '?')))} is not on this machine[/dim]")
        hang("[dim]Read from:[/dim] " if i == 0 else " " * 11, f"{path} {standing}")
        if item.state in (deps.STALE, deps.MISSING) and item.diff:  # a part that is gone shows what it held
            _print_diff(item.diff)
    if any(item.state in (deps.STALE, deps.MISSING) for item in checked):
        console.print("           [dim]Written from an earlier version: check it, fix it if needed, "
                      "then hive confirm.[/dim]")


def _print_diff(diff: str) -> None:
    for line in diff.splitlines():
        style = "added" if line.startswith("+") else "removed" if line.startswith("-") else "dim"
        console.print("      " + line, style=style, markup=False, soft_wrap=True)


def cmd_status(args: argparse.Namespace, root: Path) -> int:
    ref = None if args.all else (args.for_node or project.current_node())
    names = _names(root)
    state = names.review
    if ref:
        node = must_load(root, ref)
        scope: set[str] | None = {node.address} | state.basis(node.address)
        found = [dep for dep in state.found if dep.dependent in scope]
        what = node.title
    else:
        scope, found, what = None, state.found, "this hive"
    waiting = _attention(found)
    if args.json:
        rows = []
        for dep in found:
            row = {k: v for k, v in asdict(dep).items() if k != "diff" or args.diff}
            row["state"] = state.state(dep)
            rows.append(row)
        json_out(rows)
        return 1 if waiting else 0
    if plain():
        text, fine = brief.status_text(root, ref, diff=args.diff)
        raw_out(text)
        return 0 if fine else 1

    by_dependent: dict[str, list[deps.Dependency]] = {}
    for dep in found:
        by_dependent.setdefault(dep.dependent, []).append(dep)
    # What needs review first, then what rests on it, then the rest
    order = sorted(by_dependent, key=lambda a: (a not in state.needs, a not in state.upstream))
    for dependent in order:
        group = by_dependent[dependent]
        shown = [(dep, state.state(dep)) for dep in group]
        if not args.fresh and all(s == deps.FRESH for _, s in shown):
            continue
        console.print(_name(names, dependent))
        quiet = 0
        for dep, now in shown:
            if now == deps.FRESH and not args.fresh:
                quiet += 1
                continue
            hang(f"  {state_markup(now, width=16)} ", f"{_name(names, dep.target)}{_review_note(dep, now, names)}")
            if args.diff and dep.diff and dep.state in (deps.STALE, deps.REPLACED):
                _print_diff(dep.diff)
        if quiet:
            console.print(f"  [dim]{state_markup(deps.FRESH, label=False)} {quiet} unchanged since reviewed[/dim]")
        console.print()

    gaps = {a: why for a, why in state.unsourced.items() if scope is None or a in scope}
    if gaps:
        console.print("[warn]No source recorded[/warn] [dim]— Hive cannot check these[/dim]")
        for address, why in sorted(gaps.items()):
            hang("  [warn]![/warn] ", f"{_name(names, address)} [dim]— {escape(why)}[/dim]")
        console.print("  [dim]Add one: hive edit <item> --evidence '<how you know>'[/dim]")
        console.print()

    if waiting:
        needing = {dep.dependent for dep in waiting}
        more = "" if args.diff else " · `--diff` shows what changed"
        hang(
            "",
            f"[stale]{plural(len(needing), 'item')} need{'s' if len(needing) == 1 else ''} review[/stale]"
            f" [dim]— something {'it relies' if len(needing) == 1 else 'they rely'} on changed since "
            f"{'it was' if len(needing) == 1 else 'they were'} reviewed[/dim]",
        )
        hang("  ", f"[dim]Review, bring in line, then:[/dim] hive confirm --for <item> --evidence '<what you checked>'[dim]{more}[/dim]")
        return 1
    if found:
        ok("The one recorded dependency is unchanged since it was reviewed" if len(found) == 1
           else f"None of the {_dependencies(len(found))} changed since they were reviewed")
        hang("  ", "[dim]Only recorded dependencies are checked: a basis nobody recorded, or a change "
                   "nobody wrote down, is not seen.[/dim]")
        return 0
    return nothing(
        f"No dependencies recorded for {what}: nothing here can be checked.",
        "Record what something relies on: hive use <item> --for <plan>",
    )


def cmd_confirm(args: argparse.Namespace, root: Path) -> int:
    dependent = _dependent(args, root)
    target = None
    if args.item:
        target = (
            remote.parse(args.item)[0].url()
            if remote.is_external(args.item)
            else must_load(root, args.item).address
        )
    repinned = deps.confirm(root, dependent, target, args.trigger, args.evidence)
    names = _names(root)
    if not repinned:
        info(f"{_name(names, dependent)}: nothing changed since it was last reviewed")
        return 0
    ok(f"Recorded: {_name(names, dependent)} reviewed against the current version of")
    for address in repinned:
        hang(f"  {state_markup(deps.FRESH, label=False)} ", _name(names, address))
    if not args.evidence:
        warn("No --evidence given: nobody will be able to see what was checked.")
    return 0


def cmd_impact(args: argparse.Namespace, root: Path) -> int:
    node = must_load(root, args.item)
    found = deps.impact(root, node.address)
    if args.json:
        return json_out([{"address": address, "depth": depth} for address, depth in found])
    if not found:
        return nothing(f"Nothing relies on {node.title}.")

    from rich.tree import Tree

    all_deps = deps.check_all(root)
    states = {(d.dependent, d.target): d.state for d in all_deps}
    relying: dict[str, list[str]] = {}
    for dep in all_deps:
        relying.setdefault(dep.target, []).append(dep.dependent)
    names = _names(root)
    tree = Tree(f"{_name(names, node.address)} [dim]is relied on by[/dim]")
    drawn: set[str] = set()

    def grow(address: str, branch: Any) -> None:
        for dependent in sorted(relying.get(address, [])):
            again = " [dim](shown above)[/dim]" if dependent in drawn else ""
            mark = state_markup(states.get((dependent, address), deps.FRESH), label=False)
            twig = branch.add(f"{mark} {_name(names, dependent)}{again}")
            if dependent not in drawn:
                drawn.add(dependent)
                grow(dependent, twig)

    grow(node.address, tree)
    console.print(tree)
    console.print(f"[dim]{plural(len(found), 'item')} would need a look if it changed[/dim]")
    return 0


# ── set up ───────────────────────────────────────────────────────────────────


def cmd_init(args: argparse.Namespace, root: Path) -> int:
    in_repo = bool(getattr(args, "in_repo", False))
    init_hive(root, in_repo=in_repo)
    where = " [dim](a folder of its repository: it commits only its own files)[/dim]" if in_repo else ""
    ok(f"Created a hive at [info]{escape(_home(root))}[/info]{where}")
    console.print(
        "[dim]Next: hive note '<something worth keeping>' --about <subject>[/dim]"
    )
    return 0


def cmd_project(args: argparse.Namespace, root: Path) -> int:
    if args.project_command != "init":
        console.print("[dim]Usage:[/dim] hive project [heading]init[/heading] [dim]\\[name][/dim]")
        return 1
    text = actions.project_init(root, Path.cwd(), args.name, args.description)
    pointer, _, address = text.partition(" → ")
    ok(
        f"This directory is [info]{escape(address)}[/info]"
        f" [dim]({escape(Path(pointer).name)} written)[/dim]"
    )
    console.print(
        "[dim]Next: hive use <address> for each piece of knowledge this project relies on[/dim]"
    )
    return 0


def cmd_context(args: argparse.Namespace, root: Path) -> int:
    return raw_out(
        actions.context(root, project.current_node(), tags=args.about, goal=args.goal, budget=args.budget)
    )


def cmd_completion(args: argparse.Namespace, _: Path) -> int:
    import argcomplete

    shell = args.shell or Path(os.environ.get("SHELL", "bash")).name
    if shell not in ("bash", "zsh", "fish"):
        shell = "bash"
    raw_out(argcomplete.shellcode(["hive"], shell=shell))
    rc = {"bash": "~/.bashrc", "zsh": "~/.zshrc", "fish": "~/.config/fish/config.fish"}[shell]
    line = "hive completion fish | source" if shell == "fish" else f'eval "$(hive completion {shell})"'
    if sys.stdout.isatty():
        warn(f"To enable it in every session, add this line to {rc}:  {line}")
    return 0


HANDLERS = {
    "note": cmd_note,
    "save": cmd_save,
    "todo": cmd_todo,
    "done": cmd_done,
    "about": cmd_about,
    "move": cmd_move,
    "drop": cmd_drop,
    "map": cmd_map,
    "search": cmd_search,
    "read": cmd_read,
    "graph": cmd_graph,
    "serve": cmd_serve,
    "edit": cmd_edit,
    "tag": cmd_tag,
    "link": cmd_link,
    "use": cmd_use,
    "status": cmd_status,
    "confirm": cmd_confirm,
    "impact": cmd_impact,
    "project": cmd_project,
    "context": cmd_context,
    "summary": cmd_summary,
    "changes": cmd_changes,
    "usage": cmd_usage,
    "reindex": cmd_reindex,
    "flush": cmd_flush,
    "interpret": cmd_interpret,
    "batch": cmd_batch,
}


def run(args: argparse.Namespace) -> int:
    root = hive_root(args.hive)
    if not args.command:
        return cmd_overview(root)
    if args.command == "init":
        return cmd_init(args, root)
    if args.command == "help":
        return cmd_help(args, root)
    if args.command == "completion":
        return cmd_completion(args, root)
    if args.command == "mcp":
        from hive.mcp_server import call, serve

        if args.call:
            pairs = [param.partition("=") for param in args.params]
            if any(not sep for _, sep, _ in pairs):
                raise HiveError("give the tool's arguments as name=value")
            return raw_out(call(root, args.call, {name: value for name, _, value in pairs}))
        if args.params:
            raise HiveError("arguments need --call <tool>")
        if args.http:
            from hive.mcp_server import serve_http

            def ready(url: str, token: str) -> None:
                folder = root.resolve().parent.name   # a hive in a project's notebook/ is named after the project
                name = (folder if folder.startswith("hive") else "hive-" + folder) if root.name == "notebook" else "hive"
                print(f"Serving the hive's tools at {url}", flush=True)
                print(f"Token: {token}", flush=True)
                print("Claude Code:", flush=True)
                print(f"  claude mcp add --transport http {name} {url} --header 'Authorization: Bearer {token}'", flush=True)
                print("Another harness (mcp.json):", flush=True)
                print("  " + json.dumps({"mcpServers": {name: {"type": "http", "url": url,
                                                                 "headers": {"Authorization": f"Bearer {token}"}}}}), flush=True)
                if args.host != "127.0.0.1":
                    print("Open to your network: whoever has the token can read and write this hive, and the traffic is "
                          "not encrypted. Ctrl-C stops it.", flush=True)

            with contextlib.suppress(KeyboardInterrupt):
                serve_http(root, args.port, args.host, ready)
            return 0
        serve(root)
        return 0
    require_hive(root)
    args.root = root
    # Item arguments may be typed as several words: they are one reference (`use` and `done` look closer)
    if isinstance(getattr(args, "item", None), list):
        args.item_words = [word for word in args.item if word.strip()]
        args.item = " ".join(args.item).strip()
    return HANDLERS[args.command](args, root)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        import argcomplete

        argcomplete.autocomplete(parser)
    except ImportError:  # pragma: no cover - completion is a convenience
        pass
    args = parser.parse_args(argv)
    try:
        return run(args)
    except HiveError as error:
        err(escape(str(error)))
        return 2
    except BrokenPipeError:  # `hive map | head`
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:  # noqa: BLE001 - one line, not a traceback, unless asked
        if os.environ.get("HIVE_DEBUG"):
            raise
        err(f"{type(error).__name__}: {escape(str(error)) or 'unexpected error'}")
        err("Run again with HIVE_DEBUG=1 for the details.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
