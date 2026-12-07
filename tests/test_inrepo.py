"""A hive as a folder of a larger repository, next to code: it commits, restores and reads only its own files."""

import subprocess
from pathlib import Path

import pytest

from hive.core import git
from hive.core.store import HiveError, batch, init_hive, is_hive, load, node_path, not_items
from hive.model import verbs
from hive.tracking import deps

APP = "LIMIT = 50\n\ndef allowed(n):\n    return n <= LIMIT\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A code repository with a README and one module, and work in progress: one change staged, one not."""
    for key, value in {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),
    }.items():
        monkeypatch.setenv(key, value)
    top = tmp_path / "lab"
    (top / "src").mkdir(parents=True)
    (top / "README.md").write_text("# The lab\n\nCode and data.\n")
    (top / "src" / "app.py").write_text(APP)
    (top / "src" / "other.py").write_text("X = 1\n")
    _git(top, "init", "-b", "main")
    _git(top, "add", "-A")
    _git(top, "commit", "-m", "start")
    (top / "src" / "other.py").write_text("X = 2\n")
    _git(top, "add", "src/other.py")  # staged, not committed
    (top / "src" / "app.py").write_text(APP + "# work in progress\n")  # changed, not staged
    monkeypatch.chdir(top)
    return top


@pytest.fixture
def hive(repo: Path) -> Path:
    root = repo / "notebook"
    init_hive(root, in_repo=True)
    return root


def _work_in_progress_intact(repo: Path) -> None:
    status = _git(repo, "status", "--porcelain", "--", "src")
    assert "M  src/other.py" in status  # still staged
    assert " M src/app.py" in status  # still changed, unstaged
    assert (repo / "src" / "app.py").read_text().endswith("# work in progress\n")


def test_a_hive_in_a_folder_commits_only_its_own_files(repo: Path, hive: Path) -> None:
    assert is_hive(hive) and not (hive / ".git").exists()
    verbs.add(hive, "The limit is 50.", topic="lab/")
    files = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert files and all(f.startswith("notebook/") for f in files)
    _work_in_progress_intact(repo)


def test_a_failed_batch_restores_only_the_hive(repo: Path, hive: Path) -> None:
    kept = verbs.add(hive, "Kept.", topic="lab/").node.address
    with pytest.raises(RuntimeError), batch(hive, "two notes"):
        verbs.add(hive, "Written in the batch.", topic="lab/")
        raise RuntimeError("the batch fails")
    assert [n.address for n in [load(hive, kept)] if n] == [kept]
    assert not any("written-in-the-batch" in p.name for p in hive.rglob("*.md"))
    _work_in_progress_intact(repo)


def test_the_rest_of_the_repository_is_not_part_of_the_hive(repo: Path, hive: Path) -> None:
    verbs.add(hive, "A note.", topic="lab/")
    assert not_items(hive) == []  # the repository's README is not a broken item
    assert git.changed(git.EMPTY_TREE, hive)  # paths relative to the hive's folder
    assert all(not path.startswith("notebook/") for _, _, path in git.changed(git.EMPTY_TREE, hive))


def test_dependencies_between_items_go_stale_in_a_folder(hive: Path) -> None:
    fact = verbs.add(hive, "Fact: the limit is 50.", topic="lab/").node.address
    plan = verbs.add(hive, "Plan: allow up to 50.", topic="lab/", based_on=[fact]).node.address
    assert {d.target: d.state for d in deps.check(hive, load(hive, plan))}[fact] == deps.SAME
    verbs.edit(hive, fact, "Fact: the limit is 75.")
    assert {d.target: d.state for d in deps.check(hive, load(hive, plan))}[fact] == deps.CHANGED


def test_a_note_pins_code_in_the_same_repository(repo: Path, hive: Path) -> None:
    _git(repo, "commit", "-m", "wip", "--", "src/app.py", "src/other.py")
    note = verbs.add(hive, "The limit is 50.", topic="lab/", sources=["src/app.py:1"]).node.address
    assert "src/app.py" in node_path(hive, note).read_text()
    assert not [d for d in deps.check(hive, load(hive, note)) if d.state != deps.SAME]
    (repo / "src" / "app.py").write_text(APP.replace("50", "75"))
    _git(repo, "commit", "-am", "raise the limit")
    assert [d.state for d in deps.check(hive, load(hive, note))] == [deps.CHANGED]


def test_init_in_a_repository_refuses_what_would_mix(tmp_path: Path, repo: Path) -> None:
    with pytest.raises(HiveError, match="not inside a git repository"):
        init_hive(tmp_path / "elsewhere" / "notebook", in_repo=True)
    with pytest.raises(HiveError, match="top of its repository"):
        init_hive(repo, in_repo=True)
    with pytest.raises(HiveError, match="not empty"):
        init_hive(repo / "src", in_repo=True)


def test_a_repository_holding_a_hive_in_a_folder_is_not_itself_a_hive(tmp_path: Path) -> None:
    from hive.core.store import HiveError, hive_inside, init_hive, is_hive, require_hive

    repo = tmp_path / "research"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    init_hive(repo / "notebook", in_repo=True)
    assert is_hive(repo / "notebook") and not is_hive(repo)  # read from the root, every link would point nowhere
    assert hive_inside(repo) == repo / "notebook"
    with pytest.raises(HiveError, match="the hive in it is .*notebook"):
        require_hive(repo)


def test_undo_in_a_folder_takes_back_only_the_hive_s_files(repo: Path, hive: Path) -> None:
    fact = verbs.add(hive, "The limit is 50.", topic="lab/", sources=["src/app.py:1"]).node.address
    plan = verbs.add(hive, "Allow 50 a minute.", topic="lab/", based_on=[fact]).node.address
    verbs.edit(hive, fact, "The limit is 60.")
    verbs.keep(hive, plan, "60 is fine")
    before = _git(repo, "log", "--format=%H")
    verbs.undo(hive)
    made = _git(repo, "log", "-1", "--format=%s%n%b", "--name-only")
    assert made.startswith("undo: keep: ") and all(line.startswith("notebook/") for line in made.split("\n\n")[-1].split())
    assert _git(repo, "log", "--format=%H").endswith(before)  # one more commit, nothing rewritten
    _work_in_progress_intact(repo)
    assert deps.check(hive, load(hive, plan))[0].state == deps.CHANGED  # type: ignore[arg-type]
