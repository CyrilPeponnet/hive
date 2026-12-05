"""The verbs: add, tag, done, edit @tag, list, review — an item and its tags, and the few rules Hive keeps."""

import io
from pathlib import Path

import pytest

from hive.cli.main import main
from hive.core.store import HiveError, handles, init_hive, iter_nodes, load
from hive.mcp import server as mcp_server
from hive.model import notebook
from hive.tracking import deps
from hive.views import brief


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "hive"
    init_hive(path)
    return path


@pytest.fixture
def cli(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the CLI against the test hive: (exit code, stdout, stderr). Not a terminal: what an agent's shell sees."""
    monkeypatch.setenv("HIVE_HOME", str(root))

    def run(*argv: str, stdin: str = "") -> tuple[int, str, str]:
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        capsys.readouterr()
        code = main(list(argv))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run


def _ref(root: Path, address: str) -> str:
    return handles(iter_nodes(root))[address]


def _idea(cli) -> None:  # noqa: ANN001
    """An idea broken into parts: two features with leads under them, competitors and a reference."""
    assert cli("edit", "@meetings", "Decisions from meetings, linked to the tickets they affect")[0] == 0
    cli("add", "Extraction: find decisions in a transcript", "@meetings", "@feature", "--name", "extraction")
    cli("add", "Jira linking: decision and ticket, both ways", "@meetings", "@feature", "--name", "jira")
    cli("add", "Can a model detect decisions reliably?", "@todo", "--under", "meetings/extraction")
    cli("add", "Decisions or action items? Ask five people", "@todo", "--under", "meetings/extraction")
    cli("add", "Work from audio directly?", "@todo", "--under", "meetings/extraction")
    cli("add", "Does the Jira API allow back-links?", "@todo", "--under", "meetings/jira")
    cli("add", "https://otter.example", "Otter: transcripts and summaries; no decisions", "@meetings", "@competitor")
    cli("add", "https://granola.example", "@meetings", "@competitor")
    cli("add", "https://arxiv.example/abs/1", "Decision detection: 0.8 F1 on meetings", "@meetings", "@reference")


# ── add ───────────────────────────────────────────────────────────────────────


def test_what_an_item_is_follows_from_its_tags_and_its_url(cli, root: Path) -> None:
    code, out, _ = cli("add", "Token bucket: bursts of 20", "@limits", "--evidence", "load test")
    assert code == 0 and out.startswith("✓ Added [") and "@limits" in out
    note = next(n for n in iter_nodes(root) if n.title.startswith("Token bucket"))
    assert notebook.section(note) == "notes" and note.address == "limits/token-bucket-bursts-of-20"

    cli("add", "Get three quotes", "@todo", "@heating")
    todo = next(n for n in iter_nodes(root) if n.title == "Get three quotes")
    assert notebook.is_todo(todo) and todo.tags == {"heating"} and "todo" not in todo.labels

    cli("add", "https://quiet.example", "Quiet below 40 dB; no app", "@heating", "@competitor")
    read = next(n for n in iter_nodes(root) if n.metadata.get("url") == "https://quiet.example")
    assert read.title == "quiet.example" and read.description == "Quiet below 40 dB; no app"  # named by its address
    assert read.tags == {"heating", "competitor"}
    assert read.address.startswith("heating/")  # the first tag names its folder
    cli("add", "https://grant.example", "why: the grant rules changed", "@heating", "@unread")
    later = next(n for n in iter_nodes(root) if n.metadata.get("url") == "https://grant.example")
    cli("add", "https://bare.example", "@heating")
    bare = next(n for n in iter_nodes(root) if n.metadata.get("url") == "https://bare.example")
    assert [n.address for n in notebook.unread_links(root)] == sorted([later.address, bare.address])

    cli("add", "Never deploy on a Friday.", "@ops", "@pinned")
    assert next(n for n in iter_nodes(root) if n.title.startswith("Never deploy")).pinned


def test_add_refuses_what_another_verb_does(cli) -> None:  # noqa: ANN001
    assert "hive done" in cli("add", "Shipped", "@done")[2]
    assert "hive project init" in cli("add", "Mine", "@project")[2]
    assert "give the URL" in cli("add", "A link", "@link")[2]
    assert "@unread is for a link" in cli("add", "Read this", "@unread")[2]
    assert "one URL per item" in cli("add", "https://a.example", "https://b.example")[2]


def test_an_item_under_another_takes_its_first_tag_only(cli, root: Path) -> None:
    _idea(cli)
    lead = next(n for n in iter_nodes(root) if n.title.startswith("Can a model"))
    assert lead.tags == {"meetings"} and lead.address.startswith("meetings/")  # not a @feature itself
    assert notebook.parents_of(lead) == ["meetings/extraction"]


def test_an_item_with_no_tag_lands_in_the_inbox_and_leaves_it_once_tagged(cli, root: Path) -> None:
    code, _, err = cli("add", "idea: decisions from meetings")
    idea = next(n for n in iter_nodes(root) if n.title.startswith("idea:"))
    assert code == 0 and idea.tags == {"inbox"} and "@inbox" in err
    code, out, _ = cli("tag", _ref(root, idea.address), "@meetings")
    moved = next(n for n in iter_nodes(root) if n.title.startswith("idea:"))
    assert code == 0 and moved.tags == {"meetings"} and moved.address.startswith("meetings/") and "now at" in out
    assert load(root, "_subjects/inbox") is None  # nothing left in it


# ── tag ───────────────────────────────────────────────────────────────────────


def test_tags_are_given_and_taken_off_and_the_reserved_ones_say_which_verb(cli, root: Path) -> None:
    cli("add", "Quotes: GreenHeat 13,900", "@heating", "--name", "quotes")
    code, out, _ = cli("tag", "heating/quotes", "@money", "@pinned")
    node = load(root, "heating/quotes")
    assert code == 0 and node.tags == {"heating", "money"} and node.pinned and "pinned" in out
    cli("tag", "heating/quotes", "--remove", "@money", "--remove", "@pinned")
    node = load(root, "heating/quotes")
    assert node.tags == {"heating"} and not node.pinned and load(root, "_subjects/money") is None
    assert "given when it is added" in cli("tag", "heating/quotes", "@todo")[2]
    assert "hive done" in cli("tag", "heating/quotes", "@dead-end")[2]
    assert "when it is read" in cli("tag", "heating/quotes", "@unread")[2]
    assert "no tag left" in cli("tag", "heating/quotes", "--remove", "@heating")[2]
    # every item with a tag, in one commit
    cli("add", "Survey booked", "@heating", "--name", "survey")
    code, out, _ = cli("tag", "@heating", "@this-week")
    assert code == 0 and all("this-week" in load(root, a).tags for a in ("heating/quotes", "heating/survey"))


def test_a_label_written_before_tags_were_one_is_still_a_tag(root: Path) -> None:
    node = notebook.note(root, "Waiting on the builder.", ["house", "@waiting"])
    assert node.labels == {"waiting"} and notebook.has_tag(node, "waiting")
    assert "Waiting on the builder." in brief.list_text(root, ["@waiting"])
    after = notebook.retag(root, node.address, remove=["@waiting"])
    assert not after.labels


# ── done ──────────────────────────────────────────────────────────────────────


def test_done_closes_a_to_do_before_a_link_with_the_same_words(cli, root: Path) -> None:
    cli("add", "Check decision detection", "@todo", "@meetings")
    cli("add", "https://detection.example", "@meetings")  # unread, its address has the words too
    code, out, _ = cli("done", "decision detection", "0.8 F1 in two papers")
    lead = next(n for n in iter_nodes(root) if n.title == "Check decision detection")
    assert code == 0 and lead.metadata["result"] == "0.8 F1 in two papers"  # the last argument is the result


def test_a_dead_end_is_closed_with_its_reason(cli, root: Path) -> None:
    cli("add", "Work from audio directly?", "@todo", "@meetings")
    assert "needs its reason" in cli("done", "audio directly", "--dead-end")[2]
    code, out, _ = cli("done", "audio directly", "every tool exports text", "--dead-end")
    node = next(n for n in iter_nodes(root) if n.title.startswith("Work from audio"))
    assert code == 0 and out.startswith("✓ Dead end:") and notebook.is_dead_end(node)
    assert "[✗] Work from audio directly? → every tool exports text" in brief.list_text(root, ["@meetings"])
    assert "Work from audio" in brief.list_text(root, ["@dead-end"])
    assert "Work from audio" not in brief.list_text(root, ["@done"])


# ── edit ──────────────────────────────────────────────────────────────────────


def test_a_topic_starts_from_what_it_is(cli, root: Path) -> None:
    code, out, _ = cli("edit", "@meetings", "Decisions from meetings")
    assert code == 0 and "@meetings described" in out
    empty = brief.list_text(root, ["@meetings"])
    assert empty.startswith("# @meetings") and "Decisions from meetings" in empty and "Nothing carries it yet" in empty
    assert "Decisions from meetings" in cli("edit", "@meetings")[1]  # not a terminal: it prints it
    assert "acts on" in cli("edit", "@todo", "x")[2]


def test_edit_takes_the_new_text_after_an_id_and_moves_with_under(cli, root: Path) -> None:
    cli("add", "First version.", "@x", "--name", "one")
    cli("add", "Parent.", "@x", "--name", "parent")
    ref = _ref(root, "x/one")
    assert cli("edit", ref, "Second", "version.")[0] == 0
    assert load(root, "x/one").content.strip() == "Second version."
    code, out, _ = cli("edit", ref, "--under", "x/parent")
    assert code == 0 and notebook.parents_of(load(root, "x/one")) == ["x/parent"]
    cli("edit", ref, "--top")
    assert notebook.parents_of(load(root, "x/one")) == ["_subjects/x"]


# ── list ──────────────────────────────────────────────────────────────────────


def test_a_topic_lists_as_an_outline_grouped_by_its_items_own_tags(cli, root: Path) -> None:
    _idea(cli)
    cli("done", "audio directly", "every tool exports text", "--dead-end")
    cli("done", "detect decisions", "yes, 0.8 F1")
    cli("link", "otter", "meetings/extraction", "--type", "covers")
    text = brief.list_text(root, ["@meetings"])
    lines = text.splitlines()
    assert lines[0] == "# @meetings" and "Decisions from meetings" in text and "Open: 2 to do · 1 unread" in text
    groups = [line for line in lines if line.startswith("@")]
    assert groups[0] == "@feature (2)" and sorted(groups[1:]) == ["@competitor (2)", "@reference (1)"]  # as first used
    extraction = next(i for i, line in enumerate(lines) if line.startswith("- Extraction"))
    assert lines[extraction].endswith("· 1 open · 1 done · 1 dead end")
    under = lines[extraction + 1: extraction + 5]
    assert under[0].startswith("  ← covers: otter.example [")
    assert [line.strip()[:3] for line in under[1:]] == ["[ ]", "[x]", "[✗]"]  # open first, dead ends last
    assert "granola.example UNREAD" in text and "otter.example — Otter: transcripts" in text and "→ covers Extraction" in text
    assert "Can a model" not in "\n".join(line for line in lines if not line.startswith("  "))  # nested, once


def test_list_picks_by_state_by_words_and_compares(cli, root: Path) -> None:
    _idea(cli)
    cli("link", "otter", "meetings/extraction", "--type", "covers")
    todo = brief.list_text(root, ["@todo"])
    assert todo.count("[ ]") == 4 and "@meetings" in todo  # a list by state says where each one is
    assert "granola" in brief.list_text(root, ["@unread"]) and "otter" not in brief.list_text(root, ["@unread"])
    found = brief.list_text(root, ["@meetings"], ["jira"])
    assert "Jira linking" in found and "Otter" not in found
    against = brief.list_text(root, ["@meetings", "@competitor"], against="@feature")
    assert "otter.example [" in against and "✓ (covers)" in against
    assert "?" in against.split("granola")[1].splitlines()[0]  # not read yet: not known
    assert "→ Jira linking: decision and ticket, both ways [" in against and "nothing here links to it" in against
    tags = brief.list_text(root)
    assert tags.startswith("Tags:") and "- @meetings:" in tags and "— Decisions from meetings" in tags
    assert "Nothing carries @nope" in brief.list_text(root, ["@nope"])


def test_list_in_a_terminal_shows_the_outline_and_the_table(cli, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _idea(cli)
    monkeypatch.setenv("HIVE_PLAIN", "0")
    code, out, _ = cli("list", "@meetings")
    assert code == 0 and out.startswith("@meetings") and "@feature 2" in out and "○ Can a model" in out
    code, out, _ = cli("list", "@meetings", "@competitor", "--against", "@feature")
    assert code == 0 and "Extraction" in out and "nothing here links to it" in out
    code, out, _ = cli("list")
    assert code == 0 and "@meetings" in out and "Where things stand" in out


def test_a_heading_needs_no_source(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.tracking import review

    monkeypatch.setenv("HIVE_TRIGGER", "agent:test")
    heading = notebook.note(root, "Competitors", ["idea"])
    assert heading.address in review.review(root).unsourced  # nothing under it yet: a claim with no source
    notebook.add(root, "Otter: no decisions", "https://otter.example", ["@idea"], [heading.address])
    assert heading.address not in review.review(root).unsourced


# ── review ────────────────────────────────────────────────────────────────────


def test_review_says_what_changed_and_records_who_checked(cli, root: Path) -> None:
    cli("add", "Fireflies: no decision tracking", "@meetings", "--name", "fireflies", "--evidence", "their site")
    cli("add", "Plan: link decisions to tickets", "@meetings", "--name", "plan", "--link", "meetings/fireflies:depends-on")
    assert {d.target: d.state for d in deps.check(root, load(root, "meetings/plan"))} == {"meetings/fireflies": deps.FRESH}
    assert cli("review", "--all")[0] == 0
    cli("edit", "meetings/fireflies", "--content", "Fireflies: a decision log with Jira sync")
    code, out, _ = cli("review", "--all")
    assert code == 1 and "hive review <item> '<what you checked>'" in out  # the hint, as a command to type
    assert "say what you checked" in cli("review", "meetings/plan", "--on", "meetings/fireflies")[2]
    code, out, _ = cli("review", "meetings/plan", "the gap is narrower: two-way links only")
    assert code == 0 and cli("review", "--all")[0] == 0


# ── the other surfaces ───────────────────────────────────────────────────────


def test_a_hint_is_written_in_the_readers_own_syntax(cli, root: Path) -> None:
    for n in range(brief.SUMMARY_AFTER):
        notebook.note(root, f"Finding number {n} about the gateway.", ["gateway"], evidence="logs", new=True)
    assert "hive_edit item=@gateway" in mcp_server.call(root, "hive_list", {"tags": "@gateway"})
    assert "hive edit @gateway '<where things stand>'" in cli("list", "@gateway")[1]
    assert "hive_edit item=@gateway" in brief.list_text(root, ["@gateway"])  # the default reader is an agent


def test_the_old_commands_are_gone(cli, root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for old in ("note", "todo", "save", "summary", "about", "search", "map", "move", "use", "status", "confirm",
                "graph", "changes", "impact"):
        with pytest.raises(SystemExit) as refused:
            cli(old, "x")
        assert refused.value.code == 2 and f"invalid choice: '{old}'" in capsys.readouterr().err
    assert not any(not n.address.startswith("_") for n in iter_nodes(root))
    for flags in (("tag", "x", "--add", "@y"), ("link", "x", "y", "--rel", "covers"), ("done", "x", "--result", "y")):
        with pytest.raises(SystemExit):
            cli(*flags)
        assert "unrecognized arguments" in capsys.readouterr().err


def test_an_agent_has_the_same_verbs(root: Path) -> None:
    said = mcp_server.call(root, "hive_add", {"text": "Extraction", "tags": "@idea feature", "name": "extraction"})
    assert said.startswith("added [") and "@idea @feature" in said
    assert "(to-do)" in mcp_server.call(root, "hive_todo", {"text": "Can it be done?", "under": "idea/extraction"})
    assert "(link, read)" in mcp_server.call(root, "hive_add", {"url": "https://o.example", "text": "No decisions",
                                                                "tags": "idea, competitor"})
    assert "covers →" in mcp_server.call(root, "hive_link", {"item": "no decisions", "to": "idea/extraction",
                                                             "type": "covers"})
    assert mcp_server.call(root, "hive_done", {"item": "can it be done", "result": "no: audio only",
                                               "dead_end": "true"}).startswith("dead end [")
    assert "@idea described" in mcp_server.call(root, "hive_edit", {"item": "@idea", "content": "What to build"})
    listed = mcp_server.call(root, "hive_list", {"tags": "@idea"})
    assert "What to build" in listed and "[✗] Can it be done?" in listed and "@feature (1)" in listed
    assert "@pinned" in mcp_server.call(root, "hive_tag", {"item": "no decisions", "tags": "@pinned"})
    with pytest.raises(HiveError):
        mcp_server.call(root, "hive_about", {})


def test_words_may_follow_options_and_a_bad_link_writes_nothing(cli, root: Path) -> None:
    assert cli("add", "Bursts of 20.", "--evidence", "load test", "@limits")[0] == 0
    assert load(root, "limits/bursts-of-20").metadata["evidence"] == "load test"
    code, _, err = cli("add", "A step", "@todo", "@limits", "--link", "nowhere:depends-on")
    assert code == 2 and "nothing matches 'nowhere'" in err
    assert not any(n.title == "A step" for n in iter_nodes(root))
    assert cli("add", "https://e.example/a", "what it says", "@limits", "--name", "mylink")[0] == 0
    assert load(root, "limits/mylink") is not None
    assert "@limits" in cli("read", "@limits")[1]


# ── the topic you are on ─────────────────────────────────────────────────────


def test_an_add_files_under_the_topic_you_are_on(cli, root: Path) -> None:
    cli("edit", "@meetings", "Decisions from meetings")  # describing a topic puts you on it
    code, out, _ = cli("add", "Extraction", "@feature", "--name", "extraction")
    node = load(root, "meetings/extraction")
    assert code == 0 and node.tags == {"meetings", "feature"} and "@feature is new: a section of @meetings" in out
    cli("add", "https://otter.example", "no decisions", "@competitor", "--link", "meetings/extraction:covers")
    otter = next(n for n in iter_nodes(root) if n.metadata.get("url") == "https://otter.example")
    assert otter.tags == {"meetings", "competitor"} and otter.link_to("meetings/extraction", "covers")
    cli("edit", "@house", "Things for the house")  # another topic: now the one you are on
    cli("add", "Milk")
    assert next(n for n in iter_nodes(root) if n.title == "Milk").tags == {"house"}
    cli("list", "@meetings")  # listing a topic puts you back on it
    cli("add", "Groceries", "@house")  # a tag that is a topic of its own: filed there, not here
    assert next(n for n in iter_nodes(root) if n.title == "Groceries").tags == {"house"}
    cli("list", "@competitor")  # a section is not a topic: you stay on @meetings
    cli("add", "Back on it")
    assert next(n for n in iter_nodes(root) if n.title == "Back on it").tags == {"meetings"}
    assert notebook.current_topic(root) == "meetings"


def test_against_counts_only_what_a_row_links_to(cli, root: Path) -> None:
    _idea(cli)
    cli("link", "otter", "meetings/extraction", "--type", "covers")
    cli("link", "meetings/jira", "otter", "--type", "depends-on")  # a plan resting on Otter: not Otter covering it
    against = brief.list_text(root, ["@meetings", "@competitor"], against="@feature")
    assert "→ Jira linking: decision and ticket, both ways [" in against
    typed = brief.list_text(root, ["@meetings", "@competitor"], against="@feature", rel="cites")
    assert "✓" not in typed and "→ Extraction" in typed


def test_a_topic_described_first_is_not_out_of_date_the_same_day(root: Path) -> None:
    notebook.summarize(root, "meetings", "Decisions from meetings")
    for n in range(brief.SUMMARY_AFTER + 2):
        notebook.add(root, f"Finding {n} about decisions in meetings", tags=["@meetings"], evidence="notes", new=True)
    assert "added or done since" not in brief.list_text(root, ["@meetings"])


def test_a_heading_note_becomes_a_section(cli, root: Path) -> None:
    cli("edit", "@md", "Decisions from meetings")
    cli("add", "Extraction", "@feature", "--name", "extraction")
    cli("add", "-", "--name", "competitors", stdin="Competitors\n\nWhat we compare them on: price.")
    cli("add", "https://otter.example", "no decisions", "--under", "md/competitors", "--link", "md/extraction:covers")
    cli("add", "They use webhooks", "--under", "otter.example")
    code, out, _ = cli("tag", "md/competitors", "--as-section", "@competitor")
    assert code == 0 and "1 item now in the @competitor section" in out
    assert load(root, "md/competitors") is None  # the heading is gone; its words describe the section
    otter = next(n for n in iter_nodes(root) if n.metadata.get("url") == "https://otter.example")
    assert otter.tags == {"md", "competitor"} and all(notebook.is_subject_address(p) for p in notebook.parents_of(otter))
    assert otter.link_to("md/extraction", "covers")
    listed = brief.list_text(root, ["@md"])
    assert "@competitor (1)\n  What we compare them on: price.\nlink: otter.example — no decisions" in listed
    assert "  - They use webhooks" in listed  # what sat under the link still does
    assert "not a heading" in cli("tag", "md/extraction", "--as-section", "@x")[2]
    assert "a tag of your own" in cli("tag", "otter", "--as-section", "@todo")[2]


def test_an_item_moved_under_another_keeps_its_own_tags(cli, root: Path) -> None:
    cli("add", "Hub", "@ml", "--name", "hub")
    cli("add", "Model one", "@ml", "@models", "--name", "one")
    code, _, _ = cli("edit", "ml/one", "--under", "ml/hub")
    assert code == 0 and load(root, "ml/one").tags == {"ml", "models"}
    cli("add", "Elsewhere", "@infra", "--name", "gpu")
    cli("edit", "ml/one", "--under", "infra/gpu")  # another topic: it takes that one, and keeps @models
    moved = next(n for n in iter_nodes(root) if n.title == "Model one")
    assert moved.tags == {"infra", "models"} and moved.address == "infra/one"


def test_edit_takes_a_name_then_the_new_text(cli, root: Path) -> None:
    cli("add", "Out on 3 April.", "@trip", "--name", "dates")
    assert cli("edit", "dates", "Out on 4 April.")[0] == 0
    assert load(root, "trip/dates").content.strip() == "Out on 4 April."


def test_a_tag_nothing_carries_can_be_dropped_with_its_description(cli, root: Path) -> None:
    cli("edit", "@old", "What this tag was for")
    cli("add", "Still here", "@old", "--name", "kept")
    assert "still carry @old" in cli("drop", "@old")[2]
    cli("tag", "old/kept", "@new", "--remove", "@old")
    code, out, _ = cli("drop", "@old")
    assert code == 0 and load(root, "_subjects/old") is None


def test_an_item_losing_its_folders_tag_moves_into_the_first_tag_given(cli, root: Path) -> None:
    cli("add", "Compaction docs", "@sources-anthropic", "@context-manager", "--name", "compaction")
    cli("tag", "sources-anthropic/compaction", "@sources", "@anthropic", "--remove", "@sources-anthropic")
    moved = next(n for n in iter_nodes(root) if n.title == "Compaction docs")
    assert moved.address == "sources/compaction" and moved.tags == {"sources", "anthropic", "context-manager"}


def test_drop_a_tag_with_force_drops_its_items_and_the_tag(cli, root: Path) -> None:
    cli("edit", "@old", "What this tag was for")
    cli("add", "One", "@old", "--name", "one")
    cli("add", "Two", "@old", "--name", "two")
    code, out, _ = cli("drop", "@old", "--force")
    assert code == 0 and "2 items" in out and load(root, "_subjects/old") is None and load(root, "old/one") is None
    assert "already gone" in cli("drop", "@old")[1]
