"""hive serve --public (or hive mcp --public alone): every listed hive at URL/h/NAME/mcp, for agents a person
allowed, signed in by passkey.

Served behind a proxy that holds the certificate (Traefik): it answers only at the public host. The
library serves OAuth's routes; Hive serves the pages (invite, sign in, Allow) and checks each
call against the person and their grants, live. Signed in, a person opens a hive's page at URL/h/NAME/,
as `hive serve` shows it: read-only on a read grant, written as them on a write grant; URL/ opens the one
they opened last. An admin manages who reaches what in the page's Manage view (/api/access,
hive/access/manage.py). The list of hives is read again at each request: a hive listed since it started is
served at once, and one listed again elsewhere is served from there.
"""

import asyncio
import contextlib
import html
import json
import re
import secrets
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from mcp.server.auth.routes import build_resource_metadata_url, create_auth_routes
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route

from hive.access import tokens, toolbox
from hive.access.demo import CALLS, HIVES, ROOM, BusyError, Demo
from hive.access.manage import FRESH, NOT_FOUND, Manage
from hive.access.oauth import Provider
from hive.access.passkeys import Passkeys
from hive.access.store import Access, Person
from hive.core import hives
from hive.core.store import HiveError, is_hive, require_hive, within
from hive.mcp.server import Who, http_app, http_server
from hive.web import server as web
from hive.web.server import with_headers

SESSION_TTL = 12 * tokens.HOUR
DEMO_TTL = 30 * tokens.DAY  # nothing to sign in with again: as long as the demo may last
BODY_MOST = 1024 * 1024  # a request's body from outside, at most
STATIC = Path(__file__).with_name("static")
HEADERS = [(b"content-security-policy", b"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"),
           (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"same-origin"), (b"cache-control", b"no-store")]
AFTER_SIGN_IN = re.compile(r"^/(?:allow\?p=[\w.-]+|h/[A-Za-z][\w-]+/)?$")
PAGE = re.compile(r"^/h/([^/]+)(/.*)?$")  # a hive's page and its routes; /h/NAME/mcp is the agents'
KEY = ('<svg class="key" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" '
       'stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="15" r="4"/><path d="m10.8 12.2 8.7-8.7M17 6l3 3M14.5 8.5l2 2"/></svg>')
LOGO = ('<svg class="logo" viewBox="0 0 512 512" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="24" '
        'stroke-linejoin="round" stroke-linecap="round"><path d="M357.4 116 458 44M128.8 248 55 204M248 356v106"/>'
        '<circle cx="458" cy="44" r="24" fill="currentColor" stroke="none"/><circle cx="55" cy="204" r="24" fill="currentColor" '
        'stroke="none"/><circle cx="248" cy="462" r="24" fill="currentColor" stroke="none"/><polygon points="357.4,204.0 '
        '433.6,248.0 433.6,336.0 357.4,380.0 281.2,336.0 281.2,248.0" fill="#E0A030"/><polygon points="281.2,72.0 357.4,116.0 '
        '357.4,204.0 281.2,248.0 205.0,204.0 205.0,116.0"/><polygon points="205.0,204.0 281.2,248.0 281.2,336.0 205.0,380.0 '
        '128.8,336.0 128.8,248.0"/><path d="M322 296l25 24 46-46" stroke="#fff" stroke-width="22"/></svg>')
BACK = '<p class="back"><a href="/">Back to your hives</a></p>'


class Public:
    def __init__(self, url: str, access: Access | None = None, hives_folder: Path | None = None, demo: bool = False) -> None:
        self.url = url.rstrip("/")
        parts = urlsplit(self.url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.path:
            raise HiveError(f"{url}: give where it is served, like https://hive.example.com")
        if parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1"):
            raise HiveError("an address in http:// works on this machine only: give https://, the proxy holds the certificate")
        self.host, self.secure = parts.netloc, parts.scheme == "https"
        self.cookie = "__Host-hive" if self.secure else "hive"
        self.last = self.cookie + "-last"  # the hive the person last opened, for Open Hive
        self.access = access or Access()
        self.access.setting("url", self.url)
        if not demo and not self.access.has_admin():
            raise HiveError("no admin yet: hive access invite NAME --admin --url URL, then open the link once it runs")
        self.provider = Provider(self.access, self.url)
        self.passkeys = Passkeys(self.access, self.url)
        for path in hives.listed().values():
            require_hive(path)
        self.hives_folder = None  # where hives made from the page go (--hives-folder); none: no hive is made there
        if hives_folder is not None:
            self.hives_folder = hives_folder.expanduser().absolute()
            if self.hives_folder.exists() and not self.hives_folder.is_dir():
                raise HiveError(f"--hives-folder {self.hives_folder} is not a folder")
            self.hives_folder.mkdir(parents=True, exist_ok=True)
        self.tools_of: dict[str, tuple[Path, Any, asyncio.Event]] = {}  # each hive's tools: where, the app, what stops it
        self.boxes: dict[str, tuple[toolbox.Box, toolbox.Bridge, Any, asyncio.Event]] = {}  # each toolbox's: as listed, its bridge, the app
        self.opening = asyncio.Lock()
        self.running: set[asyncio.Task[None]] = set()
        self.manage = Manage(self)
        if demo and self.hives_folder is None:
            raise HiveError("--demo needs --hives-folder DIR: where the hives people make go")
        self.demo = Demo(self, self.hives_folder) if demo and self.hives_folder else None

    def reachable(self) -> set[str]:
        """What a token may be for: each hive served, and each toolbox as tools/NAME (none in a demo)."""
        return set(self.served) | (set() if self.demo is not None else {toolbox.target(name) for name in toolbox.listed()})

    def usable(self, person: str) -> list[str]:
        """The toolboxes `person` may use some tool of, for the menu of their hives."""
        return [name for name, box in toolbox.listed().items()
                if toolbox.usable(box, self.access.tools(person, toolbox.target(name)))] if self.demo is None else []

    @property
    def served(self) -> dict[str, Path]:
        """Every listed hive, read again each time: one listed since the server started is served at once."""
        if self.demo is not None:  # made here, every one
            return hives.listed()
        return {name: path for name, path in hives.listed().items() if is_hive(path)}

    # ── who is asking ─────────────────────────────────────────────────────────

    def signed(self, request: Request) -> tuple[dict[str, Any], Person] | None:
        """The session's claims and its person, signed in and still the one it was signed for."""
        found = self.access.signed(request.cookies.get(self.cookie, ""), "session")
        return None if found is None or self.access.signed_out(str(found[0].get("s", ""))) else found

    def signed_in(self, request: Request) -> Person | None:
        found = self.signed(request)
        return found[1] if found else None

    def who(self, token: str, hive: str) -> Who | None:
        """The person an agent's token is for, live: still there, still connected, still allowed here."""
        found = self.access.signed(token, "access")
        agent = self.access.agent(found[0]["a"]) if found is not None else None
        if found is None or agent is None or found[0]["h"] != hive or hive not in self.reachable():
            return None
        name = found[1].name
        level = agent.level(self.access.level(name, hive))  # never more than its person
        if self.demo is not None:
            self.demo.saw(name)
        box = toolbox.listed().get(toolbox.name_of(hive)) if toolbox.name_of(hive) else None
        tools = toolbox.narrowed(box, toolbox.usable(box, self.access.tools(name, hive)), agent.only) if box else None
        return Who(name, level, frozenset(self.access.visible(name, list(self.served))), ROOM if self.demo else None, tools) if level else None

    def same_origin(self, request: Request) -> bool:
        return request.headers.get("origin") == self.url and request.headers.get("sec-fetch-site", "same-origin") == "same-origin"

    def session(self, response: Response, person: Person, passkey_at: int | None = None) -> Response:
        """Signed in as `person`; the session says when a passkey was last used (now, unless told)."""
        at = int(time.time()) if passkey_at is None else passkey_at
        ttl = DEMO_TTL if self.demo is not None else SESSION_TTL
        value = tokens.sign(self.access.secret, "session", ttl, p=person.name, g=person.gen, t=at,
                            s=secrets.token_hex(8))
        response.set_cookie(self.cookie, value, max_age=ttl, httponly=True, secure=self.secure, samesite="lax", path="/")
        return response

    # ── the agents' side ──────────────────────────────────────────────────────

    async def guard(self, scope: Any, receive: Any, send: Any) -> None:
        """URL/h/NAME/…: the hive's tools for an agent allowed there; anything else, a hive not there or not
        theirs, answers alike."""
        hive = scope["path_params"]["name"]
        given = dict(scope.get("headers") or []).get(b"authorization", b"").decode("latin-1")
        who = self.who(given[7:].strip(), hive) if given.lower().startswith("bearer ") else None
        tools = await self.tools(hive) if who is not None else None
        if tools is None:
            await self.unauthorized(hive)(scope, receive, send)
            return
        await tools({**scope, "hive.who": who}, receive, send)

    async def tools(self, hive: str) -> Any:
        """The hive's tools, made and started the first time an agent reaches it, one at a time (a lock); stopped
        once the hive is no longer listed there, and made again for where it is listed now. None: not listed."""
        async with self.opening:
            root, made = self.served.get(hive), self.tools_of.get(hive)
            if made is not None and made[0] != root:
                made[2].set()
                del self.tools_of[hive]
                made = None
            if root is None:
                return None
            if made is None:
                app, stop = http_app(root), asyncio.Event()
                started: asyncio.Future[None] = asyncio.get_running_loop().create_future()
                task = asyncio.create_task(self._run(app, started, stop))
                self.running.add(task)
                task.add_done_callback(self.running.discard)
                await started
                made = self.tools_of[hive] = (root, app, stop)
        return made[1]

    async def toolbox_guard(self, scope: Any, receive: Any, send: Any) -> None:
        """URL/tools/NAME/…: the toolbox's tools for an agent allowed there; anything else answers alike."""
        name = scope["path_params"]["name"]
        given = dict(scope.get("headers") or []).get(b"authorization", b"").decode("latin-1")
        who = self.who(given[7:].strip(), toolbox.target(name)) if given.lower().startswith("bearer ") else None
        app = await self.toolbox_app(name) if who is not None else None
        if app is None:
            await self.unauthorized(toolbox.target(name))(scope, receive, send)
            return
        await app({**scope, "hive.who": who}, receive, send)

    async def toolbox_tools(self, name: str, person: str = "") -> tuple[toolbox.Box, list[toolbox.Tool]]:
        """A listed toolbox, its new tools learnt, and every tool its server lists: it is started if it is not running."""
        if await self.toolbox_app(name) is None:
            raise HiveError(f"no toolbox named {name}")
        found = await self.boxes[name][1].names(person)
        return toolbox.learn(name, found), found

    async def toolbox_app(self, name: str) -> Any:
        """A toolbox's app, made the first time an agent reaches it; made again when it is listed otherwise."""
        async with self.opening:
            box, made = toolbox.listed().get(name), self.boxes.get(name)
            if made is not None and (box is None or made[0].runs() != box.runs()):  # its tools marked otherwise: it goes on
                made[1].close()
                made[3].set()
                del self.boxes[name]
                made = None
            if box is None or self.demo is not None:
                return None
            if made is None:
                bridge = toolbox.Bridge(box, self.access.folder / "toolboxes")
                app, stop = bridge.app(), asyncio.Event()
                started: asyncio.Future[None] = asyncio.get_running_loop().create_future()
                task = asyncio.create_task(self._run(app, started, stop))
                self.running.add(task)
                task.add_done_callback(self.running.discard)
                await started
                made = self.boxes[name] = (box, bridge, app, stop)
        return made[2]

    async def _run(self, app: Any, started: "asyncio.Future[None]", stop: asyncio.Event) -> None:
        """One hive's tools, from when an agent first reaches it until it moves, leaves the list, or the server stops."""
        try:
            async with app.router.lifespan_context(app):
                started.set_result(None)
                await stop.wait()
        except BaseException as error:
            if not started.done():
                started.set_exception(error)
            raise

    def unauthorized(self, hive: str) -> Response:
        metadata = build_resource_metadata_url(AnyHttpUrl(self.provider.resource(hive if toolbox.name_of(hive) else quote(hive, safe=""))))
        return JSONResponse({"error": "invalid_token", "error_description": "sign in to reach this hive"}, 401, headers={
            "www-authenticate": f'Bearer error="invalid_token", resource_metadata="{metadata}"'})

    async def resource(self, request: Request) -> Response:
        hive = request.path_params["name"]
        if request.url.path.startswith("/.well-known/oauth-protected-resource/tools/"):
            hive = toolbox.target(hive)
        named = f"Hive toolbox: {toolbox.name_of(hive)}" if toolbox.name_of(hive) else f"Hive: {hive}"
        return JSONResponse({"resource": self.provider.resource(hive), "authorization_servers": [self.url + "/"],
                             "bearer_methods_supported": ["header"], "resource_name": named},
                            headers={"access-control-allow-origin": "*"})

    # ── the person's side ─────────────────────────────────────────────────────

    async def home(self, request: Request) -> Response:
        """Signed in: the hive they opened last (Open Hive), else the first they may see."""
        person = self.signed_in(request)
        if person is None:
            return await self.sign_in_page(request)
        visible = self.access.visible(person.name, list(self.served))
        if not visible:
            return page("Hive", "<p>No hive is shared with you yet: ask an admin.</p>", person=person)
        last = request.cookies.get(self.last, "")
        return RedirectResponse(f"/h/{quote(last if last in visible else next(iter(visible)))}/", 303)

    async def agents(self, request: Request) -> Response:
        """The person's own agents, for the menu of their hives; POST {agent}: that one disconnected."""
        person = self.signed_in(request)
        if person is None:
            return JSONResponse({"error": "sign in again"}, 401)
        if request.method == "POST":
            if not self.same_origin(request):
                return JSONResponse({"error": "Requests from other sites are refused."}, 403)
            body = await request.json()
            agent = self.access.agent(str(body.get("agent", "")) if isinstance(body, dict) else "")
            if agent is None or agent.person != person.name:
                return JSONResponse({"error": "No such assistant: it was disconnected already"}, 404)
            self.access.disconnect_agent(agent.id)
        return JSONResponse([{"id": a.id, "name": a.name, "hive": a.hive, "created": a.created} for a in self.access.agents(person.name)])

    async def access_api(self, request: Request) -> Response:
        """/api/access for an admin signed in, checked on every request; anyone else: not there."""
        found = self.signed(request)
        if found is None or not found[1].admin:
            return NOT_FOUND
        claims, me = found
        if request.method == "GET":
            return JSONResponse(self.manage.state(me.name))
        if not self.same_origin(request):
            return JSONResponse({"error": "Requests from other sites are refused."}, 403)
        answer = await self.manage.answer(request, me.name, time.time() - int(claims.get("t") or 0) <= FRESH)
        if request.path_params["action"] == "new-key" and answer.status_code == 200:  # signed with the new key
            self.session(answer, me, passkey_at=int(claims["t"]))
        return answer

    async def invite(self, request: Request) -> Response:
        return page("Save a passkey", '<p>Your device keeps it, unlocked by Touch ID, Face ID or a PIN. You can also save it on your phone.</p>'
                    f'<p class="actions"><button class="btn primary wide" id="go" data-step="save">{KEY}<span>Save a passkey</span></button></p>'
                    '<p id="said" class="muted" role="status"></p><p class="muted small">A lost device: ask an admin for a new invite.</p>', hero=True)

    async def sign_in_page(self, request: Request) -> Response:
        if self.demo is not None:
            return self.try_page(request.query_params.get("next", "/"), first=request.query_params.get("for", ""))
        after = request.query_params.get("next", "/")
        after = after if AFTER_SIGN_IN.match(after) else "/"
        return page("Sign in", '<p>No password: use the passkey on this computer or your phone, with Touch ID, Face ID or a PIN.</p>'
                    f'<p class="actions"><button class="btn primary wide" id="go" data-step="sign-in" data-next="{_e(after)}">'
                    f'{KEY}<span>Sign in with a passkey</span></button></p><p id="said" class="muted" role="status"></p>'
                    '<p class="muted small">No passkey yet, or a new device? Ask an admin for an invite.</p>', hero=True)

    # ── a demo: no account ────────────────────────────────────────────────────

    def try_page(self, after: str = "/", said: str = "", status: int = 200, first: str = "") -> Response:
        """The front door; `after`, where they were going: a hive that is gone, or Allow in a browser that has no demo."""
        why = said or ("Open this in the browser where you started your demo: it knows which hive is yours." if after.startswith("/allow")
                       else "That demo was erased. Start a new one, and remove the old Hive connector from your assistant."
                       if after.startswith("/h/") else "")
        return page("Try Hive", '<p>A shared memory for you and your AI assistants. Yours starts with two examples, a house move and a team\'s sign-in tokens: in each, something just changed.</p>'
                    + (f'<p class="where" role="status">{_e(why)}</p>' if why else "")
                    + '<form method="post" action="/demo">' + (f'<input type="hidden" name="for" value="{_e(first)}">' if first else "")
                    + '<p class="actions"><button class="btn primary wide">Start my demo</button></p></form>'
                    '<p class="muted small">No account. Only you see your notes, but do not put anything private here: a demo can be '
                    'erased at any time.</p>', status, hero=True)

    async def start_demo(self, request: Request) -> Response:
        assert self.demo is not None
        if not self.same_origin(request):
            return page("Refused", "<p>Start from this page.</p>" + BACK, 403)
        person = self.signed_in(request)
        if person is not None:
            return RedirectResponse("/", 303)
        try:
            person = await asyncio.to_thread(self.demo.start, _address(request.scope))
        except BusyError as error:
            return self.try_page(said=f"{str(error)[:1].upper()}{str(error)[1:]}.", status=503)
        opened = self.session(RedirectResponse("/", 303), person)
        opened.set_cookie(self.last, self.demo.first(person.name, str((await request.form()).get("for") or "")), httponly=True, samesite="lax")
        return opened

    async def demo_api(self, request: Request) -> Response:
        """What a demo's page asks: GET, still there (an open page keeps the demo awake); POST hive {name}; POST erase."""
        assert self.demo is not None
        person = self.signed_in(request)
        if person is None:
            return JSONResponse({"error": "this demo was erased"}, 401)
        self.demo.saw(person.name)
        if request.method == "GET":
            return JSONResponse({"demo": True})
        if not self.same_origin(request):
            return JSONResponse({"error": "Requests from other sites are refused."}, 403)
        action = request.path_params["action"]
        try:
            if action == "erase":
                await asyncio.to_thread(self.demo.erase, person.name)
                return JSONResponse({"done": True})
            if action != "hive":
                return NOT_FOUND
            body = await request.json()
            name = str(body.get("name") or "") if isinstance(body, dict) else ""
            return JSONResponse({"done": await asyncio.to_thread(self.demo.new_hive, person.name, name)})
        except (HiveError, ValueError) as error:
            return JSONResponse({"error": str(error)}, 400)

    async def ceremony(self, request: Request) -> Response:
        if not self.same_origin(request):
            return JSONResponse({"error": "from this page only"}, 403)
        step = request.path_params["step"]
        try:
            body = await request.json()
            if step == "save-options":
                options, ticket = self.passkeys.save_options(str(body.get("invite", "")))
                return JSONResponse({"options": options, "ticket": ticket})
            me = self.signed_in(request) if step.startswith("confirm") else None
            if step.startswith("confirm") and me is None:
                raise HiveError("sign in again")
            if step in ("sign-in-options", "confirm-options"):  # confirm: the person signed in, with a passkey again
                options, ticket = self.passkeys.sign_in_options(me.name if me else "")
                return JSONResponse({"options": options, "ticket": ticket})
            if step in ("save", "sign-in", "confirm"):
                done = self.passkeys.save if step == "save" else self.passkeys.sign_in
                person = done(str(body.get("ticket", "")), body.get("credential") or {}, request.headers.get("user-agent", ""))
                if me is not None and person.name != me.name:
                    raise HiveError(f"this passkey is not {me.name}'s")
                return self.session(JSONResponse({"name": person.name}), person)
        except (HiveError, ValueError, json.JSONDecodeError) as error:
            return JSONResponse({"error": str(error)}, 400)
        return JSONResponse({"error": "no such step"}, 404)

    async def allow(self, request: Request) -> Response:
        form = await request.form() if request.method == "POST" else {}
        pending = str(form.get("p") or request.query_params.get("p", ""))
        asked = tokens.check(self.access.secret, pending, "pending")
        person = self.signed_in(request)
        if asked is None:
            return page("Expired", "<p>This request expired: connect the assistant again.</p>" + BACK, 400, person)
        if person is None:
            return RedirectResponse("/signin?next=" + quote(f"/allow?p={pending}", safe=""), 303)
        level = self.access.level(person.name, asked["h"]) if asked["h"] in self.reachable() else None
        named = toolbox.name_of(asked["h"])
        box, offered = await self.offered(person.name, asked["h"]) if named and level else (None, frozenset[str]())
        said = ""
        if request.method == "POST":
            if not self.same_origin(request) or form.get("check") != _check(request.cookies.get(self.cookie, "")):
                return page("Refused", "<p>This answer did not come from this page.</p>" + BACK, 403, person)
            if form.get("answer") != "allow" or level is None:
                return RedirectResponse(self.provider.deny(asked), 303)
            reads_only = form.get("level") == "read"
            try:
                only = toolbox.limit(box, offered, reads_only, form.getlist("tool")) if box and offered else \
                    "read" if reads_only and level == "write" and not named else ""
                return RedirectResponse(self.provider.allow(asked, person.name, only), 303)
            except HiveError as error:
                said = str(error)[:1].upper() + str(error)[1:] + ", or Deny."
        client = await self.provider.get_client(asked["c"])
        name = _short((client.client_name if client else "") or "An assistant")
        back = _ascii_host(urlsplit(asked["r"]).hostname or "")
        form_html = (f'<form method="post" action="/allow"><input type="hidden" name="p" value="{_e(pending)}">'
                     f'<input type="hidden" name="check" value="{_e(_check(request.cookies.get(self.cookie, "")))}">')
        if level is None:
            return page("Nothing to allow", f"<p>No {'toolbox' if named else 'hive'} named <b>{_e(named or asked['h'])}</b> for you.</p>"
                        f'{form_html}<p class="actions"><button class="btn" name="answer" value="deny">Go back</button></p></form>'
                        + BACK, person=person)
        kinds = {t: box.tools[t] for t in sorted(offered)} if box else {}
        both = not named and level == "write" or {"reads", "changes"} <= set(kinds.values())  # Read only leaves something
        pick = _pick("", [("checkbox", "level", "read", "Read only", bool(said and form.get("level") == "read"))]) if both else ""
        if kinds:  # the tools themselves: every one, or fewer
            ticked = set(form.getlist("tool")) if said else set(kinds)
            pick += _pick("Its tools", [("checkbox", "tool", t, f'<code>{_e(t)}</code><span class="kind {k}">{"reads" if k == "reads" else "changes things"}</span>',
                                         t in ticked) for t, k in kinds.items()])
        does = "" if both or kinds else "read" if not named else "use no tool yet: an admin chooses them"
        facts = (("Assistant", name), ("Toolbox" if named else "Hive", named or asked["h"]), *((("It can", does),) if does else ()), ("Returns to", back))
        return page("Allow this assistant?",
                    '<dl class="facts">'
                    + "".join(f"<div><dt>{label}</dt><dd>{_e(value)}</dd></div>" for label, value in facts) + '</dl>'
                    f'{form_html}{pick}'
                    + (f'<p class="said" role="alert">{_e(said)}</p>' if said else "")
                    + f'<p class="where">It returns to <b>{_e(back)}</b>: allow it only if you started this there.</p>'
                    '<p class="actions"><button class="btn primary" name="answer" value="allow">Allow</button>'
                    '<button class="btn" name="answer" value="deny">Deny</button></p></form>', person=person)

    async def offered(self, person: str, target: str) -> tuple[toolbox.Box | None, frozenset[str]]:
        """A toolbox and the tools of it `person` may use, to pick from; its tools learnt when it starts."""
        name = toolbox.name_of(target)
        with contextlib.suppress(Exception):  # it did not start: the tools known so far (Manage says why)
            await self.toolbox_tools(name, person)
        box = toolbox.listed().get(name)
        return (box, toolbox.usable(box, self.access.tools(person, target))) if box else (None, frozenset())

    async def sign_out(self, request: Request) -> Response:
        response = RedirectResponse("/", 303)
        if self.same_origin(request):
            found = self.access.signed(request.cookies.get(self.cookie, ""), "session")
            if found:  # over now, even where the cookie was copied
                self.access.sign_out(str(found[0].get("s", "")), int(found[0]["exp"]))
            response.delete_cookie(self.cookie, path="/", secure=self.secure, httponly=True, samesite="lax")
        return response

    # ── a hive's page, for its person ────────────────────────────────────────

    async def hive_page(self, pages: Any, scope: Any, receive: Any, send: Any, hive: str, rest: str) -> None:
        """URL/h/NAME/…: the page, for a person signed in who may see NAME, checked on every request; a hive not
        there or not theirs answers alike. A change comes from this site, on a write grant, written as them."""
        request = Request(scope)
        person, served = self.signed_in(request), self.served
        level = self.access.level(person.name, hive) if person and hive in served else None
        reads = scope["method"] in ("GET", "HEAD")
        if reads and not rest:
            answer: Response = RedirectResponse(f"/h/{quote(hive)}/", 307)
        elif person is None:
            answer = (RedirectResponse("/signin?next=" + quote(f"/h/{quote(hive)}/", safe=""), 303) if reads and rest == "/"
                      else JSONResponse({"error": "sign in to reach this hive"}, 401))
        elif level is None:
            answer = page("Hive", f"<p>No hive named <b>{_e(hive)}</b> for you.</p>" + BACK, 404, person)
        elif not reads and not self.same_origin(request):
            answer = JSONResponse({"error": "Requests from other sites are refused."}, 403)
        elif not reads and level != "write":
            answer = JSONResponse({"error": f"{person.name} may read this hive, not change it"}, 403)
        else:
            def still() -> bool:
                again = self.signed_in(request)
                return again is not None and self.access.level(again.name, hive) is not None

            headers = web.HEADERS
            if reads and rest == "/":  # the page itself: Open Hive opens it next time
                headers = [*headers, (b"set-cookie", f"{self.last}={quote(hive)}; Max-Age=31536000; Path=/; HttpOnly; "
                                                     f"SameSite=Lax{'; Secure' if self.secure else ''}".encode())]
            if self.demo is not None:
                self.demo.saw(person.name)
            reach, room = frozenset(self.access.visible(person.name, list(served))), ROOM if self.demo else None
            with hives.reaching(reach), within(room):
                await pages({**scope, "hive.person": f"human:{person.name}", "hive.signed": person.name, "hive.admin": person.admin,
                             "hive.write": level == "write", "hive.still": still, "hive.tools": self.usable(person.name),
                             "hive.demo": self.demo_said(person.name, hive)}, receive, with_headers(send, headers))
            return
        await answer(scope, receive, with_headers(send, HEADERS))

    def demo_said(self, guest: str, hive: str) -> dict[str, Any] | None:
        """What the page of a demo is told: how many hives a guest may have, and the hive of each example."""
        if self.demo is None:
            return None
        examples = self.demo.examples(guest)
        return {"hives": HIVES, "examples": examples, "example": next((e for e, h in examples.items() if h == hive), None)}

    # ── together ──────────────────────────────────────────────────────────────

    def app(self, hubs: web.Hubs | None = None) -> Any:
        """Everything served at URL; `hubs`, the hives' feeds when `hive serve` serves the page on this machine too."""
        pages = web.site(None, 3.0 if self.demo else web.INTERVAL, hubs=hubs, outside=self.url)

        @contextlib.asynccontextmanager
        async def lifespan(_: Starlette) -> AsyncIterator[None]:
            async with pages.router.lifespan_context(pages):
                try:
                    yield
                finally:
                    for _, _, stop in self.tools_of.values():
                        stop.set()
                    for _, bridge, _, stop in self.boxes.values():
                        bridge.close()
                        stop.set()
                    await asyncio.gather(*self.running, return_exceptions=True)

        routes = [
            *create_auth_routes(self.provider, AnyHttpUrl(self.url + "/"),  # type: ignore[arg-type]
                                client_registration_options=ClientRegistrationOptions(enabled=True),
                                revocation_options=RevocationOptions(enabled=True)),
            Route("/.well-known/oauth-protected-resource/h/{name}/mcp", self.resource, methods=["GET", "OPTIONS"]),
            Route("/", self.home), Route("/invite", self.invite), Route("/signin", self.sign_in_page),
            Route("/passkey/{step}", self.ceremony, methods=["POST"]),
            Route("/allow", self.allow, methods=["GET", "POST"]),
            Route("/signout", self.sign_out, methods=["POST"]), Route("/api/agents", self.agents, methods=["GET", "POST"]),
            Route("/api/access", self.access_api), Route("/api/access/{action}", self.access_api, methods=["POST"]),
            Route("/access.js", lambda _: FileResponse(STATIC / "access.js")),
            Route("/access.css", lambda _: FileResponse(STATIC / "access.css")),
            Mount("/h/{name}", app=self.guard),
        ]
        if self.demo is None:  # a demo offers no toolbox
            routes += [Route("/.well-known/oauth-protected-resource/tools/{name}/mcp", self.resource, methods=["GET", "OPTIONS"]),
                       Mount("/tools/{name}", app=self.toolbox_guard)]
        if self.demo is not None:
            routes[:0] = [Route("/demo", self.start_demo, methods=["POST"]), Route("/demo/alive", self.demo_api, methods=["GET"]),
                          Route("/demo/{action}", self.demo_api, methods=["POST"])]
        return self.at_host(Starlette(routes=routes, lifespan=lifespan), pages)

    def at_host(self, app: Any, pages: Any) -> Any:
        """At the public host only: a hive's page and the page's files as `hive serve` serves them, the rest here."""
        @capped
        async def guarded(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] == "lifespan":
                await app(scope, receive, send)
            elif scope["type"] == "http":
                host = dict(scope.get("headers") or []).get(b"host", b"").decode("latin-1")
                if host != self.host:
                    if self.demo is not None and scope["method"] in ("GET", "HEAD"):  # a demo's old address leads to its new one
                        query = scope.get("query_string", b"").decode("latin-1")
                        await RedirectResponse(self.url + scope["path"] + (f"?{query}" if query else ""), 308)(scope, receive, send)
                    else:
                        await Response(f"This server answers at {self.url} only.\n", 421)(scope, receive, send)
                    return
                if self.demo is not None and self.demo.many(_caller(scope), CALLS):
                    await Response("Too many requests: wait a minute.\n", 429, {"retry-after": "60"})(scope, receive, send)
                    return
                found = PAGE.match(scope["path"])
                if found and not re.match(r"/mcp(/|$)", found[2] or ""):
                    await self.hive_page(pages, scope, receive, send, found[1], found[2] or "")
                elif scope["path"].startswith("/static/") and scope["method"] in ("GET", "HEAD"):
                    await pages(scope, receive, with_headers(send, web.HEADERS))
                else:
                    await app(scope, receive, with_headers(send, HEADERS))

        return guarded


def _caller(scope: Any) -> str:
    """Who a request counts for, in a demo: its session or its token; those with neither, by where they come from."""
    headers = dict(scope.get("headers") or [])
    held = headers.get(b"authorization") or headers.get(b"cookie")
    return tokens.digest(held.decode("latin-1")) if held else "from " + _address(scope)


def _address(scope: Any) -> str:
    """The visitor's address as the proxy says: Cloudflare's word (Render is behind it), which a visitor cannot write, first."""
    headers = dict(scope.get("headers") or [])
    said = headers.get(b"cf-connecting-ip") or headers.get(b"x-forwarded-for", b"").split(b",")[0]
    return said.decode("latin-1").strip()[:60]


def _short(text: str, most: int = 60) -> str:
    """What an agent calls itself, on one line, not too long to read."""
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1] + "…"


def _ascii_host(host: str) -> str:
    """A host as the network knows it (xn--…): letters from another script that look like ours show."""
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def capped(app: Any, most: int = BODY_MOST) -> Any:
    """Requests with a body larger than `most` bytes are refused before it is read."""
    async def guarded(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        size = dict(scope.get("headers") or []).get(b"content-length", b"0")
        if not size.isdigit() or int(size) > most:
            await Response("Too large.\n", 413)(scope, receive, send)
            return
        seen = 0

        async def counted() -> Any:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > most:  # sent in pieces, beyond what it said
                return {"type": "http.disconnect"}
            return message

        await app(scope, counted, send)

    return guarded


def page(title: str, body: str, status: int = 200, person: Person | None = None, hero: bool = False) -> HTMLResponse:
    """A page of its own: sign in, save a passkey, Allow; `hero`, centred, as signing in is."""
    if person is not None and not person.passkeys:  # a demo's guest: signed out, there is no way back in
        person = None
    who = (f'<div class="who"><span>{_e(person.name)}</span><span aria-hidden="true">·</span>'
           '<form method="post" action="/signout"><button class="link">Sign out</button></form></div>' if person else "")
    return HTMLResponse(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{_e(title)}</title>'
                        '<meta name="viewport" content="width=device-width, initial-scale=1">'
                        '<link rel="icon" type="image/png" sizes="32x32" href="/static/logo-32.png">'
                        '<link rel="stylesheet" href="/access.css"><script src="/static/passkey.js" defer></script><script src="/access.js" defer></script></head>'
                        f'<body>{who}<main><section class="card{" hero" if hero else ""}">'
                        f'<a class="emblem" href="/" aria-label="Hive">{LOGO}</a><h1>{_e(title)}</h1>{body}'
                        f'<footer class="mark">{LOGO}<span>Hive</span></footer></section></main></body></html>', status)


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _pick(legend: str, choices: list[tuple[str, str, str, str, bool]]) -> str:
    """A choice on the Allow page: (type, name, value, label as HTML, checked) each."""
    return (f'<fieldset class="pick">{f"<legend>{_e(legend)}</legend>" if legend else ""}'
            + "".join(f'<label><input type="{kind}" name="{name}" value="{_e(value)}"{" checked" if on else ""}> {label}</label>'
                      for kind, name, value, label, on in choices) + "</fieldset>")


def _check(session: str) -> str:
    return tokens.digest("allow:" + session)[:32]


def server(public: Public, hubs: web.Hubs | None = None) -> Any:
    """A uvicorn server for everything served at the public URL."""
    import logging

    logging.getLogger("mcp").setLevel(logging.WARNING)
    return http_server(public.app(hubs))


def serve(url: str, port: int, host: str = "127.0.0.1", on_ready: Any = None, hives_folder: Path | None = None,
          demo: bool = False) -> None:
    """hive mcp --public, and hive serve --demo: only this, on its own; `hive serve --public` runs it beside the page."""
    running = server(Public(url, hives_folder=hives_folder, demo=demo))
    sock = web.listen(port, host)
    if on_ready is not None:
        on_ready(sock.getsockname()[1])
    try:
        web.run([(running, sock)])
    finally:
        sock.close()
