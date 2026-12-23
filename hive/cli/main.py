"""The hive command: the verbs, the views, and what keeps a hive running."""

import argparse
import asyncio
import contextlib
import io
import json
import os
import re
import shlex
import sys
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.text import Text

from hive import __version__
from hive.access import providers, toolbox
from hive.access.store import HUB, Access
from hive.core import hives, okf
from hive.core.store import (
    HiveError,
    about,
    describe,
    handles,
    hive_root,
    init_hive,
    iter_nodes,
    require_hive,
    who,
)
from hive.model import folder, items, links, operations, topics, verbs
from hive.model.words import read_words
from hive.views import context, home, inside, item, page, review

COMMANDS: list[tuple[str, list[tuple[str, str]]]] = [
    ("Write", [
        ("add", "add a note, a to-do (@todo) or a URL to read, in a topic, with its source or what it is based on"),
        ("edit", "change a note's text, or a topic's summary (edit topic/ '…'); a note to review is kept"),
        ("link", "give a note a source or what it is based on afterwards: link NOTE source|based-on NOTE… (or contradicts, when both cannot hold; refines, a sharper measurement)"),
        ("move", "move a note or a topic: move NOTE topic/"),
        ("tag", "add @tags to a note, or --remove them; @pinned pins it"),
        ("done", "close a to-do with what came of it; --based-on decides; --ruled-out rules it out"),
        ("delete", "delete a note or a topic (a commit: hive undo takes it back)"),
        ("undo", "take back your last change, or the CHANGE given, as a new commit"),
    ]),
    ("Look", [
        ("list", "a topic as one page, or what some @tags, words or --since pick; nothing: the home"),
        ("read", "one note in full: its source, what it is based on, and what uses it"),
        ("context", "what an assistant gets first: the pins, the topic, what is to review"),
        ("serve", "the hive in the browser, on this machine only; --install keeps it running"),
        ("open", "open the browser on the hive serve that runs"),
    ]),
    ("Review", [
        ("review", "what is to review, then what to clean up (exit 1 if anything is to review)"),
        ("keep", "keep a note to review: it is still true (keep ITEM 'what you checked'); --snapshot: true then"),
        ("defer", "leave a note to review for later, saying why (defer ITEM 'why it waits'); --until 1w"),
    ]),
    ("Set up", [
        ("init", "create the hive"),
        ("about", "what the hive is for, for assistants that reach several"),
        ("use", "this folder's work goes to a topic (.hive.yaml)"),
        ("hives", "your hives by name: hives add NAME PATH, hives switch NAME, --hive NAME, NAME:address"),
        ("sync", "share it through its git remote: merge what others pushed, check, push (--setup, --check)"),
        ("github", "sync with GitHub as a GitHub App, no SSH key or token: setup, repos, share OWNER/REPO, clone OWNER/REPO"),
        ("batch", "several commands from stdin, as one commit"),
        ("mcp", "the server assistants connect to"),
        ("access", "who may reach which hive and toolbox from outside (hive serve --public): people, groups, grants, assistants"),
        ("tools", "MCP servers on this machine, their tools offered from outside at URL/mcp: tools add NAME --shared|--isolated -- COMMAND…"),
        ("log", "what hive serve and hive mcp log on stderr, by part: log PART=LEVEL while they run, --reset"),
        ("reindex", "rebuild the cache index from the files"),
        ("completion", "print shell completion setup"),
    ]),
]
HIDDEN = {"merge-driver": "git's merge driver for items: merge-driver %O %A %B %P"}
HELP = {name: text for _, group in COMMANDS for name, text in group} | HIDDEN
EXAMPLES = {
    "add": ['hive add "Gion is busiest 5-7pm" trip/kyoto/ --source japan-guide.com',
            "hive add Call the bank @todo",
            'hive add https://otter.ai "Otter lists action items, not decisions" competitors/',
            'hive add "Book the ryokan" kyoto/ --based-on "Sam wants a ryokan" --remind 3m'],
    "list": ["hive list trip/kyoto/", "hive list @todo", "hive list trip/ ryokan --since 7d"],
    "done": ['hive done "rail pass" "Single tickets" --based-on @rail', 'hive done nara "No free day" --ruled-out'],
    "edit": ['hive edit trip/ "Two weeks in Japan, Apr 3-17"', 'hive edit 4c1e "We land at 22:50" --source "airline email"'],
    "link": ["hive link d4e5 based-on 8a1b", "hive link 7305 source https://example.com/fares"],
    "review": ["hive review", "hive review mobile-app/", "hive review --diff"],
    "log": ["hive log", "hive log sync=debug", "hive log calls=off", "hive log --reset"],
    "keep": ['hive keep d4e5 "still 25k cheaper"', 'hive keep pricing.py "VAT unchanged"',
             'hive keep 13af --snapshot "the results of that run"'],
    "defer": ['hive defer d4e5 "waiting for the landlord\'s answer"', 'hive defer permit "the council reopens on the 5th" --until 2w'],
    "undo": ["hive undo", "hive undo 3f2a1c9"],
    "use": ["hive use dev/billing/", "hive use --remove"],
    "access": ["hive access invite cyril --admin --url https://hive.example.com", "hive access invite cyril --device iPhone",
               "hive access forget cyril", "hive access rename cyril 1 'work laptop'", "hive access group eng alex sam",
               "hive access grant trip --group eng --write", "hive access grant research alex",
               "hive access revoke trip --group eng", "hive access disconnect alex claude.ai", "hive access remove alex"],
    "tools": ["hive tools add files --isolated -- npx -y @modelcontextprotocol/server-filesystem .", "hive access grant tools/files alex --write", "hive access grant tools/files/list_directory sam",
              "hive tools add clock --shared -- uvx mcp-server-time", "hive tools", "hive tools remove clock"],
    "github": ["hive github setup --app-id 123456 --key ~/Downloads/my-hive.private-key.pem", "hive github repos",
               "hive github share you/trip-notes", "hive github clone you/trip-notes ~/notes/trip --name trip"],
    "hives": ["hive hives add research ~/Dev/hive-research/notebook", "hive hives switch research", "hive --hive research list",
              "hive read research:literature/token-cost/", "hive hives remove research"],
}
console = Console(highlight=False, soft_wrap=True)
errors = Console(stderr=True, highlight=False, soft_wrap=True)
MARKS = {"!": "red", "⏱": "yellow", "✓": "green", "✗": "dim", "○": "cyan", "↗": "blue"}


def show(text: str) -> int:
    if not console.is_terminal:
        print(text)
        return 0
    styled = Text(text)
    styled.highlight_regex(rf"(?m)^(?:[A-Z][a-z]+(?: [a-z]+)?(?: · \d+)?|{home.UP_TO_DATE})(?=\s{{2,}}|;|$)", "bold")
    styled.highlight_regex(r"\[[0-9a-z]{4,}\]", "dim")
    for mark, style in MARKS.items():
        styled.highlight_regex(rf"(?m)(?<=\s){re.escape(mark)}(?= )|^{re.escape(mark)}(?= )", style)
    console.print(styled, highlight=False, soft_wrap=True)
    return 0


def show_home(text: str) -> int:
    """Home: headings bold with their end (a date, an age) dim, the marks in Hive's colours."""
    if not console.is_terminal or not text.startswith("Home "):
        return show(text)
    styled = Text()
    for row in text.splitlines():
        line = Text(row + "\n")
        if row and not row.startswith(" "):
            left, gap, right = re.match(r"(.*?)(\s{2,}|$)(.*)", row).groups()  # type: ignore[union-attr]
            quiet = re.match(rf"(\d+ quiet topics?|\+\d+ more topics|{home.UP_TO_DATE})", row)
            line = Text.assemble((left, "dim" if quiet else "bold"), gap, (right, "dim"), "\n")
        elif re.match(r"\s+\+\d+ more", row):
            line.stylize("dim")
        line.highlight_regex(r" · ", "dim")
        for mark, style in {**MARKS, "+": "green"}.items():
            line.highlight_regex(rf"(?:^\s+|(?<= · )){re.escape(mark)}(?= )", style)
        styled.append_text(line)
    console.print(styled, end="", highlight=False, soft_wrap=True)
    return 0


def ok(text: str, mark: str = "✓", style: str = "green", out: Console = console) -> None:
    out.print(Text.assemble((mark, style), " ", text))


def warn(text: str) -> None:
    ok(text, "!", "yellow", errors)


def err(text: str) -> None:
    ok(text, "✗", "red", errors)


def hint(text: str) -> None:
    console.print(Text("  " + text, "dim"))


_RESULTS: ContextVar[list[verbs.Result] | None] = ContextVar("hive_results", default=None)  # what a batch's commands did


def said(result: verbs.Result) -> int:
    if (heard := _RESULTS.get()) is not None:
        heard.append(result)
        return 0
    for row in result.lines:
        ok(row)
    for row in result.hints:
        hint(row)
    return 0


def _stdin(words: list[str]) -> list[str]:
    return [sys.stdin.read().strip() if word == "-" else word for word in words]


def _rest(args: argparse.Namespace) -> str:
    return " ".join(_stdin(args.rest)).strip()


def _used(root: Path) -> str:
    found = folder.used(root, Path.cwd())
    return found.topic if found else ""


def cmd_add(args: argparse.Namespace, root: Path) -> int:
    typed = read_words(_stdin(args.words))
    default = "" if typed.topic else _used(root)
    try:
        result = verbs.add(
            root, typed.text, typed.url, typed.topic, typed.tags, sources=args.source, based_on=args.based_on,
            replaces=args.replaces, remind=args.remind, title=args.title, name=args.name, new=args.new,
            also=args.corroborate, default_topic=default, kind=args.kind, description=args.description,
            verdict=args.verdict, trigger=args.trigger,
        )
    except verbs.RepeatError as error:
        raise HiveError(error.hint("--new", "--corroborate")) from None
    said(result)
    node = result.node
    if node is not None and topics.inside(node.address, topics.INBOX) and not typed.topic:
        hint(f"in inbox · move it: hive move {handles(iter_nodes(root)).get(node.address, node.address)} topic/")
    elif default and not typed.topic:
        hint(f"(from {folder.FILE})")
    return 0


def cmd_edit(args: argparse.Namespace, root: Path) -> int:
    text = args.content if args.content is not None else _rest(args)
    text = sys.stdin.read() if text == "-" else text
    return said(verbs.edit(root, args.item, text, sources=args.source, append=args.append or "", title=args.title or "",
                           description=args.description or "", remind=args.remind, kind=args.kind, find=args.find or "",
                           correct=args.correct or "", verdict=args.verdict,
                           verdicts=None if args.verdicts is None else [v.strip() for v in args.verdicts.split(",") if v.strip()],
                           trigger=args.trigger))


def cmd_link(args: argparse.Namespace, root: Path) -> int:
    if len(args.rest) < 2:
        raise HiveError("hive link ITEM source|based-on|contradicts|refines ITEM…")
    return said(verbs.link(root, args.item, args.rest[0], args.rest[1:], args.remove, args.trigger))


def cmd_move(args: argparse.Namespace, root: Path) -> int:
    if len(args.rest) != 1:
        raise HiveError("hive move ITEM topic/")
    result = verbs.move(root, args.item, args.rest[0], args.trigger)
    return said(result)


def cmd_tag(args: argparse.Namespace, root: Path) -> int:
    return said(verbs.tag(root, args.item, args.rest, args.remove, args.trigger))


def cmd_done(args: argparse.Namespace, root: Path) -> int:
    return said(verbs.done(root, args.item, _rest(args), based_on=args.based_on, replaces=args.replaces,
                           ruled_out=args.ruled_out, sources=args.source, title=args.title, description=args.description,
                           verdict=args.verdict, trigger=args.trigger))


def cmd_delete(args: argparse.Namespace, root: Path) -> int:
    return said(verbs.delete(root, args.item, args.force, args.trigger))


def cmd_undo(args: argparse.Namespace, root: Path) -> int:
    return said(verbs.undo(root, args.change, args.trigger))


def _listed(root: Path, args: argparse.Namespace) -> tuple[str, list[str], list[str]]:
    nodes = iter_nodes(root)
    topic, tags, words = "", [], []
    for word in args.words:
        if word.startswith("@"):
            tags.append(word)
        elif topics.is_topic_word(word) and not topic:
            topic = topics.resolve(nodes, word).path
        else:
            words.append(word)
    return topic, tags, words


def _home(root: Path) -> str:
    """Home: a person's home, which counts as their visit; an agent's overview, from its last change."""
    me = who()
    return home.home(root, visit=True) if okf.is_human(me) else context.context(root, me=me)


def cmd_list(args: argparse.Namespace, root: Path) -> int:
    topic, tags, words = _listed(root, args)
    if args.json:
        return _json_list(root, topic, tags, words, args.since)
    if not (topic or tags or words or args.since):
        return show_home(_home(root))
    return show(page.build(root, topic, tags, words, args.since, args.whole).text())


def _json_list(root: Path, topic: str, tags: list[str], words: list[str], since: str) -> int:
    print(json.dumps(page.rows(iter_nodes(root), topic, tags, words, since), indent=2, ensure_ascii=False))
    return 0


def cmd_read(args: argparse.Namespace, root: Path) -> int:
    args.item = " ".join(args.item)
    if args.about:
        return show(inside.answer(root, args.item, args.about, args.diff)[0])
    if args.json:
        node = links.find_item(iter_nodes(root), args.item)
        print(json.dumps({"address": node.address, **node.frontmatter(), "content": node.content}, indent=2,
                         ensure_ascii=False, default=str))
        return 0
    return show(item.item_text(root, args.item, args.diff, args.related))


def cmd_context(args: argparse.Namespace, root: Path) -> int:
    topic = args.topic or ("" if args.about else _used(root))
    print(context.context(root, topic, args.about, args.budget))
    return 0


def cmd_keep(args: argparse.Namespace, root: Path) -> int:
    return said(verbs.keep(root, args.item, _rest(args), args.trigger, snapshot=args.snapshot))


def cmd_defer(args: argparse.Namespace, root: Path) -> int:
    return said(verbs.defer(root, args.item, _rest(args), args.until, args.trigger))


def cmd_review(args: argparse.Namespace, root: Path) -> int:
    where = topics.resolve(iter_nodes(root), args.topic).path if args.topic else _used(root)
    found = review.listing(root, where, args.diff, context.budget_of(root), elsewhere=args.elsewhere, only=bool(args.topic))
    show(found.text)
    return 1 if found.count else 0


def cmd_use(args: argparse.Namespace, root: Path) -> int:
    if args.remove:
        file = folder.nearest(Path.cwd())
        if file is None:
            raise HiveError("this folder uses no topic")
        file.unlink()
        ok(f"Removed {file}")
        return 0
    if not args.topic:
        found = folder.used(root, Path.cwd())
        print(f"{found.topic}/ (from {found.file})" if found else "No topic: this folder has no .hive.yaml")
        return 0
    if not args.topic.endswith("/") and hives.path_of(args.topic):
        raise HiveError(f"{args.topic} is one of your hives: hive hives switch {args.topic} works in it; "
                        f"for a topic of that name, write {args.topic}/")
    used = folder.use(root, Path.cwd(), args.topic)
    if used.new:
        ok(f"New topic {used.topic}/")
    ok(f"This folder uses {used.topic}/ ({folder.FILE})")
    return 0


def cmd_hives(args: argparse.Namespace, root: Path) -> int:
    verb, *rest = args.what or ["list"]
    if verb == "add" and len(rest) == 2:
        ok(f"{rest[0]}: {hives.add(*rest)}")
    elif verb == "remove" and len(rest) == 1:
        ok(f"Removed {rest[0]} from your list: {hives.remove(rest[0])} is not touched")
    elif verb == "switch" and len(rest) == 1:
        ok(f"Switched to {rest[0]}: {hives.switch(rest[0])}")
        if os.environ.get("HIVE_HOME"):
            hint(f"HIVE_HOME is set ({os.environ['HIVE_HOME']}) and comes first: unset HIVE_HOME to use {rest[0]}")
        hint("Agents already running keep the hive they started with")
    elif verb != "list" or rest:
        raise HiveError("hive hives, hive hives add NAME PATH, hive hives switch NAME, or hive hives remove NAME")
    else:
        listed, here = hives.listed(), root.resolve()
        width = max(map(len, listed), default=0)
        print("\n".join(f"{'*' if path.resolve() == here else ' '} {name:<{width}}  {path}" for name, path in listed.items())
              or f"No hives listed in {hives.config_file()}: hive hives add NAME PATH")
    return 0


ACCESS_USAGE = ("hive access [invite NAME [--admin] [--device D] [--url URL] | remove NAME | group NAME [MEMBER…] | "
                "grant HIVE NAME|--group G [--write] | revoke HIVE NAME|--group G | disconnect NAME [AGENT] | "
                "forget NAME [N] | rename NAME N DEVICE | allow-redirect HOST [--remove] | rotate]")


def toolboxes_said(public: str) -> None:
    boxes = toolbox.listed()
    if boxes:
        ok(f"Toolboxes: {', '.join(boxes)}, their tools at {public}/mcp too, for those granted tools/NAME")


TOOLS_USAGE = ("hive tools, hive tools add NAME --shared|--isolated -- COMMAND [ARGS…] (a stdio MCP server; again to change it), "
               "or hive tools remove NAME")


def cmd_tools(args: argparse.Namespace, root: Path) -> int:
    verb, *rest = args.what or ["list"]
    if verb == "add" and "--" in rest:  # its own options, before the command: the command's are its own
        at = rest.index("--")
        mine, started = rest[:at], rest[at + 1:]
        said = [run for run in toolbox.RUN if f"--{run}" in mine]
        mine = [m for m in mine if m not in ("--shared", "--isolated")]
        if len(mine) != 1:
            raise HiveError(TOOLS_USAGE)
        box = toolbox.add(mine[0], started, said[0] if len(said) == 1 else "")
        ok(f"Toolbox {box.name}: {' '.join(box.command)}, " + ("isolated: one per person, in their own folder" if box.run == "isolated" else "shared: one for everyone"))
        try:
            box = toolbox.learn(box.name, asyncio.run(toolbox.probe(box, Access().folder / "toolboxes")))
            print("\n".join(f"  {tool}  {kind}" for tool, kind in box.tools.items()) or "  It lists no tool.")
        except Exception as error:  # listed all the same: its tools are learnt when it first starts
            hint(f"It did not start: {error}. Its tools are learnt when it does.")
        hint(f"Its tools are at URL/mcp ({box.name}_TOOL) for those you grant it: hive access grant tools/{box.name} NAME [--write]")
    elif verb == "remove" and len(rest) == 1:
        toolbox.remove(rest[0])
        Access().revoke_all(toolbox.target(rest[0]))
        ok(f"Removed the toolbox {rest[0]}: its tools are gone from URL/mcp, and who could use it no longer can")
    elif verb != "list" or rest:
        raise HiveError(TOOLS_USAGE)
    else:
        boxes = toolbox.listed()
        width = max(map(len, boxes), default=0)
        print("\n".join(f"{b.name:<{width}}  {' '.join(b.command)}  ({b.run}; "
                        + ", ".join(f"{sum(k == kind for k in b.tools.values())} {kind}" for kind in toolbox.KINDS) + ")"
                        for b in boxes.values()) or f"No toolboxes in {toolbox.file()}: hive tools add NAME --shared|--isolated -- COMMAND")
    return 0


def cmd_access(args: argparse.Namespace, root: Path) -> int:
    verb, *rest = args.what or ["list"]
    who = [args.group] if args.group else rest[1:]
    access = Access()
    if verb == "invite" and len(rest) == 1:
        url = access.setting("url", args.url.rstrip("/")) if args.url else access.setting("url")
        if not url:
            raise HiveError("where is it served? hive access invite NAME --url https://hive.example.com")
        token = access.invite(rest[0], admin=args.admin, device=args.device)
        on = f' on "{args.device.strip()}"' if args.device.strip() else ""
        ok(f"Invited {rest[0]}{' (admin)' if args.admin else ''}: open within 15 minutes, once, to save a passkey{on}")
        print(f"{url}/invite#{token}")
    elif verb == "remove" and len(rest) == 1:
        access.remove(rest[0])
        ok(f"Removed {rest[0]}: their passkeys and assistants no longer reach any hive")
    elif verb == "group" and len(rest) >= 1:
        access.group(rest[0], rest[1:])
        ok(f"{rest[0]}: {', '.join(rest[1:])}" if rest[1:] else f"Removed the group {rest[0]}")
    elif verb in ("grant", "revoke") and len(rest) >= 1 and len(who) == 1:
        box, tool = toolbox.name_of(rest[0]), toolbox.tool_of(rest[0])
        if box:
            tools = toolbox.check(rest[0]).tools
        elif hives.path_of(rest[0]) is None:
            raise HiveError(hives.unknown(rest[0]))
        shown = f"--group {who[0]}" if args.group else who[0]
        if verb == "grant" and box:  # its tools switched on: every one it has now, or one more; read only without --write
            level, held = access.held(toolbox.target(box), who[0], bool(args.group))
            on = [*held, tool] if tool else [t for t in tools if args.write or tools[t] == "reads"]
            access.set_tools(toolbox.target(box), who[0], bool(args.group), level == "read" if tool else not args.write, on)
            ok(f"{shown} can use {tool} of the toolbox {box}" if tool else
               f"{shown} can use {'every tool' if args.write else 'the tools that read'} of the toolbox {box}: "
               + (", ".join(t for t in tools if args.write or tools[t] == "reads") or "none yet"))
        elif verb == "grant":
            access.grant(rest[0], who[0], bool(args.group), "write" if args.write else "read")
            ok(f"{shown} can {'read and write' if args.write else 'read'} {rest[0]}")
        elif access.revoke(rest[0], who[0], bool(args.group)):
            ok(f"{shown} no longer reaches {rest[0]}")
        else:
            raise HiveError(f"{shown} had no grant on {rest[0]}")
    elif verb == "disconnect" and len(rest) in (1, 2):
        count = access.disconnect(rest[0], rest[1] if len(rest) == 2 else "")
        ok(f"Disconnected {count} agent{'s' * (count != 1)} of {rest[0]}")
    elif verb == "forget" and len(rest) in (1, 2):
        keys = access.passkeys(rest[0])
        if len(rest) == 1:
            if access.person(rest[0]) is None:
                raise HiveError(f"no one named {rest[0]}")
            for n, key in enumerate(keys, 1):
                print(f"{n}  {providers.said(key)}")
            return 0
        if not rest[1].isdigit() or not 1 <= int(rest[1]) <= len(keys):
            raise HiveError(f"{rest[0]} has {len(keys)} passkey{'s' * (len(keys) != 1)}: hive access forget {rest[0]} N, N from the list")
        access.forget(rest[0], keys[int(rest[1]) - 1]["id"])
        ok(f"Removed passkey {rest[1]} of {rest[0]}: signed out everywhere; their assistants stay connected")
    elif verb == "rename" and len(rest) == 3:
        keys = access.passkeys(rest[0])
        if not rest[1].isdigit() or not 1 <= int(rest[1]) <= len(keys):
            raise HiveError(f"{rest[0]} has {len(keys)} passkey{'s' * (len(keys) != 1)}: hive access forget {rest[0]} lists them")
        access.rename_passkey(rest[0], keys[int(rest[1]) - 1]["id"], rest[2])
        ok(f"Passkey {rest[1]} of {rest[0]}: {rest[2].strip() or 'no name'}")
    elif verb == "allow-redirect" and len(rest) == 1:
        access.allow_redirect(rest[0], allow=not args.remove)
        ok(f"Agents may {'no longer ' if args.remove else ''}return to {rest[0]}")
    elif verb == "rotate" and not rest:
        access.rotate()
        ok("A new key: every agent connects again, every invite and sign-in is void; passkeys stay")
    elif verb != "list" or rest:
        raise HiveError(ACCESS_USAGE)
    else:
        print(access_listed(access))
    return 0


def access_listed(access: Access) -> str:
    people, agents = access.people(), access.agents()
    if not people:
        return "No one yet: hive access invite NAME --admin --url https://hive.example.com"
    lines = ["People"]
    for p in people:
        mine = [f"{a.name} ({'URL/mcp' if a.hive == HUB else a.hive}{', ' + a.said if a.said else ''})" for a in agents if a.person == p.name]
        keys = f"{len(p.passkeys)} passkey{'s' * (len(p.passkeys) != 1)}" if p.passkeys else "no passkey yet"
        lines.append(f"  {p.name}{' · admin' if p.admin else ''} · {keys}" + (f" · assistants: {', '.join(mine)}" if mine else ""))
    if groups := access.groups():
        lines += ["Groups", *(f"  {g}: {', '.join(members)}" for g, members in groups.items())]
    if grants := access.grants():
        lines += ["Hives", *(f"  {hive}: " + ", ".join(f"{'--group ' if grp else ''}{who} {level}" for who, grp, level in rows)
                             for hive, rows in grants.items())]
    return "\n".join([*lines, "Agents may return to " + ", ".join(access.redirects())])


def cmd_init(args: argparse.Namespace, root: Path) -> int:
    init_hive(root, in_repo=args.in_repo)
    if args.about:
        describe(root, args.about, args.trigger)
    ok(f"Created a hive at {root}")
    hint('Next: hive add "what you know, or need to do" my-project/, or hive serve to start in the browser')
    return 0


def cmd_about(args: argparse.Namespace, root: Path) -> int:
    if args.text:
        describe(root, " ".join(args.text), args.trigger)
        ok(f"{hives.name_of(root) or root.name}: {about(root)}")
    else:
        print(about(root) or "Nothing said yet: hive about \"what goes in it, and what does not\"")
    return 0


def cmd_sync(args: argparse.Namespace, root: Path) -> int:
    from hive.core import sync

    if args.every is not None:
        from hive.web.sharing import WORDS, Sharing

        if args.every not in WORDS:
            raise HiveError(f"--every {args.every}: one of {', '.join(WORDS)}")
        Sharing(root).set_every(WORDS[args.every])
        ok(f"hive serve syncs it every {args.every}, and a few seconds after each change" if WORDS[args.every]
           else "hive serve syncs it a few seconds after each change made here, and on Sync; no longer on a schedule")
        return 0
    if args.check:
        found = sync.check(root)
        for problem in found:
            err(problem)
        if not found:
            ok("Every file reads, no key twice, no conflict marker, no handle twice")
        return 2 if found else 0
    if sync.setup(root, args.trigger):
        ok("This clone merges items with hive's merge driver (.gitattributes, merge.hive.driver)")
    if args.setup:
        return 0
    try:
        done = sync.sync(root, busy=args.busy, remote=args.remote, trigger=args.trigger)
    except sync.SyncError as error:
        raise HiveError(str(error)) from None
    words = {"even": "Up to date with", "pulled": "Pulled from", "pushed": "Pushed to",
             "behind": "Behind (busy: it catches up when idle)", "refused": "Not pushed to"}
    ok(f"{words.get(done.state, done.state)} {args.remote}" + (" · merged" if done.merged else "")
       + (f" · {done.said}" if done.said else ""), *(("✗", "red") if done.state == "refused" else ()))
    for problem in done.problems:
        err(problem)
    for path in done.kept:
        hint(f"two versions kept in {path}: read it, then hive keep it")
    return 2 if done.state == "refused" else 0


GITHUB_USAGE = "hive github [setup --app-id N --key FILE | repos | share OWNER/REPO | clone OWNER/REPO [PATH] [--name NAME]]"


def cmd_github(args: argparse.Namespace, root: Path) -> int:
    from hive.core import github

    verb, rest = (args.what[0], args.what[1:]) if args.what else ("", [])
    if verb == "credential":  # git asks: hive github credential get
        return github.credential(rest[0] if rest else "", sys.stdin, sys.stdout)
    if verb == "setup" and not rest and args.app_id and args.key:
        ok(f"Signs in to GitHub as {github.setup(args.app_id, Path(args.key).expanduser())}; kept in {github.folder()}")
        hint("its repositories: hive github repos")
        return 0
    if verb == "repos" and not rest:
        found = github.repos()
        for repo in found:
            console.print(repo["name"] + "  [dim]" + " · ".join(
                w for w, on in (("private", repo["private"]), ("empty", repo["empty"])) if on) + "[/dim]")
        if not found:
            hint("The App reaches no repository yet: add some to it on GitHub (Configure, Repository access)")
        return 0
    repo = github.repo_of(rest[0]) if rest else None
    if verb == "share" and repo and len(rest) == 1:
        from hive.web.sharing import Sharing

        require_hive(root)
        try:
            last = Sharing(root).connect(github.address(*repo))["last"]
        except ValueError as error:
            raise HiveError(str(error)) from None
        ok(f"Shared through {'/'.join(repo)}" + (f" · {last['said']}" if last and last["said"] else ""),
           *(("✗", "red") if last and last["state"] == "refused" else ()))
        return 2 if last and last["state"] == "refused" else 0
    if verb == "clone" and repo and len(rest) in (1, 2):
        name = hives.check_name(args.name or repo[1])
        if name in hives.listed():
            raise HiveError(f"there is a hive named {name} already: --name ANOTHER")
        where = github.clone(*repo, Path(rest[1] if len(rest) == 2 else repo[1]))
        hives.add(name, str(where))
        ok(f"Cloned {'/'.join(repo)}: the hive in {where}, listed as {name}")
        hint(f"hive serve syncs it every 5m, and after each change: hive --hive {name} sync --every to change it")
        return 0
    if verb or rest:
        raise HiveError(GITHUB_USAGE)
    if github.app() is None:
        hint("No GitHub App yet: hive github setup --app-id N --key app.pem (docs/GITHUB.md)")
        return 0
    found = github.about()
    ok(f"{found['name']}, installed on {', '.join(found['installed']) or 'nothing yet'}")
    hint(found["url"])
    return 0


def cmd_merge_driver(args: argparse.Namespace, root: Path) -> int:
    from hive.core import merge

    return merge.main(args.files)


def _serve_demo(args: argparse.Namespace) -> int:
    """Only what is served from outside, for guests: no page with a token, no hive of this machine."""
    from hive.web import server, service

    if not args.public or not args.hives_folder:
        raise HiveError("--demo goes with --public URL and --hives-folder DIR (empty: each visitor's hives go there)")
    if args.install:
        raise HiveError("--demo is for a container or a host of its own, not for --install")

    def ready(port: int) -> None:
        ok(f"Demo at {args.public.rstrip('/')}, from {args.public_host}:{port}: anyone can start one, and it can be erased at any time")

    for role in ("AUTHOR", "COMMITTER"):  # visitors see their history: not who runs this
        os.environ[f"GIT_{role}_NAME"], os.environ[f"GIT_{role}_EMAIL"] = "Hive", "hive@localhost"
    with contextlib.suppress(KeyboardInterrupt):
        server.public_side().serve(args.public, args.public_port or service.PUBLIC_PORT, args.public_host, ready,
                                   Path(args.hives_folder).expanduser().absolute(), demo=True)
    return 0


def cmd_serve(args: argparse.Namespace, root: Path) -> int:
    import webbrowser

    from hive.web import server, service

    if args.demo:
        return _serve_demo(args)
    require_hive(root)
    if args.uninstall:
        gone = service.uninstall()
        ok(f"Stopped, and took {gone} away" if gone else "No hive serve was installed")
        return 0
    port = service.PORT if args.port is None and (args.install or args.service) else args.port or 0
    public, public_port = args.public.rstrip("/"), args.public_port or service.PUBLIC_PORT
    for flag, given in (("--public-port", args.public_port), ("--hives-folder", args.hives_folder),
                        ("--public-host", args.public_host != "127.0.0.1")):
        if given and not public:
            raise HiveError(f"{flag} goes with --public URL")
    folder = hives_folder(args)
    if args.install and args.public_host != "127.0.0.1":
        raise HiveError("--public-host is for a container; the service listens on 127.0.0.1, for a proxy on this machine")
    if args.install:
        if public:
            server.public_side().Public(public, hives_folder=folder)  # what it needs, checked now rather than at every start
            if os.environ.get("HIVE_ACCESS_KEY", "").strip():
                warn("The service does not get HIVE_ACCESS_KEY: it signs with access/key, beside hives.yaml.")
        ok(f"Installed: hive serve runs at login and whenever it stops, at "
           f"{service.install(root, port, public=public, public_port=public_port, hives_folder=folder)}")
        if public:
            ok(f"From outside: every listed hive at {public}/mcp, from 127.0.0.1:{public_port} behind your proxy")
            ok(f"Hives an admin makes from the page go in {_tilde(folder)}")
            toolboxes_said(public)
        hint("hive open opens it; hive serve --uninstall takes it away" + ("" if public else "; --public URL serves it from outside too"))
        return 0

    def ready(address: str) -> None:
        ok(f"Serving at {address}")
        if args.host != "127.0.0.1":
            warn(f"Open to your network on {args.host}: the traffic is not encrypted.")
        if public:
            ok(f"From outside: every listed hive at {public}/mcp, from {args.public_host}:{public_port} behind your proxy")
            ok(f"Hives an admin makes from the page go in {_tilde(folder)}")
            toolboxes_said(public)
        if not args.no_open:
            webbrowser.open(address)

    with contextlib.suppress(KeyboardInterrupt):
        topic = topics.resolve(iter_nodes(root), args.topic).path if args.topic else ""
        server.serve(root, port, topic, on_ready=ready, host=args.host, as_service=args.service,
                     public=public, public_port=public_port, hives_folder=folder, public_host=args.public_host)
    return 0


def hives_folder(args: argparse.Namespace) -> Path | None:
    """Where hives an admin makes from the page go: --hives-folder, or ~/hives when served from outside. One folder
    chosen here, never a path from a browser."""
    if not (args.public or getattr(args, "gateway", "")):
        return None
    return Path(args.hives_folder or "~/hives").expanduser().absolute()


def _tilde(folder: Path | None) -> str:
    """A folder as people read it: under ~ when in the home folder."""
    if folder is None:
        return ""
    home = Path.home().resolve()
    return "~/" + folder.resolve().relative_to(home).as_posix() if folder.resolve().is_relative_to(home) else str(folder)


def cmd_open(args: argparse.Namespace, root: Path) -> int:
    import webbrowser

    from hive.web import service

    topic = topics.resolve(iter_nodes(root), args.topic).path if args.topic else ""
    address = service.opening(root, topic)
    ok(f"Opening {address}")
    webbrowser.open(address)
    return 0


def cmd_mcp(args: argparse.Namespace, root: Path) -> int:
    from hive.mcp import server

    if args.call:
        pairs = [param.partition("=") for param in args.params]
        if any(not sep for _, sep, _ in pairs):
            raise HiveError("give the tool's arguments as name=value")
        given: dict[str, str | list[str]] = {}
        for name, _, value in pairs:
            held = given.get(name)
            given[name] = value if held is None else [*([held] if isinstance(held, str) else held), value]
        print(server.call(root, args.call, given))
        return 0
    if args.public and args.gateway:
        raise HiveError("--public or --gateway, not both")
    if args.hives_folder and not (args.public or args.gateway):
        raise HiveError("--hives-folder goes with --public URL")
    if args.public or args.gateway:
        from hive.web import service

        try:
            from hive.access import public
            from hive.access.gateway import Gateway
        except ModuleNotFoundError as error:
            raise HiveError(f"hive mcp --public needs the extra: pip install 'hive[public]' ({error.name} is missing)") from None
        gateway = Gateway(Path(args.gateway)) if args.gateway else None
        address = gateway.url if gateway else args.public.rstrip("/")

        def listening(port: int) -> None:
            ok(f"Serving every listed hive at {address}/mcp, from 127.0.0.1:{port}{'' if gateway else ' behind your proxy'}")
            ok(f"Hives an admin makes from the page go in {_tilde(hives_folder(args))}")
            toolboxes_said(address)
            hint("hive access shows who may reach which hive")

        with contextlib.suppress(KeyboardInterrupt):
            public.serve(address, args.port or service.PUBLIC_PORT, args.host, listening, hives_folder(args), gateway=gateway)
        return 0
    if args.http:
        def ready(url: str, token: str) -> None:
            print(f"Serving the hive's tools at {url}\nToken: {token}", flush=True)
            print(f"  claude mcp add --transport http hive {url} --header 'Authorization: Bearer {token}'", flush=True)

        with contextlib.suppress(KeyboardInterrupt):
            server.serve_http(root, args.port, args.host, ready)
        return 0
    server.serve(root)
    return 0


def cmd_log(args: argparse.Namespace, root: Path) -> int:
    from hive.core import log

    if args.reset and args.levels:
        raise HiveError("--reset goes alone")
    now = log.reset() if args.reset else log.change(",".join(args.levels)) if args.levels else log.in_effect()
    width = max(map(len, now))
    console.print("\n".join(f"{part:<{width}}  {level}" for part, level in now.items()), highlight=False)
    if args.reset or args.levels:
        ok("Hive servers running take it within seconds")
    kept = log.changed()
    hint(f"Set here: {kept}; hive log --reset goes back to $HIVE_LOG" if kept else
         f"From $HIVE_LOG ({log.SERVED} when not set); hive log PART=LEVEL changes one: {', '.join(log.LEVELS)}")
    return 0


def cmd_reindex(args: argparse.Namespace, root: Path) -> int:
    from hive.core import index

    ok(f"Index rebuilt: {index.rebuild(root)} notes")
    return 0


def cmd_completion(args: argparse.Namespace, root: Path) -> int:
    import argcomplete

    shell = args.shell or Path(os.environ.get("SHELL", "bash")).name
    shell = shell if shell in ("bash", "zsh", "fish") else "bash"
    print(argcomplete.shellcode(["hive"], shell=shell))
    return 0


def batch_commands(text: str) -> list[tuple[int, list[str]]]:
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
                glue = "\n"
                continue
            if "escaped character" in str(error):
                pending, glue = pending.rstrip()[:-1], ""
                continue
            raise HiveError(f"line {start}: {error}") from error
        first, pending = pending.splitlines()[0], ""
        argv = argv[1:] if argv[:1] == ["hive"] else argv
        if not argv or argv[0] not in WRITES:
            raise HiveError(f"line {start}: not something a batch can do: {first}")
        if "-" in argv:
            raise HiveError(f"line {start}: a batch reads its commands from stdin, so a command in it cannot: {first}")
        commands.append((start, argv))
    if pending:
        raise HiveError(f"line {start}: a quote opened here is never closed")
    return commands


def batch_steps(root: Path, text: str, trigger: str = "") -> list[operations.Step]:
    """A batch's lines, every one parsed before any runs."""
    parser = build_parser()
    steps = []
    for number, argv in batch_commands(text):
        heard = io.StringIO()
        try:
            with contextlib.redirect_stderr(heard):
                args = parse(parser, argv)
        except SystemExit as error:
            why = (heard.getvalue().strip().splitlines() or [""])[-1].split("error: ", 1)[-1]
            raise HiveError(f"line {number}: hive {argv[0]} cannot take these arguments ({why}); nothing was changed"
                            ) from error

        def do(_: dict[str, str], name: str = argv[0], args: argparse.Namespace = args) -> verbs.Result:
            args.trigger = trigger or args.trigger
            token = _RESULTS.set(results := [])
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    HANDLERS[name](args, root)
            finally:
                _RESULTS.reset(token)
            return results[0]

        steps.append(operations.Step(argv[0], do, f"line {number}"))
    return steps


def run_batch(root: Path, text: str, message: str, trigger: str = "", evidence: str = "", **how: Any) -> operations.Receipt:
    return operations.apply(root, batch_steps(root, text, trigger), message, trigger, evidence, **how)


def cmd_batch(args: argparse.Namespace, root: Path) -> int:
    text = sys.stdin.read()
    if not batch_commands(text):
        raise HiveError("nothing to do: give hive commands on stdin, one per line")
    done = run_batch(root, text, args.message, args.trigger, args.evidence, dry=args.dry_run, revision=args.revision, key=args.key)
    if done.again:
        ok(f"Already made with this key, as {done.change[:7]}: nothing was done again")
        return 0
    count = f"{len(done.steps)} change{'s' * (len(done.steps) != 1)}"
    if done.dry:
        ok(f"{count} would be made in one commit; nothing was kept. The hive is at {done.revision}")
        for _, result in done.steps:
            for row in result.lines:
                hint(row)
        return 0
    ok(f"{count} in one commit: {args.message}")
    if done.warning:
        warn(done.warning)
    return 0


HANDLERS: dict[str, Callable[[argparse.Namespace, Path], int]] = {
    "add": cmd_add, "edit": cmd_edit, "link": cmd_link, "move": cmd_move, "tag": cmd_tag, "done": cmd_done,
    "delete": cmd_delete, "list": cmd_list, "read": cmd_read, "context": cmd_context, "review": cmd_review,
    "keep": cmd_keep, "defer": cmd_defer, "undo": cmd_undo, "sync": cmd_sync, "merge-driver": cmd_merge_driver,
    "use": cmd_use, "hives": cmd_hives, "serve": cmd_serve, "open": cmd_open, "mcp": cmd_mcp, "access": cmd_access, "tools": cmd_tools, "github": cmd_github, "batch": cmd_batch, "log": cmd_log, "reindex": cmd_reindex,
    "completion": cmd_completion, "init": cmd_init, "about": cmd_about,
}
WRITES = {"add", "edit", "link", "move", "tag", "done", "delete", "keep", "defer"}
NO_HIVE = {"init", "serve", "completion", "mcp", "hives", "access", "tools", "github", "log", "merge-driver"}


def complete(prefix: str, parsed_args: argparse.Namespace, **_: object) -> list[str]:
    name, colon, rest = prefix.partition(":")
    other = hives.path_of(name) if colon else None
    try:
        nodes = iter_nodes(other or hive_root(getattr(parsed_args, "hive", None)))
    except Exception:  # noqa: BLE001
        return []
    if other is not None:  # mika:tokyo/x, an item in a listed hive
        return [f"{name}:{found}" for found in _names(nodes, rest)]
    if prefix.startswith("@"):
        tags = {f"@{tag}" for node in nodes for tag in items.tags(node)} | {"@todo", "@pinned"}
        return sorted(tag for tag in tags if tag.startswith(prefix))
    return _names(nodes, prefix) + sorted(f"{n}:" for n in hives.listed() if prefix and n.startswith(prefix))


def _names(nodes: list, prefix: str) -> list[str]:
    found = {f"{topic}/" for topic in topics.all_topics(nodes)}
    found |= {node.address.rsplit("/", 1)[-1] for node in nodes if node.kind != "topic"}
    return sorted(name for name in found if name.startswith(prefix))


def complete_hive(prefix: str, **_: object) -> list[str]:
    return sorted(name for name in hives.listed() if name.startswith(prefix))


def complete_hives(prefix: str, parsed_args: argparse.Namespace, **_: object) -> list[str]:
    said = parsed_args.what
    if len(said) == 2 and said[0] == "add":
        from argcomplete.completers import DirectoriesCompleter

        return list(DirectoriesCompleter()(prefix))
    choices = ["add", "switch", "remove"] if not said else list(hives.listed()) if said in (["remove"], ["switch"]) else []
    return [choice for choice in choices if choice.startswith(prefix)]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hive", description="Hive: one memory for you and all your AI agents.",
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=overview())
    parser.add_argument("--version", action="version", version=f"hive {__version__}")
    parser.add_argument("--hive", metavar="PATH|NAME", help="the hive, or its name in hive hives (env: HIVE_HOME; default ~/.hive)"
                        ).completer = complete_hive  # type: ignore[attr-defined]
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    def command(name: str) -> argparse.ArgumentParser:
        examples = EXAMPLES.get(name)
        return sub.add_parser(name, **({} if name in HIDDEN else {"help": HELP[name]}),
                              description=HELP[name][0].upper() + HELP[name][1:] + ".",
                              formatter_class=argparse.RawDescriptionHelpFormatter,
                              epilog="Examples:\n" + "\n".join(f"  {e}" for e in examples) if examples else None)

    def writes(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--trigger", default="", help=argparse.SUPPRESS)
        return p

    def completed(action: argparse.Action) -> None:
        action.completer = complete  # type: ignore[attr-defined]

    def named(p: argparse.ArgumentParser, rest: str = "") -> argparse.ArgumentParser:
        completed(p.add_argument("item", help="its [id], address, a few words of it, or topic/"))
        if rest:
            completed(p.add_argument("rest", nargs="*", metavar=rest))
        return writes(p)

    def several(p: argparse.ArgumentParser, flag: str, text: str) -> None:
        completed(p.add_argument(flag, action="append", default=[], metavar="ITEM", help=text))

    p = writes(command("add"))
    completed(p.add_argument("words", nargs="*", metavar="TEXT | URL | topic/ | @TAG"))
    several(p, "--source", "where it came from: a URL, a file, a note, topic/ or words (repeatable)")
    several(p, "--based-on", "what it is based on: an existing note, topic/ or @tag (its notes now); several ids at once: \"23a6 509f\". With @todo it stays a to-do")
    several(p, "--replaces", "the note of the same kind it replaces")
    p.add_argument("--remind", default="", metavar="2h|3d|1w|3m|1y|ever", help="remind me in, to look again")
    p.add_argument("--title", default="")
    p.add_argument("--name", default="", help="its file name in its topic")
    p.add_argument("--new", action="store_true", help="add it even if it looks like an existing note")
    p.add_argument("--corroborate", action="store_true", help="add your source to the existing note that says it")
    p.add_argument("--kind", default="", choices=items.KINDS, help="a finding with a source that rests on others too")
    p.add_argument("--description", default="", help="one line beside the title in lists: the numbers, say")
    p.add_argument("--verdict", default="", help="where it stands (promising, confirmed…): one at a time")

    p = named(command("edit"), "TEXT")
    several(p, "--source", "why the text changed (sources add up)")
    p.add_argument("--content", help="the whole text ('-' reads stdin)")
    p.add_argument("--append", help="add a paragraph")
    p.add_argument("--title")
    p.add_argument("--description")
    p.add_argument("--remind", default="", metavar="2h|3d|1w|3m|1y|ever", help="remind me in, from now")
    p.add_argument("--kind", default="", choices=items.KINDS, help="what it is, where how it is written says another")
    p.add_argument("--find", help="the one passage TEXT replaces, the rest as it is")
    p.add_argument("--correct", metavar="WHY", help="a correction: said under the text, with the day")
    p.add_argument("--verdict", default="", help="where it stands, replacing where it stood ('none' takes it off)")
    p.add_argument("--verdicts", help="on a topic: the verdicts its notes take, in order, with commas between")

    p = named(command("link"), "source|based-on|contradicts|refines ITEM")
    p.add_argument("--remove", action="store_true")
    named(command("move"), "topic/")
    p = named(command("tag"), "@TAG")
    p.add_argument("--remove", action="append", default=[], metavar="@TAG")
    p = named(command("done"), "RESULT")
    several(p, "--based-on", "what decides it")
    several(p, "--replaces", "the decision it supersedes")
    p.add_argument("--ruled-out", dest="ruled_out", action="store_true", help="it went nowhere: say why")
    several(p, "--source", "where the result came from: the to-do becomes a finding, with what was expected")
    p.add_argument("--title", default="", help="the finding's title (else the result's first line)")
    p.add_argument("--description", default="", help="one line beside the title in lists")
    p.add_argument("--verdict", default="", help="where it stands (promising, confirmed…)")
    p = named(command("delete"))
    p.add_argument("--force", action="store_true", help="also what it holds, and the links to it")
    writes(command("undo")).add_argument("change", nargs="?", default="", metavar="CHANGE",
                                         help="a commit of the hive (default: your last change)")

    p = command("list")
    completed(p.add_argument("words", nargs="*", metavar="topic/ | @TAG | WORD"))
    p.add_argument("--since", default="", metavar="WHEN", help="7d, a date, or a note")
    p.add_argument("--all", dest="whole", action="store_true", help="every line, where a group is cut")
    p.add_argument("--json", action="store_true")
    p = command("read")
    completed(p.add_argument("item", nargs="+"))
    p.add_argument("--diff", action="store_true", help="what changed in what it is based on")
    p.add_argument("--related", action="store_true", help="notes about the same things it is not linked to")
    p.add_argument("--about", default="", help='only what it says of these words ("a phrase" as written); on a topic, every note')
    p.add_argument("--json", action="store_true")
    p = command("context")
    completed(p.add_argument("topic", nargs="?", default=""))
    p.add_argument("--about", default="", metavar="WORDS")
    p.add_argument("--budget", type=int, default=0, metavar="CHARS", help=f"default {context.BUDGET}")
    p = command("review")
    completed(p.add_argument("topic", nargs="?", default="", help="this topic only"))
    p.add_argument("--diff", action="store_true", help="show what changed")
    p.add_argument("--elsewhere", action="store_true",
                   help="what changed elsewhere in a whole file it cites, nothing it names: not to review")
    p = named(command("keep"), "NOTE")
    p.add_argument("--snapshot", action="store_true",
                   help="it was true then (a run's results, what was built): what it is based on stops flagging")
    p = named(command("defer"), "WHY")
    p.add_argument("--until", default=verbs.DEFER, metavar="1d|1w|1m", help=f"back to review in (default {verbs.DEFER})")
    p = command("use")
    completed(p.add_argument("topic", nargs="?", default=""))
    p.add_argument("--remove", action="store_true", help="this folder no longer sends its work to a topic")
    command("hives").add_argument("what", nargs="*", metavar="add NAME PATH | switch NAME | remove NAME"
                                  ).completer = complete_hives  # type: ignore[attr-defined]

    p = command("access")
    p.add_argument("what", nargs="*", metavar="invite NAME | remove NAME | group NAME MEMBER… | grant HIVE|tools/BOX[/TOOL] NAME | revoke HIVE NAME | "
                   "disconnect NAME [AGENT] | forget NAME [N] | rename NAME N DEVICE | allow-redirect HOST | rotate")
    p.add_argument("--admin", action="store_true", help="with invite: sees and writes every hive")
    p.add_argument("--device", default="", help="with invite: the device the passkey is for (iPhone, work laptop)")
    p.add_argument("--url", default="", help="with invite: where hive mcp --public serves (remembered)")
    p.add_argument("--group", default="", help="with grant and revoke: a group instead of a person")
    p.add_argument("--write", action="store_true", help="with grant: read and write (default: read); for a toolbox, every tool (default: those that read)")
    p.add_argument("--remove", action="store_true", help="with allow-redirect: no longer allowed")

    command("tools").add_argument("what", nargs=argparse.REMAINDER, metavar="add NAME --shared|--isolated -- COMMAND… | remove NAME")

    p = command("github")
    p.add_argument("what", nargs="*", metavar="setup | repos | share OWNER/REPO | clone OWNER/REPO [PATH]")
    p.add_argument("--app-id", default="", help="with setup: the App's id, on its page on GitHub")
    p.add_argument("--key", default="", help="with setup: the App's private key file (.pem)")
    p.add_argument("--name", default="", help="with clone: the name it is listed under (default: the repository's)")

    p = writes(command("init"))
    p.add_argument("--in-repo", action="store_true", help="a folder of the repository it is in")
    p.add_argument("--about", default="", help="what it is for: what goes in it, and what does not (assistants read it)")
    p = writes(command("about"))
    p.add_argument("text", nargs="*", metavar="TEXT", help="what the hive is for; none: what it says now")
    p = command("serve")
    p.add_argument("topic", nargs="?", default="", help="open on this topic")
    p.add_argument("--port", type=int, help="default: any free port; 8800 with --install")
    p.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to open it to your network (with its token)")
    p.add_argument("--no-open", action="store_true", help="print the address, open no browser")
    p.add_argument("--public", metavar="URL", default="",
                   help="also serve every listed hive from outside at URL, as hive mcp --public does; "
                        "with --install, until installed again without it")
    p.add_argument("--public-port", type=int, default=0, help="with --public, where the proxy reaches it (default: 8801)")
    p.add_argument("--hives-folder", metavar="DIR", default="", help="with --public: where hives made from the page go (default ~/hives)")
    p.add_argument("--public-host", default="127.0.0.1",
                   help="with --public, the address it listens on for the proxy (0.0.0.0 in a container)")
    p.add_argument("--demo", action="store_true",
                   help="with --public and --hives-folder: Hive to try, each visitor a guest with hives of their own, no account")
    p.add_argument("--install", action="store_true", help="keep it running: at login, and whenever it stops")
    p.add_argument("--uninstall", action="store_true", help="stop the one --install keeps running")
    p.add_argument("--service", action="store_true", help=argparse.SUPPRESS)  # run by the service: the page can restart it
    completed(command("open").add_argument("topic", nargs="?", default="", help="open on this topic"))
    p = writes(command("sync"))
    p.add_argument("--setup", action="store_true", help="only set up this clone to merge items (hive init does it)")
    p.add_argument("--check", action="store_true",
                   help="only check: every file reads, no key twice, no conflict marker, no handle twice")
    p.add_argument("--busy", action="store_true",
                   help="leave HEAD and the working tree alone: merge in git's objects and push that")
    p.add_argument("--remote", default="origin")
    p.add_argument("--every", metavar="|".join(["off", "1m", "5m", "10m", "1h", "2h"]),
                   help="only set how often hive serve syncs it (it also pushes a few seconds after each change)")
    p = writes(command("batch"))
    p.add_argument("-m", "--message", default="changes made together", help="the commit's summary")
    p.add_argument("--evidence", default="", help="why, in the commit")
    p.add_argument("--dry-run", action="store_true", help="say what it would do, and keep nothing")
    p.add_argument("--revision", default="", metavar="COMMIT", help="refuse if a note it touches changed since (a dry run says it)")
    p.add_argument("--key", default="", help="your name for this change: run again, it is not made twice")
    p = command("mcp")
    p.add_argument("--call", metavar="TOOL", help="call one tool and print its answer (hive mcp --call hive_list)")
    p.add_argument("--http", action="store_true", help="serve over HTTP instead of stdio")
    p.add_argument("--public", metavar="URL", default="",
                   help="every listed hive at URL/mcp, signed in by passkey (hive access), behind a proxy for TLS")
    p.add_argument("--gateway", metavar="DIR", default="", help=argparse.SUPPRESS)
    p.add_argument("--port", type=int, default=0, help="with --http (default: any free port) or --public (default: 8801)")
    p.add_argument("--hives-folder", metavar="DIR", default="", help="with --public: where hives made from the page go (default ~/hives)")
    p.add_argument("--host", default="127.0.0.1", help="with --http or --public")
    p.add_argument("params", nargs="*", metavar="NAME=VALUE", help="the tool's parameters; a name twice is a list")
    p = command("log")
    p.add_argument("levels", nargs="*", metavar="PART=LEVEL",
                   help="calls, access, sync, toolbox, github or server = debug, info, warning, error or off; a level alone: every part")
    p.add_argument("--reset", action="store_true", help="back to $HIVE_LOG")
    command("reindex")
    p = command("completion")
    p.add_argument("shell", nargs="?", choices=["bash", "zsh", "fish"])
    command("merge-driver").add_argument("files", nargs="*", metavar="%O %A %B %P")
    return parser


def overview() -> str:
    width = max(len(name) for name in HELP)
    return "\n".join(f"{group}\n" + "\n".join(f"  {name:<{width}}  {text}" for name, text in rows) + "\n"
                     for group, rows in COMMANDS)


INTERMIXED = {"add": "words", "list": "words", "edit": "rest", "done": "rest", "tag": "rest", "link": "rest",
              "keep": "rest", "defer": "rest"}


def parse(parser: argparse.ArgumentParser, argv: list[str] | None) -> argparse.Namespace:
    args, extra = parser.parse_known_args(argv)
    field = INTERMIXED.get(args.command or "")
    if extra and field and all(not word.startswith("-") or word == "-" for word in extra):
        getattr(args, field).extend(extra)
    elif extra:
        parser.parse_args(argv)
    return args


def run(args: argparse.Namespace) -> int:
    root = hive_root(args.hive)
    if not args.command:
        require_hive(root)
        return show_home(_home(root))
    if args.command not in NO_HIVE:
        require_hive(root)
    return HANDLERS[args.command](args, root)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    with contextlib.suppress(ImportError):
        import argcomplete

        argcomplete.autocomplete(parser, exclude=list(HIDDEN))
    args = parse(parser, argv)
    try:
        return run(args)
    except HiveError as error:
        err(str(error))
        return 2
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:  # noqa: BLE001
        if os.environ.get("HIVE_DEBUG"):
            raise
        err(f"{type(error).__name__}: {error}")
        err("Run again with HIVE_DEBUG=1 for the details.")
        return 2
