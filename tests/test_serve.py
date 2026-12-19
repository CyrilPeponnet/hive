"""`hive serve`: the hive in a browser, live, on this machine only."""

import asyncio
import json
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("starlette")
pytest.importorskip("uvicorn")

from hive.cli.main import batch_commands  # noqa: E402
from hive.core import code, git, hives, okf  # noqa: E402
from hive.core.store import HiveError, about, init_hive, iter_nodes, load  # noqa: E402
from hive.model import items, topics, verbs  # noqa: E402
from hive.tracking import deps  # noqa: E402
from hive.views import context  # noqa: E402
from hive.web import page, server, sharing  # noqa: E402

PORT = 8765
TOKEN = "s3cret-token"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "hive"
    init_hive(path)
    return path


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


# ── the feed: what happens to the hive ────────────────────────────────────────


def test_each_commit_is_an_event_with_who_made_it_and_what_changed(root: Path) -> None:
    feed = server.Feed(root)
    assert feed.poll() == []  # nothing happened
    note = verbs.add(root, "Bursts of 20.", topic="limits/", sources=["design"], trigger="pi/0.9").node
    [event] = feed.poll()
    assert event["type"] == "commit" and event["head"] == feed.head
    assert [c["by"] for c in event["commits"]] == ["pi/0.9"]
    assert note.address in event["touched"]
    assert feed.poll() == []  # told once


def test_a_change_to_links_alone_is_told_by_what_it_touched(root: Path) -> None:
    fact = verbs.add(root, "Bursts of 20.", topic="limits/", sources=["design"]).node.address
    plan = verbs.add(root, "Plan: a token bucket.", topic="plans/").node.address
    feed = server.Feed(root)
    deps.depend(root, plan, fact)
    [event] = feed.poll()
    assert event["touched"] == [plan]


def test_history_that_cannot_be_told_as_changes_is_a_reset(root: Path) -> None:
    feed = server.Feed(root)
    feed.head = "0" * 40  # a commit this repository does not have (a rewritten history)
    verbs.add(root, "Bursts of 20.", topic="limits/", sources=["design"])
    assert [e["type"] for e in feed.poll()] == ["reset"]


def test_in_a_larger_repository_only_commits_to_the_hive_are_events(tmp_path: Path, root: Path) -> None:
    top = tmp_path / "project"
    (top / "src").mkdir(parents=True)
    (top / "src" / "app.py").write_text("print('hi')\n")
    _git(top, "init", "-b", "main")
    _git(top, "add", "-A")
    _git(top, "commit", "-m", "start")
    hive = top / "notebook"
    init_hive(hive, in_repo=True)
    feed = server.Feed(hive)
    (top / "src" / "app.py").write_text("print('hello')\n")
    _git(top, "commit", "-am", "code")
    assert feed.poll() == []  # the code moved, not the hive
    verbs.add(hive, "The app prints hello.", topic="app/", sources=["src/app.py"])
    assert [e["type"] for e in feed.poll()] == ["commit"]


def test_every_open_page_gets_every_event_and_one_far_behind_starts_again(root: Path) -> None:
    async def run() -> None:
        hub = server.Hub(server.Feed(root))
        first, second = hub.listen(), hub.listen()
        hub.publish([{"type": "commit", "items": ["a/b"]}])
        assert (await first.get())["items"] == (await second.get())["items"] == ["a/b"]
        hub.leave(second)
        hub.publish([{"type": "commit", "items": [str(n)]} for n in range(server.BACKLOG + 5)])
        assert first.qsize() == 1 and (await first.get())["type"] == "reset"
        assert second.empty()

    asyncio.run(run())


def test_an_event_on_the_wire() -> None:
    wire = server.event_bytes({"type": "commit", "head": "abc", "touched": ["a/b"]}).decode()
    assert wire.startswith("event: commit\nid: abc\ndata: {") and wire.endswith("}\n\n")
    assert json.loads(wire.split("data: ", 1)[1]) == {"type": "commit", "head": "abc", "touched": ["a/b"]}


# ── the guard ─────────────────────────────────────────────────────────────────


def _request(app: Any, path: str = "/", query: str = "", until: bytes = b"", method: str = "GET", body: bytes = b"",
             **headers: str) -> tuple[int, dict[str, str], bytes]:
    """One request through the ASGI application: (status, headers, body). `until` stops a stream once it holds that."""
    headers = {"host": f"127.0.0.1:{PORT}", **{k.replace("_", "-"): v for k, v in headers.items()}}
    sent: list[dict[str, Any]] = []
    gone = asyncio.Event()
    asked: list[bool] = []

    async def receive() -> dict[str, Any]:
        if not asked:  # the request, once; then the client stays until it has what it came for
            asked.append(True)
            return {"type": "http.request", "body": body, "more_body": False}
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)
        if until and until in b"".join(m.get("body", b"") for m in sent):
            gone.set()

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", PORT),
    }

    async def run() -> None:
        await asyncio.wait_for(app(scope, receive, send), 10)

    asyncio.run(run())
    start = next(m for m in sent if m["type"] == "http.response.start")
    found = {k.decode(): v.decode() for k, v in start["headers"]}
    return start["status"], found, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


@pytest.fixture
def app(root: Path) -> Any:
    verbs.add(root, "Bursts of 20.", topic="limits/", sources=["design"])
    return server.application(root, TOKEN, PORT)


def test_only_the_token_opens_it_and_then_a_cookie_keeps_it_out_of_the_address(app: Any) -> None:
    assert _request(app)[0] == 401
    assert _request(app, query="token=wrong")[0] == 401
    status, headers, _ = _request(app, query=f"token={TOKEN}&x=1")
    assert status == 303 and headers["location"] == "/?x=1"
    cookie = headers["set-cookie"]
    assert cookie.startswith(f"hive_token_{PORT}={TOKEN};") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    status, headers, body = _request(app, cookie=f"other=1; hive_token_{PORT}={TOKEN}")
    assert status == 200 and b"<title>Hive</title>" in body
    assert "frame-ancestors 'none'" in headers["content-security-policy"] and headers["x-content-type-options"] == "nosniff"
    assert "access-control-allow-origin" not in headers


def test_another_host_or_another_site_is_refused(app: Any) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    assert _request(app, "/api/view", **auth, host="attacker.example:8765")[0] == 403  # DNS rebinding
    assert _request(app, "/api/view", **auth, origin="https://attacker.example")[0] == 403
    status, _, body = _request(app, "/api/view", **auth, origin=f"http://localhost:{PORT}")
    assert status == 200 and "limits/" in json.loads(body)["html"]


def test_the_event_stream_starts_with_where_the_hive_is(app: Any, root: Path) -> None:
    status, headers, body = _request(app, "/api/events", until=b"\n\n", authorization=f"Bearer {TOKEN}")
    assert status == 200 and headers["content-type"].startswith("text/event-stream")
    assert body.startswith(b"event: hello\ndata: ") and subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip().encode() in body


def test_a_tab_learns_its_page_changed_from_the_stream(app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    page = code.page_stamp()
    assert f'"page": "{page}"' in _request(app, "/", **auth)[2].decode()  # the page it loaded
    assert json.loads(_request(app, "/api/events", until=b"\n\n", **auth)[2].split(b"data: ", 1)[1])["page"] == page
    (tmp_path / "web" / "static").mkdir(parents=True)
    (tmp_path / "web" / "page.html").write_text("<html>")
    monkeypatch.setattr(code, "HERE", tmp_path)
    before = code.page_stamp()
    (tmp_path / "web" / "static" / "page.js").write_text("let a = 1;")
    assert code.page_stamp() != before  # a file of the page changed: a tab opened before offers to reload


def test_serve_is_not_something_a_batch_can_do() -> None:
    with pytest.raises(HiveError, match="not something a batch can do"):
        batch_commands("serve --port 9000\n")


# ── for real: a server on a free port ─────────────────────────────────────────


def test_a_page_listening_sees_a_note_written_elsewhere_as_it_is_committed(root: Path) -> None:
    sock = server.listen(0)
    running = server.server(root, sock, TOKEN, interval=0.1)
    thread = threading.Thread(target=running.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if running.started:
                break
            time.sleep(0.05)
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(f"{base}/api/view", timeout=5)
        assert refused.value.code == 401
        asked = urllib.request.Request(f"{base}/api/events", headers={"Authorization": f"Bearer {TOKEN}"})
        with urllib.request.urlopen(asked, timeout=10) as stream:
            assert stream.readline() == b"event: hello\n"
            note = verbs.add(root, "Written while a page listens.", topic="live/", sources=["the test"]).node
            event: dict[str, bytes] = {}
            while event.get("event") != b"commit":  # one event at a time: its lines, up to a blank one
                event = {}
                for line in iter(stream.readline, b"\n"):
                    name, _, value = line.rstrip(b"\n").partition(b": ")
                    event[name.decode()] = value
        data = json.loads(event["data"])
        assert data["type"] == "commit" and note.address in data["touched"]
        assert event["id"].decode() == data["head"]  # a page can say where it was when it reconnects
    finally:
        running.should_exit = True
        thread.join(10)
    assert not thread.is_alive()


def test_the_page_follows_the_hive_from_the_commit_it_shows_and_shows_the_same_views(app: Any, root: Path) -> None:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    auth = {"authorization": f"Bearer {TOKEN}"}
    _, _, shell = _request(app, **auth)
    assert f'"live": true, "head": "{head}"'.encode() in shell and b'src="/static/page.js"' in shell
    assert b"new EventSource(BASE + '/api/events')" in _request(app, "/static/page.js", **auth)[2]
    _, _, body = _request(app, "/api/view", query="at=p/limits", **auth)
    shown = json.loads(body)
    assert shown["topic"] == "limits" and "Bursts of 20." in shown["html"] and 'href="#/i/' in shown["html"]
    _, _, body = _request(app, "/api/history", query="topic=limits", **auth)
    assert json.loads(body)[0]["what"] == "add: Bursts of 20."
    assert json.loads(body)[0]["items"] == ["limits/bursts-of-20"]
    _, _, body = _request(app, "/api/history", query="limit=1", **auth)
    assert json.loads(body)[0]["items"] == ["limits/bursts-of-20"]
    _, _, body = _request(app, "/api/history", query="limit=50", **auth)
    newest = json.loads(body)
    _, _, body = _request(app, "/api/history", query="limit=50&skip=1", **auth)
    assert json.loads(body) == newest[1:] and newest[1:]
    _, _, body = _request(app, "/api/history", query="item=bursts", **auth)
    assert [row["what"] for row in json.loads(body)] == ["add: Bursts of 20."]
    _, _, body = _request(app, "/api/graph", **auth)
    graph = json.loads(body)
    drawn = {n["id"]: n for n in graph["nodes"]}
    assert graph["head"] == head
    assert drawn["limits/README"]["kind"] == "topic" and drawn["limits/README"]["title"] == "limits/"
    assert drawn["limits/bursts-of-20"]["kind"] == "finding" and drawn["limits/bursts-of-20"]["group"] == "Findings"
    assert {"s": "limits/bursts-of-20", "t": "limits/README", "rel": "tree"} in graph["edges"]
    assert _request(app, "/api/view", query="at=p/nowhere", **auth)[0] == 404


def test_history_pages_count_visible_changes_and_cross_hidden_commits(root: Path) -> None:
    topic = root / "limits"
    topic.mkdir()
    note = topic / "finding.md"
    for i in range(35):
        note.write_text(f"Finding {i}\n")
        _git(root, "add", "--", "limits/finding.md")
        _git(root, "commit", "-m", f"edit: Finding {i}")
        note.write_text(f"Finding {i} with pin\n")
        _git(root, "commit", "-am", f"pin: Finding {i}")
    # Even a full scan batch of hidden commits is not the end of history.
    for i in range(101):
        note.write_text(f"Pin refresh {i}\n")
        _git(root, "commit", "-am", f"pin: Refresh {i}")

    app = server.application(root, TOKEN, PORT)

    def history(skip: int, topic: str = "limits") -> list[dict[str, str]]:
        status, _, body = _request(app, "/api/history", query=f"topic={topic}&limit=30&skip={skip}",
                                   authorization=f"Bearer {TOKEN}")
        assert status == 200
        return json.loads(body)

    first = history(0)
    assert len(first) == 30
    assert [row["change"] for row in history(0, topic="")] == [row["change"] for row in first]
    second = history(len(first))
    assert [row["what"] for row in first + second] == [f"edit: Finding {i}" for i in reversed(range(35))]
    assert history(len(first) + len(second)) == []


def test_home_is_where_we_are_and_opening_the_page_is_a_visit(app: Any, root: Path, tmp_path: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    verbs.add(root, "Use a token bucket?", topic="limits/", tags=["@todo"])
    _, _, body = _request(app, "/api/graph", **auth)
    found = json.loads(body)["where"]
    assert not (tmp_path / "visits.json").exists()  # the data alone is no visit
    [limits] = found["topics"]
    assert (limits["name"], limits["id"], limits["marks"]) == ("Limits", "limits/README", [["○", "1 open"]])
    assert found["since"] == "This week" and found["todo"] == 1 and found["review"] == []
    _request(app, **auth)
    assert str(root.resolve()) in (tmp_path / "visits.json").read_text()


def test_the_graph_says_what_rests_on_what_and_what_may_be_affected(root: Path) -> None:
    fact = verbs.add(root, "Bursts of 20.", topic="limits/", sources=["design"]).node.address
    plan = verbs.add(root, "A token bucket, bursts of 20.", topic="limits/plans/", based_on=[fact]).node.address
    verbs.edit(root, fact, "Bursts of 60.")
    graph = page.graph_data(root)
    drawn = {n["id"]: n for n in graph["nodes"]}
    [based] = [e for e in graph["edges"] if e["rel"] == "based-on"]
    assert (based["s"], based["t"], based["state"]) == (plan, fact, deps.CHANGED) and "+Bursts of 60." in based["diff"]
    assert drawn[plan]["flag"] == "changed" and drawn[plan]["kind"] == "decision"
    assert {"s": "limits/plans/README", "t": "limits/README", "rel": "tree"} in graph["edges"]  # a topic in its topic
    assert drawn["limits/plans/README"]["topic"] == "limits"


def test_the_page_draws_with_the_libraries_served_next_to_it(root: Path) -> None:
    app = server.application(root, TOKEN, PORT)
    status, headers, page = _request(app, "/", authorization=f"Bearer {TOKEN}")
    assert status == 200 and all(f'src="/static/{name}"'.encode() in page for name in server.LIBRARIES)
    assert "script-src 'self'" in headers["content-security-policy"]  # this server's, no other site's
    status, headers, body = _request(app, "/static/cytoscape.min.js", authorization=f"Bearer {TOKEN}")
    assert status == 200 and headers["content-type"].startswith("text/javascript") and b"Cytoscape Consortium" in body[:400]
    status, _, body = _request(app, "/static/qrcode.js", authorization=f"Bearer {TOKEN}")
    assert status == 200 and b"Kazuhiko Arase" in body[:400] and b'src="/static/qrcode.js"' not in page  # when a link is shown
    for name, kind in (("driver.js", "text/javascript"), ("driver.css", "text/css")):  # the tour of a demo, loaded by it alone
        status, headers, _ = _request(app, f"/static/{name}", authorization=f"Bearer {TOKEN}")
        assert status == 200 and headers["content-type"].startswith(kind) and f"/static/{name}".encode() not in page
    for name, kind in server.OWN.items():  # the page's own script, style and logo, each as what it is
        status, headers, _ = _request(app, f"/static/{name}", authorization=f"Bearer {TOKEN}")
        assert status == 200 and headers["content-type"].startswith(kind)
    assert _request(app, "/static/../server.py", authorization=f"Bearer {TOKEN}")[0] == 404  # only those files
    assert _request(app, "/static/LICENSES.md", authorization=f"Bearer {TOKEN}")[0] == 404
    assert _request(app, "/static/cytoscape.min.js")[0] == 401  # and only with the token


def test_open_to_the_network_any_name_reaches_it_and_the_token_and_origin_still_guard_it(root: Path) -> None:
    verbs.add(root, "Bursts of 20.", topic="limits/", sources=["design"])
    app = server.application(root, TOKEN, PORT, open_to_network=True)
    lan = {"host": f"192.168.1.20:{PORT}"}
    assert _request(app, "/api/graph", **lan)[0] == 401  # the token, still
    assert _request(app, "/api/graph", **lan, authorization=f"Bearer {TOKEN}")[0] == 200
    assert _request(app, "/api/graph", **lan, authorization=f"Bearer {TOKEN}", origin=f"http://192.168.1.20:{PORT}")[0] == 200
    assert _request(app, "/api/graph", **lan, authorization=f"Bearer {TOKEN}", origin="https://attacker.example")[0] == 403


def test_what_people_and_agents_wrote_is_shown_as_text_never_as_html(root: Path) -> None:
    verbs.add(root, "<script>alert(1)</script> & <b>bold</b>", topic="x/")
    html = page.view(root, "p/x")["html"]
    assert "<script>" not in html and "&lt;script&gt;" in html and "&amp;" in html


# ── acting from the page ──────────────────────────────────────────────────────


def _act(app: Any, action: str, **fields: Any) -> tuple[int, dict[str, Any]]:
    """An action as the page sends it: JSON, signed in by the cookie, from the page's own origin."""
    status, _, body = _request(app, f"/api/act/{action}", method="POST", body=json.dumps(fields).encode(),
                               cookie=f"hive_token_{PORT}={TOKEN}", origin=f"http://127.0.0.1:{PORT}",
                               content_type="application/json")
    return status, json.loads(body or b"{}")


def test_a_first_visit_makes_its_topic_from_what_they_are_working_on(root: Path) -> None:
    app = server.application(root, TOKEN, PORT)
    status, said = _act(app, "add", line="Flights land Sunday 4 April at 22:50", start="Japan trip")
    assert status == 200 and said["done"] == "New topic japan-trip/" and said["id"].startswith("japan-trip/")
    assert topics.summary(root, "japan-trip") == "Japan trip"
    status, said = _act(app, "add", line="Book the ryokan @todo", start="Japan trip")
    assert said["id"].startswith("japan-trip/") and topics.summary(root, "japan-trip") == "Japan trip"
    _, said = _act(app, "add", line="Call the bank")  # skipped: the inbox
    assert said["id"].startswith("inbox/")


def test_the_line_with_details_is_the_title_and_the_details_its_text(app: Any, root: Path) -> None:
    status, said = _act(app, "add", line="Bucket sizes limits/ @api", details="Bursts of 20.\nRefilled at 100 a minute.")
    note = load(root, said["id"])
    assert status == 200 and said["id"].startswith("limits/") and note is not None
    assert note.title == "Bucket sizes" and "Refilled at 100 a minute." in note.content
    assert items.tags(note) == ["api"]


def test_the_page_writes_as_the_person_through_the_verbs(app: Any, root: Path) -> None:
    status, said = _act(app, "add", text="Each key refills 100 tokens a minute.", topic="limits", source=["the design"])
    assert status == 200 and said["done"].startswith('Finding "Each key refills')
    fact = said["id"]
    assert okf.is_human(str(load(root, fact).metadata["by"]))  # type: ignore[union-attr]  # the person's, not an agent's
    status, said = _act(app, "add", text="Build the bucket", topic="limits/", tags=["todo", "api"], based_on=[fact])
    todo = said["id"]
    assert status == 200 and items.is_open(load(root, todo)) and items.based_on(load(root, todo)) == [fact]  # type: ignore[arg-type]
    status, said = _act(app, "add", url="https://example.com/buckets", topic="limits/")
    assert status == 200 and items.to_read(load(root, said["id"]))  # type: ignore[arg-type]
    assert _act(app, "link", item=todo, rel="source", targets=[said["id"]])[0] == 200
    assert _act(app, "link", item=todo, rel="likes", targets=[said["id"]])[0] == 400  # a link that is not one
    assert _act(app, "tag", item=todo, add=["urgent"], remove=["api"])[0] == 200
    assert items.tags(load(root, todo)) == ["urgent"]  # type: ignore[arg-type]
    status, said = _act(app, "move", item=todo, to="work")
    assert status == 200 and said["id"].startswith("work/")
    status, said = _act(app, "done", item=said["id"], result="shipped")
    assert status == 200 and items.is_done(load(root, said["id"]))  # type: ignore[arg-type]
    status, said = _act(app, "edit", item="limits/README", text="Bursts of 20, refilled at 100 a minute.")
    assert status == 200 and load(root, "limits/README").content.strip().startswith("Bursts of 20")  # type: ignore[union-attr]


def test_a_change_sent_against_an_old_version_is_refused_with_what_changed(app: Any, root: Path) -> None:
    fact = _act(app, "add", text="Each key refills 100 tokens a minute.", topic="limits/", source=["design"])[1]["id"]
    status, _, body = _request(app, "/api/item", query=f"id={fact}", authorization=f"Bearer {TOKEN}")
    opened = json.loads(body)
    assert status == 200 and opened["content"] == "Each key refills 100 tokens a minute." and opened["version"]
    verbs.edit(root, fact, "Each key refills 120 tokens a minute.", trigger="pi/0.9")  # an agent, meanwhile
    status, said = _act(app, "edit", item=fact, text="Each key refills 110 tokens a minute.", version=opened["version"])
    assert status == 409 and "-Each key refills 100 tokens a minute." in said["diff"]
    assert "+Each key refills 120 tokens a minute." in said["diff"]
    assert load(root, fact).content.strip() == "Each key refills 120 tokens a minute."  # type: ignore[union-attr]
    fresh = json.loads(_request(app, "/api/item", query=f"id={fact}", authorization=f"Bearer {TOKEN}")[2])
    assert _act(app, "edit", item=fact, text="Each key refills 110 tokens a minute.", version=fresh["version"])[0] == 200


def test_the_diff_of_a_change_comes_only_from_a_version_the_item_had(app: Any, root: Path) -> None:
    fact = _act(app, "add", text="Each key refills 100 tokens a minute.", topic="limits/", source=["design"])[1]["id"]
    (root / "outside.txt").write_text("API_KEY = 'not for the page'\n")
    subprocess.run(["git", "add", "outside.txt"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "x", "--no-gpg-sign"], cwd=root, check=True)
    other = subprocess.run(["git", "rev-parse", "HEAD:outside.txt"], cwd=root, capture_output=True, text=True).stdout.strip()
    for version in ("HEAD:outside.txt", other, "HEAD"):
        status, said = _act(app, "edit", item=fact, text="Each key refills 110 tokens a minute.", version=version)
        assert status == 409 and said["diff"] == "" and "API_KEY" not in json.dumps(said), version


def test_history_stays_inside_the_hive(app: Any, root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    for topic in ("..", "../x", "limits/../..", str(root.parent), "/etc"):
        status, _, body = _request(app, "/api/history", query=urlencode({"topic": topic}), **auth)
        assert status == 404 and b"no topic" in body, topic


def test_no_note_can_end_the_page_s_data_early(app: Any, root: Path) -> None:
    verbs.add(root, "Hello <!--<script> and </script><b>", topic="limits/")
    _, _, shell = _request(app, authorization=f"Bearer {TOKEN}")
    data = shell.decode().split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0]
    assert "<" not in data and any("<!--<script>" in n["title"] for n in json.loads(data)["nodes"])


def test_a_link_comes_off_and_an_item_is_deleted_from_the_page(app: Any, root: Path) -> None:
    fact = _act(app, "add", text="Each key refills 100 tokens a minute.", topic="limits/", source=["design"])[1]["id"]
    plan = _act(app, "add", text="Buckets in Redis", topic="limits/", based_on=[fact], source=["the redis docs"])[1]["id"]
    assert _act(app, "link", item=plan, rel="source", targets=["the redis docs"], remove=True)[0] == 200
    status, said = _act(app, "link", item=plan, rel="based-on", targets=[fact], remove=True)
    assert status == 200 and items.based_on(load(root, plan)) == []  # type: ignore[arg-type]
    _act(app, "link", item=plan, rel="based-on", targets=[fact])
    status, said = _act(app, "delete", item=fact)
    assert status == 409 and said["again"] == "force" and "--force" not in said["error"]
    assert _act(app, "delete", item=fact, force=True)[0] == 200 and load(root, fact) is None
    assert items.based_on(load(root, plan)) == []  # type: ignore[arg-type]


def test_a_topic_is_renamed_from_the_page_and_what_rests_on_its_items_stays_fresh(app: Any, root: Path) -> None:
    fact = _act(app, "add", text="The pass costs 80,000 yen.", topic="trip/rail/", source=["jrpass.com"])[1]["id"]
    plan = _act(app, "add", text="No rail pass", topic="trip/", based_on=[fact])[1]["id"]
    status, said = _act(app, "move", item="trip/rail/README", to="trip/getting-around/")
    assert status == 200 and said["id"] == "trip/getting-around/README"
    assert said["done"] == "Moved trip/rail/ into trip/getting-around/"
    assert [d.state for d in deps.check(root, load(root, plan))] == [deps.SAME]  # type: ignore[arg-type]


def test_the_add_box_asks_where_it_was_learnt_and_what_it_rests_on_and_words_that_name_no_note_are_refused(
        app: Any, root: Path) -> None:
    fact = _act(app, "add", line="A 14-day pass costs 80,000 yen trip/ @rail", source="the JR ticket office")[1]["id"]
    found = load(root, fact)
    assert items.kind(found) == items.FINDING and "rail" in items.tags(found)  # type: ignore[arg-type]
    assert _act(app, "add", line="Buy single tickets trip/", based_on=[fact, "Sam hates long trains"])[0] == 400
    _act(app, "add", line="Sam hates long trains trip/")
    plan = _act(app, "add", line="Buy single tickets trip/", based_on=[fact, "Sam hates long trains"])[1]["id"]
    decided = load(root, plan)
    assert items.kind(decided) == items.DECISION and fact in items.based_on(decided)  # type: ignore[union-attr,arg-type]
    assert len(items.based_on(decided)) == 2  # type: ignore[arg-type]


def test_a_repeat_is_refused_and_can_be_sent_again_as_new(app: Any) -> None:
    text = "Rate limits: 100 requests a minute per key, with bursts of 20."
    assert _act(app, "add", text=text, topic="limits/", source=["design"])[0] == 200
    status, said = _act(app, "add", text=text + " Again.", topic="limits/", source=["design"])
    assert status == 409 and said["again"] == "new" and said["same"]
    assert _act(app, "add", text=text + " Again.", topic="limits/", source=["design"], new=True)[0] == 200


def test_a_line_as_hive_add_takes_it_is_previewed_then_added_where_the_person_is(app: Any, root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}

    def preview(line: str, where: str = "") -> dict[str, Any]:
        query = urllib.parse.urlencode({"q": line, "in": where})
        status, _, body = _request(app, "/api/preview", query=query, **auth)
        assert status == 200
        return json.loads(body)

    shown = preview("Book the hall @todo @venue events/")
    assert shown["kind"] == "to-do" and shown["topic"] == "events" and shown["new_topic"] and shown["tags"] == ["venue"]
    assert preview("A note, nowhere named", "limits")["topic"] == "limits"  # where the person is
    assert preview("A note https://example.com/a")["kind"] == "finding"
    assert preview("https://example.com/a")["kind"] == "to-do"
    assert preview("x a/ b/")["error"].startswith("two topics")
    assert preview("Bursts of 20 requests on top of the rate")["same"]["id"] == "limits/bursts-of-20"
    assert not (root / "events").exists()  # a preview writes nothing
    status, said = _act(app, "add", line="Book the hall for the spring meetup @todo @venue", default="limits")
    assert status == 200 and said["id"].startswith("limits/") and items.is_open(load(root, said["id"]))  # type: ignore[arg-type]
    status, said = _act(app, "add", line="Book the hall for the spring meetup @todo")
    assert status == 409 and said["again"] == "new" and "--" not in said["error"]  # no command-line wording
    assert _act(app, "add", line="Book the hall for the spring meetup @todo", new=True)[0] == 200


def test_an_item_written_like_another_has_only_its_own_history(app: Any) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    assert _act(app, "add", line="Book the hall for the spring meetup @todo events/")[0] == 200
    said = _act(app, "add", line="Book the hall for the spring meetup @todo events/spring/", new=True)[1]
    _, _, body = _request(app, "/api/history", query=f"item={said['id']}", **auth)
    assert len(json.loads(body)) == 1


def test_keep_from_the_page_records_what_was_checked(app: Any, root: Path) -> None:
    fact = _act(app, "add", text="Each key refills 100 tokens a minute.", topic="limits/", source=["design"])[1]["id"]
    plan = _act(app, "add", text="Plan: a token bucket in front of the API.", topic="plans/", based_on=[fact])[1]["id"]
    verbs.edit(root, fact, "Each key refills 120 tokens a minute.")
    assert deps.check(root, load(root, plan))[0].state == deps.CHANGED  # type: ignore[arg-type]
    assert _act(app, "keep", item=plan, note="the bucket takes 120")[0] == 200
    assert deps.check(root, load(root, plan))[0].state == deps.SAME  # type: ignore[arg-type]
    assert _act(app, "keep", item=plan, note="")[0] == 400  # kept already: nothing to review


def test_the_page_says_who_did_it_in_one_name_and_when_in_full(app: Any, root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    plan = _act(app, "add", text="A token bucket in front of the API.", topic="limits/", source=["design"])[1]["id"]
    verbs.edit(root, plan, "A token bucket, 100 a minute.", trigger="claude-code/2.1")
    rows = json.loads(_request(app, "/api/history", query=f"item={plan}", **auth)[2])
    assert [row["by"] for row in rows] == ["Claude Code", "You"] and rows[0]["at"].startswith("20")
    graph = json.loads(_request(app, "/api/graph", **auth)[2])
    drawn = {n["id"]: n for n in graph["nodes"]}
    assert drawn[plan]["by"] == "You" and "T" in drawn[plan]["when"]  # the page says it in the reader's time
    assert graph["name"] == root.name  # a hive not on your list goes by its folder's name, never its path


def test_the_page_lists_what_hive_review_says_to_clean_up_and_a_pin_comes_off(
        app: Any, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_NOW", "2026-01-01T00:00:00Z")
    verbs.edit(root, "limits/", "Rate limits: nothing decided yet.")
    monkeypatch.setenv("HIVE_NOW", "2026-02-01T00:00:00Z")
    dates = verbs.add(root, "Out on the 3rd.", topic="limits/").node.address
    for day in range(5):
        verbs.add(root, f"Day {day}.", topic="limits/", based_on=[dates])
    pinned = verbs.add(root, "Always ask first.", topic="limits/", tags=["@pinned"], sources=["the team"]).node.address
    graph = page.graph_data(root)
    cleanup = {(t["kind"], t["address"] or t["topic"]): t for t in graph["cleanup"]}
    assert cleanup[("source", dates)]["said"] == "5 notes based on it"
    assert not any(kind == "summary" for kind, _ in cleanup)  # a summary written before is not behind: it says what it says
    assert _act(app, "tag", item=pinned, remove=["@pinned"])[0] == 200
    assert not load(root, pinned).pinned


def test_an_item_is_replaced_with_a_reminder_from_the_page(app: Any, root: Path) -> None:
    _act(app, "add", text="Fares: about 51,000 yen in single tickets", topic="trip/")
    _act(app, "add", text="New fares: the pass went up", topic="trip/")
    old = _act(app, "add", text="No rail pass: single tickets.", topic="trip/", based_on=["Fares: about"])[1]["id"]
    status, said = _act(app, "add", text="Rail pass after all.", topic="trip/", based_on=["New fares"], replaces=[old],
                        remind="3m")
    assert status == 200 and "replaces" in said["done"]
    assert load(root, old).metadata["superseded_by"] == said["id"]  # type: ignore[union-attr]
    new = load(root, said["id"])
    assert new.metadata["x-hive-remind"] == "3m" and new.metadata["x-hive-remind-at"]  # type: ignore[union-attr]
    drawn = {n["id"]: n for n in page.graph_data(root)["nodes"]}
    assert drawn[said["id"]]["remind"] == "3m" and drawn[said["id"]]["replaces"] == ["No rail pass: single tickets."]
    assert _act(app, "add", text="Rail pass, again.", topic="trip/", replaces=[said["id"]])[0] == 400  # its links, again


def test_a_write_must_come_from_the_page_and_be_json(app: Any) -> None:
    note = json.dumps({"text": "Forged.", "topic": "x/"}).encode()
    cookie = {"cookie": f"hive_token_{PORT}={TOKEN}"}
    assert _request(app, "/api/act/add", method="POST", body=note, content_type="application/json", **cookie)[0] == 403
    form = {"origin": f"http://127.0.0.1:{PORT}", "content_type": "application/x-www-form-urlencoded", **cookie}
    assert _request(app, "/api/act/add", method="POST", body=b"text=Forged.", **form)[0] == 415
    script = {"authorization": f"Bearer {TOKEN}", "content_type": "application/json"}  # a script with the token
    assert _request(app, "/api/act/add", method="POST", body=note, **script)[0] == 200


def test_a_listed_hive_is_served_under_its_name_and_an_item_there_opens_in_it(root: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    init_hive(other)
    verbs.add(other, "Mika knows the night buses.", topic="tokyo/", name="buses")
    hives.add("mika", str(other))
    hives.add("mine", str(root))
    verbs.add(root, "Take the night bus.", topic="trip/", based_on=["mika:tokyo/buses"])
    app = server.application(root, TOKEN, PORT)
    cookie = {"cookie": f"hive_token_{PORT}={TOKEN}"}
    status, _, body = _request(app, "/api/graph", **cookie)
    graph = json.loads(body)
    assert status == 200 and graph["hive"] == "mine" and [h["name"] for h in graph["hives"] if h["here"]] == ["mine"]
    [there] = [n for n in graph["nodes"] if n["kind"] == "external"]
    assert there["title"] == "mika:tokyo/buses" and there["hive"] == ["mika", "tokyo/buses"]
    status, _, body = _request(app, "/h/mika/api/graph", **cookie)
    assert status == 200 and json.loads(body)["hive"] == "mika"
    assert any(n["title"] == "Mika knows the night buses." for n in json.loads(body)["nodes"])
    status, _, body = _request(app, "/h/mika/", **cookie)
    assert status == 200 and b'"base": "/h/mika"' in body
    assert _request(app, "/h/nobody/api/graph", **cookie)[0] == 404
    status, _, body = _request(app, "/h/mika/api/act/add", method="POST", body=json.dumps({"text": "Last bus 01:00.", "topic": "tokyo/"}).encode(),
                               origin=f"http://127.0.0.1:{PORT}", content_type="application/json", **cookie)
    assert status == 200 and any(n.title == "Last bus 01:00." for n in iter_nodes(other))


def test_your_hives_are_added_made_and_forgotten_from_the_page_and_no_folder_goes(root: Path, tmp_path: Path) -> None:
    app = server.application(root, TOKEN, PORT)

    def send(action: str, **data: Any) -> tuple[int, dict[str, Any]]:
        status, _, body = _request(app, f"/api/hives/{action}", method="POST", body=json.dumps(data).encode(),
                                   cookie=f"hive_token_{PORT}={TOKEN}", origin=f"http://127.0.0.1:{PORT}",
                                   content_type="application/json")
        return status, json.loads(body)

    assert send("add", name="mine", path=str(root))[0] == 200 and hives.path_of("mine") == root
    fresh = tmp_path / "notes"
    status, said = send("add", name="notes", path=str(fresh))
    assert status == 409 and said["again"] == "create" and not fresh.exists()
    assert send("add", name="notes", path=str(fresh), create=True, about="Day to day   notes. Not research.")[0] == 200 and hives.path_of("notes") == fresh
    assert about(fresh) == "Day to day notes. Not research."  # what it is for, said as it is made
    assert send("add", name="long", path=str(fresh), about="x" * 301)[0] == 400 and hives.path_of("long") is None
    assert send("add", name="9 lives", path=str(fresh))[0] == 400  # not a name
    status, said = send("remove", name="notes")
    assert status == 200 and "not touched" in said["done"] and hives.path_of("notes") is None and (fresh / "index.md").exists()
    assert _request(app, "/api/hives/add", method="POST", body=b"{}", content_type="application/json",
                    cookie=f"hive_token_{PORT}={TOKEN}")[0] == 403  # not from the page


def test_the_page_is_told_when_the_server_runs_older_code_and_only_the_service_restarts(root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}", "origin": f"http://127.0.0.1:{PORT}"}
    plain = server.application(root, TOKEN, PORT)
    assert json.loads(_request(plain, "/api/server", **auth)[2]) == {"outdated": False, "service": False, "page": code.page_stamp()}
    assert _request(plain, "/api/server/restart", method="POST", **auth)[0] == 400
    run_as_service = server.application(root, TOKEN, PORT, restart=lambda: None)
    assert json.loads(_request(run_as_service, "/api/server", **auth)[2])["service"] is True
    assert _request(run_as_service, "/api/server/restart", method="POST", **auth)[0] == 202


def test_undo_from_the_page_takes_back_the_change_its_toast_names(app: Any, root: Path) -> None:
    fact = _act(app, "add", text="Each key refills 100 tokens a minute.", topic="limits/", source=["design"])[1]
    status, deleted = _act(app, "delete", item=fact["id"])
    assert status == 200 and len(deleted["change"]) == 12 and load(root, fact["id"]) is None
    status, said = _act(app, "undo", change=deleted["change"])
    assert status == 200 and said["done"].startswith("Undid ") and said["change"] == ""
    assert load(root, fact["id"]) is not None
    _act(app, "edit", item=fact["id"], text="Each key refills 120 tokens a minute.")
    status, said = _act(app, "undo", change=fact["change"])
    assert status == 400 and "has changed since" in said["error"] and "undo that first" in said["error"]


def test_a_change_is_told_in_words_and_its_notes_followed_to_where_they_are_now(app: Any, root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    verbs.edit(root, "bursts", "Bursts of 30.")
    verbs.move(root, "bursts", "quotas/")
    rows = json.loads(_request(app, "/api/history", **auth)[2])
    added = next(r for r in rows if r["did"] == "Added")
    assert added["text"] == "Bursts of 20." and added["items"] == ["quotas/bursts-of-20"]  # written in limits/, now in quotas/
    edited = next(r for r in rows if r["did"] == "Updated")
    told = json.loads(_request(app, "/api/change", query=f"commit={edited['change']}", **auth)[2])
    assert told["notes"][0]["id"] == "quotas/bursts-of-20" and told["notes"][0]["did"] == "updated"
    assert "-Bursts of 20." in told["notes"][0]["diff"] and "+Bursts of 30." in told["notes"][0]["diff"]
    assert _request(app, "/api/change", query="commit=HEAD;rm", **auth)[0] == 404  # only a commit, by its hash


# ── Sync: hive sync from the page ─────────────────────────────────────────────


def _sync(app: Any, **fields: Any) -> tuple[int, dict[str, Any]]:
    status, _, body = _request(app, "/api/sync", method="POST" if fields else "GET", body=json.dumps(fields).encode(),
                               authorization=f"Bearer {TOKEN}", content_type="application/json")
    return status, json.loads(body)


def test_a_hive_with_no_remote_is_not_shared_and_a_sync_does_nothing(app: Any, root: Path) -> None:
    head = git.head(root)
    assert _sync(app) == (200, {"shared": False, "github": False, "every": 0, "choices": list(sharing.EVERY), "running": False,
                                "last": None})
    assert _sync(app, now=True)[1]["last"] is None
    assert git.head(root) == head


def test_sync_from_the_page_gets_what_others_shared_and_shares_what_was_written_here(tmp_path: Path) -> None:
    from clones import Hives, environment

    with environment():
        h = Hives(tmp_path)
        a, b = h["a"], h["b"]
        app = server.application(a, TOKEN, PORT)
        verbs.add(b, "The ferry leaves at nine", topic="trip/", sources=["timetable"], trigger=h.who("b"))
        h.sync("b")

        status, got = _sync(app, now=True)
        assert status == 200 and got["last"]["state"] == "pulled" and got["last"]["got"] == 1
        assert [n.title for n in iter_nodes(a) if n.title.startswith("The ferry")] == ["The ferry leaves at nine"]

        verbs.add(a, "The bus runs hourly", topic="trip/", sources=["bus timetable"], trigger=h.who("a"))
        sent = _sync(app, now=True)[1]["last"]
        assert (sent["state"], sent["sent"]) == ("pushed", 1)
        assert git.head(a) == subprocess.run(["git", "rev-parse", "main"], cwd=h.up, capture_output=True,
                                             text=True, check=True).stdout.strip()
        assert _sync(app, now=True)[1]["last"]["state"] == "even"


def test_with_a_github_app_sync_lists_its_empty_repositories_to_share_to(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import github

    def query(path: str) -> tuple[int, dict[str, Any]]:  # path: the query
        status, _, body = _request(app, "/api/sync", query=path, authorization=f"Bearer {TOKEN}")
        return status, json.loads(body)

    monkeypatch.setattr(github, "empty", lambda: [{"name": "alex/notes", "private": True, "empty": True}])
    assert query("repos=1") == (200, {"repos": [{"name": "alex/notes", "private": True, "empty": True}]})

    def unreachable() -> list[Any]:
        raise HiveError("GitHub could not be reached: timed out")

    monkeypatch.setattr(github, "empty", unreachable)
    assert query("repos=1") == (400, {"error": "GitHub could not be reached: timed out"})


def test_how_often_to_sync_is_this_clones_choice_kept_in_its_git_config(app: Any, root: Path) -> None:
    assert _sync(app, every=300)[1]["every"] == 300
    assert subprocess.run(["git", "config", sharing.KEY], cwd=root, capture_output=True, text=True).stdout.strip() == "300"
    assert server.application(root, TOKEN, PORT) and sharing.Sharing(root).every == 300
    assert _sync(app, every=7)[0] == 400
    assert _sync(app, every="300")[0] == 400
    assert _sync(app, every=0)[1]["every"] == 0
    assert subprocess.run(["git", "config", sharing.KEY], cwd=root, capture_output=True).returncode == 1


def test_a_sync_is_due_once_its_interval_has_passed_and_only_with_a_remote(root: Path) -> None:
    shared = sharing.Sharing(root)
    assert not shared.due()  # Off
    shared.set_every(60)
    assert not shared.due()  # no remote
    _git(root, "remote", "add", "origin", str(root.parent / "nowhere.git"))
    assert shared.due()
    shared.started = 1000.0
    assert not shared.due(now=1059.0) and shared.due(now=1060.0)
    failed = shared.run()["last"]
    assert failed["state"] == "refused" and "git fetch" in failed["said"]


def test_a_change_made_here_is_pushed_a_few_seconds_on_and_what_a_sync_merged_is_not(root: Path, tmp_path: Path) -> None:
    shared = sharing.Sharing(root)
    shared.made(git.head(root))
    assert shared.changed is None  # no remote: nowhere to push
    up = tmp_path / "up.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(up))
    _git(root, "remote", "add", "origin", str(up))
    shared.made(git.head(root))
    assert shared.changed is not None and not shared.due(now=shared.changed + 1)
    assert shared.due(now=shared.changed + sharing.SETTLE + 0.01)  # not on SETTLE itself: a float sum may land a hair below
    assert shared.run()["last"]["state"] == "pushed" and shared.changed is None
    shared.made(git.head(root))  # HEAD as the sync left it: nothing new to push
    assert shared.changed is None


def test_how_often_is_read_again_once_the_clones_config_changes(root: Path) -> None:
    shared = sharing.Sharing(root)
    assert shared.every == 0
    _git(root, "config", sharing.KEY, "600")  # hive sync --every 10m, while hive serve runs
    assert shared.every == 600


def test_a_remote_added_from_the_page_shares_the_hive_and_one_out_of_reach_is_taken_off(app: Any, root: Path,
                                                                                         tmp_path: Path) -> None:
    for wrong in ("", "-uhack", "ext::sh -c touch% /tmp/x", "two words"):
        assert _sync(app, remote=wrong)[0] == 400
    status, said = _sync(app, remote=str(tmp_path / "nowhere.git"))
    assert status == 400 and "could not be reached" in said["error"]
    assert not sharing.Sharing(root).shared()

    up = tmp_path / "up.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(up))
    status, said = _sync(app, remote=str(up))
    assert status == 200 and said["shared"] and said["last"]["state"] == "pushed"
    assert said["every"] == sharing.SHARED  # shared: it gets what others push every 5 minutes, unless set otherwise
    assert subprocess.run(["git", "rev-parse", "main"], cwd=up, capture_output=True, text=True).stdout.strip() == git.head(root)
    assert _sync(app, remote=str(up))[0] == 400  # shared already


def test_the_page_says_where_agents_reach_the_hives_from_outside_only_when_it_is_served(root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}

    def data(app: Any) -> dict[str, Any]:
        return json.loads(_request(app, **auth)[2].decode().split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0])

    alone = data(server.application(root, TOKEN, PORT))
    assert "outside" not in alone and "signed" not in alone and "public" not in alone
    assert data(server.application(root, TOKEN, PORT, outside="https://hive.example.com"))["outside"] == "https://hive.example.com"


def test_public_port_goes_with_public(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from hive.cli.main import main
    from hive.web import service

    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.setattr(service, "install", lambda *a, **k: pytest.fail("not installed"))
    assert main(["serve", "--public-port", "9001", "--no-open"]) != 0
    assert "--public-port goes with --public" in capsys.readouterr().err
    assert main(["serve", "--hives-folder", "made", "--no-open"]) != 0 and main(["mcp", "--hives-folder", "made"]) != 0
    assert capsys.readouterr().err.count("--hives-folder goes with --public") == 2
    assert main(["serve", "--public-host", "0.0.0.0", "--no-open"]) != 0
    assert "--public-host goes with --public" in capsys.readouterr().err
    assert main(["serve", "--install", "--public", "https://hive.example.com", "--public-host", "0.0.0.0"]) != 0
    assert "--public-host is for a container" in capsys.readouterr().err
    assert main(["serve", "--install", "--public", "https://hive.example.com"]) != 0  # nobody can sign in there yet
    said = capsys.readouterr().err
    assert "no admin yet" in said or "--public needs the extra" in said


def test_a_question_is_answered_from_the_notes_and_a_disagreement_can_be_linked(app: Any, root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    verbs.add(root, "The rail pass is worth it for two weeks", topic="trip/", sources=["smartex"], name="yes")
    made = page.act(root, "add", {"text": "The rail pass is not worth it for two weeks", "topic": "trip/", "source": ["Mika"]})
    assert made["against"] == {"id": "trip/yes", "title": "The rail pass is worth it for two weeks"} and not made["hints"]
    page.act(root, "link", {"item": made["id"], "rel": "contradicts", "targets": ["trip/yes"]})
    assert {"s": made["id"], "t": "trip/yes", "rel": "contradicts"} in page.graph_data(root)["mentions"]

    status, _, body = _request(app, "/api/ask", query="q=is+the+rail+pass+worth+it", **auth)
    said = json.loads(body)
    assert status == 200 and {h["address"] for h in said["hits"]} == {"trip/yes", made["id"]}
    assert all(h["beside"][0]["rel"] == "contradicts" and h["beside"][0]["address"] for h in said["hits"])
    assert json.loads(_request(app, "/api/ask", query="q=zeppelin", **auth)[2])["hits"] == []
    assert _request(app, "/api/ask", query="q=", **auth)[0] == 404 and _request(app, "/api/ask", query="q=rail")[0] == 401


def test_the_page_shows_what_a_new_assistant_reads_first_word_for_word(app: Any, root: Path) -> None:
    auth = {"authorization": f"Bearer {TOKEN}"}
    verbs.add(root, "The rail pass is worth it for two weeks", topic="trip/", sources=["smartex"], name="yes")
    status, _, body = _request(app, "/api/context", **auth)
    said = json.loads(body)
    assert status == 200 and said["text"] == context.context(root) and "trip/" in said["text"]
    assert said["tokens"] == round(len(said["text"]) / 4)
    assert _request(app, "/api/context")[0] == 401


def test_a_title_is_changed_from_the_page_and_an_edit_says_when_it_was_left(app: Any, root: Path) -> None:
    made = verbs.add(root, "The movers come on 14 March at 8am.", topic="move/", title="Movers: 14 March").node
    assert made.description == "Movers: 14 March"
    status, said = _act(app, "edit", item=made.address, text="The movers come on 21 March at 8am.")
    assert status == 200 and said["hints"][0].startswith('Its title still says 14: "Movers: 14 March"'), said
    status, said = _act(app, "edit", item=made.address, title="Movers: 21 March")
    note = load(root, made.address)
    assert status == 200 and note is not None and note.title == "Movers: 21 March"
    named = verbs.add(root, "The van needs a permit.", topic="move/", title="Permit").node
    _act(app, "edit", item=named.address, title="Parking permit")
    renamed = load(root, named.address)
    assert renamed is not None and (renamed.title, renamed.description) == ("Parking permit", "Parking permit")
    said = _act(app, "edit", item=made.address, text="The movers come on 21 March at 9am.")[1]
    assert not said["hints"]  # nothing the title says went from the text
    plain = verbs.add(root, "A title from its first line.", topic="move/").node
    said = _act(app, "edit", item=plain.address, text="Another first line.")[1]
    assert not said["hints"] and load(root, plain.address).title == "Another first line."  # type: ignore[union-attr]
