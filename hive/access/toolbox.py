"""Toolboxes: MCP servers run on this machine (over stdio), offered from outside at URL/tools/NAME/mcp to the
people granted tools/NAME (`hive access grant tools/NAME PERSON`), behind the same sign-in as a hive.

An admin lists them in toolboxes.yaml, beside hives.yaml (`hive tools add`); a demo has none. Each is started the
first time it is called, in a folder of its own: one process for everyone (shared), or one per person (each:
person) with HIVE_PERSON set, so what one person's assistants do there never reaches another's. Every call is written
down: when, by whom, which tool.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import anyio
import yaml

from hive import __version__
from hive.core import hives
from hive.core.store import HiveError

PREFIX = "tools/"  # a toolbox's name in grants and tokens: tools/NAME, never a hive's (a hive's name has no /)
EACH = ("shared", "person")
KINDS = ("reads", "changes")  # what a tool does, as its server says or the admin: Read only leaves the ones that read
CALL_TIMEOUT = 120.0  # seconds a tool may take before its answer is given up
START_TIMEOUT = 30.0  # seconds a server may take to start and answer
_PERSON = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]*$")  # a person's name as a folder's: nothing that leaves it
_TOOL = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")  # an MCP tool's name


@dataclass(frozen=True)
class Tool:
    """A tool as its server lists it: whether it says it only reads, and what it says it does."""
    name: str
    reads: bool
    description: str = ""


@dataclass(frozen=True)
class Box:
    name: str
    command: tuple[str, ...]
    each: str = "shared"
    tools: dict[str, str] = field(default_factory=dict)  # each tool its kind

    def runs(self) -> tuple[tuple[str, ...], str]:
        """What its server is started with: a change there starts it again."""
        return self.command, self.each


def file() -> Path:
    return hives.config_file().parent / "toolboxes.yaml"


def listed() -> dict[str, Box]:
    try:
        raw = yaml.safe_load(file().read_text()) or {}
    except FileNotFoundError:
        return {}
    except (OSError, yaml.YAMLError) as error:
        raise HiveError(f"{file()} cannot be read: {error}") from None
    return {str(name): Box(str(name), tuple(str(c) for c in spec.get("command") or []), str(spec.get("each") or "shared"),
                           {str(t): str(k) for t, k in (spec.get("tools") or {}).items() if str(k) in KINDS})
            for name, spec in raw.items() if isinstance(spec, dict) and spec.get("command")}


def _save(boxes: dict[str, Box]) -> None:
    file().parent.mkdir(parents=True, exist_ok=True)
    file().write_text(yaml.safe_dump({box.name: {"command": list(box.command), **({"each": box.each} if box.each != "shared" else {}),
                                                 **({"tools": box.tools} if box.tools else {})} for box in boxes.values()},
                                     sort_keys=False))


def _change(name: str, **changed: Any) -> Box:
    boxes = listed()
    if name not in boxes:
        raise HiveError(f"no toolbox named {name}: hive tools lists them")
    boxes[name] = replace(boxes[name], **changed)
    _save(boxes)
    return boxes[name]


def add(name: str, command: list[str], each: str = "shared") -> Box:
    """A toolbox listed, or changed (its tools as they were)."""
    hives.check_name(name)
    if each not in EACH:
        raise HiveError(f"--each {each}: shared (one for everyone) or person (one per person)")
    if not command:
        raise HiveError(f"how is it started? hive tools add {name} -- COMMAND [ARGS…]")
    boxes = listed()
    boxes[name] = Box(name, tuple(command), each, boxes[name].tools if name in boxes else {})
    _save(boxes)
    return boxes[name]


def remove(name: str) -> Box:
    boxes = listed()
    if name not in boxes:
        raise HiveError(f"no toolbox named {name}: hive tools lists them")
    box = boxes.pop(name)
    _save(boxes)
    return box


def mark(name: str, tool: str, kind: str) -> Box:
    """A tool's kind, as the admin says: reads, or changes (things)."""
    if kind not in KINDS or not _TOOL.match(tool):
        raise HiveError(f"{kind}? A tool reads, or changes things: reads or changes")
    return _change(name, tools={**listed().get(name, Box(name, ())).tools, tool: kind})


def learn(name: str, found: list[Tool]) -> Box:
    """The tools its server lists, each new one kept as its server says it is (one that does not say changes things);
    the kinds known stay. A new tool is given to no one: each person's are switched on by name."""
    box = listed()[name]
    new = {t.name: "reads" if t.reads else "changes" for t in found if t.name not in box.tools}
    return _change(name, tools={**box.tools, **new}) if new else box


def usable(box: Box, grants: list[tuple[str, frozenset[str] | None]]) -> frozenset[str]:
    """The tools of `box` someone may use, from each grant they have (theirs, their groups'): the tools switched on
    there (None: every one, an admin's), only those that read when it is read only."""
    return frozenset(t for level, picked in grants for t, kind in box.tools.items()
                     if (picked is None or t in picked) and (level != "read" or kind == "reads"))


def narrowed(box: Box, tools: frozenset[str], only: str) -> frozenset[str]:
    """Those an agent may use, limited to `only` (hive.access.store.Agent): read, tools:A,B, or both (read;tools:A)."""
    for part in filter(None, only.split(";")):
        tools = (frozenset(t for t in tools if box.tools.get(t) == "reads") if part == "read"
                 else tools & frozenset(part.removeprefix("tools:").split(",")))
    return tools


def limit(box: Box, offered: frozenset[str], reads_only: bool, picked: list[str] | None) -> str:
    """An agent's limit, from what its person chose (on Allow, or an admin in Manage): '' for all it is offered."""
    parts = ["read"] if reads_only else []
    if picked is not None and set(picked) & offered != set(offered):
        parts.append("tools:" + ",".join(t for t in sorted(offered) if t in picked))
    only = ";".join(parts)
    if not narrowed(box, offered, only):
        raise HiveError("pick at least one tool")
    return only


def target(name: str, tool: str = "") -> str:
    """What a grant names: the toolbox (tools/NAME), every tool of it, or one of its tools (tools/NAME/TOOL)."""
    return PREFIX + name + (f"/{tool}" if tool else "")


def name_of(target: str) -> str:
    """The toolbox a grant or a token names (tools/NAME or tools/NAME/TOOL), or ''."""
    return target.removeprefix(PREFIX).split("/")[0] if target.startswith(PREFIX) else ""


def tool_of(target: str) -> str:
    """The one tool a grant names (tools/NAME/TOOL), or '' for the whole toolbox."""
    return target.removeprefix(PREFIX).partition("/")[2] if target.startswith(PREFIX) else ""


def check(target: str) -> Box:
    """The toolbox a grant names, listed, and the tool it names one of its tools."""
    box, tool = listed().get(name_of(target)), tool_of(target)
    if box is None:
        raise HiveError(f"no toolbox named {name_of(target)}: hive tools lists them")
    if tool and tool not in box.tools:
        raise HiveError(f"{box.name} has no tool named {tool}" + (f": {', '.join(box.tools)}" if box.tools else ""))
    return box


async def probe(box: Box, folder: Path) -> list[Tool]:
    """Its tools, from its server started once and stopped: what `hive tools add` shows."""
    bridge = Bridge(box, folder)
    try:
        return await bridge.names()
    finally:
        bridge.close()
        await asyncio.gather(*bridge.tasks, return_exceptions=True)


def _why(error: BaseException, said: Path, start: int) -> str:
    """Why a server did not start: the last line it wrote on stderr this time, and the error under the task group's."""
    try:
        with said.open("rb") as log:
            log.seek(start)
            last = [line.strip() for line in log.read().decode(errors="replace").splitlines() if line.strip()]
    except OSError:
        last = []
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    reason = "it did not answer in time" if isinstance(error, TimeoutError) else str(error) or type(error).__name__
    return f"{reason}; it said: {last[-1][:300]}" if last else reason


class Bridge:
    """A toolbox as an MCP app: what an agent asks there goes to the server it runs, started when first needed,
    started again when it stopped. `folder`: where its folders (shared, or one per person) and the record of calls go."""

    def __init__(self, box: Box, folder: Path) -> None:
        self.box, self.folder = box, folder / box.name
        self.running: dict[str, tuple[Any, asyncio.Event]] = {}  # '' (shared) or the person → its session, what stops it
        self.starting = asyncio.Lock()
        self.tasks: set[asyncio.Task[None]] = set()

    async def names(self, person: str = "") -> list[Tool]:
        """Every tool its server lists: started as `person` when one runs per person."""
        import mcp_types as types

        session, names, cursor = await self.session(person), [], None
        while True:
            found = await session.list_tools(params=types.PaginatedRequestParams(cursor=cursor) if cursor else None)
            names += [Tool(t.name, bool(t.annotations and t.annotations.read_only_hint), (t.description or "").strip()) for t in found.tools]
            if not (cursor := found.next_cursor):
                return names

    async def session(self, person: str) -> Any:
        key = person if self.box.each == "person" else ""
        async with self.starting:
            if key in self.running:
                return self.running[key][0]
            ready: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
            stop = asyncio.Event()
            task = asyncio.create_task(self._run(key, ready, stop))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
            self.running[key] = (await ready, stop)
            return self.running[key][0]

    async def _run(self, key: str, ready: asyncio.Future[Any], stop: asyncio.Event) -> None:
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        if key and not _PERSON.match(key):
            raise HiveError(f"{key!r} cannot name a folder")
        cwd = self.folder / (key or "shared")  # its own folder, never the one Hive was started in
        cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
        env = {"HIVE_PERSON": key} if key else None
        server = StdioServerParameters(command=self.box.command[0], args=list(self.box.command[1:]), env=env, cwd=cwd)
        session, said = None, self.folder / "errors.log"  # what it says on stderr, kept; this start's last line told
        start = said.stat().st_size if said.exists() else 0
        try:
            with said.open("a") as errlog:
                async with stdio_client(server, errlog=errlog) as (read, write), ClientSession(read, write) as session:
                    with anyio.fail_after(START_TIMEOUT):
                        await session.initialize()
                    ready.set_result(session)
                    await stop.wait()
        except BaseException as error:
            if not ready.done():
                ready.set_exception(HiveError(f"{self.box.name} did not start: {_why(error, said, start)}"))
            elif not isinstance(error, asyncio.CancelledError):
                raise
        finally:
            if session is not None and self.running.get(key, (None,))[0] is session:
                del self.running[key]

    def stop(self, person: str = "", session: Any = None) -> None:
        """Its server stopped, for `person` (or everyone when shared); `session`: only if it is still that one, not
        one started since by another call."""
        key = person if self.box.each == "person" else ""
        found = self.running.get(key)
        if found is not None and (session is None or found[0] is session):
            del self.running[key]
            found[1].set()

    def close(self) -> None:
        for _, stop in self.running.values():
            stop.set()
        self.running.clear()

    def record(self, person: str, tool: str, failed: bool) -> None:
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.folder / "calls.log").open("a") as log:
            log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')}\t{person}\t{tool}\t{'failed' if failed else 'ok'}\n")

    def app(self) -> Any:
        """The MCP app served at /tools/NAME/mcp: the server's tools, as it lists them (those offered), each call
        passed on as the agent made it, for the person the token is for (hive.who)."""
        import mcp_types as types
        from mcp.server.lowlevel.server import Server
        from mcp.server.transport_security import TransportSecuritySettings
        from mcp.shared.exceptions import MCPError
        from mcp_types.jsonrpc import CONNECTION_CLOSED, REQUEST_TIMEOUT

        def caller(ctx: Any) -> Any:
            who = ctx.request.scope.get("hive.who") if ctx.request is not None else None
            if who is None:
                raise HiveError("sign in to use this toolbox")
            return who

        def failed(text: str) -> Any:
            return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)

        async def list_tools(ctx: Any, params: Any) -> Any:
            # only the cursor goes on: the agent's envelope (_meta) is for this connection, not the server's
            cursor = getattr(params, "cursor", None)
            who = caller(ctx)
            found = await (await self.session(who.person)).list_tools(params=types.PaginatedRequestParams(cursor=cursor) if cursor else None)
            return types.ListToolsResult(tools=[t for t in found.tools if t.name in who.tools], next_cursor=found.next_cursor)

        async def call_tool(ctx: Any, params: Any) -> Any:
            asking = caller(ctx)
            who = asking.person
            if params.name not in asking.tools:
                self.record(who, params.name, True)
                return failed(f"no tool named {params.name} in this toolbox")
            session = None
            try:
                session = await self.session(who)
                answer = await session.call_tool(params.name, params.arguments, read_timeout_seconds=CALL_TIMEOUT)
            except Exception as error:
                self.record(who, params.name, True)
                if isinstance(error, MCPError) and error.error.code == REQUEST_TIMEOUT:  # slow: the others' calls go on
                    return failed(f"{params.name} took longer than {CALL_TIMEOUT:.0f} seconds: given up")
                if not isinstance(error, MCPError) or error.error.code == CONNECTION_CLOSED:  # stopped: started again next call
                    self.stop(who, session)
                return failed(f"toolbox {self.box.name}: {error or type(error).__name__}")
            self.record(who, params.name, bool(getattr(answer, "is_error", False)))
            return answer

        server = Server(f"hive-tools-{self.box.name}", version=__version__, on_list_tools=list_tools, on_call_tool=call_tool,
                        instructions=f"The toolbox {self.box.name}, on the machine that serves Hive: its tools, as they are.")
        return server.streamable_http_app(transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
