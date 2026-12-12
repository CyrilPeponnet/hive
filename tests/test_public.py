"""hive mcp --public, end to end on a real port: passkeys, OAuth for agents, grants checked on every call."""

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("webauthn")

import cbor2  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from hive.access.public import Public  # noqa: E402
from hive.access.store import Access  # noqa: E402
from hive.cli.main import main  # noqa: E402
from hive.core import hives  # noqa: E402


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SoftKey:
    """A passkey in software: what a device answers to the browser, with user verification."""

    def __init__(self, origin: str) -> None:
        self.origin, self.rp = origin, urllib.parse.urlsplit(origin).hostname or ""
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id, self.user, self.count = secrets.token_bytes(16), b"", 0

    def _client_data(self, kind: str, challenge: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False}).encode()

    def create(self, options: dict[str, Any]) -> dict[str, Any]:
        self.user = unb64(options["user"]["id"])
        numbers = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})
        auth = (hashlib.sha256(self.rp.encode()).digest() + bytes([0x45]) + (0).to_bytes(4, "big")
                + bytes(16) + len(self.id).to_bytes(2, "big") + self.id + cose)
        data = self._client_data("webauthn.create", options["challenge"])
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64(data),
                             "attestationObject": b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth}))}}

    def get(self, options: dict[str, Any], verified: bool = True) -> dict[str, Any]:
        self.count += 1
        auth = hashlib.sha256(self.rp.encode()).digest() + bytes([0x05 if verified else 0x01]) + self.count.to_bytes(4, "big")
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
        body = json.dumps(data).encode() if data is not None else urllib.parse.urlencode(form).encode() if form else None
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


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Iterator[dict[str, Any]]:
    import uvicorn

    from hive.web import server as web

    three_hives(tmp_path, monkeypatch, capsys)
    sock = web.listen(0, "127.0.0.1")
    url = f"http://localhost:{sock.getsockname()[1]}"
    access = Access()
    invites = {name: access.invite(name, admin=name == "cyril") for name in ("cyril", "alex")}
    access.grant("trip", "alex", False, "read")
    server = uvicorn.Server(uvicorn.Config(Public(url, access).app(), log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield {"url": url, "access": access, "invites": invites, "root": tmp_path}
    server.should_exit = True
    thread.join(5)


def save_passkey(url: str, invite: str) -> tuple[Browser, SoftKey]:
    browser, key = Browser(url), SoftKey(url)
    status, _, text = browser("/passkey/save-options", {"invite": invite})
    assert status == 200, text
    asked = json.loads(text)
    status, _, text = browser("/passkey/save", {"ticket": asked["ticket"], "credential": key.create(asked["options"])})
    assert status == 200, text
    return browser, key


def sign_in(browser: Browser, key: SoftKey, verified: bool = True) -> tuple[int, str]:
    asked = json.loads(browser("/passkey/sign-in-options", {})[2])
    status, _, text = browser("/passkey/sign-in", {"ticket": asked["ticket"], "credential": key.get(asked["options"], verified)})
    return status, text


def connect(served: dict[str, Any], browser: Browser, hive: str = "trip", back: str = "http://localhost:9999/cb",
            scope: str = "") -> dict[str, Any]:
    """An agent connected to `hive` by the person signed in to `browser`, as a client of the specification does."""
    url = served["url"]
    agent = Browser(url)
    status, headers, _ = agent(f"/h/{hive}/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, origin=None)
    assert status == 401 and "resource_metadata" in headers["www-authenticate"]
    metadata = json.loads(agent(f"/.well-known/oauth-protected-resource/h/{hive}/mcp")[2])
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
    status, headers, _ = browser("/allow", form={"p": pending, "check": check, "answer": "allow"})
    assert status == 303 and headers["location"].startswith(back + "?")
    back_with = urllib.parse.parse_qs(urllib.parse.urlsplit(headers["location"]).query)
    assert back_with["state"] == ["s1"]
    status, _, text = agent("/token", form={"grant_type": "authorization_code", "code": back_with["code"][0], "client_id": client,
                                            "redirect_uri": back, "code_verifier": verifier, "resource": metadata["resource"]}, origin=None)
    assert status == 200, text
    return {"client": client, "agent": agent, **json.loads(text)}


def call(served: dict[str, Any], at: str, token: str, tool: str, client: str = "test-agent", **arguments: Any) -> tuple[int, str]:
    """One tool called over MCP's streamable HTTP: initialize, then the call; its text, or the HTTP status."""
    agent = Browser(served["url"])
    head = {"authorization": f"Bearer {token}", "accept": "application/json, text/event-stream"}
    status, headers, text = agent(f"/h/{at}/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": client, "version": "1"}}}, origin=None, **head)
    if status != 200:
        return status, text
    session = {"mcp-session-id": headers["mcp-session-id"]} if "mcp-session-id" in headers else {}
    agent(f"/h/{at}/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, origin=None, **head, **session)
    status, _, text = agent(f"/h/{at}/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                               "params": {"name": tool, "arguments": arguments}}, origin=None, **head, **session)
    data = next((json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")), None) or json.loads(text)
    return status, data["result"]["content"][0]["text"]


def test_a_person_saves_a_passkey_once_then_signs_in_with_it(served: dict[str, Any]) -> None:
    url = served["url"]
    browser, key = save_passkey(url, served["invites"]["alex"])
    assert "alex" in browser("/")[2] and "/h/trip/mcp" in browser("/")[2] and "/h/research/mcp" not in browser("/")[2]
    status, _, text = Browser(url)("/passkey/save-options", {"invite": served["invites"]["alex"]})
    assert status == 400 and "used" in text  # an invite saves one passkey
    fresh = Browser(url)
    assert sign_in(fresh, key)[0] == 200 and '<div class="who"><span>alex</span>' in fresh("/")[2]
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


def test_removing_a_person_or_disconnecting_an_agent_ends_its_calls(served: dict[str, Any]) -> None:
    access: Access = served["access"]
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    first, second = connect(served, browser), connect(served, browser)
    agents = access.agents("alex")
    status, _, _ = browser("/disconnect", form={"agent": agents[0].id})
    assert status == 303 and len(access.agents("alex")) == 1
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
    status, text = call(served, "trip", token, "hive_batch", commands='add "Batched" trip-notes/ --trigger operator')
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
    assert 'class="who"' not in browser("/")[2]  # the session signed with the old key
    assert sign_in(browser, key)[0] == 200 and '<div class="who"><span>cyril</span>' in browser("/")[2]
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
    return json.loads(text.split("let DATA = ", 1)[1].split(";</script>", 1)[0])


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
    assert status == 200 and "script-src 'self' 'unsafe-inline'" in headers["content-security-policy"]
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


def test_your_hives_lists_each_with_its_badge_and_address_and_open_hive_opens_the_last_one(served: dict[str, Any]) -> None:
    served["access"].grant("research", "alex", False, "write")
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    text = browser("/")[2]
    assert text.count("Open Hive</a>") == 1 and 'href="/h/trip/">Open Hive</a>' in text  # none opened yet: the first
    assert ">Open</a>" not in text and "/h/secret/" not in text and "/h/research/mcp" in text
    assert ">Read</span>" in text and ">Read and write</span>" in text and 'data-copy="' in text
    assert "alex</span>" in text and "Sign out" in text
    assert browser("/h/research/")[0] == 200
    assert browser("/h/trip/api/graph")[0] == 200 and browser.cookies["hive-last"] == "research"  # the page only
    assert 'href="/h/research/">Open Hive</a>' in browser("/")[2]
    browser.cookies["hive-last"] = "secret"  # not theirs: the first again
    assert 'href="/h/trip/">Open Hive</a>' in browser("/")[2]


def test_the_hive_page_from_outside_says_who_is_signed_in(served: dict[str, Any]) -> None:
    browser, _ = save_passkey(served["url"], served["invites"]["alex"])
    data = page_data(browser("/h/trip/")[2])
    assert data["signed"] == "alex" and "outside" not in data
    assert b"DATA.signed" in urllib.request.urlopen(served["url"] + "/static/page.js", timeout=5).read()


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
    assert data["signed"] == "cyril" and "outside" not in data and data["public"] is True
    assert outside("/")[0] == 200 and outside("/h/trip/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, origin=None)[0] == 401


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
    for path in ("/api/server/restart", "/api/hives/add", "/api/sync", "/h/trip/api/sync", "/h/trip/api/server/restart"):
        assert admin(path, {"name": "x", "path": "/tmp/x", "now": True}, authorization=f"Bearer {token}")[0] == 404, path
    assert admin("/api/server", authorization=f"Bearer {token}")[0] == 404
    assert stranger("/", host=f"127.0.0.1:{port}")[0] == 421  # the local address is not served there


def test_when_one_listener_stops_the_other_does(both: dict[str, Any]) -> None:
    public, _ = both["servers"][1]
    public.should_exit = True
    both["thread"].join(10)
    assert not both["thread"].is_alive() and both["servers"][0][0].should_exit
