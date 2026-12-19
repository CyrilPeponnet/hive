"""Defer: a note to review, left for later with a reason; it is out of the review until then, and back after."""

from pathlib import Path

import pytest

from hive.cli.main import main, run_batch
from hive.core.store import HiveError, init_hive, iter_nodes, load
from hive.mcp import server
from hive.model import items, verbs
from hive.tracking.review import CHANGED, review
from hive.views import context
from hive.views.item import item_data, item_text
from hive.web import page


@pytest.fixture
def hive(tmp_path: Path) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    return root


def _changed(root: Path) -> tuple[str, str]:
    fact = verbs.add(root, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    plan = verbs.add(root, "Take the 9:20 boat", topic="trip/", based_on=[fact]).node.address
    verbs.edit(root, fact, "The ferry runs every 30 min")
    return fact, plan


def test_a_deferred_note_waits_with_its_reason_and_an_assistant_is_told(hive: Path) -> None:
    _, plan = _changed(hive)
    said = verbs.defer(hive, plan, "asking the ferry company first", "1w")
    assert said.lines[0].startswith("Left for later, until ") and said.lines[0].endswith(": asking the ferry company first")
    assert not review(hive).flagged(plan)
    assert review(hive).deferred[plan]["why"] == "asking the ferry company first"
    told = context.context(hive)
    assert "Left for later · 1" in told and "Take the 9:20 boat: asking the ferry company first" in told
    assert "Nothing waiting for review" in told


def test_it_is_back_once_its_date_has_come(hive: Path) -> None:
    _, plan = _changed(hive)
    verbs.defer(hive, plan, "next week", "1w")
    node = load(hive, plan)
    assert node is not None and items.deferred(node)
    assert items.deferred(node, at="2999-01-01T00:00:00Z") is None


def test_keeping_it_ends_the_wait_and_a_reason_and_a_date_are_needed(hive: Path) -> None:
    _, plan = _changed(hive)
    with pytest.raises(HiveError, match="say why"):
        verbs.defer(hive, plan, "  ")
    with pytest.raises(HiveError, match="until when"):
        verbs.defer(hive, plan, "later", "ever")
    verbs.defer(hive, plan, "later")
    verbs.undo(hive)
    assert review(hive).flagged(plan) == CHANGED  # undone: to review again
    verbs.defer(hive, plan, "later")
    verbs.keep(hive, plan, "the 9:30 boat works too")
    node = load(hive, plan)
    assert node is not None and items.DEFERRED not in node.metadata and not review(hive).flagged(plan)


def test_from_the_page_it_is_left_for_later_and_the_note_says_so(hive: Path) -> None:
    _, plan = _changed(hive)
    with pytest.raises(HiveError, match="say why"):
        page.act(hive, "defer", {"item": plan})
    page.act(hive, "defer", {"item": plan, "why": "waiting for the timetable", "until": "1d"})
    node = next(n for n in page.graph_data(hive)["nodes"] if n["id"] == plan)
    assert node["deferred"]["why"] == "waiting for the timetable" and node["deferred"]["by"] and not node["flag"]


def test_from_the_command_line_an_assistant_and_a_batch(hive: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _, plan = _changed(hive)
    monkeypatch.setenv("HIVE_HOME", str(hive))
    assert main(["defer", plan, "asking", "the", "ferry", "company", "--until", "1d"]) == 0
    assert "Left for later" in capsys.readouterr().out
    assert review(hive).deferred[plan]["why"] == "asking the ferry company"
    verbs.undo(hive)
    said = server.tools(hive)["hive_defer"][0](item=plan, why="")
    assert said.startswith("error: say why")
    assert server.tools(hive)["hive_defer"][0](item=plan, why="the timetable changes in May").startswith("Left for later")
    verbs.undo(hive)
    run_batch(hive, f'defer {plan} "waits for May" --until 1m', "later")
    assert review(hive).deferred[plan]["why"] == "waits for May"


def test_an_update_and_what_it_leaves_to_do_are_one_change_undone_together(hive: Path) -> None:
    _, plan = _changed(hive)
    before = {n.address for n in iter_nodes(hive)}
    made = page.act(hive, "edit", {"item": plan, "text": "Take the 9:30 boat", "todo": "Tell Sam the new time"})
    todo = next(n for n in iter_nodes(hive) if n.address not in before)
    assert todo.title == "Tell Sam the new time" and items.is_open(todo) and items.based_on(todo) == [plan]
    assert todo.address.startswith("trip/") and not review(hive).flagged(plan)
    page.act(hive, "undo", {"change": made["change"]})
    assert {n.address for n in iter_nodes(hive)} == before and review(hive).flagged(plan) == CHANGED


def test_a_note_left_for_later_reads_as_not_settled_wherever_it_is_found(hive: Path) -> None:
    _, plan = _changed(hive)
    verbs.defer(hive, plan, "asking the ferry company first")
    assert "! Not settled, left for later until " in item_text(hive, plan)
    assert item_data(hive, plan)["waiting"].endswith(": asking the ferry company first")
    found = context.context(hive, about="9:20 boat")
    assert "asking the ferry company first: do not build on it yet" in found
