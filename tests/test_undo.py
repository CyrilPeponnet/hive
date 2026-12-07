"""hive undo: a change taken back as a new commit, with its pin, or refused while a later change holds its files."""

import subprocess
from pathlib import Path

import pytest

from hive.core.store import HiveError, init_hive, iter_nodes, load
from hive.model import verbs
from hive.tracking.review import CHANGED, review

AGENT = "claude-code/2.1"


@pytest.fixture
def hive(tmp_path: Path) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    return root


def _subjects(root: Path) -> list[str]:
    return subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True).stdout.splitlines()


def _changed_ferry(root: Path) -> tuple[str, str, str]:
    """A fact, two notes based on it, and the fact changed since: both are to review."""
    fact = verbs.add(root, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    plan = verbs.add(root, "Take the 9:20 boat", topic="trip/", based_on=[fact]).node.address
    seat = verbs.add(root, "Sit on the left", topic="trip/", based_on=[fact]).node.address
    verbs.edit(root, fact, "The ferry runs every 30 min")
    return fact, plan, seat


def test_an_undone_keep_is_to_review_again(hive: Path) -> None:
    _, plan, seat = _changed_ferry(hive)
    verbs.keep(hive, plan, "the 9:30 boat is fine too")
    assert not review(hive).flagged(plan)
    said = verbs.undo(hive)
    assert said.lines[0].startswith("Undid ") and "Take the 9:20 boat" in said.lines[0]
    assert review(hive).flagged(plan) == review(hive).flagged(seat) == CHANGED
    assert _subjects(hive)[0].startswith("undo: keep: ")


def test_an_undone_keep_all_puts_every_note_back_to_review(hive: Path) -> None:
    fact, plan, seat = _changed_ferry(hive)
    assert verbs.keep(hive, fact, "every boat still runs").lines[0].startswith("Kept 2 notes based on")
    assert not review(hive).flagged(plan) and not review(hive).flagged(seat)
    verbs.undo(hive)
    assert review(hive).flagged(plan) == review(hive).flagged(seat) == CHANGED


def test_an_undone_add_is_gone_with_the_pin_it_made(hive: Path) -> None:
    fact = verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    made = verbs.add(hive, "Take the 9:20 boat", topic="trip/", based_on=[fact]).node
    assert _subjects(hive)[0].startswith("pin: ")  # an add in a batch pins what it is based on in a second commit
    verbs.undo(hive)
    assert load(hive, made.address) is None and load(hive, fact) is not None
    assert not (hive / f"{made.address}.md").exists()
    verbs.undo(hive)  # the one before it, now: the fact
    assert load(hive, fact) is None and not (hive / "trip").exists()


def test_an_undone_delete_brings_it_back_as_it_was(hive: Path) -> None:
    fact = verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    before = (hive / f"{fact}.md").read_bytes()
    verbs.delete(hive, fact)
    assert load(hive, fact) is None
    verbs.undo(hive)
    assert (hive / f"{fact}.md").read_bytes() == before


def test_undo_is_refused_while_a_later_change_holds_its_file(hive: Path) -> None:
    fact = verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    verbs.edit(hive, fact, "The ferry runs every 30 min", trigger=AGENT)
    with pytest.raises(HiveError, match=r'has changed since: [0-9a-f]{7} "edit: .*" by claude-code/2.1; undo that first'):
        verbs.undo(hive)  # the person's last change is the add, and the agent's edit came after it
    assert verbs.undo(hive, trigger=AGENT).lines[0].startswith("Undid ")  # the agent's own, the last one
    verbs.undo(hive)
    assert not iter_nodes(hive) or all(n.kind == "topic" for n in iter_nodes(hive))


def test_undo_takes_back_the_change_named_and_never_the_hive_itself(hive: Path) -> None:
    first = verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=hive, capture_output=True, text=True).stdout.strip()
    second = verbs.add(hive, "Take the 9:20 boat", topic="plans/").node.address
    verbs.undo(hive, head)
    assert load(hive, first) is None and load(hive, second) is not None
    with pytest.raises(HiveError, match="is no change to this hive"):
        verbs.undo(hive, "nothing-like-this")
    root = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=hive, capture_output=True, text=True).stdout.strip()
    with pytest.raises(HiveError, match="that change made the hive"):
        verbs.undo(hive, root)
