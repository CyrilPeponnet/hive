"""hive serve --public (or hive mcp --public alone): every listed hive at URL/h/NAME/mcp, for agents a person
allowed, signed in by passkey.

Served behind a proxy that holds the certificate (Traefik): it answers only at the public host. The
library serves OAuth's routes; Hive serves the pages (invite, sign in, Allow, your hives) and checks each
call against the person and their grants, live. Signed in, a person opens a hive's page at URL/h/NAME/,
as `hive serve` shows it: read-only on a read grant, written as them on a write grant.
"""

import contextlib
import html
import json
import re
from collections.abc import AsyncIterator
from datetime import date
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

from hive.access import tokens
from hive.access.oauth import Provider
from hive.access.passkeys import Passkeys
from hive.access.store import Access, Person
from hive.core import hives
from hive.core.store import HiveError, require_hive
from hive.mcp.server import Who, http_app, http_server
from hive.web import server as web
from hive.web.server import with_headers

SESSION_TTL = 12 * tokens.HOUR
STATIC = Path(__file__).with_name("static")
HEADERS = [(b"content-security-policy", b"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"),
           (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"same-origin"), (b"cache-control", b"no-store")]
AFTER_SIGN_IN = re.compile(r"^/(?:allow\?p=[\w.-]+|h/[A-Za-z][\w-]+/)?$")
PAGE = re.compile(r"^/h/([^/]+)(/.*)?$")  # a hive's page and its routes; /h/NAME/mcp is the agents'
LOGO = ('<svg class="logo" viewBox="0 0 512 512" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="24" '
        'stroke-linejoin="round" stroke-linecap="round"><path d="M357.4 116 458 44M128.8 248 55 204M248 356v106"/>'
        '<circle cx="458" cy="44" r="24" fill="currentColor" stroke="none"/><circle cx="55" cy="204" r="24" fill="currentColor" '
        'stroke="none"/><circle cx="248" cy="462" r="24" fill="currentColor" stroke="none"/><polygon points="357.4,204.0 '
        '433.6,248.0 433.6,336.0 357.4,380.0 281.2,336.0 281.2,248.0" fill="#E0A030"/><polygon points="281.2,72.0 357.4,116.0 '
        '357.4,204.0 281.2,248.0 205.0,204.0 205.0,116.0"/><polygon points="205.0,204.0 281.2,248.0 281.2,336.0 205.0,380.0 '
        '128.8,336.0 128.8,248.0"/><path d="M322 296l25 24 46-46" stroke="#fff" stroke-width="22"/></svg>')
BACK = '<p class="back"><a href="/">Back to your hives</a></p>'
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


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
        self.last = self.cookie + "-last"  # the hive the person last opened, for Open Hive
        self.access = access or Access()
        self.access.setting("url", self.url)
        if not self.access.has_admin():
            raise HiveError("no admin yet: hive access invite NAME --admin --url URL, then open the link once it runs")
        self.provider = Provider(self.access, self.url)
        self.passkeys = Passkeys(self.access, self.url)
        self.served = {name: require_hive(path) for name, path in hives.listed().items()}

    # ── who is asking ─────────────────────────────────────────────────────────

    def signed_in(self, request: Request) -> Person | None:
        found = self.access.signed(request.cookies.get(self.cookie, ""), "session")
        return found[1] if found else None

    def who(self, token: str, hive: str) -> Who | None:
        """The person an agent's token is for, live: still there, still connected, still allowed here."""
        found = self.access.signed(token, "access")
        if found is None or found[0]["h"] != hive or hive not in self.served or self.access.agent(found[0]["a"]) is None:
            return None
        name = found[1].name
        level = self.access.level(name, hive)
        return Who(name, level, frozenset(self.access.visible(name, list(self.served)))) if level else None

    def same_origin(self, request: Request) -> bool:
        return request.headers.get("origin") == self.url and request.headers.get("sec-fetch-site", "same-origin") == "same-origin"

    def session(self, response: Response, person: Person) -> Response:
        value = tokens.sign(self.access.secret, "session", SESSION_TTL, p=person.name, g=person.gen)
        response.set_cookie(self.cookie, value, max_age=SESSION_TTL, httponly=True, secure=self.secure, samesite="lax", path="/")
        return response

    # ── the agents' side ──────────────────────────────────────────────────────

    def guard(self, apps: dict[str, Any]) -> Any:
        """URL/h/NAME/…: the hive's tools for an agent allowed there; anything else, a hive not there or not
        theirs, answers alike."""
        async def guarded(scope: Any, receive: Any, send: Any) -> None:
            hive = scope["path_params"]["name"]
            given = dict(scope.get("headers") or []).get(b"authorization", b"").decode("latin-1")
            who = self.who(given[7:].strip(), hive) if given.lower().startswith("bearer ") else None
            if who is None:
                await self.unauthorized(hive)(scope, receive, send)
                return
            await apps[hive]({**scope, "hive.who": who}, receive, send)

        return guarded

    def unauthorized(self, hive: str) -> Response:
        metadata = build_resource_metadata_url(AnyHttpUrl(self.provider.resource(quote(hive, safe=""))))
        return JSONResponse({"error": "invalid_token", "error_description": "sign in to reach this hive"}, 401, headers={
            "www-authenticate": f'Bearer error="invalid_token", resource_metadata="{metadata}"'})

    async def resource(self, request: Request) -> Response:
        hive = request.path_params["name"]
        return JSONResponse({"resource": self.provider.resource(hive), "authorization_servers": [self.url + "/"],
                             "bearer_methods_supported": ["header"], "resource_name": f"Hive: {hive}"},
                            headers={"access-control-allow-origin": "*"})

    # ── the person's side ─────────────────────────────────────────────────────

    async def home(self, request: Request) -> Response:
        person = self.signed_in(request)
        if person is None:
            return page("Hive", '<p>Sign in to see your hives and the agents you connected.</p>'
                        '<p class="actions"><a class="btn primary" href="/signin">Sign in with a passkey</a></p>')
        visible = self.access.visible(person.name, list(self.served))
        last = request.cookies.get(self.last, "")
        last = last if last in visible else next(iter(visible), "")
        rows = "".join(
            f'<li><div class="line"><b class="name">{_e(name)}</b>'
            f'<span class="badge{" write" if level == "write" else ""}">{"Read and write" if level == "write" else "Read"}</span>'
            f'<span class="end"><button type="button" class="btn" data-copy="{_e(self.provider.resource(name))}" aria-describedby="at-{n}">Copy</button>'
            f'</span></div><code id="at-{n}">{_e(self.provider.resource(name))}</code></li>'
            for n, (name, level) in enumerate(visible.items()))
        agents = "".join(f'<li><div class="line"><span><b class="name">{_e(a.name)}</b><span class="muted sub">{_e(a.hive)} · '
                         f'Connected {_day(a.created)}</span></span><form class="end" method="post" action="/disconnect">'
                         f'<input type="hidden" name="agent" value="{_e(a.id)}"><button class="btn">Disconnect</button></form>'
                         f'</div></li>' for a in self.access.agents(person.name))
        return page("Your hives", (f'<p class="actions"><a class="btn primary" href="/h/{quote(last)}/">Open Hive</a></p>'
                                   f'<h2>Hives</h2><p class="muted">Add an address as an MCP server in your agent.</p><ul>{rows}</ul>'
                       if rows else '<p>No hive is shared with you yet: ask an admin.</p>')
                    + (f'<h2>Your agents</h2><ul>{agents}</ul>' if agents else ""), person=person)

    async def invite(self, request: Request) -> Response:
        return page("Save a passkey", '<p>Save a passkey for this hive: your device asks for Touch ID, a PIN or the like.</p>'
                    '<p class="actions"><button class="btn primary" id="go" data-step="save">Save a passkey</button></p>'
                    '<p id="said" class="muted" role="status"></p><p class="muted small">A lost device: ask an admin for a new invite.</p>')

    async def sign_in_page(self, request: Request) -> Response:
        after = request.query_params.get("next", "/")
        after = after if AFTER_SIGN_IN.match(after) else "/"
        return page("Sign in", '<p>Sign in to your hive with your passkey.</p>'
                    f'<p class="actions"><button class="btn primary" id="go" data-step="sign-in" data-next="{_e(after)}">'
                    'Sign in with a passkey</button></p><p id="said" class="muted" role="status"></p>')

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
        asked = tokens.check(self.access.secret, pending, "pending")
        person = self.signed_in(request)
        if asked is None:
            return page("Expired", "<p>This request expired: connect the agent again.</p>" + BACK, 400, person)
        if person is None:
            return RedirectResponse("/signin?next=" + quote(f"/allow?p={pending}", safe=""), 303)
        level = self.access.level(person.name, asked["h"]) if asked["h"] in self.served else None
        if request.method == "POST":
            if not self.same_origin(request) or form.get("check") != _check(request.cookies.get(self.cookie, "")):
                return page("Refused", "<p>This answer did not come from this page.</p>" + BACK, 403, person)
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
                        f'{form_html}<p class="actions"><button class="btn" name="answer" value="deny">Go back</button></p></form>'
                        + BACK, person=person)
        does = "read and write" if level == "write" else "read"
        facts = (("Agent", name), ("Hive", asked["h"]), ("It can", does), ("Returns to", back))
        return page("Allow this agent?",
                    '<dl class="facts">'
                    + "".join(f"<div><dt>{label}</dt><dd>{_e(value)}</dd></div>" for label, value in facts) + '</dl>'
                    f'<p class="where">It returns to <b>{_e(back)}</b>: allow it only if you started this there.</p>'
                    f'{form_html}<p class="actions"><button class="btn primary" name="answer" value="allow">Allow</button>'
                    '<button class="btn" name="answer" value="deny">Deny</button></p></form>', person=person)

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

    # ── a hive's page, for its person ────────────────────────────────────────

    async def hive_page(self, pages: Any, scope: Any, receive: Any, send: Any, hive: str, rest: str) -> None:
        """URL/h/NAME/…: the page, for a person signed in who may see NAME, checked on every request; a hive not
        there or not theirs answers alike. A change comes from this site, on a write grant, written as them."""
        request = Request(scope)
        person = self.signed_in(request)
        level = self.access.level(person.name, hive) if person and hive in self.served else None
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
            with hives.reaching(frozenset(self.access.visible(person.name, list(self.served)))):
                await pages({**scope, "hive.person": f"human:{person.name}", "hive.signed": person.name,
                             "hive.write": level == "write", "hive.still": still}, receive, with_headers(send, headers))
            return
        await answer(scope, receive, with_headers(send, HEADERS))

    # ── together ──────────────────────────────────────────────────────────────

    def app(self, hubs: web.Hubs | None = None) -> Any:
        """Everything served at URL; `hubs`, the hives' feeds when `hive serve` serves the page on this machine too."""
        mcp_apps = {name: http_app(root) for name, root in self.served.items()}
        pages = web.site(None, hubs=hubs)

        @contextlib.asynccontextmanager
        async def lifespan(_: Starlette) -> AsyncIterator[None]:
            async with contextlib.AsyncExitStack() as stack:
                for one in [*mcp_apps.values(), pages]:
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
            Mount("/h/{name}", app=self.guard(mcp_apps)),
        ]
        return self.at_host(Starlette(routes=routes, lifespan=lifespan), pages)

    def at_host(self, app: Any, pages: Any) -> Any:
        """At the public host only: a hive's page and the page's files as `hive serve` serves them, the rest here."""
        async def guarded(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] == "lifespan":
                await app(scope, receive, send)
            elif scope["type"] == "http":
                host = dict(scope.get("headers") or []).get(b"host", b"").decode("latin-1")
                if host != self.host:
                    await Response(f"This server answers at {self.url} only.\n", 421)(scope, receive, send)
                    return
                found = PAGE.match(scope["path"])
                if found and not re.match(r"/mcp(/|$)", found[2] or ""):
                    await self.hive_page(pages, scope, receive, send, found[1], found[2] or "")
                elif scope["path"].startswith("/static/") and scope["method"] in ("GET", "HEAD"):
                    await pages(scope, receive, with_headers(send, web.HEADERS))
                else:
                    await app(scope, receive, with_headers(send, HEADERS))

        return guarded


def page(title: str, body: str, status: int = 200, person: Person | None = None) -> HTMLResponse:
    who = (f'<div class="who"><span>{_e(person.name)}</span><span aria-hidden="true">·</span>'
           '<form method="post" action="/signout"><button class="link">Sign out</button></form></div>' if person else "")
    return HTMLResponse(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{_e(title)}</title>'
                        '<meta name="viewport" content="width=device-width, initial-scale=1">'
                        '<link rel="icon" type="image/png" sizes="32x32" href="/static/logo-32.png">'
                        '<link rel="stylesheet" href="/access.css"><script src="/access.js" defer></script></head>'
                        f'<body><header class="bar"><a class="brand" href="/">{LOGO}<span>Hive</span></a>{who}</header>'
                        f'<main><section class="card"><h1>{_e(title)}</h1>{body}</section></main></body></html>', status)


def _day(stamp: str) -> str:
    """12 Dec, as a row says when; with its year when not this one."""
    year, month, day = (int(x) for x in stamp[:10].split("-"))
    return f"{day} {MONTHS[month - 1]}" + (f" {year}" if year != date.today().year else "")


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _check(session: str) -> str:
    return tokens.digest("allow:" + session)[:32]


def server(public: Public, hubs: web.Hubs | None = None) -> Any:
    """A uvicorn server for everything served at the public URL."""
    import logging

    logging.getLogger("mcp").setLevel(logging.WARNING)
    return http_server(public.app(hubs))


def serve(url: str, port: int, host: str = "127.0.0.1", on_ready: Any = None) -> None:
    """hive mcp --public: only this, on its own; `hive serve --public` runs it beside the page."""
    running = server(Public(url))
    sock = web.listen(port, host)
    if on_ready is not None:
        on_ready(sock.getsockname()[1])
    try:
        web.run([(running, sock)])
    finally:
        sock.close()
