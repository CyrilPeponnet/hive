"""End-to-end behaviour of the hive, through the same functions the CLI calls."""

import subprocess
from pathlib import Path

import pytest

from hive.cli.main import main
from hive.core.store import HiveError, handles, init_hive, iter_nodes, load, node_path
from hive.model import actions, project
from hive.tracking import deps


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),  # usage and other hives' copies stay in the test's folder
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "hive"
    init_hive(path)
    return path


def _add(root: Path, address: str, content: str = "body", **kwargs) -> None:
    actions.add(root, address, address.rsplit("/", 1)[-1], f"about {address}", content, **kwargs)


def _states(root: Path, address: str) -> dict[str, str]:
    return {dep.target: dep.state for dep in deps.check(root, load(root, address))}


def test_add_read_and_nested_addresses(root: Path) -> None:
    _add(root, "patterns/api/retry-policy", "Retry 3 times with backoff.")
    assert node_path(root, "patterns/api/retry-policy").exists()
    assert [n.address for n in iter_nodes(root)] == ["patterns/api/retry-policy"]
    text = actions.read(root, "retry-policy")  # bare name resolves when unique
    assert "Retry 3 times" in text and text.startswith("retry-policy [")


def test_add_rejects_bad_address_duplicate_and_missing_description(root: Path) -> None:
    with pytest.raises(HiveError):
        _add(root, "Notes/X")
    with pytest.raises(HiveError):
        _add(root, "patterns/../x")
    with pytest.raises(HiveError):
        _add(root, "_files/x")
    _add(root, "patterns/x")
    with pytest.raises(HiveError):
        _add(root, "patterns/x")
    with pytest.raises(HiveError):
        actions.add(root, "patterns/y", "y", "  ", "body")


def test_search_finds_nested_nodes_by_content(root: Path) -> None:
    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    _add(root, "entities/scheduler", "Dispatches inference jobs.")
    assert "patterns/api/retry-policy" in actions.find(root, "jitter backoff")
    assert "Nothing matches" in actions.find(root, "kubernetes")


def test_index_is_built_and_kept_in_sync_with_the_files(root: Path) -> None:
    from hive.core import index

    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    _add(root, "entities/scheduler", "Dispatches inference jobs.")

    # a read builds the index and returns the same nodes as a scan, in address order
    assert [n.address for n in index.read_nodes(root)] == ["entities/scheduler", "patterns/api/retry-policy"]
    assert index.path(root).exists()

    # a new item is picked up on the next read, without a rebuild being asked for
    _add(root, "projects/demo/plan", "The plan for the demo.")
    assert "projects/demo/plan" in [n.address for n in index.read_nodes(root)]

    # and a file that is gone from disk disappears from the index
    node_path(root, "entities/scheduler").unlink()
    assert "entities/scheduler" not in [n.address for n in index.read_nodes(root)]


def test_index_falls_back_to_the_files_when_it_cannot_be_used(root: Path) -> None:
    from hive.core import index

    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    assert [n.address for n in iter_nodes(root)] == ["patterns/api/retry-policy"]

    # a corrupt index: the read still works, from the files, and the index is rebuilt
    index.path(root).write_bytes(b"this is not a sqlite database, just junk bytes")
    assert [n.address for n in iter_nodes(root)] == ["patterns/api/retry-policy"]
    # and a follow-up read comes from the rebuilt index, not the scan
    assert [n.address for n in index.read_nodes(root)] == ["patterns/api/retry-policy"]


def test_index_answers_search_and_subject_queries(root: Path) -> None:
    from hive.core import index

    _add(root, "patterns/api/retry-policy", "Exponential backoff with jitter.")
    actions.add(
        root, "entities/scheduler", "scheduler", "about entities/scheduler",
        "Dispatches inference jobs to workers.", tags=["entities"],
    )

    assert "patterns/api/retry-policy" in index.fts_addresses(root, "backoff", 10)
    assert index.subject_addresses(root, "entities") == ["entities/scheduler"]
    assert index.count(root) == 2


def test_recall_ranks_the_relevant_items_and_keeps_them_within_budget(root: Path) -> None:
    from hive.research import api

    _add(root, "perf/fts-speed", "retrieval is fast with the index")
    _add(root, "perf/scan-cost", "scanning is slow without the index")
    _add(root, "design/dedup", "titles are deduplicated, newest copy wins")

    items = api.recall(root, "index retrieval scanning")
    addresses = [item.address for item in items]
    assert "perf/fts-speed" in addresses and "perf/scan-cost" in addresses
    # the dedup note shares only the word 'index'; the perf notes share the goal's terms
    assert addresses.index("perf/fts-speed") < addresses.index("design/dedup")
    assert items[0].score >= items[-1].score  # most useful first

    text = api.recall_text(root, "index retrieval scanning", budget=400)
    assert "perf/fts-speed" in text and "perf/scan-cost" in text
    # a tight budget truncates and says how much was left out
    tight = api.recall_text(root, "index retrieval scanning", budget=80)
    assert len(tight) <= 80 + 60


def test_recall_omits_the_active_plane(root: Path) -> None:
    from hive.research import api

    _add(root, "perf/fts-speed", "retrieval is fast with the index")
    api.save_checkpoint(root, "scaling", objective="make retrieval fast",
                        current_state="the retrieval index is the path", next_action="wire recall")
    # the checkpoint is the resident objective section, not a finding in the recall set
    assert "_checkpoints/scaling" not in [item.address for item in api.recall(root, "retrieval index")]


def test_recall_falls_back_to_keywords_when_fts_is_silent(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import index
    from hive.research import api

    _add(root, "perf/fts-speed", "retrieval is fast with the index")
    monkeypatch.setattr(index, "fts_scored", lambda *a, **k: [])
    assert any(item.address == "perf/fts-speed" for item in api.recall(root, "retrieval fast index"))


def test_checkpoint_round_trips_and_is_replaced_in_place(root: Path) -> None:
    from hive.research import api

    api.save_checkpoint(root, "scaling", objective="go fast", current_state="day one", next_action="build index",
                        tried=["duckdb: needs a network install"], working_set=["perf/a"], who="agent")
    ck = api.checkpoint(root, "scaling")
    assert ck is not None and ck.objective == "go fast" and ck.next_action == "build index"
    assert ck.working_set == ["perf/a"] and ck.tried == ["duckdb: needs a network install"]

    # a new checkpoint replaces the old one at the same address; git keeps the history
    api.save_checkpoint(root, "scaling", objective="go fast", current_state="day two", next_action="wire recall")
    ck2 = api.checkpoint(root, "scaling")
    assert ck2.address == ck.address and ck2.current_state == "day two" and ck2.next_action == "wire recall"

    text = api.checkpoint_text(root, "scaling")
    assert "Objective: go fast" in text and "Next action: wire recall" in text
    assert api.checkpoint(root, "other") is None


def test_a_second_agent_resumes_from_the_firsts_checkpoint(root: Path) -> None:
    from hive.research import api

    # agent A investigates and leaves the active plane
    _add(root, "perf/fts-speed", "retrieval is fast with the index at 100k items")
    _add(root, "design/sqlite", "sqlite is the index store, stdlib and offline")
    api.save_checkpoint(root, "scaling", objective="make retrieval fast",
                        current_state="benchmarked: fts is the path", next_action="wire recall into the manager",
                        working_set=["perf/fts-speed", "design/sqlite"], who="agent-a")

    # agent B starts cold: reads the plane, recalls, and pages the working set in
    assert "wire recall into the manager" in api.checkpoint_text(root, "scaling")
    recalled = {item.address for item in api.recall(root, "retrieval fast index", subjects=["perf"])}
    assert "perf/fts-speed" in recalled
    # B pages a working-set item in by address — no conversation replayed
    assert "100k items" in api.read_text(root, "perf/fts-speed")


def _record(tmp_path: Path) -> Path:
    import json

    (tmp_path / "config.yaml").write_text("CACHE_HOST: cache-02.payments.internal:6381\n")
    record = {
        "project": "payments",
        "checkpoint": {"objective": "fix the cache", "current_state": "found the host",
                       "next_action": "repoint CACHE_HOST"},
        "findings": [
            {"claim": "cache host is cache-02", "description": "the live cache endpoint",
             "evidence": ["config.yaml"],
             "values": [{"key": "CACHE_HOST", "value": "cache-02.payments.internal:6381",
                         "source": "config.yaml"}]},
            {"claim": "cache host is WRONG", "description": "bad", "evidence": ["config.yaml"],
             "values": [{"key": "CACHE_HOST", "value": "cache-99.wrong", "source": "config.yaml"}]},
        ],
    }
    p = tmp_path / "record.json"
    p.write_text(json.dumps(record))
    return p


def test_flush_verifies_writes_and_reports(root: Path, tmp_path: Path,
                                            monkeypatch: pytest.MonkeyPatch,
                                            capsys: pytest.CaptureFixture) -> None:
    import json

    from hive.research import api

    record = _record(tmp_path)
    monkeypatch.setenv("HIVE_HOME", str(root))
    assert main(["flush", "--json", str(record), "--cwd", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verified"] == 1 and report["failed"] == 1
    assert report["written"] == ["captures/payments/0"]
    assert any("value not in source" in e for e in report["failures"][0]["errors"])
    assert report["checkpoint"] == "_checkpoints/payments"
    # the verified finding is in the hive; the failed one is not
    assert "cache-02.payments.internal:6381" in api.read_text(root, "captures/payments/0")
    assert api.checkpoint(root, "payments").next_action == "repoint CACHE_HOST"


def test_flush_dry_run_verifies_without_writing(root: Path, tmp_path: Path,
                                                 monkeypatch: pytest.MonkeyPatch,
                                                 capsys: pytest.CaptureFixture) -> None:
    import json

    from hive.research import api

    record = _record(tmp_path)
    monkeypatch.setenv("HIVE_HOME", str(root))
    assert main(["flush", "--json", str(record), "--cwd", str(tmp_path), "--dry-run"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verified"] == 1 and report["written"] == [] and report["checkpoint"] is None
    assert api.checkpoint(root, "payments") is None  # nothing was written


def _keyed_record(tmp_path: Path, value: str) -> Path:
    import json

    (tmp_path / "config.yaml").write_text(f"CACHE_HOST: {value}\n")
    record = {
        "project": "payments",
        "findings": [
            {"key": "captures/payments/cache-host", "claim": "cache host",
             "description": "the live cache endpoint", "evidence": ["config.yaml"],
             "values": [{"key": "CACHE_HOST", "value": value, "source": "config.yaml"}]},
        ],
    }
    p = tmp_path / "keyed.json"
    p.write_text(json.dumps(record))
    return p


def test_flush_upsert_supersedes_by_key(root: Path, tmp_path: Path,
                                         monkeypatch: pytest.MonkeyPatch,
                                         capsys: pytest.CaptureFixture) -> None:
    import json

    from hive.research import api

    monkeypatch.setenv("HIVE_HOME", str(root))
    assert main(["flush", "--json", str(_keyed_record(tmp_path, "cache-02.payments.internal:6381")),
                 "--cwd", str(tmp_path)]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["written"] == ["captures/payments/cache-host"] and first["updated"] == []

    # the cache moves: refine the finding under the SAME key -> in-place supersede
    assert main(["flush", "--json", str(_keyed_record(tmp_path, "cache-03.payments.internal:6381")),
                 "--cwd", str(tmp_path)]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["updated"] == ["captures/payments/cache-host"]
    text = api.read_text(root, "captures/payments/cache-host")
    assert "cache-03.payments.internal:6381" in text and "cache-02." not in text
    # no index-based duplicate was created
    assert api.load(root, "captures/payments/0") is None


def test_flush_upsert_same_content_is_idempotent(root: Path, tmp_path: Path,
                                                  monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture) -> None:
    import json

    from hive.research import api

    monkeypatch.setenv("HIVE_HOME", str(root))
    rec = _keyed_record(tmp_path, "cache-02.payments.internal:6381")
    assert main(["flush", "--json", str(rec), "--cwd", str(tmp_path)]) == 0
    capsys.readouterr()
    assert main(["flush", "--json", str(rec), "--cwd", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["updated"] == ["captures/payments/cache-host"]
    assert "cache-02.payments.internal:6381" in api.read_text(root, "captures/payments/cache-host")


def test_dependency_goes_stale_when_target_body_changes(root: Path) -> None:
    _add(root, "patterns/retry", "Retry 3 times.")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    assert _states(root, "entities/client") == {"patterns/retry": deps.FRESH}

    out = actions.edit(root, "patterns/retry", content="Retry 5 times.")
    assert "1 item(s) relied on the previous version and now need review" in out and "entities/client" in out
    assert _states(root, "entities/client") == {"patterns/retry": deps.STALE}

    text, ok = actions.status(root, diff=True)
    assert not ok
    assert "-Retry 3 times." in text and "+Retry 5 times." in text


def test_frontmatter_only_change_does_not_make_dependents_stale(root: Path) -> None:
    _add(root, "patterns/retry", "Retry 3 times.")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    actions.edit(root, "patterns/retry", description="a better one-liner", pin=True)
    assert _states(root, "entities/client") == {"patterns/retry": deps.FRESH}


def test_confirm_repins_and_does_not_cascade(root: Path) -> None:
    _add(root, "patterns/c", "v1")
    _add(root, "patterns/b", depends_on=["patterns/c"])
    _add(root, "patterns/a", depends_on=["patterns/b"])
    actions.edit(root, "patterns/c", content="v2")
    assert _states(root, "patterns/b") == {"patterns/c": deps.STALE}

    out = actions.confirm(root, "patterns/b", evidence="checked, b unaffected")
    assert out == "recorded: b [{}] reviewed against the current version of c [{}]".format(*(
        handles(iter_nodes(root))[a] for a in ("patterns/b", "patterns/c")
    ))
    assert _states(root, "patterns/b") == {"patterns/c": deps.FRESH}
    # b's knowledge did not change — only its pin — so a stays fresh
    assert _states(root, "patterns/a") == {"patterns/b": deps.FRESH}
    assert actions.confirm(root, "patterns/b").endswith(": nothing changed since it was last reviewed")


def test_use_records_once_and_keeps_the_old_pin(root: Path) -> None:
    _add(root, "patterns/retry", "v1")
    _add(root, "_projects/alpha")
    first = actions.use(root, "patterns/retry", "_projects/alpha")
    assert "now relies on retry" in first and first.endswith("v1")
    actions.edit(root, "patterns/retry", content="v2")
    again = actions.use(root, "patterns/retry", "_projects/alpha")
    assert "already relies on retry" in again and "(changed)" in again
    assert _states(root, "_projects/alpha") == {"patterns/retry": deps.STALE}


def test_manual_uncommitted_edit_is_detected_and_confirm_settles_it(root: Path) -> None:
    _add(root, "patterns/retry", "v1")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    path = node_path(root, "patterns/retry")
    path.write_text(path.read_text().replace("v1", "v2 by hand"))  # a human in an editor
    assert _states(root, "entities/client") == {"patterns/retry": deps.STALE}
    actions.confirm(root, "entities/client")
    assert _states(root, "entities/client") == {"patterns/retry": deps.FRESH}
    porcelain = subprocess.run(
        ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True
    ).stdout
    assert porcelain == ""


def test_missing_target_and_cycle(root: Path) -> None:
    _add(root, "patterns/a")
    _add(root, "patterns/b", depends_on=["patterns/a"])
    with pytest.raises(HiveError, match="cycle"):
        actions.link(root, "patterns/a", "patterns/b", rel="depends-on")
    node_path(root, "patterns/a").unlink()
    assert _states(root, "patterns/b") == {"patterns/a": deps.MISSING}
    assert actions.status(root)[1] is False


def test_impact_is_transitive(root: Path) -> None:
    _add(root, "patterns/c")
    _add(root, "patterns/b", depends_on=["patterns/c"])
    _add(root, "patterns/a", depends_on=["patterns/b"])
    assert deps.impact(root, "patterns/c") == [("patterns/b", 1), ("patterns/a", 2)]
    assert actions.impact(root, "patterns/a") == "nothing depends on patterns/a"


def test_map_reports_health(root: Path) -> None:
    _add(root, "patterns/a", links=[])
    _add(root, "patterns/b", links=["patterns/a:uses"])
    node_path(root, "patterns/a").unlink()
    from hive.views.map import map_health

    health = map_health(root)
    assert health.dead_links == [("patterns/b", "patterns/a")]
    assert "dead link: patterns/b → patterns/a" in health.problems()


def test_project_flow_through_the_cli(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HIVE_HOME", str(root))
    work = tmp_path / "My Service"
    (work / "src").mkdir(parents=True)
    _add(root, "patterns/retry", "v1")

    monkeypatch.chdir(work)
    assert main(["project", "init"]) == 0
    assert project.current_node(work / "src") == "_projects/my-service"

    monkeypatch.chdir(work / "src")  # the pointer is found from a subdirectory
    assert main(["link", "_projects/my-service", "patterns/retry", "--type", "depends-on"]) == 0
    assert main(["review"]) == 0

    assert main(["edit", "patterns/retry", "--content", "v2"]) == 0
    capsys.readouterr()
    assert main(["review", "--diff"]) == 1
    assert "+v2" in capsys.readouterr().out
    assert "Out of date in this project" in actions.context(root, "_projects/my-service")

    assert main(["review", "_projects/my-service", "updated the client"]) == 0
    assert main(["review"]) == 0
    log = subprocess.run(["git", "log", "-1", "--format=%B"], cwd=root, capture_output=True, text=True)
    assert "Evidence: updated the client" in log.stdout


def test_cli_errors_are_reported_not_raised(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HIVE_HOME", str(tmp_path / "nowhere"))
    assert main(["list"]) == 2
    assert "run `hive init`" in capsys.readouterr().err
    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.chdir(tmp_path)
    assert main(["link", "patterns/none", "patterns/also-none", "--type", "depends-on"]) == 2


def test_tag_scope_keeps_linked_parents_and_dependents(root: Path) -> None:
    _add(root, "entities/platform")  # the untagged parent that ties things together
    _add(root, "patterns/retry", tags=["API"], links=["entities/platform:part-of"])
    _add(root, "patterns/errors", tags=["api"], depends_on=["patterns/retry"])
    _add(root, "patterns/gpu", tags=["inference"], links=["entities/platform:part-of"])
    _add(root, "patterns/other")
    _add(root, "_projects/billing", depends_on=["patterns/retry", "patterns/other"])
    _add(root, "_projects/app", depends_on=["_projects/billing"])
    _add(root, "events/note", links=["patterns/retry:evidence"])  # points in, but does not depend

    from hive.core.store import scope

    core, linked, dependents = scope(iter_nodes(root), {"api"})
    assert core == {"patterns/retry", "patterns/errors"}
    assert linked == {"entities/platform"}
    # dependents come along, transitively — but not the rest of what they rely on
    assert dependents == {"_projects/billing", "_projects/app"}
    assert scope(iter_nodes(root), {"nope"}) == (set(), set(), set())


def test_tagging_is_normalised_and_never_makes_dependents_stale(root: Path) -> None:
    _add(root, "patterns/retry")
    _add(root, "entities/client", depends_on=["patterns/retry"])
    assert actions.tag(root, "retry", ["#Reliability", "API v2"]) == "patterns/retry: @api-v2 @reliability"
    assert actions.tag(root, "retry", remove=["api-v2"]) == "patterns/retry: @reliability"
    from hive.model import notebook

    assert notebook.subjects(root)["reliability"]["notes"] == 1
    assert "\n@reliability · by t " in actions.read(root, "retry")
    assert _states(root, "entities/client") == {"patterns/retry": deps.FRESH}


def test_library_surface(root: Path) -> None:
    """Bare-name links, optional commits, the commit grammar."""
    from hive.core.store import Node, format_commit, save, search
    from hive.views.map import map_health

    save(root, Node(address="entities/db", title="DB", content="Store."))  # written, not committed
    assert load(root, "entities/db").title == "DB"
    _add(root, "entities/api", links=["db"])  # an old-style bare link
    save(
        root,
        Node(
            address="patterns/k8s/ingress",
            title="Ingress",
            content="Quirks.",
            description="Ingress quirks",
            links=[{"to": "entities/api", "rel": "uses"}, "entities/gone"],
        ),
        "learn: ingress",
    )

    health = map_health(root)
    assert health.dead_links == [("patterns/k8s/ingress", "entities/gone")]
    assert health.areas == {"entities": 2, "patterns/k8s": 1} and health.orphans == []

    assert [n.address for n, _ in search(root, "store", keep=lambda n: n.address == "entities/db")] == ["entities/db"]
    assert search(root, "store", keep=lambda n: False) == []

    message = format_commit("note", "x" * 80, "agent", "the logs")
    assert message.splitlines() == ["note: " + "x" * 49 + "…", "", "Trigger: agent/unknown", "Evidence: the logs"]
    assert format_commit("note", "Getting to the hotel on arrival relies on hive-trip-mika").startswith(
        "note: Getting to the hotel on arrival relies on…\n"
    )


@pytest.fixture
def cli(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the CLI against the test hive and return (exit code, stdout, stderr).

    As a person sees it: trees and tables, not the compact agent text.
    """
    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.setenv("HIVE_PLAIN", "0")

    def run(*argv: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(list(argv))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run


def _seed(root: Path) -> None:
    _add(root, "patterns/api/retry", "Retry 3 times.", tags=["api"])
    _add(root, "patterns/api/errors", "Envelope.", tags=["api"])
    _add(root, "_projects/gateway", depends_on=["patterns/api/retry", "patterns/api/errors"])
    actions.edit(root, "patterns/api/retry", content="Retry 5 times.")


def test_cli_overview_says_where_it_stands(cli, root: Path) -> None:
    _seed(root)
    code, out, _ = cli()
    assert code == 0
    assert "3 items · 1 tag · 0 to do · 1 needs review · 2 without a source" in out
    assert "Write" in out and "  add " in out and "  list " in out and "Check" in out and "  about " not in out


def test_cli_list_shows_each_item_and_marks_what_is_stale(cli, root: Path) -> None:
    _seed(root)
    _, out, _ = cli("list", "@project")
    assert "about _projects/gateway needs review" in out  # relies on something that changed
    assert "relies on retry [" in out and "relies on errors [" in out
    _, flat, _ = cli("list", "@api", "--flat")
    assert "about patterns/api/retry @api" in flat and "about patterns/api/errors @api" in flat
    assert all("  " not in line[:2] for line in flat.splitlines())  # one item per line, nothing nested
    _, out, _ = cli("review", "--all")
    assert "1 item needs review" in out


def test_cli_status_shows_only_what_needs_attention(cli, root: Path) -> None:
    _seed(root)
    code, out, _ = cli("review", "--all")
    assert code == 1
    assert "✗ changed" in out and "retry [" in out and "changed since reviewed" in out
    assert "errors [" not in out.split("No source")[0] and "1 unchanged since reviewed" in out
    _, out, _ = cli("review", "--all", "--fresh")
    assert "✓ unchanged" in out and "errors [" in out
    actions.confirm(root, "_projects/gateway")
    code, out, _ = cli("review", "--all")
    assert code == 0 and "None of the 2 dependencies changed since they were reviewed" in out


def test_cli_json_is_parseable_and_unstyled(cli, root: Path) -> None:
    import json

    _seed(root)
    code, out, _ = cli("review", "--all", "--json")
    rows = json.loads(out)
    assert code == 1
    assert {row["state"] for row in rows} == {"stale", "fresh"} and "diff" not in rows[0]
    _, out, _ = cli("list", "@api", "--json")
    payload = json.loads(out)
    assert {n["address"] for group in payload.values() for n in group} == {"patterns/api/retry", "patterns/api/errors"}
    _, out, _ = cli("list", "retry", "--json")
    assert [n["address"] for group in json.loads(out).values() for n in group][0] == "patterns/api/retry"


def test_cli_read_shows_who_has_not_caught_up(cli, root: Path) -> None:
    _seed(root)
    _, out, _ = cli("read", "retry")
    assert "✗ gateway [" in out and "— needs review against this version" in out
    assert out.rstrip().endswith("Retry 5 times.")
    _, out, _ = cli("read", "retry", "--raw")
    assert out == "Retry 5 times.\n"


def test_cli_empty_states_and_errors(cli, root: Path) -> None:
    code, out, _ = cli("list")
    assert code == 0 and "Nothing is filed yet." in out
    code, out, _ = cli("review", "--all")
    assert code == 0 and "No dependencies recorded for this hive: nothing here can be checked." in out
    code, _, error = cli("read", "nope")
    assert code == 2 and error.startswith("✗ nothing matches 'nope'")
    code, out, _ = cli("completion", "zsh")
    assert code == 0 and "hive" in out


def test_web_page_carries_what_changed_and_cannot_be_broken_by_content(root: Path) -> None:
    from hive.web.page import graph_data, render

    _seed(root)
    _add(root, "patterns/nasty", "</script><script>alert(1)</script>", links=["retry"])
    data = graph_data(root)
    stale = [e for e in data["edges"] if e["state"] == "stale"]
    assert [(e["s"], e["t"]) for e in stale] == [("_projects/gateway", "patterns/api/retry")]
    assert "-Retry 3 times." in stale[0]["diff"] and stale[0]["seen"]
    # a bare-name link is drawn to the node it means
    assert {"s": "patterns/nasty", "t": "patterns/api/retry"}.items() <= next(
        e for e in data["edges"] if e["s"] == "patterns/nasty"
    ).items()
    kinds = {n["id"]: n["kind"] for n in data["nodes"]}
    assert kinds["_projects/gateway"] == "project" and kinds["patterns/nasty"] == "note"

    from hive.model import notebook

    task, _ = notebook.todo(root, "Try cursors", ["api"])
    link, _ = notebook.save_link(root, "https://example.com/x", ["api"])
    sections = {n["id"]: (n["section"], n["url"]) for n in graph_data(root)["nodes"]}
    assert sections[task.address] == ("todo", "")
    assert sections[link.address] == ("links", "https://example.com/x")
    assert sections["patterns/api/retry"][0] == "notes"

    page = render(root, tag="#API")
    from hive.web.server import LIBRARIES

    # node content cannot close the script block: the only ones closed are the libraries' and the page's own
    assert page.count("</script>") == len(LIBRARIES) + 1
    assert '"scope": "api"' in page


def test_notebook_note_save_todo_done_about(cli, root: Path) -> None:
    from hive.model import notebook

    code, out, _ = cli("add", "Token bucket per tenant tested: fine up to 2k req/s.", "@Rate-Limiting")
    assert code == 0 and "@rate-limiting" in out
    cli("add", "https://example.com/sliding-window", "Read before the redesign", "@rate-limiting", "@unread")
    cli("add", "Benchmark sliding window as an alternative", "@todo", "@rate-limiting")
    cli("add", "Write the ADR", "@todo", "@rate-limiting")

    # nothing is saved twice
    _, out, _ = cli("add", "https://example.com/sliding-window", "@reading")
    assert "Already saved" in out
    _, out, _ = cli("add", "Write the ADR", "@todo", "@rate-limiting")
    assert "Already on the list" in out
    assert len(notebook.todos(root)) == 2

    # done by a few words, with the result kept in full
    result = "20% slower at p99 on the 180k-row account, and it needs two Redis keys per tenant; staying with token bucket"
    code, out, _ = cli("done", "benchmark sliding", result)
    assert code == 0 and "Done: Benchmark sliding window" in out

    _, out, _ = cli("list", "@rate-limiting")
    # open to-dos first, then notes and links, then what is done
    assert out.index("Write the ADR") < out.index("Token bucket") < out.index("Benchmark sliding window")
    assert "○ Write the ADR" in out and "✓ Benchmark sliding window as an alternative" in out
    assert f"→ {result}" in out  # not cut short
    assert "example.com/sliding-window — Read before the redesign" in out  # a link in a list: its name — why

    _, out, _ = cli("list")
    assert "rate-limiting" in out and "reading" in out
    _, out, _ = cli("list", "@todo")
    assert "Write the ADR" in out and "Benchmark" not in out
    code, _, error = cli("done", "nothing like this")
    assert code == 2 and "nothing matches" in error
    code, _, error = cli("add", "not-a-url", "@unread")
    assert code == 2 and "for a link" in error


def test_notebook_nodes_are_ordinary_nodes(root: Path, tmp_path: Path, monkeypatch) -> None:
    """A note, a link, a to-do and a subject are nodes like any other; what each is follows from its fields."""
    from hive.model import notebook
    from hive.views.map import map_health

    monkeypatch.chdir(tmp_path)  # no project here: things go to the inbox
    assert notebook.default_subject() == "inbox"
    n = notebook.note(root, "First line.\nMore detail.", evidence="ran it")
    link, _ = notebook.save_link(root, "https://example.com/a/", ["reading"])
    task, _ = notebook.todo(root, "Try it", ["reading", "later"])
    assert (n.address, notebook.kind(n)) == ("inbox/first-line", "note")
    assert (link.address, notebook.kind(link)) == ("reading/example-com-a", "link")
    assert (task.address, notebook.kind(task), task.tags) == ("reading/try-it", "todo", {"reading", "later"})
    stored = load(root, n.address)
    assert stored.description == "First line." and stored.metadata["evidence"] == "ran it"
    assert stored.metadata["by"] == "human:t"  # the person here, as git names them

    # every item has a parent: here, the subject it was filed under
    assert notebook.parents_of(stored) == ["_subjects/inbox"]
    assert sorted(notebook.parents_of(task)) == ["_subjects/later", "_subjects/reading"]
    assert load(root, "_subjects/reading").metadata["subject"] is True

    health = map_health(root)
    assert health.undescribed == [] and health.dead_links == [] and health.orphans == []
    finished = notebook.done(root, "try it", "worked")
    assert finished.metadata["status"] == "done" and finished.metadata["done_by"] == "human:t"
    assert finished.metadata["result"] == "worked"
    assert "**Result.** worked" in load(root, task.address).content


def test_notebook_everything_has_a_parent_and_unread_follows_from_it(cli, root: Path, monkeypatch) -> None:
    from hive.model import notebook

    question, _ = notebook.todo(root, "Which tools let an agent claim a task?", ["tools"])
    beads, _ = notebook.save_link(root, "https://example.com/beads", ["tools"], "Task graph?")
    other, _ = notebook.save_link(root, "https://example.com/other", ["tools"])
    assert [n.address for n in notebook.unread_links(root)] == [beads.address, other.address]

    # an agent reads one link and files what it found under it, by a few words of the parent
    monkeypatch.setenv("HIVE_TRIGGER", "agent:test")
    finding = notebook.note(root, "beads claims a task atomically.", under=["example com beads"])
    assert finding.tags == {"tools"}  # the parent's subject, with no --about: nothing misfiled
    assert notebook.parents_of(finding) == [beads.address]
    assert finding.address == "tools/beads-claims-a-task-atomically"
    follow_up, _ = notebook.todo(root, "What happens to a stale claim?", under=[finding.address])
    notebook.done(root, "other", "Read it; nothing about claiming.")
    monkeypatch.delenv("HIVE_TRIGGER")

    # picked up = something sits under it, or it was marked done
    assert notebook.unread_links(root) == []
    page = notebook.about(root, "tools")
    assert [n.address for n in page.sections["notes"]] == []  # the finding is under its link
    assert [n.address for n in page.under[beads.address]] == [finding.address]
    assert [n.address for n in page.under[finding.address]] == [follow_up.address]
    # what is left to do is listed at the top wherever it sits on the map
    assert {n.address for n in page.sections["todo"]} == {question.address, follow_up.address}

    text = notebook.about_text(root, "tools")
    lines = text.splitlines()
    at = next(i for i, line in enumerate(lines) if "example.com/beads" in line)
    assert "(1 under it)" in lines[at] and "(agent)" not in lines[at]
    assert lines[at + 1].startswith("  - beads claims a task atomically.") and "(agent)" in lines[at + 1]
    # an open to-do is listed once, at the top — not nested under its parent note as well
    claim = [line for line in lines if "What happens to a stale claim?" in line]
    assert len(claim) == 1 and claim[0].startswith("[ ]")
    assert "(read) → Read it; nothing about claiming." in text
    # every line names its item by a handle, and the handle works as a reference
    handle = lines[at + 1].rsplit("[", 1)[1].rstrip("]")
    assert notebook.find_item(root, handle).address == finding.address
    assert notebook.find_item(root, f"[{handle}]").address == finding.address

    _, out, _ = cli("list", "@tools")
    assert "· agent" in out and "→ Read it; nothing about claiming." in out
    _, out, _ = cli("read", beads.address)
    assert "Under it:" in out and "beads claims a task atomically." in out
    _, out, _ = cli("read", finding.address)
    assert "by agent:test" in out
    _, out, _ = cli("list")
    assert "tools" in out


def test_about_lists_a_nested_to_do_and_link_once(cli, root: Path) -> None:
    """An open to-do or link that sits under another item is listed once, under it, open to-dos first."""
    cli("add", "Compare the poolers", "@todo", "@pooler")
    cli("add", "Benchmark pgbouncer", "@todo", "@pooler", "--under", "compare the poolers")
    cli("add", "https://github.com/pgbouncer/pgbouncer", "@pooler", "--under", "compare the poolers")
    cli("add", "a finding under the compare todo", "@pooler", "--under", "compare the poolers")
    _, out, _ = cli("list", "@pooler")
    lines = out.splitlines()
    # the nested to-do and link each appear exactly once
    assert sum("Benchmark pgbouncer" in line for line in lines) == 1
    assert out.count("github.com/pgbouncer/pgbouncer") == 1
    assert "Open: 2 to do · 1 unread" in out
    # each sits under its parent, the open to-do first
    parent = next(i for i, line in enumerate(lines) if "Compare the poolers" in line)
    depth = len(lines[parent]) - len(lines[parent].lstrip())
    under = []
    for line in lines[parent + 1:]:
        if not line.strip() or len(line) - len(line.lstrip()) <= depth:
            break
        under.append(line)
    assert "Benchmark pgbouncer" in under[0] and any("github.com/pgbouncer" in line for line in under)
    assert any(line.lstrip().startswith(("-", "·")) and "a finding under the compare todo" in line for line in under)


def test_notebook_refuses_swallowed_options_and_can_move_and_drop(cli, root: Path) -> None:
    from hive.model import notebook

    code, _, error = cli("add", "A finding --under tools")
    assert code == 2 and "`--under`" in error and iter_nodes(root) == []

    stray = notebook.note(root, "Filed in the wrong place.", ["inbox"])
    link, _ = notebook.save_link(root, "https://example.com/x", ["tools"])
    child = notebook.note(root, "A detail.", under=[stray.address])

    code, out, _ = cli("edit", "filed in the wrong", "--under", link.address)
    assert code == 0
    moved = load(root, "tools/filed-in-the-wrong-place")
    assert moved is not None and load(root, stray.address) is None
    assert moved.tags == {"tools"} and notebook.parents_of(moved) == [link.address]
    # what sat under it followed it
    assert notebook.parents_of(load(root, child.address)) == [moved.address]

    code, _, error = cli("drop", moved.address)
    assert code == 2 and "sit under or link to" in error
    assert cli("drop", child.address)[0] == 0
    assert cli("drop", moved.address)[0] == 0
    assert load(root, moved.address) is None and notebook.unread_links(root) == [load(root, link.address)]
    # a subject goes when its last item goes; one that still holds something stays
    assert load(root, "_subjects/inbox") is None and load(root, "_subjects/tools") is not None
    # any command that takes a node takes a few words of it
    assert cli("read", "example x")[0] == 0


def test_under_matches_words_anywhere_and_suggests_near_misses(root: Path) -> None:
    from hive.model import notebook

    ref, _ = notebook.save_link(
        root, "https://example.com/docs/CLI_REFERENCE.md", ["tools"], "Generated CLI reference: claim leases"
    )
    question, _ = notebook.todo(root, "How are stale claims handled?", ["tools"])
    source, _ = notebook.save_link(root, "https://example.com/coordination", under=[question.address])

    # words from the description, not only the title or address
    assert notebook.find_item(root, "generated reference leases").address == ref.address
    with pytest.raises(HiveError, match="closest: .*CLI_REFERENCE"):
        notebook.find_item(root, "reference nonexistentword")
    with pytest.raises(HiveError, match="matches 2 items"):
        notebook.find_item(root, "example com")

    # a link saved under a to-do is still listed under Links once the to-do is done
    notebook.done(root, "stale claims", "Leases with a TTL.")
    page = notebook.about(root, "tools")
    assert {n.address for n in page.sections["links"]} == {ref.address, source.address}
    text = notebook.about_text(root, "tools")
    assert text.count("<https://example.com/coordination>") == 1  # under Links, not nested under its to-do too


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


def test_an_item_in_another_hive_can_be_read_relied_on_and_goes_stale(
    cli, root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hive.core.store import Node, save
    from hive.tracking import deps, remote
    from hive.views.map import map_health

    monkeypatch.setenv("HIVE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(remote, "_FRESH_FOR", 0.0)  # always look again, so edits show at once
    other = tmp_path / "other"
    init_hive(other)
    save(other, Node(address="patterns/sizing", title="Sizing rule", description="How to size it",
                     content="Size for -2°C."), "learn: sizing")
    url = f"git+file://{other}#patterns/sizing.md"

    _add(root, "patterns/plan", "Our plan.")
    code, out, _ = cli("read", url)
    assert code == 0 and "From another hive" in out and "Size for -2°C." in out

    code, out, _ = cli("link", "patterns/plan", url, "--type", "depends-on")
    assert code == 0 and "depends-on" in out
    (dep,) = deps.check(root, load(root, "patterns/plan"))
    assert (dep.state, len(dep.seen)) == ("fresh", 40) and dep.target == url
    assert map_health(root).dead_links == []  # an item elsewhere is not a dead link

    # it changes over there: here it is out of date, with the difference
    node = load(other, "patterns/sizing")
    node.content = "Size for -5°C."
    save(other, node, "edit: sizing")
    code, out, _ = cli("review", "--all", "--diff")
    assert code == 1 and "other: patterns/sizing" in out and "-Size for -2°C." in out and "+Size for -5°C." in out
    code, out, _ = cli("review", "patterns/plan", "re-checked")
    assert code == 0
    assert deps.check(root, load(root, "patterns/plan"))[0].state == "fresh"

    # the other hive disappears: reported, not a crash
    import shutil

    shutil.rmtree(other)
    shutil.rmtree(tmp_path / "cache")
    code, out, _ = cli("review", "--all")
    assert code == 1 and "~ unreachable" in out

    # a link that leads nowhere is refused rather than recorded
    code, _, error = cli("link", "patterns/plan", "git+file:///nonexistent/hive#patterns/x.md")
    assert code == 2 and "cannot reach" in error


def test_cli_add_with_a_name_files_it_under_its_tag(cli, root: Path) -> None:
    from hive.model import notebook

    _add(root, "entities/survey", "Surveyed.")
    code, _, _ = cli(
        "add", "Budget: 45k over two years.", "--name", "budget", "--title", "Budget",
        "--description", "45k over two years", "@money", "@pinned",
        "--link", "survey:depends-on", "--link", "entities/survey:evidence",
    )
    node = load(root, "money/budget")  # --at is gone: the name and the first tag make the address
    assert code == 0 and node is not None
    assert (node.title, node.description, node.pinned, node.tags - {"@pinned"}) == (
        "Budget", "45k over two years", True, {"money"}
    )
    rels = {(link.to, link.rel) for link in node.links}
    assert {("entities/survey", "depends-on"), ("_subjects/money", "part-of")} <= rels
    assert node.metadata["evidence"] == "/entities/survey.md"  # `:evidence` is one of its sources
    assert notebook.parents_of(node) == ["_subjects/money"]

    code, _, error = cli("add", "again", "@money", "--name", "budget")
    assert code == 2 and "already exists" in error


def test_cli_items_take_words_and_commands_fail_clearly(cli, root: Path) -> None:
    import json

    _add(root, "patterns/retry-policy", "Retry 3 times.")
    # several words, unquoted, are one reference
    code, out, _ = cli("read", "retry", "policy", "--json")
    assert code == 0 and json.loads(out)["address"] == "patterns/retry-policy"
    code, out, _ = cli("tag", "retry", "policy", "@api", "@Reliability")
    assert code == 0 and "@api @reliability" in out
    code, out, _ = cli("tag", "retry", "policy", "--remove", "@api")
    assert "@reliability" in out and "@api" not in out
    code, _, error = cli("edit", "retry", "policy")
    assert code == 2 and "nothing to change" in error
    # a note's summary follows its first line when edited
    from hive.model import notebook

    n = notebook.note(root, "First version.\nDetail.", ["x"])
    cli("edit", n.address, "--content", "Second version.\nDetail.")
    assert load(root, n.address).description == "Second version."


def test_mcp_server_offers_the_verbs_as_simple_tools_that_work(root: Path, tmp_path: Path) -> None:
    import asyncio
    import os
    import sys

    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp_types import Implementation

    from hive.mcp.server import TOOLS

    work = tmp_path / "work"
    work.mkdir()
    env = {**os.environ, "HIVE_HOME": str(root)}
    params = StdioServerParameters(command=sys.executable, args=["-m", "hive", "mcp"], env=env, cwd=str(work))

    async def session() -> dict[str, str]:
        out: dict[str, str] = {}
        client = Implementation(name="Test Agent", version="1.2")
        async with stdio_client(params) as (r, w), ClientSession(r, w, client_info=client) as s:
            init = await s.initialize()
            out["instructions"] = init.instructions or ""
            tools = (await s.list_tools()).tools
            out["tools"] = ",".join(t.name for t in tools)
            out["readonly"] = ",".join(t.name for t in tools if t.annotations and t.annotations.read_only_hint)

            async def call(name: str, **kwargs: str) -> str:
                result = await s.call_tool(name, kwargs)
                return result.content[0].text

            out["empty"] = await call("hive_list")
            out["save"] = await call("hive_add", url="https://example.com/a", tags="research @unread", text="read this")
            out["note"] = await call("hive_note", text="It says X.", under="example com a", evidence="the page")
            out["todo"] = await call("hive_todo", text="Check Y", under="it says x")
            out["list"] = await call("hive_todo")
            out["done"] = await call("hive_done", item="check y", result="Y holds.")
            out["about"] = await call("hive_list", tags="@research")
            out["read"] = await call("hive_read", item="it says x")
            out["edit"] = await call("hive_edit", item="it says x", append="Also Z.")
            out["move_bad"] = await call("hive_edit", item="nothing like this", under="x")
            out["tag"] = await call("hive_tag", item="it says x", tags="@finding")
            out["link"] = await call("hive_link", item="it says x", to="example com a", type="cites")
            out["use_bad"] = await call("hive_link", to="it says x", type="depends-on")
            out["status"] = await call("hive_review")
        return out

    out = asyncio.run(session())
    assert out["tools"] == ",".join(TOOLS)
    assert set(out["readonly"].split(",")) == {"hive_list", "hive_read"}
    assert 'Start: hive_list(tags="@<topic>")' in out["instructions"] and len(out["instructions"]) < 1500
    assert out["empty"].startswith("Nothing is filed yet")
    assert out["save"].startswith("added [") and out["save"].endswith("under @research (link, unread)")
    assert out["note"].startswith("added [") and "under example.com/a [" in out["note"]
    assert "[ ] Check Y" in out["list"]
    assert out["done"].startswith("done [")
    about = out["about"]
    assert "(agent)" in about and "→ Y holds." in about and "  - It says X." in about  # nested under the link
    assert "by test-agent/1.2" in out["read"] and "evidence: the page" in out["read"]
    assert out["edit"].startswith("updated ")
    assert out["move_bad"].startswith("error: nothing matches")
    assert out["tag"].endswith("@research @finding")
    assert "cites →" in out["link"]
    assert out["use_bad"].startswith("error: link what?")
    assert "No dependencies recorded" in out["status"]


def test_agent_text_is_compact(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """What an agent reads: handles not addresses, one line per item, nothing repeated."""
    from hive.model import notebook
    from hive.views import brief

    link, _ = notebook.save_link(root, "https://example.com/guide", ["heating"], "Plain guide")
    note = notebook.note(root, "Radiators may need upsizing. " + "Detail. " * 60, under=[link.address], evidence="guide")
    notebook.todo(root, "Get a survey", under=[note.address])
    text = brief.about_text(root, "heating")
    assert "patterns/" not in text and "entities/" not in text  # addresses replaced by handles
    longest = max(len(line) for line in text.splitlines())
    assert longest < 260
    assert len(text) < 900

    read = brief.read_text(root, note.address)
    assert read.count("Radiators may need upsizing.") == 1  # the summary is not repeated
    assert "under: example.com/guide [" in read and "evidence: guide" in read

    # the CLI gives the same text when its reader is a program
    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.setenv("HIVE_PLAIN", "1")
    capsys.readouterr()
    main(["list", "@heating"])
    listed = brief.list_text(root, ["heating"])
    assert capsys.readouterr().out.strip() == listed.strip()
    assert "patterns/" not in listed and max(len(line) for line in listed.splitlines()) < 260 and len(listed) < 900
    main(["add", "Second finding.", "--under", "radiators"])
    out = capsys.readouterr().out
    assert "patterns/" not in out and "under Radiators may need upsizing" in out


def test_any_agent_tool_can_be_run_from_the_terminal(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from hive.mcp import server as mcp_server
    from hive.tracking import deps

    _add(root, "entities/dates", "Out on the 3rd.")
    monkeypatch.setenv("HIVE_HOME", str(root))
    capsys.readouterr()
    assert main(["mcp", "--call", "hive_note", "text=Plan: day 1 Tokyo.", "tags=trip", "relies_on=dates"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("added [") and out.strip().endswith("under @trip")
    plan = next(n for n in iter_nodes(root) if n.title.startswith("Plan:"))
    assert [d.target for d in deps.check(root, plan)] == ["entities/dates"]
    assert plan.metadata["by"] == "agent/unknown"  # an agent nobody named
    assert mcp_server.call(root, "hive_list", {"tags": "trip"}).startswith("# @trip")
    assert main(["mcp", "--call", "hive_nope"]) == 2
    assert main(["mcp", "--call", "hive_list", "oops"]) == 2


def test_a_review_records_who_when_and_why(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.tracking import deps

    monkeypatch.setenv("HIVE_NOW", "2026-10-04T09:00:00Z")
    _add(root, "entities/dates", "Out on the 3rd.")
    _add(root, "patterns/plan", "Day 1 Tokyo.")
    deps.depend(root, "patterns/plan", "entities/dates", trigger="agent", evidence="the booking")
    (dep,) = deps.check(root, load(root, "patterns/plan"))
    assert (dep.state, dep.reviewed, dep.by, dep.evidence) == ("fresh", "2026-10-04T09:00:00Z", "agent/unknown", "the booking")

    actions.edit(root, "entities/dates", content="Out on the 4th.")
    monkeypatch.setenv("HIVE_NOW", "2026-11-02T09:00:00Z")
    out = actions.confirm(root, "patterns/plan", trigger="you", evidence="moved day 1")
    assert out.startswith("recorded: plan [") and "no evidence given" not in out
    link = load(root, "patterns/plan").link_to("entities/dates", "depends-on")
    assert (link.reviewed, link.by, link.evidence) == ("2026-11-02T09:00:00Z", "human:you", "moved day 1")
    # OKF §5.2: the review is a verification event on the plan, by a person
    assert load(root, "patterns/plan").metadata["verified"] == [{"by": "human:you", "at": "2026-11-02T09:00:00Z"}]  # type: ignore[union-attr]
    from hive.views import brief

    read = brief.read_text(root, "patterns/plan")
    assert "depends-on → dates [" in read and "(unchanged since reviewed 2026-11-02 by you)" in read


def test_what_rests_on_something_that_needs_review_says_so(root: Path) -> None:
    """A plan whose own dependency is unchanged, but whose basis changed upstream, is not shown as fine."""
    from hive.tracking import deps, review

    _add(root, "entities/dates", "Out on the 3rd.")
    _add(root, "patterns/itinerary", "Day 1 Tokyo.", depends_on=["entities/dates"])
    _add(root, "patterns/arrival", "Bus at 23:00.", depends_on=["patterns/itinerary"])
    actions.edit(root, "entities/dates", content="Out on the 4th.")

    state = review.review(root)
    assert state.needs == {"patterns/itinerary"} and state.upstream == {"patterns/arrival"}
    (dep,) = state.for_item("patterns/arrival")
    assert dep.state == deps.FRESH and state.state(dep) == deps.UPSTREAM

    text, ok = actions.status(root, "patterns/arrival", diff=True)
    assert not ok
    assert "itinerary [" in text and "changed since reviewed" in text
    assert "Resting on those: arrival [" in text

    actions.confirm(root, "patterns/itinerary", evidence="checked")
    assert review.review(root).upstream == set()


def test_claims_with_nothing_behind_them_are_shown(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.model import notebook
    from hive.tracking import review
    from hive.views import brief

    _add(root, "entities/dates", "Out on the 3rd.")  # a person's fact, relied on, no source
    _add(root, "patterns/plan", "Day 1.", depends_on=["entities/dates"], evidence="the dates")
    monkeypatch.setenv("HIVE_TRIGGER", "agent")
    guess = notebook.note(root, "Tickets sell out in hours.", ["tokyo"])  # agent, nothing behind it
    cited = notebook.note(root, "Closed on Tuesdays.", ["tokyo"], evidence="museum site")
    link, _ = notebook.save_link(root, "https://example.com/museum", ["tokyo"])
    under = notebook.note(root, "Opens at 10.", under=[link.address])  # its parent is its source
    monkeypatch.delenv("HIVE_TRIGGER")
    notebook.note(root, "I would love a ryokan.", ["kyoto"])  # a person's wish: not a gap

    state = review.review(root)
    assert state.unsourced == {"entities/dates": "relied on by 1", guess.address: "written by an agent"}
    assert cited.address not in state.unsourced and under.address not in state.unsourced

    text = brief.about_text(root, "tokyo")
    assert "Tickets sell out in hours. (agent) (no source) [" in text
    assert "Closed on Tuesdays. (agent) [" in text
    status, ok = actions.status(root, diff=False)
    assert ok and "No source (cannot be checked): " in status and "dates [" in status

    # giving a fact its source, without changing its text, clears it — and flags nothing
    assert actions.edit(root, "entities/dates", evidence="booking confirmation").startswith("updated")
    state = review.review(root)
    assert "entities/dates" not in state.unsourced and state.needs == set()
    assert load(root, "entities/dates").metadata["evidence"] == "booking confirmation"


def test_status_says_what_it_cannot_check(cli, root: Path) -> None:
    code, out, _ = cli("review", "--all")
    assert code == 0 and "nothing here can be checked" in out
    _add(root, "entities/dates", "Out on the 3rd.", evidence="booking")
    _add(root, "patterns/plan", "Day 1.", depends_on=["entities/dates"], evidence="dates")
    code, out, _ = cli("review", "--all")
    assert code == 0
    assert "The one recorded dependency is unchanged since it was reviewed" in out
    assert "Only recorded dependencies are checked" in out
    code, out, _ = cli("review", "--all", "--fresh")
    assert "✓ unchanged" in out and "unchanged since reviewed" in out and ": dates" in out


def test_an_agent_is_told_when_its_note_has_no_source(root: Path) -> None:
    from hive.mcp import server as mcp_server

    bare = mcp_server.call(root, "hive_note", {"text": "Trains stop at midnight.", "tags": "tokyo"})
    assert bare.startswith("added [") and "no source" in bare
    cited = mcp_server.call(root, "hive_note", {"text": "Bus until 23:30.", "tags": "tokyo", "evidence": "timetable"})
    assert "no source" not in cited
    handle = bare.split("[", 1)[1].split("]", 1)[0]
    fixed = mcp_server.call(root, "hive_edit", {"item": handle, "evidence": "station board"})
    assert fixed.startswith("updated [")
    assert "no source" not in mcp_server.call(root, "hive_list", {"tags": "tokyo"})


def test_a_file_is_kept_with_its_item(cli, root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import files
    from hive.mcp import server as mcp_server
    from hive.tracking import review
    from hive.views import brief

    pdf = tmp_path / "booking.pdf"
    pdf.write_bytes(b"%PDF-1.4 booking KX7Q2P")
    photo = tmp_path / "view.jpg"
    photo.write_bytes(b"\xff\xd8" + b"x" * 3000)

    code, out, _ = cli("add", "Out on Sat 3 April", "@trip", "--title", "Dates", "--attach", str(pdf))
    assert code == 0 and "keeps booking.pdf (23 B)" in out
    dates = load(root, "trip/dates")
    stored = files.attached(dates)
    assert len(stored) == 1 and stored[0].startswith("_files/") and stored[0].endswith("/booking.pdf")
    assert (root / stored[0]).read_bytes() == pdf.read_bytes()
    assert not subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout
    # a file is a source; it never makes anything need review
    assert "trip/dates" not in review.review(root).unsourced
    _add(root, "patterns/plan", "Day 1.", depends_on=["trip/dates"], evidence="dates")
    cli("edit", "dates", "--attach", str(photo))
    assert review.review(root).needs == set()

    # shown to a person, and to an agent with where to open it
    code, out, _ = cli("read", "dates")
    assert "Files:" in out and "booking.pdf · 23 B" in out and "view.jpg · 3 KB" in out
    assert "files: booking.pdf (23 B) " + str(root / stored[0]) in brief.read_text(root, "dates")
    assert "(2 files)" in brief.about_text(root, "trip")

    # the same file twice is stored once; removing it from the last item removes it from the hive
    cli("add", "Seat map", "@trip", "--attach", str(pdf))
    assert len(list((root / "_files").rglob("booking.pdf"))) == 1
    code, out, _ = cli("edit", "dates", "--detach", "booking.pdf")
    assert "no longer keeps booking.pdf" in out and (root / stored[0]).exists()  # the seat map keeps it
    cli("drop", "seat map")
    assert not (root / stored[0]).exists()

    # too big, or not there: refused before anything is written
    monkeypatch.setenv("HIVE_MAX_FILE_MB", "0.001")
    code, _, err = cli("add", "Big", "@trip", "--attach", str(photo))
    assert code == 2 and "the hive keeps files up to 1 KB" in err and "add` its link" in err
    code, _, err = cli("add", "Gone", "@trip", "--attach", str(tmp_path / "nope.pdf"))
    assert code == 2 and "no such file" in err
    assert load(root, "patterns/trip/big") is None

    # the browser view lists them, with a link that opens them
    from hive.web.page import graph_data

    page = {n["id"]: n for n in graph_data(root)["nodes"]}
    assert [f["name"] for f in page["trip/dates"]["files"]] == ["view.jpg"]
    assert page["trip/dates"]["files"][0]["href"].startswith("file://")

    # an agent attaches by path
    monkeypatch.delenv("HIVE_MAX_FILE_MB")
    answer = mcp_server.call(root, "hive_note", {"text": "Ticket", "tags": "trip", "attach": str(pdf)})
    assert answer.startswith("added [") and "no source" not in answer


def test_an_item_can_be_written_and_changed_in_an_editor(cli, root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.cli import editor

    script = tmp_path / "person.py"
    script.write_text(
        "import pathlib, sys\n"
        "p = pathlib.Path(sys.argv[1]); text = p.read_text()\n"
        "pathlib.Path(sys.argv[1] + '.seen').write_text(text)\n"
        "for old, new in [('Day 1: Tokyo.', 'Day 1: Tokyo, then Kyoto.'), ('evidence: dates', 'evidence: the new dates'),"
        " ('title: Plan', 'title: Plan: two cities')]:\n"
        "    text = text.replace(old, new)\n"
        "p.write_text(text)\n"
    )
    monkeypatch.setenv("EDITOR", f"python3 {script}")
    _add(root, "entities/dates", "Out on the 3rd.", evidence="booking")
    actions.add(root, "patterns/plan", "Plan", "the plan", "Day 1: Tokyo.", depends_on=["entities/dates"])
    actions.edit(root, "patterns/plan", evidence="dates")
    _add(root, "patterns/hotels", "Shinjuku.", depends_on=["patterns/plan"], evidence="plan")

    code, out, _ = cli("edit", "plan", "--editor")
    assert code == 0 and "Updated Plan: two cities" in out and "now needs review" in out and "hotels" in out
    plan = load(root, "patterns/plan")
    assert plan.title == "Plan: two cities" and plan.content.strip() == "Day 1: Tokyo, then Kyoto."
    assert plan.metadata["evidence"] == "the new dates"
    assert [link.to for link in plan.links if link.rel == "depends-on"] == ["entities/dates"]  # links kept

    # untouched: nothing saved; without a terminal and without --editor: a clear refusal
    monkeypatch.setenv("EDITOR", "true")
    code, out, _ = cli("edit", "plan", "-e")
    assert code == 0 and "is unchanged" in out
    code, _, err = cli("edit", "plan")
    assert code == 2 and "run it in a terminal to change it in your editor" in err

    # the header is plain `name: value`: colons and quotes are fine, mistakes are explained
    fields = editor.parse("---\n# help\ntitle: Seat map: 14A\ndescription: 'quoted'\nevidence:\n---\nText\n")
    assert (fields.title, fields.description, fields.evidence, fields.text) == ("Seat map: 14A", "quoted", "", "Text")
    with pytest.raises(ValueError, match="not 'tags'"):
        editor.parse("---\ntags: x\n---\nText\n")
    with pytest.raises(ValueError, match="--- lines"):
        editor.parse("title: x\nText\n")

    # a new note, written in the editor
    writer = tmp_path / "writer.py"
    writer.write_text(
        "import pathlib, sys\np = pathlib.Path(sys.argv[1])\n"
        "p.write_text(p.read_text().replace('evidence: \\n', 'evidence: the hotel site\\n') + 'Check-in from 15:00.\\n')\n"
    )
    monkeypatch.setenv("EDITOR", f"python3 {writer}")
    code, out, _ = cli("add", "@trip", "-e")
    assert code == 0 and "Added" in out
    note = load(root, "trip/check-in-from-15-00")
    assert note is not None and note.metadata["evidence"] == "the hotel site"


def test_items_are_filed_by_subject_and_keep_a_stored_handle(root: Path) -> None:
    from hive.core.store import handles
    from hive.model import notebook

    note = notebook.note(root, "Out on the 3rd.", ["trip"], name="dates")
    link, _ = notebook.save_link(root, "https://example.com/rail", ["trip"])
    task, _ = notebook.todo(root, "Book the trains", ["trip"])
    assert (note.address, notebook.kind(note)) == ("trip/dates", "note")
    assert link.address.startswith("trip/") and notebook.kind(link) == "link" and notebook.kind(task) == "todo"
    assert notebook.kind(load(root, "_subjects/trip")) == "subject"  # type: ignore[arg-type]
    # the handle is in the file, and it is the one every list shows
    assert note.metadata["handle"] == handles(iter_nodes(root))["trip/dates"]
    # folders carry no meaning, and a markdown file without frontmatter (a README) is not an item
    (root / "patterns").mkdir()
    (root / "patterns" / "plain.md").write_text("Just text.\n")
    assert (root / "index.md").exists() and {"index", "patterns/plain"}.isdisjoint(n.address for n in iter_nodes(root))


def test_moving_an_item_keeps_its_links_handle_and_reviews(cli, root: Path) -> None:
    from hive.core.store import handles
    from hive.model import notebook

    notebook.note(root, "Out on Saturday 3 April.", ["trip"], name="dates", evidence="booking")
    notebook.note(root, "Day 1: land and sleep.", ["trip"], name="plan", depends_on=["trip/dates"], evidence="dates")
    handle = handles(iter_nodes(root))["trip/dates"]

    code, out, _ = cli("tag", "trip/dates", "@flights", "--remove", "@trip")
    assert code == 0 and "now at flights/dates" in out
    moved = load(root, "flights/dates")
    assert moved is not None and load(root, "trip/dates") is None
    assert handles(iter_nodes(root))["flights/dates"] == handle
    link = next(x for x in load(root, "trip/plan").links if x.rel == "depends-on")  # type: ignore[union-attr]
    assert (link.to, link.seen_path) == ("flights/dates", "trip/dates")
    assert _states(root, "trip/plan") == {"flights/dates": deps.FRESH}   # still reviewed: same text

    # a change after the move is still shown against the version reviewed, where it was then
    actions.edit(root, "flights/dates", content="Out on Sunday 4 April.")
    stale = deps.check(root, load(root, "trip/plan"))[0]  # type: ignore[arg-type]
    assert stale.state == deps.STALE and "-Out on Saturday 3 April." in stale.diff
    deps.confirm(root, "trip/plan", None, "you", "moved the plan to Sunday")
    link = next(x for x in load(root, "trip/plan").links if x.rel == "depends-on")  # type: ignore[union-attr]
    assert link.seen_path == "" and _states(root, "trip/plan") == {"flights/dates": deps.FRESH}


def test_an_agent_can_name_the_link_it_saves(root: Path) -> None:
    from hive.mcp import server as mcp_server

    named = mcp_server.call(root, "hive_add", {"url": "https://en.wikipedia.org/wiki/Token_bucket",
                                               "tags": "rate-limiting", "title": "Token bucket (Wikipedia)"})
    plain = mcp_server.call(root, "hive_add", {"url": "https://example.com/x", "tags": "rate-limiting"})
    assert named.startswith("added [") and plain.startswith("added [")
    titles = {n.metadata.get("url"): n.title for n in iter_nodes(root) if n.metadata.get("url")}
    assert titles == {"https://en.wikipedia.org/wiki/Token_bucket": "Token bucket (Wikipedia)",
                      "https://example.com/x": "example.com/x"}


def test_a_note_or_to_do_said_again_is_refused_naming_the_first(cli, root: Path) -> None:
    from hive.mcp import server as mcp_server
    from hive.model import notebook

    first = notebook.note(root, "A token bucket allows a burst up to its size, then a steady rate; a fixed window "
                                "lets a client send twice its limit across a window boundary.", ["rate-limiting"])
    ref = "[" + handles(iter_nodes(root))[first.address] + "]"
    again = ("Token bucket: a client can burst up to the bucket size, then a steady rate. With a fixed window "
             "a client can send twice its limit across the window boundary.")
    with pytest.raises(notebook.AlreadySaidError) as refused:
        notebook.note(root, again, ["rate-limiting"])
    assert refused.value.node.address == first.address and ref in str(refused.value)
    assert not any(n.address.startswith("_subjects/") and n.title != "rate-limiting" for n in iter_nodes(root))

    # the same words about different things are not the same thing
    notebook.note(root, "Quote from GreenHeat: £13,900 before the grant. 8 kW heat pump, 7-year warranty.", ["heating"])
    notebook.note(root, "Quote from Comfort Energy: £12,100 before the grant. 7 kW heat pump, 5-year warranty.", ["heating"])

    # a person is told how to add to it or to write it anyway; an agent, in its own terms
    code, _, error = cli("add", again, "@rate-limiting")
    assert code == 2 and ref in error and "--new" in error and f"hive edit {ref.strip('[]')}" in error
    answer = mcp_server.call(root, "hive_note", {"text": again, "tags": "rate-limiting"})
    assert answer.startswith("not added: this looks like " + ref) and "new=true" in answer and "hive_edit" in answer
    assert mcp_server.call(root, "hive_note", {"text": again, "tags": "rate-limiting", "new": "true"}).startswith("added")
    code, _, _ = cli("add", again + " Twice.", "@rate-limiting", "--new")
    assert code == 0

    # a to-do: the same one is already listed; one in other words, or one already done, is refused
    todo, _ = notebook.todo(root, "Show requests left on the dashboard's API page", ["web"])
    assert notebook.todo(root, "show requests left on the dashboard's api page", ["web"]) == (load(root, todo.address), False)
    with pytest.raises(notebook.AlreadySaidError, match="still open"):
        notebook.todo(root, "Show the requests left on the API page of the dashboard", ["web"])
    notebook.done(root, todo.address, "PR #88")
    with pytest.raises(notebook.AlreadySaidError, match="done .*PR #88. Pass --new if it needs doing again"):
        notebook.todo(root, "Show requests left on the dashboard's API page", ["web"])
    answer = mcp_server.call(root, "hive_todo", {"text": "Show requests left on the dashboard's API page"})
    assert answer.startswith("not added: ") and "new=true" in answer
    _, created = notebook.todo(root, "Show requests left on the dashboard's API page", ["web"], new=True)
    assert created


def test_context_puts_what_matters_first_and_stays_within_its_budget(root: Path, tmp_path: Path) -> None:
    from hive.model import notebook

    _seed(root)  # _projects/gateway relies on a changed item: out of date
    notebook.note(root, "Use the staging cluster for load tests.\nNever production.", ["ops"], pin=True)
    for i in range(40):
        notebook.todo(root, f"Migrate service number {i} to the new gateway configuration", ["gateway"], new=True)
    notebook.note(root, "Redis is shared by every pod; it holds sessions.", ["infra"], evidence="helm values")
    notebook.note(root, "Grafana dashboards live in the ops repository.", ["infra"], evidence="repo")

    full = actions.context(root, "_projects/gateway", ["gateway"], budget=0)
    assert "Left out" not in full and full.count("Migrate service number") == 40
    order = ["# Hive", "## Out of date in this project", "## Always relevant: Use the staging", "# @gateway", "Tags:"]
    assert [full.index(part) for part in order] == sorted(full.index(part) for part in order)

    short = actions.context(root, "_projects/gateway", ["gateway"], budget=1500)
    assert len(short) <= 1500
    assert "## Out of date in this project" in short and "Never production." in short
    assert "more lines: hive list @gateway" in short and "Left out to keep this short: Tags (hive list)." in short

    # given a goal, what is about it comes before the subject's page, whatever its subject
    aimed = actions.context(root, "_projects/gateway", ["gateway"], goal="Move the sessions out of the shared Redis pod")
    about = aimed[aimed.index("## About the goal"):]
    assert "Redis is shared by every pod" in about and "@infra" in about and "Grafana" not in about
    assert aimed.index("## About the goal") < aimed.index("# @gateway")
    # nothing from the page shown below is listed twice
    assert "Migrate service" not in actions.context(
        root, "_projects/gateway", ["gateway"], goal="migrate the gateway configuration"
    ).split("# @gateway")[0]
    # the default is a cap, and a small one
    assert len(actions.context(root, "_projects/gateway", ["gateway"])) <= actions.CONTEXT_BUDGET


def test_a_batch_is_one_commit_or_none(cli, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import io

    from hive.core.store import batch
    from hive.model import notebook

    def log() -> list[str]:
        out = subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True).stdout
        return out.splitlines()

    notebook.note(root, "Out on the 3rd.", ["trip"], name="dates")
    (root / "trip" / "by-hand.md").write_text("---\ntitle: By hand\n---\nA person wrote this.\n")  # not committed
    before = len(log())
    with batch(root, "plan the trip", "you", "the booking") as done:
        notebook.note(root, "Hotel near the station.", ["trip"], name="hotel")
        notebook.todo(root, "Book the trains", ["trip"])
        actions.edit(root, "trip/dates", content="Out on the 4th.")
    assert len(done) == 3 and len(log()) == before + 2  # the person's edit, then the batch
    message = subprocess.run(["git", "log", "-1", "--format=%B"], cwd=root, capture_output=True, text=True).stdout
    assert message.startswith("batch: plan the trip\n\n- note: Hotel near the station.\n- todo: Book the trains\n- edit:")
    assert "Trigger: human:you\nEvidence: the booking" in message

    # anything failing puts everything back
    head = log()[0]
    with pytest.raises(HiveError), batch(root, "half done"):
        notebook.note(root, "A note that will not stay.", ["trip"], name="gone")
        actions.edit(root, "trip/dates", content="Out on the 5th.")
        notebook.note(root, "x", ["trip"], name="hotel")  # already exists
    assert log()[0] == head and load(root, "trip/gone") is None
    assert load(root, "trip/dates").content.strip() == "Out on the 4th."  # type: ignore[union-attr]
    with batch(root, "pins") as done:  # a dependency in a batch: pinned to the batch's commit, right after
        deps.depend(root, "trip/hotel", "trip/dates")
    assert done.pinned == 1 and log()[:2] == ["pin: what relies on what, as of pins", "batch: pins"]

    # from the command line: one hive command per line
    monkeypatch.setattr("sys.stdin", io.StringIO(
        "# tidy the trip\nadd 'Kyoto: two nights' @trip --name kyoto\nhive add 'Book Kyoto' @todo @trip\n"
    ))
    code, out, _ = cli("batch", "-m", "Kyoto")
    assert code == 0 and "2 changes in one commit: Kyoto" in out and log()[0] == "batch: Kyoto"
    monkeypatch.setattr("sys.stdin", io.StringIO("add 'Osaka: one night' @trip\ndone 'no such thing'\n"))
    code, _, error = cli("batch", "-m", "Osaka")
    assert code == 2 and "nothing matches" in error and log()[0] == "batch: Kyoto"
    assert not any("osaka" in n.address for n in iter_nodes(root))


def test_a_note_can_replace_others_and_what_relied_on_them_follows(cli, root: Path) -> None:
    from hive.mcp import server as mcp_server
    from hive.model import notebook
    from hive.views import brief

    a = notebook.note(root, "Burst of 20 per key.", ["limits"], name="burst", evidence="the decision")
    b = notebook.note(root, "Refill of 100 a minute.", ["limits"], name="refill", evidence="the decision")
    plan = notebook.note(root, "Dashboard shows the burst.", ["web"], name="plan", depends_on=["limits/burst"])
    task, _ = notebook.todo(root, "Raise the burst for batch clients", ["limits"])
    with pytest.raises(HiveError, match="still to do"):
        notebook.note(root, "Folded.", replaces=[task.address])
    with pytest.raises(HiveError, match="only notes, links and finished to-dos"):
        notebook.note(root, "Folded.", replaces=["#limits"])

    c = notebook.note(root, "Token bucket: bursts of 60, refill of 100 a minute.", replaces=["burst", "refill"],
                      evidence="the fix")
    assert c.tags == {"limits"} and c.address.startswith("limits/")  # it takes their subject
    page = notebook.about(root, "limits")
    assert [n.address for n in page.sections["notes"]] == [c.address]
    assert notebook.subjects(root)["limits"]["notes"] == 1
    with pytest.raises(HiveError, match="already replaced"):
        notebook.note(root, "Again.", replaces=["limits/burst"])
    # still readable, and says by what
    assert "replaced by: Token bucket" in brief.read_text(root, a.address)
    assert "(replaced by [" in brief.search_text(root, "burst")

    # what relied on the old note needs review against the new one; confirming moves it there
    found = {dep.target: dep for dep in deps.check(root, load(root, plan.address))}  # type: ignore[arg-type]
    assert found[a.address].state == deps.REPLACED and found[a.address].replaced_by == c.address
    assert "-Burst of 20 per key." in found[a.address].diff and "+Token bucket" in found[a.address].diff
    text, ok = actions.status(root, diff=True)
    assert not ok and "replaced by Token bucket" in text and "moves a dependency on a replaced item" in text
    assert deps.confirm(root, plan.address, None, "you", "now says 60") == [c.address]
    assert [link.to for link in load(root, plan.address).links if link.rel == "depends-on"] == [c.address]  # type: ignore[union-attr]
    assert actions.status(root)[1]

    # an agent folds through hive_note, and is told what it replaced
    d = notebook.note(root, "Retry-After on every 429.", ["limits"], name="retry", evidence="the draft")
    answer = mcp_server.call(root, "hive_note", {"text": "429s carry Retry-After; responses carry RateLimit.",
                                                 "replaces": d.address, "evidence": "the draft"})
    assert "it replaces [" in answer and load(root, d.address) is not None  # replaced, not gone
    # dropping the replacement makes the old ones current again
    notebook.drop(root, c.address, force=True)
    assert {n.address for n in notebook.about(root, "limits").sections["notes"]} >= {a.address, b.address}


def test_a_subject_says_where_things_stand(cli, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.mcp import server as mcp_server
    from hive.model import notebook
    from hive.views import brief

    monkeypatch.setenv("HIVE_NOW", "2026-10-01T09:00:00")
    for i in range(brief.SUMMARY_AFTER):
        notebook.note(root, f"Finding number {i} about the gateway.", ["gateway"], new=True, evidence="logs")
    assert "No summary yet: say where things stand with hive_edit item=@gateway" in brief.about_text(root, "gateway")
    # a subject made before summaries existed carries a sentence that is not one
    node = load(root, "_subjects/gateway")
    assert node is not None and notebook.summary(node) == ""
    node.content = "Everything filed under `gateway` sits under this node."
    assert notebook.summary(node) == ""

    monkeypatch.setenv("HIVE_NOW", "2026-11-01T09:00:00")
    notebook.summarize(root, "gateway", "Moving to the new gateway; 3 services left.", "you", "the plan")
    text = brief.about_text(root, "gateway")
    assert text.splitlines()[1] == "Summary (2026-11-01, you):"
    assert text.splitlines()[2] == "Moving to the new gateway; 3 services left."
    assert "- gateway: 8 notes — Moving to the new gateway; 3 services left." in brief.about_text(root)
    assert "Moving to the new gateway" in actions.context(root, tags=["gateway"])
    monkeypatch.setenv("HIVE_NOW", "2026-11-02T09:00:00")
    notebook.note(root, "Service 4 is moved as well.", ["gateway"], evidence="deploy log")
    assert "(1 item added or done since; rewrite it: hive_edit item=@gateway content=<summary>)" in brief.about_text(root, "gateway")

    # an agent rewrites it through hive_edit, and anyone reads it as #gateway
    answer = mcp_server.call(root, "hive_edit", {"item": "#gateway", "content": "On the new gateway: 2 services left."})
    assert answer == "@gateway described: it comes first wherever @gateway is listed"
    node = load(root, "_subjects/gateway")
    assert node is not None and node.metadata["by"] == "agent/unknown"
    assert "On the new gateway: 2 services left." in brief.read_text(root, "#gateway")
    code, out, _ = cli("edit", "@gateway")  # not a terminal: it prints it
    assert code == 0 and out.strip() == "On the new gateway: 2 services left."
    code, out, _ = cli("edit", "@gateway", "All moved.")
    assert code == 0 and "@gateway described" in out
    code, out, _ = cli("edit", "@gateway", "Two left.")  # the verb: a tag's description is edited as an item is
    assert code == 0 and "On the new gateway" not in brief.read_text(root, "#gateway")
    code, out, _ = cli("edit", "@nowhere", "A tag described before anything carries it.")  # an idea starts from what it is
    assert code == 0 and load(root, "_subjects/nowhere") is not None


def test_usage_is_kept_outside_the_hive_and_follows_an_item(cli, root: Path) -> None:
    from hive.mcp import server as mcp_server
    from hive.model import notebook
    from hive.views import usage

    a = notebook.note(root, "Check-in from 15:00.", ["trip"], name="checkin", evidence="hotel")
    b = notebook.note(root, "Breakfast is included.", ["trip"], name="breakfast", evidence="hotel")
    mcp_server.call(root, "hive_list", {"tags": "trip"})
    mcp_server.call(root, "hive_read", {"item": "checkin"})
    used = usage.tally(root)
    assert (used[a.address].shown, used[a.address].read) == (1, 1) and used[b.address].read == 0
    assert subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout == ""
    # kept by short id: moving the item keeps what was recorded
    notebook.move(root, "checkin", ["hotel"])
    assert usage.tally(root)["hotel/checkin"].read == 1
    c = notebook.note(root, "Late checkout costs extra.", ["trip"], name="checkout", evidence="hotel")
    code, out, _ = cli("usage", "trip")
    assert code == 0 and "not looked at" in out and "1 of 2 not looked at" in out
    assert c.title in out and "--replaces" in out


def _on(monkeypatch: pytest.MonkeyPatch, day: str) -> None:
    """Act on `day` at 09:00: what items record and what git dates its commits."""
    stamp = f"{day}T09:00:00"
    for key in ("HIVE_NOW", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
        monkeypatch.setenv(key, stamp)


def test_what_changed_since_a_date_a_span_an_item_or_a_commit(cli, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.mcp import server as mcp_server
    from hive.model import notebook
    from hive.tracking import changes

    _on(monkeypatch, "2026-11-01")
    notebook.note(root, "Rate limits: 100 a minute, bursts of 20.", ["limits"], name="plan", evidence="design")
    task, _ = notebook.todo(root, "Build the middleware", ["limits"])
    notebook.note(root, "An idea we will not keep.", ["limits"], name="idea", evidence="chat")
    notebook.note(root, "Stray note about tokens.", ["inbox"], name="stray", evidence="chat")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()

    _on(monkeypatch, "2026-11-08")
    report = notebook.note(root, "Weekly report: limits decided.", ["reports"], name="week-45", evidence="the hive")

    _on(monkeypatch, "2026-11-10")
    actions.edit(root, "limits/plan", content="Rate limits: 100 a minute, bursts of 60.")
    notebook.done(root, task.address, "PR #214")
    notebook.drop(root, "limits/idea")
    notebook.move(root, "inbox/stray", ["limits"])
    notebook.corroborate(root, "limits/plan", "the Northwind incident")
    notebook.note(root, "Buckets live in Redis.", ["limits"], name="redis", evidence="helm values")
    notebook.summarize(root, "limits", "Token bucket, 100 a minute, bursts of 60.")

    _on(monkeypatch, "2026-11-12")
    found = changes.changes(root, "2026-11-09")
    kinds = {c.address: (c.kind, c.also) for c in found.found}
    assert kinds["limits/plan"] == ("edited", ["corroborated"])
    assert kinds[task.address][0] == "done"  # its result is not an edit
    assert kinds["limits/idea"][0] == "dropped" and kinds["limits/redis"][0] == "added"
    assert kinds["limits/stray"][0] == "moved" and kinds["_subjects/limits"][0] == "summary"
    assert report.address not in kinds  # written before the 9th

    # the same, said four ways: a span, the last report, a commit, and only one subject
    assert {c.address for c in changes.changes(root, "3d").found} == set(kinds)
    assert {c.address for c in changes.changes(root, "week-45").found} == set(kinds)
    assert report.address in {c.address for c in changes.changes(root, head[:10]).found}
    assert all("limits" in (c.node or c.before).tags or c.kind == "summary"  # type: ignore[union-attr]
               for c in changes.changes(root, "2026-11-09", "limits").found)

    text = changes.changes_text(root, "week-45")
    assert text.startswith("Changed since Weekly report: limits decided. (2026-11-08): 6")
    assert "Dropped (1)\n  - An idea we will not keep. (limits/idea) 2026-11-10" in text
    assert "(also corroborated)" in text and "— was @inbox" in text and "@limits 2026-11-10: Token bucket" in text
    assert mcp_server.call(root, "hive_list", {"since": "week-45"}) == text
    code, out, _ = cli("list", "@limits", "--since", "2026-11-09")
    assert code == 0 and "Changed in @limits since 2026-11-09" in out and "Dropped" in out
    assert "Nothing changed since 2026-11-11." in changes.changes_text(root, "2026-11-11")
    with pytest.raises(HiveError, match="not a date"):
        changes.changes(root, "whenever")


def test_a_finding_from_another_source_corroborates_the_one_written(cli, root: Path) -> None:
    from hive.mcp import server as mcp_server
    from hive.model import notebook
    from hive.views import brief

    first = notebook.note(root, "vLLM 0.12 adds speculative decoding for Qwen models.", ["engines"],
                          evidence="https://github.com/vllm-project/vllm/releases/tag/v0.12.0")
    plan = notebook.note(root, "Try speculative decoding on the box.", ["engines"], name="try",
                         depends_on=[first.address], evidence="the release")
    again = "vLLM 0.12 adds speculative decoding for Qwen models, per its blog."

    code, _, error = cli("add", again, "@engines", "--evidence", "https://blog.vllm.ai/v0.12")
    assert code == 2 and "--corroborate" in error
    code, _, error = cli("add", again, "@engines", "--corroborate")
    assert code == 2 and "give your source with --evidence" in error
    code, out, _ = cli("add", again, "@engines", "--evidence", "https://blog.vllm.ai/v0.12", "--corroborate")
    assert code == 0 and "your source is added to it (2 sources)" in out
    answer = mcp_server.call(root, "hive_note", {"text": again, "tags": "engines", "corroborate": "true",
                                                 "evidence": "https://news.ycombinator.com/item?id=1"})
    assert answer.endswith("your source is added to it (3 sources)")
    assert mcp_server.call(root, "hive_note", {"text": again, "corroborate": "true",
                                               "evidence": "https://blog.vllm.ai/v0.12"}).endswith("with this source")

    node = load(root, first.address)
    assert node is not None and notebook.sources(node) == [
        "https://github.com/vllm-project/vllm/releases/tag/v0.12.0", "https://blog.vllm.ai/v0.12",
        "https://news.ycombinator.com/item?id=1",
    ]
    assert len([n for n in iter_nodes(root) if "speculative decoding for qwen" in n.content.lower()]) == 1
    assert "(3 sources)" in brief.about_text(root, "engines")
    assert "also: https://blog.vllm.ai/v0.12 (agent" not in brief.read_text(root, first.address)  # by the CLI: a person
    assert "also: https://blog.vllm.ai/v0.12 (t " in brief.read_text(root, first.address)
    assert _states(root, plan.address) == {first.address: deps.FRESH}  # what it says did not change


def test_files_are_open_knowledge_format(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On disk a hive is an OKF v0.3 bundle: OKF fields, Hive's own as x-hive-, another producer's kept."""
    from hive.core.frontmatter import parse_node
    from hive.model import notebook
    from hive.views.map import map_health

    def on_disk(address: str) -> dict:
        return parse_node(node_path(root, address).read_text())[0]

    fact = notebook.note(root, "Flow temperature must stay under 50C.", ["heating"], evidence="installer manual")
    notebook.corroborate(root, fact.address, "https://example.com/heat-pumps")
    monkeypatch.setenv("HIVE_TRIGGER", "claude-code/2.1")
    plan = notebook.note(root, "Plan: size the radiators for 45C.", ["heating"], depends_on=[fact.address])
    monkeypatch.delenv("HIVE_TRIGGER")
    task, _ = notebook.todo(root, "Get three quotes", ["heating"])
    notebook.done(root, task.address, "GreenHeat, £6,400")
    link, _ = notebook.save_link(root, "https://example.com/guide", ["heating"])
    actions.edit(root, fact.address, append="Above that, the pump's efficiency drops.")
    deps.confirm(root, plan.address, evidence="checked the manual")
    better = notebook.note(root, "Radiators sized for 45C.", ["heating"], replaces=[plan.address])

    okf_fields = {"type", "title", "description", "resource", "tags", "generated", "verified", "sources",
                  "status", "superseded_by", "stale_after"}
    for path in root.rglob("*.md"):
        if ".git" in path.parts or path.name == "index.md":
            continue
        meta = parse_node(path.read_text())[0]
        assert meta["type"], path
        assert {key for key in meta if not key.startswith("x-hive-")} <= okf_fields, path

    said = on_disk(fact.address)
    assert said["type"] == "Note" and said["tags"] == ["heating"]
    assert said["generated"]["by"] == "human:t" and said["generated"]["at"].endswith("Z")
    assert said["sources"][0] == {"resource": "installer manual"}
    assert said["sources"][1]["resource"] == "https://example.com/heat-pumps"
    assert said["sources"][1]["x-hive-added-by"] == "human:t"

    planned = on_disk(plan.address)
    assert planned["generated"]["by"] == "claude-code/2.1"  # an agent: <producer>/<version>
    relied = planned["sources"][0]
    assert relied["resource"] == f"/{fact.address}.md" and set(relied["x-hive-relies"]) == {"seen", "reviewed", "by", "evidence"}
    assert planned["status"] == "deprecated" and planned["superseded_by"] == f"/{better.address}.md"
    assert [event["by"] for event in planned["verified"]] == ["human:t"]

    done = on_disk(task.address)
    assert done["type"] == "To-do" and done["tags"] == ["heating", "@done"]
    assert done["x-hive-closed"]["by"] == "human:t" and "x-hive-result" not in done  # the result is in its text
    assert load(root, task.address).metadata["result"] == "GreenHeat, £6,400"  # type: ignore[union-attr]
    assert "x-hive-links" not in said and "x-hive-under" not in said  # its subject: its tags say it
    saved = on_disk(link.address)
    assert saved["type"] == "Link" and saved["resource"] == "https://example.com/guide"
    assert on_disk("_subjects/heating")["type"] == "Subject"

    index = (root / "index.md").read_text()
    assert parse_node(index)[0]["okf_version"] == "0.3" and "okf_version: '0.3'" in index
    assert "- [heating](/_subjects/heating.md)" in index

    # Another producer's concept: read as a note, its type and fields kept when Hive rewrites it;
    # its superseded_by, relative to its folder, names the item it gave way to
    (root / "heating" / "acme.md").write_text(
        "---\ntype: Decision\ntitle: Old pump choice\nowner: ops\nx-acme-score: 3\n"
        "sources:\n- resource: https://acme.example/memo\n  usage_count: 4\n---\nWe chose the old pump.\n"
    )
    (root / "heating" / "older.md").write_text(
        "---\ntype: Note\ntitle: Older\nstatus: deprecated\n"
        f"superseded_by: {Path(better.address).name}.md\n---\nOlder text.\n"
    )
    # Not concepts: no type, or no frontmatter at all; index.md and log.md never are
    (root / "heating" / "scratch.md").write_text("---\ntitle: scratch\n---\nNot an item.\n")
    (root / "README.md").write_text("# Read me\n")
    (root / "log.md").write_text("# Log\n")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "by hand"], cwd=root, check=True)

    found = {node.address: node for node in iter_nodes(root)}
    assert "heating/acme" in found and found["heating/acme"].kind == "note"
    assert "heating/scratch" not in found and "README" not in found and "log" not in found
    assert found["heating/older"].metadata["superseded_by"] == better.address
    assert "Older" not in notebook.about_text(root, "heating")
    assert set(map_health(root).not_items) == {"heating/scratch.md", "README.md"}

    actions.edit(root, "heating/acme", append="It was cheaper.")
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
    monkeypatch.setenv("HIVE_TRIGGER", "you")  # the person's shell, inherited by the agent it started
    assert mcp_server.caller() == "agent"
    monkeypatch.setenv("HIVE_TRIGGER", "process:scout")  # named on purpose
    assert mcp_server.caller() == "process:scout"
    assert okf.actor("you") == "human:you" and okf.actor("agent") == "agent/unknown"
    assert okf.shown("human:you") == "you" and okf.shown("agent/unknown") == "agent"
    assert okf.is_human("human:you") and not okf.is_human("claude-code/2.1.3")


def test_a_kind_works_wherever_a_subject_does(root: Path, cli) -> None:  # noqa: ANN001
    """`@todo`, `@link`...: every item of that kind, whatever its subject, in about, map and changes."""
    from hive.model import notebook
    from hive.tracking import changes
    from hive.views import brief

    notebook.todo(root, "Get three quotes", ["heating"])
    flights, _ = notebook.todo(root, "Book flights", ["trip"])
    notebook.done(root, flights.address, "BA, 12 Dec")
    notebook.save_link(root, "https://example.com/guide", ["trip"])
    notebook.note(root, "Heat pumps need 45C flow.", ["heating"])

    text = brief.about_text(root, "@todo")
    assert text.startswith("# @todo") and "[ ] Get three quotes @heating" in text and "[x] Book flights" in text
    assert "Heat pumps" not in text and "example.com" not in text
    assert brief.about_text(root, "@subject") == brief.about_text(root)  # the subjects
    assert brief.about_text(root, "@project") == "No project items."
    assert brief.about_text(root, "@nope") == "Nothing is labelled @nope."

    code, out, _ = cli("list", "@todo")
    assert code == 0 and "Get three quotes" in out and "@heating" in out and "Heat pumps" not in out
    code, out, _ = cli("list", "@link", "--flat")
    assert code == 0 and "example.com/guide" in out and "Get three quotes" not in out
    code, out, _ = cli("list", "@link", "--since", "7d")
    assert code == 0 and "Changed in @link" in out and "example.com/guide" in out and "quotes" not in out
    assert [c.kind for c in changes.changes(root, "7d", "@todo").found] == ["added", "added"]


def test_labels_and_pins_are_tags_starting_with_at(root: Path, cli, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    """`@pinned`, `@done` and a person's own `@urgent` are tags; a pin past the limit is refused, for anyone."""
    from hive.core.frontmatter import parse_node
    from hive.mcp import server as mcp_server
    from hive.model import notebook
    from hive.views import brief
    from hive.views.map import PINNED_MAX

    quotes, _ = notebook.todo(root, "Get three quotes", ["heating", "@urgent"])
    assert (quotes.tags, quotes.labels) == ({"heating"}, {"urgent"})
    assert parse_node(node_path(root, quotes.address).read_text())[0]["tags"] == ["heating", "@urgent"]
    with pytest.raises(HiveError, match="what an item is"):
        notebook.note(root, "x", ["@todo"])
    with pytest.raises(HiveError, match="hive done"):
        notebook.note(root, "x", ["@done"])
    with pytest.raises(HiveError, match="not a place"):
        notebook.move(root, quotes.address, ["@urgent"])

    pins = [notebook.note(root, f"Rule {i}: never deploy on a Friday number {i}.", ["ops"], pin=i == 0) for i in range(6)]
    for node in pins[1:PINNED_MAX]:
        actions.tag(root, node.address, ["@pinned"])
    with pytest.raises(HiveError, match="5 items are pinned"):
        actions.edit(root, pins[-1].address, pin=True)
    answer = mcp_server.call(root, "hive_tag", {"item": pins[-1].address, "tags": "@pinned"})
    assert answer.startswith("error: 5 items are pinned") and "unpin one first" in answer
    assert "@pinned" not in mcp_server.call(root, "hive_tag", {"item": pins[0].address, "remove": "@pinned"})
    assert mcp_server.call(root, "hive_tag", {"item": pins[-1].address, "tags": "@pinned"}).endswith("@pinned")

    # an agent tags an item it did not write, and takes a tag off (a label written before tags were one too)
    said = mcp_server.call(root, "hive_tag", {"item": quotes.address, "tags": "@waiting, blocked"})
    assert "@blocked" in said and "@waiting" in said and "@urgent" in said
    said = mcp_server.call(root, "hive_tag", {"item": quotes.address, "remove": "@urgent,@blocked"})
    assert "@waiting" in said and "@urgent" not in said and "@blocked" not in said
    assert not load(root, quotes.address).labels and "waiting" in load(root, quotes.address).tags  # type: ignore[union-attr]
    assert "hive done" in mcp_server.call(root, "hive_tag", {"item": quotes.address, "tags": "@done"})
    assert "given when it is added" in mcp_server.call(root, "hive_tag", {"item": quotes.address, "tags": "@todo"})
    assert "5 items are pinned" in mcp_server.call(root, "hive_tag", {"item": quotes.address, "tags": "@pinned"})
    assert not load(root, quotes.address).pinned  # type: ignore[union-attr]
    code, _, err = cli("add", "One more rule.", "@ops", "@pinned")
    assert code == 2 and "unpin one first" in err

    # the @ filters pick labels too
    notebook.done(root, quotes.address, "GreenHeat")
    assert "Get three quotes" in brief.about_text(root, "@waiting") and "Get three quotes" in brief.about_text(root, "@done")
    assert brief.about_text(root, "@pinned").count("Rule ") == PINNED_MAX
    code, out, _ = cli("list", "@waiting")
    assert code == 0 and out.startswith("@waiting") and "@heating 1\n  ✓ Get three quotes [" in out

    # typed by hand: `- @pinned` unquoted, which YAML refuses, reads all the same
    path = node_path(root, quotes.address)
    path.write_text(path.read_text().replace("- waiting", "- @later"))
    assert load(root, quotes.address).labels == {"later"}  # type: ignore[union-attr]


def test_evidence_and_supersedes_links_are_written_as_okf(root: Path, cli) -> None:  # noqa: ANN001
    from hive.core.store import replacements
    from hive.model import notebook

    dates = notebook.note(root, "Out 3 April, back 17 April.", ["trip"], name="dates")
    old = notebook.note(root, "Plan: fly to Osaka.", ["trip"], name="old-plan")
    new = notebook.note(root, "Plan: take the train to Osaka.", ["trip"], name="new-plan")
    code, out, _ = cli("link", "new-plan", "old-plan", "--type", "supersedes")
    assert code == 0 and "replaces" in out
    assert replacements(iter_nodes(root)) == {old.address: new.address}
    code, out, _ = cli("link", "new-plan", "dates", "--type", "evidence")
    assert code == 0 and "source added" in out
    assert load(root, new.address).metadata["evidence"] == f"/{dates.address}.md"  # type: ignore[union-attr]
    assert all(link.rel not in ("supersedes", "evidence") for node in iter_nodes(root) for link in node.links)



def test_search_folds_plurals_and_a_title_follows_its_text(root: Path) -> None:
    from hive.core.store import search
    from hive.model import notebook

    notebook.note(root, "Ferries leave at 8:00 and 14:00 on Saturdays.", ["weekend"], name="ferries")
    assert [node.address for node, _ in search(root, "ferry")] == ["weekend/ferries"]
    actions.edit(root, "ferries", content="Ferries leave at 9:30 on Saturdays.")
    assert load(root, "weekend/ferries").title == "Ferries leave at 9:30 on Saturdays."  # type: ignore[union-attr]
    titled = notebook.note(root, "Out 3 April.", ["trip"], title="Dates and flights")
    actions.edit(root, titled.address, content="Out 4 April.")
    assert load(root, titled.address).title == "Dates and flights"  # type: ignore[union-attr]  # given: kept


def test_a_label_stands_for_every_item_with_it_in_change_commands(root: Path, cli) -> None:  # noqa: ANN001
    """`hive edit @models --under inference`, and link, tag, done, edit, drop: one commit, or none."""
    from hive.mcp import server as mcp_server
    from hive.model import notebook

    def commits() -> int:
        return int(subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=root, capture_output=True, text=True).stdout)

    hub = notebook.note(root, "Inference", ["ml"], name="inference")
    bench = notebook.note(root, "Benchmarks: tokens per second.", ["ml"], name="benchmarks")
    llama = notebook.note(root, "Llama 3 runs well on a 24 GB GPU.", ["ml", "@models"])
    qwen = notebook.note(root, "Qwen 2.5 is strong at code.", ["ml", "@models"])
    before = commits()
    code, out, _ = cli("edit", "@models", "--under", "inference")
    assert code == 0 and "2 items with @models moved, in one commit" in out and commits() == before + 1
    assert all(notebook.parents_of(load(root, n.address)) == [hub.address] for n in (llama, qwen))  # type: ignore[arg-type]

    code, out, _ = cli("link", "@models", "benchmarks", "--type", "related")
    assert code == 0 and commits() == before + 2
    assert all(load(root, n.address).link_to(bench.address, "related") for n in (llama, qwen))  # type: ignore[union-attr]
    assert "already linked: nothing changed" in cli("link", "@models", "benchmarks")[1]
    assert "one at a time" in cli("link", "@models", "benchmarks", "--type", "supersedes")[2]

    code, out, _ = cli("tag", "@models", "@to-try")
    assert code == 0 and all("to-try" in load(root, n.address).tags for n in (llama, qwen))  # type: ignore[union-attr]
    assert "rarely right" in cli("edit", "@models", "--title", "x")[2]
    assert cli("edit", "@models", "--evidence", "meetup notes")[0] == 0
    assert load(root, llama.address).metadata["evidence"] == "meetup notes"  # type: ignore[union-attr]

    notebook.todo(root, "Try Llama locally", ["ml", "@this-week"])
    notebook.todo(root, "Try Qwen locally", ["ml", "@this-week"])
    assert cli("done", "@this-week", "Both run")[0] == 0
    assert not notebook.todos(root, "ml")
    assert "is left to close" in cli("done", "@this-week", "again")[2]

    # one that cannot go (something links to it) and nothing goes
    notebook.note(root, "Compare the two.", ["ml"], links=[f"{qwen.address}:related"])
    before = commits()
    code, _, err = cli("drop", "@models")
    assert code == 2 and commits() == before and load(root, llama.address) is not None
    assert mcp_server.call(root, "hive_tag", {"item": "@models", "tags": "@research"}).count(" now @") == 2
    assert "Nothing is labelled @nope. Nothing to move." in cli("edit", "@nope", "--under", "inference")[2]
    assert "Nothing is labelled @nope. Nothing to tag." in cli("tag", "@nope", "@x", "--remove", "@nope")[2]


def test_use_with_a_label_on_either_side(root: Path, cli) -> None:  # noqa: ANN001
    from hive.model import notebook
    from hive.tracking import deps

    plan = notebook.note(root, "Plan: pick one model for the demo.", ["ml"], name="demo-plan")
    gpu = notebook.note(root, "GPU: 24 GB.", ["ml"], name="gpu")
    models = [notebook.note(root, f"Model {n} fits.", ["ml", "@models"]) for n in ("one", "two")]
    code, out, _ = cli("link", "demo-plan", "@models", "--type", "depends-on")  # a plan relying on every one
    assert code == 0 and out.count("relies on") == 2
    assert {d.target for d in deps.check(root, load(root, plan.address))} == {m.address for m in models}  # type: ignore[arg-type]
    assert not any(created for *_, created in actions.use_all(root, "@models", "demo-plan"))
    code, out, _ = cli("link", "@models", "gpu", "--type", "depends-on")
    assert code == 0 and "2 items with @models linked" in out
    assert all(gpu.address in {d.target for d in deps.check(root, load(root, m.address))} for m in models)  # type: ignore[arg-type]
    assert "already linked: nothing changed" in cli("link", "@models", "gpu", "--type", "depends-on")[1]
    with pytest.raises(HiveError, match="one side at a time"):
        actions.use_all(root, "@models", "@models")
    assert "one side at a time" in cli("link", "@models", "@models", "--type", "depends-on")[2]


def test_help_shows_the_everyday_commands_and_two_old_ones_live_on_elsewhere(root: Path, cli) -> None:  # noqa: ANN001
    from hive.model import notebook

    code, out, _ = cli()
    assert code == 0 and "  add " in out and "  review " in out and "hive help" in out and "  note " not in out
    assert "batch" not in out and "View all commands: hive help" in out
    code, out, _ = cli("help")
    assert code == 0 and "  batch " in out and "  usage " in out and "@todo" in out
    assert "  changes " not in out and "  impact " not in out and "  about " not in out  # old names are gone

    fact = notebook.note(root, "Moving day: 14 March.", ["move"], name="moving-day")
    booking = notebook.note(root, "Movers on the 14th.", ["move"], name="booking", depends_on=[fact.address])
    notebook.note(root, "Day off on the 14th.", ["move"], name="dayoff", depends_on=[booking.address])
    code, out, _ = cli("read", "moving-day")
    assert code == 0 and "Movers on the 14th." in out and "and through them: Day off on the 14th." in out
    assert "Moving day" in cli("list", "@move", "--since", "7d")[1]
    assert cli("list", "--since", "7d")[0] == 0  # what `changes` was
    with pytest.raises(SystemExit):  # the old names are gone
        cli("impact", "moving-day")
