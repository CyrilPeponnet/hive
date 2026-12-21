"""Changes that are safe to make: all or nothing, said truly, tried first, never twice, never over someone else's."""

import asyncio
import fcntl
import hashlib
import json
import re
import tempfile
from pathlib import Path

import pytest
from mcp import Client

from hive.core import git, store
from hive.core.store import BusyError, init_hive, iter_nodes, load
from hive.mcp import server
from hive.model import items, operations, verbs
from hive.views import context


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    monkeypatch.chdir(tmp_path)
    return root


@pytest.fixture
def tool(root: Path):
    found = server.tools(root)
    return lambda name, /, **arguments: found[name][0](**arguments)


def named(root: Path, **arguments: object) -> verbs.Result:
    """A note with a file name of its own, as a terminal adds it: an agent's tools name a note by its title."""
    return operations.run(root, "add", arguments, "agent")


def through(root: Path, name: str, /, **arguments: object):
    """The tool called as a client does, through the server."""
    async def call():
        async with Client(server.build(root)) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(call())


PLAN = [
    {"op": "add", "as": "rail", "args": {"text": "The pass costs 80,000 yen", "topic": "trip/", "source": "smartex"}},
    {"op": "add", "args": {"text": "Buy the pass", "topic": "trip/", "based_on": ["$rail"]}},
]


# ── what is already there, and what says otherwise ──

def test_the_opposite_is_not_a_repeat(root: Path) -> None:
    verbs.add(root, "The rail pass is worth it for two weeks in Japan", topic="trip/", sources=["a"])
    said = verbs.add(root, "The rail pass is not worth it for two weeks in Japan", topic="trip/", sources=["b"])
    assert any("seems to say otherwise" in h and "contradicts" in h for h in said.hints)
    assert len([n for n in iter_nodes(root) if n.kind != "topic"]) == 2


def test_the_opposite_is_seen_in_a_title_whatever_the_text_goes_on_to_say(root: Path) -> None:
    verbs.add(root, "Tokyo to Kyoto and back is 28,000 yen; with Hiroshima and Kanazawa we pass 80,000.", topic="trip/",
              title="The rail pass is worth it for two weeks", sources=["a"])
    assert verbs.add(root, "The rail pass is not worth it for two weeks", topic="trip/", sources=["b"]).against
    assert not verbs.add(root, "The ferry to Miyajima is free with a day ticket", topic="trip/", sources=["b"]).against


def test_an_opposite_claim_cannot_corroborate(root: Path) -> None:
    verbs.add(root, "Caching is enabled by default on the gateway", topic="x/", sources=["a"])
    with pytest.raises(store.HiveError, match="seems to say otherwise"):
        verbs.add(root, "Caching is disabled by default on the gateway", sources=["b"], also=True)


# ── the write itself ──

def test_a_lock_held_by_another_refuses_and_changes_nothing(root: Path) -> None:
    digest = hashlib.sha1(str(root.resolve()).encode()).hexdigest()  # noqa: S324
    locks = [p for p in Path(tempfile.gettempdir()).glob("hive-*.lock") if digest.startswith(p.stem.removeprefix("hive-"))]
    with store.writer(root):
        locks = locks or [p for p in Path(tempfile.gettempdir()).glob("hive-*.lock") if digest.startswith(p.stem.removeprefix("hive-"))]
    assert locks
    before = git.head(root)
    with locks[0].open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(BusyError, match="nothing was changed"), store.writer(root, timeout=0.1):
            pytest.fail("it wrote without the lock")
    assert git.head(root) == before
    verbs.add(root, "Free again", topic="x/")


def test_a_failed_pin_says_saved_and_is_not_raised(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> int:
        raise git.GitError("disk full")

    monkeypatch.setattr(store, "_pin_to_batch", broken)
    done = operations.apply(root, operations.structured(root, PLAN), "two")
    assert done.change and "do not make it again" in done.warning
    assert len([n for n in iter_nodes(root) if n.kind != "topic"]) == 2


def test_a_write_names_the_change_that_undo_takes(root: Path, tool) -> None:
    tool("hive_add", text="First", topic="x/", source="sam")
    change = tool("hive_add", text="Second thing", topic="x/", source="sam").splitlines()[-1].removeprefix("change ")
    tool("hive_add", text="Third one here", topic="x/", source="sam")
    assert tool("hive_undo", change=change).startswith("Undid ")
    assert [n.title for n in iter_nodes(root) if n.kind != "topic"] == ["First", "Third one here"]


def test_an_edit_of_what_someone_else_changed_is_refused(root: Path, tool) -> None:
    named(root, text="Price is 10", topic="x/", source="sam", name="price")
    version = tool("hive_read", item="x/price").split("version ")[1].split()[0]
    verbs.edit(root, "x/price", "Price is 12", trigger="human:sam")
    reply = tool("hive_edit", item="x/price", text="Price is 11", version=version)
    assert reply.failed == "changed" and load(root, "x/price").content.strip() == "Price is 12"
    now = tool("hive_read", item="x/price").split("version ")[1].split()[0]
    assert "error" not in tool("hive_edit", item="x/price", text="Price is 11", version=now)


# ── batches ──

def test_a_structured_batch_links_what_it_makes_and_says_each_step(root: Path, tool) -> None:
    said = tool("hive_batch", operations=PLAN)
    assert said.startswith("2 changes in one commit (2 created)") and "operation 2 (add):" in said and "change " in said
    buy = next(n for n in iter_nodes(root) if n.title == "Buy the pass")
    assert items.based_on(buy) == [next(n.address for n in iter_nodes(root) if "80,000" in n.title)]


def test_words_are_data_whatever_they_hold(root: Path, tool) -> None:
    text = 'He said "no"; it\'s $5 & `rm -rf` \\ done\n--force'
    assert not tool("hive_batch", operations=[{"op": "add", "args": {"text": text, "topic": "x/"}}]).failed
    assert [n.content.strip() for n in iter_nodes(root) if n.kind != "topic"] == [text]


@pytest.mark.parametrize(("bad", "why"), [
    ({"op": "drop", "args": {}}, "operation 3"),
    ({"op": "add", "args": {"text": "x", "topic": "x/", "colour": "red"}}, "takes no colour"),
    ({"op": "done", "args": {}}, "needs item"),
    ({"op": "done", "args": {"item": "$later"}}, 'no operation before it is "as": "later"'),
    ({"op": "done", "args": {"item": "no such note"}}, "operation 3"),
    ({"op": "delete", "args": {"item": "$rail", "force": "false"}}, "force is true or false"),
    ({"op": "add", "args": {"text": 5, "topic": "x/"}}, "text is text, not 5"),
    ({"op": "add", "args": {"text": "x", "topic": "x/", "source": [1]}}, "source is a list of texts"),
])
def test_one_wrong_operation_and_nothing_is_made(root: Path, tool, bad: dict, why: str) -> None:
    before = git.head(root)
    reply = tool("hive_batch", operations=[*PLAN, bad])
    assert reply.failed and why in reply and "nothing was changed" in reply
    assert git.head(root) == before and not iter_nodes(root) and not git.dirty(root)


def test_a_dry_run_keeps_nothing_and_its_revision_guards_the_real_one(root: Path, tool) -> None:
    named(root, text="Which pass?", topic="trip/", tags="@todo", name="which")
    named(root, text="Unrelated", topic="other/", source="sam", name="else")
    plan = [*PLAN, {"op": "done", "args": {"item": "trip/which", "result": "This one", "based_on": ["$rail"]}}]
    before = git.head(root)
    tried = tool("hive_batch", operations=plan, dry_run=True).json()
    assert (tried["created"], tried["updated"], tried["change"]) == (2, 1, "")
    assert git.head(root) == before and not git.dirty(root)
    verbs.edit(root, "other/else", "Unrelated, again", trigger="human:sam")  # not a note it touches
    verbs.edit(root, "trip/which", "Which pass, by train?", trigger="human:sam")
    steps = lambda: operations.structured(root, plan, "agent")  # noqa: E731 - a terminal's hive batch --revision
    with pytest.raises(store.HiveError) as refused:
        operations.apply(root, steps(), "plan", "agent", revision=tried["revision"])
    assert refused.value.code == "changed" and "trip/which" in str(refused.value) and "other/else" not in str(refused.value)
    verbs.undo(root, trigger="human:sam")
    assert operations.apply(root, steps(), "plan", "agent", revision=tried["revision"]).change


def test_the_same_key_is_not_made_twice(root: Path) -> None:
    def made(plan: list, key: str) -> operations.Receipt:  # a terminal's hive batch --key
        return operations.apply(root, operations.structured(root, plan, "agent"), "plan", "agent", key=key)

    first, again = made(PLAN, "plan-1"), made(PLAN, "plan-1")
    assert again.again and again.change[:7] == first.change[:7]
    assert len([n for n in iter_nodes(root) if n.kind != "topic"]) == 2
    with pytest.raises(store.HiveError) as other:
        made(PLAN[:1], "plan")  # another key, not a part of one
    assert other.value.code == "repeat"


def test_an_agent_s_batch_is_operations_only(tool) -> None:
    assert tool("hive_batch", operations=[]).failed
    with pytest.raises(TypeError):
        tool("hive_batch", commands="add x y/")


def test_a_failure_is_an_error_to_the_client_and_every_answer_is_text(root: Path) -> None:
    bad = through(root, "hive_read", item="no such note")
    assert bad.is_error and bad.structured_content is None and bad.content[0].text.startswith("error: ")
    made = through(root, "hive_add", text="Mika knows the buses", topic="x/", source="Mika")
    assert not made.is_error and made.structured_content is None


@pytest.mark.parametrize("name", server.TOOLS)
def test_every_tool_answers_as_data_from_a_terminal(root: Path, tool, name: str) -> None:  # hive mcp --call ... format=json
    for text in ("One thing", "Another matter"):
        made = tool("hive_add", text=text, topic="x/", tags="@todo", source="sam").json()["change"]
    given = {"hive_read": {"item": "One"}, "hive_add": {"text": "New words", "topic": "x/"}, "hive_edit": {"item": "One", "append": "and"},
             "hive_link": {"item": "One", "rel": "contradicts", "to": "Another"}, "hive_move": {"item": "One", "to": "y/"},
             "hive_tag": {"item": "One", "tags": "sam"}, "hive_done": {"item": "One", "result": "yes"}, "hive_delete": {"item": "One"},
             "hive_keep": {"item": "One"}, "hive_defer": {"item": "One", "why": "waits"}, "hive_undo": {"change": made}, "hive_batch": {"operations": PLAN}}.get(name, {})
    reply = server.call(root, name, {**given, "format": "json"})
    assert isinstance(json.loads(str(reply)), dict)
    assert not reply.failed or name == "hive_keep", str(reply)
    if name == "hive_read":
        assert server.call(root, "hive_read", {"item": "no such note", "format": "json"}).failed == "not-found"


def test_a_batch_may_destroy_and_says_so(root: Path) -> None:
    hints = {t.name: t.annotations.destructive_hint for t in asyncio.run(server.build(root).list_tools())}
    assert hints["hive_batch"] and hints["hive_delete"] and not hints["hive_add"]


# ── reading and listing ──

def test_a_long_note_reads_whole_and_several_at_once(root: Path, tool) -> None:
    text = "The gateway keeps " + " and ".join(f"key {n}" for n in range(40))
    named(root, text=text, topic="x/", source="sam", name="long")
    named(root, text="Short", topic="x/", source="sam", name="short")
    assert text in tool("hive_read", item="x/long")
    both = tool("hive_read", item=["x/long", "x/short", "x/none"])
    assert text in both and "Short" in both and "error: " in both and not both.failed
    assert tool("hive_read", item=["x/none", "x/nor"]).failed


def test_a_filtered_list_searches_below_the_topic_by_whole_words(root: Path, tool) -> None:
    tool("hive_add", text="Rail passes cost 3 yen", topic="trip/kyoto/", source="sam")
    tool("hive_add", text="The trail is 130 m long", topic="trip/", source="sam")
    said = tool("hive_list", topic="trip/", words="rail pass 3")
    assert "Rail passes" in said and "trip/kyoto/" in said and "trail" not in said
    assert tool("hive_list", topic="trip/", words="osaka") == "Nothing matches in trip/ or its topics."


def test_a_long_list_comes_in_pages(root: Path, tool, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.views import page

    monkeypatch.setattr(page, "PAGE", 2)
    for text in ("Alpha", "Bravo", "Charlie"):
        tool("hive_add", text=text, topic="x/", source="sam")
    first, second = tool("hive_list", topic="x/", all=True), tool("hive_list", topic="x/", page=2)
    assert "(1 to 2 of 3 notes: page=2 for the next)" in first and "(3 to 3 of 3 notes)" in second
    assert sum(word in first for word in ("Alpha", "Bravo", "Charlie")) == 2
    assert tool("hive_list", topic="x/", page=2).json()["total"] == 3


def test_review_of_one_topic(root: Path, tool) -> None:
    for where in ("rail", "ferry"):
        named(root, text=f"Price in {where}", topic=f"{where}/", source="sam", name="price")
        tool("hive_add", text=f"Buy in {where}", topic=f"{where}/", based_on=f"{where}/price")
        tool("hive_edit", item=f"{where}/price", text=f"New price in {where}")
    assert "Buy in ferry" in tool("hive_review")
    only = tool("hive_review", topic="rail/")
    assert "Buy in rail" in only and "Buy in ferry" not in only
    assert [n["title"] for n in only.json()["to_review"]] == ["Buy in rail"]


def test_a_reply_takes_its_data_as_it_is_or_made_when_asked() -> None:
    assert server.Reply("t", {"a": 1}).json() == {"a": 1} == server.Reply("t", lambda: {"a": 1}).json()


def test_a_parameter_from_an_older_list_of_tools_is_said_and_a_renamed_one_is_taken(root: Path) -> None:
    rail = verbs.add(root, "The pass costs 80,000 yen", topic="trip/", sources=["smartex"]).node
    buy = verbs.add(root, "Buy the pass", topic="trip/", based_on=[rail.address]).node
    verbs.edit(root, rail.address, "The pass costs 90,000 yen")
    kept = through(root, "hive_keep", item="Buy the pass", note="still cheaper than tickets").content[0].text
    assert kept.startswith("(note= is now checked=: taken as checked=. Your list of tools is older than this server")
    assert "still cheaper than tickets" in (root / f"{buy.address}.md").read_text()
    said = through(root, "hive_context", budget=750).content[0].text
    assert said.startswith("(hive_context has no budget=: left out.") and "Hive is a memory" in said
    assert not through(root, "hive_list").content[0].text.startswith("(")  # as it is: nothing said


def test_a_change_given_a_parameter_it_does_not_take_is_refused_before_anything_is_done(root: Path) -> None:
    head = git.head(root)
    said = through(root, "hive_batch", operations=PLAN, revision="0123abcd")  # a guard it no longer has: never run unguarded
    assert said.is_error and said.content[0].text.startswith("error: hive_batch has no revision=. Nothing was done. Your list")
    said = through(root, "hive_add", text="The pass costs 80,000 yen", topic="trip/", source="smartex", key="pass-1")
    assert said.is_error and "hive_add has no key=. Nothing was done." in said.content[0].text
    assert git.head(root) == head and not [n for n in iter_nodes(root) if n.kind != "topic"]
    done = through(root, "hive_add", text="The pass costs 80,000 yen", topic="trip/", source="smartex", format="json")
    assert not done.is_error and done.content[0].text.startswith("(hive_add has no format=: left out.")  # how it looked, only
    assert git.head(root) != head


def test_an_old_name_and_its_new_one_with_two_values_are_refused(root: Path) -> None:
    rail = verbs.add(root, "The pass costs 80,000 yen", topic="trip/", sources=["smartex"]).node
    buy = verbs.add(root, "Buy the pass", topic="trip/", based_on=[rail.address]).node
    verbs.edit(root, rail.address, "The pass costs 90,000 yen")
    head = git.head(root)
    said = through(root, "hive_keep", item="Buy the pass", note="the price", checked="the timetable")
    assert said.is_error and said.content[0].text.startswith(
        "error: hive_keep was given note= and checked=, which are one parameter, with two values: give checked= only.")
    assert git.head(root) == head
    kept = through(root, "hive_keep", item="Buy the pass", note="the price", checked="the price")  # the same: taken
    assert not kept.is_error and "the price" in (root / f"{buy.address}.md").read_text()


def test_keeping_a_note_made_in_the_same_batch_says_why_there_is_nothing_to_keep(root: Path) -> None:
    plan = [*PLAN, {"op": "edit", "args": {"item": "$rail", "find": "80,000", "text": "90,000"}},
            {"op": "keep", "args": {"item": "$buy", "checked": "the price"}}]
    plan[1] = {**plan[1], "as": "buy"}
    with pytest.raises(store.HiveError) as said:
        operations.apply(root, operations.structured(root, plan, "agent"), "plan", "agent", dry=True)
    assert "operation 4 (keep): nothing to review" in str(said.value) and "new in this batch" in str(said.value)


def test_an_agent_gets_the_most_important_part_and_all_of_it_when_it_asks(root: Path, tool) -> None:
    for n in range(30):
        verbs.add(root, f"Ferry {n}: the harbour ferry leaves at {n % 12 + 6}:00 " + "and it crosses the bay in calm water " * 40,
                  topic="trip/", sources=["timetable"], new=True)
    brief, whole = (str(tool("hive_context", about="harbour ferry", full=full)) for full in (False, True))
    assert len(brief) <= context.BRIEF < len(whole) <= context.BUDGET
    assert 'hive_context(about="harbour ferry", full=true): more of each, not more notes' in brief and "full=true" not in whole
    for said in (brief, whole):  # how many, the cap, and calls that get more: each says whole, last
        assert "30 notes match; the best 10 are shown, an answer shows at most 10" in said and said.endswith(")")
        assert 'hive_list(words="harbour ferry"): the notes with these words, listed' in said
        first = re.search(r'hive_read\(item="(\w+)", about="([^"]+)"\)', said)
        assert first and "1 of 1 note say it" in str(tool("hive_read", item=first[1], about=first[2]))  # it does find it
    asked = "Which harbour ferry leaves, and crosses the bay in calm water? " * 8
    said = str(tool("hive_context", about=asked))
    words = re.search(r'hive_list\(words="([^"]+)"\)', said)  # a long question too: its words that tell notes apart
    assert len(said) <= context.BRIEF and said.endswith(")") and words and words[1] == "harbour ferry leaves crosses bay calm"
    assert str(tool("hive_list", words=words[1], all=True)).count("Ferry ") == 30


def test_a_question_whose_words_no_part_of_a_note_has_together_says_which_words_do(root: Path, tool) -> None:
    rail = verbs.add(root, "The pass costs 80,000 yen.\n\nStale prices: check the memory of the last trip.", topic="trip/",
                     sources=["smartex"]).node
    said = str(tool("hive_read", item=rail.address, about="What do we know about stale memory and prices?"))
    proven = re.search(r'hive_read\(item="(\w+)", about="([^"]+)"\) finds', said)
    assert said.startswith("About What do we know about stale memory and prices? in [") and "0 of 1 note say it" in said
    assert proven and "1 of 1 note say it" in str(tool("hive_read", item=proven[1], about=proven[2]))
    assert f'hive_read(item="{proven[1]}") gives all of it.' in said
    assert "gives all of it" in str(tool("hive_read", item=rail.address, about="harbour ferry"))  # no word in it: all of it


def test_a_note_named_twice_is_read_once(root: Path, tool) -> None:
    rail = verbs.add(root, "The pass costs 80,000 yen", topic="trip/", sources=["smartex"]).node
    handle = store.handles(iter_nodes(root))[rail.address]
    said = str(tool("hive_read", item=[handle, f"[{handle}]", f"[[{handle.upper()}]]", f" {handle} "]))
    assert said == str(tool("hive_read", item=handle)) and said.count("The pass costs 80,000 yen") == 1  # one note: whole
    assert server.distinct(["research:[3F2A]", "research:3f2a", "trip/", "trip/", "Rail pass"]) == ["research:3f2a", "trip/", "Rail pass"]


def test_reading_several_notes_says_first_which_were_not_found_and_keeps_the_rest(root: Path, tool) -> None:
    rail = verbs.add(root, "The pass costs 80,000 yen", topic="trip/", sources=["smartex"]).node
    said = str(tool("hive_read", item=[rail.address, "zznonexistenttest", "fff9"]))
    assert said.startswith("Read 1 of 3. Missing: zznonexistenttest, fff9.\n\nThe pass costs 80,000 yen")
    assert "error: nothing matches 'zznonexistenttest'" in said
    data = tool("hive_read", item=[rail.address, "fff9"]).json()
    assert data["missing"] == ["fff9"] and data["notes"][0]["title"] and data["notes"][1]["error"]["code"] == "not-found"


def test_the_most_urgent_notes_to_review_come_first_and_all_of_them_when_asked(root: Path, tool) -> None:
    for n in range(server.URGENT + 3):
        base = verbs.add(root, f"Price {n} is 10 yen", topic="trip/", sources=["shop"], new=True).node
        verbs.add(root, f"Buy {n} at once", topic="trip/", based_on=[base.address], new=True)
        verbs.edit(root, base.address, f"Price {n} is 12 yen")
    some, every = str(tool("hive_review")), str(tool("hive_review", full=True))
    assert f"To review · {server.URGENT + 3}" in some and "… 3 more: hive_review(full=true) shows them all" in some
    assert some.count("! Buy") == server.URGENT and every.count("! Buy") == server.URGENT + 3 and "more:" not in every


def test_keeping_what_changed_names_every_note_it_kept(root: Path, tool) -> None:
    rail = verbs.add(root, "The pass costs 80,000 yen", topic="trip/", sources=["smartex"]).node
    for text in ("Buy the pass", "Skip the tickets"):
        verbs.add(root, text, topic="trip/", based_on=[rail.address])
    verbs.edit(root, rail.address, "The pass costs 90,000 yen")
    kept = str(tool("hive_keep", item="The pass costs", checked="still cheaper"))
    assert kept.startswith("Kept 2 notes based on") and "Buy the pass [" in kept and "Skip the tickets [" in kept
