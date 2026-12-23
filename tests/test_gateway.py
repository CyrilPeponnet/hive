"""SaaS integration."""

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

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from hive.access.gateway import Gateway  # noqa: E402
from hive.access.public import Public  # noqa: E402
from hive.access.store import Access  # noqa: E402
from hive.cli.main import main  # noqa: E402
from hive.core import git, hives  # noqa: E402
from hive.web.sharing import Sharing  # noqa: E402

WS = "w1abc"
ROOT = f"/w/{WS}"
BACK = "http://localhost:9999/cb"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class Front:
    def __init__(self, url: str, key: Ed25519PrivateKey) -> None:
        self.url, self.key = url, key
        self.opener = urllib.request.build_opener(_Stay())

    def sign(self, method: str, path: str, **claims: Any) -> str:
        said = {"aud": WS, "exp": int(time.time()) + 60, "m": method, "p": path, **claims}
        body = b64(json.dumps(said).encode())
        return body + "." + b64(self.key.sign(body.encode()))

    def __call__(self, path: str, form: dict | None = None, data: dict | None = None, person: dict | None = None,
                 client: dict | None = None, signed: str | None = None, **headers: str) -> tuple[int, dict[str, str], str]:
        body = json.dumps(data).encode() if data is not None else urllib.parse.urlencode(form).encode() if form else None
        method = "POST" if body is not None else "GET"
        claims = {k: v for k, v in (("person", person), ("client", client)) if v}
        sent = {"x-hive-gateway": self.sign(method, urllib.parse.urlsplit(path).path, **claims) if signed is None else signed,
                **headers}
        if body is not None:
            sent |= {"content-type": "application/json" if data is not None else "application/x-www-form-urlencoded",
                     "origin": self.url}
        request = urllib.request.Request(self.url + path, body, {k: v for k, v in sent.items() if v})
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read().decode()


ANN = {"name": "ann", "admin": True, "sid": "session-ann", "at": 0}
BOB = {"name": "bob", "admin": False, "sid": "session-bob", "at": 0}
CLIENT = {"id": "c1", "name": "Test agent", "redirect_uris": [BACK]}


@pytest.fixture
def behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Iterator[dict[str, Any]]:
    import uvicorn

    from hive.web import server as web

    monkeypatch.setenv("HIVE_HOME", str(tmp_path / "trip"))
    assert main(["init"]) == 0 and main(["hives", "add", "trip", str(tmp_path / "trip")]) == 0
    assert main(["add", "In trip", "trip-notes/"]) == 0
    capsys.readouterr()
    sock = web.listen(0, "127.0.0.1")
    url = f"http://localhost:{sock.getsockname()[1]}"
    key = Ed25519PrivateKey.generate()
    folder = tmp_path / "enrolled"
    folder.mkdir()
    (folder / "workspace.json").write_text(json.dumps({"workspace": WS, "url": url}))
    (folder / "gateway.pub").write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    running: list[Any] = []

    def start(listening: Any) -> Public:
        public = Public(url, Access(), hives_folder=tmp_path / "made", gateway=Gateway(folder))
        server = uvicorn.Server(uvicorn.Config(public.app(), log_level="warning", lifespan="on"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listening]}, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.02)
        running.append((server, thread))
        return public

    def restart() -> None:
        server, thread = running.pop()
        server.should_exit = True
        thread.join(5)
        start(web.listen(int(url.rsplit(":", 1)[1]), "127.0.0.1"))

    start(sock)
    yield {"url": url, "front": Front(url, key), "restart": restart}
    for server, thread in running:
        server.should_exit = True
        thread.join(5)


def test_only_what_was_signed_for_this_request_is_answered(behind: dict[str, Any]) -> None:
    front = behind["front"]
    assert front("/h/trip/", person=ANN)[0] == 200
    other = Front(behind["url"], Ed25519PrivateKey.generate())
    for signed in ("", "nonsense", other.sign("GET", "/h/trip/", person=ANN),
                   front.sign("POST", "/h/trip/", person=ANN), front.sign("GET", "/h/trip/api/view", person=ANN),
                   front.sign("GET", "/h/trip/", person=ANN, aud="w2"),
                   front.sign("GET", "/h/trip/", person=ANN, exp=int(time.time()) - 1),
                   front.sign("GET", "/h/trip/", person=ANN, exp=int(time.time()) + 3600)):
        assert front("/h/trip/", signed=signed)[0] == 403, signed


def test_who_people_are_comes_signed_and_what_they_reach_is_hive_s(behind: dict[str, Any]) -> None:
    front = behind["front"]
    assert front("/h/trip/", person=ANN)[0] == 200  # an admin reaches every hive
    assert front("/h/trip/", person=BOB)[0] == 404  # no grant yet
    status, _, text = front("/api/access/grant", data={"hive": "trip", "who": "person:bob", "level": "read"}, person=ANN)
    assert status == 200, text
    assert front("/h/trip/", person=BOB)[0] == 200
    assert front("/h/trip/")[0] == 303  # no one signed in
    for action in ("admin", "forget", "rename"):
        status, _, text = front(f"/api/access/{action}", data={"name": "eve"}, person=ANN)
        assert status == 400 and "Not available" in text, (action, text)
    status, _, text = front("/api/access/invite", data={"name": "eve", "admin": True}, person=ANN)
    assert status == 200 and "link" not in text, text
    status, _, text = front("/api/access/grant", data={"hive": "trip", "who": "person:eve", "level": "read"}, person=ANN)
    assert status == 200, text
    state = json.loads(front("/api/access", person=ANN)[2])
    eve = next(p for p in state["people"] if p["name"] == "eve")
    assert not eve["admin"] and not eve["passkeys"]
    status, _, text = front("/api/access/remove", data={"name": "eve", "sure": True}, person={**ANN, "at": int(time.time())})
    assert status == 200, text
    assert "eve" not in [p["name"] for p in json.loads(front("/api/access", person=ANN)[2])["people"]]
    for path in ("/register", "/signin", "/invite", "/passkey/sign-in-options", "/signout"):
        assert front(path, person=ANN)[0] == 404, path


def test_the_people_said_are_the_people_listed(behind: dict[str, Any]) -> None:
    front = behind["front"]

    def listed(*people: tuple[str, bool]) -> dict[str, bool]:
        said = [{"name": name, "admin": admin} for name, admin in people]
        signed = front.sign("GET", "/api/access", person=ANN, people=said)
        return {p["name"]: p["admin"] for p in json.loads(front("/api/access", signed=signed)[2])["people"]}

    assert listed(("ann", True), ("bob", False), ("eve", False)) == {"ann": True, "bob": False, "eve": False}
    assert front("/api/access/grant", data={"hive": "trip", "who": "person:bob", "level": "read"}, person=ANN)[0] == 200
    assert listed(("ann", True), ("eve", True)) == {"ann": True, "eve": True}
    assert front("/h/trip/", person=BOB)[0] == 404  # what bob was given went with bob
    assert set(listed()) == {"ann", "bob", "eve"}  # none said: nothing taken away


def test_an_open_page_does_not_give_back_a_taken_admin_right(behind: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.web import server as web

    monkeypatch.setattr(web, "PING", 0.1)
    front = behind["front"]
    zoe = {**ANN, "name": "zoe", "sid": "session-zoe"}
    path = "/h/trip/api/events"
    sent = {"x-hive-gateway": front.sign("GET", path, person=ANN)}
    with front.opener.open(urllib.request.Request(behind["url"] + path, headers=sent), timeout=10) as stream:
        assert stream.readline()
        assert front("/h/trip/", person={**ANN, "admin": False})[0] in (200, 404)
        for _ in range(12):  # a few pings, each asking whether the page may still listen
            stream.readline()
        people = json.loads(front("/api/access", person=zoe)[2])["people"]
    assert not next(p for p in people if p["name"] == "ann")["admin"]


def test_no_more_hives_than_the_number_said(behind: dict[str, Any]) -> None:
    front = behind["front"]
    for action, body in (("new-hive", {"name": "more"}), ("clone", {"repo": "a/b"})):
        signed = front.sign("POST", f"/api/access/{action}", person={**ANN, "at": int(time.time())}, hives=1)
        status, _, text = front(f"/api/access/{action}", data=body, signed=signed)
        assert status == 400 and "Limit reached: 1 hives" in text, text


def test_hives_asked_for_at_once_stay_within_the_number(behind: dict[str, Any]) -> None:
    front = behind["front"]
    most = 3
    answers: list[int] = []

    def ask(name: str) -> None:
        signed = front.sign("POST", "/api/access/new-hive", person={**ANN, "at": int(time.time())}, hives=most)
        answers.append(front("/api/access/new-hive", data={"name": name}, signed=signed)[0])

    asking = [threading.Thread(target=ask, args=(f"extra{n}",)) for n in range(8)]
    for thread in asking:
        thread.start()
    for thread in asking:
        thread.join(30)
    assert sorted(answers) == [200] * (most - 1) + [400] * (9 - most) and len(hives.listed()) == most, (answers, list(hives.listed()))


def test_the_pages_and_their_addresses_are_under_the_workspace(behind: dict[str, Any]) -> None:
    front = behind["front"]
    named = front.sign("GET", "/h/trip/", person=ANN, label="acme / eng", home="/t/acme")
    assert '"up"' in front("/h/trip/", signed=named)[2] and '"up"' not in front("/h/trip/", person=ANN)[2]
    status, _, text = front("/h/trip/", person=ANN)
    assert status == 200 and f'src="{ROOT}/static/page.js"' in text and 'src="/static/' not in text
    assert f'"base":"{ROOT}/h/trip"' in text.replace(" ", "")
    status, headers, _ = front("/", person=ANN)
    assert status == 303 and headers["location"] == f"{ROOT}/h/trip/"


def test_an_agent_connects_with_a_session_bound_allow_and_a_code_survives_a_restart(behind: dict[str, Any]) -> None:
    front, url = behind["front"], behind["url"]
    verifier = secrets.token_urlsafe(48)
    query = urllib.parse.urlencode({
        "response_type": "code", "client_id": "c1", "redirect_uri": BACK, "state": "s1", "resource": url + "/mcp",
        "code_challenge": b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256"})
    status, headers, text = front("/authorize?" + query, person=ANN, client=CLIENT)
    assert status == 302 and headers["location"].startswith(url + "/allow?p="), text
    pending = urllib.parse.parse_qs(urllib.parse.urlsplit(headers["location"]).query)["p"][0]
    status, _, text = front("/allow?p=" + pending, person=ANN,
                            signed=front.sign("GET", "/allow", person=ANN, label="acme / eng"))
    assert "acme / eng" in text
    assert status == 200 and f'action="{ROOT}/allow"' in text and f'href="{ROOT}/access.css"' in text, text
    check = text.split('name="check" value="')[1].split('"')[0]
    form = {"p": pending, "check": check, "answer": "allow", "hive:trip": "read"}
    assert front("/allow", form=form, person={**ANN, "sid": "another"})[0] == 403
    status, headers, text = front("/allow", form=form, person=ANN)
    assert status == 303 and headers["location"].startswith(BACK + "?"), text
    code = urllib.parse.parse_qs(urllib.parse.urlsplit(headers["location"]).query)["code"][0]

    behind["restart"]()
    exchange = {"grant_type": "authorization_code", "code": code, "client_id": "c1", "redirect_uri": BACK,
                "code_verifier": verifier, "resource": url + "/mcp"}
    status, _, text = front("/token", form=exchange)
    assert status == 200, text
    tokens = json.loads(text)
    assert front("/token", form=exchange)[0] == 400  # once

    ping = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    head = {"authorization": f"Bearer {tokens['access_token']}", "accept": "application/json, text/event-stream"}
    assert front("/mcp", data=ping, **head)[0] == 200
    assert front("/mcp", data=ping, signed="", **head)[0] == 403


def test_a_shared_hive_syncs_with_no_page_open(behind: dict[str, Any], tmp_path: Path) -> None:
    root, bare = hives.path_of("trip"), tmp_path / "up.git"
    assert root is not None
    git._run("init", "-q", "--bare", str(bare), cwd=tmp_path)
    git._run("remote", "add", "origin", str(bare), cwd=root)
    Sharing(root).set_every(300)
    behind["restart"]()
    until = time.monotonic() + 10
    while not git._run("for-each-ref", "refs/heads/", cwd=bare).stdout and time.monotonic() < until:
        time.sleep(0.05)
    assert git._run("for-each-ref", "refs/heads/", cwd=bare).stdout


def test_an_admin_alone_shares_and_syncs_a_hive_from_the_page(behind: dict[str, Any], tmp_path: Path) -> None:
    front, bare = behind["front"], tmp_path / "up.git"
    git._run("init", "-q", "--bare", str(bare), cwd=tmp_path)
    front("/h/trip/", person=BOB)
    assert front("/api/access/grant", data={"hive": "trip", "who": "person:bob", "level": "write"}, person=ANN)[0] == 200
    assert front("/h/trip/api/sync", person=BOB)[0] == 404
    assert front("/h/trip/api/sync", data={"remote": str(bare)}, person=BOB)[0] == 404
    status, _, text = front("/h/trip/api/sync", data={"remote": str(bare)}, person=ANN)
    assert status == 200 and json.loads(text)["shared"] is True, text
    assert git._run("for-each-ref", "refs/heads/", cwd=bare).stdout
