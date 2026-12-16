from pathlib import Path

import pytest

from hive.core import hives
from hive.core.store import init_hive, iter_nodes
from hive.mcp import server


@pytest.fixture
def tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "hive"
    init_hive(root)
    monkeypatch.chdir(tmp_path)
    found = server.tools(root)
    return lambda name, **arguments: found[name][0](**arguments)


def test_one_tool_per_verb(tmp_path: Path) -> None:
    init_hive(tmp_path / "h")
    assert tuple(server.tools(tmp_path / "h")) == server.TOOLS


def test_an_agent_must_give_a_topic_and_is_told_when_it_gives_no_source(tool) -> None:
    assert tool("hive_add", text="The ferry runs every 20 min").startswith("error: a topic is required")
    said = tool("hive_add", text="The ferry runs every 20 min", topic="trip/")
    assert 'Note "The ferry runs every 20 min"' in said and "New from agent · source unknown: give source= or based_on=" in said
    said = tool("hive_add", text="Last ferry 22:10", topic="trip/", source=["ferry timetable", "Mika"])
    assert "source unknown" not in said and "· sources: ferry timetable, Mika" in said


def test_a_repeat_names_the_agent_s_options(tool) -> None:
    tool("hive_add", text="A 14-day rail pass costs 80,000 yen per adult", topic="trip/", source="jrp")
    said = tool("hive_add", text="A 14-day rail pass costs 80,000 yen per adult since October", topic="trip/")
    assert said.startswith("error: this looks like") and "corroborate=true" in said
    said = tool("hive_add", text="A 14-day rail pass costs 80,000 yen per adult", source="japan-guide",
                corroborate=True)
    assert said.startswith("Corroborated")


def test_the_topic_page_and_the_verbs(tool) -> None:
    tool("hive_edit", item="trip/", text="Two weeks in Japan")
    tool("hive_add", text="Nara or Uji?", topic="trip/", tags="@todo")
    tool("hive_add", text="Uji has the tea", topic="trip/", source="japan-guide")
    assert tool("hive_done", item="Nara or Uji", result="Uji", based_on="tea").startswith('Decided "Nara or Uji?"')
    page = tool("hive_list", topic="trip/")
    assert page.startswith("trip/") and page.splitlines()[1] == "Two weeks in Japan" and "Decisions" in page
    assert "Moved" in tool("hive_move", item="tea", to="trip/kyoto/")
    assert "Finding in trip/kyoto/" in tool("hive_read", item="tea")
    assert tool("hive_delete", item="tea").startswith("error:")
    assert "\nTwo weeks in Japan\n" in tool("hive_context", topic="trip/")


def test_review_and_batch(tool) -> None:
    said = tool("hive_batch", commands='add "We land at 18:40" trip/ --name landing --source booking\n'
                                       'add "Train to Shinjuku" trip/ --based-on trip/landing\n')
    assert "in one commit" in said and "Train to Shinjuku" in said
    tool("hive_edit", item="trip/landing", text="We land at 22:50")
    assert "Train to Shinjuku" in tool("hive_review", diff=True)
    assert tool("hive_keep", item="Shinjuku", note="trains run until midnight").startswith("Kept")
    assert tool("hive_undo").startswith("Undid ") and "Train to Shinjuku" in tool("hive_review")


def test_what_an_agent_writes_is_signed_by_it(tool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HIVE_TRIGGER", "pi/0.9")
    tool("hive_add", text="Keys per tenant", topic="limits/", source="design")
    assert next(n for n in iter_nodes(tmp_path / "hive") if n.title == "Keys per tenant").metadata["by"] == "pi/0.9"


def test_an_agent_reads_another_listed_hive_by_name(tool, tmp_path: Path) -> None:
    init_hive(tmp_path / "other")
    server.tools(tmp_path / "other")["hive_add"][0](text="Mika knows the night buses", topic="tokyo/", name="buses")
    hives.add("mika", str(tmp_path / "other"))
    assert "Mika knows the night buses" in tool("hive_list", topic="tokyo/", hive="mika")
    assert tool("hive_read", item="mika:tokyo/buses").startswith("Mika knows the night buses\nIn another hive: mika:tokyo/buses")
    assert tool("hive_list", hive="nobody").startswith("error: no hive named 'nobody' (yours: mika)")


def test_from_outside_a_file_named_as_a_source_is_never_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its diff would show a person what another hive, or the server, holds."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for name in ("mine", "theirs"):
        init_hive(tmp_path / name)
        hives.add(name, str(tmp_path / name))
    (tmp_path / "home").mkdir(exist_ok=True)
    (tmp_path / "home" / "secret.txt").write_text("before\n")
    mine, theirs = server.tools(tmp_path / "mine"), server.tools(tmp_path / "theirs")
    theirs["hive_add"][0](text="The plan", topic="plans/", source="a person")
    file = "theirs/plans/the-plan.md"
    with hives.reaching(frozenset({"mine"})):
        for title, source in (("Watched", file), ("Home", "~/secret.txt"), ("Absolute", str(tmp_path / file))):
            assert "error" not in str(mine["hive_add"][0](text=title, topic="w/", source=source))
    assert all("evidence_files" not in node.metadata for node in iter_nodes(tmp_path / "mine"))
    theirs["hive_edit"][0](item="plans/the-plan", text="Meet at nine")
    with hives.reaching(frozenset({"mine"})):
        said = str(mine["hive_read"][0](item="w/watched", diff=True))
    assert file in said and "Meet at nine" not in said and "changed" not in said
