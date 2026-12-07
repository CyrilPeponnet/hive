import importlib.util
import subprocess
from pathlib import Path

from hive.core.store import init_hive, load
from hive.model import verbs
from hive.tracking import review

_SPEC = importlib.util.spec_from_file_location("migrate", Path(__file__).parents[1] / "scripts" / "migrate_vocabulary.py")
assert _SPEC and _SPEC.loader
migrate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migrate)

PLAN = """---
type: Note
title: Take the 9:20 boat
description: Take the 9:20 boat
sources:
- resource: /{ferry}.md
  x-hive-relies:
    seen: {seen}
    reviewed: '2030-01-01T00:00:00Z'
    by: human:you
---
It follows from [the ferry]({name}.md "depends-on").
"""

OLD = """---
type: Note
title: Sam prefers a ryokan
description: Sam prefers a ryokan
x-hive-for: 3m
stale_after: '2030-04-01T00:00:00Z'
x-hive-record:
  by: human:you
  at: '2030-01-01T00:00:00Z'
  why: the timetable then
---
Sam said so.
"""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=root, capture_output=True, text=True, check=True).stdout


def _commit(root: Path) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "old keys")
    return _git(root, "rev-parse", "--short=12", "HEAD").strip()


def _log(root: Path) -> list[str]:
    return _git(root, "log", "--format=%s").splitlines()


def test_the_migration_rewrites_the_old_keys_once_and_what_was_the_same_stays_the_same(tmp_path: Path) -> None:
    root = tmp_path / "hive"
    init_hive(root)
    ferry = verbs.add(root, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    seen = _git(root, "rev-parse", "--short=12", "HEAD").strip()
    (root / "trip" / "plan.md").write_text(PLAN.format(ferry=ferry, seen=seen, name=ferry.split("/")[-1]))
    (root / "trip" / "sam.md").write_text(OLD)
    (root / "trip" / "README.md").write_text("---\ntype: Topic\ntitle: trip\ndescription: Where things stand in trip/\n---\nBoats.\n")
    seen = _commit(root)
    # Based on the plan, whose text says "depends-on": the same words, once that is "based-on"
    (root / "trip" / "boat.md").write_text(PLAN.format(ferry="trip/plan", seen=seen, name="plan").replace("9:20", "9:20 seat"))
    _commit(root)

    assert migrate.migrate(root) == ["trip/README", "trip/boat", "trip/plan", "trip/sam"]
    text = "".join((root / "trip" / f"{name}.md").read_text() for name in ("plan", "sam", "README"))
    for old in ("x-hive-relies", "x-hive-for:", "stale_after", "x-hive-record", "why:", "depends-on", "Where things"):
        assert old not in text
    sam, plan = load(root, "trip/sam"), load(root, "trip/plan")
    assert sam is not None and sam.metadata["x-hive-snapshot"]["note"] == "the timetable then"
    assert sam.metadata["x-hive-remind"] == "3m" and sam.metadata["x-hive-remind-at"]
    assert plan is not None and [link.rel for link in plan.links if link.to == ferry] == ["based-on"]
    assert "Summary of trip/" in (root / "trip" / "README.md").read_text()
    state = review.review(root)
    assert not state.flagged("trip/plan") and not state.flagged("trip/boat")  # a link's type is renamed, not what it says
    made = _log(root)
    assert made[0].startswith(("migrate: ", "pin: ")) and any(m.startswith("migrate: ") for m in made[:2])

    assert migrate.migrate(root) == [] and _log(root) == made  # again: nothing to change
