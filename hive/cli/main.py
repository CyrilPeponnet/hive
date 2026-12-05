"""The `hive` command.

Reading commands render here, from the data, so a person gets colour, trees
and tables. Writing commands go through `hive.actions` and `hive.deps`, the
same functions the MCP server calls, so a person and an agent change the hive
the same way.
"""

import argparse
import contextlib
import json
import os
import shlex
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from hive import __version__
from hive.cli import editor
from hive.cli.console import (
    HELP_STYLES,
    console,
    err,
    escape,
    hang,
    info,
    json_out,
    nothing,
    ok,
    plain,
    plural,
    raw_out,
    state_markup,
    table,
    warn,
)
from hive.core import files, okf
from hive.core.store import (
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
    load,
    must_load,
    replacements,
    require_hive,
)
from hive.model import actions, notebook, project
from hive.research import interpret
from hive.tracking import deps, remote
from hive.tracking import review as reviewing
from hive.views import brief, usage
from hive.views.map import map_health

TAGLINE = "a shared notebook for you and your agents"

# The commands, in the order and the groups a person meets them. The parser's
# help strings, the examples under `--help`, `hive help` and the overview `hive`
# prints on its own all come from here.
GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Write",
        [
            ("add", "add an item: a note, a to-do (@todo) or a link (a URL), with its @tags"),
            ("done", "close a to-do or a link, saying what came of it; --dead-end: it went nowhere"),
            ("edit", "change an item, or describe a tag (edit @tag '…')"),
            ("tag", "give an item @tags, or take them off (--remove)"),
            ("link", "link two items (--type covers); --type depends-on is checked"),
            ("drop", "remove an item for good"),
        ],
    ),
    (
        "Look",
        [
            ("list", "what some @tags pick, as an outline; words search; nothing: every tag"),
            ("read", "one item in full, with what relies on it; also a URL into another hive"),
            ("serve", "the hive in the browser, live, on this machine only"),
        ],
    ),
    (
        "Check",
        [
            ("review", "what needs review (exit 1 if any); review <item> '<why>': you checked it"),
        ],
    ),
    (
        "Upkeep",
        [
            ("batch", "make several changes, read from stdin, as one commit"),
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
EVERYDAY = {"add", "done", "list", "read", "edit", "tag", "review"}
# Still there for what drives Hive from outside (the context manager), not listed
HIDDEN = {
    "flush": "verify and write a record (checkpoint + findings) from JSON: the compaction-flush path",
    "interpret": "Tier 2b: the model refines captures into findings, then writes what verifies",
}
HELP = {name: text for _, commands in GROUPS for name, text in commands} | HIDDEN

EXAMPLES = {
    "add": [
        "hive add 'Token bucket holds up to 2k req/s' @rate-limiting --evidence 'load test, 12 May'",
        "hive add 'Get three quotes' @todo @heating",
        "hive add 'Ask about the grant' @todo --under 'heat pump plan'",
        "hive add https://example.com/review 'Quiet below 40 dB; no smart controls' @heating @competitor",
        "hive add https://example.com/article 'why read it: the grant rules changed' @heating @unread",
        "hive add - --name budget @money < budget.md",
        "",
        "@tag: which section it belongs to (one of several of its kind: @competitor).",
        "--under: which one item it belongs to (a lead, a finding, a source for that item).",
        "--link: how it relates to an item elsewhere (--link extraction:covers).",
    ],
    "list": [
        "hive list                          # every tag, with what it holds",
        "hive list @heating                 # the topic as an outline",
        "hive list @todo                    # every open to-do; @unread, @done, @dead-end, @pinned too",
        "hive list @heating grant           # words search within the tag",
        "hive list @heating @competitor --against @feature   # compare",
        "hive list @heating --since 7d      # what changed",
    ],
    "review": [
        "hive review                        # what needs review; exit 1 if anything does",
        "hive review --all --diff",
        "hive review 'kitchen plan' 'replanned to the new budget'",
    ],
    "usage": ["hive usage", "hive usage heating --days 30"],
    "reindex": ["hive reindex"],
    "batch": ["hive batch -m 'tidy heating' < changes.txt   # one hive command per line"],
    "serve": ["hive serve", "hive serve --port 8765 --about heating --no-open"],
    "done": [
        "hive done 'three quotes' 'Going with GreenHeat, £6,400'",
        "hive done 3f2a shipped in PR 214",
        "hive done 'audio input' 'every tool already exports text' --dead-end",
    ],
    "read": ["hive read budget", "hive read https://github.com/o/r/blob/main/heating/sizing.md"],
    "edit": [
        "hive edit @heating 'Going with GreenHeat; installed in May'   # what a tag is, where it stands",
        "hive edit 3f2a 'The new text'",
        "hive edit budget --content - < budget.md",
        "hive edit 'kitchen plan' --append 'Builder starts in May.'",
        "hive edit dates --evidence 'booking confirmation, 6 September'   # add a source",
        "hive edit 'stray note' --under 'stripe article'",
    ],
    "tag": [
        "hive tag 'kitchen plan' @money",
        "hive tag 'kitchen plan' @pinned --remove @inbox",
        "hive tag @urgent @this-week        # every item with @urgent gets @this-week",
    ],
    "link": [
        "hive link otter extraction --type covers",
        "hive link 'heating plan' 'heat loss survey' --type depends-on   # flagged when the survey changes",
        "hive link 'heating plan' 'heat loss survey' --type evidence",
    ],
    "drop": ["hive drop old idea"],
    "mcp": ["hive mcp            # what the agent's client starts", "hive mcp --call hive_list tags=@trip"],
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
            epilog=("Examples:\n" + "\n".join(f"  {e}" if e else "" for e in examples)) if examples else None,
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


    # The verbs
    p = command("add")
    p.add_argument(
        "words", nargs="*", metavar="TEXT | URL | @TAG",
        help="what to keep (the first line is what lists show; '-' reads stdin; none, in a terminal: your "
        "editor), a URL to make it a link, and @tags: your own, or @todo, @unread, @pinned",
    ).completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument(
        "--under", action="append", default=[], metavar="ITEM",
        help="the item it came from; it takes that item's first tag (repeatable)",
    ).completer = _complete_address  # type: ignore[attr-defined]
    p.add_argument(
        "--link", action="append", default=[], metavar="ITEM[:TYPE]",
        help="link it to an item: any type (covers), depends-on (flagged when that changes), evidence (repeatable)",
    ).completer = _complete_address  # type: ignore[attr-defined]
    provenance(p)
    p.add_argument("--attach", action="append", default=[], metavar="FILE", help="keep a file with it: a PDF, a photo… (repeatable)")
    p.add_argument("--name", default="", help="its file name in its folder, so later commands can name it (budget)")
    p.add_argument("--title", default="", help="default: the first line")
    p.add_argument("--description", default="", help="the line lists show (default: the first line)")
    p.add_argument("-e", "--editor", action="store_true", help="write it in $VISUAL / $EDITOR")
    p.add_argument("--new", action="store_true", help="add it even if an existing item seems to say the same")
    p.add_argument(
        "--corroborate", action="store_true",
        help="if an existing note already says this, add this --evidence to it instead of writing a new one",
    )
    p.add_argument(
        "--replaces", action="append", default=[], metavar="ITEM",
        help="an item this one replaces: it leaves every list and brief, and stays readable (repeatable)",
    ).completer = _complete_address  # type: ignore[attr-defined]

    p = command("list")
    p.add_argument(
        "words", nargs="*", metavar="@TAG | WORD",
        help="@tags pick the items carrying every one (@todo, @unread, @done, @dead-end, @pinned, @link, @note "
        "too); words search among them; nothing: every tag",
    ).completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument(
        "--since", metavar="WHEN",
        help="only what changed since then: a date (2026-11-14), a span (7d, 2w), an item (the last report) "
        "or a commit",
    )
    p.add_argument("--against", default="", metavar="@TAG", help="compare each item with the items carrying this tag")
    p.add_argument("--type", default="", metavar="WORD", help="with --against: only links of this type (covers)")
    p.add_argument("--flat", action="store_true", help="one item per line, nothing nested")
    p.add_argument("--all", dest="whole", action="store_true", help="every item, where a long list is cut short")
    as_json(p)

    p = command("review")
    p.add_argument("item", nargs="?", default="", help="what relies on something (default: this project, else all)").completer = _complete_address  # type: ignore[attr-defined]
    p.add_argument("why", nargs="?", default="", help="what you checked: records that you reviewed it against what changed")
    p.add_argument("--on", default="", metavar="ITEM", help="only the dependency on this item")
    p.add_argument("--all", action="store_true", help="the whole hive, even inside a project")
    p.add_argument("--diff", action="store_true", help="show what changed")
    p.add_argument("--fresh", action="store_true", help="list unchanged dependencies too, with who reviewed them")
    p.add_argument("--evidence", default="", help=argparse.SUPPRESS)
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)
    as_json(p)

    # Notebook
    p = command("done")
    item(p, help="the to-do or link (its \\[id], address or a few words), then what came of it ('-' reads it "
         "from stdin); several ids close each")
    p.set_defaults(result="")  # the result is the last argument ('-' reads stdin)
    p.add_argument("--dead-end", action="store_true", help="it went nowhere: closed with why, so nobody tries it again")
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)

    # Find
    p = command("read")
    item(p, help="its address, its name, a few words of it, or a URL into another hive")
    p.add_argument("--raw", action="store_true", help="the body only, exactly as stored")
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

    p = command("serve")
    p.add_argument("--port", type=int, default=0, help="the port (default: a free one)")
    p.add_argument(
        "--host", default="127.0.0.1",
        help="where to listen (default: 127.0.0.1, this machine only); 0.0.0.0 opens it to your network: "
        "the token still guards it, but the traffic is not encrypted",
    )
    p.add_argument("--about", "--tag", dest="about", default="", metavar="@TAG", help="open on this tag").completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--no-open", action="store_true", help="print the address without opening it")

    # Change
    p = command("edit")
    item(p, help="its \\[id], address, name or a few words; @tag: that tag's description. After an \\[id] or a @tag, "
         "the words that follow are its new text")
    p.add_argument("--under", default="", metavar="ITEM", help="put it under this item").completer = _complete_address  # type: ignore[attr-defined]
    p.add_argument("--top", action="store_true", help="take it out from under its parent")
    p.add_argument("--branch", action="store_true", help="with --under or --top: what sits under it comes too")
    p.add_argument("--content", help="replace the body ('-' reads stdin)")
    p.add_argument("--append", help="add a paragraph to the body")
    p.add_argument("--title")
    p.add_argument("--description")
    p.set_defaults(pin=None)  # pinning is a tag: hive tag <item> @pinned
    p.add_argument("--evidence", default="", help="how this is known; stored as the item's source (alone: adds a source)")
    p.add_argument("--attach", action="append", default=[], metavar="FILE", help="keep a file with it: a PDF, a photo… (repeatable)")
    p.add_argument("--detach", action="append", default=[], metavar="NAME", help="stop keeping the file of this name with it")
    p.add_argument("-e", "--editor", action="store_true", help="change it in $VISUAL / $EDITOR (the default in a terminal when nothing else is given)")
    p.add_argument(
        "--trigger", default="", help="who or what is writing (env: HIVE_TRIGGER; default: the agent whose shell this is, else operator, "
        "the person here)"
    )

    p = command("tag")
    item(p, help="the item (its \\[id], address or a few words) and the @tags to give it; a @tag first, with others "
         "after it: every item with that one")
    p.add_argument(
        "--remove", action="append", default=[], metavar="@TAG", help="a tag to take off (repeatable)"
    ).completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument(
        "--as-section", default="", metavar="@TAG",
        help="the item is a heading (Competitors): what sits under it gets this tag and leaves it; its words "
        "become the tag's description, and it goes",
    ).completer = _complete_tag  # type: ignore[attr-defined]
    p.add_argument("--trigger", default="", help=argparse.SUPPRESS)

    p = command("link")
    one_item(p, "source", "the item the link starts from (quote several words), or @tag for every item with it")
    one_item(p, "target", "the item it points to, or a URL into another hive")
    p.add_argument(
        "--type", dest="rel", default="related", metavar="WORD",
        help="any word (covers, cites…; default related). depends-on: flagged when the target changes; "
        "evidence: one of its sources; supersedes: it replaces the target",
    )

    p = command("drop")
    item(p, help="the item (its \\[id], address or a few words); @tag: the tag's own description, once nothing "
         "carries it")
    p.add_argument("--force", action="store_true", help="also cut the links of what sits under it; with @tag: drop "
                   "every item carrying it, then the tag")

    p = command("batch")
    p.add_argument("-m", "--message", default="changes made together", help="what the changes are for, as the commit says")
    provenance(p)

    # Dependencies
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

    `hive done 3f2a 9c1d` is two items, `hive done rate limits` the words of one: only exact
    names are taken one by one, so words that happen to name an item are still read as a phrase.
    """
    from hive.core.store import exact_item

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
    """Its tags, the ones its folders are named after first, then its own labels."""
    return "".join(f" [accent]@{escape(tag)}[/accent]" for tag in notebook.tags_of(node)) + _labels(node)


def _labels(node: Node) -> str:
    shown = sorted(node.labels - {notebook.DEAD_END})  # a dead end says so by its mark
    return "".join(f" [info]@{escape(label)}[/info]" for label in shown)


def _names(root: Path) -> "brief.Brief":
    return brief.Brief(root)


def _name(names: "brief.Brief", address: str) -> str:
    """An item as a person reads it in a line: its title, then its handle, dimmed."""
    node = names.by_address.get(address)
    if node is None:
        return escape(names.name(address))
    return f"{escape(brief._cut(node.title, 70))} [dim]{escape(names.ref(address))}[/dim]"


def _short(names: "brief.Brief", address: str) -> str:
    """An item as a list of others names it: a short title, then its handle, dimmed."""
    node = names.by_address.get(address)
    if node is None:
        return escape(names.name(address))
    return f"{escape(brief._cut(node.title, 40))} [dim]{escape(names.ref(address))}[/dim]"  # noqa: SLF001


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
        line += f" [dim]·[/dim] {plural(len(notebook.subjects(root)), 'tag')}"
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



def _split_add(words: list[str]) -> tuple[str, str, list[str]]:
    """`add`'s arguments as (text, url, tags): an argument that is exactly @name is a tag, one starting with http the URL."""
    tags = [word for word in words if notebook.is_tag_word(word)]
    urls = [word for word in words if word.strip().startswith(("http://", "https://")) and " " not in word.strip()]
    if len(urls) > 1:
        raise HiveError("one URL per item: add each link on its own")
    rest = [word for word in words if word not in tags and word not in urls]
    return _text(rest) if rest else "", (urls[0].strip() if urls else ""), tags


def cmd_add(args: argparse.Namespace, root: Path) -> int:
    text, url, tags = _split_add(args.words)
    if args.editor or (not text and not url):
        if not args.editor and not editor.available():
            raise HiveError("nothing to add: give the text ('-' reads stdin), a URL, or run it in a terminal to "
                            "write it in your editor")
        files.check(args.attach)
        written = editor.run(editor.Fields(args.title, "", args.evidence, text), editor.WRITING, "note")
        if written is None or not written.text:
            info("Nothing written, nothing saved")
            return 0
        text, args.title, args.evidence = written.text, written.title, written.evidence
    topic = notebook.current_topic(root) if not args.under else ""
    new_sections: list[str] = []
    if topic:  # filed in the topic you are on, as a section of it, unless a tag names another topic
        own = notebook.split_tags(tags)[0]
        known = notebook.subjects(root)
        new_sections = [t for t in own if t not in known and topic not in own]
        tags = [*tags, *(f"@{t}" for t in notebook.with_topic(root, own, topic) if t not in own)]
        tags = sorted(tags, key=lambda t: notebook.tag_name(t) != topic)  # the topic first: its folder
    try:
        node, created = notebook.add(
            root, text, url, tags, args.under, links=args.link, evidence=args.evidence, files=args.attach,
            name=args.name, title=args.title, description=args.description, new=args.new,
            replaces=args.replaces, trigger=args.trigger,
        )
    except notebook.AlreadySaidError as same:
        if not args.corroborate:
            raise
        if not args.evidence.strip():
            raise HiveError(f"{same} — to corroborate it, give your source with --evidence") from None
        held, added = notebook.corroborate(root, same.node.address, args.evidence, args.trigger)
        names = _names(root)
        count = len(notebook.sources(held))
        (ok if added else info)(f"Already known as {_name(names, held.address)}"
                                + (f": your source is added to it ({count} sources)" if added else ", with this source"))
        return 0
    names = _names(root)
    if not created:
        what = "Already saved" if notebook.is_link(node) else "Already on the list"
        info(f"{what} [dim]{escape(names.ref(node.address))}[/dim]{_tags(node)}")
        return 0
    state = ""
    if notebook.is_link(node):
        state = " [dim]· read[/dim]" if node.metadata.get("status") == notebook.DONE else " [warn]· unread[/warn]"
    parents = [p for p in notebook.parents_of(node) if not notebook.is_subject_address(p)]
    where = f" under {_name(names, parents[0])}" if parents else ""
    pinned = ", [warn]pinned[/warn]: every agent session sees it in full" if node.pinned else ""
    todo = " [warn]to do[/warn]" if notebook.is_todo(node) else ""
    ok(f"Added [info]{escape(names.ref(node.address))}[/info]{todo}{_tags(node)}{where}{state}{pinned}")
    for tag in [t for t in new_sections if topic in node.tags]:
        hang("  ", f"[dim]@{escape(tag)} is new: a section of @{escape(topic)}, the topic you are on "
                   f"(a topic of its own? describe it first: hive edit @{escape(tag)} '…')[/dim]")
    if parents and not notebook.split_tags(tags)[0]:
        console.print(f"  [dim]@{escape(notebook._first_tag(node))} from its parent[/dim]")  # noqa: SLF001
    folded = notebook.replaces(iter_nodes(root), node.address)
    if folded:
        hang("  [dim]replaces[/dim] ", ", ".join(_name(names, a) for a in folded))
    _print_files(root, node, files.attached(node))
    relies = [link.to for link in node.links if link.rel == DEPENDS_ON]
    if relies:
        console.print(f"  [dim]relies on[/dim] {', '.join(_name(names, r) for r in relies)}")
    if node.tags == {notebook.INBOX} and not tags and not args.under:
        warn("No @tag or --under given: it is in @inbox. File it with: hive tag "
             f"{names.ref(node.address).strip('[]')} @<tag>")
    if notebook.by_agent(node) and not reviewing.sourced(node) and notebook.section(node) == "notes":
        warn("No source: add --evidence (how you know) or --under (where it came from), or nobody can check it.")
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
    node: Node, page: "notebook.Page | None", indent: int, with_subject: bool, names: "brief.Brief",
    compact: bool = False,
) -> list[str]:
    """An item as it appears in a list: one line, then what came of it or where it points."""
    pad = "  " * indent
    where = notebook.section(node)
    mark = {
        "todo": "[warn]○[/warn]",
        "done": "[ok]✓[/ok]",
        "links": "[info]↗[/info]",
    }.get(where, "[dim]·[/dim]")
    if notebook.is_dead_end(node):
        mark = "[dim]✗[/dim]"
    text = node.title if where in ("todo", "done", "links") else node.description
    state = ""
    url = str(node.metadata.get("url") or "")
    bare = url.split("://", 1)[-1].removeprefix("www.").rstrip("/")
    said = node.description if notebook.is_link(node) and node.description not in (node.title, bare, url) else ""
    if compact and said:  # a link in a list: its name — what was found there
        text = f"{text} — {said}"
    if page is not None and notebook.is_link(node):
        count = len(page.under.get(node.address, []))
        if page.unread(node):
            state = " [warn]unread[/warn]"
        elif not compact:
            state = f" [ok]read[/ok] [dim]· {count} under it[/dim]" if count else " [ok]read[/ok]"
    pinned = " [warn]pinned[/warn]" if node.pinned else ""
    tags = _tags(node) if with_subject else _labels(node)
    handle = escape(names.ref(node.address))
    count = len(files.attached(node))
    kept = f" [dim]· {plural(count, 'file')}[/dim]" if count else ""
    sources = len(notebook.sources(node))
    kept += f" [dim]· {sources} sources[/dim]" if sources > 1 else ""
    lines = [f"{pad}{mark} {escape(text)}{pinned}{state}{tags}{kept}{_who(node)}{_flags(node, names)} [dim]{handle}[/dim]"]
    if notebook.is_link(node) and not compact:
        lines.append(f"{pad}  [dim]{escape(url)}[/dim]")
        if said:
            lines.append(f"{pad}  [dim]{escape(said)}[/dim]")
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
        words = _words(args)
        if len(words) > 1 and not args.result:  # `hive done @this-week 'all packed'`: the rest is the result
            args.item, args.result = words[0], " ".join(words[1:])
        args.result = _body(args.result) or ""
        return _each(args, root, cmd_done, "close closed",
                     keep=lambda n: n.metadata.get("status") != notebook.DONE and (notebook.is_todo(n) or notebook.is_link(n)))
    words = _words(args)
    exact = _exact(root, words)
    if len(words) > 2 and all(exact[:-1]) and not exact[-1] and not args.result:  # `hive done 3f2a 9c1d 'shipped'`
        for address in exact[:-1]:
            cmd_done(argparse.Namespace(**{**vars(args), "item": address, "item_words": [address], "result": words[-1]}), root)
        return 0
    if len(words) > 1 and all(exact):  # `hive done 3f2a 9c1d`: each of them
        args.result = _body(args.result) or ""
        for address in exact:
            cmd_done(argparse.Namespace(**{**vars(args), "item": address, "item_words": [address]}), root)
        return 0
    if len(words) > 1 and exact[0] and not args.result:  # `hive done 3f2a shipped in PR 214`: the rest is the result
        args.item, args.result = exact[0], " ".join(words[1:])
    elif len(words) > 1 and not args.result:  # `hive done 'three quotes' 'GreenHeat, £6,400'`: the last is the result
        try:
            notebook._closable(root, args.item)  # noqa: SLF001 - every word names it: no result given
        except HiveError:
            args.item, args.result = " ".join(words[:-1]), words[-1]
    dead_end = bool(getattr(args, "dead_end", False))
    node = notebook.done(root, args.item, _body(args.result) or "", args.trigger, dead_end=dead_end)
    ok(f"{'Dead end' if dead_end else 'Done'}: {_name(_names(root), node.address)}")
    if not args.result:
        warn("No result given: the next reader will know it was done, not what came of it. "
             "Give it after the item: hive done <item> '<what came of it>'")
    return 0



def cmd_drop(args: argparse.Namespace, root: Path) -> int:
    words = _words(args)
    if len(words) == 1 and notebook.is_tag_word(words[0]):  # a tag: its description goes, once nothing carries it
        name = notebook.tag_name(words[0])
        described = load(root, notebook.subject_address(name)) is not None
        dropped = 0
        with batch(root, f"drop @{name}", ""):
            if args.force:   # every item carrying it first, then the tag
                for address in notebook.picked_items(root, words[0], "drop", history=True):
                    notebook.drop(root, address, force=True)
                    dropped += 1
            notebook.drop_tag(root, name)
        if dropped:
            ok(f"Dropped {plural(dropped, 'item')} carrying @{escape(name)}, and the tag")
        elif described:
            ok(f"Dropped @{escape(name)}: its description, now that nothing carries it")
        else:
            info(f"@{escape(name)} is already gone: nothing to drop")
        return 0
    if _many(args):
        return _each(args, root, cmd_drop, "drop dropped")
    node = notebook.drop(root, args.item, args.force)
    ok(f"Dropped {escape(node.title)}")
    return 0



def _on_topic(root: Path, tags: list[str], words: list[str]) -> None:
    """`list @x` on one tag of one's own makes it the topic you are on: what `add` files under next."""
    name = notebook.tag_name(tags[0]) if len(tags) == 1 and not words else ""
    if name and name not in notebook.RESERVED and notebook.is_topic(root, name):
        notebook.set_topic(root, name)


def _tags_table(root: Path, as_json: bool) -> int:
    """Every tag, with what it holds and where it stands: `list` with nothing asked."""
    found = notebook.subjects(root)
    if as_json:
        return json_out(found)
    if not found:
        return nothing("Nothing is filed yet.", "Start with: hive add '<something worth keeping>' @<tag>")
    keys = ["todo", "unread", "done", "notes", "links"]
    headings = {"todo": "To do", "unread": "Unread", "done": "Done", "notes": "Notes", "links": "Links"}
    said = {name: _summary_of(root, name) for name in found}
    t = table("Tag", *(headings[k] for k in keys), *(["Where things stand"] if any(said.values()) else []))
    for name, c in found.items():
        cells = [str(c[k]) if c[k] else "[dim]·[/dim]" for k in keys]
        for i, key in enumerate(("todo", "unread")):
            if c[key]:
                cells[i] = f"[warn]{c[key]}[/warn]"
        if any(said.values()):
            first = (said[name].splitlines() or [""])[0]
            cells.append(escape(first if len(first) <= 60 else first[:59].rstrip() + "…"))
        t.add_row(f"[accent]@{escape(name)}[/accent]", *cells)
    console.print(t)
    console.print("[dim]See one: hive list @<tag>[/dim]")
    return 0


def cmd_list(args: argparse.Namespace, root: Path) -> int:
    from hive.views import listing

    tags = [word for word in args.words if notebook.is_tag_word(word)]
    words = [word for word in args.words if word not in tags]
    if args.since:  # what changed: under this tag, or everywhere
        return _changes(argparse.Namespace(**{**vars(args), "about": tags[:1]}), root)
    if plain() and not args.json:
        _on_topic(root, tags, words)
        text = brief.list_text(root, tags, words, args.whole, args.against, args.flat, args.type)
        usage.shown_in(root, text, "list")
        return raw_out(text)
    if not tags and not words and not args.flat:
        return _tags_table(root, args.json)
    view = listing.select(root, tags, words)
    _on_topic(root, tags, words)
    if args.json:

        def as_dict(node: Node, seen: frozenset[str]) -> dict[str, Any]:
            kids = [] if node.address in seen or not view.outline else view.under.get(node.address, [])
            return {
                "address": node.address, "title": node.title, "description": node.description,
                "tags": sorted(node.tags), **node.metadata, "unread": view.unread(node), "tally": view.tally(node),
                "under": [as_dict(kid, seen | {node.address}) for kid in kids],
            }

        return json_out({tag or "": [as_dict(n, frozenset()) for n in items] for tag, items in view.groups})
    asked = " ".join([*(f"@{t}" for t in view.own), *(f"@{t}" for t in sorted(view.reserved))]
                     + ([f"'{view.words}'"] if view.words else [])) or "everything"
    if not view:
        known = ", ".join(f"@{t}" for t in notebook.subjects(root)) or "none yet"
        if view.own and not any(t in notebook.subjects(root) for t in view.own):
            return nothing(f"Nothing carries {asked}.", f"Tags: {known}")
        return nothing(f"Nothing is {asked}." if not view.words else f"Nothing in {asked} matches.")
    names = _names(root)
    console.print(f"[heading]{escape(asked)}[/heading]")
    if len(view.own) == 1 and not view.reserved and not view.words:
        _print_summary(root, view.own[0], names)
        opened = sum(1 for n in view.items if listing._rank(n) == 0)  # noqa: SLF001
        unread = sum(1 for n in view.items if view.unread(n))
        counts = [f"[warn]{opened}[/warn] to do"] * bool(opened) + [f"[warn]{unread}[/warn] unread"] * bool(unread)
        if counts:
            console.print("[dim]Open:[/dim] " + " [dim]·[/dim] ".join(counts))
    usage.record(root, usage.SHOWN, [n.address for n in view.items], "list")
    if args.against:
        return _print_against(view, args.against, names, args.type)

    def show(node: Node, indent: int, seen: frozenset[str], group: str = "") -> None:
        lines = _item_lines(node, view, indent, not view.outline, names, compact=True)  # type: ignore[arg-type]
        if view.outline:  # its tags besides those its place already says
            extra = [t for t in notebook.tags_of(node) if t not in {*view.own, notebook.INBOX, group}]
            if extra:
                tail = "".join(f" [accent]@{escape(t)}[/accent]" for t in extra)
                head, sep, ref = lines[0].rpartition(" [dim][")
                lines[0] = f"{head}{tail}{sep}{ref}" if sep else lines[0] + tail
        tally = view.tally(node)
        if tally:
            lines[0] += f" [dim]· {escape(tally)}[/dim]"
        for line in lines:
            console.print(line, soft_wrap=True)
        pad = "  " * (indent + 1)
        for rel, target in view.links_out(node):
            word = "relies on" if rel == DEPENDS_ON else f"→ {rel}"
            console.print(f"{pad}[dim]{escape(word)}[/dim] {_short(names, target)}", soft_wrap=True)
        for rel, sources in view.links_in(node).items():
            console.print(f"{pad}[dim]← {escape(rel)}:[/dim] " + ", ".join(_short(names, a) for a in sources), soft_wrap=True)
        if args.flat or node.address in seen or not view.outline:
            return
        for child in view.under.get(node.address, []):
            show(child, indent + 1, seen | {node.address}, group)

    if args.flat:  # one item per line, nothing nested, nothing grouped
        for node in view.items:
            console.print(_item_lines(node, view, 0, True, names, compact=True)[0], soft_wrap=True)  # type: ignore[arg-type]
        return 0
    for tag, items in view.groups:
        shown, left = listing.cap(items, args.whole)
        console.print()
        if tag:
            console.print(f"[accent]@{escape(tag)}[/accent] [dim]{len(items)}[/dim]")
            for line in brief._described(names, tag):  # noqa: SLF001
                console.print(f"  [dim]{escape(line)}[/dim]", soft_wrap=True)
        elif len(view.groups) > 1:
            console.print(f"[accent]Other[/accent] [dim]{len(items)}[/dim]")
        for node in shown:
            show(node, 1, frozenset(), tag)
        if left:
            console.print(f"  [dim]… {left} earlier: --all lists them[/dim]")
    console.print()
    console.print("[dim]Indented: sits under the item above · ✗ a dead end · \\[id]: use it in any command[/dim]")
    return 0


def _print_against(view: Any, against: str, names: "brief.Brief", rel: str = "") -> int:
    """Each item against the items carrying another tag, as a table; then which of those nothing links to."""
    rows, columns, cells = view.against(against, rel)
    name = notebook.tag_name(against)
    if not columns:
        return nothing(f"Nothing carries @{name} to compare against.")
    t = table("", *(escape(brief._cut(c.title, 24)) for c in columns))  # noqa: SLF001
    for row in rows:
        marks = []
        for column in columns:
            rel = cells.get((row.address, column.address))
            marks.append(f"[ok]✓[/ok] [dim]{escape(rel)}[/dim]" if rel else "[warn]?[/warn]" if view.unread(row) else "[dim]–[/dim]")
        t.add_row(_short(names, row.address), *marks)
    console.print()
    console.print(t)
    for column in columns:
        if not any((row.address, column.address) in cells for row in rows):
            console.print(f"[warn]→[/warn] {_name(names, column.address)}[dim]: nothing here links to it[/dim]")
    if any(view.unread(row) for row in rows):
        console.print("[dim]? unread: not looked at yet[/dim]")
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
        after = f" · {plural(later, 'item')} added or done since: hive edit @{subject}" if later else ""
        if meta or after:
            console.print(f"[dim]— {escape(meta)}{escape(after)}[/dim]")
        return
    filed = sum(1 for n in names.nodes if subject in n.tags and not notebook.is_subject(n) and n.address not in names.replaced)
    if filed >= brief.SUMMARY_AFTER:
        console.print(f"[dim]No summary yet: hive edit @{escape(subject)} '<where things stand>'[/dim]")



def cmd_reindex(args: argparse.Namespace, root: Path) -> int:
    from hive.core import index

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

    from hive.model import actions
    from hive.research import checkpoint as cp
    from hive.research import record as rec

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

    from hive.model import project as proj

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

    from hive.model import project as proj
    from hive.research import interpret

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
        lines += ["", f"@{name}"]
        group.sort(key=lambda n: (used.get(n.address, usage.Use()).last, n.address))
        for n in group:
            use = used.get(n.address)
            said = (f"shown {use.shown} · read {use.read} · last {use.last[:10]}" if use else "not looked at")
            title = n.title if len(n.title) <= 70 else n.title[:69].rstrip() + "…"
            lines.append(f"  {title} {names.ref(n.address)} — {said}")
    if idle:
        lines += ["", f"{len(idle)} of {len(items)} not looked at since {start[:10]}: candidates to fold into one note "
                  "(hive add '…' --replaces <item> …) or into the tag's description (hive edit @<tag> '…')."]
    if plain():
        return raw_out("\n".join(lines))
    for line in lines:
        style = "heading" if line.startswith("@") else "dim" if line.endswith("not looked at") else ""
        console.print(escape(line), style=style or None, soft_wrap=True)
    return 0


def _changes(args: argparse.Namespace, root: Path) -> int:
    from hive.tracking import changes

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
    where = (f" in {escape(subject)}" if subject.startswith("@") else f" in @{escape(subject)}") if subject else ""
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
                console.print(f"  [accent]@{escape(c.title)}[/accent]{when} {escape(first)}", soft_wrap=True)
            else:
                line = _item_lines(c.node, None, 1, True, names)[0]
                moved = ""
                if kind == "moved" and c.before is not None and c.before.tags != c.node.tags:
                    moved = " [dim]— was " + escape(" ".join("@" + t for t in sorted(c.before.tags))) + "[/dim]"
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
        if not argv or argv[0] in ("batch", "mcp", "init", "serve", "completion"):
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
                parsed.append((number, argv[0], parse(parser, argv)))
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



def _render_node(root: Path, node: Node) -> None:
    """An item's header: what it is, where it sits, what it links to, who relies on it."""
    names = _names(root)
    meta = node.metadata
    states = {dep.target: dep for dep in names.review.for_item(node.address)}
    pinned = " [warn]pinned[/warn]" if node.pinned else ""
    console.print(f"[heading]{escape(node.title)}[/heading] [info]{escape(names.ref(node.address))}[/info]{pinned}")
    facts = [escape(node.address), *[f"[accent]@{escape(t)}[/accent]" for t in notebook.tags_of(node)]]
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
    if notebook.is_tag_word(args.item):  # a tag: its description, and what carries it
        args.item = "#" + notebook.tag_name(args.item)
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

    from hive.web import server

    args.about = notebook.tag_name(args.about) if args.about else args.about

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


# ── write ────────────────────────────────────────────────────────────────────


def _edit_tag(args: argparse.Namespace, root: Path, words: list[str]) -> int:
    """`edit @tag '<text>'`: what the tag is, where things stand; the tag is made if nothing carries it yet."""
    name = notebook.tag_name(words[0])
    text = _text(words[1:]) if len(words) > 1 else _body(args.content) or ""
    if args.append:
        node = load(root, notebook.subject_address(name))
        text = ((notebook.summary(node) + "\n\n") if node is not None and notebook.summary(node) else "") + args.append
    if not text.strip():
        node = load(root, notebook.subject_address(name))
        current = notebook.summary(node) if node is not None else ""
        if not editor.available() and not args.editor:
            return raw_out(current) if current else nothing(f"@{name} has no description yet.",
                                                            f"Write one: hive edit @{name} '<where things stand>'")
        written = editor.run(editor.Fields(f"@{name}", "", args.evidence, current), editor.SUMMARY, name)
        if written is None or written.text.strip() == current:
            info(f"@{name} is unchanged")
            return 0
        text, args.evidence = written.text, written.evidence
    notebook.summarize(root, name, text, args.trigger, args.evidence)
    notebook.set_topic(root, name)
    ok(f"@{escape(name)} described; it comes first wherever @{escape(name)} is listed")
    console.print(f"  [dim]@{escape(name)} is now the topic you are on: hive add files under it[/dim]")
    return 0


def _replace_parent(args: argparse.Namespace, root: Path, node: Node) -> Node:
    """`edit --under X` / `--top`: put the item somewhere else on the outline."""
    if args.under and args.top:
        raise HiveError("--top takes it out from under its parent: give it or --under, not both")
    moved, renamed = notebook.move(root, node.address, None, [args.under] if args.under else None,
                                   args.trigger, top=args.top, branch=args.branch)
    names = _names(root)
    parents = [p for p in notebook.parents_of(moved) if not notebook.is_subject_address(p)]
    ok(f"{_name(names, moved.address)} " + (f"now under {_name(names, parents[0])}" if parents else f"now at the top of{_tags(moved)}"))
    if renamed:
        console.print(f"  [dim]now at[/dim] {escape(moved.address)} [dim]· links to it follow[/dim]")
    return moved


def cmd_edit(args: argparse.Namespace, root: Path) -> int:
    words = _words(args)
    others = any(v is not None for v in (args.title, args.description, args.pin)) or args.evidence or args.attach or args.detach
    text_given = len(words) > 1 or args.content is not None or bool(args.append)
    if len(words) == 1 and notebook.is_tag_word(words[0]) and (args.under or args.top) and not text_given:
        moved = notebook.move_all(root, words[0], None, [args.under] if args.under else None, args.trigger, top=args.top)
        for node, _ in moved:
            ok(f"Moved{_filed(node, args)}")
        info(f"{plural(len(moved), 'item')} with {escape(words[0])} moved, in one commit")
        return 0
    if words and notebook.is_tag_word(words[0]) and (text_given or not others):  # its description; else every item with it
        return _edit_tag(args, root, words)
    if len(words) > 1 and args.content is None and not args.append:
        from hive.core.store import resolve

        exact = _exact(root, words[:1])[0]
        if not exact and len(words) == 2:  # `hive edit dates 'the new text'`: a name, then one quoted text
            exact = resolve(root, words[0])
        if exact:  # `hive edit 3f2a the new text`: the rest is its text
            args.item, args.content = exact, " ".join(words[1:])
    if args.under or args.top:
        node = _replace_parent(args, root, must_load(root, args.item))
        given = any(v is not None for v in (args.title, args.description, args.content, args.append, args.pin))
        if not (given or args.evidence or args.attach or args.detach):
            return 0
        args.item = node.address
    if _many(args):
        if any(v is not None for v in (args.title, args.description, args.content, args.append)) or args.editor:
            raise HiveError("one text for many items is rarely right: with @<tag>, edit gives "
                            "--evidence or --attach; change their text one at a time")
        if args.pin is None and not (args.evidence or args.attach):
            raise HiveError("change what? With @<tag>: --evidence, --attach, --under or --top")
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
        console.print("[dim]Review, bring in line, then:[/dim] hive review <item> '<what you checked>'")
    return 0


def cmd_tag(args: argparse.Namespace, root: Path) -> int:
    if args.as_section:
        names = _names(root)
        heading = notebook.find_item(root, args.item)
        moved, dropped = notebook.to_section(root, heading.address, args.as_section, args.trigger)
        names = _names(root)
        name = notebook.tag_name(args.as_section)
        for node in moved:
            ok(f"{_name(names, node.address)}{_tags(node)}")
        info(f"{plural(len(moved), 'item')} now in the @{escape(name)} section, in one commit"
             + ("" if dropped else f"; {escape(heading.title)} stays: something else links to it"))
        return 0
    words = _words(args)
    tags = [word for word in words if notebook.is_tag_word(word)]
    rest = [word for word in words if word not in tags]
    if not rest:  # `hive tag @urgent @this-week`: every item with the first tag
        if len(tags) < 2 and not args.remove:
            if len(tags) == 1:
                return cmd_list(argparse.Namespace(**{**vars(args), "words": tags, "since": None, "against": "",
                                                      "flat": False, "whole": False, "json": False}), root)
            raise HiveError("tag what? Give the item, then the @tags: hive tag <item> @<tag>")
        selection = tags[0]
        addresses = notebook.picked_items(root, selection, "tag", history=True)
        with batch(root, f"tag {selection}", args.trigger):
            done = [notebook.retag(root, address, tags[1:], args.remove, args.trigger) for address in addresses]
        names = _names(root)
        for node in done:
            ok(f"{_name(names, node.address)}{_tags(node)}")
        info(f"{plural(len(addresses), 'item')} with {escape(selection)} tagged, in one commit")
        return 0
    args.item = " ".join(rest)
    exact = _exact(root, rest[:1])[0] if len(rest) == 1 else None
    node = must_load(root, exact) if exact else notebook.find_item(root, args.item)
    if not tags and not args.remove:
        console.print(f"{_name(_names(root), node.address)}{_tags(node) or ' [dim](no tags)[/dim]'}")
        return 0
    before = node.address
    node = notebook.retag(root, node.address, tags, args.remove, args.trigger)
    pinned = " [warn]pinned[/warn]" if node.pinned else ""
    ok(f"{_name(_names(root), node.address)}{_tags(node)}{pinned}")
    if node.address != before:
        console.print(f"  [dim]now at[/dim] {escape(node.address)} [dim]· links to it follow[/dim]")
    return 0



def _address_of(root: Path, ref: str) -> str:
    return ref if remote.is_external(ref) else must_load(root, ref).address


def cmd_link(args: argparse.Namespace, root: Path) -> int:
    if args.target.strip().startswith("@"):  # `hive link plan @models --type depends-on`: to every item with it
        if args.source.strip().startswith("@"):
            raise HiveError("a @tag on one side at a time: link one item to @<tag>, or @<tag> to one item")
        source = notebook.find_item(root, args.source).address
        names = _names(root)
        if args.rel == DEPENDS_ON:
            done = actions.use_all(root, args.target, source)
            for dependent, target, created in done:
                (ok if created else info)(f"{_name(names, dependent)} [dim]relies on[/dim] {_name(names, target)}"
                                          + ("" if created else " [dim](already)[/dim]"))
            return 0
        targets = notebook.picked_items(root, args.target, "link", {source})
        with batch(root, f"link {args.source} {args.rel} → {args.target}", ""):
            for target in targets:
                actions.link(root, source, target, args.rel)
        info(f"{_name(names, source)} [dim]{escape(args.rel)} →[/dim] {plural(len(targets), 'item')} with {escape(args.target)}")
        return 0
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



def _render_evidence_files(node: Node) -> None:
    """Each file its evidence names: unchanged, changed (with the difference), gone, or not here."""
    from hive.tracking import evidence as evidence_files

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
                      "then hive review <it> '<what you checked>'.[/dim]")


def _print_diff(diff: str) -> None:
    for line in diff.splitlines():
        style = "added" if line.startswith("+") else "removed" if line.startswith("-") else "dim"
        console.print("      " + line, style=style, markup=False, soft_wrap=True)


def _status(args: argparse.Namespace, root: Path) -> int:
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
        hang("  ", f"[dim]Review, bring in line, then:[/dim] hive review <item> '<what you checked>'[dim]{more}[/dim]")
        return 1
    if found:
        ok("The one recorded dependency is unchanged since it was reviewed" if len(found) == 1
           else f"None of the {_dependencies(len(found))} changed since they were reviewed")
        hang("  ", "[dim]Only recorded dependencies are checked: a basis nobody recorded, or a change "
                   "nobody wrote down, is not seen.[/dim]")
        return 0
    return nothing(
        f"No dependencies recorded for {what}: nothing here can be checked.",
        "Record what something relies on: hive link <plan> <item> --type depends-on",
    )


def _confirm(args: argparse.Namespace, root: Path) -> int:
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


def cmd_review(args: argparse.Namespace, root: Path) -> int:
    """`review`: what needs review; given an item and why, the record that you reviewed it."""
    why = args.why or args.evidence
    if args.on and not args.item:
        raise HiveError("review what, against that? Give the item that relies on it: hive review <item> --on <it>")
    if why or args.on:
        if not why:
            raise HiveError("say what you checked: hive review <item> '<what you checked>'")
        given = argparse.Namespace(**{**vars(args), "for_node": args.item or None, "item": args.on, "evidence": why})
        return _confirm(given, root)
    given = argparse.Namespace(**{**vars(args), "for_node": args.item or None})
    code = _status(given, root)
    if not args.json and (args.all or not (args.item or project.current_node())):
        tidy = map_health(root).problems()  # the whole hive: what is worth tidying
        if tidy:
            if plain():
                raw_out("Worth tidying: " + "; ".join(tidy))
            else:
                console.print("[warn]Worth tidying[/warn]")
                for problem in tidy:
                    hang("  [warn]![/warn] ", escape(problem))
    return code



# ── set up ───────────────────────────────────────────────────────────────────


def cmd_init(args: argparse.Namespace, root: Path) -> int:
    in_repo = bool(getattr(args, "in_repo", False))
    init_hive(root, in_repo=in_repo)
    where = " [dim](a folder of its repository: it commits only its own files)[/dim]" if in_repo else ""
    ok(f"Created a hive at [info]{escape(_home(root))}[/info]{where}")
    console.print(
        "[dim]Next: hive add '<something worth keeping>' @<tag>[/dim]"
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
        f"[dim]Next, for each piece of knowledge it relies on: hive link {escape(address)} <item> --type depends-on[/dim]"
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
    "add": cmd_add,
    "list": cmd_list,
    "review": cmd_review,
    "done": cmd_done,
    "drop": cmd_drop,
    "read": cmd_read,
    "serve": cmd_serve,
    "edit": cmd_edit,
    "tag": cmd_tag,
    "link": cmd_link,
    "project": cmd_project,
    "context": cmd_context,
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
        from hive.mcp.server import call, serve

        brief.SURFACE.set("mcp")  # an agent reads what this answers: hints are tool calls

        if args.call:
            pairs = [param.partition("=") for param in args.params]
            if any(not sep for _, sep, _ in pairs):
                raise HiveError("give the tool's arguments as name=value")
            return raw_out(call(root, args.call, {name: value for name, _, value in pairs}))
        if args.params:
            raise HiveError("arguments need --call <tool>")
        if args.http:
            from hive.mcp.server import serve_http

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


# Commands whose words may come after their options too: `hive add 'x' --evidence e @tag`
INTERMIXED = {"add": "words", "list": "words", "tag": "item", "done": "item", "edit": "item", "read": "item", "drop": "item"}


def parse(parser: argparse.ArgumentParser, argv: list[str] | None) -> argparse.Namespace:
    """The arguments, words after options included: argparse alone takes a command's words only before them."""
    args, extra = parser.parse_known_args(argv)
    loose = all(not word.startswith("-") or word == "-" for word in extra)
    field = INTERMIXED.get(getattr(args, "command", None) or "")
    if extra and loose and field:
        getattr(args, field).extend(extra)
    elif extra and loose and getattr(args, "command", None) == "review" and not args.why:
        args.why = " ".join(extra)  # `hive review plan --on dates 'what I checked'`
    elif extra:
        parser.parse_args(argv)  # argparse says what is wrong, and exits
    return args


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        import argcomplete

        argcomplete.autocomplete(parser)
    except ImportError:  # pragma: no cover - completion is a convenience
        pass
    args = parse(parser, argv)
    surface = brief.SURFACE.set("cli")  # hints in what it prints are commands to type, not tool calls
    try:
        return run(args)
    except HiveError as error:
        err(escape(str(error)))
        return 2
    except BrokenPipeError:  # `hive list | head`
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:  # noqa: BLE001 - one line, not a traceback, unless asked
        if os.environ.get("HIVE_DEBUG"):
            raise
        err(f"{type(error).__name__}: {escape(str(error)) or 'unexpected error'}")
        err("Run again with HIVE_DEBUG=1 for the details.")
        return 2
    finally:
        brief.SURFACE.reset(surface)


if __name__ == "__main__":
    raise SystemExit(main())
