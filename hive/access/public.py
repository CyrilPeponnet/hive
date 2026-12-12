"""hive mcp --public: every listed hive at URL/h/NAME/mcp, for agents a person allowed, signed in by passkey.

Served behind a proxy that holds the certificate (Traefik): it answers only at the public host. The
library serves OAuth's routes; Hive serves the pages (invite, sign in, Allow, your hives) and checks each
call against the person and their grants, live.
"""

import contextlib
import html
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from mcp.server.auth.routes import create_auth_routes
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route

from hive.access import tokens
from hive.access.oauth import Provider
from hive.access.passkeys import Passkeys
from hive.access.store import Access, Person
from hive.core import hives
from hive.core.store import HiveError, require_hive
from hive.mcp.server import Who, build

SESSION_TTL = 12 * tokens.HOUR
STATIC = Path(__file__).with_name("static")
HEADERS = {"content-security-policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
           "x-content-type-options": "nosniff", "referrer-policy": "same-origin", "cache-control": "no-store",
           "x-frame-options": "DENY"}


class Public:
    def __init__(self, url: str, access: Access | None = None) -> None:
        self.url = url.rstrip("/")
        parts = urlsplit(self.url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.path:
            raise HiveError(f"{url}: give where it is served, like https://hive.example.com")
        if parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1"):
            raise HiveError("an address in http:// works on this machine only: give https://, the proxy holds the certificate")
        self.host, self.secure = parts.netloc, parts.scheme == "https"
        self.cookie = "__Host-hive" if self.secure else "hive"
        self.access = access or Access()
        self.access.setting("url", self.url)
        if not self.access.has_admin():
            raise HiveError("no admin yet: hive access invite NAME --admin --url URL, then open the link once it runs")
        self.provider = Provider(self.access, self.url)
        self.passkeys = Passkeys(self.access, self.url)
        self.served = {name: require_hive(path) for name, path in hives.listed().items()}

    # ── who is asking ─────────────────────────────────────────────────────────

    def signed_in(self, request: Request) -> Person | None:
        claims = tokens.check(self.access.secret, request.cookies.get(self.cookie, ""), "session")
        person = self.access.person(claims["p"]) if claims else None
        return person if person and claims and person.gen == claims["g"] else None

    def who(self, token: str, hive: str) -> Who | None:
        """The person an agent's token is for, live: still there, still connected, still allowed here."""
        claims = tokens.check(self.access.secret, token, "access")
        if claims is None or claims["h"] != hive or self.access.agent(claims["a"]) is None:
            return None
        person = self.access.person(claims["p"])
        level = self.access.level(claims["p"], hive) if person and person.gen == claims["g"] else None
        if level is None:
            return None
        return Who(claims["p"], level, frozenset(self.access.visible(claims["p"], list(self.served))))

    def same_origin(self, request: Request) -> bool:
        return request.headers.get("origin") == self.url

    def session(self, response: Response, person: Person) -> Response:
        value = tokens.sign(self.access.secret, "session", SESSION_TTL, p=person.name, g=person.gen)
        response.set_cookie(self.cookie, value, max_age=SESSION_TTL, httponly=True, secure=self.secure, samesite="lax", path="/")
        return response

    # ── the agents' side ──────────────────────────────────────────────────────

    def guard(self, hive: str, app: Any) -> Any:
        async def guarded(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] != "http":
                await app(scope, receive, send)
                return
            given = dict(scope.get("headers") or []).get(b"authorization", b"").decode("latin-1")
            who = self.who(given[7:].strip(), hive) if given.lower().startswith("bearer ") else None
            if who is None:
                await self.unauthorized(hive)(scope, receive, send)
                return
            await app({**scope, "hive.who": who}, receive, send)

        return guarded

    def unauthorized(self, hive: str) -> Response:
        """The same answer for a hive that is not there and one that is not yours."""
        metadata = f"{self.url}/.well-known/oauth-protected-resource/h/{hive}/mcp"
        return JSONResponse({"error": "invalid_token", "error_description": "sign in to reach this hive"}, 401, headers={
            "www-authenticate": f'Bearer error="invalid_token", resource_metadata="{metadata}"'})

    async def resource(self, request: Request) -> Response:
        hive = request.path_params["name"]
        return JSONResponse({"resource": self.provider.resource(hive), "authorization_servers": [self.url + "/"],
                             "bearer_methods_supported": ["header"], "resource_name": f"Hive: {hive}"},
                            headers={"access-control-allow-origin": "*"})

    async def nowhere(self, request: Request) -> Response:
        return self.unauthorized(request.path_params["name"])

    # ── the person's side ─────────────────────────────────────────────────────

    async def home(self, request: Request) -> Response:
        person = self.signed_in(request)
        if person is None:
            return page("Hive", '<p>Sign in to see your hives and the agents you connected.</p>'
                        '<p><a class="btn" href="/signin">Sign in with a passkey</a></p>')
        visible = self.access.visible(person.name, list(self.served))
        rows = "".join(f'<li><b>{_e(name)}</b> <span class="muted">{"read and write" if level == "write" else "read"}</span>'
                       f'<code>{_e(self.provider.resource(name))}</code></li>' for name, level in visible.items())
        agents = "".join(f'<li><b>{_e(a.name)}</b> <span class="muted">in {_e(a.hive)}, since {_e(a.created[:10])}</span>'
                         f'<form method="post" action="/disconnect"><input type="hidden" name="agent" value="{_e(a.id)}">'
                         f'<button>Disconnect</button></form></li>' for a in self.access.agents(person.name))
        return page("Your hives", f'<p class="muted">Signed in as {_e(person.name)}.</p>'
                    + (f'<h2>Hives</h2><p class="muted">Add an address as an MCP server in your agent.</p><ul>{rows}</ul>'
                       if rows else '<p>No hive is shared with you yet: ask an admin.</p>')
                    + (f'<h2>Your agents</h2><ul>{agents}</ul>' if agents else "")
                    + '<form method="post" action="/signout"><button>Sign out</button></form>')

    async def invite(self, request: Request) -> Response:
        return page("Save a passkey", '<p>Save a passkey for this hive: your device asks for Touch ID, a PIN or the like.</p>'
                    '<p><button id="go" data-step="save">Save a passkey</button></p><p id="said" class="muted"></p>'
                    '<p class="muted">A lost device: ask an admin for a new invite.</p>')

    async def sign_in_page(self, request: Request) -> Response:
        after = _local(request.query_params.get("next", "/"))
        return page("Sign in", '<p>Sign in to your hive with your passkey.</p>'
                    f'<p><button id="go" data-step="sign-in" data-next="{_e(after)}">Sign in with a passkey</button></p>'
                    '<p id="said" class="muted"></p>')

    async def ceremony(self, request: Request) -> Response:
        if not self.same_origin(request):
            return JSONResponse({"error": "from this page only"}, 403)
        step = request.path_params["step"]
        try:
            body = await request.json()
            if step == "save-options":
                options, ticket = self.passkeys.save_options(str(body.get("invite", "")))
                return JSONResponse({"options": options, "ticket": ticket})
            if step == "sign-in-options":
                options, ticket = self.passkeys.sign_in_options()
                return JSONResponse({"options": options, "ticket": ticket})
            if step in ("save", "sign-in"):
                done = self.passkeys.save if step == "save" else self.passkeys.sign_in
                person = done(str(body.get("ticket", "")), body.get("credential") or {})
                return self.session(JSONResponse({"name": person.name}), person)
        except (HiveError, ValueError, json.JSONDecodeError) as error:
            return JSONResponse({"error": str(error)}, 400)
        return JSONResponse({"error": "no such step"}, 404)

    async def allow(self, request: Request) -> Response:
        form = await request.form() if request.method == "POST" else {}
        pending = str(form.get("p") or request.query_params.get("p", ""))
        asked = self.provider.pending(pending)
        if asked is None:
            return page("Expired", "<p>This request expired: connect the agent again.</p>", 400)
        person = self.signed_in(request)
        if person is None:
            return RedirectResponse("/signin?next=" + quote(f"/allow?p={pending}", safe=""), 303)
        level = self.access.level(person.name, asked["h"]) if asked["h"] in self.served else None
        if request.method == "POST":
            if not self.same_origin(request) or form.get("check") != _check(request.cookies.get(self.cookie, "")):
                return page("Refused", "<p>This answer did not come from this page.</p>", 403)
            allowed = form.get("answer") == "allow" and level is not None
            to = self.provider.allow(asked, person.name) if allowed else self.provider.deny(asked)
            return RedirectResponse(to, 303)
        client = await self.provider.get_client(asked["c"])
        name = (client.client_name if client else "") or "An agent"
        back = urlsplit(asked["r"]).hostname or ""
        form_html = (f'<form method="post" action="/allow"><input type="hidden" name="p" value="{_e(pending)}">'
                     f'<input type="hidden" name="check" value="{_e(_check(request.cookies.get(self.cookie, "")))}">')
        if level is None:
            return page("Nothing to allow", f"<p>No hive named <b>{_e(asked['h'])}</b> for you.</p>"
                        f'{form_html}<button name="answer" value="deny">Go back</button></form>')
        does = "read and write" if level == "write" else "read"
        return page("Allow this agent?",
                    f'<p><b>{_e(name)}</b> wants to {does} <b>{_e(asked["h"])}</b>, as {_e(person.name)}.</p>'
                    f'<p class="where">It returns to <b>{_e(back)}</b>: allow it only if you started this there.</p>'
                    f'{form_html}<button name="answer" value="allow" class="primary">Allow</button> '
                    '<button name="answer" value="deny">Deny</button></form>')

    async def disconnect(self, request: Request) -> Response:
        person = self.signed_in(request)
        form = await request.form()
        agent = self.access.agent(str(form.get("agent", "")))
        if person and self.same_origin(request) and agent and agent.person == person.name:
            self.access.disconnect_agent(agent.id)
        return RedirectResponse("/", 303)

    async def sign_out(self, request: Request) -> Response:
        response = RedirectResponse("/", 303)
        if self.same_origin(request):
            response.delete_cookie(self.cookie, path="/", secure=self.secure, httponly=True, samesite="lax")
        return response

    # ── together ──────────────────────────────────────────────────────────────

    def app(self) -> Any:
        mcp_apps = {name: build(root).streamable_http_app(
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
            for name, root in self.served.items()}

        @contextlib.asynccontextmanager
        async def lifespan(_: Starlette) -> AsyncIterator[None]:
            async with contextlib.AsyncExitStack() as stack:
                for one in mcp_apps.values():
                    await stack.enter_async_context(one.router.lifespan_context(one))
                yield

        routes = [
            *create_auth_routes(self.provider, AnyHttpUrl(self.url + "/"),  # type: ignore[arg-type]
                                client_registration_options=ClientRegistrationOptions(enabled=True),
                                revocation_options=RevocationOptions(enabled=True)),
            Route("/.well-known/oauth-protected-resource/h/{name}/mcp", self.resource, methods=["GET", "OPTIONS"]),
            Route("/", self.home), Route("/invite", self.invite), Route("/signin", self.sign_in_page),
            Route("/passkey/{step}", self.ceremony, methods=["POST"]),
            Route("/allow", self.allow, methods=["GET", "POST"]),
            Route("/disconnect", self.disconnect, methods=["POST"]), Route("/signout", self.sign_out, methods=["POST"]),
            Route("/access.js", lambda _: FileResponse(STATIC / "access.js")),
            Route("/access.css", lambda _: FileResponse(STATIC / "access.css")),
            *(Mount(f"/h/{name}", app=self.guard(name, one)) for name, one in mcp_apps.items()),
            Route("/h/{name}/mcp", self.nowhere, methods=["GET", "POST", "DELETE"]),
        ]
        return self.at_host(Starlette(routes=routes, lifespan=lifespan))

    def at_host(self, app: Any) -> Any:
        async def guarded(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] == "http":
                host = dict(scope.get("headers") or []).get(b"host", b"").decode("latin-1")
                if host != self.host:
                    await Response(f"This server answers at {self.url} only.\n", 421)(scope, receive, send)
                    return

                async def with_headers(message: Any) -> None:
                    if message["type"] == "http.response.start":
                        message["headers"] = [*message.get("headers", []), *((k.encode(), v.encode()) for k, v in HEADERS.items())]
                    await send(message)

                await app(scope, receive, with_headers)
                return
            await app(scope, receive, send)

        return guarded


def page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{_e(title)}</title>'
                        '<meta name="viewport" content="width=device-width, initial-scale=1">'
                        '<link rel="stylesheet" href="/access.css"><script src="/access.js" defer></script></head>'
                        f'<body><main><h1>{_e(title)}</h1>{body}</main></body></html>', status)


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _local(path: str) -> str:
    return path if path.startswith("/") and not path.startswith(("//", "/\\")) else "/"


def _check(session: str) -> str:
    return tokens.digest("allow:" + session)[:32]


def serve(url: str, port: int, host: str = "127.0.0.1", on_ready: Any = None) -> None:
    import logging

    import uvicorn

    from hive.web import server as web

    logging.getLogger("mcp").setLevel(logging.WARNING)
    app = Public(url).app()
    sock = web.listen(port, host)
    if on_ready is not None:
        on_ready(sock.getsockname()[1])
    config = uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=2, proxy_headers=False)
    try:
        uvicorn.Server(config).run(sockets=[sock])
    finally:
        sock.close()
