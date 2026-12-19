#!/usr/bin/env python3
"""Retake the pictures of docs/OUTSIDE.md, docs/MANAGE.md and docs/GITHUB.md: signing in, Allow, the hive from
outside, Manage and its toolboxes.

    uv run --with playwright python docs/outside_shots.py [--public-port 8801]

Everything happens in a folder of its own, deleted at the end: its own home, list of hives, cache, access
store and git identity, so nothing of yours is read or written. Two made-up hives (trip, research), three
people (alex, an admin; sam; kim, invited on screen), a group (family), a toolbox (files: the tests' own small
file server, one per person) and three agents. The browser has a passkey in software. A made-up GitHub, on this
machine, has a GitHub App installed on four repositories. The pictures go to docs/img/outside-*.png,
manage-*.png and github-*.png; numbered marks on some are what the text refers to. The port matches the guide's
addresses: stop your own `hive serve --public` while it runs.
"""

import argparse
import asyncio
import base64
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from playwright.async_api import async_playwright

IMG = Path(__file__).resolve().parent / "img"
FILES = Path(__file__).resolve().parent.parent / "tests" / "toolbox_scratch.py"  # a small stdio MCP server: list, read, write files
HIVE = shutil.which("hive", path=str(Path(sys.executable).parent)) or "hive"  # this checkout's, under uv run


def setup(top: Path, public: str) -> dict[str, str]:
    """The made-up hives and people; the environment every command of this run uses."""
    home = top / "home"
    home.mkdir()
    (top / "gitconfig").write_text("[user]\n\tname = alex\n\temail = alex@example.com\n[commit]\n\tgpgsign = false\n"
                                   "[init]\n\tdefaultBranch = main\n")
    env = {**os.environ, "HOME": str(home), "HIVE_CONFIG": str(top / "config" / "hives.yaml"), "HIVE_CACHE": str(top / "cache"),
           "HIVE_ACCESS_KEY": secrets.token_urlsafe(40), "HIVE_HOME": str(home / "trip"), "HIVE_TRIGGER": "human:alex",
           "GIT_CONFIG_GLOBAL": str(top / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}
    for name in ("AI_AGENT", "CLAUDECODE"):
        env.pop(name, None)

    def hive(*args: str, **more: str) -> str:
        return subprocess.run([HIVE, *args], env={**env, **more}, check=True, capture_output=True, text=True).stdout

    research = {"HIVE_HOME": str(home / "research")}
    hive("init", "--about", "Our trip to Japan in April: where, when, the bookings. Not work."), hive("hives", "add", "trip", str(home / "trip"))
    hive("add", "Kyoto in April: book the ryokan before February", "kyoto/")
    hive("add", "Rail pass or single tickets?", "@todo", "getting-around/")
    hive("add", "Single tickets come to ¥51,000 for the whole trip", "getting-around/", "--source", "https://smart-ex.jp/en/")
    hive("add", "Sam prefers a ryokan to a hotel for the Kyoto nights", "kyoto/", HIVE_TRIGGER="human:sam")
    hive("init", "--about", "What we learn about small language models, with sources. Not plans.", **research)
    hive("hives", "add", "research", str(home / "research"))
    hive("add", "Small models summarise well under 4k tokens", "models/", **research)
    link = lambda said: next(w for w in said.split() if "/invite#" in w)  # noqa: E731
    env["ALEX"] = link(hive("access", "invite", "alex", "--admin", "--url", public))
    env["SAM"] = link(hive("access", "invite", "sam"))
    hive("access", "group", "family", "sam"), hive("access", "grant", "trip", "--group", "family", "--write")
    hive("access", "grant", "research", "sam")
    hive("tools", "add", "files", "--isolated", "--", sys.executable, str(FILES))
    hive("access", "grant", "tools/files", "--group", "family")  # the tools that read
    hive("access", "grant", "tools/files/write_file", "sam")  # and one more, for sam alone
    (home / "hives").mkdir()
    return env


REPOS = [("alex/family-hive", 0), ("alex/notes", 0), ("alex/garden", 12), ("acme/team-hive", 40)]  # size 0: empty


class GitHub(BaseHTTPRequestHandler):
    """The calls Hive makes, answered for a GitHub App installed on REPOS; no signature checked."""

    def log_message(self, *_: object) -> None:
        pass

    def _answer(self, data: object, status: int = 200) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/app":
            self._answer({"name": "my-hive", "html_url": "https://github.com/apps/my-hive"})
        elif path == "/app/installations":
            self._answer([{"id": 1, "account": {"login": "alex"}}])
        elif path == "/installation/repositories":
            self._answer({"repositories": [{"full_name": n, "private": n != "alex/garden", "size": size} for n, size in REPOS]})
        elif path.endswith("/branches"):
            self._answer({"message": "Git Repository is empty."}, 409)
        else:
            self._answer({"message": "Not Found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers["content-length"] or 0))
        self._answer({"token": "ghs_made_up"}, 201)


def github(top: Path) -> dict[str, str]:
    """The made-up GitHub, running; what tells hive serve to sign in to it as an App."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (top / "app.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                                    serialization.NoEncryption()))
    return {"HIVE_GITHUB_API": f"http://127.0.0.1:{server.server_address[1]}", "HIVE_GITHUB_APP_ID": "1",
            "HIVE_GITHUB_APP_KEY": str(top / "app.pem")}


# Numbered marks drawn over a picture, each around what the text refers to; in a dialog when one is open
MARK = """([boxes, gold]) => {
  document.querySelectorAll('.shot-mark').forEach(e => e.remove());
  const host = document.querySelector('dialog[open]') || document.body, add = style => {
    const e = document.createElement('div'); e.className = 'shot-mark'; Object.assign(e.style, {position: 'fixed', zIndex: 99999, pointerEvents: 'none', ...style});
    host.append(e); return e; };
  for (const [n, x, y, w, h] of boxes) {
    add({left: x - 4 + 'px', top: y - 4 + 'px', width: w + 8 + 'px', height: h + 8 + 'px', border: `2.5px solid ${gold}`, borderRadius: '10px',
      boxShadow: '0 0 0 4px rgba(224,160,48,.16)', boxSizing: 'border-box'});
    if (n) add({left: x - 15 + 'px', top: y - 15 + 'px', width: '22px', height: '22px', borderRadius: '50%', background: gold, color: '#fff',
      font: '700 12px/22px Inter,system-ui,sans-serif', textAlign: 'center', boxShadow: '0 1px 3px rgba(0,0,0,.3)'}).textContent = n;
  }
}"""


async def marked(p, path: str, *marks, height: int = 0) -> None:
    """A picture of the page with numbered marks: (number, locator) each; the marks gone after. `height`: the
    page that much taller for it, so what is marked is all in view."""
    size = p.viewport_size
    if height:
        await p.set_viewport_size({"width": size["width"], "height": height})
        await p.wait_for_timeout(400)
    boxes = []
    for n, where in marks:
        box = await where.bounding_box()
        if box is None:
            raise SystemExit(f"nothing to mark for {path}: {where}")
        boxes.append([str(n), box["x"], box["y"], box["width"], box["height"]])
    await p.evaluate(MARK, [boxes, "#e0a030"])
    await p.screenshot(path=IMG / path)
    await p.evaluate("document.querySelectorAll('.shot-mark').forEach(e => e.remove())")
    if height:
        await p.set_viewport_size(size)


def post(public: str, path: str, data: dict, form: bool = False) -> dict:
    body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
    kind = "application/x-www-form-urlencoded" if form else "application/json"
    return json.loads(urllib.request.urlopen(urllib.request.Request(public + path, body, {"content-type": kind})).read())


async def shots(public: str, start, env: dict[str, str], chromium: str = "") -> list[str]:
    """`start(more)`: hive serve started again, with `more` in its environment; its address here."""
    local = start({})
    errors: list[str] = []

    async def page(browser, height=800, key=False):
        context = await browser.new_context(viewport={"width": 1280, "height": height}, device_scale_factor=2, color_scheme="light")
        # An assistant's return address is a real site: answered here, never visited
        await context.route(lambda url: url.startswith("https://"), lambda route: route.fulfill(body="", content_type="text/html"))
        p = await context.new_page()
        p.on("pageerror", lambda e: errors.append(str(e)))
        if key:  # a passkey in software: says yes, with user verification
            cdp = await context.new_cdp_session(p)
            await cdp.send("WebAuthn.enable")
            await cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
                "protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
                "isUserVerified": True, "automaticPresenceSimulation": True}})
        return p

    async def connect(p, hive, name, back, shot="", choose=()):
        """An agent connected to `hive` as a client of MCP's sign-in does; `shot`: the Allow page, first; `choose`:
        what the person clicks on it before Allow."""
        client = post(public, "/register", {"redirect_uris": [back], "client_name": name, "token_endpoint_auth_method": "none",
                                            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})["client_id"]
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        resource, got = f"{public}/mcp" if hive == "*" else f"{public}/h/{hive}/mcp", {}
        p.on("request", lambda r: r.url.startswith(back + "?") and got.setdefault("url", r.url))
        query = urllib.parse.urlencode({"response_type": "code", "client_id": client, "redirect_uri": back, "state": "s",
                                        "code_challenge": challenge, "code_challenge_method": "S256", "resource": resource})
        await p.goto(f"{public}/authorize?{query}")
        await p.wait_for_timeout(600)
        if shot:
            await marked(p, shot, (1, p.locator(".pick").first), (2, p.locator(".pick").nth(1)), height=1180)
        for label in choose:
            await p.click(label)
        await p.click("button[value=allow]")
        await p.wait_for_timeout(1000)
        code = urllib.parse.parse_qs(urllib.parse.urlsplit(got["url"]).query)["code"][0]
        post(public, "/token", {"grant_type": "authorization_code", "code": code, "client_id": client, "redirect_uri": back,
                                "code_verifier": verifier, "resource": resource}, form=True)

    async def manage_shots(a) -> None:
        """Manage, as alex (an admin) sees it from outside: each tab, opened on what the guide explains."""
        sub = lambda title: a.locator(".mgcard[open] section.mgsub").filter(has=a.locator("h5", has_text=title)).first  # noqa: E731

        async def tab(name: str) -> None:
            await a.get_by_role("tab", name=name).click()
            await a.wait_for_timeout(300)
            for opened in await a.locator(".mgcard[open] > summary").all():  # one card open at a time
                await opened.click()

        async def card(name: str) -> None:
            await a.locator(".mgcard > summary").filter(has=a.locator("b", has_text=name)).first.click()
            await a.wait_for_timeout(500)

        await tab("Hives")
        await card("trip")
        await marked(a, "manage-hives.png", (1, a.locator(".mgsays .btn")), (2, sub("What it is for")), (3, sub("Who has access")),
                     (4, sub("Assistants")))
        await tab("People")
        await card("sam")
        await marked(a, "manage-people.png", (1, a.locator(".mgsays .btn")), (2, sub("Hives")), (3, sub("Toolboxes")),
                     (4, a.locator(".mgcard[open] .dcheck").first), height=1340)
        await tab("Groups")
        await card("family")
        await marked(a, "manage-groups.png", (1, sub("Members")), (2, sub("Hives")), (3, sub("Toolboxes")))
        await tab("Toolboxes")
        await card("files")
        await marked(a, "manage-toolbox.png", (1, sub("How it runs")), (2, sub("Its tools")), (3, sub("Who can use it")), height=1100)
        who = sub("Who can use it")
        await who.locator("details summary").filter(has=a.locator("b", has_text="family")).first.click()
        await a.wait_for_timeout(400)
        await marked(a, "manage-toolbox-grant.png", (1, who.locator(".tkhead").first), (2, who.locator("details[open] .tkrow").last), height=1250)
        await tab("People")
        await card("alex")
        assistant = sub("Assistants").locator("details.mguse").first
        await assistant.locator("summary").click()
        await a.wait_for_timeout(400)
        await marked(a, "manage-assistant.png", (1, assistant.locator(".tklist").first), (2, assistant.locator(".tklist").nth(1)), height=1180)
        await assistant.locator("summary").click()
        await tab("Hives")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=chromium or None)
        p = await page(browser)
        await p.goto(public + "/")
        await p.wait_for_timeout(600)
        await p.screenshot(path=IMG / "outside-sign-in.png")
        sam = await page(browser, key=True)
        await sam.goto(env["SAM"])
        await sam.click("#go")
        await sam.wait_for_timeout(1500)
        a = await page(browser, key=True)
        await a.goto(env["ALEX"])
        await a.wait_for_timeout(600)
        await a.screenshot(path=IMG / "outside-save-passkey.png")
        await a.click("#go")
        await a.wait_for_timeout(2500)
        await connect(a, "*", "Claude Code", "http://localhost:33418/callback", shot="outside-allow.png",
                      choose=['label:has(input[name="hive:research"][value="read"])'])
        await connect(a, "research", "Claude", "https://claude.ai/api/mcp/auth_callback")
        await connect(sam, "*", "ChatGPT", "https://chatgpt.com/connector_platform_oauth_redirect")
        await a.goto(public + "/h/trip/")
        await a.wait_for_timeout(2500)
        await a.screenshot(path=IMG / "outside-hive-page.png")
        await a.click("#mcpbtn")
        await a.wait_for_timeout(1000)
        await a.screenshot(path=IMG / "outside-your-agents.png")
        await a.keyboard.press("Escape")
        await a.click("#managebtn")
        await a.wait_for_timeout(1000)
        await a.locator(".mgcard summary").first.click()
        await a.wait_for_timeout(500)
        await a.screenshot(path=IMG / "outside-manage.png")
        await a.get_by_role("tab", name="People").click()
        await a.get_by_role("button", name="Invite", exact=True).click()
        await a.wait_for_timeout(400)
        await a.keyboard.type("kim", delay=20)
        await a.get_by_role("button", name="Create invite").click()
        await a.wait_for_timeout(800)
        await a.screenshot(path=IMG / "outside-invite.png")
        await a.locator("dialog").get_by_role("button", name="Close").click()
        await manage_shots(a)
        await a.get_by_role("tab", name="Security").click()
        await a.get_by_role("button", name="Reset", exact=True).click()
        await a.wait_for_timeout(500)
        await a.screenshot(path=IMG / "outside-reset.png")
        here = await page(browser)
        await here.goto(local)
        await here.wait_for_timeout(2500)
        await here.click("#mcpbtn")
        await here.wait_for_timeout(800)
        await here.screenshot(path=IMG / "outside-local-addresses.png")
        await here.keyboard.press("Escape")
        await here.click("#managebtn")
        await here.wait_for_timeout(1000)
        await here.get_by_role("tab", name="Toolboxes").click()
        await here.get_by_role("button", name="Add a toolbox", exact=True).click()
        await here.wait_for_timeout(400)
        box = here.locator("dialog[open]")
        await box.locator("input").first.fill("calendar")
        await box.locator("textarea, input").nth(1).fill("npx -y @example/calendar-mcp")
        await box.locator("label:has(input[value=isolated])").click()
        await marked(here, "manage-add-toolbox.png", (1, box.locator("textarea, input").nth(1)), (2, box.locator(".druns")))
        await here.keyboard.press("Escape")
        local = start(github(Path(env["HOME"]).parent))  # with a GitHub App from here on
        await here.goto(local)
        await here.wait_for_timeout(2500)
        await here.locator(".sharewrap > button").click()
        await here.wait_for_timeout(1500)
        await here.locator(".sharewrap .picks .pick").nth(1).click()
        await here.wait_for_timeout(300)
        await here.screenshot(path=IMG / "github-share.png")
        await a.reload()
        await a.wait_for_timeout(1500)
        await a.click("#managebtn")
        await a.wait_for_timeout(2500)
        await a.get_by_role("heading", name="On GitHub").scroll_into_view_if_needed()
        await a.screenshot(path=IMG / "github-manage.png")
        await browser.close()
    return errors


def main() -> None:
    global IMG
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--public-port", type=int, default=8801, help="the outside port the guide shows (default 8801)")
    parser.add_argument("--port", type=int, default=8800, help="the port on this machine (default 8800)")
    parser.add_argument("--chromium", default="", help="a Chromium to use, if not Playwright's own (playwright install chromium)")
    parser.add_argument("--out", type=Path, default=IMG, help="where the pictures go (default docs/img)")
    args = parser.parse_args()
    IMG = args.out
    public = f"http://localhost:{args.public_port}"
    with tempfile.TemporaryDirectory(prefix="hive-shots-") as folder:
        top = Path(folder)
        env = setup(top, public)
        servers: list[subprocess.Popen] = []

        def start(more: dict[str, str]) -> str:
            for running in servers:
                running.terminate()
                running.wait(10)
            log = (top / "serve.log").open("w")  # noqa: SIM115
            servers.append(subprocess.Popen([HIVE, "serve", "--no-open", "--port", str(args.port), "--public", public, "--public-port", str(args.public_port),
                                             "--hives-folder", str(top / "home" / "hives")], env={**env, **more}, stdout=log,
                                            stderr=subprocess.STDOUT))
            for _ in range(100):
                said = (top / "serve.log").read_text()
                if "Serving at " in said and "From outside" in said:
                    return said.split("Serving at ")[1].split()[0]
                if servers[-1].poll() is not None:
                    raise SystemExit(f"hive serve stopped:\n{said}")
                time.sleep(0.1)
            raise SystemExit(f"hive serve did not start:\n{said}")

        try:
            errors = asyncio.run(shots(public, start, env, args.chromium))
        finally:
            for running in servers:
                running.terminate()
                running.wait(10)
    print("\n".join(f"page error: {e}" for e in errors) or f"18 pictures in {IMG}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
