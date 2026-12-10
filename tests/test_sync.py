"""Clones of one hive through a bare remote, with hive's merge driver: every pair of verbs on one item, from two
clones, both push orders, an idle and a busy merge; then setup, the fallback without the driver, undo and
history across merges, the check, and two pushes racing."""

import itertools
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from clones import Hives, copy_hives, environment, git, problems

from hive.core import merge, sync
from hive.core.store import HiveError, init_hive, iter_nodes, load
from hive.model import verbs
from hive.tracking.review import MERGED, review
from hive.views import review as review_view

ITEM = "trip/ferry"


@pytest.fixture(autouse=True)
def _clock() -> object:
    with environment():
        yield


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Hives:
    """A to-do with a source and a tag, a note to link it to and a topic summary, on both clones."""
    with environment():
        h = Hives(tmp_path_factory.mktemp("template"))
        a, who = h["a"], h.who("a")
        h.clock.tick()
        verbs.add(a, "Check the ferry times", topic="trip/", tags=["@todo", "@old"], sources=["timetable"],
                  name="ferry", trigger=who)
        h.clock.tick()
        verbs.add(a, "The bus runs hourly", topic="trip/", sources=["bus timetable"], name="bus", trigger=who)
        h.clock.tick()
        verbs.edit(a, "trip/", "Two weeks in Japan", trigger=who)
        h.even()
        h.handle = load(a, ITEM).metadata["handle"]  # type: ignore[attr-defined]
        h.at = h.clock.at  # type: ignore[attr-defined]
        return h


# --- the verbs, and what each one leaves that a merge must keep -----------------

Act = Callable[[Path, str, str], None]


def _undo(root: Path, ref: str, who: str) -> None:
    verbs.tag(root, ref, [f"@tmp-{who[4]}"], trigger=who)
    verbs.undo(root, trigger=who)


ACTS: dict[str, Act] = {
    "append": lambda r, ref, who: verbs.edit(r, ref, append=f"Paragraph from {who}", trigger=who),
    "content": lambda r, ref, who: verbs.edit(r, ref, f"Rewritten by {who}", trigger=who),
    "title": lambda r, ref, who: verbs.edit(r, ref, title=f"Title by {who}", trigger=who),
    "source": lambda r, ref, who: verbs.edit(r, ref, sources=[f"source by {who}"], trigger=who),
    "tag": lambda r, ref, who: verbs.tag(r, ref, [f"@from-{who[4]}"], trigger=who),
    "untag": lambda r, ref, who: verbs.tag(r, ref, remove=["@old"], trigger=who),
    "pin": lambda r, ref, who: verbs.tag(r, ref, ["@pinned"], trigger=who),
    "done": lambda r, ref, who: verbs.done(r, ref, f"result by {who}", trigger=who),
    "ruled-out": lambda r, ref, who: verbs.done(r, ref, f"ruled out by {who}", ruled_out=True, trigger=who),
    "link": lambda r, ref, who: verbs.link(r, ref, "based-on", ["trip/bus"], trigger=who),
    "move": lambda r, ref, who: verbs.move(r, ref, f"away-{who[4]}/", trigger=who),
    "delete": lambda r, ref, who: verbs.delete(r, ref, trigger=who),
    "undo": _undo,
    "summary": lambda r, ref, who: verbs.edit(r, "trip/", f"Summary by {who}", trigger=who),
}
NAMES = list(ACTS)
UNCHANGED = {"undo", "summary"}  # leave the item as it was
TEXT = {"append", "content", "done", "ruled-out", "title"}  # where two of them meet, the order shows


def _raw(h: Hives, name: str, handle: str) -> str:
    found = h.by_handle(name, handle)
    return (h[name] / f"{found[0].address}.md").read_text() if found else ""


def _check(h: Hives, act: str, who: str, other: str, handle: str) -> None:
    """What `act` left is in the merged hive."""
    found = h.by_handle("a", handle)
    if act == "delete":
        assert not found if other in UNCHANGED | {"delete"} else len(found) == 1, (act, other)
        return
    if act in UNCHANGED - {"summary"} and other == "delete":
        assert not found
        return
    if act == "summary":
        page = load(h["a"], "trip/README")
        assert page is not None and f"Summary by {who}" in page.content
        return
    if other == "delete" and act in UNCHANGED:
        return
    assert len(found) == 1, (act, other, [n.address for n in found])
    node, raw = found[0], _raw(h, "a", handle)
    letter = who[4]
    if act in ("append", "content", "title", "source"):
        said = {"append": f"Paragraph from {who}", "content": f"Rewritten by {who}", "title": f"Title by {who}",
                "source": f"source by {who}"}[act]
        assert said in raw, (act, other)
    elif act == "tag":
        assert f"from-{letter}" in node.labels
    elif act == "untag":
        assert "old" not in node.labels
    elif act == "pin":
        assert node.pinned
    elif act in ("done", "ruled-out"):
        assert node.metadata.get("status") == "done" and f"by {who}" in node.content
        if act == "ruled-out":
            assert "ruled-out" in node.labels
    elif act == "link":
        assert any(link.to == "trip/bus" and link.rel == "based-on" for link in node.links)
    elif act == "move":
        tops = {node.address.split("/")[0]}
        assert tops <= {"away-a", "away-b"}, node.address
        if other != "move":
            assert node.address == f"away-{letter}/ferry"
    elif act == "undo":
        assert f"tmp-{letter}" not in node.labels


def _fingerprint(h: Hives, handle: str, with_text: bool, with_page: bool = True) -> tuple:
    found = h.by_handle("a", handle)
    page = load(h["a"], "trip/README")
    if not found:
        return ("gone", page.content if page and with_page else "")
    node = found[0]
    sources = sorted(str(s.get("resource")) for s in node.original.get("sources", []))
    return (node.address, sorted(node.labels), node.pinned, sources, node.metadata.get("status"),
            node.title if with_text else "", node.content if with_text else "", page.content if page and with_page else "")


def _run(template: Hives, place: Path, mine: str, yours: str, first: str, busy: bool) -> Hives:
    h = copy_hives(template, place)
    handle = template.handle  # type: ignore[attr-defined]
    for name, act in (("a", mine), ("b", yours)):
        h.clock.tick()
        ACTS[act](h[name], handle, h.who(name))
    second = "b" if first == "a" else "a"
    assert h.sync(first).state == "pushed"
    done = h.sync(second, busy=busy)
    assert done.state == "pushed" and done.merged, done
    h.even()
    heads = {git(h[n], "rev-parse", "HEAD") for n in "ab"}
    assert len(heads) == 1
    assert git(h["a"], "rev-parse", "HEAD^{tree}") == git(h["b"], "rev-parse", "HEAD^{tree}")
    for name in "ab":
        assert not problems(h[name]), problems(h[name])
        assert not git(h[name], "status", "--porcelain")
    return h


PAIRS = list(itertools.combinations_with_replacement(NAMES, 2))


@pytest.mark.parametrize("busy", [False, True], ids=["idle", "busy"])
@pytest.mark.parametrize(("mine", "yours"), PAIRS, ids=[f"{m}+{y}" for m, y in PAIRS])
def test_two_clones_change_one_item(template: Hives, tmp_path: Path, mine: str, yours: str, busy: bool) -> None:
    handle = template.handle  # type: ignore[attr-defined]
    prints = []
    for first in "ab":
        h = _run(template, tmp_path / f"first-{first}", mine, yours, first, busy)
        _check(h, mine, h.who("a"), yours, handle)
        _check(h, yours, h.who("b"), mine, handle)
        if mine not in TEXT and yours not in TEXT:
            node = h.by_handle("a", handle)
            assert not node or merge.LABEL not in node[0].labels, (mine, yours)
        prints.append(_fingerprint(h, handle, not ({mine, yours} <= TEXT), with_page=(mine, yours) != ("summary",) * 2))
    assert prints[0] == prints[1]  # whichever side pushed first


# --- setup ------------------------------------------------------------------------


def test_init_writes_the_attributes_and_the_config(tmp_path: Path) -> None:
    root = tmp_path / "hive"
    init_hive(root)
    assert (root / ".gitattributes").read_text() == "*.md merge=hive\n"
    assert "merge-driver %O %A %B %P" in git(root, "config", "merge.hive.driver")
    assert ".gitattributes" in git(root, "ls-files")
    assert git(root, "check-attr", "merge", "trip/x.md") == "trip/x.md: merge: hive"


def test_setup_on_an_existing_clone_once(tmp_path: Path) -> None:
    root = tmp_path / "hive"
    init_hive(root)
    (root / ".gitattributes").unlink()
    git(root, "commit", "-qam", "older hive")
    git(root, "config", "--unset", "merge.hive.driver")
    assert sync.setup(root)
    assert sync.configured(root) and (root / ".gitattributes").exists()
    assert git(root, "log", "-1", "--format=%s").startswith("init: merge items")
    assert not sync.setup(root)  # nothing to do the second time


def test_in_repo_hive_attributes_stay_in_its_folder(tmp_path: Path) -> None:
    repo = tmp_path / "code"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "code")
    init_hive(repo / "notebook", in_repo=True)
    assert (repo / "notebook" / ".gitattributes").exists() and not (repo / ".gitattributes").exists()
    assert git(repo, "check-attr", "merge", "README.md") == "README.md: merge: unspecified"


def test_without_the_driver_git_merges_as_usual_and_sync_still_resolves(tmp_path: Path) -> None:
    h = Hives(tmp_path, driver=False)
    for name in "ab":
        git(h[name], "config", "--unset-all", "merge.hive.driver", check=False)
    h.clock.tick()
    verbs.add(h["a"], "The ferry runs every 20 min", topic="trip/", name="ferry", sources=["timetable"])
    h.even()
    verbs.edit(h["a"], "trip/ferry", append="From a")
    verbs.edit(h["b"], "trip/ferry", append="From b")
    git(h["a"], "commit", "-qm", "x", check=False)
    h.sync("a")
    plain = tmp_path / "plain"
    git(tmp_path, "clone", "-q", str(h.up), "plain")
    git(h["b"], "fetch", "-q")
    attempt = subprocess_merge(h["b"])
    assert attempt.returncode != 0 and "<<<<<<<" in (h["b"] / "trip/ferry.md").read_text()  # git's own merge
    git(h["b"], "merge", "--abort")
    assert h.sync("b").state == "pushed"  # resolved without the driver
    text = (h["b"] / "trip/ferry.md").read_text()
    assert "From a" in text and "From b" in text and "<<<<<<<" not in text
    assert plain.exists()


def subprocess_merge(root: Path):  # noqa: ANN201
    import subprocess

    return subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=root, capture_output=True, text=True,
                          check=False)


# --- review ---------------------------------------------------------------------


def _clash(tmp_path: Path) -> Hives:
    h = Hives(tmp_path)
    h.clock.tick()
    verbs.add(h["a"], "The ferry runs every 20 min", topic="trip/", name="ferry", sources=["timetable"])
    h.even()
    h.clock.tick()
    verbs.edit(h["a"], "trip/ferry", "The ferry runs every 25 min")
    h.clock.tick()
    verbs.edit(h["b"], "trip/ferry", "The ferry runs every 30 min")
    h.even()
    return h


def test_a_merge_that_kept_both_is_to_review_until_kept(tmp_path: Path) -> None:
    h = _clash(tmp_path)
    root = h["a"]
    state = review(root)
    assert state.flagged("trip/ferry") == MERGED
    listing = review_view.listing(root)
    assert listing.count == 1 and "two versions kept by a merge: title, description, text" in listing.text
    from hive.views import context

    assert "two versions kept by a merge" in context.context(root)
    node = load(root, "trip/ferry")
    assert "25 min" in node.content and "30 min" in node.content
    verbs.keep(root, "trip/ferry", "the 25 is right")
    node = load(root, "trip/ferry")
    assert merge.LABEL not in node.labels and "x-hive-merged" not in node.metadata
    assert not review(root).flagged("trip/ferry")


def test_removing_the_tag_also_settles_it(tmp_path: Path) -> None:
    h = _clash(tmp_path)
    verbs.tag(h["b"], "trip/ferry", remove=["@merge-conflict"])
    assert "x-hive-merged" not in load(h["b"], "trip/ferry").metadata


# --- undo and history across merges ---------------------------------------------


def test_undo_never_takes_back_a_merge_nor_another_clones_change(tmp_path: Path) -> None:
    h = Hives(tmp_path)
    who = "kev/1.0"  # the same agent on both machines
    h.clock.tick()
    verbs.add(h["a"], "The ferry runs every 20 min", topic="trip/", name="ferry", sources=["t"], trigger=who)
    h.even()
    h.clock.tick()
    verbs.tag(h["b"], "trip/ferry", ["@from-b"], trigger=who)
    h.clock.tick()
    verbs.tag(h["a"], "trip/ferry", ["@from-a"], trigger=who)
    h.sync("b")
    assert h.sync("a").merged  # a's HEAD is a merge, by kev, newest
    assert git(h["a"], "log", "-1", "--format=%P").count(" ") == 1
    said = verbs.undo(h["a"], trigger=who)
    assert said.lines[0].startswith("Undid ") and "tag:" in git(h["a"], "log", "-1", "--format=%B")
    node = load(h["a"], "trip/ferry")
    assert "from-a" not in node.labels and "from-b" in node.labels  # its own tag went, b's stayed
    merge_sha = git(h["a"], "log", "--merges", "-1", "--format=%H")
    with pytest.raises(HiveError, match="merges two clones"):
        verbs.undo(h["a"], merge_sha, trigger=who)
    h.even()
    git(tmp_path, "clone", "-q", str(h.up), "c")  # a new clone: every change of kev's was made elsewhere
    with pytest.raises(HiveError, match="nothing of yours to undo here: name a change"):
        verbs.undo(tmp_path / "c", trigger=who)


def test_undo_of_a_change_from_another_clone_when_named(tmp_path: Path) -> None:
    h = Hives(tmp_path)
    h.clock.tick()
    verbs.add(h["a"], "The ferry runs every 20 min", topic="trip/", name="ferry", sources=["t"], trigger="kev-a/1")
    h.even()
    h.clock.tick()
    verbs.tag(h["b"], "trip/ferry", ["@from-b"], trigger="kev-b/1")
    h.even()
    tagged = git(h["a"], "log", "-1", "--format=%H", "--", "trip/ferry.md")
    verbs.undo(h["a"], tagged, trigger="kev-a/1")
    assert "from-b" not in load(h["a"], "trip/ferry").labels


def test_undo_finds_its_pin_with_commits_in_between(tmp_path: Path) -> None:
    h = Hives(tmp_path)
    h.clock.tick()
    fact = verbs.add(h["a"], "The ferry runs every 20 min", topic="trip/", sources=["t"], name="fact").node.address
    h.even()
    h.clock.tick()
    plan = verbs.add(h["b"], "Take the 9:20 boat", topic="trip/", based_on=[fact], name="plan",
                     trigger="kev-b/1").node.address
    h.clock.tick()
    verbs.add(h["a"], "The ferry is blue", topic="trip/", name="blue", sources=["seen"], trigger="kev-a/1")
    h.even()
    verbs.undo(h["b"], trigger="kev-b/1")  # the add and its pin, though a's commit sits between them by date
    assert load(h["b"], plan) is None and load(h["b"], "trip/blue") is not None


def test_pins_and_history_keep_working_across_merges(tmp_path: Path) -> None:
    h = Hives(tmp_path)
    h.clock.tick()
    fact = verbs.add(h["a"], "The ferry runs every 20 min", topic="trip/", sources=["t"], name="fact").node.address
    h.clock.tick()
    plan = verbs.add(h["a"], "Take the 9:20 boat", topic="trip/", based_on=[fact], name="plan").node.address
    h.even()
    assert not review(h["b"]).flagged(plan)
    h.clock.tick()
    verbs.edit(h["b"], fact, "The ferry runs every 30 min")
    h.clock.tick()
    verbs.tag(h["a"], plan, ["@x"])
    h.even()
    for name in "ab":
        assert review(h[name]).flagged(plan) == "changed"  # the pin, made on a, read on both
    verbs.keep(h["a"], plan, "30 is fine")
    h.even()
    assert not review(h["b"]).flagged(plan)
    from hive.core import git as hgit

    assert not any(s.startswith("merge:") for _, s, _, _ in hgit.since(h["a"], "2000-01-01"))
    assert not any(r[1].startswith("merge:") for r in hgit.recent(h["a"], limit=50))


# --- the check --------------------------------------------------------------------


def test_the_check_finds_what_must_not_be_pushed(tmp_path: Path) -> None:
    root = tmp_path / "hive"
    init_hive(root)
    verbs.add(root, "One", topic="t/", name="one", sources=["s"])
    verbs.add(root, "Two", topic="t/", name="two", sources=["s"])
    assert not sync.check(root)
    one = root / "t/one.md"
    one.write_text(one.read_text().replace("title: One", "title: One\ntitle: Again"))
    assert any("title written twice" in p for p in sync.check(root))
    one.write_text("---\ntype: Note\ntitle: [\n---\nx\n")
    assert any("does not read" in p for p in sync.check(root))
    one.write_text("---\ntype: Note\ntitle: x\n---\n<<<<<<< HEAD\na\n=======\nb\n>>>>>>> them\n")
    assert any("conflict markers" in p for p in sync.check(root))
    one.write_text("---\ntype: Note\ntitle: x\n---\n````\n<<<<<<< HEAD\n````\n")
    assert sync.check(root) == []  # quoted in a fence: kept text, not a conflict
    two = (root / "t/two.md").read_text()
    handle = load(root, "t/two").metadata["handle"]
    one.write_text(two.replace("title: Two", "title: Three"))
    assert any(f"[{handle}] is the handle of 2 notes" in p for p in sync.check(root))
    assert sync.check(root, ["t/two.md"]) and not sync.check(root, ["index.md"])


def test_two_items_that_took_one_handle_are_told_apart(tmp_path: Path) -> None:
    h = Hives(tmp_path)
    h.clock.tick()
    verbs.add(h["a"], "One", topic="t/", name="one", sources=["s"])
    verbs.add(h["b"], "Two", topic="u/", name="two", sources=["s"])
    one = h["a"] / "t/one.md"
    handle = load(h["a"], "t/one").metadata["handle"]
    two = h["b"] / "u/two.md"
    two.write_text(two.read_text().replace(load(h["b"], "u/two").metadata["handle"], handle))
    git(h["b"], "commit", "-qam", "same handle")
    h.sync("a")
    assert h.sync("b").merged
    h.even()
    assert not problems(h["a"])
    handles = {n.address: n.metadata["handle"] for n in iter_nodes(h["a"]) if n.address in ("t/one", "u/two")}
    assert handles["t/one"] == handle and handles["u/two"] != handle and one.exists()


# --- races --------------------------------------------------------------------


def test_two_pushes_racing_converge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Hives(tmp_path, "abc")
    h.clock.tick()
    verbs.add(h["a"], "Check the ferry", topic="trip/", name="ferry", sources=["s"])
    h.even()
    for name in "abc":
        h.clock.tick()
        verbs.edit(h[name], "trip/ferry", append=f"From {name}")
    real = sync._push
    raced = []

    def push(top: Path, remote: str, rev: str, branch: str) -> bool:
        if top.name == "b" and not raced:  # c pushes in between b's fetch and b's push
            raced.append(1)
            assert h.sync("c").state == "pushed"
        return real(top, remote, rev, branch)

    h.sync("a")
    monkeypatch.setattr(sync, "_push", push)
    done = h.sync("b")
    assert raced and done.state == "pushed"
    monkeypatch.setattr(sync, "_push", real)
    h.even()
    text = (h["a"] / "trip/ferry.md").read_text()
    assert all(f"From {n}" in text for n in "abc") and not problems(h["a"])


def test_a_busy_clone_leaves_head_and_tree_alone(tmp_path: Path) -> None:
    h = Hives(tmp_path)
    h.clock.tick()
    verbs.add(h["a"], "Check the ferry", topic="trip/", name="ferry", sources=["s"])
    h.even()
    verbs.edit(h["a"], "trip/ferry", append="From a")
    verbs.edit(h["b"], "trip/ferry", append="From b")
    h.sync("a")
    head = git(h["b"], "rev-parse", "HEAD")
    (h["b"] / "trip/scratch.md").write_text("half written")
    done = h.sync("b", busy=True)
    assert done.state == "pushed" and done.merged
    assert git(h["b"], "rev-parse", "HEAD") == head and (h["b"] / "trip/scratch.md").read_text() == "half written"
    assert h.sync("b", busy=True).state == "behind"
    (h["b"] / "trip/scratch.md").unlink()
    h.even()
    text = (h["b"] / "trip/ferry.md").read_text()
    assert "From a" in text and "From b" in text


def test_the_sync_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from hive.cli.main import main

    h = Hives(tmp_path)
    os.environ["HIVE_TRIGGER"] = "kev/1"
    try:
        verbs.add(h["a"], "Check the ferry", topic="trip/", name="ferry", sources=["s"])
        assert main(["--hive", str(h["a"]), "sync"]) == 0
        assert main(["--hive", str(h["b"]), "sync"]) == 0
        assert main(["--hive", str(h["b"]), "sync", "--check"]) == 0
        assert main(["--hive", str(h["b"]), "sync", "--setup"]) == 0
    finally:
        os.environ.pop("HIVE_TRIGGER", None)
    out = capsys.readouterr().out
    assert "Pushed to origin" in out and "Pulled from origin" in out and "Every file reads" in out
    assert load(h["b"], "trip/ferry") is not None
