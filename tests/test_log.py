"""What Hive logs: a level per part, set at the start ($HIVE_LOG) and while it runs (hive log); lines on stderr only."""

import io
import json
import re

import pytest

from hive.cli.main import main
from hive.core import hives, log
from hive.core.store import HiveError


def test_a_server_logs_errors_and_each_call_unless_told(monkeypatch: pytest.MonkeyPatch) -> None:
    assert log.in_effect() == {"calls": "info", "access": "error", "sync": "error", "toolbox": "error", "github": "error", "server": "error"}
    assert set(log.in_effect(log.QUIET).values()) == {"error"}  # hive mcp over stdio
    monkeypatch.setenv("HIVE_LOG", "sync=debug")  # one part: the others as they were
    assert log.in_effect()["sync"] == "debug" and log.in_effect()["calls"] == "info"
    monkeypatch.setenv("HIVE_LOG", "warning,access=info")  # a level alone: every part, then the one named
    assert log.in_effect() == {**dict.fromkeys(log.PARTS, "warning"), "access": "info"}
    monkeypatch.setenv("HIVE_LOG", "callz=info")
    with pytest.raises(HiveError, match="HIVE_LOG: 'callz' is not a part: calls, access"):
        log.in_effect()
    monkeypatch.setenv("HIVE_LOG", "calls=loud")
    with pytest.raises(HiveError, match="'loud' is not a level: debug, info, warning, error, off"):
        log.in_effect()


def test_hive_log_changes_a_level_on_top_of_the_start_s_until_reset(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["log", "sync=debug", "calls=off"]) == 0
    said = capsys.readouterr().out
    assert re.search(r"^sync +debug$", said, re.M) and re.search(r"^calls +off$", said, re.M)
    assert "Set here: sync=debug,calls=off" in said
    assert (hives.config_file().parent / "log.yaml").read_text() == "levels: sync=debug,calls=off\n"  # beside hives.yaml
    assert main(["log", "calls=info"]) == 0 and log.changed() == "sync=debug,calls=info"  # the one named, changed
    assert main(["log", "debug"]) == 0 and log.changed() == "debug"  # every part: what was set before, gone
    assert main(["log", "toolbox=nope"]) == 2 and "'nope' is not a level" in capsys.readouterr().err and log.changed() == "debug"
    assert main(["log", "--reset", "sync=info"]) == 2
    assert main(["log", "--reset"]) == 0 and log.changed() == "" and log.in_effect()["sync"] == "error"
    assert not (hives.config_file().parent / "log.yaml").exists()


def test_a_line_says_when_how_bad_which_part_then_name_value_pairs(monkeypatch: pytest.MonkeyPatch) -> None:
    out = io.StringIO()
    log.setup(stream=out, watch=False)
    log.info("calls", tool="hive_add", hive="trip", by="claude-ai/1.0@alex", result="ok", ms=12, why=None)
    log.debug("calls", "not shown: calls are at info")
    log.info("sync", "not shown: sync is at error")
    log.error("sync", "round", hive="trip", why='a "quoted" reason')
    lines = out.getvalue().splitlines()
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ INFO calls tool=hive_add hive=trip by=claude-ai/1.0@alex result=ok ms=12", lines[0])
    assert lines[1].endswith(r'ERROR sync round hive=trip why="a \"quoted\" reason"') and len(lines) == 2
    monkeypatch.setenv("HIVE_LOG_FORMAT", "json")
    out = io.StringIO()
    log.setup(stream=out, watch=False)
    log.info("calls", tool="hive_list", ms=3)
    log.info("calls", "log-level", part="sync", level="debug")  # named as the line's own: kept, with a _
    said = [json.loads(line) for line in out.getvalue().splitlines()]
    assert {k: v for k, v in said[0].items() if k != "time"} == {"level": "info", "part": "calls", "msg": "", "tool": "hive_list", "ms": 3}
    assert said[1]["part"] == "calls" and said[1]["part_"] == "sync" and said[1]["level_"] == "debug"


def test_the_last_lines_are_kept_for_the_manage_page() -> None:
    log.setup(stream=io.StringIO(), watch=False)
    log.change("access=info")
    log.info("calls", tool="hive_add", result="ok")
    log.info("access", "signed in", person="alex")
    log.error("access", "refused", why="no such passkey")
    assert [line["text"] for line in log.recent()] == ["tool=hive_add result=ok", "signed in person=alex", "refused why=\"no such passkey\""]
    assert [line["text"] for line in log.recent(part="access", level="error")] == ['refused why="no such passkey"']
    assert log.recent(most=1)[0]["level"] == "error" and log.recent(most=1)[0]["part"] == "access"


def test_a_running_server_takes_a_change_within_seconds() -> None:
    log.setup(stream=io.StringIO(), watch=False)
    seen = log._stamp()
    log.file().write_text("levels: sync=debug\n")  # as hive log, from another process
    seen = log._looked(seen)
    assert log.recent() == [] and log._looked(seen) == seen
    log.debug("sync", "round", hive="trip")
    assert log.recent()[-1]["text"] == "round hive=trip"
    log.file().write_text("levels: sync=loud\n")  # written by hand, wrong: said, the levels kept
    log._looked(seen)
    assert "log levels not changed" in log.recent()[-1]["text"] and "'loud' is not a level" in log.recent()[-1]["text"]
