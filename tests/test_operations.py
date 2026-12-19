"""Changes that are safe to make: all or nothing, said truly, tried first, never twice, never over someone else's."""

import asyncio
import fcntl
import hashlib
import json
import tempfile
from pathlib import Path

import pytest
from mcp import Client

from hive.core import git, store
from hive.core.store import BusyError, init_hive, iter_nodes, load
from hive.mcp import server
from hive.model import items, operations, verbs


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
    tool("hive_add", text="Price is 10", topic="x/", source="sam", name="price")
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
    tool("hive_add", text="Which pass?", topic="trip/", tags="@todo", name="which")
    tool("hive_add", text="Unrelated", topic="other/", source="sam", name="else")
    plan = [*PLAN, {"op": "done", "args": {"item": "trip/which", "result": "This one", "based_on": ["$rail"]}}]
    before = git.head(root)
    tried = tool("hive_batch", operations=plan, dry_run=True).json()
    assert (tried["created"], tried["updated"], tried["change"]) == (2, 1, "")
    assert git.head(root) == before and not git.dirty(root)
    verbs.edit(root, "other/else", "Unrelated, again", trigger="human:sam")  # not a note it touches
    verbs.edit(root, "trip/which", "Which pass, by train?", trigger="human:sam")
    refused = tool("hive_batch", operations=plan, revision=tried["revision"])
    assert refused.failed == "changed" and "trip/which" in refused and "other/else" not in refused
    verbs.undo(root, trigger="human:sam")
    assert not tool("hive_batch", operations=plan, revision=tried["revision"]).failed


def test_the_same_key_is_not_made_twice(root: Path, tool) -> None:
    first = tool("hive_batch", operations=PLAN, key="plan-1").json()
    again = tool("hive_batch", operations=PLAN, key="plan-1").json()
    assert again["already_made"] and again["change"][:7] == first["change"][:7]
    assert len([n for n in iter_nodes(root) if n.kind != "topic"]) == 2
    assert tool("hive_batch", operations=PLAN[:1], key="plan").failed == "repeat"  # another key, not a part of one


def test_commands_give_the_same_receipt(root: Path, tool) -> None:
    said = tool("hive_batch", commands='add "The pass costs 80,000 yen" trip/ --name rail --source smartex\n'
                                       'add "Buy it" trip/ --based-on trip/rail\ndelete trip/rail --force\n')
    assert said.startswith("3 changes in one commit (1 created)") and "line 3 (delete): Deleted" in said
    assert tool("hive_batch").failed and tool("hive_batch", commands="add x y/", operations=PLAN).failed


# ── what a client gets ──

def test_a_failure_is_an_error_to_the_client_and_data_is_asked_for(root: Path) -> None:
    bad = through(root, "hive_read", item="no such note")
    assert bad.is_error and bad.structured_content is None and bad.content[0].text.startswith("error: ")
    assert through(root, "hive_read", item="no such note", format="json").structured_content["error"]["code"] == "not-found"
    made = through(root, "hive_add", text="Mika knows the buses", topic="x/", source="Mika")
    assert not made.is_error and made.structured_content is None
    read = through(root, "hive_read", item="Mika", format="json")
    assert read.structured_content["content"] == "Mika knows the buses" == json.loads(read.content[0].text)["title"]


@pytest.mark.parametrize("name", server.TOOLS)
def test_every_tool_answers_as_data(root: Path, tool, name: str) -> None:
    for text in ("One thing", "Another matter"):
        made = tool("hive_add", text=text, topic="x/", tags="@todo", source="sam").json()["change"]
    given = {"hive_read": {"item": "One"}, "hive_add": {"text": "New words", "topic": "x/"}, "hive_edit": {"item": "One", "append": "and"},
             "hive_link": {"item": "One", "rel": "contradicts", "to": "Another"}, "hive_move": {"item": "One", "to": "y/"},
             "hive_tag": {"item": "One", "tags": "sam"}, "hive_done": {"item": "One", "result": "yes"}, "hive_delete": {"item": "One"},
             "hive_keep": {"item": "One"}, "hive_defer": {"item": "One", "why": "waits"}, "hive_undo": {"change": made}, "hive_batch": {"operations": PLAN}}.get(name, {})
    reply = through(root, name, format="json", **given)
    assert isinstance(reply.structured_content, dict)
    assert not reply.is_error or name == "hive_keep", reply.content[0].text


def test_a_batch_may_destroy_and_says_so(root: Path) -> None:
    hints = {t.name: t.annotations.destructive_hint for t in asyncio.run(server.build(root).list_tools())}
    assert hints["hive_batch"] and hints["hive_delete"] and not hints["hive_add"]


# ── reading and listing ──

def test_a_long_note_reads_whole_and_several_at_once(root: Path, tool) -> None:
    text = "The gateway keeps " + " and ".join(f"key {n}" for n in range(40))
    tool("hive_add", text=text, topic="x/", source="sam", name="long")
    tool("hive_add", text="Short", topic="x/", source="sam", name="short")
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
        tool("hive_add", text=f"Price in {where}", topic=f"{where}/", source="sam", name="price")
        tool("hive_add", text=f"Buy in {where}", topic=f"{where}/", based_on=f"{where}/price")
        tool("hive_edit", item=f"{where}/price", text=f"New price in {where}")
    assert "Buy in ferry" in tool("hive_review")
    only = tool("hive_review", topic="rail/")
    assert "Buy in rail" in only and "Buy in ferry" not in only
    assert [n["title"] for n in only.json()["to_review"]] == ["Buy in rail"]
