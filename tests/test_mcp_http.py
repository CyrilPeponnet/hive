"""`hive mcp --http`: the same tools over HTTP, for a harness that connects by address, behind a token."""

import io
import json
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")
pytest.importorskip("uvicorn")

from hive.core import log  # noqa: E402
from hive.core.store import init_hive, iter_nodes  # noqa: E402
from hive.mcp import server as mcp_server
from hive.model import verbs
from hive.web import server  # noqa: E402

TOKEN = "an-mcp-token"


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
    verbs.add(path, "Bursts of 20 per key.", topic="limits/", sources=["the design"])
    return path


@pytest.fixture
def mcp_url(root: Path):
    sock = server.listen(0)
    running = mcp_server.http_server(mcp_server.TokenGuard(mcp_server.http_app(root), TOKEN))
    thread = threading.Thread(target=running.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(100):
        if running.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
    running.should_exit = True
    thread.join(10)


def _post(url: str, message: dict[str, Any], session: str = "", token: str = TOKEN, **headers: str) -> tuple[int, dict[str, str], Any]:
    """One JSON-RPC message, as a harness sends it: (status, headers, the answer if there is one)."""
    sent = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers}
    if token:
        sent["Authorization"] = f"Bearer {token}"
    if session:
        sent["Mcp-Session-Id"] = session
    request = urllib.request.Request(url, data=json.dumps(message).encode(), headers=sent, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            body, got = answer.read().decode(), {k.lower(): v for k, v in answer.headers.items()}
            status = answer.status
    except urllib.error.HTTPError as error:
        return error.code, {}, None
    data = [line[6:] for line in body.splitlines() if line.startswith("data: ")] or ([body] if body.strip() else [])
    return status, got, json.loads(data[-1]) if data else None


def test_a_harness_connects_by_address_with_the_token(root: Path, mcp_url: str) -> None:
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test-harness", "version": "1.0"}}}
    assert _post(mcp_url, hello, token="")[0] == 401
    assert _post(mcp_url, hello, token="wrong")[0] == 401
    assert _post(mcp_url, hello, Origin="https://attacker.example")[0] == 403
    status, headers, answer = _post(mcp_url, hello)
    assert status == 200 and answer["result"]["serverInfo"]["name"] == "hive"
    session = headers.get("mcp-session-id", "")
    _post(mcp_url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
    _, _, listed = _post(mcp_url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session)
    assert [tool["name"] for tool in listed["result"]["tools"]] == list(mcp_server.TOOLS)
    _, _, about = _post(mcp_url, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                  "params": {"name": "hive_list", "arguments": {"topic": "limits/"}}}, session)
    assert "Bursts of 20 per key." in about["result"]["content"][0]["text"]
    _, _, noted = _post(mcp_url, {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                  "params": {"name": "hive_add", "arguments": {"text": "Refill every second.", "topic": "limits/",
                                                                               "source": ["the design"]}}}, session)
    assert noted["result"]["content"][0]["text"].startswith('Finding "Refill every second."')
    written = next(n for n in iter_nodes(root) if n.title == "Refill every second.")
    assert written.metadata["by"] == "test-harness/1.0"   # signed by the harness that wrote it, as over stdio


def test_each_call_is_logged_by_whom_and_how_it_ended_never_what_it_said(root: Path, mcp_url: str) -> None:
    out = io.StringIO()
    log.setup(stream=out, watch=False)
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test-harness", "version": "1.0"}}}
    session = _post(mcp_url, hello)[1].get("mcp-session-id", "")
    _post(mcp_url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
    for at, (name, arguments) in enumerate([("hive_add", {"text": "Refill every second.", "topic": "limits/", "source": ["the design"]}),
                                            ("hive_read", {"item": "nothing-like-this"})]):
        _post(mcp_url, {"jsonrpc": "2.0", "id": 2 + at, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, session)
    lines = out.getvalue().splitlines()
    assert re.fullmatch(r"\S+Z INFO calls tool=hive_add hive=hive by=test-harness/1.0 result=ok ms=\d+", lines[0])
    assert " tool=hive_read hive=hive by=test-harness/1.0 result=not-found ms=" in lines[1] and len(lines) == 2
    assert "Refill" not in out.getvalue() and "nothing-like-this" not in out.getvalue()
