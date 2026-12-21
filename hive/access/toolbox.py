"""Toolboxes: MCP servers run on this machine (over stdio), whose tools are offered from outside at the one address
(URL/mcp), named NAME_TOOL, to the people granted them (`hive access grant tools/NAME PERSON`), behind the same sign-in
as a hive.

An admin lists them in toolboxes.yaml, beside hives.yaml (`hive tools add`); a demo has none. Each is started the
first time it is called, in a folder of its own: one process for everyone (shared), or one per person (isolated)
with HIVE_PERSON set, so what one person's assistants do there never reaches another's. Each call is logged (calls),
and what its server says on stderr (toolbox, at debug).
"""

from __future__ import annotations

import asyncio
import os
import re
import threading
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import anyio
import yaml

from hive.core import hives, log
from hive.core.store import HiveError

PREFIX = "tools/"  # a toolbox's name in grants and tokens: tools/NAME, never a hive's (a hive's name has no /)
RUN = ("shared", "isolated")  # one server for everyone, or one per person in their own folder
KINDS = ("reads", "changes")  # what a tool does, as its server says: Read only leaves the ones that read
CALL_TIMEOUT = 120.0  # seconds a tool may take before its answer is given up
START_TIMEOUT = 30.0  # seconds a server may take to start and answer
_PERSON = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]*$")  # a person's name as a folder's: nothing that leaves it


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
    run: str = "shared"
    tools: dict[str, str] = field(default_factory=dict)  # each tool its kind

    def runs(self) -> tuple[tuple[str, ...], str]:
        """What its server is started with: a change there starts it again."""
        return self.command, self.run


def file() -> Path:
    return hives.config_file().parent / "toolboxes.yaml"


def listed() -> dict[str, Box]:
    try:
        raw = yaml.safe_load(file().read_text()) or {}
    except FileNotFoundError:
        return {}
    except (OSError, yaml.YAMLError) as error:
        raise HiveError(f"{file()} cannot be read: {error}") from None
    return {str(name): Box(str(name), tuple(str(c) for c in spec.get("command") or []), str(spec.get("run") if spec.get("run") in RUN else "isolated"),
                           {str(t): str(k) for t, k in (spec.get("tools") or {}).items() if str(k) in KINDS})
            for name, spec in raw.items() if isinstance(spec, dict) and spec.get("command")}


def _save(boxes: dict[str, Box]) -> None:
    file().parent.mkdir(parents=True, exist_ok=True)
    file().write_text(yaml.safe_dump({box.name: {"command": list(box.command), "run": box.run,
                                                 **({"tools": box.tools} if box.tools else {})} for box in boxes.values()},
                                     sort_keys=False))


def _change(name: str, **changed: Any) -> Box:
    boxes = listed()
    if name not in boxes:
        raise HiveError(f"no toolbox named {name}: hive tools lists them")
    boxes[name] = replace(boxes[name], **changed)
    _save(boxes)
    return boxes[name]


def add(name: str, command: list[str], run: str) -> Box:
    """A toolbox listed, or changed (its tools as they were): shared, or isolated (one per person)."""
    hives.check_name(name)
    if run not in RUN:
        raise HiveError("say how it runs: --shared (one server for everyone) or --isolated (one per person, in their own folder)")
    if not command:
        raise HiveError(f"how is it started? hive tools add {name} -- COMMAND [ARGS…]")
    if name.lower() == "hive":
        raise HiveError("hive: its tools would be named like Hive's own (hive_…): give it another name")
    boxes = listed()
    boxes[name] = Box(name, tuple(command), run, boxes[name].tools if name in boxes else {})
    _save(boxes)
    return boxes[name]


def remove(name: str) -> Box:
    boxes = listed()
    if name not in boxes:
        raise HiveError(f"no toolbox named {name}: hive tools lists them")
    box = boxes.pop(name)
    _save(boxes)
    return box


def learn(name: str, found: list[Tool]) -> Box:
    """The tools its server lists, each as its server says it is (one that does not say changes things). A new tool is
    given to no one: each person's are switched on by name."""
    box = listed()[name]
    now = {**box.tools, **{t.name: "reads" if t.reads else "changes" for t in found}}
    return _change(name, tools=now) if now != box.tools else box


def usable(box: Box, grants: list[tuple[str, frozenset[str] | None]]) -> frozenset[str]:
    """The tools of `box` someone may use, from each grant they have (theirs, their groups'): the tools switched on
    there (None: every one, an admin's), only those that read when it is read only."""
    return frozenset(t for level, picked in grants for t, kind in box.tools.items()
                     if (picked is None or t in picked) and (level != "read" or kind == "reads"))


def narrowed(box: Box, tools: frozenset[str], only: str) -> frozenset[str]:
    """Those an agent may use, limited to `only` (hive.access.store.Agent): read, tools:A,B, or both (read;tools:A)."""
    if only == "off":
        return frozenset()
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


def _why(error: BaseException, last: deque[str]) -> str:
    """Why a server did not start: the last line it wrote on stderr, and the error under the task group's."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    reason = "it did not answer in time" if isinstance(error, TimeoutError) else str(error) or type(error).__name__
    return f"{reason}; it said: {last[-1][:300]}" if last else reason


class _Stderr:
    """What a server writes on stderr: each line logged (toolbox, at debug), the last ones kept for why it stopped."""

    def __init__(self, box: str, person: str) -> None:
        self.box, self.person, self.last = box, person, deque[str](maxlen=20)
        readable, writable = os.pipe()
        self.end = os.fdopen(writable, "w")  # the server's stderr
        self.reader = threading.Thread(target=self._read, args=(readable,), name=f"hive-toolbox-{box}", daemon=True)
        self.reader.start()

    def _read(self, readable: int) -> None:
        with os.fdopen(readable, "rb") as said:
            for raw in said:
                if line := raw.decode(errors="replace").strip():
                    self.last.append(line)
                    log.debug("toolbox", line, box=self.box, person=self.person)

    def close(self) -> None:
        """Ours closed: once the server's is too, all it said is read (a moment at most)."""
        self.end.close()
        self.reader.join(1)


class Bridge:
    """A toolbox's server, as Hive talks to it: started when first needed, started again when it stopped. `folder`:
    where its folders go (shared, or one per person)."""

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
        key = person if self.box.run == "isolated" else ""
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
        session, said = None, _Stderr(self.box.name, key)
        try:
            async with stdio_client(server, errlog=said.end) as (read, write), ClientSession(read, write) as session:
                with anyio.fail_after(START_TIMEOUT):
                    await session.initialize()
                ready.set_result(session)
                log.info("toolbox", "started", box=self.box.name, person=key)
                await stop.wait()
        except BaseException as error:
            await asyncio.to_thread(said.close)
            if not ready.done():
                why = _why(error, said.last)
                log.error("toolbox", "did not start", box=self.box.name, person=key, why=why)
                ready.set_exception(HiveError(f"{self.box.name} did not start: {why}"))
            elif not isinstance(error, asyncio.CancelledError):
                log.error("toolbox", "stopped", box=self.box.name, person=key, why=_why(error, said.last))
                raise
        finally:
            said.end.close()
            if session is not None and self.running.get(key, (None,))[0] is session:
                del self.running[key]

    def stop(self, person: str = "", session: Any = None) -> None:
        """Its server stopped, for `person` (or everyone when shared); `session`: only if it is still that one, not
        one started since by another call."""
        key = person if self.box.run == "isolated" else ""
        found = self.running.get(key)
        if found is not None and (session is None or found[0] is session):
            del self.running[key]
            found[1].set()

    def close(self) -> None:
        for _, stop in self.running.values():
            stop.set()
        self.running.clear()

    async def listed(self, person: str, allowed: frozenset[str]) -> list[Any]:
        """The tools its server lists that `person` may use, each named NAME_TOOL, as they are said at the one address."""
        import mcp_types as types

        session, shown, cursor = await self.session(person), [], None
        while True:
            # only the cursor goes on: the agent's envelope (_meta) is for Hive's connection, not the server's
            found = await session.list_tools(params=types.PaginatedRequestParams(cursor=cursor) if cursor else None)
            shown += [t.model_copy(update={"name": f"{self.box.name}_{t.name}", "description": f"[{self.box.name}] {t.description or ''}".strip()})
                      for t in found.tools if t.name in allowed]
            if not (cursor := found.next_cursor):
                return shown

    async def run(self, person: str, tool: str, arguments: dict[str, Any] | None, allowed: frozenset[str]) -> Any:
        """A call passed on to its server as the agent made it, for `person`. Slow: given up, the others' calls go on;
        its server stopped: started again at the next call."""
        import mcp_types as types
        from mcp.shared.exceptions import MCPError
        from mcp_types.jsonrpc import CONNECTION_CLOSED, REQUEST_TIMEOUT

        def failed(text: str) -> Any:
            return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)

        if tool not in allowed:
            return failed(f"no tool named {self.box.name}_{tool}")
        session = None
        try:
            session = await self.session(person)
            answer = await session.call_tool(tool, arguments, read_timeout_seconds=CALL_TIMEOUT)
        except Exception as error:
            log.error("toolbox", "call failed", box=self.box.name, person=person, tool=tool, why=str(error) or type(error).__name__)
            if isinstance(error, MCPError) and error.error.code == REQUEST_TIMEOUT:
                return failed(f"{self.box.name}_{tool} took longer than {CALL_TIMEOUT:.0f} seconds: given up")
            if not isinstance(error, MCPError) or error.error.code == CONNECTION_CLOSED:
                self.stop(person, session)
            return failed(f"toolbox {self.box.name}: {error or type(error).__name__}")
        return answer
