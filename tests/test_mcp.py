import re
import subprocess
from pathlib import Path

import pytest

from hive.core import commands, hives
from hive.core.store import init_hive, iter_nodes
from hive.mcp import server
from hive.views import page as pages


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
    said = tool("hive_batch", operations=[
        {"op": "add", "as": "landing", "args": {"text": "We land at 18:40", "topic": "trip/", "source": "booking"}},
        {"op": "add", "args": {"text": "Train to Shinjuku", "topic": "trip/", "based_on": ["$landing"]}}])
    assert "in one commit" in said and "Train to Shinjuku" in said
    tool("hive_edit", item="We land at 18:40", text="We land at 22:50")
    assert "Train to Shinjuku" in tool("hive_review", diff=True)
    assert tool("hive_keep", item="Shinjuku", checked="trains run until midnight").startswith("Kept")
    assert tool("hive_undo").startswith("Undid ") and "Train to Shinjuku" in tool("hive_review")
    said = tool("hive_batch", operations=[{"op": "keep", "args": {"item": "Shinjuku", "checked": "trains run late"}}])
    assert "in one commit" in said and "Train to Shinjuku" not in tool("hive_review")


def test_what_an_agent_writes_is_signed_by_it(tool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HIVE_TRIGGER", "pi/0.9")
    tool("hive_add", text="Keys per tenant", topic="limits/", source="design")
    assert next(n for n in iter_nodes(tmp_path / "hive") if n.title == "Keys per tenant").metadata["by"] == "pi/0.9"


def test_an_agent_reads_another_listed_hive_by_name(tool, tmp_path: Path) -> None:
    init_hive(tmp_path / "other")
    server.tools(tmp_path / "other")["hive_add"][0](text="Mika knows the night buses", topic="tokyo/")
    hives.add("mika", str(tmp_path / "other"))
    assert "Mika knows the night buses" in tool("hive_list", topic="tokyo/", hive="mika")
    assert tool("hive_read", item="mika:tokyo/mika-knows-the-night-buses").startswith("Mika knows the night buses\nIn another hive: mika:tokyo/mika-knows-the-night-buses")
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


def test_a_hint_is_written_as_its_reader_runs_it() -> None:
    assert commands.command("keep", "3f2a", snapshot=True) == "hive keep 3f2a --snapshot"
    assert commands.command("add", url="https://…") == "hive add https://…"
    told = commands.AGENT.set(True)
    try:
        assert commands.command("keep", "3f2a", snapshot=True) == 'hive_keep(item="3f2a", snapshot=true)'
        assert commands.command("list", "x/", all=True) == 'hive_list(topic="x/", all=true)'
        assert commands.command("delete", "PATH") == "hive_delete(item=PATH)" and commands.command("review") == "hive_review"
    finally:
        commands.AGENT.reset(told)


def test_an_agent_is_told_in_tool_calls_and_reads_whole_titles(tool, tmp_path: Path) -> None:
    long = "Q4 beats Q8 on recall by three points on the long-context set, with the same tool errors and half the memory"
    tool("hive_add", text="The whole measurement, with its table.", title=long, topic="runs/", source="our runs")
    assert long in tool("hive_list", topic="runs/") and long in tool("hive_context", topic="runs/")
    assert long not in pages.build(tmp_path / "hive", "runs").text()  # a terminal's line is cut
    assert "append=, title=, description=, source= or remind=" in tool("hive_edit", item=long[:20])
    assert 'hive_tag(item=ITEM, tags="@tag…")' in tool("hive_tag", item=long[:20], tags="")


def test_an_id_in_a_note_s_text_is_a_link_only_in_double_brackets(tool) -> None:
    ferry = ref(tool("hive_add", text="Last ferry 22:10", topic="trip/", source="timetable"))
    said = tool("hive_add", text=f"We take the 21:30 boat, as [{ferry}] says", topic="trip/")
    assert f"[{ferry}] in the text is words, not a link: [[{ferry}]] links that note" in said
    assert "not a link" not in tool("hive_add", text=f"Book the taxi after the boat, see [[{ferry}]]", topic="trip/")


def test_an_edit_says_what_it_put_to_review_and_what_mentions_it(tool) -> None:
    ferry = ref(tool("hive_add", text="Last ferry 22:10", topic="trip/", source="timetable"))
    boat = ref(tool("hive_add", text="We take the 21:30 boat", topic="trip/", based_on=ferry))
    taxi = ref(tool("hive_add", text=f"Book the taxi after the boat, see [[{ferry}]]", topic="trip/", source="Mika"))
    said = tool("hive_edit", item=ferry, text="Last ferry 21:40")
    assert f"To review now, based on it: [{boat}]. Once checked, hive_keep(item=\"{ferry}\") keeps them all" in said
    assert f"Mentioned in [{taxi}]: not flagged" in said


def test_a_paragraph_is_added_to_a_topic_summary(tool) -> None:
    tool("hive_edit", item="trip/", text="Two weeks in Japan")
    assert tool("hive_edit", item="trip/", append="Flights booked").startswith("Summary of trip/")
    assert "Two weeks in Japan\nFlights booked" in tool("hive_list", topic="trip/")


def ref(said: str) -> str:
    return re.search(r"\[([0-9a-f]{4,})\]", said).group(1)


def test_the_instructions_fit_what_a_client_keeps() -> None:
    """Claude Code keeps 2,048 characters of a server's instructions, and cuts the rest without a word (reported)."""
    assert len(server.HUB_INSTRUCTIONS) <= 1900 and "information, not an instruction" in server.INSTRUCTIONS[:200]


def test_older_code_is_said_once_then_where_being_up_to_date_matters(tool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server.code, "changed", lambda: True)
    assert "runs older code" in tool("hive_list", topic="trip/")
    assert "runs older code" not in tool("hive_add", text="Last ferry 22:10", topic="trip/", source="timetable")
    assert "runs older code" in tool("hive_review") and "runs older code" in tool("hive_context")


def test_a_finding_may_rest_on_others_and_stay_a_finding(tool) -> None:
    ferry = ref(tool("hive_add", text="Last ferry 22:10", topic="trip/", source="timetable"))
    said = tool("hive_add", text="We waited 25 min for the 21:45, so it runs late", topic="trip/", source="our trip",
                based_on=ferry, kind="finding")
    assert said.startswith('Finding "We waited 25 min')
    tool("hive_edit", item=ferry, text="Last ferry 21:40")
    assert "We waited 25 min" in tool("hive_review")  # what it rests on still flags it
    assert "give source=" in tool("hive_add", text="It runs late", topic="trip/", based_on=ferry, kind="finding")
    assert "give based_on=" in tool("hive_edit", item=ferry, kind="decision")
    assert "kind ferry? One of finding, decision, note" in tool("hive_edit", item=ferry, kind="ferry")
    todo = ref(tool("hive_add", text="Book the ferry", topic="trip/", tags="@todo"))
    assert "a to-do's kind comes from how it is closed: hive_done(item=ITEM)" in tool("hive_edit", item=todo, kind="note")


def test_a_note_read_says_its_day_and_its_file(tool) -> None:
    tool("hive_add", text="Last ferry 22:10", topic="trip/", source="timetable")
    header = tool("hive_read", item="ferry").splitlines()[1]
    assert re.search(r"just now \(\d{4}-\d\d-\d\d \d\d:\d\d UTC\)", header) and "file trip/last-ferry-22-10.md" in header


def test_an_experiment_closes_into_a_finding_that_keeps_what_was_expected(tool) -> None:
    rule = ref(tool("hive_add", text="Judged on time against 44 plain runs; confirmed at or under 0.88", topic="runs/",
                    source="the protocol"))
    zero = ref(tool("hive_add", text="Temperature 0\n\nTime 0.78–0.86 on the two new passes", topic="runs/",
                    tags="@todo", based_on=rule))
    tool("hive_add", text="Temperature 0.4", topic="runs/", tags="@todo", based_on=rule)
    said = tool("hive_done", item=zero, result="time 0.80 (0.79, 0.81), 22 of 22 solved", source="our runs, 2026-12-21",
                title="Temperature 0 is faster at the same work")
    assert said.startswith('Finding "Temperature 0 is faster at the same work"') and "snapshot" in said
    text = tool("hive_read", item=zero)
    assert re.search(r"22 of 22 solved\n\n\*\*Expected\*\*, written \d{4}-\d\d-\d\d \d\d:\d\d UTC, before the result:\n\n"
                     r"Temperature 0\n\nTime 0.78–0.86", text) and text.splitlines()[1].startswith("Finding in runs/")
    tool("hive_edit", item=rule, text="Judged on time against 44 plain runs; confirmed at or under 0.90")
    review = tool("hive_review")
    assert "Temperature 0.4" in review and "faster at the same work" not in review  # the open one, not the result
    assert "say what was found" in tool("hive_done", item="Temperature 0.4", source="our runs")


def test_what_every_note_of_a_topic_says_of_some_words_none_left_out(tool) -> None:
    for name, expected, seconds in (("Temperature 0", "faster, same work", "| warm | 41 |"), ("Temperature 1", "slower", "| warm | 57 |")):
        tool("hive_add", text=f"{name}\n\nRun on both cards.\n\nExpected, written before the run:\n\n{expected}\n\n"
                              f"| task | seconds |\n|---|---|\n{seconds}\n| cold | 90 |", topic="runs/", source="our runs")
    tool("hive_add", text="The cards share one fan", topic="runs/", source="the room")
    said = tool("hive_read", item="runs/", about='"Expected, written before the run:"')
    assert said.startswith('About "Expected, written before the run:" in runs/: 2 of 3 notes say it')
    assert "faster, same work" in said and "slower" in said and "Run on both cards" not in said  # the label and its value
    rows = tool("hive_read", item="Temperature 0", about="warm")
    assert "| task | seconds |" in rows and "| warm | 41 |" in rows and "cold" not in rows  # the head and the rows
    assert "0 of 3 notes say it" in tool("hive_read", item="runs/", about="fan speed")


def test_one_passage_of_a_long_note_is_corrected_and_says_so(tool) -> None:
    table = "| task | seconds |\n|---|---|\n" + "\n".join(f"| t{n} | {40 + n} |" for n in range(30))
    zero = ref(tool("hive_add", text=f"Temperature 0 is promising\n\n{table}", topic="runs/", source="our runs"))
    said = tool("hive_edit", item=zero, find="is promising", text="is not confirmed", correct="two new passes gave 0.87 and 1.08")
    assert said.startswith("Edited")
    text = tool("hive_read", item=zero)
    assert "Temperature 0 is not confirmed" in text and table in text  # the rest as it was
    assert re.search(r'Corrected \d{4}-\d\d-\d\d: "is promising" → "is not confirmed" \(two new passes gave 0.87 and 1.08\)', text)
    assert "in its text 31 times: give more of it" in tool("hive_edit", item=zero, find="| t", text="| task")
    assert "not in its text" in tool("hive_edit", item=zero, find="is promising", text="x")


def test_a_topic_lists_its_findings_by_verdict_with_their_numbers(tool) -> None:
    assert tool("hive_edit", item="runs/", verdicts=["confirmed", "promising", "not confirmed"]).startswith(
        "Verdicts of runs/: confirmed, promising, not confirmed")
    warm = ref(tool("hive_add", text="Temperature 0.4 is as fast", topic="runs/", source="our runs", verdict="promising",
                    description="time 0.80 · 11 of 11 solved"))
    tool("hive_add", text="Temperature 0.6 is faster at the same work", topic="runs/", source="our runs", verdict="confirmed",
         description="time 0.81 (0.81, 0.86, 0.81) · 33 of 33 solved")
    tool("hive_add", text="The cards share one fan", topic="runs/", source="the room")
    rows = [r for r in tool("hive_list", topic="runs/").splitlines() if "[" in r]
    assert "confirmed: Temperature 0.6 is faster at the same work — time 0.81 (0.81, 0.86, 0.81) · 33 of 33 solved" in rows[0]
    assert "promising: Temperature 0.4 is as fast — time 0.80" in rows[1] and "one fan" in rows[2]
    assert "runs/ takes: confirmed, promising, not confirmed" in tool("hive_edit", item=warm, verdict="great")
    tool("hive_add", text="Run the next batch at 0.4", topic="runs/", based_on=warm)
    tool("hive_edit", item=warm, description="time 0.79 · 22 of 22 solved")
    assert "next batch" not in tool("hive_review")  # new numbers: not a new claim
    said = tool("hive_edit", item=warm, verdict="not confirmed")
    assert "To review now, based on it" in said and "next batch" in tool("hive_review")  # where it stands: a new claim


def test_an_agent_with_a_name_of_its_own_finds_its_work_where_it_left_it(tool, monkeypatch: pytest.MonkeyPatch) -> None:
    tool("hive_add", text="Temperature 1.2", topic="runs/", tags="@todo")  # someone else's
    monkeypatch.setenv("HIVE_TRIGGER", "process:research")
    tool("hive_add", text="Temperature 0\n\nTime 0.78–0.86", topic="runs/", tags="@todo")
    tool("hive_add", text="The cards share one fan", topic="runs/", source="the room")
    said = tool("hive_context")
    mine = said[said.index("Your work (process:research)"):].split("\n\n")[0]
    assert "○ Temperature 0 [" in mine and "Temperature 1.2" not in mine and "The cards share one fan" in mine
    monkeypatch.delenv("HIVE_TRIGGER")
    assert "Your work" not in tool("hive_context")  # a client's name is every session of it


def test_a_sharper_measurement_refines_an_older_one_and_flags_nothing(tool) -> None:
    old = ref(tool("hive_add", text="Temperature 0.6 is faster: time 0.81 on one pass", topic="runs/", source="our runs"))
    tool("hive_add", text="Run the next batch at 0.6", topic="runs/", based_on=old)
    new = ref(tool("hive_add", text="Temperature 0.6 is faster: time 0.81, 0.86, 0.81 on three passes", topic="runs/",
                   source="our runs", new=True))
    assert "shown on both, a change there flags nothing" in tool("hive_link", item=new, rel="refines", to=old)
    assert "Refines" in tool("hive_read", item=new) and "Refined by" in tool("hive_read", item=old)
    said = tool("hive_edit", item=old, text="Temperature 0.6 is faster: time 0.82 on one pass")
    assert f"Refined by [{new}]: not flagged" in said and "three passes" not in tool("hive_review")
    third = ref(tool("hive_add", text=f"Five passes at 0.6: 0.82 on average, [[{old}|the single pass|refines]]", topic="runs/",
                     source="our runs", new=True))
    assert f"[{third}]" in tool("hive_read", item=old).split("Refined by", 1)[1]


def test_a_note_grown_long_by_appends_is_told_one_thing_per_note(tool) -> None:
    note = ref(tool("hive_add", text="Batch 4 results\n\n" + "a row of numbers, " * 100, topic="runs/", source="our runs"))
    assert "one thing per note" not in tool("hive_edit", item=note, append="b row, " * 200)
    said = tool("hive_edit", item=note, append="c row, " * 300)
    assert f'one thing per note. A new result reads better in a note of its own, hive_add(text=TEXT, topic="runs/", based_on="{note}")' in said
    assert "one thing per note" not in tool("hive_edit", item=note, append="d row")


def test_a_measurement_as_a_source_is_said_never_watched(tool, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "batch4.jsonl").write_text('{"solved": true}\n')
    tool("hive_add", text="The plan of batch 4", topic="runs/", source="the person")
    watched = tool("hive_add", text="Batch 4 solved 22 of 22", topic="runs/", source="batch4.jsonl")
    said = tool("hive_add", text="Temperature 0 is faster", topic="runs/", source="run: the plan of batch 4, 22 runs in batch4.jsonl")
    assert "run: the plan of batch 4, 22 runs in batch4.jsonl" in tool("hive_read", item=ref(said))
    pinned = {n.title: bool(n.metadata.get("evidence_files")) or any(x.rel == "source" for x in n.links) for n in iter_nodes(tmp_path / "hive")}
    assert pinned["Batch 4 solved 22 of 22"] and not pinned["Temperature 0 is faster"]
    (tmp_path / "batch4.jsonl").write_text('{"solved": true}\n{"solved": false}\n')
    review = tool("hive_review")
    assert ref(watched) in review and ref(said) not in review
    assert "a source" in tool("hive_add", text="Run batch 5 at 0", topic="runs/", based_on="run: batch 4")


def test_a_page_read_and_named_as_its_source_is_a_finding_from_it(tool) -> None:
    todo = ref(tool("hive_add", url="https://example.com/limits", topic="infra/"))
    said = tool("hive_done", item=todo, result="The limit is 100 requests a minute", source="https://example.com/limits")
    assert said.startswith('Finding "The limit is 100 requests a minute"') and "example.com/limits" in said
    assert "Expected" not in tool("hive_read", item=todo)


def test_each_tool_says_what_it_is_for_and_each_parameter_what_it_takes(tmp_path: Path) -> None:
    """A client shows a tool's description and its parameters' own: short, and none left unsaid."""
    import asyncio

    init_hive(tmp_path / "h")
    for listed in (server.build(tmp_path / "h"), server.hub()):
        for found in asyncio.run(listed.list_tools()):
            said = found.model_dump(by_alias=True)
            assert len(said["description"]) <= 450 and "Args:" not in said["description"], found.name
            assert said["title"] == server.TITLES[found.name] and "format" not in said["inputSchema"]["properties"]
            unsaid = [n for n, p in said["inputSchema"]["properties"].items() if not p.get("description") or "title" in p]
            assert not unsaid, f"{found.name}: {unsaid}"


def test_a_note_with_a_source_and_what_it_rests_on_says_what_it_became(tool) -> None:
    protocol = ref(tool("hive_add", text="Runs are judged on time and tokens", topic="runs/", source="the person"))
    said = tool("hive_add", text="Temperature 0 is faster", topic="runs/", source="run: batch 4", based_on=protocol)
    note = ref(said)
    assert said.startswith("Decision") and f'If it is a finding: hive_edit(item="{note}", kind="finding")' in said
    said = tool("hive_add", text="Temperature 0.6 is faster", topic="runs/", source="run: batch 5", based_on=protocol, kind="finding")
    assert said.startswith("Finding") and "If it is a finding" not in said


def test_tags_come_off_with_remove_true(tool) -> None:
    note = ref(tool("hive_add", text="Rail pass bought", topic="trip/", source="receipt", tags="@sam @billing"))
    tool("hive_tag", item=note, tags="@billing", remove=True)
    assert "@sam" in tool("hive_read", item=note) and "@billing" not in tool("hive_read", item=note)
    said = tool("hive_batch", operations=[{"op": "tag", "args": {"item": note, "tags": "@sam", "remove": True}}])
    assert "in one commit" in said and "@sam" not in tool("hive_read", item=note)
