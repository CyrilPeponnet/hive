"""The commands as they are typed: what several words mean, batches over several lines, moves that keep a branch."""

import io
from pathlib import Path

import pytest

from hive.cli.main import batch_commands, main
from hive.core.store import HiveError, handles, init_hive, iter_nodes, load
from hive.mcp import server as mcp_server
from hive.model import notebook
from hive.views import brief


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


@pytest.fixture
def cli(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the CLI against the test hive: (exit code, stdout, stderr)."""
    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.setenv("HIVE_PLAIN", "0")

    def run(*argv: str, stdin: str = "") -> tuple[int, str, str]:
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        capsys.readouterr()
        code = main(list(argv))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run


def _id(root: Path, address: str) -> str:
    return handles(iter_nodes(root))[address]


def _relies_on(root: Path, address: str) -> set[str]:
    return {link.to for link in load(root, address).links if link.rel == "depends-on"}  # type: ignore[union-attr]


def _parents(root: Path, address: str) -> list[str]:
    return notebook.parents_of(load(root, address))  # type: ignore[arg-type]


# ── about: a subject whole ────────────────────────────────────────────────────


def test_a_long_subject_is_cut_short_unless_all_is_asked(cli, root: Path) -> None:
    for n in range(30):
        notebook.note(root, f"Finding number {n}.", ["big"], evidence="a run")
    cut = brief.about_text(root, "big")
    assert "Finding number 0." not in cut or "Finding number 29." not in cut
    assert "… 5 more; all=true lists them" in cut
    whole = brief.about_text(root, "big", whole=True)
    assert all(f"Finding number {n}." in whole for n in range(30)) and "more;" not in whole
    assert "Finding number 0." in mcp_server.call(root, "hive_list", {"tags": "@big", "all": "true"})
    code, out, _ = cli("list", "@big", "--all")
    assert code == 0 and "Finding number 0." in out and "Finding number 29." in out
    for n in range(30, 45):  # an outline cuts a long group to its newest, saying how many are left out
        notebook.note(root, f"Finding number {n}.", ["big"], evidence="a run")
    listed = brief.list_text(root, ["@big"])
    assert "Finding number 44." in listed and "Finding number 0." not in listed and "… 5 earlier; all=true" in listed
    assert "Finding number 0." in mcp_server.call(root, "hive_list", {"tags": "@big", "all": "true"})
    code, out, _ = cli("list", "@big", "--all")
    assert code == 0 and "Finding number 0." in out and "Finding number 44." in out


# ── batch: a command over several lines ───────────────────────────────────────


def test_a_batch_reads_a_quote_over_several_lines_and_a_trailing_backslash() -> None:
    text = (
        "# the trip\n"
        "add 'Kyoto: two nights.\n"
        "\n"
        "  Near the station.' @trip\n"
        "add 'Book the trains' \\\n"
        "  @todo @trip\n"
    )
    assert batch_commands(text) == [
        (2, ["add", "Kyoto: two nights.\n\n  Near the station.", "@trip"]),
        (5, ["add", "Book the trains", "@todo", "@trip"]),
    ]
    with pytest.raises(HiveError, match="line 3: a quote opened here is never closed"):
        batch_commands("add 'fine' @trip\n\nadd 'never closed @trip\n")


def test_a_batch_writes_a_note_of_several_paragraphs_and_names_the_line_that_fails(cli, root: Path) -> None:
    code, out, _ = cli("batch", "-m", "Kyoto", stdin="add 'Kyoto: two nights.\n\nNear the station.' @trip --name kyoto\n")
    assert code == 0 and "1 change in one commit" in out
    assert load(root, "trip/kyoto").content.strip() == "Kyoto: two nights.\n\nNear the station."  # type: ignore[union-attr]
    code, _, error = cli("batch", "-m", "Osaka", stdin="add 'Osaka.' @trip\n\ndone 'no such thing'\n")
    assert code == 2 and "line 3 (done): nothing matches" in error and "nothing was changed" in error
    assert not any("osaka" in n.address for n in iter_nodes(root))
    code, _, error = cli("batch", stdin="add 'Nara.' @trip\nadd --no-such-option x\n")
    assert code == 2 and "line 2: hive add cannot take these arguments" in error
    assert not any("nara" in n.address for n in iter_nodes(root))


# ── link and done: several ids, or an id and words ────────────────────────────


def test_several_ids_are_several_items_and_plain_words_one_phrase(cli, root: Path) -> None:
    rate = notebook.note(root, "Rate limits: 100 a minute.", ["limits"], evidence="design")
    burst = notebook.note(root, "Bursts of 20.", ["limits"], evidence="design")
    plan = notebook.note(root, "Plan: a token bucket in front of the API.", ["plans"], evidence="design")
    # `link` takes one target: an id, and an id in brackets, one link each (`use A B --for P` is gone)
    for target in (_id(root, rate.address), f"[{_id(root, burst.address)}]"):
        code, _, error = cli("link", plan.address, target, "--type", "depends-on")
        assert code == 0, error
    assert _relies_on(root, plan.address) == {rate.address, burst.address}
    runbook = notebook.note(root, "Runbook: when the API says 429.", ["ops"], evidence="design")
    code, _, error = cli("link", runbook.address, "token bucket", "--type", "depends-on")  # the words of one item
    assert code == 0, error
    assert _relies_on(root, runbook.address) == {plan.address}


def test_done_takes_the_words_after_an_id_as_its_result(cli, root: Path) -> None:
    task, _ = notebook.todo(root, "Build the middleware", ["limits"])
    code, out, _ = cli("done", _id(root, task.address), "shipped", "in", "PR", "214")
    assert code == 0 and "No --result" not in out
    done = load(root, task.address)
    assert done.metadata["status"] == notebook.DONE and done.metadata["result"] == "shipped in PR 214"  # type: ignore[union-attr]
    a, _ = notebook.todo(root, "Book Kyoto", ["trip"])
    b, _ = notebook.todo(root, "Book Osaka", ["trip"])
    code, _, _ = cli("done", _id(root, a.address), b.address)  # several ids: each is closed
    assert code == 0
    assert {load(root, x.address).metadata["status"] for x in (a, b)} == {notebook.DONE}  # type: ignore[union-attr]
    c, _ = notebook.todo(root, "Book Nara", ["trip"])
    assert cli("done", "book", "nara", "booked")[0] == 0  # words: one item, the last word its result
    assert load(root, c.address).metadata["status"] == notebook.DONE  # type: ignore[union-attr]
    assert load(root, c.address).metadata["result"] == "booked"  # type: ignore[union-attr]
    d, _ = notebook.todo(root, "Book Nikko", ["trip"])
    e, _ = notebook.todo(root, "Book Hakone", ["trip"])
    code, _, _ = cli("done", _id(root, d.address), e.address, "both booked")
    assert {load(root, x.address).metadata["result"] for x in (d, e)} == {"both booked"}  # type: ignore[union-attr]


# ── move: keep the parent, detach it, or move the branch ──────────────────────


def _branch(root: Path) -> tuple[str, str, str]:
    plan = notebook.note(root, "Trip plan.", ["trip"], name="plan", evidence="chat")
    day = notebook.note(root, "Day 1: Kyoto.", under=[plan.address], name="day1", evidence="chat")
    meal = notebook.note(root, "Breakfast at the hotel.", under=[day.address], name="breakfast", evidence="chat")
    return plan.address, day.address, meal.address


def test_moving_to_another_subject_keeps_the_parent_and_top_detaches(cli, root: Path) -> None:
    plan, day, _ = _branch(root)
    moved, _ = notebook.move(root, day, about=["kyoto"])
    assert moved.tags == {"kyoto"} and _parents(root, moved.address) == [plan]
    code, _, _ = cli("edit", _id(root, moved.address), "--top")
    assert code == 0 and _parents(root, moved.address) == [notebook.subject_address("kyoto")]
    with pytest.raises(HiveError, match="not both"):
        notebook.move(root, moved.address, under=[plan], top=True)


def test_a_branch_moves_whole_and_each_item_keeps_its_parent(cli, root: Path) -> None:
    plan, day, meal = _branch(root)
    # `move --branch` has no verb (`tag` moves the item alone): the notebook call it made
    notebook.move(root, plan, about=["japan"], branch=True)
    moved = {n.title: n for n in iter_nodes(root) if not notebook.is_subject(n)}
    assert {n.address for n in moved.values()} == {"japan/plan", "japan/day1", "japan/breakfast"}
    assert all(n.tags == {"japan"} for n in moved.values())
    assert _parents(root, "japan/day1") == ["japan/plan"] and _parents(root, "japan/breakfast") == ["japan/day1"]
    assert notebook.subjects(root).keys() == {"japan"}
    with pytest.raises(HiveError, match="sits under it"):
        notebook.move(root, "japan/plan", under=["japan/breakfast"], branch=True)
    assert load(root, plan) is None and load(root, day) is None and load(root, meal) is None


# ── an option written about, not swallowed ────────────────────────────────────


def test_an_option_in_code_is_written_about_and_one_in_prose_was_swallowed(root: Path) -> None:
    node = notebook.note(root, "Give the subject with `--about`; a fence too:\n```\nhive note x --under y\n```", ["cli"])
    assert "`--about`" in load(root, node.address).content  # type: ignore[union-attr]
    with pytest.raises(HiveError, match="swallowed"):
        notebook.note(root, "Rate limits --about limits", ["cli"])


# ── what relies on what, recorded in a batch ──────────────────────────────────


def _log(root: Path) -> list[str]:
    import subprocess

    return subprocess.run(["git", "log", "--format=%s %h"], cwd=root, capture_output=True, text=True).stdout.splitlines()


def test_a_dependency_recorded_in_a_batch_is_pinned_to_the_batch_commit(cli, root: Path) -> None:
    from hive.core.store import batch
    from hive.model import actions
    from hive.tracking import deps

    with batch(root, "plan") as done:
        fact = notebook.note(root, "Bursts of 20.", ["limits"], name="burst", evidence="design")
        plan = notebook.note(root, "Plan: a token bucket.", ["plans"], name="bucket", evidence="design")
        deps.depend(root, plan.address, fact.address)
        assert {d.target: d.state for d in deps.check(root, load(root, plan.address))} == {fact.address: deps.FRESH}
        actions.edit(root, fact.address, content="Bursts of 20, refilled every second.")  # still in the batch
        moved, _ = notebook.move(root, fact.address, about=["rates"])
    pin, made = _log(root)[:2]
    assert done.pinned == 1 and pin.startswith("pin: ") and made.startswith("batch: plan")
    link = next(x for x in load(root, plan.address).links if x.rel == "depends-on")  # type: ignore[union-attr]
    assert (link.to, link.seen_path) == (moved.address, "") and link.seen.startswith(made.split()[-1])
    assert {d.target: d.state for d in deps.check(root, load(root, plan.address))} == {moved.address: deps.FRESH}
    actions.edit(root, moved.address, content="Bursts of 40.")
    stale = deps.check(root, load(root, plan.address))[0]
    assert stale.state == deps.STALE and "-Bursts of 20, refilled every second." in stale.diff


def test_a_text_link_and_a_command_in_a_batch_rely_on_items_the_batch_writes(cli, root: Path) -> None:
    from hive.tracking import deps

    code, out, error = cli("batch", "-m", "plan", stdin=(
        "add 'Bursts of 20.' @limits --name burst\n"
        "add 'Plan: see [the burst](../limits/burst.md \"depends-on\").' @plans --name bucket\n"
        "add 'Build the bucket' @todo @plans\n"
        "link 'build the bucket' plans/bucket --type depends-on\n"
        "link 'build the bucket' limits/burst --type depends-on\n"
    ))
    assert code == 0, error
    assert "and one more pinning the 3 dependencies it recorded to that commit" in out
    states = [d.state for address in ("plans/bucket", "plans/build-the-bucket") for d in deps.check(root, load(root, address))]
    assert states == [deps.FRESH] * 3


def test_a_dependency_left_marked_reads_as_not_reviewed_and_confirming_pins_it(root: Path) -> None:
    from hive.core.store import PENDING, save
    from hive.tracking import deps

    fact = notebook.note(root, "Bursts of 20.", ["limits"], evidence="design").address
    plan = notebook.note(root, "Plan: a token bucket.", ["plans"], evidence="design").address
    deps.depend(root, plan, fact)
    node = load(root, plan)
    next(x for x in node.links if x.rel == "depends-on").seen = PENDING  # type: ignore[union-attr]  # as if the pin step failed
    save(root, node, "save")  # type: ignore[arg-type]
    assert deps.check(root, load(root, plan))[0].state == deps.UNPINNED  # type: ignore[arg-type]
    assert deps.confirm(root, plan, trigger="you", evidence="looked") == [fact]
    assert deps.check(root, load(root, plan))[0].state == deps.FRESH  # type: ignore[arg-type]


# ── who writes, and with what code ────────────────────────────────────────────


def test_an_agent_using_the_cli_is_recorded_as_itself(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import okf

    assert okf.environment_agent({"AI_AGENT": "claude-code_2-1-332_agent"}) == "claude-code/2.1.332"
    assert okf.environment_agent({"CLAUDECODE": "1"}) == "claude-code/unknown"
    assert okf.environment_agent({}) == ""
    monkeypatch.setenv("AI_AGENT", "claude-code_2-1-332_agent")
    by_agent = notebook.note(root, "Bursts of 20.", ["limits"], evidence="design")
    assert by_agent.metadata["by"] == "claude-code/2.1.332"
    by_person = notebook.note(root, "Refill every second.", ["limits"], evidence="design", trigger="operator")
    assert okf.is_human(str(by_person.metadata["by"]))  # a person in that shell says so
    monkeypatch.setenv("HIVE_TRIGGER", "pi/0.9")
    assert notebook.note(root, "Keys per tenant.", ["limits"], evidence="design").metadata["by"] == "pi/0.9"


def test_a_server_running_older_code_says_so_in_every_answer(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "older code" not in mcp_server.call(root, "hive_list", {})
    monkeypatch.setattr(mcp_server, "STARTED", "the code of last week")
    assert "older code than the Hive now installed" in mcp_server.call(root, "hive_list", {})
    assert "older code" in mcp_server.call(root, "hive_read", {"item": "no such thing"})  # errors too


# ── restating on purpose, naming to-dos, a batch for agents ───────────────────

FINDING = "Starlette, uvicorn and sse-starlette come with the mcp extra; FastAPI is not installed."
DECISION = "Decided: Starlette for the server, since Starlette, uvicorn and sse-starlette come with the mcp extra."


def test_a_note_restating_what_it_relies_on_sits_under_or_links_is_not_a_repeat(root: Path) -> None:
    finding = notebook.note(root, FINDING, ["web"], name="starlette", evidence="pyproject")
    with pytest.raises(notebook.AlreadySaidError):
        notebook.note(root, DECISION, ["web"], evidence="review")  # names nothing: a repeat
    ways = [  # each names the finding another way; each is dropped before the next, which would repeat it
        lambda: notebook.note(root, DECISION, ["web"], evidence="review", depends_on=[finding.address]),
        lambda: notebook.note(root, DECISION, under=[finding.address], evidence="review"),
        lambda: notebook.note(root, DECISION + f" See [[{_id(root, finding.address)}|the finding]].", ["web"], evidence="review"),
        lambda: notebook.note(root, DECISION + " See [the finding](starlette.md).", ["web"], evidence="review"),
    ]
    for write in ways:
        notebook.drop(root, write().address, force=True)
    with pytest.raises(notebook.AlreadySaidError):  # and a note naming something else is still a repeat
        other = notebook.note(root, "Unrelated: rate limits.", ["web"], name="limits", evidence="design")
        notebook.note(root, DECISION, ["web"], evidence="review", depends_on=[other.address])


def test_a_todo_can_be_named_and_rely_on_what_it_rests_on(cli, root: Path) -> None:
    from hive.tracking import deps

    decision = notebook.note(root, "Decided: Starlette for the server.", ["web"], name="starlette", evidence="review")
    code, _, error = cli("add", "Build hive serve", "@todo", "@web", "--name", "serve", "--link", f"{decision.address}:depends-on")
    assert code == 0, error
    assert {d.target: d.state for d in deps.check(root, load(root, "web/serve"))} == {decision.address: deps.FRESH}
    assert "already exists" in cli("add", "Build it again", "@todo", "@web", "--name", "serve")[2]
    answer = mcp_server.call(root, "hive_todo", {"text": "Make the graph live", "tags": "@web", "relies_on": decision.address})
    made = next(n for n in iter_nodes(root) if n.title == "Make the graph live")
    assert answer.startswith("added") and _relies_on(root, made.address) == {decision.address}


def test_an_agent_writes_a_plan_in_one_call(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from hive.tracking import deps

    plan = (
        "add 'Every write is a git commit.' @web --name commits --evidence 'usage.py'\n"
        "add 'Decided: the live feed is the commits.\n\nNo second log.' --under web/commits --name feed "
        "--link web/commits:depends-on\n"
        "add 'Build hive serve' @todo --under web/feed --name serve --link web/feed:depends-on\n"
    )
    capsys.readouterr()
    answer = mcp_server.call(root, "hive_batch", {"commands": plan, "message": "plan the web"})
    assert capsys.readouterr().out == ""  # stdout is the protocol: the commands' own output stays out of it
    assert answer.startswith("5 changes in one commit, and one more pinning its 2 dependencies to it")
    assert "web/serve: Build hive serve" in answer and "(agent)" not in answer
    assert load(root, "web/serve").metadata["by"] == "agent/unknown"  # type: ignore[union-attr]  # the caller, not the person
    assert {d.target: d.state for d in deps.check(root, load(root, "web/serve"))} == {"web/feed": deps.FRESH}
    failed = mcp_server.call(root, "hive_batch", {"commands": "add 'Fine.' @web\ndone 'no such thing'\n"})
    assert failed.startswith("error: line 2 (done): nothing matches") and "nothing was changed" in failed
    bad = mcp_server.call(root, "hive_batch", {"commands": "add 'x' --no-such-option\n"})
    assert "line 1: hive add cannot take these arguments (unrecognized arguments: --no-such-option)" in bad


def test_an_item_under_another_lands_in_its_parent_s_folder(root: Path) -> None:
    parent = notebook.note(root, "Register D44: compare quoted values on change.", ["memory", "context"], evidence="review")
    assert parent.address.startswith("memory/")  # its first subject, though `context` sorts first
    child = notebook.note(root, "The audit of the marks.", under=[parent.address], evidence="status")
    assert child.address.startswith("memory/") and child.tags == {"memory", "context"}


def test_an_edit_in_a_batch_says_it_changed_the_item(cli, root: Path) -> None:
    from hive.core.store import batch
    from hive.model import actions
    from hive.tracking import deps

    fact = notebook.note(root, "Bursts of 20.", ["limits"], name="burst", evidence="design")
    plan = notebook.note(root, "Plan: a token bucket.", ["plans"], evidence="design", depends_on=[fact.address])
    with batch(root, "tidy"):
        said = actions.edit(root, fact.address, content="Bursts of 40.")
        assert said.startswith(f"updated {fact.address}") and plan.address in said  # and what now needs review
        assert actions.edit(root, fact.address, content="Bursts of 40.").endswith("nothing changed")
    assert deps.check(root, load(root, plan.address))[0].state == deps.STALE  # type: ignore[arg-type]


def test_a_new_title_is_what_lists_show(root: Path) -> None:
    from hive.model import actions
    from hive.views import brief

    plan = notebook.note(root, "Order: serve, then the live map.", ["web"], title="Plan: review first", evidence="review")
    actions.edit(root, plan.address, title="Plan: one page, actions first")
    assert load(root, plan.address).description == "Plan: one page, actions first"  # type: ignore[union-attr]
    assert "Plan: one page, actions first" in brief.about_text(root, "web")
    long = "Plan: Hive on the web, one local server with a live graph and a review-first editor, as decided"
    cut = notebook.note(root, "Order: serve first.", ["web"], title=long, evidence="review")  # its title is cut at 80
    actions.edit(root, cut.address, title="Plan: one local server and one page")
    assert load(root, cut.address).description == "Plan: one local server and one page"  # type: ignore[union-attr]
    own = notebook.note(root, "Details.", ["web"], title="A title", description="A summary of its own", evidence="x")
    actions.edit(root, own.address, title="Another title")
    assert load(root, own.address).description == "A summary of its own"  # type: ignore[union-attr]
