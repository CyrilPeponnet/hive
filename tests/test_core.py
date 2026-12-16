"""The core underneath the model: the store and its index, dependencies, other hives, OKF on disk, research."""

import json
import subprocess
from pathlib import Path

import pytest

from hive.cli.main import main
from hive.core import git, visits
from hive.core.store import HiveError, handles, init_hive, iter_nodes, load, node_path, search
from hive.model import verbs
from hive.research import write
from hive.tracking import deps, review
from hive.views import item
from hive.views.review import listing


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


def _add(root: Path, address: str, content: str = "body", *, depends_on: list[str] | None = None,
         tags: list[str] | None = None, evidence: str = "") -> None:
    write.add(root, address, address.rsplit("/", 1)[-1], f"about {address}", content, tags=tags, evidence=evidence)
    for target in depends_on or []:
        deps.depend(root, address, target)


def _states(root: Path, address: str) -> dict[str, str]:
    return {dep.target: dep.state for dep in deps.check(root, load(root, address))}


# ── the store and its index ───────────────────────────────────────────────────


def test_add_read_and_nested_addresses(root: Path) -> None:
    _add(root, "patterns/api/retry-policy", "Retry 3 times with backoff.")
    assert node_path(root, "patterns/api/retry-policy").exists()
    assert [n.address for n in iter_nodes(root)] == ["patterns/api/retry-policy"]
    assert "Retry 3 times" in item.item_text(root, "retry-policy")  # a bare name resolves when unique


def test_add_rejects_a_bad_address_and_a_duplicate(root: Path) -> None:
    for bad in ("Notes/X", "patterns/../x", "_files/x"):
        with pytest.raises(HiveError):
            _add(root, bad)
    _add(root, "patterns/x")
    with pytest.raises(HiveError):
        _add(root, "patterns/x")


def test_search_finds_nested_nodes_by_content_and_folds_plurals(root: Path) -> None:
    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    _add(root, "entities/scheduler", "Dispatches inference jobs.")
    assert [n.address for n, _ in search(root, "jitter backoff")] == ["patterns/api/retry-policy"]
    assert search(root, "kubernetes") == []
    _add(root, "weekend/ferries", "Ferries leave at 8:00 and 14:00 on Saturdays.")
    assert [n.address for n, _ in search(root, "ferry")] == ["weekend/ferries"]


def test_a_title_follows_its_text_unless_one_was_given(root: Path) -> None:
    ferries = verbs.add(root, "Ferries leave at 8:00 on Saturdays.", topic="weekend/").node.address
    verbs.edit(root, ferries, "Ferries leave at 9:30 on Saturdays.")
    assert load(root, ferries).title == "Ferries leave at 9:30 on Saturdays."
    titled = verbs.add(root, "Out 3 April.", topic="trip/", title="Dates and flights").node.address
    verbs.edit(root, titled, "Out 4 April.")
    assert load(root, titled).title == "Dates and flights"


def test_index_is_built_and_kept_in_sync_with_the_files(root: Path) -> None:
    from hive.core import index

    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    _add(root, "entities/scheduler", "Dispatches inference jobs.")
    assert [n.address for n in index.read_nodes(root)] == ["entities/scheduler", "patterns/api/retry-policy"]
    assert index.path(root).exists()
    _add(root, "projects/demo/plan", "The plan for the demo.")
    assert "projects/demo/plan" in [n.address for n in index.read_nodes(root)]
    node_path(root, "entities/scheduler").unlink()
    assert "entities/scheduler" not in [n.address for n in index.read_nodes(root)]


def test_index_falls_back_to_the_files_when_it_cannot_be_used(root: Path) -> None:
    from hive.core import index

    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    index.path(root).write_bytes(b"this is not a sqlite database, just junk bytes")
    assert [n.address for n, _ in search(root, "jitter")] == ["patterns/api/retry-policy"]
    index.path(root).write_bytes(b"this is not a sqlite database, just junk bytes")
    assert [n.address for n in iter_nodes(root)] == ["patterns/api/retry-policy"]
    assert [n.address for n in index.read_nodes(root)] == ["patterns/api/retry-policy"]


def test_index_answers_full_text_queries(root: Path) -> None:
    from hive.core import index

    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    _add(root, "entities/scheduler", "Dispatches inference jobs to workers.")
    assert "patterns/api/retry-policy" in index.fts_addresses(root, "backoff", 10)
    assert index.count(root) == 2


def test_search_finds_names_as_written_and_leaves_replaced_notes_out(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import index

    old = verbs.add(root, "Use vLLM for local inference", topic="infer/").node.address
    new = verbs.add(root, "Use llama.cpp for local inference", topic="infer/", replaces=[old]).node.address
    verbs.add(root, "C++ build: cpp files compile slowly", topic="code/")
    verbs.add(root, "Ray Serve max_ongoing_requests is 8 per replica", topic="serve/")
    verbs.add(root, "A 13B model at Q4_K_M fits in 24 GB", topic="infer/")
    verbs.add(root, "Order part P049F00 when the fan fails", topic="hardware/")

    def top(query: str) -> str:
        return search(root, query, limit=3)[0][0].address

    assert top("Why did we choose llama.cpp?") == new
    assert top("max_ongoing_requests").startswith("serve/")
    assert "q4-k-m" in top("Q4_K_M") and "p049f00" in top("P049F00")
    assert top(f"[{handles(iter_nodes(root))[new]}]") == new
    assert old not in [n.address for n, _ in search(root, "local inference")]  # history, not an answer
    assert search(root, 'llama" OR "* NEAR(') and search(root, "the of and") == []  # FTS syntax is inert
    monkeypatch.setattr(index, "cursor", lambda root: (_ for _ in ()).throw(OSError("no cache")))
    assert [n.address for n, _ in search(root, "local inference")] == [new]  # without the index: the same rule


def test_one_command_reconciles_the_index_once(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import index
    from hive.views import context

    verbs.add(root, "Use llama.cpp for local inference", topic="infer/")
    calls = []
    reconcile = index._reconcile
    monkeypatch.setattr(index, "_reconcile", lambda con, root: (calls.append(1), reconcile(con, root)))
    assert "Use llama.cpp" in context.context(root, about="llama.cpp")
    assert len(calls) == 1


def test_a_markdown_file_without_a_type_is_not_an_item(root: Path) -> None:
    note = verbs.add(root, "Out on the 3rd.", topic="trip/", name="dates").node
    assert note.address == "trip/dates" and note.metadata["handle"] == handles(iter_nodes(root))["trip/dates"]
    (root / "patterns").mkdir()
    (root / "patterns" / "plain.md").write_text("Just text.\n")
    assert (root / "index.md").exists() and {"index", "patterns/plain"}.isdisjoint(n.address for n in iter_nodes(root))


# ── dependencies ──────────────────────────────────────────────────────────────


def test_dependency_goes_stale_when_target_body_changes(root: Path) -> None:
    _add(root, "patterns/retry", "Retry 3 times.")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    assert _states(root, "entities/client") == {"patterns/retry": deps.SAME}
    verbs.edit(root, "patterns/retry", "Retry 5 times.")
    assert _states(root, "entities/client") == {"patterns/retry": deps.CHANGED}
    found = listing(root, diff=True)
    assert found.count == 1 and "-Retry 3 times." in found.text and "+Retry 5 times." in found.text


def test_a_change_to_the_title_or_tags_alone_does_not_make_dependents_stale(root: Path) -> None:
    _add(root, "patterns/retry", "Retry 3 times.")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    verbs.edit(root, "patterns/retry", description="a better one-liner")
    verbs.tag(root, "patterns/retry", ["@reliability", "@pinned"])
    assert _states(root, "entities/client") == {"patterns/retry": deps.SAME}


def test_confirm_repins_and_does_not_cascade(root: Path) -> None:
    _add(root, "patterns/c", "v1")
    _add(root, "patterns/b", depends_on=["patterns/c"])
    _add(root, "patterns/a", depends_on=["patterns/b"])
    verbs.edit(root, "patterns/c", "v2")
    assert _states(root, "patterns/b") == {"patterns/c": deps.CHANGED}
    assert verbs.keep(root, "patterns/b", "checked, b unaffected").lines[0].startswith('Kept "b": checked, b unaffected · as they are now: c')
    assert _states(root, "patterns/b") == {"patterns/c": deps.SAME}
    assert _states(root, "patterns/a") == {"patterns/b": deps.SAME}  # b's text did not change: a stays the same
    with pytest.raises(HiveError, match="nothing to review"):
        verbs.keep(root, "patterns/b", "again")


def test_a_review_records_who_when_and_why(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_NOW", "2026-10-04T09:00:00Z")
    _add(root, "entities/dates", "Out on the 3rd.")
    _add(root, "patterns/plan", "Day 1 Tokyo.")
    deps.depend(root, "patterns/plan", "entities/dates", trigger="agent", evidence="the booking")
    (dep,) = deps.check(root, load(root, "patterns/plan"))
    assert (dep.state, dep.reviewed, dep.by, dep.evidence) == ("same", "2026-10-04T09:00:00Z", "agent/unknown",
                                                               "the booking")
    verbs.edit(root, "entities/dates", "Out on the 4th.")
    monkeypatch.setenv("HIVE_NOW", "2026-11-02T09:00:00Z")
    verbs.keep(root, "patterns/plan", "moved day 1", trigger="you")
    link = load(root, "patterns/plan").link_to("entities/dates", "based-on")
    assert (link.reviewed, link.by, link.evidence) == ("2026-11-02T09:00:00Z", "human:you", "moved day 1")
    assert load(root, "patterns/plan").metadata["verified"] == [{"by": "human:you", "at": "2026-11-02T09:00:00Z"}]


def test_what_rests_on_something_that_may_be_affected_says_so(root: Path) -> None:
    _add(root, "entities/dates", "Out on the 3rd.")
    _add(root, "patterns/itinerary", "Day 1 Tokyo.", depends_on=["entities/dates"])
    _add(root, "patterns/arrival", "Bus at 23:00.", depends_on=["patterns/itinerary"])
    verbs.edit(root, "entities/dates", "Out on the 4th.")
    state = review.review(root)
    assert state.changed == {"patterns/itinerary"} and state.after == {"patterns/arrival"}
    (dep,) = state.for_item("patterns/arrival")
    assert dep.state == deps.SAME and state.state(dep) == deps.AFTER
    said = listing(root)
    assert "itinerary [" in said.text and "· arrival after it" in said.text and "arrival [" not in said.text
    assert said.count == 1  # one change to review; what comes after it clears with it
    verbs.keep(root, "patterns/itinerary", "checked")
    assert review.review(root).after == set()


def test_a_hand_edit_not_committed_is_seen_and_reviewing_settles_it(root: Path) -> None:
    _add(root, "patterns/retry", "v1")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    path = node_path(root, "patterns/retry")
    path.write_text(path.read_text().replace("v1", "v2 by hand"))
    assert _states(root, "entities/client") == {"patterns/retry": deps.CHANGED}
    verbs.keep(root, "entities/client", "checked")
    assert _states(root, "entities/client") == {"patterns/retry": deps.SAME}
    assert subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout == ""


def test_a_missing_target_and_a_cycle(root: Path) -> None:
    _add(root, "patterns/a")
    _add(root, "patterns/b", depends_on=["patterns/a"])
    with pytest.raises(HiveError, match="cycle"):
        deps.depend(root, "patterns/a", "patterns/b")
    node_path(root, "patterns/a").unlink()
    assert _states(root, "patterns/b") == {"patterns/a": deps.DELETED}
    assert listing(root).count == 1


def test_impact_is_transitive(root: Path) -> None:
    _add(root, "patterns/c")
    _add(root, "patterns/b", depends_on=["patterns/c"])
    _add(root, "patterns/a", depends_on=["patterns/b"])
    assert deps.impact(root, "patterns/c") == [("patterns/b", 1), ("patterns/a", 2)]
    assert deps.impact(root, "patterns/a") == []


def test_claims_with_nothing_behind_them_are_shown(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dates = verbs.add(root, "Out on the 3rd.", topic="trip/").node.address  # a person's fact, based on
    verbs.add(root, "Day 1.", topic="trip/", based_on=[dates])
    guess = verbs.add(root, "Tickets sell out in hours.", topic="tokyo/", trigger="claude-code/2.1").node.address
    cited = verbs.add(root, "Closed on Tuesdays.", topic="tokyo/", sources=["museum site"],
                      trigger="claude-code/2.1").node.address
    verbs.add(root, "I would love a ryokan.", topic="kyoto/")  # a person's wish: not a gap
    state = review.review(root)
    assert state.unknown_source == {dates: "1 note based on it", guess: "written by an assistant"}
    assert cited not in state.unknown_source
    assert "Clean up" in listing(root).text
    verbs.edit(root, dates, sources=["booking confirmation"])  # a source, the text unchanged: flags nothing
    state = review.review(root)
    assert dates not in state.unknown_source and state.changed == set()


def test_a_replaced_target_moves_onto_its_replacement_when_reviewed(root: Path) -> None:
    burst = verbs.add(root, "Burst of 20 per key.", topic="limits/", sources=["the decision"]).node.address
    plan = verbs.add(root, "Dashboard shows the burst.", topic="web/", based_on=[burst]).node.address
    bucket = verbs.add(root, "Token bucket: bursts of 60.", topic="limits/", sources=["the fix"], replaces=[burst],
                       new=True).node.address
    found = {dep.target: dep for dep in deps.check(root, load(root, plan))}
    assert found[burst].state == deps.REPLACED and found[burst].replaced_by == bucket
    assert load(root, burst).metadata["superseded_by"] == bucket
    assert deps.confirm(root, plan, None, "you", "now says 60") == [bucket]
    assert [link.to for link in load(root, plan).links if link.rel == "based-on"] == [bucket]


# ── other hives ───────────────────────────────────────────────────────────────


def test_remote_urls_are_parsed_without_the_network() -> None:
    from hive.tracking import remote

    where, pinned = remote.parse("https://github.com/someone/heat-hive/blob/main/patterns/sizing.md")
    assert (where.repo, where.ref, where.path, pinned) == (
        "https://github.com/someone/heat-hive.git", "main", "patterns/sizing.md", ""
    )
    assert where.url() == "https://github.com/someone/heat-hive/blob/main/patterns/sizing.md"
    assert where.label() == "github.com/someone/heat-hive: patterns/sizing"
    sha = "4f3e58548bff4f3e58548bff4f3e58548bff4f3e"
    where, pinned = remote.parse(f"https://gitlab.com/team/hive/-/blob/{sha}/events/x.md")
    assert (where.ref, pinned, where.url()) == ("HEAD", sha, "https://gitlab.com/team/hive/blob/HEAD/events/x.md")
    where, _ = remote.parse("git+file:///tmp/other#patterns/a.md")
    assert (where.repo, where.ref, where.path) == ("file:///tmp/other", "HEAD", "patterns/a.md")
    assert remote.is_external("git+ssh://host/x#a.md") and not remote.is_external("patterns/a")
    with pytest.raises(HiveError, match="not a link to an item in another hive"):
        remote.parse("https://example.com/just-a-page")


def test_an_item_in_another_hive_can_be_a_reason_and_goes_stale(root: Path, tmp_path: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    from hive.core.store import Node, save
    from hive.tracking import remote

    monkeypatch.setattr(remote, "_FRESH_FOR", 0.0)
    other = tmp_path / "other"
    init_hive(other)
    save(other, Node(address="patterns/sizing", title="Sizing rule", description="How to size it",
                     content="Size for -2°C."), "learn: sizing")
    url = f"git+file://{other}#patterns/sizing.md"
    made = verbs.add(root, "Our plan.", topic="patterns/", based_on=[url])
    plan = made.node.address
    assert made.tail() == " · based on: other: patterns/sizing"
    read = item.item_text(root, url)
    assert read.startswith("Sizing rule\nIn another hive: other: patterns/sizing") and "Size for -2°C." in read
    assert "Used by      Our plan." in read
    (dep,) = deps.check(root, load(root, plan))
    assert (dep.state, len(dep.seen)) == ("same", 40) and dep.target == url

    node = load(other, "patterns/sizing")
    node.content = "Size for -5°C."
    save(other, node, "edit: sizing")
    found = listing(root, diff=True)
    assert found.count == 1 and "-Size for -2°C." in found.text and "+Size for -5°C." in found.text
    verbs.keep(root, plan, "re-checked")
    assert deps.check(root, load(root, plan))[0].state == "same"

    shutil.rmtree(other)
    shutil.rmtree(tmp_path / "cache")
    assert deps.check(root, load(root, plan))[0].state == deps.UNREACHABLE
    with pytest.raises(HiveError, match="cannot reach"):
        verbs.link(root, plan, "based-on", ["git+file:///nonexistent/hive#patterns/x.md"])


def test_a_remote_head_is_kept_between_commands(root: Path, tmp_path: Path) -> None:
    import hashlib
    import shutil
    import time

    from hive.core.store import Node, save
    from hive.tracking import remote

    other = tmp_path / "other"
    init_hive(other)
    save(other, Node(address="a", title="A", description="", content="x"), "learn: a")
    where, _ = remote.parse(f"git+file://{other}#a.md")
    sha = remote.head(where)
    remote._HEADS.clear()  # a new command
    save(other, Node(address="a", title="A", description="", content="y"), "edit: a")
    assert remote.head(where) != sha  # a hive on this machine is asked every time
    away = remote.Remote(repo="https://example.com/x.git", ref=where.ref, path=where.path)
    (remote._cache(away.repo) / f"head-{hashlib.sha1(away.ref.encode()).hexdigest()[:12]}").write_text(f"{time.time()} {sha}")
    shutil.rmtree(other)
    assert remote.head(away) == sha  # one over the network is kept a minute, across commands


# ── OKF on disk ───────────────────────────────────────────────────────────────


def test_files_are_open_knowledge_format(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core.frontmatter import parse_node

    def on_disk(address: str) -> dict:
        return parse_node(node_path(root, address).read_text())[0]

    fact = verbs.add(root, "Flow temperature must stay under 50C.", topic="heating/", sources=["installer manual"],
                     tags=["@pump"]).node.address
    verbs.add(root, "Flow temperature must stay under 50C.", sources=["https://example.com/heat-pumps"], also=True)
    monkeypatch.setenv("HIVE_TRIGGER", "claude-code/2.1")
    plan = verbs.add(root, "Size the radiators for 45C.", topic="heating/", based_on=[fact]).node.address
    monkeypatch.delenv("HIVE_TRIGGER")
    task = verbs.add(root, "Get three quotes", topic="heating/", tags=["@todo"]).node.address
    verbs.done(root, task, "GreenHeat, £6,400")
    verbs.edit(root, fact, append="Above that, the pump's efficiency drops.")
    verbs.keep(root, plan, "checked the manual")
    better = verbs.add(root, "Radiators sized for 45C.", topic="heating/", based_on=[fact], replaces=[plan],
                       new=True).node.address

    okf_fields = {"type", "title", "description", "resource", "tags", "generated", "verified", "sources",
                  "status", "superseded_by"}
    for path in root.rglob("*.md"):
        if ".git" in path.parts or path.name == "index.md":
            continue
        meta = parse_node(path.read_text())[0]
        assert meta["type"], path
        assert {key for key in meta if not key.startswith("x-hive-")} <= okf_fields, path

    said = on_disk(fact)
    assert said["type"] == "Note" and said["tags"] == ["@pump"]
    assert said["generated"]["by"] == "human:t" and said["generated"]["at"].endswith("Z")
    assert said["sources"][0] == {"resource": "installer manual"}
    assert said["sources"][1]["resource"] == "https://example.com/heat-pumps"  # a page: its address, no item of its own

    planned = on_disk(plan)
    assert planned["generated"]["by"] == "claude-code/2.1"
    based = planned["sources"][0]
    assert based["resource"] == f"/{fact}.md" and {"seen", "reviewed", "by", "evidence"} <= set(based["x-hive-based-on"])
    assert planned["status"] == "deprecated" and planned["superseded_by"] == f"/{better}.md"
    assert [event["by"] for event in planned["verified"]] == ["human:t"]

    done = on_disk(task)
    assert done["type"] == "To-do" and "@done" in done["tags"]
    assert load(root, task).metadata["result"] == "GreenHeat, £6,400"

    index = (root / "index.md").read_text()
    assert parse_node(index)[0]["okf_version"] == "0.3"

    (root / "heating" / "acme.md").write_text(
        "---\ntype: Decision\ntitle: Old pump choice\nowner: ops\nx-acme-score: 3\n"
        "sources:\n- resource: https://acme.example/memo\n  usage_count: 4\n---\nWe chose the old pump.\n"
    )
    (root / "heating" / "scratch.md").write_text("---\ntitle: scratch\n---\nNot an item.\n")
    (root / "README.md").write_text("# Read me\n")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "by hand"], cwd=root, check=True)
    found = {node.address: node for node in iter_nodes(root)}
    assert "heating/acme" in found and "heating/scratch" not in found and "README" not in found
    verbs.edit(root, "heating/acme", append="It was cheaper.")
    kept = on_disk("heating/acme")
    assert kept["type"] == "Decision" and kept["owner"] == "ops" and kept["x-acme-score"] == 3
    assert kept["sources"] == [{"resource": "https://acme.example/memo", "usage_count": 4}]


def test_an_agent_is_named_by_its_client_never_as_a_person(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from hive.core import okf
    from hive.mcp import server as mcp_server

    assert mcp_server.client_actor(SimpleNamespace(name="Claude Code", version="2.1.3")) == "claude-code/2.1.3"
    assert mcp_server.client_actor(SimpleNamespace(name="cursor", version="")) == "cursor/unknown"
    assert mcp_server.client_actor(None) == "agent"
    monkeypatch.setenv("HIVE_TRIGGER", "you")
    assert mcp_server.caller() == "agent"
    monkeypatch.setenv("HIVE_TRIGGER", "process:scout")
    assert mcp_server.caller() == "process:scout"
    assert okf.actor("you") == "human:you" and okf.actor("agent") == "agent/unknown"
    assert okf.shown("human:you") == "you" and okf.shown("agent/unknown") == "agent"
    assert okf.is_human("human:you") and not okf.is_human("claude-code/2.1.3")
    assert okf.environment_agent({"AI_AGENT": "claude-code_2-1-332_agent"}) == "claude-code/2.1.332"
    assert okf.environment_agent({"CLAUDECODE": "1"}) == "claude-code/unknown"
    assert okf.environment_agent({}) == ""


# ── research: recall, checkpoints, flush ──────────────────────────────────────


def test_recall_ranks_the_relevant_items_and_keeps_them_within_budget(root: Path) -> None:
    from hive.research import api

    _add(root, "perf/fts-speed", "retrieval is fast with the index")
    _add(root, "perf/scan-cost", "scanning is slow without the index")
    _add(root, "design/dedup", "titles are deduplicated, newest copy wins")
    items = api.recall(root, "index retrieval scanning")
    addresses = [i.address for i in items]
    assert "perf/fts-speed" in addresses and "perf/scan-cost" in addresses
    assert addresses.index("perf/fts-speed") < addresses.index("design/dedup")
    assert items[0].score >= items[-1].score
    text = api.recall_text(root, "index retrieval scanning", budget=400)
    assert "fts-speed" in text and "scan-cost" in text
    assert len(api.recall_text(root, "index retrieval scanning", budget=80)) <= 80 + 60


def test_recall_omits_the_active_plane_and_falls_back_to_keywords(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import index
    from hive.research import api

    _add(root, "perf/fts-speed", "retrieval is fast with the index")
    api.save_checkpoint(root, "scaling", objective="make retrieval fast",
                        current_state="the retrieval index is the path", next_action="wire recall")
    assert "_checkpoints/scaling" not in [i.address for i in api.recall(root, "retrieval index")]
    monkeypatch.setattr(index, "fts_scored", lambda *a, **k: [])
    assert any(i.address == "perf/fts-speed" for i in api.recall(root, "retrieval fast index"))


def test_checkpoint_round_trips_and_is_replaced_in_place(root: Path) -> None:
    from hive.research import api

    api.save_checkpoint(root, "scaling", objective="go fast", current_state="day one", next_action="build index",
                        tried=["duckdb: needs a network install"], working_set=["perf/a"], who="agent")
    ck = api.checkpoint(root, "scaling")
    assert ck is not None and ck.objective == "go fast" and ck.working_set == ["perf/a"]
    api.save_checkpoint(root, "scaling", objective="go fast", current_state="day two", next_action="wire recall")
    ck2 = api.checkpoint(root, "scaling")
    assert ck2.address == ck.address and ck2.current_state == "day two"
    assert "Next action: wire recall" in api.checkpoint_text(root, "scaling")
    assert api.checkpoint(root, "other") is None


def test_a_second_agent_resumes_from_the_firsts_checkpoint(root: Path) -> None:
    from hive.research import api

    _add(root, "perf/fts-speed", "retrieval is fast with the index at 100k items")
    api.save_checkpoint(root, "scaling", objective="make retrieval fast", current_state="fts is the path",
                        next_action="wire recall into the manager", working_set=["perf/fts-speed"], who="agent-a")
    assert "wire recall into the manager" in api.checkpoint_text(root, "scaling")
    assert "perf/fts-speed" in {i.address for i in api.recall(root, "retrieval fast index")}
    assert "100k items" in api.read_text(root, "perf/fts-speed")


def _record(tmp_path: Path, value: str = "cache-02.payments.internal:6381", key: str = "") -> Path:
    (tmp_path / "config.yaml").write_text(f"CACHE_HOST: {value}\n")
    finding = {"claim": "cache host", "description": "the live cache endpoint", "evidence": ["config.yaml"],
               "values": [{"key": "CACHE_HOST", "value": value, "source": "config.yaml"}],
               **({"key": key} if key else {})}
    wrong = {"claim": "cache host is WRONG", "description": "bad", "evidence": ["config.yaml"],
             "values": [{"key": "CACHE_HOST", "value": "cache-99.wrong", "source": "config.yaml"}]}
    record = {"project": "payments", "findings": [finding] + ([] if key else [wrong]),
              "checkpoint": {"objective": "fix the cache", "current_state": "found the host",
                             "next_action": "repoint CACHE_HOST"}}
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record))
    return path


def _flush(capsys: pytest.CaptureFixture[str], *argv: str) -> dict:
    assert main(["flush", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def test_flush_verifies_writes_and_reports(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    from hive.research import api

    monkeypatch.setenv("HIVE_HOME", str(root))
    dry = _flush(capsys, "--json", str(_record(tmp_path)), "--cwd", str(tmp_path), "--dry-run")
    assert dry["verified"] == 1 and dry["written"] == [] and api.checkpoint(root, "payments") is None
    report = _flush(capsys, "--json", str(_record(tmp_path)), "--cwd", str(tmp_path))
    assert report["verified"] == 1 and report["failed"] == 1 and report["written"] == ["captures/payments/0"]
    assert any("value not in source" in e for e in report["failures"][0]["errors"])
    assert "cache-02.payments.internal:6381" in api.read_text(root, "captures/payments/0")
    assert api.checkpoint(root, "payments").next_action == "repoint CACHE_HOST"


def test_flush_supersedes_by_key(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                 capsys: pytest.CaptureFixture[str]) -> None:
    from hive.research import api

    monkeypatch.setenv("HIVE_HOME", str(root))
    key = "captures/payments/cache-host"
    first = _flush(capsys, "--json", str(_record(tmp_path, key=key)), "--cwd", str(tmp_path))
    assert first["written"] == [key] and first["updated"] == []
    second = _flush(capsys, "--json", str(_record(tmp_path, "cache-03.payments.internal:6381", key)),
                    "--cwd", str(tmp_path))
    assert second["updated"] == [key]
    text = api.read_text(root, key)
    assert "cache-03.payments.internal:6381" in text and "cache-02." not in text
    assert api.load(root, "captures/payments/0") is None


def test_pinned_versions_read_right_from_many_threads_at_once(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from hive.core import git

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for i in range(20):
        (tmp_path / f"f{i}.md").write_text(f"file {i}\n" * (i + 1))
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], cwd=tmp_path, check=True)
    asks = [i % 20 for i in range(400)]
    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(lambda i: git.show("HEAD", f"f{i}.md", tmp_path), asks))
    assert got == [f"file {i}\n" * (i + 1) for i in asks]


def test_a_visit_is_kept_beside_the_hives_and_a_reload_keeps_the_one_before(tmp_path: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    root, me = tmp_path / "h", "human:you"
    for at, before in (("2026-11-18T09:00:00Z", None), ("2026-11-19T09:00:00Z", "2026-11-18T09:00:00Z"),
                       ("2026-11-19T09:40:00Z", "2026-11-18T09:00:00Z"),
                       ("2026-11-20T09:00:00Z", "2026-11-19T09:40:00Z")):
        monkeypatch.setenv("HIVE_NOW", at)
        seen = visits.record(root, me, ["git+file:///x#a.md"])
        assert (seen.at if seen else None) == before
    assert visits.previous(root, me) == visits.Visit("2026-11-19T09:40:00Z", ("git+file:///x#a.md",))
    kept = json.loads((tmp_path / "visits.json").read_text())
    assert kept[me][str(root.resolve())]["last"] == "2026-11-20T09:00:00Z"
    assert visits.record(root, "claude-code/2.1", []) is None and visits.previous(root, "claude-code/2.1") is None


def test_a_commit_git_cannot_sign_leaves_nothing_behind_and_says_why(root: Path) -> None:
    from hive.core import git

    verbs.add(root, "Out on the 3rd.", topic="trip/")
    for key, value in (("commit.gpgsign", "true"), ("gpg.program", "/no/such/gpg")):
        subprocess.run(["git", "config", key, value], cwd=root, check=True)
    with pytest.raises(git.GitError, match="could not sign"):
        verbs.add(root, "Home on the 17th.", topic="trip/")
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout
    assert status == "" and [n.title for n in iter_nodes(root) if n.kind != "topic"] == ["Out on the 3rd."]


def test_reading_outside_any_repository_finds_nothing_even_once_git_has_stopped(tmp_path, monkeypatch):
    process, _ = git._reader(tmp_path)  # not a repository: git cat-file stops at once
    process.wait(10)
    monkeypatch.setattr(git, "_reader", lambda cwd: (process, ""))  # asked after it stopped, as can happen
    assert git.read("HEAD", tmp_path) is None
