"""What a read finds, without a model: for each thing an answer must keep (a table's value, a qualifier, a condition,
a correction, a contradiction, a stale warning, a replacement, a value in code, a list's item, a note deep in a topic),
whether a read of parts says it, in how many calls and characters across pages, beside reading the note whole and a
search. HIVE_RETRIEVAL_OUT=FILE writes the numbers there."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from test_read_budget import following

from hive.core.store import handles, init_hive, iter_nodes
from hive.mcp import server
from hive.model import verbs
from hive.views import inside

PROSE = ["The streets are quiet before eight.", "Most shops open at ten.", "Rain is common in June.",
         "The river walk is flat and shaded.", "Buses take cards and cash.", "Signs are in two languages."]


def prose(sentences: int, start: int = 0) -> str:
    return " ".join(PROSE[(start + n) % len(PROSE)] for n in range(sentences))


@dataclass
class Case:
    name: str
    place: str  # what is read: a note's address or a topic
    about: str  # the words of a read of parts
    asked: str  # the question of a search
    gold: list[str]  # what the answer must say
    diff: bool = False
    limit: bool = False  # a known limit: reported, not asserted
    found: dict[str, object] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)  # of a topic: its notes, each read whole for the baseline


def hive(root: Path) -> list[Case]:  # noqa: PLR0915 - one hive, a case at a time
    def add(text: str, topic: str, **kw: object):  # noqa: ANN202 - new: the cases share their filler, not a repeat
        return verbs.add(root, text, topic=topic, sources=kw.pop("sources", ["a guide"]), new=True, **kw).node  # type: ignore[arg-type]

    cases = []
    rows = "".join(f"| {day} | {boat} | {300 + 10 * n} yen |\n" for n, (day, boat) in enumerate(
        (d, b) for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday") for b in ("barge", "launch", "tug", "skiff")))
    fares = add(f"{prose(8)}\n\n| Day | Boat | Fare |\n|---|---|---|\n{rows * 3}| Sunday | ferry | 450 yen |", "fares/", title="Boat fares")
    cases.append(Case("table value", fares.address, "Sunday ferry", "ferry fare on Sunday", ["| Sunday | ferry | 450 yen |", "| Day | Boat | Fare |"]))
    bus = add(f"{prose(40)} The night bus runs every 20 minutes. Not when it snows: then it runs hourly. {prose(40, 3)}", "transit/",
              title="Night bus")
    cases.append(Case("qualifier beside", bus.address, "night bus", "how often the night bus runs",
                      ["The night bus runs every 20 minutes.", "Not when it snows: then it runs hourly."]))
    museum = add(f"{prose(30)} The museum pass costs 2,000 yen. {prose(30, 2)}\n\n{prose(20, 4)}\n\nApplies when: the museum pass is bought online.",
                 "museums/", title="Museum pass")
    cases.append(Case("condition", museum.address, "museum pass", "what the museum pass costs",
                      ["The museum pass costs 2,000 yen.", "Applies when: the museum pass is bought online."]))
    castle = add(f"The castle opens at nine. {prose(50)}", "sights/", title="Castle hours")
    verbs.edit(root, castle.address, "ten", find="nine", correct="the site changed")
    cases.append(Case("correction", castle.address, "castle", "when the castle opens", ["The castle opens at ten.", '"nine" → "ten" (the site changed)']))
    early, late = add("The ryokan check-in is at 15:00.", "stay/"), add("The ryokan check-in is at 16:00.", "stay/", sources=["a call"])
    verbs.link(root, late.address, "contradicts", [early.address])
    cases.append(Case("contradiction", early.address, "ryokan check-in", "ryokan check-in time",
                      ["The ryokan check-in is at 15:00.", "Contradicts", "16:00"]))
    price = add("The rail pass costs 50,000 yen.", "rail/")
    buy = add(f"Buy the rail pass at the airport. {prose(30)}", "rail/", based_on=[price.address], sources=None)
    verbs.edit(root, price.address, "The rail pass costs 55,000 yen.")
    cases.append(Case("stale, with its diff", buy.address, "rail pass airport", "where to buy the rail pass",
                      ["! ", "changed", "-The rail pass costs 50,000 yen.", "+The rail pass costs 55,000 yen.", "Buy the rail pass at the airport."], diff=True))
    kyo = add("Hotel Kyo is booked for the first night.", "stay/")
    add("Hotel Sora is booked for the first night.", "stay/", replaces=[kyo.address])
    cases.append(Case("replaced", kyo.address, "hotel booked", "which hotel is booked", ["Replaced by", "Hotel Sora"]))
    config = "```toml\n" + "".join(f"option_{n} = {n}\n" for n in range(150)) + "max_retries = 7  # the booking API\n" + \
        "".join(f"later_{n} = {n}\n" for n in range(150)) + "```"
    booking = add(f"The booking client settings:\n\n{config}", "booking/", title="Booking client")
    cases.append(Case("value in code", booking.address, "max_retries", "booking API retries", ["max_retries = 7  # the booking API", "```toml"]))
    items = "".join(f"- Walk {n}: {prose(3, n)}\n" for n in range(40))
    days = add(f"Plans for the week:\n{items}- Day trips:\n  - Nara deer park, closes at 17:00\n  - Uji tea houses\n{items}", "plans/", title="Week plans")
    cases.append(Case("list item", days.address, "Nara", "when the Nara deer park closes",
                      ["Plans for the week:", "- Day trips:", "Nara deer park, closes at 17:00"]))
    for n in range(30):
        fact = "The Kinkaku-ji temple is covered in gold leaf." if n == 4 else f"Temple {n} has a quiet garden."
        add(f"{fact} {prose(25, n)} The temple visit takes an hour.", "temples/", title=f"Temple {n}")
    cases.append(Case("deep in a topic", "temples/", "temple", "which temple is covered in gold leaf",
                      ["The Kinkaku-ji temple is covered in gold leaf."]))
    onsen = add(f"The onsen is open late. {prose(80)} Except on Tuesdays, when it closes at six.", "baths/", title="Onsen")
    cases.append(Case("qualifier far away", onsen.address, "onsen", "when the onsen is open", ["The onsen is open late.", "Except on Tuesdays"],
                      limit=True))
    return cases


def measure(tool, case: Case, names: dict[str, str]) -> dict[str, object]:
    """Each way of reading: whether all of the case's gold is said, in how many calls and characters."""
    ref = case.place if case.place.endswith("/") else names[case.place]

    def paged(**args: object) -> dict[str, object]:
        said, calls, largest = "", 0, 0
        asked: dict[str, object] | None = {"item": ref, "about": case.about, "diff": case.diff, **args}
        while asked is not None and not all(g in said for g in case.gold):
            page = str(tool("hive_read", **asked))
            said, calls, largest = said + page, calls + 1, max(largest, len(page))
            asked = following(tool, page)
        return {"found": all(g in said for g in case.gold), "calls": calls, "chars": len(said), "largest": largest}

    whole = [str(tool("hive_read", item=r, diff=case.diff)) for r in ([names[a] for a in case.notes] or [ref])]
    searched = str(tool("hive_context", about=case.asked))
    return {"read": paged(), "full": paged(full=True),
            "whole": {"found": all(any(g in w for w in whole) for g in case.gold), "calls": len(whole), "chars": sum(map(len, whole))},
            "search": {"found": all(g in searched for g in case.gold), "calls": 1, "chars": len(searched)}}


@pytest.fixture(scope="module")
def measured(tmp_path_factory: pytest.TempPathFactory) -> list[Case]:
    monkey = pytest.MonkeyPatch()
    folder = tmp_path_factory.mktemp("retrieval")
    for key, value in {"HIVE_CONFIG": folder / "hives.yaml", "HIVE_CACHE": folder / "cache", "HOME": folder / "home"}.items():
        monkey.setenv(key, str(value))
    monkey.chdir(folder)
    root = folder / "trip"
    init_hive(root)
    cases = hive(root)
    found, names = server.tools(root), handles(iter_nodes(root))
    tool = lambda name, /, **arguments: found[name][0](**arguments)  # noqa: E731
    for case in cases:
        case.notes = [n.address for n in iter_nodes(root) if case.place.endswith("/") and n.address.startswith(case.place) and n.kind != "topic"]
        case.found = measure(tool, case, names)
    if out := os.environ.get("HIVE_RETRIEVAL_OUT"):
        Path(out).write_text(json.dumps({c.name: {**c.found, "limit": c.limit} for c in cases}, indent=1))
    yield cases
    monkey.undo()


def test_a_read_of_parts_says_what_an_answer_must_keep_within_its_budget(measured: list[Case]) -> None:
    for case in measured:
        read, full, whole = case.found["read"], case.found["full"], case.found["whole"]
        assert whole["found"], case.name  # the case is sound: a whole read says it
        assert read["largest"] <= inside.READ and full["largest"] <= inside.READ_FULL, case.name  # type: ignore[operator]
        if not case.limit:
            assert read["found"] and full["found"], case.name
    deep = next(c for c in measured if c.name == "deep in a topic").found
    assert deep["read"]["calls"] > 1 and deep["read"]["found"]  # type: ignore[index]  # on a later page, and the calls lead there


def test_a_qualifier_far_from_the_match_is_a_known_limit_that_full_reaches(measured: list[Case]) -> None:
    far = next(c for c in measured if c.name == "qualifier far away").found
    assert not far["read"]["found"] and far["full"]["found"]  # type: ignore[index]
