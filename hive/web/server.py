"""`hive serve`: one hive in a browser, live, on this machine only.

One local server for one hive (the one `HIVE_HOME` picks). It serves the page (`/`), the
libraries it draws the whole hive with (`/static/`: Cytoscape.js and its layouts and bubble sets,
from hive/static/), the graph as data (`/api/graph`), and what happens to the hive as server-sent
events (`/api/events`):

- `commit`: each commit that touches the hive, whoever made it (the CLI, an agent through
  MCP, another session, a pull), with who made it, what changed (`hive.changes`) and every
  item it touched, links included. Commits elsewhere in a larger repository are not events.
- `attention`: each item shown or read, from the usage log: what an agent is looking at now.
- `hello` when a page connects, with the commit it starts from; `reset` when the history
  moved in a way that cannot be told as changes (fetch the graph again).

The live graph and the editor are built on these (the hive-web plan). The feed is the
hive's own history, not a second log: every writer is covered and nothing can fall out of step.

The page acts too (`POST /api/do/<action>`): note, to-do, save a link, done, edit, move, link,
relies on (use) and confirm, each through the function its CLI command calls, and each the
person's: they hold the token, at their machine. An item opened to be changed comes with its
version (`/api/item`); a change sent against a version that is no longer the item's is refused
with what changed since, so a page never writes over what an agent wrote meanwhile.

It can read everything in the hive, and the editor will write, so it is guarded as if it wrote:

- it listens on 127.0.0.1 only, unless told otherwise (`--host 0.0.0.0` opens it to the
  network: the token still guards it, but the traffic is not encrypted);
- it wants the token it prints when it starts: once in the address (it then moves to a
  cookie, out of the address bar and the history), or as `Authorization: Bearer <token>`;
- a write signed in by the cookie must come from the page (an Origin of its own) and be JSON,
  which no form on another site can send;
- a request naming another host (DNS rebinding) or sent from another origin is refused, and
  nothing is shared across origins (no CORS; `Cross-Origin-Resource-Policy: same-origin`);
- the page may run only its own inline code and talk only to this server (CSP). It puts
  every text on screen as text, never as HTML: notes hold what agents and other hives wrote.
"""

import asyncio
import contextlib
import json
import secrets
import socket
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode

from hive.core import git
from hive.core.store import HiveError, handles, iter_nodes, must_load, node_path
from hive.model import actions, notebook
from hive.tracking import changes, deps, remote
from hive.tracking import evidence as evidence_files
from hive.views import usage
from hive.web import page as web

INTERVAL = 1.0  # seconds between two looks at the hive
# The libraries the page draws the whole hive with (hive/static/LICENSES.md), served from here: no other site
STATIC = Path(__file__).parent / "static"
LIBRARIES = ("cytoscape.min.js", "layout-base.js", "cose-base.js", "cytoscape-fcose.js", "cytoscape-layers.min.js",
             "cytoscape-bubblesets.min.js", "cytoscape-dagre.min.js")
PING = 15.0  # seconds of quiet before a keep-alive line, so proxies and browsers keep the stream
BACKLOG = 256  # events a page may fall behind by before it is told to start again

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]

#: Sent with every answer (see the module docstring)
HEADERS = [
    (b"content-security-policy", b"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                                 b"img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                                 b"frame-ancestors 'none'"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"cache-control", b"no-store"),
]


# ── what happens to the hive ─────────────────────────────────────────────────


class Feed:
    """What happens to a hive, as events: the commits that touch it and what is read in it.

    `poll` looks once and says what happened since the last look. It reads git and the usage
    log, nothing else, so a look costs one `git rev-parse` and one `stat` while nothing happens.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.head = git.head(root)
        self.log = usage.log_file(root)
        self.offset = self.log.stat().st_size if self.log.is_file() else 0

    def poll(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        head = git.head(self.root)
        if head != self.head:
            events += self._commits(self.head, head)
            self.head = head
        return events + self._reads()

    def _commits(self, base: str, head: str) -> list[dict[str, Any]]:
        if not base or not head or not git.commit_of(base, self.root):
            return [{"type": "reset", "head": head}]  # no history to tell it from: start again
        made = git.commits(base, head, self.root)
        if not made:
            return []  # a commit elsewhere in a larger repository
        touched: set[str] = set()
        for _, old, new in git.changed(base, self.root):
            touched |= {path.removesuffix(".md") for path in (old, new) if path.endswith(".md")}
        try:
            found = changes.changes_from(self.root, base).found
        except HiveError:
            found = []
        return [{
            "type": "commit",
            "head": head,
            "base": base,
            "commits": [{"commit": sha, "message": message, "by": by} for sha, message, by in made],
            "changes": [
                {"kind": c.kind, "address": c.address, "title": c.title, "also": c.also} for c in found
            ],
            "touched": sorted(path for path in touched if not path.startswith("_files/")),
        }]

    def _reads(self) -> list[dict[str, Any]]:
        if not self.log.is_file():
            return []
        size = self.log.stat().st_size
        if size < self.offset:
            self.offset = 0  # the log was cleared or replaced
        if size == self.offset:
            return []
        with self.log.open("rb") as log:
            log.seek(self.offset)
            chunk = log.read(size - self.offset)
        end = chunk.rfind(b"\n") + 1  # a line still being written waits for the next look
        self.offset += end
        events: list[dict[str, Any]] = []
        by_handle: dict[str, str] | None = None
        for line in chunk[:end].splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if by_handle is None:
                by_handle = {handle: address for address, handle in handles(iter_nodes(self.root)).items()}
            items = [by_handle[h] for h in entry.get("items", []) if h in by_handle]
            if items:
                events.append({"type": "attention", "how": entry.get("how"), "via": entry.get("via"),
                               "at": entry.get("at"), "items": items})
        return events


class Hub:
    """One feed, every open page: each listener gets every event, in order."""

    def __init__(self, feed: Feed) -> None:
        self.feed = feed
        self.listeners: set[asyncio.Queue[dict[str, Any]]] = set()

    def listen(self) -> "asyncio.Queue[dict[str, Any]]":
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=BACKLOG)
        self.listeners.add(queue)
        return queue

    def leave(self, queue: "asyncio.Queue[dict[str, Any]]") -> None:
        self.listeners.discard(queue)

    def publish(self, events: list[dict[str, Any]]) -> None:
        for queue in list(self.listeners):
            for event in events:
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:  # a page that fell this far behind starts again
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait({"type": "reset", "head": self.feed.head})
                    break

    async def run(self, interval: float = INTERVAL) -> None:
        """Look at the hive every `interval` seconds while the server runs."""
        while True:
            try:
                events = await asyncio.to_thread(self.feed.poll)
            except Exception:  # noqa: BLE001 - one failed look (a git lock, a file mid-write) is not the end
                events = []
            if events:
                self.publish(events)
            await asyncio.sleep(interval)


def event_bytes(event: dict[str, Any]) -> bytes:
    """One server-sent event; a commit carries its hash as the event's id."""
    lines = [f"event: {event['type']}"]
    if event["type"] == "commit":
        lines.append(f"id: {event['head']}")
    lines.append("data: " + json.dumps(event, ensure_ascii=False))
    return ("\n".join(lines) + "\n\n").encode()


# ── the guard ────────────────────────────────────────────────────────────────


class Guard:
    """What a request must be before the hive answers it (see the module docstring)."""

    def __init__(self, app: App, token: str, port: int, open_to_network: bool = False) -> None:
        self.app, self.token = app, token.encode()
        # On this machine only, a request must name it; open to the network, it may be reached by any
        # of its names, and the token, and a page from no other origin, are what guard it
        self.hosts = None if open_to_network else {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{host}" for host in self.hosts or ()}
        self.cookie = f"hive_token_{port}"  # one per port: two hives served at once keep their own

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            return  # nothing else is served
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        host = headers.get("host", "")
        if self.hosts is not None and host not in self.hosts:
            await _answer(send, 403, "This server answers only at the address hive serve printed.")
            return
        origin = headers.get("origin")
        if origin is not None and origin not in (self.origins if self.hosts is not None else {f"http://{host}"}):
            await _answer(send, 403, "Requests from other sites are refused.")
            return
        query = parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
        given = next((value for key, value in query if key == "token"), "")
        if given:
            if not self._is_token(given):
                await _answer(send, 401, "That is not this hive's token: open the address hive serve printed.")
                return
            # Once in the address, then in a cookie: out of the address bar, the history and any link
            rest = urlencode([(key, value) for key, value in query if key != "token"])
            await _answer(send, 303, "", [
                (b"location", (scope["path"] + (f"?{rest}" if rest else "")).encode()),
                (b"set-cookie", f"{self.cookie}={given}; HttpOnly; SameSite=Strict; Path=/".encode()),
            ])
            return
        bearer = headers.get("authorization", "")
        held = [_cookies(headers.get("cookie", "")).get(self.cookie, ""),
                bearer[7:].strip() if bearer.lower().startswith("bearer ") else ""]
        if not any(self._is_token(value) for value in held if value):
            await _answer(send, 401, "This hive needs its token: open the address hive serve printed.")
            return
        # A write signed in by the cookie comes from the page, or not at all: a browser always says
        # where a write comes from, and another site's page would be refused above
        writes = scope.get("method", "GET") not in ("GET", "HEAD")
        if writes and not (held[1] and self._is_token(held[1])) and origin is None:
            await _answer(send, 403, "A change needs to come from the page.")
            return

        async def guarded(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *HEADERS]
            await send(message)

        await self.app(scope, receive, guarded)

    def _is_token(self, value: str) -> bool:
        return secrets.compare_digest(value.encode("utf-8", "replace"), self.token)


def _cookies(header: str) -> dict[str, str]:
    pairs = (part.strip().partition("=") for part in header.split(";"))
    return {name: value for name, _, value in pairs if name}


async def _answer(send: Send, status: int, text: str, extra: list[tuple[bytes, bytes]] | None = None) -> None:
    body = (text + "\n").encode() if text else b""
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode()),
        *HEADERS, *(extra or []),
    ]})
    await send({"type": "http.response.body", "body": body})


# ── what the page does ───────────────────────────────────────────────────────

PERSON = "operator"  # every write from the page is the person's (see the module docstring)
RELATIONS = ("related", "part-of", "uses", "caused-by", "evidence", "supersedes", "contradicts", "depends-on")


class ChangedError(HiveError):
    """The item changed since the page loaded it: what changed, as a diff."""

    def __init__(self, title: str, diff: str) -> None:
        super().__init__(f"{title} changed since you opened it: read what changed, then try again")
        self.diff = diff


def version_of(root: Path, address: str) -> str:
    """An item's version: the git blob id of its file as it is now."""
    path = node_path(root, address)
    return evidence_files.blob_id(path.read_bytes()) if path.is_file() else ""


def _body(text: str) -> list[str]:
    """A file's text without its frontmatter, as lines."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        text = text[end + 5:] if end >= 0 else text
    return text.strip().splitlines()


def _unchanged_since(root: Path, ref: str, version: str) -> None:
    """Refuse a change sent against a version that is no longer the item's, with what changed since."""
    if not version:
        return
    node = must_load(root, ref)
    if version_of(root, node.address) == version:
        return
    import difflib

    then = git._run("cat-file", "-p", version, cwd=root, check=False).stdout
    now = node_path(root, node.address).read_text() if node_path(root, node.address).is_file() else ""
    diff = "\n".join(difflib.unified_diff(_body(then), _body(now), "as you opened it", "now", lineterm="")) if then else ""
    raise ChangedError(node.title, diff)


def item(root: Path, ref: str) -> dict[str, Any]:
    """One item, as the page needs it to change it: its text, its source and its version."""
    node = must_load(root, ref)
    meta = node.metadata
    return {"id": node.address, "title": node.title, "description": node.description, "content": node.content.strip(),
            "evidence": str(meta.get("evidence") or ""), "status": str(meta.get("status") or ""),
            "section": notebook.section(node), "version": version_of(root, node.address)}


def act(root: Path, action: str, data: dict[str, Any]) -> dict[str, Any]:
    """One action from the page, through the function its CLI command calls, as the person.

    Returns what came of it: `done` in words, and `id`, the item it made or changed.
    """
    def text(key: str) -> str:
        return str(data.get(key) or "").strip()

    def many(key: str) -> list[str]:
        value = data.get(key) or []
        return [str(x).strip() for x in (value if isinstance(value, list) else [value]) if str(x).strip()]

    about, under = many("about") or None, many("under") or None
    if action == "note":
        node = notebook.note(root, text("text"), about, title=text("title"), trigger=PERSON, evidence=text("evidence"),
                             under=under, depends_on=many("relies_on") or None, new=bool(data.get("new")))
        return {"done": "noted", "id": node.address}
    if action == "todo":
        node, created = notebook.todo(root, text("text"), about, PERSON, under, bool(data.get("new")),
                                      depends_on=many("relies_on") or None)
        return {"done": "added" if created else "already on the list", "id": node.address}
    if action == "save":
        node, created = notebook.save_link(root, text("url"), about, text("note"), text("title"), PERSON, under)
        return {"done": "saved" if created else "already saved", "id": node.address}
    ref = text("item")
    if not ref:
        raise HiveError("which item? none was given")
    _unchanged_since(root, ref, text("version"))
    address = must_load(root, ref).address
    if action == "done":
        return {"done": "closed", "id": notebook.done(root, address, text("result"), PERSON).address}
    if action == "edit":
        said = actions.edit(root, address, title=data.get("title"), content=data.get("content"),
                            evidence=text("evidence"), trigger=PERSON)
        return {"done": "unchanged" if said.endswith("nothing changed") else "changed", "id": address}
    if action == "move":
        node, _ = notebook.move(root, address, about, under, PERSON, top=bool(data.get("top")), branch=bool(data.get("branch")))
        return {"done": "moved", "id": node.address}
    if action == "link":
        rel = text("rel") or "related"
        if rel not in RELATIONS:
            raise HiveError(f"no link of the type {rel!r}; the types: {', '.join(RELATIONS)}")
        actions.link(root, address, text("target"), rel, PERSON)
        return {"done": "linked", "id": address}
    if action == "use":   # the item relies on the target, as it is now
        target = text("target")
        target = target if remote.is_external(target) else must_load(root, target).address
        created = deps.depend(root, address, target, PERSON)
        return {"done": "recorded" if created else "already recorded", "id": address}
    if action == "confirm":
        actions.confirm(root, address, None, PERSON, text("evidence"))
        return {"done": "reviewed", "id": address}
    raise HiveError(f"no action {action!r}: note, todo, save, done, edit, move, link, use, confirm")


# ── the application ──────────────────────────────────────────────────────────


def application(root: Path, token: str, port: int, interval: float = INTERVAL, open_to_network: bool = False) -> App:
    """The hive at `root` as a guarded ASGI application, answering at 127.0.0.1:`port` (or any address, if open)."""
    from starlette.applications import Starlette
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import Request
    from starlette.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
    from starlette.routing import Route

    hub = Hub(Feed(root))

    @contextlib.asynccontextmanager
    async def lifespan(_: Any) -> AsyncIterator[None]:
        watching = asyncio.create_task(hub.run(interval))
        try:
            yield
        finally:
            watching.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watching

    def page(request: Request) -> Response:  # the page follows the events from the commit it shows
        head = git.head(root)
        return HTMLResponse(web.render(root, request.query_params.get("about", ""), {"live": True, "head": head}))

    def graph(_: Request) -> Response:
        head = git.head(root)  # read first: a commit made meanwhile is in the data, and is told again
        return JSONResponse({**web.graph_data(root), "head": head})

    async def events(_: Request) -> Response:
        queue = hub.listen()

        async def stream() -> AsyncIterator[bytes]:
            try:
                yield event_bytes({"type": "hello", "head": hub.feed.head})
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), PING)
                    except TimeoutError:
                        yield b": ping\n\n"
                        continue
                    yield event_bytes(event)
            finally:
                hub.leave(queue)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"x-accel-buffering": "no"})

    def one(request: Request) -> Response:
        try:
            return JSONResponse(item(root, request.query_params.get("id", "")))
        except HiveError as error:
            return JSONResponse({"error": str(error)}, 404)

    async def do(request: Request) -> Response:
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return JSONResponse({"error": "send the action as JSON"}, 415)
        try:
            data = await request.json()
        except ValueError:
            return JSONResponse({"error": "that is not JSON"}, 400)
        if not isinstance(data, dict):
            return JSONResponse({"error": "send the action's fields as an object"}, 400)
        try:
            return JSONResponse(await run_in_threadpool(act, root, request.path_params["action"], data))
        except ChangedError as error:
            return JSONResponse({"error": str(error), "diff": error.diff}, 409)
        except notebook.AlreadySaidError as error:   # the page can send it again, marked new
            return JSONResponse({"error": error.advice("Add it anyway", "edit that one"), "same": error.ref, "again": "new"}, 409)
        except HiveError as error:
            return JSONResponse({"error": str(error)}, 400)

    def library(request: Request) -> Response:  # only the files the page names, by name
        name = request.path_params["name"]
        if name not in LIBRARIES:
            return Response("not found", 404, media_type="text/plain")
        return Response((STATIC / name).read_bytes(), media_type="text/javascript")

    routes = [Route("/", page), Route("/api/graph", graph), Route("/api/events", events), Route("/api/item", one),
              Route("/api/do/{action}", do, methods=["POST"]), Route("/static/{name}", library)]
    return Guard(Starlette(routes=routes, lifespan=lifespan), token, port, open_to_network)


def listen(port: int = 0, host: str = "127.0.0.1") -> socket.socket:
    """A socket on `host` (127.0.0.1: this machine only), listening; port 0 takes a free one."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError as error:
        sock.close()
        raise HiveError(f"cannot listen on {host}:{port}: {error.strerror or error}; give another --port") from None
    sock.listen(64)
    return sock


def server(root: Path, sock: socket.socket, token: str, interval: float = INTERVAL) -> Any:
    """A uvicorn server for the hive at `root` on `sock`; `.run(sockets=[sock])` serves it."""
    try:
        import uvicorn
    except ModuleNotFoundError as error:
        if error.name != "uvicorn":
            raise
        raise HiveError("hive serve needs the web extra: pip install 'hive[web]'") from None
    where, port = sock.getsockname()[:2]
    config = uvicorn.Config(
        application(root, token, port, interval, open_to_network=where != "127.0.0.1"),
        log_level="warning", lifespan="on",
        timeout_graceful_shutdown=2,  # an open event stream must not hold the server up
    )
    return uvicorn.Server(config)


def network_address() -> str:
    """This machine's address on its network (where its default route leaves), else its name."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # a documentation address: nothing is sent
            return str(probe.getsockname()[0])
        except OSError:
            return socket.gethostname()


def address(sock: socket.socket, token: str, about: str = "") -> str:
    """The address to open: the server, its token and the subject to open on."""
    where, port = sock.getsockname()[:2]
    query = urlencode([("token", token), *([("about", about)] if about else [])])
    return f"http://{'127.0.0.1' if where == '127.0.0.1' else network_address()}:{port}/?{query}"


def serve(root: Path, port: int = 0, about: str = "", on_ready: Callable[[str], None] | None = None,
          interval: float = INTERVAL, host: str = "127.0.0.1") -> None:
    """Serve the hive at `root` until interrupted; `on_ready` gets the address to open."""
    try:
        import starlette  # noqa: F401
    except ModuleNotFoundError as error:
        if error.name != "starlette":
            raise
        raise HiveError("hive serve needs the web extra: pip install 'hive[web]'") from None
    sock = listen(port, host)
    token = secrets.token_urlsafe(24)
    running = server(root, sock, token, interval)
    if on_ready is not None:
        on_ready(address(sock, token, about))
    try:
        running.run(sockets=[sock])
    finally:
        sock.close()
