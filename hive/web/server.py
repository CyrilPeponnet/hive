"""hive serve: one hive in a browser, live, on this machine only.

It serves the page (/), the whole hive as data (/api/graph), each view as HTML (/api/view), a topic's
history (/api/history), what the notes say of a question (/api/ask), one item to change (/api/item), the person's actions (POST /api/act/<verb>),
its Sync (/api/sync: one `hive sync` round now, or every few minutes), the drawing libraries (/static/)
and what happens to the hive as server-sent events (/api/events: a commit, whoever made it; a sync, as it
starts and ends; reset when the history moved in a way that cannot be told). Each of the person's
listed hives (`hive hives`) is served the same way under /h/NAME/, with the same token. With --public URL,
the same process also serves what `hive mcp --public` does, on a second listener of its own (`listeners`).

It can read everything in the hive, so it is guarded:
- it listens on 127.0.0.1 only, unless told otherwise (--host 0.0.0.0: the token still guards it,
  but the traffic is not encrypted);
- it wants the token it prints: once in the address (then in a cookie), or as a Bearer header;
- a request naming another host or sent from another origin is refused; nothing is shared
  across origins; the page runs only its own code, and every text is escaped before it is shown.
"""

import asyncio
import contextlib
import json
import os
import secrets
import socket
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode

from hive import __version__
from hive.access import toolbox
from hive.core import code, git, github, hives, log
from hive.core.store import HiveError, require_hive
from hive.model.verbs import ForceError, RepeatError
from hive.web import page as web
from hive.web import service
from hive.web.sharing import Sharing

INTERVAL = 1.0  # seconds between two looks at the hive
ADOPT = 60.0  # seconds between two looks for a listed hive newly shared through a remote
# The libraries the page draws the whole hive with (hive/static/LICENSES.md), served from here: no other site
STATIC = Path(__file__).parent / "static"
LIBRARIES = ("cytoscape.min.js", "layout-base.js", "cose-base.js", "cytoscape-fcose.js", "cytoscape-layers.min.js",
             "cytoscape-bubblesets.min.js", "cytoscape-dagre.min.js", "markdown-it.min.js")
LATER = ("qrcode.js", "driver.js", "driver.css")  # loaded when needed, not with the page: a QR code, the tour of a demo
OWN = {"page.js": "text/javascript", "markdown.js": "text/javascript", "passkey.js": "text/javascript", "page.css": "text/css", "logo-32.png": "image/png", "logo-64.png": "image/png"}  # the page's own script and style
PING = 15.0  # seconds of quiet before a keep-alive line, so proxies and browsers keep the stream
BACKLOG = 256  # events a page may fall behind by before it is told to start again

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]

#: Sent with every answer (see the module docstring)
HEADERS = [
    (b"content-security-policy", b"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                 b"img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                                 b"frame-ancestors 'none'"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"cache-control", b"no-store"),
]


# ── what happens to the hive ─────────────────────────────────────────────────


class Feed:
    """The commits that touch a hive, as events: a look costs one git rev-parse while nothing happens."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.head = git.head(root)

    def poll(self) -> list[dict[str, Any]]:
        head = git.head(self.root)
        if head == self.head:
            return []
        base, self.head = self.head, head
        if not base or not head or not git.commit_of(base, self.root):
            return [{"type": "reset", "head": head}]
        made = git.commits(base, head, self.root)
        touched = {path.removesuffix(".md") for _, old, new in git.changed(base, self.root)
                   for path in (old, new) if path.endswith(".md")}
        return [{"type": "commit", "head": head, "base": base, "touched": sorted(touched),
                 "commits": [{"commit": sha, "message": message, "by": by} for sha, message, by in made]}] if made else []


class Hub:
    """One feed, every open page: each listener gets every event, in order."""

    def __init__(self, feed: Feed, syncs: bool = True) -> None:
        self.feed, self.syncs = feed, syncs
        self.sharing = Sharing(feed.root)
        self.listeners: set[asyncio.Queue[dict[str, Any]]] = set()
        self.syncing: asyncio.Task[dict[str, Any]] | None = None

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

    async def share(self) -> dict[str, Any]:
        """One sync round, told to every open page as it starts and once it is done."""
        if self.syncing is None or self.syncing.done():
            self.syncing = asyncio.create_task(self._share())
        return await asyncio.shield(self.syncing)

    async def _share(self) -> dict[str, Any]:
        self.publish([{"type": "sync", **self.sharing.state(), "running": True}])
        state = await asyncio.to_thread(self.sharing.run)
        self.publish([{"type": "sync", **state}])
        return state

    async def run(self, interval: float = INTERVAL) -> None:
        """Look at the hive every `interval` seconds while the server runs, and sync it when that is due."""
        while True:
            if self.syncs and (self.syncing is None or self.syncing.done()) and self.sharing.due():
                self.syncing = asyncio.create_task(self._share())
            if not self.syncs and not self.listeners:  # no page is open, and nothing to share: nothing to look for
                await asyncio.sleep(interval)
                continue
            try:
                events = await asyncio.to_thread(self.feed.poll)
            except Exception:  # noqa: BLE001 - one failed look (a git lock, a file mid-write) is not the end
                events = []
            if events:
                self.publish(events)
                if self.syncs:
                    self.sharing.made(self.feed.head)
            await asyncio.sleep(interval)


Hubs = dict[Path, Hub]  # one per hive, by where it is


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

        await self.app(scope, receive, with_headers(send, HEADERS))

    def _is_token(self, value: str) -> bool:
        return secrets.compare_digest(value.encode("utf-8", "replace"), self.token)


def with_headers(send: Send, headers: list[tuple[bytes, bytes]]) -> Send:
    """`send`, adding these headers to the response."""
    async def sending(message: Message) -> None:
        if message["type"] == "http.response.start":
            message["headers"] = [*message.get("headers", []), *headers]
        await send(message)

    return sending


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


def application(root: Path, token: str, port: int, interval: float = INTERVAL, open_to_network: bool = False,
                restart: Callable[[], None] | None = None, outside: str = "", hubs: Hubs | None = None,
                manage: Any = None) -> App:
    """The hive at `root` as a guarded ASGI application, answering at 127.0.0.1:`port` (or any address, if open).

    `restart`, given when it runs as the service, stops it so the service starts it again on Hive's new code.
    `outside`: where the same process serves the hives from outside (--public), for the page to say.
    `manage` (hive.access.manage, with --public): who reaches what from outside, for the token's holder.
    """
    return Guard(site(root, interval, restart, outside, hubs, manage), token, port, open_to_network)


def site(root: Path | None, interval: float = INTERVAL, restart: Callable[[], None] | None = None, outside: str = "",
         hubs: Hubs | None = None, manage: Any = None, prefix: str = "", syncs: bool = False) -> App:
    """The page's routes, unguarded. With no `root`, the listed hives under /h/NAME/ only, as `hive mcp --public`
    serves them to a signed-in person: written as them (scope "hive.person"), read-only unless "hive.write", the
    stream ends once "hive.still" says no, Manage for an admin ("hive.admin"); no server-wide route. `hubs`, shared
    by the two listeners of one `hive serve --public`: one feed per hive, which syncs as `hive serve` does; alone,
    the public side syncs only with `syncs`."""
    from starlette.applications import Starlette
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import Request
    from starlette.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
    from starlette.routing import Route

    alone = syncs and root is None and hubs is None
    syncs = syncs or root is not None or hubs is not None
    hubs = {} if hubs is None else hubs
    watching: list[asyncio.Task[None]] = []

    def pick(request: Request) -> Path:
        """The hive a request is for: the one served, or a listed one under /h/NAME/."""
        name = request.path_params.get("hive")
        if name is None and root is not None:
            return root
        found = hives.path_of(name)
        if found is None:
            raise HiveError(hives.unknown(name))
        return require_hive(found)

    def hub_of(at: Path) -> Hub:
        if at.resolve() not in hubs:
            hubs[at.resolve()] = hub = Hub(Feed(at), syncs=syncs)
            watching.append(asyncio.create_task(hub.run(interval)))
        return hubs[at.resolve()]

    async def adopt() -> None:
        """Every listed hive shared through a remote syncs with no page open; one shared later, within a minute."""
        while True:
            for listed in hives.listed().values():
                with contextlib.suppress(HiveError, git.GitError, OSError):
                    if listed.resolve() not in hubs and await asyncio.to_thread(Sharing(require_hive(listed)).shared):
                        hub_of(listed)
            await asyncio.sleep(ADOPT)

    @contextlib.asynccontextmanager
    async def lifespan(_: Any) -> AsyncIterator[None]:
        if root is not None:
            hub_of(root)
        if root is not None or alone:
            watching.append(asyncio.create_task(adopt()))
        try:
            yield
        finally:
            for task in watching:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    def answer(make: Callable[[], Any]) -> Response:
        try:
            return JSONResponse(make())
        except HiveError as error:
            return JSONResponse({"error": str(error)}, 404)

    def person(request: Request) -> str:
        return str(request.scope.get("hive.person") or web.PERSON)

    def page(request: Request) -> Response:  # the page follows the events from the commit it shows
        try:
            at = pick(request)
        except HiveError as error:
            return Response(str(error), 404, media_type="text/plain")
        name = request.path_params.get("hive")
        said: dict[str, Any] = {"outside": outside} if outside else {}  # where agents reach the hives from outside
        if outside:  # and the toolboxes: those of the person signed in, or every one on this machine
            said["tools"] = request.scope.get("hive.tools", []) if root is None else list(toolbox.listed())
        if root is None:
            said |= {"public": True, "readonly": not request.scope.get("hive.write"), "signed": request.scope.get("hive.signed", ""),
                     "manage": bool(request.scope.get("hive.admin"))}
            if request.scope.get("hive.demo"):
                said["demo"] = request.scope["hive.demo"]
            if request.scope.get("hive.up"):
                said["up"] = request.scope["hive.up"]
        elif manage is not None:
            said["manage"] = True
        if prefix:
            said["root"] = prefix
        shown = web.render(at, {"live": True, "head": git.head(at), "page": code.page_stamp(), "base": f"{prefix}/h/{name}" if name else "", **said},
                           visit=True, person=person(request))
        return HTMLResponse(shown.replace('="/static/', f'="{prefix}/static/') if prefix else shown)

    def view(request: Request) -> Response:
        return answer(lambda: web.view(pick(request), request.query_params.get("at", "")))

    def history(request: Request) -> Response:
        query = request.query_params

        def number(key: str, default: int) -> int:
            return int(query[key]) if query.get(key, "").isdigit() else default

        return answer(lambda: web.history(pick(request), query.get("topic", ""), number("limit", 50), query.get("item", ""),
                                          number("skip", 0), person(request)))

    def graph(request: Request) -> Response:
        def data() -> dict[str, Any]:
            at = pick(request)
            head = git.head(at)  # read first: a commit made meanwhile is in the data, and is told again
            return {**web.graph_data(at, person=person(request)), "head": head}

        return answer(data)

    def change(request: Request) -> Response:
        return answer(lambda: web.change(pick(request), request.query_params.get("commit", "")))

    def one(request: Request) -> Response:
        return answer(lambda: web.item(pick(request), request.query_params.get("id", "")))

    def ask(request: Request) -> Response:
        return answer(lambda: web.ask(pick(request), request.query_params.get("q", ""), request.query_params.get("more") == "1"))

    def first(request: Request) -> Response:
        return answer(lambda: web.first_read(pick(request)))

    def preview(request: Request) -> Response:
        return answer(lambda: web.preview(pick(request), request.query_params.get("q", ""), request.query_params.get("in", "")))

    async def fields(request: Request) -> dict[str, Any] | Response:
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return JSONResponse({"error": "send the action as JSON"}, 415)
        try:
            data = await request.json()
        except ValueError:
            return JSONResponse({"error": "that is not JSON"}, 400)
        if not isinstance(data, dict):
            return JSONResponse({"error": "send the action's fields as an object"}, 400)
        return data

    async def yours(request: Request) -> Response:  # the list of hives is the person's, not one hive's
        data = await fields(request)
        if isinstance(data, Response):
            return data
        try:
            return JSONResponse(await run_in_threadpool(web.change_hives, request.path_params["action"], data))
        except web.CreateError as error:
            return JSONResponse({"error": str(error)[:1].upper() + str(error)[1:] + ".", "again": "create"}, 409)
        except HiveError as error:
            return JSONResponse({"error": str(error)}, 400)

    async def do(request: Request) -> Response:
        data = await fields(request)
        if isinstance(data, Response):
            return data
        try:
            return JSONResponse(await run_in_threadpool(web.act, pick(request), request.path_params["action"], data, person(request)))
        except web.ChangedError as error:
            return JSONResponse({"error": str(error), "diff": error.diff}, 409)
        except git.GitError as error:  # said to the page, not a bare 500 it cannot read; from outside, no paths
            said = "It could not be saved. Ask an admin to check the server's log." if hives.restricted() else str(error)
            log.error("server", "not saved", action=request.path_params["action"], why=str(error))
            return JSONResponse({"error": said}, 500)
        except RepeatError as error:  # the page can send it again, marked new
            return JSONResponse({"error": str(error)[:1].upper() + str(error)[1:] + ".", "same": error.ref,
                                 "id": error.node.address, "again": "new"}, 409)
        except ForceError as error:  # the page can send it again, forced
            return JSONResponse({"error": error.why + ".", "again": "force"}, 409)
        except HiveError as error:
            return JSONResponse({"error": str(error)}, 400)

    async def events(request: Request) -> Response:
        try:
            hub = hub_of(pick(request))
        except HiveError as error:
            return Response(str(error), 404, media_type="text/plain")
        queue = hub.listen()
        still = request.scope.get("hive.still") or (lambda: True)

        async def stream() -> AsyncIterator[bytes]:
            try:
                yield event_bytes({"type": "hello", "head": hub.feed.head, "page": code.page_stamp()})
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), PING)
                    except TimeoutError:
                        event = None
                    if not still():
                        return
                    yield event_bytes(event) if event else b": ping\n\n"
            finally:
                hub.leave(queue)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"x-accel-buffering": "no"})

    async def syncing(request: Request) -> Response:  # from outside, an admin's only
        if root is None and (not request.scope.get("hive.admin") or request.scope.get("hive.demo")):
            return Response("not found", 404, media_type="text/plain")
        try:
            hub = hub_of(pick(request))
        except HiveError as error:
            return JSONResponse({"error": str(error)}, 404)
        if request.method == "GET" and "repos" in request.query_params:  # where a hive not shared yet can go
            try:
                return JSONResponse({"repos": await run_in_threadpool(github.empty)})
            except HiveError as error:
                return JSONResponse({"error": str(error)}, 400)
        if request.method == "GET":
            return JSONResponse(await run_in_threadpool(hub.sharing.state))
        data = await fields(request)
        if isinstance(data, Response):
            return data
        if "remote" in data:
            try:
                state = await run_in_threadpool(hub.sharing.connect, str(data["remote"]))
            except ValueError as error:
                return JSONResponse({"error": str(error)}, 400)
            hub.publish([{"type": "sync", **state}])
            return JSONResponse(state)
        if "every" in data:
            try:
                await run_in_threadpool(hub.sharing.set_every, data["every"] if type(data["every"]) is int else -1)
            except ValueError as error:
                return JSONResponse({"error": str(error)}, 400)
            hub.publish([{"type": "sync", **hub.sharing.state()}])
        return JSONResponse(await hub.share() if data.get("now") else await run_in_threadpool(hub.sharing.state))

    async def access(request: Request) -> Response:  # Manage, for the token's holder: what `hive access` does
        assert manage is not None
        if request.method == "GET":
            return JSONResponse(manage.state(""))
        return await manage.answer(request, "", False)

    def about(_: Request) -> Response:  # which code it runs, and whether the page can restart it
        return JSONResponse({"outdated": code.changed(), "service": restart is not None, "page": code.page_stamp()})

    async def restarting(_: Request) -> Response:
        if restart is None:
            return JSONResponse({"error": "this hive serve is not the service: restart it where it runs"}, 400)
        asyncio.get_running_loop().call_later(0.2, restart)
        return JSONResponse({"restarting": True}, 202)

    def library(request: Request) -> Response:  # only the files the page names, by name
        name = request.path_params["name"]
        if name not in LIBRARIES + LATER and name not in OWN:
            return Response("not found", 404, media_type="text/plain")
        return Response((STATIC / name).read_bytes(), media_type=OWN.get(name, "text/css" if name.endswith(".css") else "text/javascript"))

    hived = [("/", page, ["GET"]), ("/api/graph", graph, ["GET"]), ("/api/view", view, ["GET"]),
             ("/api/history", history, ["GET"]), ("/api/change", change, ["GET"]), ("/api/item", one, ["GET"]), ("/api/ask", ask, ["GET"]), ("/api/context", first, ["GET"]), ("/api/preview", preview, ["GET"]),
             ("/api/act/{action}", do, ["POST"]), ("/api/events", events, ["GET"])]
    routes = [Route(prefix + path, endpoint, methods=methods) for prefix in ("", "/h/{hive}")[root is None:]
              for path, endpoint, methods in hived]
    routes.append(Route("/static/{name}", library))
    if root is not None or syncs:  # a hive's remote: here, and from outside for an admin when hive serve syncs
        routes += [Route(prefix + "/api/sync", syncing, methods=["GET", "POST"]) for prefix in ("", "/h/{hive}")[root is None:]]
    if root is not None:  # what reaches past one hive: the machine's list of hives, the server itself
        routes += [Route("/api/server", about, methods=["GET"]), Route("/api/server/restart", restarting, methods=["POST"]),
                   Route("/api/hives/{action}", yours, methods=["POST"])]
        if manage is not None:
            routes += [Route("/api/access", access), Route("/api/access/{action}", access, methods=["POST"])]
    return Starlette(routes=routes, lifespan=lifespan)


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


def server(root: Path, sock: socket.socket, token: str, interval: float = INTERVAL, service_: bool = False,
           outside: str = "", hubs: Hubs | None = None, manage: Any = None) -> Any:
    """A uvicorn server for the hive at `root` on `sock`; `.run(sockets=[sock])` serves it.

    Run as the service (`service_`), the page can stop it, and the service starts it again.
    """
    try:
        import uvicorn
    except ModuleNotFoundError as error:
        if error.name != "uvicorn":
            raise
        raise HiveError("hive serve needs the web extra: pip install 'hive[web]'") from None
    where, port = sock.getsockname()[:2]
    made: list[Any] = []
    stop = (lambda: setattr(made[0], "should_exit", True)) if service_ else None
    config = uvicorn.Config(
        application(root, token, port, interval, open_to_network=where != "127.0.0.1", restart=stop, outside=outside, hubs=hubs,
                    manage=manage),
        log_level="warning", lifespan="on",
        timeout_graceful_shutdown=2,  # an open event stream must not hold the server up
    )
    made.append(uvicorn.Server(config))
    return made[0]


def network_address() -> str:
    """This machine's address on its network (where its default route leaves), else its name."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # a documentation address: nothing is sent
            return str(probe.getsockname()[0])
        except OSError:
            return socket.gethostname()


def address(sock: socket.socket, topic: str = "") -> str:
    """The address to open: the server, its token, and the topic to open on."""
    where, port = sock.getsockname()[:2]
    return service.url(port, topic, host="127.0.0.1" if where == "127.0.0.1" else network_address())


def listeners(root: Path, port: int = 0, host: str = "127.0.0.1", as_service: bool = False, public: str = "",
              public_port: int = service.PUBLIC_PORT, interval: float = INTERVAL,
              hives_folder: Path | None = None, public_host: str = "127.0.0.1") -> list[tuple[Any, socket.socket]]:
    """The servers `hive serve` runs, each on its own socket: the page on this machine, behind the token; with
    `public`, what `hive mcp --public` serves too, on `public_host`:`public_port`, an app of its own that knows no
    token and no server-wide route. The two share the hives' feeds. `hives_folder`: where an admin makes hives
    from outside."""
    try:
        import starlette  # noqa: F401
    except ModuleNotFoundError as error:
        if error.name != "starlette":
            raise
        raise HiveError("hive serve needs the web extra: pip install 'hive[web]'") from None
    hubs: Hubs = {}
    outside = None
    if public:
        outside = public_side().Public(public, hives_folder=hives_folder)  # checked before anything listens
    sock = listen(port, host)
    made = [(server(root, sock, service.token(), interval, as_service, outside.url if outside else "", hubs,
                    outside.manage if outside else None), sock)]
    if outside is not None:
        try:
            other = listen(public_port, public_host)
        except HiveError:
            sock.close()
            raise HiveError(f"cannot listen on {public_host}:{public_port} for --public: is hive mcp --public running? "
                            "Stop it, or give another --public-port") from None
        made.append((public_side().server(outside, hubs), other))
    return made


def public_side() -> Any:
    """hive.access.public, or how to install it."""
    try:
        from hive.access import public
    except ModuleNotFoundError as error:
        raise HiveError(f"--public needs the extra: pip install 'hive[public]' ({error.name} is missing)") from None
    return public


def run(servers: list[tuple[Any, socket.socket]]) -> None:
    """Each server on its socket, in one event loop, until interrupted; once one stops, they all do."""
    async def together() -> None:
        running = [asyncio.create_task(one.serve(sockets=[sock])) for one, sock in servers]
        await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
        for one, _ in servers:
            one.should_exit = True
        await asyncio.gather(*running)

    log.setup()
    log.info("server", "started", version=__version__, on=",".join("{}:{}".format(*sock.getsockname()[:2]) for _, sock in servers))
    asyncio.run(together())


def serve(root: Path, port: int = 0, topic: str = "", on_ready: Callable[[str], None] | None = None,
          interval: float = INTERVAL, host: str = "127.0.0.1", as_service: bool = False, public: str = "",
          public_port: int = service.PUBLIC_PORT, hives_folder: Path | None = None, public_host: str = "127.0.0.1") -> None:
    """Serve the hive at `root` until interrupted; `on_ready` gets the address to open.

    It wants the token kept for every `hive serve` (`service.token`), and says it runs while it does.
    """
    os.environ.setdefault("GIT_TERMINAL_PROMPT", "0")  # no one is there to type a password: git fails instead
    servers = listeners(root, port, host, as_service, public, public_port, interval, hives_folder, public_host)
    socks = [sock for _, sock in servers]
    told = service.announce(socks[0].getsockname()[1], root, as_service,
                            socks[1].getsockname()[1] if len(socks) > 1 else None)
    if on_ready is not None:
        on_ready(address(socks[0], topic))
    try:
        run(servers)
    finally:
        told.unlink(missing_ok=True)
        for sock in socks:
            sock.close()
