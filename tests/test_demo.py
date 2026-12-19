"""hive serve --demo, on a real port: guests with no account, each in their own hives, within limits."""

import json
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("webauthn")

from test_public import Browser, call, connect, page_data  # noqa: E402

from hive.access import demo  # noqa: E402
from hive.access.public import Public  # noqa: E402
from hive.access.store import Access  # noqa: E402
from hive.core import hives  # noqa: E402
from hive.core.store import HiveError, Room, init_hive  # noqa: E402


@pytest.fixture
def site(tmp_path: Path) -> Iterator[dict[str, Any]]:
    import uvicorn

    from hive.web import server as web

    sock = web.listen(0, "127.0.0.1")
    url = f"http://localhost:{sock.getsockname()[1]}"
    public = Public(url, Access(), tmp_path / "made", demo=True)
    server = uvicorn.Server(uvicorn.Config(public.app(), log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield {"url": url, "public": public, "folder": tmp_path / "made"}
    server.should_exit = True
    thread.join(5)


def guest(site: dict[str, Any]) -> tuple[Browser, str]:
    """A visitor who started a demo, and their hive's name."""
    browser = Browser(site["url"])
    status, headers, text = browser("/demo", form={"x": "1"})
    assert status == 303 and headers["location"] == "/", text
    return browser, browser("/")[1]["location"].split("/")[2]


def test_a_demo_reached_at_another_address_sends_people_to_its_own(site: dict[str, Any]) -> None:
    status, headers, _ = Browser(site["url"])("/?for=api", host="hive-demo.onrender.example")
    assert status == 308 and headers["location"] == site["url"] + "/?for=api"
    assert Browser(site["url"])("/demo", form={"x": "1"}, host="hive-demo.onrender.example")[0] == 421  # nothing is started there


def test_a_demo_offers_no_toolbox(site: dict[str, Any]) -> None:
    from hive.access import tokens, toolbox
    from hive.access.store import HUB

    toolbox.add("scratch", ["python3", "scratch.py"], "shared")  # listed on the machine, never offered to guests
    public = site["public"]
    guest = public.demo.start()
    agent = public.access.connect(guest.name, HUB, "x", "Claude").partition(".")[0]
    token = tokens.sign(public.access.secret, "access", 60, p=guest.name, g=guest.gen, a=agent, h=HUB)
    who = public.who(token, HUB)
    assert who is not None and who.hives and who.boxes == {}  # their hives at the one address, and no toolbox


def test_a_visitor_gets_a_hive_of_their_own_and_reaches_no_other(site: dict[str, Any]) -> None:
    assert "Start my demo" in Browser(site["url"])("/")[2]
    (one, mine), (other, theirs) = guest(site), guest(site)
    assert mine != theirs
    data = page_data(one(f"/h/{mine}/")[2])
    code = mine.replace("move-", "api-")
    assert data["demo"] == {"hives": demo.HIVES, "examples": {"move": mine, "api": code}, "example": "move"}  # the page guides the first minute
    assert not data["manage"] and not data["readonly"]
    assert page_data(one(f"/h/{code}/")[2])["demo"]["example"] == "api"
    assert mine.startswith("move-") and sorted(h["name"] for h in data["hives"]) == [code, mine]
    for hive, changed in ((mine, "21 March"), (code, "15 minutes")):  # each example: a fact just changed, two notes to review
        nodes = page_data(one(f"/h/{hive}/")[2])["nodes"]
        assert any(changed in n["title"] for n in nodes) and len([n for n in nodes if n.get("flag")]) == 2, hive
        assert [n["by"] for n in nodes if n.get("ruled_out")] == [demo.ASSISTANT], hive  # how it got there: an assistant ruled a lead out
    asked = Browser(site["url"])
    assert 'name="for" value="api"' in asked("/?for=api")[2]
    asked("/demo", form={"for": "api"})
    assert asked("/")[1]["location"].startswith("/h/api-")
    assert one(f"/h/{theirs}/")[0] == 404 and one(f"/h/{theirs}/api/graph")[0] == 404
    assert one(f"/h/{theirs}/api/act/add", {"text": "in theirs", "topic": "x/"})[0] == 404
    assert one("/api/access")[0] == 404 and one(f"/h/{mine}/api/sync")[0] == 404
    assert one(f"/h/{mine}/api/act/add", {"text": "Mine only", "topic": "x/"})[0] == 200
    assert "Mine only" not in other(f"/h/{theirs}/api/graph")[2]


def test_an_assistant_is_allowed_with_no_passkey_and_writes_there_only(site: dict[str, Any]) -> None:
    browser, mine = guest(site)
    _, theirs = guest(site)
    token = connect(site, browser, mine)["access_token"]
    assert "Finding" in call(site, mine, token, "hive_add", text="From the assistant", topic="x/", source="a chat")[1]
    assert call(site, theirs, token, "hive_list")[0] == 401
    assert f"(yours: {mine}, " in call(site, mine, token, "hive_list", hive=theirs)[1]


def test_a_demo_is_limited(site: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    browser, mine = guest(site)
    made = [browser("/demo/hive", {"name": name}) for name in ("garden", "books", "more")]
    assert [m[0] for m in made] == [200, 200, 400] and "at most" in made[2][2]
    garden = json.loads(made[0][2])["done"]
    assert garden.startswith("garden-") and browser(f"/h/{garden}/")[0] == 200
    assert browser("/demo/hive", {"name": "../x"})[0] == 400
    from hive.access import public

    monkeypatch.setattr(public, "ROOM", Room(notes=3, size=5_000_000))
    said = [browser(f"/h/{garden}/api/act/add", {"text": f"Note about thing number {i}", "topic": "t/", "new": True}) for i in range(4)]
    assert said[0][0] == 200 and said[-1][0] == 400 and "full" in said[-1][2]
    token = connect(site, browser, garden)["access_token"]
    many = [{"op": "add", "args": {"text": f"Batch {i}", "topic": "t/", "new": True}} for i in range(5)]
    assert "full" in call(site, garden, token, "hive_batch", operations=many)[1]
    monkeypatch.setattr(public, "ROOM", Room(notes=200, size=10))
    assert "full" in browser(f"/h/{garden}/api/act/add", {"text": "One more", "topic": "t/"})[2]


def test_a_guest_asking_too_often_waits_and_others_do_not(site: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    (one, _), (other, _) = guest(site), guest(site)
    from hive.access import public

    monkeypatch.setattr(public, "CALLS", (5, 60.0))
    assert [one("/demo/alive")[0] for _ in range(12)][-1] == 429
    assert other("/demo/alive")[0] in (200, 429)  # its own count, not the first one's
    monkeypatch.setattr(demo, "STARTS", (0, 60.0))
    status, _, text = Browser(site["url"])("/demo", form={"x": "1"})
    assert status == 503 and "in a minute" in text


def test_a_quiet_guest_makes_room_and_an_active_one_does_not(site: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "GUESTS", 1)
    first, mine = guest(site)
    assert Browser(site["url"])("/demo", form={"x": "1"})[0] == 503
    monkeypatch.setattr(demo, "QUIET", 0)
    guest(site)
    assert first("/demo/alive")[0] == 401 and not (site["folder"] / mine).exists() and mine not in hives.listed()


def test_erased_the_hives_the_sign_in_and_the_assistants_go(site: dict[str, Any]) -> None:
    browser, mine = guest(site)
    token = connect(site, browser, mine)["access_token"]
    assert browser("/demo/erase", {}, origin="https://elsewhere.example")[0] == 403
    assert browser("/demo/erase", {})[0] == 200
    assert browser("/demo/alive")[0] == 401 and not (site["folder"] / mine).exists()
    assert call(site, mine, token, "hive_list")[0] == 401
    assert "was erased" in browser(f"/signin?next=/h/{mine}/")[2]
    assert "where you started" in Browser(site["url"])("/signin?next=/allow?p=x")[2]


def test_a_server_with_hives_or_people_is_never_a_demo(tmp_path: Path) -> None:
    init_hive(tmp_path / "real")
    hives.add("real", str(tmp_path / "real"))
    with pytest.raises(HiveError, match="of its own"):
        Public("http://localhost:1", Access(), tmp_path / "made", demo=True)
    hives.remove("real")
    access = Access()
    access.invite("alex", admin=True)
    with pytest.raises(HiveError, match="of its own"):
        Public("http://localhost:1", access, tmp_path / "made", demo=True)


def test_the_history_does_not_name_who_runs_the_demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.cli.main import main
    from hive.web import server as web

    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Olive Owner")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "olive@example.com")

    class Side:
        def serve(self, url: str, port: int, host: str, ready: Any, folder: Path, demo: bool) -> None:
            self.made = Public(url, Access(), folder, demo=demo)

    monkeypatch.setattr(web, "public_side", Side)
    assert main(["serve", "--demo", "--public", "http://localhost:9", "--hives-folder", str(tmp_path / "made")]) == 0
    log = subprocess.run(["git", "log", "--format=%an %ae %cn %ce"], cwd=tmp_path / "made" / ".sample" / "move",
                         capture_output=True, text=True, check=True).stdout
    assert "Hive" in log and "olive" not in log.lower()


def test_one_address_does_not_fill_the_demo(site: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.access.public import _address

    monkeypatch.setattr(demo, "STARTS_FROM", (1, 600.0))
    start = site["public"].demo.start
    start("192.0.2.1")
    with pytest.raises(HiveError, match="from where you are"):
        start("192.0.2.1")
    start("192.0.2.2")
    start(), start()  # no proxy to say: only the count of everyone
    sent = [(b"x-forwarded-for", b"192.0.2.9, 10.0.0.1"), (b"cf-connecting-ip", b"192.0.2.1")]
    assert _address({"headers": sent}) == "192.0.2.1" and _address({"headers": sent[:1]}) == "192.0.2.9"
