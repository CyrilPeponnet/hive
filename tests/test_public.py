"""hive mcp --public, end to end on a real port: passkeys, OAuth for agents, grants checked on every call."""

import base64
import hashlib
import html
import io
import json
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("webauthn")

import cbor2  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from hive import __version__  # noqa: E402
from hive.access import public as public_module  # noqa: E402
from hive.access import tokens, toolbox  # noqa: E402
from hive.access.public import Public  # noqa: E402
from hive.access.store import Access  # noqa: E402
from hive.cli.main import main  # noqa: E402
from hive.core import hives, log  # noqa: E402
from hive.core.store import about, iter_nodes  # noqa: E402
from hive.views import context  # noqa: E402
from hive.views.lines import Names  # noqa: E402


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SoftKey:
    """A passkey in software: what a device answers to the browser, with user verification."""

    def __init__(self, origin: str, aaguid: bytes = bytes(16), synced: bool = False) -> None:
        self.origin, self.rp = origin, urllib.parse.urlsplit(origin).hostname or ""
        self.aaguid, self.synced = aaguid, 0x18 if synced else 0  # backup eligible and backed up
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id, self.user, self.count = secrets.token_bytes(16), b"", 0

    def _client_data(self, kind: str, challenge: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False}).encode()

    def create(self, options: dict[str, Any]) -> dict[str, Any]:
        self.user = unb64(options["user"]["id"])
        numbers = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})
        auth = (hashlib.sha256(self.rp.encode()).digest() + bytes([0x45 | self.synced]) + (0).to_bytes(4, "big")
                + self.aaguid + len(self.id).to_bytes(2, "big") + self.id + cose)
        data = self._client_data("webauthn.create", options["challenge"])
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64(data),
                             "attestationObject": b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth}))}}

    def get(self, options: dict[str, Any], verified: bool = True) -> dict[str, Any]:
        self.count += 1
        auth = hashlib.sha256(self.rp.encode()).digest() + bytes([(0x05 if verified else 0x01) | self.synced]) + self.count.to_bytes(4, "big")
        data = self._client_data("webauthn.get", options["challenge"])
        signature = self.key.sign(auth + hashlib.sha256(data).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64(data), "authenticatorData": b64(auth), "signature": b64(signature),
                             "userHandle": b64(self.user)}}


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class Browser:
    """A client of the server: its cookies, no redirect followed, the answer as (status, headers, text)."""

    def __init__(self, url: str) -> None:
        self.url, self.cookies = url, {}
        self.opener = urllib.request.build_opener(_Stay())

    def __call__(self, path: str, data: dict | None = None, form: dict | None = None, origin: str | None = "same",
                 **headers: str) -> tuple[int, dict[str, str], str]:
        body = json.dumps(data).encode() if data is not None else urllib.parse.urlencode(form, doseq=True).encode() if form else None
        sent = {"cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items()), **headers}
        if body is not None:
            sent["content-type"] = "application/json" if data is not None else "application/x-www-form-urlencoded"
            if origin:
                sent["origin"] = self.url if origin == "same" else origin
        request = urllib.request.Request(self.url + path, body, {k: v for k, v in sent.items() if v})
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        for line in response.headers.get_all("set-cookie") or []:
            name, _, rest = line.partition("=")
            self.cookies[name] = rest.split(";")[0]
            if 'expires=Thu, 01 Jan 1970' in line or "Max-Age=0" in line:
                self.cookies.pop(name)
        return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read().decode()


def three_hives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("trip", "research", "secret"):
        monkeypatch.setenv("HIVE_HOME", str(tmp_path / name))
        assert main(["init"]) == 0 and main(["hives", "add", name, str(tmp_path / name)]) == 0
        assert main(["add", f"In {name}", f"{name}-notes/"]) == 0
    capsys.readouterr()


def _served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
            hives_folder: Path | None = None, hubs: bool = False) -> Iterator[dict[str, Any]]:
    import uvicorn

    from hive.web import server as web

    three_hives(tmp_path, monkeypatch, capsys)
    sock = web.listen(0, "127.0.0.1")
    url = f"http://localhost:{sock.getsockname()[1]}"
    access = Access()
    invites = {name: access.invite(name, admin=name == "cyril") for name in ("cyril", "alex")}
    access.grant("trip", "alex", False, "read")
    monkeypatch.setattr(public_module, "WATCH", 0.2)
    public = Public(url, access, hives_folder)
    server = uvicorn.Server(uvicorn.Config(public.app({} if hubs else None), log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield {"url": url, "access": access, "invites": invites, "root": tmp_path, "public": public}
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Iterator[dict[str, Any]]:
    yield from _served(tmp_path, monkeypatch, capsys)


@pytest.fixture
def making(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Iterator[dict[str, Any]]:
    """Served with --hives-folder: hives made from the page go to tmp_path/made."""
    yield from _served(tmp_path, monkeypatch, capsys, tmp_path / "made")


def save_passkey(url: str, invite: str, key: SoftKey | None = None, **headers: str) -> tuple[Browser, SoftKey]:
    browser, key = Browser(url), key or SoftKey(url)
    status, _, text = browser("/passkey/save-options", {"invite": invite})
    assert status == 200, text
    asked = json.loads(text)
    status, _, text = browser("/passkey/save", {"ticket": asked["ticket"], "credential": key.create(asked["options"])}, **headers)
    assert status == 200, text
    return browser, key


def sign_in(browser: Browser, key: SoftKey, verified: bool = True) -> tuple[int, str]:
    asked = json.loads(browser("/passkey/sign-in-options", {})[2])
    status, _, text = browser("/passkey/sign-in", {"ticket": asked["ticket"], "credential": key.get(asked["options"], verified)})
    return status, text


def mcp_at(target: str) -> str:
    """Where agents reach every hive (*: /mcp), one hive (/h/NAME/mcp), or a toolbox (tools/NAME: /tools/NAME/mcp)."""
    return "/mcp" if target == "*" else f"/{target}/mcp" if target.startswith("tools/") else f"/h/{target}/mcp"


def connect(served: dict[str, Any], browser: Browser, hive: str = "trip", back: str = "http://localhost:9999/cb",
            scope: str = "", choose: dict[str, Any] | None = None) -> dict[str, Any]:
    """An agent connected to `hive` by the person signed in to `browser`, as a client of the specification does;
    `choose`: what the person changes on the Allow page (level=read, tool=[…]); the rest as it is ticked."""
    url = served["url"]
    agent = Browser(url)
    status, headers, _ = agent(mcp_at(hive), {"jsonrpc": "2.0", "id": 1, "method": "ping"}, origin=None)
    assert status == 401 and "resource_metadata" in headers["www-authenticate"]
    metadata = json.loads(agent("/.well-known/oauth-protected-resource" + mcp_at(hive))[2])
    server = json.loads(agent("/.well-known/oauth-authorization-server")[2])
    assert metadata["authorization_servers"][0].rstrip("/") == server["issuer"].rstrip("/") == url
    status, _, text = agent("/register", {"redirect_uris": [back], "client_name": "Test agent", "token_endpoint_auth_method": "none",
                                          "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                          **({"scope": scope} if scope else {})}, origin=None)
    assert status == 201, text
    client = json.loads(text)["client_id"]
    verifier = secrets.token_urlsafe(48)
    challenge = b64(hashlib.sha256(verifier.encode()).digest())
    query = urllib.parse.urlencode({"response_type": "code", "client_id": client, "redirect_uri": back, "state": "s1",
                                    "code_challenge": challenge, "code_challenge_method": "S256", "resource": metadata["resource"],
                                    **({"scope": scope} if scope else {})})
    status, headers, _ = agent("/authorize?" + query)
    assert status == 302 and headers["location"].startswith(url + "/allow?p=")
    allow = headers["location"].removeprefix(url)
    status, _, text = browser(allow)
    assert status == 200 and "Allow" in text and "localhost" in text, text
    check = text.split('name="check" value="')[1].split('"')[0]
    pending = urllib.parse.parse_qs(urllib.parse.urlsplit(allow).query)["p"][0]
    ticked: dict[str, list[str]] = {}  # what a browser sends: the boxes ticked, unless the test chooses
    for name, value in re.findall(r'<input type="(?:checkbox|radio)" name="([\w:-]+)" value="([^"]*)" checked>', text):
        ticked.setdefault(name, []).append(html.unescape(value))
    status, headers, _ = browser("/allow", form={"p": pending, "check": check, "answer": "allow", **ticked, **(choose or {})})
    assert status == 303 and headers["location"].startswith(back + "?")
    back_with = urllib.parse.parse_qs(urllib.parse.urlsplit(headers["location"]).query)
    assert back_with["state"] == ["s1"]
    status, _, text = agent("/token", form={"grant_type": "authorization_code", "code": back_with["code"][0], "client_id": client,
                                            "redirect_uri": back, "code_verifier": verifier, "resource": metadata["resource"]}, origin=None)
    assert status == 200, text
    return {"client": client, "agent": agent, **json.loads(text)}


def ask(served: dict[str, Any], at: str, token: str, method: str, params: dict[str, Any], client: str = "test-agent") -> tuple[int, Any, Any]:
    """One request over MCP's streamable HTTP, after initialize: the HTTP status, what initialize said, the result."""
    agent = Browser(served["url"])
    head = {"authorization": f"Bearer {token}", "accept": "application/json, text/event-stream"}

    def result(text: str) -> Any:
        return (next((json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")), None) or json.loads(text))["result"]

    status, headers, text = agent(mcp_at(at), {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": client, "version": "1"}}}, origin=None, **head)
    if status != 200:
        return status, text, None
    hello = result(text)
    session = {"mcp-session-id": headers["mcp-session-id"]} if "mcp-session-id" in headers else {}
    agent(mcp_at(at), {"jsonrpc": "2.0", "method": "notifications/initialized"}, origin=None, **head, **session)
    status, _, text = agent(mcp_at(at), {"jsonrpc": "2.0", "id": 2, "method": method, "params": params}, origin=None, **head, **session)
    return status, hello, result(text)


def call(served: dict[str, Any], at: str, token: str, tool: str, client: str = "test-agent", **arguments: Any) -> tuple[int, str]:
    """One tool called over MCP's streamable HTTP: its text, or the HTTP status."""
    status, hello, result = ask(served, at, token, "tools/call", {"name": tool, "arguments": arguments}, client)
    return status, hello if result is None else result["content"][0]["text"]


def test_an_agent_from_outside_is_told_the_version_and_the_tools_as_they_are(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    _, hello, listed = ask(served, "trip", connect(served, browser)["access_token"], "tools/list", {})
    assert hello["serverInfo"]["version"] == __version__
    tools = {t["name"]: t["inputSchema"] for t in listed["tools"]}
    assert {"type": "array", "items": {"type": "string"}} in tools["hive_read"]["properties"]["item"]["anyOf"]
    assert "operations" in tools["hive_batch"]["properties"] and "commands" not in tools["hive_batch"].get("required", [])
    assert "version" in tools["hive_edit"]["properties"] and "topic" in tools["hive_review"]["properties"]
    assert "page" in tools["hive_list"]["properties"]
    assert not any("format" in t["properties"] for t in tools.values())


def test_a_person_saves_a_passkey_once_then_signs_in_with_it(served: dict[str, Any]) -> None:
    url = served["url"]
    browser, key = save_passkey(url, served["invites"]["alex"])
    assert browser("/")[1]["location"] == "/h/trip/" and page_data(browser("/h/trip/")[2])["signed"] == "alex"
    status, _, text = Browser(url)("/passkey/save-options", {"invite": served["invites"]["alex"]})
    assert status == 400 and "used" in text  # an invite saves one passkey
    fresh = Browser(url)
    assert sign_in(fresh, key)[0] == 200 and fresh("/")[1]["location"] == "/h/trip/"
    assert sign_in(Browser(url), key, verified=False)[0] == 400  # Touch ID or a PIN is required
    assert sign_in(Browser(url), SoftKey(url))[0] == 400  # a passkey it never saw
    assert Browser(url)("/passkey/sign-in-options", {}, origin="https://elsewhere.example")[0] == 403
    status, _, _ = fresh("/signout", form={"x": "1"})
    assert status == 303 and "Sign in" in fresh("/")[2]


def test_the_server_answers_at_its_public_host_only(served: dict[str, Any]) -> None:
    status, _, _ = Browser(served["url"])("/", host="attacker.example")
    assert status == 421


def test_an_agent_connects_through_oauth_and_reads_what_its_person_may(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    agent = connect(served, browser)
    status, text = call(served, "trip", agent["access_token"], "hive_list", topic="trip-notes/")
    assert status == 200 and "In trip" in text
    status, text = call(served, "trip", agent["access_token"], "hive_add", text="From an agent", topic="trip-notes/")
    assert "may read this hive, not change it" in text
    status, text = call(served, "trip", agent["access_token"], "hive_read", item="research-notes/", hive="research")
    assert "no hive named 'research'" in text and "secret" not in text  # nor named among those it may read
    raw = f"git+file://{served['root'] / 'research'}#research-notes/README.md"
    status, text = call(served, "trip", agent["access_token"], "hive_read", item=raw)
    assert "not one of the hives you can read" in text and "In research" not in text
    assert call(served, "research", agent["access_token"], "hive_list")[0] == 401  # a token for trip
    assert call(served, "nowhere", agent["access_token"], "hive_list")[0] == 401  # alike: not there, or not yours


def test_a_writer_writes_as_their_agent_and_grants_apply_at_the_next_call(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    agent = connect(served, browser)
    access.grant("trip", "alex", False, "write")
    status, text = call(served, "trip", agent["access_token"], "hive_add", text="From an agent", topic="trip-notes/")
    assert status == 200 and "From an agent" in text, text
    written = next((served["root"] / "trip" / "trip-notes").glob("from-an-agent*.md")).read_text()
    assert "test-agent/1@alex" in written
    access.revoke("trip", "alex", False)
    assert call(served, "trip", agent["access_token"], "hive_list")[0] == 401


def test_a_refresh_token_works_once_and_a_reused_one_disconnects_the_agent(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    agent = connect(served, browser)
    refresh = {"grant_type": "refresh_token", "refresh_token": agent["refresh_token"], "client_id": agent["client"]}
    status, _, text = agent["agent"]("/token", form=refresh, origin=None)
    assert status == 200, text
    renewed = json.loads(text)
    assert call(served, "trip", renewed["access_token"], "hive_list")[0] == 200
    assert agent["agent"]("/token", form=refresh, origin=None)[0] == 400  # the old one again: stolen, or replayed
    assert call(served, "trip", renewed["access_token"], "hive_list")[0] == 401  # its agent is disconnected


def test_an_agent_with_no_secret_revokes_its_access(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    agent = connect(served, browser)
    status, _, text = agent["agent"]("/revoke", form={"token": agent["refresh_token"], "client_id": agent["client"]}, origin=None)
    assert status == 200, text
    assert call(served, "trip", agent["access_token"], "hive_list")[0] == 401


def test_removing_a_person_or_disconnecting_an_agent_ends_its_calls(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    first, second = connect(served, browser), connect(served, browser)
    agents = access.agents("alex")
    status, _, text = browser("/api/agents", {"agent": agents[0].id})
    assert status == 200 and [a["id"] for a in json.loads(text)] == [agents[1].id] and len(access.agents("alex")) == 1
    assert browser("/api/agents", {"agent": agents[1].id}, origin="https://evil.example")[0] == 403
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    assert cyril("/api/agents", {"agent": agents[1].id})[0] == 404 and Browser(served["url"])("/api/agents")[0] == 401  # theirs only
    assert call(served, "trip", first["access_token"], "hive_list")[0] == 401
    access.remove("alex")
    assert call(served, "trip", second["access_token"], "hive_list")[0] == 401


def test_only_allowed_return_addresses_and_only_an_allow_from_the_page(served: dict[str, Any]) -> None:
    agent = Browser(served["url"])
    status, _, text = agent("/register", {"redirect_uris": ["https://evil.example/cb"], "client_name": "Claude",
                                          "token_endpoint_auth_method": "none"}, origin=None)
    assert status == 400 and "invalid_redirect_uri" in text
    served["access"].allow_redirect("agents.example.com")
    status, _, _ = agent("/register", {"redirect_uris": ["https://agents.example.com/cb"], "token_endpoint_auth_method": "none"}, origin=None)
    assert status == 201
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    status, _, _ = browser("/allow", form={"p": "forged", "check": "x", "answer": "allow"})
    assert status == 400


def test_a_hive_with_no_grant_is_not_there_for_that_person(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    with pytest.raises(AssertionError, match="Allow"):
        connect(served, browser, hive="secret")
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])  # an admin reaches every hive
    agent = connect(served, cyril, hive="secret")
    status, text = call(served, "secret", agent["access_token"], "hive_read", item="research-notes/", hive="research")
    assert status == 200 and "In research" in text


def test_it_does_not_start_without_an_admin(tmp_path: Path) -> None:
    from hive.core.store import HiveError

    with pytest.raises(HiveError, match="no admin"):
        Public("http://localhost:8800", Access(tmp_path / "a"))
    access = Access(tmp_path / "b")
    access.invite("cyril", admin=True)
    for bad in ("http://hive.example.com", "ftp://x", "https://hive.example.com/sub"):
        with pytest.raises(HiveError):
            Public(bad, access)
    assert hives.listed() == {}


def test_an_agent_writes_as_itself_for_its_person_never_as_someone(served: dict[str, Any]) -> None:
    served["access"].grant("trip", "alex", False, "write")
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    token = connect(served, browser)["access_token"]
    status, text = call(served, "trip", token, "hive_batch", operations=[{"op": "add", "args": {"text": "Batched", "topic": "trip-notes/"}}])
    assert status == 200 and "1 change" in text, text
    status, text = call(served, "trip", token, "hive_add", client="", text="Nameless", topic="trip-notes/")
    assert status == 200, text
    folder = served["root"] / "trip" / "trip-notes"
    assert "test-agent/1@alex" in next(folder.glob("batched*.md")).read_text()
    assert "agent/unknown@alex" in next(folder.glob("nameless*.md")).read_text()
    assert "human:" not in "".join(f.read_text() for f in folder.glob("[bn]a*.md"))


def test_no_hive_name_can_be_told_apart_without_signing_in(served: dict[str, Any]) -> None:
    agent = Browser(served["url"])
    for rest in ("/mcp", "", "/x"):
        there, nowhere = (agent(f"/h/{name}{rest}", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, origin=None) for name in ("trip", "nope"))
        assert there[0] == nowhere[0] and there[2].replace("trip", "nope") == nowhere[2], rest


def test_after_signing_in_only_this_server_s_own_pages(served: dict[str, Any]) -> None:
    browser = Browser(served["url"])
    for sent in ("/%09/evil.example", "//evil.example", "https://evil.example", "/\\evil.example"):
        assert 'data-next="/"' in browser("/signin?next=" + urllib.parse.quote(sent, safe=""))[2], sent
    assert 'data-next="/allow?p=abc.def"' in browser("/signin?next=" + urllib.parse.quote("/allow?p=abc.def", safe=""))[2]


def test_rotating_the_key_reaches_the_running_server(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    browser, key = save_passkey(served["url"], served["invites"]["cyril"])
    access.rotate()
    assert browser("/api/agents")[0] == 401  # the session signed with the old key
    assert sign_in(browser, key)[0] == 200 and browser("/api/agents")[0] == 200
    save_passkey(served["url"], access.invite("alex"))  # an invite signed with the new one


def test_an_agent_unused_for_a_month_connects_again_and_scopes_survive_a_refresh(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    agent = connect(served, browser, scope="hive")
    refresh = {"grant_type": "refresh_token", "refresh_token": agent["refresh_token"], "client_id": agent["client"], "scope": "hive"}
    status, _, text = agent["agent"]("/token", form=refresh, origin=None)
    assert status == 200, text
    refresh["refresh_token"] = json.loads(text)["refresh_token"]
    access.con.execute("UPDATE agent SET used = '2020-01-01T00:00:00Z'")
    assert agent["agent"]("/token", form=refresh, origin=None)[0] == 400 and access.agents() == []


def page_data(text: str) -> dict[str, Any]:
    return json.loads(text.split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0])


def test_a_hive_s_page_wants_a_person_signed_in_and_brings_them_back(served: dict[str, Any]) -> None:
    url = served["url"]
    status, headers, _ = Browser(url)("/h/trip/")
    assert status == 303 and headers["location"] == "/signin?next=" + urllib.parse.quote("/h/trip/", safe="")
    assert Browser(url)("/h/trip/api/graph")[0] == 401
    assert Browser(url)("/h/trip")[2] == "" and Browser(url)("/h/trip")[1]["location"] == "/h/trip/"
    signin = Browser(url)
    assert 'data-next="/h/trip/"' in signin("/signin?next=" + urllib.parse.quote("/h/trip/", safe=""))[2]
    for sent in ("/h/trip/../../evil", "/h//evil.example/", "/h/trip/api/act/add", "/h/trip/?x=//evil.example", "//h/trip/"):
        assert 'data-next="/"' in signin("/signin?next=" + urllib.parse.quote(sent, safe=""))[2], sent


def test_a_read_grant_shows_the_page_and_refuses_every_change(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    status, headers, text = browser("/h/trip/")
    assert status == 200 and "script-src 'self';" in headers["content-security-policy"]  # nothing inline runs
    data = page_data(text)
    assert data["readonly"] is True and data["public"] is True and data["path"] == ""
    assert [h["name"] for h in data["hives"]] == ["trip"] and all(h["path"] == "" for h in data["hives"])  # theirs only
    assert browser("/h/trip/api/graph")[0] == 200 and browser("/h/trip/api/history")[0] == 200
    for action in ("add", "edit", "delete", "undo"):
        status, _, text = browser(f"/h/trip/api/act/{action}", {"text": "From the page", "topic": "trip-notes/", "item": "trip-notes/"})
        assert status == 403 and "alex may read this hive, not change it" in text, action
    assert not list((served["root"] / "trip" / "trip-notes").glob("from-the-page*.md"))


def test_a_write_grant_changes_the_hive_as_the_person_from_this_site_only(served: dict[str, Any]) -> None:
    served["access"].grant("trip", "alex", False, "write")
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    assert page_data(browser("/h/trip/")[2])["readonly"] is False
    sent = {"text": "From the page", "topic": "trip-notes/"}
    assert browser("/h/trip/api/act/add", sent, origin="https://evil.example")[0] == 403
    assert browser("/h/trip/api/act/add", sent, origin=None)[0] == 403
    assert browser("/h/trip/api/act/add", sent, **{"sec-fetch-site": "cross-site"})[0] == 403
    status, _, text = browser("/h/trip/api/act/add", sent)
    assert status == 200, text
    written = next((served["root"] / "trip" / "trip-notes").glob("from-the-page*.md")).read_text()
    assert "human:alex" in written
    history = json.loads(browser("/h/trip/api/history")[2])
    assert history[0]["by"] == "You"


def test_a_hive_without_a_grant_looks_like_no_hive_on_the_page(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    for rest in ("/", "/api/graph", "/api/events"):
        there, nowhere = browser(f"/h/secret{rest}"), browser(f"/h/nope{rest}")
        assert there[0] == nowhere[0] == 404 and there[2].replace("secret", "nope") == nowhere[2], rest
    there, nowhere = (browser(f"/h/{name}/api/act/add", {"text": "x"}) for name in ("secret", "nope"))
    assert there[0] == nowhere[0] == 404 and there[2].replace("secret", "nope") == nowhere[2]


def test_what_reaches_past_one_hive_is_not_served_even_to_an_admin(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["cyril"])
    assert sorted(h["name"] for h in page_data(browser("/h/trip/")[2])["hives"]) == ["research", "secret", "trip"]
    for path in ("/api/server/restart", "/api/hives/add", "/api/hives/remove", "/h/trip/api/server/restart",
                 "/h/trip/api/hives/add", "/h/trip/api/sync", "/api/sync"):
        assert browser(path, {"name": "x", "path": "/tmp/x", "now": True})[0] == 404, path
    for path in ("/api/server", "/h/trip/api/sync", "/h/trip/api/server"):
        assert browser(path)[0] == 404, path
    assert hives.listed().keys() == {"trip", "research", "secret"}


def test_with_hive_serve_an_admin_syncs_a_hive_from_outside_and_no_one_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                            capsys: pytest.CaptureFixture[str]) -> None:
    running = _served(tmp_path, monkeypatch, capsys, hubs=True)
    served = next(running)
    admin, _ = save_passkey(served["url"], served["invites"]["cyril"])
    status, _, text = admin("/h/trip/api/sync")
    assert status == 200 and json.loads(text)["shared"] is False
    assert admin("/h/trip/api/sync", {"every": 300})[0] == 200
    reader, _ = save_passkey(served["url"], served["invites"]["alex"])
    assert reader("/h/trip/api/sync")[0] == 404 and reader("/h/trip/api/sync", {"now": True})[0] in (403, 404)
    next(running, None)


def test_revoking_a_grant_ends_the_page_and_its_stream_at_once(served: dict[str, Any]) -> None:
    from hive.model import verbs

    access: Access = served["access"]
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    assert browser("/h/trip/api/graph")[0] == 200
    request = urllib.request.Request(served["url"] + "/h/trip/api/events", headers={"cookie": f"hive={browser.cookies['hive']}"})
    with urllib.request.urlopen(request, timeout=10) as stream:
        assert stream.readline().startswith(b"event: hello")
        access.revoke("trip", "alex", False)
        assert browser("/h/trip/api/graph")[0] == 404 and browser("/h/trip/")[0] == 404
        verbs.add(served["root"] / "trip", "After the revoke", topic="trip-notes/")
        rest = stream.read()  # the next event is not sent: the stream ends
    assert b"After the revoke" not in rest and b"event: commit" not in rest


def test_signed_in_the_address_opens_the_hive_opened_last(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    access.grant("research", "alex", False, "write")
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    assert browser("/")[0] == 303 and browser("/")[1]["location"] == "/h/trip/"  # none opened yet: the first
    assert browser("/h/research/")[0] == 200
    assert browser("/h/trip/api/graph")[0] == 200 and browser.cookies["hive-last"] == "research"  # the page only
    assert browser("/")[1]["location"] == "/h/research/"
    browser.cookies["hive-last"] = "secret"  # not theirs: the first again
    assert browser("/")[1]["location"] == "/h/trip/"
    access.revoke("trip", "alex", False)
    access.revoke("research", "alex", False)
    status, _, text = browser("/")
    assert status == 200 and "No hive is shared with you yet: ask an admin." in text and "Sign out" in text


def test_the_hive_page_from_outside_says_who_is_signed_in(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    data = page_data(browser("/h/trip/")[2])
    assert data["signed"] == "alex" and data["outside"] == served["url"] and data["manage"] is False
    assert b"DATA.signed" in urllib.request.urlopen(served["url"] + "/static/page.js", timeout=5).read()
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    assert page_data(cyril("/h/trip/")[2])["manage"] is True


# ── hive serve --public: one process, two listeners ──────────────────────────


def _free_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def both(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Iterator[dict[str, Any]]:
    from hive.web import server as web
    from hive.web import service

    three_hives(tmp_path, monkeypatch, capsys)
    access = Access()
    invite = access.invite("cyril", admin=True)
    public_port = _free_port()
    url = f"http://localhost:{public_port}"
    servers = web.listeners(tmp_path / "trip", 0, public=url, public_port=public_port, interval=0.1)
    thread = threading.Thread(target=web.run, args=(servers,), daemon=True)
    thread.start()
    while not all(one.started for one, _ in servers):
        time.sleep(0.02)
    local = f"http://127.0.0.1:{servers[0][1].getsockname()[1]}"
    yield {"url": url, "local": local, "token": service.token(), "invite": invite, "servers": servers, "thread": thread}
    servers[0][0].should_exit = True
    thread.join(10)


def test_hive_serve_public_serves_the_page_here_and_the_hives_from_outside_in_one_process(both: dict[str, Any]) -> None:
    local, token = Browser(both["local"]), both["token"]
    bearer = {"authorization": f"Bearer {token}"}
    status, _, text = local("/", **bearer)
    assert status == 200 and page_data(text)["outside"] == both["url"] and "signed" not in page_data(text)
    assert page_data(local("/h/research/", **bearer)[2])["outside"] == both["url"]
    assert local("/api/server", **bearer)[0] == 200 and local("/")[0] == 401
    outside, _ = save_passkey(both["url"], both["invite"])
    data = page_data(outside("/h/trip/")[2])
    assert data["signed"] == "cyril" and data["outside"] == both["url"] and data["public"] is True
    assert outside("/")[0] == 303 and outside("/h/trip/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, origin=None)[0] == 401


def test_the_listener_from_outside_never_takes_the_token_nor_serves_what_reaches_past_a_hive(both: dict[str, Any]) -> None:
    token, port = both["token"], both["local"].rsplit(":", 1)[1]
    stranger = Browser(both["url"])
    for given in ({"authorization": f"Bearer {token}"}, {"cookie": f"hive_token_{port}={token}"}):
        assert stranger("/h/trip/api/graph", **given)[0] == 401
        assert stranger("/h/trip/api/act/add", {"text": "x", "topic": "t/"}, **given)[0] == 401
        assert stranger("/h/trip/", **given)[0] == 303
    status, headers, _ = stranger(f"/h/trip/?token={token}")
    assert status == 303 and headers["location"].startswith("/signin") and not stranger.cookies
    admin, _ = save_passkey(both["url"], both["invite"])
    for path in ("/api/server/restart", "/api/hives/add", "/api/sync", "/h/trip/api/server/restart"):
        assert admin(path, {"name": "x", "path": "/tmp/x", "now": True}, authorization=f"Bearer {token}")[0] == 404, path
    assert admin("/h/trip/api/sync", {"now": True})[0] == 200  # a hive's Sync: an admin's, from outside too
    assert admin("/api/server", authorization=f"Bearer {token}")[0] == 404
    assert stranger("/", host=f"127.0.0.1:{port}")[0] == 421  # the local address is not served there


def test_the_listener_from_outside_listens_where_it_is_told(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    from hive.web import server as web

    three_hives(tmp_path, monkeypatch, capsys)
    Access().invite("cyril", admin=True)
    servers = web.listeners(tmp_path / "trip", 0, public="http://localhost:9", public_port=0, public_host="0.0.0.0")
    try:
        assert servers[0][1].getsockname()[0] == "127.0.0.1" and servers[1][1].getsockname()[0] == "0.0.0.0"
    finally:
        for _, sock in servers:
            sock.close()


def test_when_one_listener_stops_the_other_does(both: dict[str, Any]) -> None:
    public, _ = both["servers"][1]
    public.should_exit = True
    both["thread"].join(10)
    assert not both["thread"].is_alive() and both["servers"][0][0].should_exit


# ── Manage: /api/access, for admins from outside, for the token's holder here ──

ACTIONS = ("invite", "remove", "admin", "group", "grant", "revoke", "disconnect", "new-key", "new-hive", "github", "clone", "rename", "limit", "new-tools", "remove-tools", "tools-of", "tools-for", "about")


def stale(served: dict[str, Any], browser: Browser, name: str = "cyril") -> None:
    """The browser's session, its passkey used 10 minutes ago."""
    access: Access = served["access"]
    person = access.person(name)
    assert person is not None
    browser.cookies["hive"] = tokens.sign(access.secret, "session", 3600, p=name, g=person.gen, t=int(time.time()) - 600)


def confirm(browser: Browser, key: SoftKey) -> tuple[int, str]:
    asked = json.loads(browser("/passkey/confirm-options", {})[2])
    status, _, text = browser("/passkey/confirm", {"ticket": asked["ticket"], "credential": key.get(asked["options"])})
    return status, text


def manage(browser: Browser, action: str, **body: Any) -> tuple[int, dict[str, Any]]:
    status, _, text = browser(f"/api/access/{action}", body)
    return status, json.loads(text) if text.startswith("{") else {"text": text}


def test_manage_is_not_there_for_anyone_but_an_admin(served: dict[str, Any]) -> None:
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    nowhere = alex("/nowhere")
    assert alex("/api/access")[:1] == nowhere[:1] == (404,) and alex("/api/access")[2] == nowhere[2]
    for action in ACTIONS:
        assert alex(f"/api/access/{action}", {"name": "alex", "words": "reset", "sure": True})[0] == 404, action
    stranger = Browser(served["url"])
    assert stranger("/api/access")[0] == 404 and all(stranger(f"/api/access/{a}", {"name": "x"})[0] == 404 for a in ACTIONS)
    assert served["access"].person("alex").admin is False  # type: ignore[union-attr]
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    state = json.loads(cyril("/api/access")[2])
    assert state["me"] == "cyril" and state["newHive"] is False and [h["name"] for h in state["hives"]] == ["trip", "research", "secret"]
    assert {"who": "alex", "group": False, "level": "read"} in state["hives"][0]["grants"]
    assert str(served["root"]) not in json.dumps(state)  # no folder of the server
    assert cyril("/api/access/nope", {})[0] == 404


def test_an_admin_invites_and_the_link_is_told_once_and_works(served: dict[str, Any]) -> None:
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    status, made = manage(cyril, "invite", name="sam")
    assert status == 200 and made["link"].startswith(served["url"] + "/invite#") and made["expires"] > time.time() + 800
    token = made["link"].split("#", 1)[1]
    state = cyril("/api/access")[2]
    assert token not in state and {"name": "sam", "admin": False, "passkeys": 0, "keys": [], "grants": [], "tools": [], "agents": 0} in json.loads(state)["people"]
    save_passkey(served["url"], token)
    assert Browser(served["url"])("/passkey/save-options", {"invite": token})[0] == 400  # once
    assert manage(cyril, "invite", name="../x")[0] == 400


def test_a_passkey_added_for_a_named_device_says_where_it_lives_and_what_saved_it(served: dict[str, Any]) -> None:
    url, apple = served["url"], "fbfc3007-154e-4ecc-8c0b-6e020557d7bd"
    cyril, _ = save_passkey(url, served["invites"]["cyril"])
    status, made = manage(cyril, "invite", name="cyril", device="iPhone")  # a passkey just used: no need to confirm
    assert status == 200 and made["device"] == "iPhone"
    token = made["link"].split("#", 1)[1]
    assert json.loads(unb64(token.split(".")[0]))["d"] == "iPhone"  # the page the link opens names the device
    phone = SoftKey(url, uuid.UUID(apple).bytes, synced=True)
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"
    save_passkey(url, token, phone, **{"user-agent": iphone})
    state = json.loads(cyril("/api/access")[2])
    laptop, mine = sorted(next(p for p in state["people"] if p["name"] == "cyril")["keys"], key=lambda k: k["device"])
    assert (laptop["device"], laptop["provider"], laptop["icon"], laptop["synced"]) == ("", "", "", False)
    assert (mine["device"], mine["provider"], mine["icon"], mine["synced"], mine["savedFrom"]) == (
        "iPhone", "Apple Passwords", apple, True, "Safari on iPhone")
    assert list(state["providers"]) == [apple] and state["providers"][apple]["dark"].startswith("data:image/svg+xml;base64,")
    assert manage(cyril, "rename", name="cyril", passkey=mine["id"], device="Cyril's iPhone")[0] == 200
    assert [k["device"] for k in served["access"].passkeys("cyril")] == ["", "Cyril's iPhone"]  # in the order they were saved
    assert manage(cyril, "rename", name="cyril", passkey=mine["id"], device="x" * 41)[0] == 400
    assert manage(cyril, "rename", name="alex", passkey=mine["id"], device="mine")[0] == 400
    assert manage(cyril, "invite", name="cyril", device="x" * 41)[0] == 400


def test_an_admin_grants_switches_and_revokes_and_makes_groups(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    access.invite("sam")
    assert manage(cyril, "grant", hive="research", who="person:alex", level="read")[0] == 200
    assert access.level("alex", "research") == "read"
    assert manage(cyril, "grant", hive="research", who="person:alex", level="write")[0] == 200
    assert access.level("alex", "research") == "write"
    assert manage(cyril, "revoke", hive="research", who="person:alex")[0] == 200 and access.level("alex", "research") is None
    assert manage(cyril, "grant", hive="nope", who="person:alex", level="read")[0] == 400
    assert manage(cyril, "grant", hive="trip", who="person:alex", level="admin")[0] == 400
    assert manage(cyril, "grant", hive="trip", who="alex", level="read")[0] == 400
    assert manage(cyril, "group", name="family", members=["alex", "sam"], new=True)[0] == 200
    status, said = manage(cyril, "group", name="family", members=["alex"], new=True)
    assert status == 400 and "already" in said["error"]
    assert manage(cyril, "group", name="empty", members=[], new=True)[0] == 400
    assert manage(cyril, "grant", hive="secret", who="group:family", level="write")[0] == 200
    assert access.level("sam", "secret") == "write"
    assert manage(cyril, "group", name="family", members=["alex"])[0] == 200 and access.level("sam", "secret") is None
    state = json.loads(cyril("/api/access")[2])
    assert {"name": "family", "members": ["alex"], "grants": [{"hive": "secret", "level": "write"}], "tools": []} in state["groups"]


def test_an_admin_disconnects_any_agent(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    agent = connect(served, alex)
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    state = json.loads(cyril("/api/access")[2])
    assert [(a["name"], a["person"], a["hive"]) for a in state["agents"]] == [("Test agent", "alex", "trip")] and state["hives"][0]["agents"] == 1
    status, _ = manage(cyril, "disconnect", agent=access.agents()[0].id)
    assert status == 200 and access.agents() == [] and call(served, "trip", agent["access_token"], "hive_list")[0] == 401
    assert manage(cyril, "disconnect", agent="nope")[0] == 400


def test_removing_and_making_an_admin_want_a_passkey_used_in_the_last_minutes(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    _, alex_key = save_passkey(served["url"], served["invites"]["alex"])
    cyril, key = save_passkey(served["url"], served["invites"]["cyril"])
    stale(served, cyril)
    for action, body in (("remove", {"name": "alex"}), ("admin", {"name": "alex", "admin": True}),
                         ("invite", {"name": "sam", "admin": True}), ("new-key", {"words": "reset"})):
        status, said = manage(cyril, action, **body, sure=True)  # from outside, only a passkey says it
        assert status == 403 and said == {"error": "Confirm it is you", "confirm": "passkey"}, action
    assert access.person("alex").admin is False and access.person("sam") is None  # type: ignore[union-attr]
    assert manage(cyril, "invite", name="sam")[0] == 200  # not an admin: no need
    assert confirm(cyril, alex_key)[0] == 400  # someone else's passkey
    assert confirm(cyril, key)[0] == 200
    assert manage(cyril, "admin", name="alex", admin=True)[0] == 200 and access.person("alex").admin  # type: ignore[union-attr]
    assert manage(cyril, "admin", name="alex", admin=False)[0] == 200
    assert manage(cyril, "remove", name="alex")[0] == 200 and access.person("alex") is None


def test_a_new_passkey_for_someone_there_already_or_taking_admin_away_wants_a_fresh_passkey(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    save_passkey(served["url"], served["invites"]["alex"])
    access.invite("dana", admin=True)
    cyril, key = save_passkey(served["url"], served["invites"]["cyril"])
    stale(served, cyril)
    for action, body in (("invite", {"name": "cyril"}), ("invite", {"name": "alex"}), ("invite", {"name": "dana"}),
                         ("admin", {"name": "dana", "admin": False})):
        assert manage(cyril, action, **body)[0] == 403, body
    assert access.person("dana").admin  # type: ignore[union-attr]
    assert confirm(cyril, key)[0] == 200
    assert manage(cyril, "invite", name="alex")[0] == 200 and manage(cyril, "admin", name="dana", admin=False)[0] == 200


def test_signing_out_ends_the_session_even_where_it_was_copied(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    copied = Browser(served["url"])
    copied.cookies = dict(browser.cookies)
    assert copied("/h/trip/")[0] == 200
    assert browser("/signout", form={"x": "1"})[0] == 303
    assert copied("/h/trip/")[0] in (302, 303)


def test_a_body_too_large_is_refused_before_it_is_read(served: dict[str, Any]) -> None:
    import http.client

    sent = http.client.HTTPConnection(*urllib.parse.urlsplit(served["url"]).netloc.split(":"), timeout=10)
    sent.putrequest("POST", "/passkey/sign-in-options")
    sent.putheader("content-length", str(2 * 1024 * 1024))
    sent.putheader("origin", served["url"])
    sent.endheaders()  # the body never comes: the answer must not wait for it
    assert sent.getresponse().status == 413


def test_manage_takes_json_only(served: dict[str, Any]) -> None:
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    request = urllib.request.Request(served["url"] + "/api/access/invite", b'{"name": "sam"}',
                                     {"cookie": f"hive={cyril.cookies['hive']}", "origin": served["url"], "content-type": "text/plain"})
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(request, timeout=10)
    assert refused.value.code == 415 and served["access"].person("sam") is None


def test_return_addresses_are_https_or_this_machine_and_hosts_match_exactly(served: dict[str, Any]) -> None:
    agent = Browser(served["url"])
    served["access"].allow_redirect("agents.example.com")
    for uri in ("http://claude.ai/cb", "javascript://claude.ai/%0aalert(1)", "evilapp://localhost/cb",
                "https://evil.agents.example.com/cb", "https://evil.claude.ai/cb"):
        status, _, text = agent("/register", {"redirect_uris": [uri], "token_endpoint_auth_method": "none"}, origin=None)
        assert status == 400 and "invalid_redirect_uri" in text, uri
    for uri in ("https://claude.ai/cb", "http://localhost:5555/cb", "http://127.0.0.1:5555/cb", "https://agents.example.com/cb"):
        assert agent("/register", {"redirect_uris": [uri], "token_endpoint_auth_method": "none"}, origin=None)[0] == 201, uri


def test_the_allow_page_shows_a_short_name_and_the_host_as_the_network_knows_it() -> None:
    from hive.access.public import _ascii_host, _short

    assert len(_short("Claude " * 40)) == 60 and _short("a\n  b") == "a b"
    assert _ascii_host("clаude.ai") == "xn--clude-5ve.ai" and _ascii_host("claude.ai") == "claude.ai"


def test_an_admin_removes_one_passkey_with_a_fresh_passkey_and_its_device_is_out(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    phone, phone_key = save_passkey(served["url"], served["invites"]["alex"])
    assert manage(Browser(served["url"]), "forget", name="alex", passkey="x")[0] == 404
    cyril, key = save_passkey(served["url"], served["invites"]["cyril"])
    keys = json.loads(cyril("/api/access")[2])["people"][0]["keys"]
    assert manage(cyril, "forget", name="alex", passkey=keys[0]["id"])[0] == 400  # the only one
    laptop, _ = save_passkey(served["url"], access.invite("alex"))
    first = {"id": b64(phone_key.id)}
    assert first["id"] in [k["id"] for k in next(p for p in json.loads(cyril("/api/access")[2])["people"] if p["name"] == "alex")["keys"]]
    stale(served, cyril)
    assert manage(cyril, "forget", name="alex", passkey=first["id"])[0] == 403
    assert confirm(cyril, key)[0] == 200
    assert manage(cyril, "forget", name="alex", passkey=first["id"])[0] == 200
    assert phone("/h/trip/")[0] in (302, 303) and laptop("/h/trip/")[0] in (302, 303)  # signed out everywhere
    assert sign_in(phone, phone_key)[0] == 400


def test_no_one_removes_themselves_nor_the_last_admin(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    status, said = manage(cyril, "remove", name="cyril")
    assert status == 400 and "yourself" in said["error"]
    status, said = manage(cyril, "admin", name="cyril", admin=False)
    assert status == 400 and "last admin" in said["error"] and access.person("cyril").admin  # type: ignore[union-attr]
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    access.set_admin("alex", True)
    assert manage(alex, "admin", name="cyril", admin=False)[0] == 200
    status, said = manage(alex, "remove", name="alex")
    assert status == 400 and "yourself" in said["error"]
    assert manage(alex, "admin", name="alex", admin=False)[0] == 400


def test_a_new_key_wants_the_words_typed_and_a_fresh_passkey(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    cyril, key = save_passkey(served["url"], served["invites"]["cyril"])
    before = access.secret
    for words in ("", "Reset", "reset ", "new key"):
        status, said = manage(cyril, "new-key", words=words)
        assert status == 400 and said["error"] == 'Type "reset" to go on.', words
    stale(served, cyril)
    assert manage(cyril, "new-key", words="reset")[0] == 403 and access.secret == before
    assert confirm(cyril, key)[0] == 200
    assert manage(cyril, "new-key", words="reset")[0] == 200 and access.secret != before
    assert cyril("/api/access")[0] == 200  # still signed in, with the new key
    assert alex("/api/agents")[0] == 401  # everyone else signs in again


def test_a_new_hive_is_made_in_the_hives_folder_and_served_at_once(making: dict[str, Any]) -> None:
    cyril, _ = save_passkey(making["url"], making["invites"]["cyril"])
    assert json.loads(cyril("/api/access")[2])["newHive"] is True
    for bad in ("../evil", "/tmp/evil", "a/b", "x", "", "-x", "trip"):
        status, said = manage(cyril, "new-hive", name=bad)
        assert status == 400 and str(making["root"]) not in said["error"], bad
    (making["root"] / "made" / "taken").mkdir()
    status, said = manage(cyril, "new-hive", name="taken")
    assert status == 400 and "A folder named taken is there already" in said["error"]
    assert not (making["root"] / "evil").exists() and not (making["root"] / "made" / "trip").exists()
    status, said = manage(cyril, "new-hive", name="garden", about="Beds, seeds and what grew.")
    assert status == 200, said
    where = making["root"] / "made" / "garden"
    assert about(where) == "Beds, seeds and what grew."
    assert manage(cyril, "about", name="garden", about="Beds and seeds.") == (200, {"done": "garden"}) and about(where) == "Beds and seeds."
    assert manage(cyril, "about", name="garden", about=" ")[0] == 400 and manage(cyril, "about", name="nope", about="x")[0] == 400
    assert next(h for h in json.loads(cyril("/api/access")[2])["hives"] if h["name"] == "garden")["about"] == "Beds and seeds."
    assert hives.listed()["garden"] == where and (where / "index.md").is_file() and (where / ".git").is_dir()
    assert cyril("/h/garden/")[0] == 200 and "garden" in [h["name"] for h in json.loads(cyril("/api/access")[2])["hives"]]
    agent = connect(making, cyril, hive="garden")
    status, text = call(making, "garden", agent["access_token"], "hive_add", text="Seeds", topic="beds/")
    assert status == 200 and "Seeds" in text, text


def test_without_a_hives_folder_no_hive_is_made_from_outside(served: dict[str, Any]) -> None:
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    status, said = manage(cyril, "new-hive", name="garden")
    assert status == 400 and "--hives-folder" in said["error"] and "garden" not in hives.listed()


def test_manage_takes_changes_from_this_site_only(served: dict[str, Any]) -> None:
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    for action in ACTIONS:
        body = {"name": "sam", "words": "reset"}
        assert cyril(f"/api/access/{action}", body, origin="https://evil.example")[0] == 403, action
        assert cyril(f"/api/access/{action}", body, origin=None)[0] == 403, action
        assert cyril(f"/api/access/{action}", body, **{"sec-fetch-site": "cross-site"})[0] == 403, action
    assert served["access"].person("sam") is None


def test_a_hive_listed_again_elsewhere_is_served_from_there_to_agents(served: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
                                                                     capsys: pytest.CaptureFixture[str]) -> None:
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    token = connect(served, cyril)["access_token"]
    assert "In trip" in call(served, "trip", token, "hive_list", topic="trip-notes/")[1]
    other = served["root"] / "elsewhere"
    monkeypatch.setenv("HIVE_HOME", str(other))
    assert main(["init"]) == 0 and main(["add", "Somewhere else", "else-notes/"]) == 0
    assert main(["hives", "remove", "trip"]) == 0
    assert call(served, "trip", token, "hive_list")[0] == 401  # off the list: not there
    assert main(["hives", "add", "trip", str(other)]) == 0
    capsys.readouterr()
    status, text = call(served, "trip", token, "hive_list", topic="else-notes/")
    assert status == 200 and "Somewhere else" in text and "In trip" not in text


def test_manage_on_this_machine_takes_the_token_and_asks_a_plain_yes(both: dict[str, Any]) -> None:
    from hive.access.store import Access as Store

    local, bearer = Browser(both["local"]), {"authorization": f"Bearer {both['token']}"}
    assert page_data(local("/", **bearer)[2])["manage"] is True
    assert local("/api/access")[0] == 401  # the token, or nothing
    state = json.loads(local("/api/access", **bearer)[2])
    assert state["me"] == "" and [p["name"] for p in state["people"]] == ["cyril"]
    status, said = (lambda r: (r[0], json.loads(r[2])))(local("/api/access/invite", {"name": "sam", "admin": True}, **bearer))
    assert status == 403 and said == {"error": "Make sam an admin? They can manage everything.", "confirm": "ask"}
    assert local("/api/access/invite", {"name": "sam", "admin": True, "sure": True}, **bearer)[0] == 200
    assert Store().person("sam").admin  # type: ignore[union-attr]
    assert local("/api/access/remove", {"name": "sam"}, origin="https://evil.example", **bearer)[0] == 403
    assert local("/api/access/remove", {"name": "sam", "sure": True}, **bearer)[0] == 200
    assert local("/api/access/remove", {"name": "cyril", "sure": True}, **bearer)[0] == 400  # the last admin
    said = json.loads(local("/api/access/new-tools", {"name": "scratch", "command": " ".join(SCRATCH), "run": "isolated"}, **bearer)[2])
    assert said == {"done": "scratch"} and toolbox.listed()["scratch"] == toolbox.Box("scratch", tuple(SCRATCH), "isolated")
    assert json.loads(local("/api/access", **bearer)[2])["addTools"] is True
    assert local("/api/access/edit-tools", {"name": "scratch", "command": " ".join(SCRATCH)}, **bearer)[0] == 400  # how it runs: said
    assert local("/api/access/edit-tools", {"name": "scratch", "command": " ".join(SCRATCH), "run": "shared"}, **bearer)[0] == 200
    assert toolbox.listed()["scratch"] == toolbox.Box("scratch", tuple(SCRATCH), "shared")  # changed, as given
    assert local("/api/access/edit-tools", {"name": "nothing", "command": "x"}, **bearer)[0] == 400
    status, said = (lambda r: (r[0], json.loads(r[2])))(local("/api/access/tools-for", {"name": "scratch", "who": "person:cyril"}, **bearer))
    assert status == 403 and said["error"] == "Let cyril use scratch? It runs on this machine."
    outside = Browser(both["url"])  # the listener from outside never takes the token
    assert outside("/api/access", **bearer)[0] == 404 and outside("/api/access/invite", {"name": "x"}, **bearer)[0] == 404


def test_without_public_there_is_no_manage_here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from hive.web import server as web
    from hive.web import service

    three_hives(tmp_path, monkeypatch, capsys)
    servers = web.listeners(tmp_path / "trip", 0)
    thread = threading.Thread(target=web.run, args=(servers,), daemon=True)
    thread.start()
    while not all(one.started for one, _ in servers):
        time.sleep(0.02)
    local, bearer = Browser(f"http://127.0.0.1:{servers[0][1].getsockname()[1]}"), {"authorization": f"Bearer {service.token()}"}
    assert "manage" not in page_data(local("/", **bearer)[2]) and local("/api/access", **bearer)[0] == 404
    servers[0][0].should_exit = True
    thread.join(10)


def test_a_hive_listed_after_the_start_is_served_here_and_from_outside(both: dict[str, Any], tmp_path: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_HOME", str(tmp_path / "later"))
    assert main(["init"]) == 0 and main(["hives", "add", "later", str(tmp_path / "later")]) == 0
    local = Browser(both["local"])
    assert local("/h/later/", authorization=f"Bearer {both['token']}")[0] == 200
    outside, _ = save_passkey(both["url"], both["invite"])
    assert outside("/h/later/")[0] == 200 and "later" in [h["name"] for h in page_data(outside("/h/trip/")[2])["hives"]]


# ── one address for every hive (URL/mcp) ─────────────────────────────────────

def test_one_address_reaches_every_hive_its_person_does_and_a_note_is_written_where_it_is_named(served: dict[str, Any]) -> None:
    from hive.core.store import describe

    access: Access = served["access"]
    access.grant("research", "alex", False, "write")  # alex: trip to read, research to change; secret not at all
    describe(served["root"] / "research", "Literature notes on folding. Not plans.")
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    pending = tokens.sign(access.secret, "pending", 60, c="x", h="*", r="http://localhost:9999/cb", e=True, x="", s="", sc=[])
    page = alex("/allow?p=" + pending)[2]
    assert 'name="hive:trip" value="read" checked><svg class="lv-read"' in page and "trip\" value=\"write\"" not in page  # never more than alex
    assert 'name="hive:research" value="write" checked><svg class="lv-write"' in page and "secret" not in page
    assert "Literature notes on folding" in page
    token = connect(served, alex, "*")["access_token"]
    _, hello, listed = ask(served, "*", token, "tools/list", {})
    assert "hive_context gives each hive" in hello["instructions"]
    schemas = {t["name"]: t["inputSchema"]["properties"] for t in listed["tools"]}
    assert schemas["hive_list"]["hive"]["enum"] == ["trip", "research"] and "hive" not in schemas["hive_add"]  # one to change: no choice
    said = call(served, "*", token, "hive_context")[1]
    assert "research  can read and write  Literature notes on folding. Not plans." in said and "trip      can read" in said
    assert "In trip:" in said and "In research:" in said and "secret" not in said
    assert said.count("Hive is a memory that you share") == 1 and len(said) <= context.BRIEF  # told once, one budget
    added = call(served, "*", token, "hive_add", text="Folds come in three kinds", topic="papers/", source="a review")[1]
    assert added.startswith("In research:\nNew topic papers/\nFinding") and "change " in added
    found = re.search(r"\[([0-9a-f]{4,8})\]", added)
    assert found and call(served, "*", token, "hive_read", item=found[1])[1].startswith("In research:\nFolds come")  # its id names its hive
    assert call(served, "*", token, "hive_read", item=found[1], about="three kinds")[1].startswith("In research:\nAbout three kinds")
    searched = call(served, "*", token, "hive_context", about="three kinds")[1]
    assert searched.count("From the hive, best match first") == 1 and "In research:\nAbout three kinds" in searched
    assert call(served, "*", token, "hive_add", text="No", topic="plans/", hive="trip")[1] == "error: alex may read trip, not change it"
    assert call(served, "*", token, "hive_list", hive="secret")[1].startswith("error: no hive named secret for you")
    assert call(served, "*", token, "hive_read", item="research:papers/")[1].startswith("In research:")
    access.grant("trip", "alex", False, "write")  # alex may change trip now; the assistant given Read stays at read
    assert call(served, "*", token, "hive_add", text="No", topic="plans/", hive="trip")[1] == "error: alex may read trip, not change it"
    token = connect(served, alex, "*")["access_token"]  # one given both: it asks which
    assert call(served, "*", token, "hive_add", text="Book the ferry", topic="plans/")[1] == "error: which hive? hive= one of: trip, research"
    assert call(served, "*", token, "hive_add", text="Book the ferry", topic="plans/", hive="trip")[1].startswith("In trip:")
    held = connect(served, alex, "*", choose={"hive:trip": "off", "hive:research": "read"})["access_token"]  # the assistant: less
    assert call(served, "*", held, "hive_list", hive="trip")[1].startswith("error: no hive named trip for you")
    assert call(served, "*", held, "hive_add", text="No", topic="x/")[1] == "error: no hive you may change"
    assert sorted(a.said for a in access.agents() if a.hive == "*" and a.only) == ["trip: none; research: read only", "trip: read only"]
    assert call(served, "trip", token, "hive_list")[0] == 401  # a token for the one address is not a hive's own


def test_at_the_one_address_answers_keep_their_budget_their_warnings_and_their_hive(served: dict[str, Any]) -> None:
    from hive.core import git
    from hive.model import verbs

    access: Access = served["access"]
    access.grant("research", "alex", False, "write")
    research, trip = served["root"] / "research", served["root"] / "trip"
    for hive in (research, trip):
        for n in range(25):
            verbs.add(hive, f"Ferry {n}: the harbour ferry leaves at {n % 12 + 6}:00 " + "and it crosses the bay in calm water " * 40,
                      topic="ferries/", sources=["timetable"], new=True)
    base = verbs.add(research, "The harbour ferry fare is 300 yen.", topic="fares/", sources=["the port"], new=True).node
    built = verbs.add(research, "Pay the harbour ferry in cash.\n\nThe harbour ferry takes cash only.", topic="fares/",
                      based_on=[base.address], new=True).node
    verbs.edit(research, base.address, "The harbour ferry fare is 400 yen.")
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    token = connect(served, alex, "*")["access_token"]
    one = lambda tool, **args: call(served, "*", token, tool, **args)[1]  # noqa: E731

    for scope in ({"hive": "research"}, {}):  # one hive, and every hive it reads within one budget
        brief, whole = one("hive_context", about="harbour ferry", **scope), one("hive_context", about="harbour ferry", full=True, **scope)
        assert len(brief) <= context.BRIEF < len(whole) <= context.BUDGET and brief.endswith(")") and whole.endswith(")")
        assert 'full=true, hive="research"): more of each' in brief and "full=true" not in whole
        found = re.search(r'hive_read\(item="(\w+)", about="([^"]+)", hive="(research|trip)"\)', brief)
        assert found and "1 of 1 note say it" in one("hive_read", item=found[1], about=found[2], hive=found[3])
    named = Names(iter_nodes(research)).ids[built.address]
    said = one("hive_read", item=named, about="cash")  # its id names its hive; what a full read warns of, first
    assert said.startswith("In research:\nAbout cash in [") and said.index("Based on") < said.index("takes cash only")
    asked = one("hive_read", item=named, about="What do we know about cash fares?")
    assert "0 of 1 note say it" in asked and f'hive_read(item="{named}", about="cash", hive="research") finds cash' in asked
    assert one("hive_read", item=[named, "fff9"]).startswith("In research:\nRead 1 of 2. Missing: fff9.\n\n")
    twice = one("hive_read", item=[named, f"[{named}]", f"research:{named}"])  # one note, named three ways: read once
    assert twice.startswith("In research:\n! Pay the harbour ferry in cash") and twice.count("takes cash only") == 1
    for hive in (trip, research):  # the same note in two hives: the same id, and which one is still asked
        verbs.add(hive, "The ferry leaves at seven", topic="both/", sources=["the port"])
    both = Names(iter_nodes(trip)).ids["both/the-ferry-leaves-at-seven"]
    assert one("hive_read", item=[both, both]).startswith(f"error: [{both}] is in trip and research: name the hive with it")

    head = git.head(research)
    refused = one("hive_batch", operations=[{"op": "add", "args": {"text": "Go", "topic": "x/"}}], revision="0123abcd", hive="research")
    assert refused.startswith("error: hive_batch has no revision=. Nothing was done.") and git.head(research) == head
    assert one("hive_add", text="Go", topic="x/", key="k", hive="research").startswith("error: hive_add has no key=. Nothing")
    assert git.head(research) == head
    assert one("hive_list", hive="research", colour="red").startswith("(hive_list has no colour=: left out.")  # a read goes on


def test_at_the_one_address_a_read_of_many_parts_comes_in_pages_that_keep_their_hive(served: dict[str, Any]) -> None:
    from hive.model import verbs
    from hive.views import inside

    served["access"].grant("research", "alex", False, "write")
    research = served["root"] / "research"
    for n in range(25):
        verbs.add(research, f"Ferry {n}: the harbour ferry leaves at {n % 12 + 6}:00. " + "It crosses the bay in calm water. " * 60,
                  topic="ferries/", sources=["timetable"], new=True)
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    token = connect(served, alex, "*")["access_token"]
    asked: dict[str, Any] | None = {"item": "ferries/", "about": "harbour ferry", "hive": "research"}
    pages = []
    while asked is not None and len(pages) < 30:
        pages.append(call(served, "*", token, "hive_read", **asked)[1])
        found = re.search(r"Next: hive_read\((.*?)\)\.[ )]", pages[-1])
        asked = {k: json.loads(v) for k, v in re.findall(r'(\w+)=("(?:[^"\\]|\\.)*"|\w+)', found[1])} if found else None
    assert len(pages) > 2 and all(len(said) <= inside.READ and said.startswith("In research:\nAbout harbour ferry in ferries/: 25 of 25")
                                  for said in pages)
    assert 'hive="research", page=2)' in pages[0] and "The last page. Long parts are cut" in pages[-1]
    assert sum(said.count(" Ferry ") for said in pages) == 25  # each note once, here a part each
    ids = re.findall(r"\[([0-9a-f]{4})\]", pages[0])[:3]
    several = call(served, "*", token, "hive_read", item=[*ids, "fff9"])[1]  # several, whole, one budget, the missing first
    assert several.startswith("In research:\nRead 3 of 4. Missing: fff9.") and len(several) <= inside.READ


def test_assistants_at_the_one_address_are_told_when_their_tools_change(served: dict[str, Any]) -> None:
    """Whoever changes what decides them, here or in a terminal: the older protocol is told its tools change, the
    newer one hears it on subscriptions/listen."""
    import asyncio

    import anyio
    import httpx2
    from mcp.client.client import Client
    from mcp.client.streamable_http import streamable_http_client

    access: Access = served["access"]
    public: Public = served["public"]
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    token = connect(served, alex, "*")["access_token"]
    assert ask(served, "*", token, "tools/list", {})[1]["capabilities"]["tools"]["listChanged"] is True  # 2025-06-18
    before = public.deciding()
    access.grant("research", "alex", False, "read")
    assert public.deciding() != before
    time.sleep(0.5)  # seen

    async def hear() -> list[str]:
        async with httpx2.AsyncClient(headers={"authorization": f"Bearer {token}"}) as http, \
                Client(streamable_http_client(served["url"] + "/mcp", http_client=http), mode="2026-07-28") as client, \
                client.listen(tools_list_changed=True) as heard:
            await asyncio.to_thread(access.revoke, "research", "alex", False)  # as hive access revoke would
            with anyio.fail_after(5):
                async for event in heard:
                    return [type(event).__name__, *(t.name for t in (await client.list_tools()).tools if t.name == "hive_list")]
        return []

    assert asyncio.run(hear()) == ["ToolsListChanged", "hive_list"]


# ── toolboxes: MCP servers on this machine, their tools at the one address ──

SCRATCH = [sys.executable, str(Path(__file__).resolve().parent / "toolbox_scratch.py")]
ALL = ["list_files", "read_file", "write_file"]


def tool_names(served: dict[str, Any], at: str, token: str) -> list[str]:
    return [t["name"] for t in ask(served, at, token, "tools/list", {})[2]["tools"]]


def box_tools(served: dict[str, Any], token: str, box: str = "scratch") -> list[str]:
    """The tools of a toolbox an agent at the one address is offered, by their names in the toolbox."""
    return [n.removeprefix(box + "_") for n in tool_names(served, "*", token) if n.startswith(box + "_")]


def scratch(served: dict[str, Any], run: str = "shared") -> None:
    """The example toolbox, listed and its tools learnt, as hive tools add does."""
    import asyncio

    box = toolbox.add("scratch", SCRATCH, run)
    toolbox.learn("scratch", asyncio.run(toolbox.probe(box, served["access"].folder / "toolboxes")))


def test_a_toolbox_s_tools_are_at_the_one_address_and_each_person_has_their_own(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    log.setup(stream=io.StringIO(), watch=False)
    scratch(served, "isolated")
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    access.set_tools("tools/scratch", "alex", False, False, ALL)
    theirs = connect(served, alex, "*")["access_token"]
    names = tool_names(served, "*", theirs)
    assert {"scratch_list_files", "scratch_read_file", "scratch_write_file", "hive_list"} <= set(names)  # beside the hives'
    assert call(served, "*", theirs, "scratch_write_file", name="plan.md", text="alex's plan") == (200, "Wrote plan.md: 11 characters")
    assert call(served, "*", theirs, "scratch_read_file", name="plan.md")[1] == "alex's plan"
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    mine = connect(served, cyril, "*")["access_token"]
    assert call(served, "*", mine, "scratch_list_files")[1] == "No files yet."  # another person, another folder
    assert "nothing outside it" in call(served, "*", mine, "scratch_read_file", name="../alex/plan.md")[1]  # not theirs
    assert (access.folder / "toolboxes" / "scratch" / "alex" / "plan.md").read_text() == "alex's plan"
    calls = [line["text"] for line in log.recent(part="calls")]
    assert [re.sub(r" ms=\d+", "", c) for c in calls[:2]] == ["tool=scratch_write_file by=test-agent/1@alex result=ok",
                                                               "tool=scratch_read_file by=test-agent/1@alex result=ok"]
    access.revoke("tools/scratch", "alex", False)
    assert box_tools(served, theirs) == [] and "scratch_list_files" in call(served, "*", theirs, "scratch_list_files")[1]  # read at each call
    toolbox.remove("scratch")
    assert box_tools(served, mine) == []  # no longer listed: no longer there
    assert served["url"] and Browser(served["url"])("/tools/scratch/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})[0] == 404  # no address of its own


def test_read_only_leaves_the_tools_that_read_and_a_new_tool_is_given_to_no_one(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    scratch(served)
    assert toolbox.listed()["scratch"].tools == {"list_files": "reads", "read_file": "reads", "write_file": "changes"}
    access.set_tools("tools/scratch", "alex", False, True, ALL)  # every tool switched on, read only
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    token = connect(served, alex, "*")["access_token"]
    assert box_tools(served, token) == ["list_files", "read_file"]
    assert "scratch_write_file" in call(served, "*", token, "scratch_write_file", name="a", text="b")[1]  # refused, by its name
    access.set_tools("tools/scratch", "alex", False, False, ["read_file"])  # the others switched off
    assert box_tools(served, token) == ["read_file"]
    boxes = toolbox.listed()
    toolbox._save({"scratch": replace(boxes["scratch"], tools={"read_file": "reads"})})  # list_files, write_file: as if new since
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    assert [(t["name"], t["kind"]) for t in manage(cyril, "tools-of", name="scratch")[1]["tools"]] == [
        ("list_files", "reads"), ("read_file", "reads"), ("write_file", "changes")]  # learnt as its server says
    assert box_tools(served, token) == ["read_file"]  # and given to no one
    toolbox._save({"scratch": replace(toolbox.listed()["scratch"], tools={**toolbox.listed()["scratch"].tools, "write_file": "reads"})})
    manage(cyril, "tools-of", name="scratch")
    assert toolbox.listed()["scratch"].tools["write_file"] == "changes"  # as its server says, each time it is asked


def test_the_one_address_answers_agents_of_the_newer_protocol(served: dict[str, Any]) -> None:
    """Claude Code speaks MCP 2026-07-28: its envelope is for Hive's address, not passed on to a toolbox's server."""
    import asyncio

    import httpx2
    from mcp.client.client import Client
    from mcp.client.streamable_http import streamable_http_client

    scratch(served)
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    token = connect(served, cyril, "*")["access_token"]

    async def use() -> tuple[list[str], Any, Any]:
        async with httpx2.AsyncClient(headers={"authorization": f"Bearer {token}"}) as http:
            transport = streamable_http_client(served["url"] + "/mcp", http_client=http)
            async with Client(transport, mode="2026-07-28") as client:
                tools = await client.list_tools()
                return [t.name for t in tools.tools], await client.call_tool("scratch_list_files", {}), await client.call_tool("hive_list", {"hive": "trip"})

    names, files, notes = asyncio.run(use())
    assert {"scratch_list_files", "scratch_write_file", "hive_add"} <= set(names)
    assert files.content[0].text == "No files yet." and notes.content[0].text.startswith("In trip:")


def test_tools_are_switched_on_for_a_person_and_for_their_groups_each_as_given(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    scratch(served, "isolated")
    access.set_tools("tools/scratch", "alex", False, False, ["write_file"])
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    pending = tokens.sign(access.secret, "pending", 60, c="x", h="*", r="http://localhost:9999/cb", e=True, x="", s="", sc=[])
    offered = alex("/allow?p=" + pending)[2]
    assert 'name="tool" value="scratch/write_file" checked>' in offered and "read_file" not in offered  # only what alex may use
    token = connect(served, alex, "*")["access_token"]
    assert box_tools(served, token) == ["write_file"]
    access.group("family", ["alex"])
    access.set_tools("tools/scratch", "family", True, True, ALL)  # the group's: read only, not alex's own write_file
    assert box_tools(served, token) == ALL
    assert access.held("tools/scratch", "family", True) == ("read", frozenset(ALL))
    assert access.tools("cyril", "tools/scratch") == [("write", None)]  # an admin: every tool
    assert access.revoke("tools/scratch", "alex", False) and access.held("tools/scratch", "alex", False) == (None, frozenset())


def test_an_admin_grants_toolboxes_from_outside_but_adds_them_only_on_this_machine(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    toolbox.add("scratch", SCRATCH, "shared")
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    state = json.loads(cyril("/api/access")[2])
    assert state["addTools"] is False and state["tools"] == [{"name": "scratch", "run": "shared", "tools": {}, "command": "", "grants": []}]
    for action in ("new-tools", "edit-tools"):  # from outside, no one chooses what runs here
        assert manage(cyril, action, name="scratch", command="rm -rf /")[1]["error"].startswith("A toolbox is added and changed on the machine")
    found = manage(cyril, "tools-of", name="scratch")[1]["tools"]
    assert [(t["name"], t["kind"]) for t in found] == [("list_files", "reads"), ("read_file", "reads"), ("write_file", "changes")]
    assert all(t["description"] for t in found)  # what each does, as its server says
    assert manage(cyril, "tools-for", name="scratch", who="person:alex") == (200, {"done": "alex"})  # a passkey just used
    assert access.held("tools/scratch", "alex", False) == ("write", frozenset({"list_files", "read_file"}))  # those that read, to start
    access.group("family", ["alex"])
    assert manage(cyril, "tools-for", name="scratch", who="group:family", readOnly=True, tools=ALL)[0] == 200
    assert manage(cyril, "tools-for", name="scratch", who="group:family", tools=["nope"])[0] == 400
    assert manage(cyril, "tools-for", name="nothing", who="person:alex")[0] == 400
    assert manage(cyril, "grant", hive="tools/scratch", who="person:alex", level="read")[0] == 400  # a toolbox's tools, not a level
    state = json.loads(cyril("/api/access")[2])
    alex = next(p for p in state["people"] if p["name"] == "alex")
    assert alex["tools"] == [{"who": "alex", "group": False, "box": "scratch", "readOnly": False, "tools": ["list_files", "read_file"]}]
    assert all(not g["hive"].startswith("tools/") for g in alex["grants"])
    assert next(g for g in state["groups"] if g["name"] == "family")["tools"][0]["readOnly"] is True
    assert [g["who"] for g in state["tools"][0]["grants"]] == ["family", "alex"]
    assert manage(cyril, "revoke", hive="tools/scratch", who="person:alex")[0] == 200 and access.held("tools/scratch", "alex", False)[0] is None
    held = access.connect("cyril", "*", "x", "Claude Code", json.dumps({"hives": {"trip": "read"}, "tools": {"scratch": "read"}}))
    assert manage(cyril, "remove-tools", name="scratch") == (200, {"done": "Removed scratch"})
    assert toolbox.listed() == {} and not any(t.startswith("tools/") for t in access.grants())  # who could use it no longer can
    assert access.agent(held.partition(".")[0]).said == "trip: read only"  # type: ignore[union-attr]  # nor any limit on it


SLOW_SERVER = """
import os, time
from mcp.server.mcpserver import MCPServer
server = MCPServer("slow")

@server.tool()
def fast() -> str:
    return str(os.getpid())

@server.tool()
def slow() -> str:
    time.sleep(4)
    return "late"

server.run()
"""


def test_people_sharing_a_toolbox_are_not_held_up_by_one_slow_call(served: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """One process for everyone: calls from several people go on together, and one given up does not stop it."""
    import asyncio

    access: Access = served["access"]
    script = served["root"].parent / "slow_server.py"
    script.write_text(SLOW_SERVER)
    box = toolbox.add("slow", [sys.executable, str(script)], "shared")
    toolbox.learn("slow", asyncio.run(toolbox.probe(box, access.folder / "toolboxes")))
    monkeypatch.setattr(toolbox, "CALL_TIMEOUT", 1.0)
    access.set_tools("tools/slow", "alex", False, False, ["fast", "slow"])
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    theirs, mine = connect(served, alex, "*")["access_token"], connect(served, cyril, "*")["access_token"]
    pid = call(served, "*", mine, "slow_fast")[1]
    late: list[tuple[int, str]] = []
    waiting = threading.Thread(target=lambda: late.append(call(served, "*", theirs, "slow_slow")))
    waiting.start()
    time.sleep(0.3)
    assert call(served, "*", mine, "slow_fast")[1] == pid  # while alex's call runs
    waiting.join(10)
    assert late == [(200, "slow_slow took longer than 1 seconds: given up")]
    assert call(served, "*", mine, "slow_fast")[1] == pid  # the same process: not started again


def test_an_assistant_is_limited_on_the_allow_page_never_beyond_its_person(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    scratch(served)
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])

    def allow_page(target: str) -> str:
        return cyril("/allow?p=" + tokens.sign(access.secret, "pending", 60, c="x", h=target, r="http://localhost:9999/cb", e=True, x="", s="", sc=[]))[2]

    assert 'value="read"> Read only' in allow_page("trip")  # an admin writes: it may be held to reading
    reader = connect(served, cyril, choose={"level": "read"})["access_token"]
    assert "may read this hive, not change it" in call(served, "trip", reader, "hive_add", text="No", topic="trip-notes/")[1]
    page = allow_page("*")  # each hive, then each toolbox's tools
    assert "<legend>Toolbox scratch</legend>" in page and 'name="read" value="tools/scratch"> Read only' in page and "changes things" in page
    reads = connect(served, cyril, "*", choose={"read": ["tools/scratch"]})["access_token"]
    assert box_tools(served, reads) == ["list_files", "read_file"]
    one = connect(served, cyril, "*", choose={"tool": ["scratch/write_file"]})["access_token"]
    assert box_tools(served, one) == ["write_file"]
    pending = tokens.sign(access.secret, "pending", 60, c="x", h="*", r="http://localhost:9999/cb", e=True, x="", s="", sc=[])
    check = cyril("/allow?p=" + pending)[2].split('name="check" value="')[1].split('"')[0]
    status, _, said = cyril("/allow", form={"p": pending, "check": check, "answer": "allow", "read": ["tools/scratch"], "tool": ["scratch/write_file"]})
    assert status == 200 and "scratch: pick a tool that reads, or untick Read only." in said  # asked again, not an error
    assert sorted(a.said for a in access.agents() if a.hive == "*") == ["scratch: only write_file", "scratch: read only"]
    many = access.connect("cyril", "*", "x", "Many", json.dumps({"tools": {"scratch": "read;tools:a,b,c"}})).partition(".")[0]
    assert access.agent(many).said == "scratch: read only, 3 tools"  # type: ignore[union-attr]  # counted, not listed
    access.set_tools("tools/scratch", "alex", False, False, ["read_file"])  # alex may use read_file only: an assistant gets no more
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    theirs = connect(served, alex, "*", choose={"tool": ["scratch/read_file", "scratch/write_file"]})["access_token"]
    assert box_tools(served, theirs) == ["read_file"]


def test_an_admin_limits_an_assistant_in_manage(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    scratch(served)
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    token = connect(served, cyril, "*")["access_token"]
    agent = next(a for a in access.agents() if a.hive == "*")
    assert manage(cyril, "limit", agent=agent.id, box="scratch", tools=["list_files"]) == (200, {"done": "Test agent"})
    assert box_tools(served, token) == ["list_files"]  # at the next call
    assert manage(cyril, "limit", agent=agent.id, box="scratch", readOnly=True, tools=ALL)[0] == 200 and box_tools(served, token) == ["list_files", "read_file"]
    assert manage(cyril, "limit", agent=agent.id, box="scratch", tools=[])[0] == 200 and box_tools(served, token) == []  # off
    assert manage(cyril, "limit", agent=agent.id, hive="trip", level="read")[0] == 200
    assert call(served, "*", token, "hive_add", text="No", topic="x/", hive="trip")[1] == "error: cyril may read trip, not change it"
    reader = access.connect("alex", "*", "x", "Alex's", "").partition(".")[0]  # alex reads trip: Read is all there is
    assert manage(cyril, "limit", agent=reader, hive="trip", level="read")[0] == 200
    assert access.agent(reader).limits["hives"] == {"trip": "read"}  # type: ignore[union-attr]  # kept, should alex write trip later
    assert manage(cyril, "limit", agent=agent.id, hive="secret", level="off")[0] == 200
    assert call(served, "*", token, "hive_list", hive="secret")[1].startswith("error: no hive named secret")
    said = next(a for a in json.loads(cyril("/api/access")[2])["agents"] if a["id"] == agent.id)
    assert said["said"] == "trip: read only; secret: none; scratch: none" and said["reaches"] == ["trip", "research"]
    assert manage(cyril, "limit", agent=agent.id, hive="trip", level="write")[0] == 200 and manage(cyril, "limit", agent=agent.id, hive="secret", level="write")[0] == 200
    assert manage(cyril, "limit", agent=agent.id, box="scratch", tools=ALL)[0] == 200 and agent.id and access.agent(agent.id).only == ""  # type: ignore[union-attr]
    hive_agent = connect(served, cyril)
    trip = next(a for a in access.agents() if a.hive == "trip")
    assert manage(cyril, "limit", agent=trip.id, level="read")[0] == 200
    assert "may read this hive, not change it" in call(served, "trip", hive_agent["access_token"], "hive_add", text="No", topic="trip-notes/")[1]


def test_a_toolbox_that_does_not_start_says_why(served: dict[str, Any]) -> None:
    toolbox.add("broken", [sys.executable, "-c", "import sys; print('not_authenticated', file=sys.stderr); sys.exit(1)"], "shared")
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    status, said = manage(cyril, "tools-of", name="broken")
    assert status == 400 and said["error"].startswith("Broken did not start: ") and said["error"].endswith("it said: not_authenticated")


def test_toolboxes_are_listed_by_an_admin_and_granted_like_hives(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools", "add", "scratch", "--", *SCRATCH]) == 2 and "--shared (one server for everyone) or --isolated" in capsys.readouterr().err
    assert main(["tools", "add", "scratch", "--shared", "--isolated", "--", *SCRATCH]) == 2
    assert main(["tools", "add", "scratch", "--isolated", "--", *SCRATCH]) == 0
    said = capsys.readouterr().out
    assert "isolated: one per person" in said and "  read_file  reads" in said and "  write_file  changes" in said  # started once, to say
    assert " of scratch: " not in said
    toolbox.file().write_text(toolbox.file().read_text().replace("run: isolated", "run: islated"))
    assert toolbox.listed()["scratch"].run == "isolated"  # a run it does not know: kept apart, never shared
    toolbox.file().write_text(toolbox.file().read_text().replace("run: islated", "run: isolated"))
    assert main(["tools"]) == 0 and "(isolated; 2 reads, 1 changes)" in capsys.readouterr().out
    Access().invite("alex")
    assert main(["access", "grant", "tools/nothing", "alex"]) == 2 and "no toolbox named nothing" in capsys.readouterr().err
    assert main(["access", "grant", "tools/scratch", "alex"]) == 0 and "can use the tools that read of the toolbox scratch: list_files, read_file" in capsys.readouterr().out
    assert Access().held("tools/scratch", "alex", False) == ("read", frozenset({"list_files", "read_file"}))
    assert main(["access", "grant", "tools/scratch", "alex", "--write"]) == 0 and "every tool of" in capsys.readouterr().out
    assert main(["access", "revoke", "tools/scratch/write_file", "alex"]) == 0
    assert main(["access", "grant", "tools/scratch/write_file", "alex"]) == 0 and "can use write_file of the toolbox scratch" in capsys.readouterr().out
    assert Access().held("tools/scratch", "alex", False) == ("write", frozenset(ALL))
    assert main(["access", "grant", "tools/scratch/nope", "alex"]) == 2 and "has no tool named nope" in capsys.readouterr().err
    assert main(["tools", "remove", "scratch"]) == 0 and toolbox.listed() == {}


def test_sign_ins_assistants_allowed_and_calls_at_the_one_address_are_logged(served: dict[str, Any]) -> None:
    log.setup(stream=io.StringIO(), watch=False)
    log.change("access=info")
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    token = connect(served, browser, "*")["access_token"]
    call(served, "*", token, "hive_list")
    said = [f"{line['part']} {re.sub(r' ms=[0-9]+', '', line['text'])}" for line in log.recent()]
    assert said == ["access passkey saved person=alex", 'access assistant allowed person=alex hive=* client="Test agent"',
                    "calls tool=hive_list hive=trip by=test-agent/1@alex result=ok"]  # the hive it went to


def test_an_admin_reads_the_log_and_sets_each_part_s_level_in_manage(served: dict[str, Any]) -> None:
    log.setup(stream=io.StringIO(), watch=False)
    cyril, _ = save_passkey(served["url"], served["invites"]["cyril"])
    alex, _ = save_passkey(served["url"], served["invites"]["alex"])
    assert manage(alex, "log")[0] == 404  # an admin's only
    status, said = manage(cyril, "log-level", part="access", level="info")
    assert status == 200 and said["levels"]["access"] == "info" and log.changed() == "access=info"  # as hive log keeps it
    said = manage(cyril, "log")[1]
    assert said["set"] == "access=info" and [line["text"] for line in said["lines"]] == ["log-level by=cyril part=access level=info"]
    last = said["lines"][-1]["n"]
    assert manage(cyril, "log", after=last)[1]["lines"] == []  # only what is new; a look is not logged
    assert manage(cyril, "log", part="calls")[1]["lines"] == [] and manage(cyril, "log", level="error")[1]["lines"] == []
    assert manage(cyril, "log-level", part="callz", level="info")[0] == 400 and manage(cyril, "log-level", part="calls")[0] == 400
    assert manage(cyril, "log-level", reset=True)[1]["levels"]["access"] == "error" and log.changed() == ""
