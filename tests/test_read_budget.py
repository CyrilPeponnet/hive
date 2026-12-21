"""hive_read within a budget: a long part cut around what says it, many notes in pages, each page whole."""

import json
import re
from pathlib import Path

import pytest

from hive.core.store import init_hive
from hive.mcp import server
from hive.model import verbs
from hive.views import inside, paged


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


def following(tool, said: str) -> dict[str, object] | None:
    """The call a page ends with, for the next page: its arguments, as an agent would give them back."""
    call = re.search(r"Next: hive_read\((.*?)\)\.[ )]", said)
    return {k: json.loads(v) for k, v in re.findall(r'(\w+)=("(?:[^"\\]|\\.)*"|\[[^\]]*\]|\w+)', call[1])} if call else None


def every_page(tool, **arguments: object) -> list[tuple[str, dict]]:
    """Each page, following the call each one ends with, to the last."""
    out = []
    while arguments is not None:
        reply = tool("hive_read", **arguments)
        out.append((str(reply), reply.json()))
        arguments = following(tool, str(reply))
        assert len(out) < 50
    return out


QUIET, GULLS = "The harbour is quiet in the morning. ", "The gulls sit on the posts. "


def test_a_long_passage_is_cut_around_what_says_it_keeping_its_heading_and_what_qualifies_it(root: Path, tool) -> None:
    text = (f"## Timetable\n{QUIET * 60}The first ferry leaves at seven. But it does not run on Sundays. {GULLS * 60}"
            "\n\nApplies when: the bay is calm.")
    note = verbs.add(root, text, title="Ferry times", topic="trip/", sources=["the port"]).node
    verbs.edit(root, note.address, "eight", find="seven", correct="the port moved it")
    reply = tool("hive_read", item=note.address, about="ferry")
    said, parts = str(reply), reply.json()["notes"][0]["parts"]
    assert len(said) <= inside.READ and len(parts[0]) <= inside.EXCERPT and parts[0].startswith("## Timetable\n…")
    assert "The first ferry leaves at eight. But it does not run on Sundays." in parts[0] and parts[0].endswith("…")
    assert "Applies when: the bay is calm." in said and 'Corrected ' in said and '"seven" → "eight" (the port moved it)' in said
    assert said.endswith("(Long parts are cut around what says it: full=true shows more of each; hive_read(item=ID) reads a note whole.)")
    assert said.index("Ferry times — Timetable [") < said.index("## Timetable")  # which note, then what it says
    more = tool("hive_read", item=note.address, about="ferry", full=True)
    longer = more.json()["notes"][0]["parts"][0]
    assert inside.EXCERPT < len(longer) <= inside.EXCERPT_FULL and longer.count("quiet") > parts[0].count("quiet")
    assert "full=true" not in str(more)


def test_code_a_list_and_a_table_keep_their_fences_lead_and_head(root: Path, tool) -> None:
    code = "```python\n" + "".join(f"value_{n} = {n}\n" for n in range(120)) + "retries = 3  # the ferry retries\n" + \
        "".join(f"after_{n} = {n}\n" for n in range(120)) + "```"
    listed = "Boats in the harbour:\n" + "".join(f"- Barge {n}: {GULLS * 2}\n" for n in range(30)) + \
        "- Passenger boats:\n  - The red launch\n  - The blue ferry, slow\n" + "".join(f"- Tug {n}: {GULLS * 2}\n" for n in range(30))
    table = "| Day | Boat |\n|---|---|\n" + "".join(f"| day {n} | barge |\n" for n in range(100)) + "| Sunday | ferry |"
    note = verbs.add(root, f"{code}\n\n{listed}\n\n{table}", title="Harbour", topic="trip/", sources=["the port"]).node
    parts = tool("hive_read", item=note.address, about="ferry").json()["notes"][0]["parts"]
    shown = "\n\n".join(parts)
    assert parts[0].startswith("```python\n…") and parts[0].endswith("…\n```") and "retries = 3  # the ferry retries" in parts[0]
    assert "after_0 = 0" in parts[0] and "value_119 = 119" in parts[0]  # what is nearest it
    assert "Boats in the harbour:\n…\n- Passenger boats:\n…\n  - The blue ferry, slow\n…" in shown and "Tug 3" not in shown
    assert "| Day | Boat |\n|---|---|\n| Sunday | ferry |" in shown and "day 5" not in shown
    assert all(len(part) <= inside.EXCERPT for part in parts)


def test_a_label_and_what_it_leads_to_are_one_excerpt_said_once(root: Path, tool) -> None:
    note = verbs.add(root, "Ferry times:\n\nThe ferry leaves at seven.\n\nThe ferry comes back at nine.", title="Times",
                     topic="trip/", sources=["the port"]).node
    reply = tool("hive_read", item=note.address, about="ferry")
    assert reply.json()["notes"][0]["parts"] == ["Ferry times:\n\nThe ferry leaves at seven.\n\nThe ferry comes back at nine."]
    assert str(reply).count("The ferry leaves at seven.") == 1 and "Page" not in str(reply) and "cut" not in str(reply)


def test_many_notes_come_in_pages_each_within_the_budget_and_none_left_out_or_twice(root: Path, tool) -> None:
    base = verbs.add(root, "The ferry fare is 300 yen.", topic="ref/", sources=["the port"]).node
    for n in range(30):
        verbs.add(root, f"Ferry {n}\n\nThe harbour ferry number {n} leaves at {n % 12 + 6}. {QUIET * 20}", topic="trip/",
                  sources=["timetable"], new=True)
    verbs.add(root, "\n\n".join(f"The ferry part {n}: {GULLS * 40}" for n in range(8)), title="Every crossing", topic="trip/",
              based_on=[base.address])
    verbs.edit(root, base.address, "The ferry fare is 400 yen.")  # what that one rests on changed
    pages = every_page(tool, item="trip/", about="ferry", diff=True)
    assert len(pages) > 3 and all(len(said) <= inside.READ for said, _ in pages)
    assert [data["page"] for _, data in pages] == list(range(1, len(pages) + 1)) and pages[-1][0].count("The last page.") == 1
    assert all(said.startswith("About ferry in trip/: 31 of 31 notes say it.") for said, _ in pages)
    shown = [(n["id"], part) for _, data in pages for n in data["notes"] for part in n["parts"]]
    assert len(shown) == len(set(shown)) == 30 + 8  # every part, once
    crossing = [(said, n) for said, data in pages for n in data["notes"] if n["title"] == "Every crossing"]
    assert len(crossing) > 1  # on two pages: on each, before its parts, which note it is, what changed and how
    for said, n in crossing:
        at = said.index(f"[{n['id']}]")
        assert said.index("! ", at) < said.index("-The ferry fare is 300 yen.", at) < said.index(n["parts"][0][:30], at)
    first = following(tool, pages[0][0])
    assert first == {"item": "trip/", "about": "ferry", "diff": True, "page": 2}
    assert str(tool("hive_read", item="trip/", about="ferry", diff=True, page=99)) == pages[-1][0]  # past the end: the last


def test_several_notes_are_read_whole_in_pages_a_long_one_going_on_and_the_missing_said_first(root: Path, tool) -> None:
    short = verbs.add(root, "The pass costs 80,000 yen", topic="trip/", sources=["smartex"]).node
    paragraphs = [f"Day {n}: {QUIET * 8}".strip() for n in range(60)]
    whole = verbs.add(root, "\n\n".join(paragraphs), title="The whole trip", topic="trip/", sources=["the plan"]).node
    other = verbs.add(root, "The ferry leaves at seven", topic="trip/", sources=["the port"]).node
    pages = every_page(tool, item=[short.address, whole.address, "fff9", other.address])
    assert len(pages) > 2 and all(len(said) <= inside.READ for said, _ in pages)
    assert all(said.startswith("Read 3 of 4. Missing: fff9.\n\n") for said, _ in pages)
    text = "\n".join(said for said, _ in pages)
    assert all(text.count(p) == 1 for p in paragraphs) and text.count("The pass costs 80,000 yen [") == 1
    assert "The whole trip [" in pages[1][0] and ", continued" in pages[1][0]  # which note it goes on with
    assert text.count("error: nothing matches 'fff9'") == 1 and "The ferry leaves at seven" in pages[-1][0]
    assert pages[0][1]["missing"] == ["fff9"] and pages[0][1]["pages"] == len(pages)


def test_one_note_read_whole_is_whole_however_long(root: Path, tool) -> None:
    note = verbs.add(root, QUIET * 500, title="Long", topic="trip/", sources=["a person"]).node
    said = str(tool("hive_read", item=note.address))
    assert len(said) > inside.READ_FULL and "Page" not in said and said.count("quiet") == 500


@pytest.mark.parametrize("room", [600, 1000, 1601, 2500, 6000])
def test_pages_hold_every_piece_once_within_their_room(room: int) -> None:
    def units() -> list[paged.Unit]:
        return [paged.Unit([f"Note {n}", "! to review"], [f"   part {n}.{p} " + "x" * (37 * (n + p) % 500) for p in range(n % 4 + 1)])
                for n in range(25)] + [paged.Unit([], ["y" * 3000])]

    seen, total = [], 0
    for page in range(1, 400):
        made = units()  # a piece too long for a page is split there, the same way each time
        done = paged.paged(made, room, page, ["About x in y/: 26 of 26 notes say it."], lambda at: f"hive_read(item=\"y/\", page={at})")
        assert len(done.text) <= room and (done.page == page or page > done.pages)
        if page > done.pages:
            break
        seen += [(u, p) for u, ps in done.shown for p in ps if u < 25]
        total = sum(len(u.pieces) for u in made[:-1])
        assert done.text.endswith(f"page={page + 1}).)" if page < done.pages else "The last page.)")
    assert len(seen) == len(set(seen)) == total


def _filled(kind: str, at: str) -> str:
    """A unit far too long for any excerpt, with the word searched at its beginning, middle or end."""
    words = ["alpha"] * 900
    words.insert({"beginning": 0, "middle": 450, "end": 900}[at], "critical_marker")
    if kind == "sentence":
        return " ".join(words) + "."
    if kind == "json":
        return "```json\n{" + ",".join(f'"k{n}":"{w}"' for n, w in enumerate(words)) + "}\n```"
    return "| Day | Notes |\n|---|---|\n| one | " + " ".join(words) + " |\n| two | short |"


@pytest.mark.parametrize("full", [False, True])
@pytest.mark.parametrize("at", ["beginning", "middle", "end"])
@pytest.mark.parametrize("kind", ["sentence", "json", "table"])
def test_a_unit_too_long_for_an_excerpt_is_cut_around_the_word_searched(root: Path, tool, kind: str, at: str, full: bool) -> None:
    note = verbs.add(root, _filled(kind, at), title="Long", topic="trip/", sources=["a log"]).node
    part = tool("hive_read", item=note.address, about="critical_marker", full=full).json()["notes"][0]["parts"][0]
    assert "critical_marker" in part and len(part) <= (inside.EXCERPT_FULL if full else inside.EXCERPT)
    assert part.count("…") == {"beginning": 1, "middle": 2, "end": 1}[at]  # where it is cut, said
    if kind == "sentence":  # cut between words
        assert set(part.replace("…", " ").replace(".", " ").split()) == {"alpha", "critical_marker"}
    if kind == "json":  # between items, in its fences
        assert part.startswith("```json\n") and part.endswith("\n```")
        assert all(re.fullmatch(r'"k\d+":"(alpha|critical_marker)"', item.strip(" {}…")) for item in part[8:-4].split(",") if item.strip(" {}…"))
    if kind == "table":  # its head, and the cell that names the row
        assert part.startswith("| Day | Notes |\n|---|---|\n| one | ") and "short" not in part


def test_a_word_that_qualifies_the_match_is_kept_when_there_is_room_for_both(root: Path, tool) -> None:
    text = "alpha " * 450 + "the critical_marker holds " + "beta " * 240 + "but not on Sundays " + "gamma " * 450
    note = verbs.add(root, text, title="Long", topic="trip/", sources=["a log"]).node
    part = tool("hive_read", item=note.address, about="critical_marker").json()["notes"][0]["parts"][0]
    assert "the critical_marker holds" in part and "but not on Sundays" in part and len(part) <= inside.EXCERPT


def test_a_dense_block_costs_what_fits_not_every_match_times_every_distance(root: Path, tool) -> None:
    import time
    import tracemalloc

    base = verbs.add(root, "The ferry fare is 300 yen.", topic="ref/", sources=["the port"]).node
    text = "The ferry 0 leaves at seven. It does not run on Sundays. " + " ".join(f"The ferry {n} leaves at seven." for n in range(1, 5000))
    note = verbs.add(root, text, title="Every ferry", topic="trip/", based_on=[base.address]).node
    verbs.edit(root, base.address, "The ferry fare is 400 yen.")
    tracemalloc.start()
    started = time.perf_counter()
    said = str(tool("hive_read", item=note.address, about="ferry"))
    took, peak = time.perf_counter() - started, tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert took < 5 and peak < 50_000_000  # was 39 s and 415 MB for 3,000 matching sentences
    assert len(said) <= inside.READ and said.index("! ") < said.index("The ferry 0 leaves at seven. It does not run on Sundays.")
    dense = "\n".join(f"- ferry {n}" for n in range(5000))
    assert len(inside._trim(f"Ferries:\n{dense}", "ferry", inside.EXCERPT)[0]) <= inside.EXCERPT
