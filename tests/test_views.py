from pathlib import Path

import pytest

from hive.core.store import init_hive
from hive.model import verbs
from hive.views import check, context, home, item, page, where


@pytest.fixture
def trip(tmp_path: Path) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    verbs.edit(root, "trip/kyoto/", "Ryokan booked; Nara undecided")
    cheaper = verbs.add(root, "Kikunoya is 15k cheaper", topic="trip/kyoto/", sources=["booking"]).node
    verbs.add(root, "Ryokan Kikunoya, not the Hilton", topic="trip/kyoto/", reasons=[cheaper.address])
    verbs.add(root, "Nara or Uji on day 3?", topic="trip/kyoto/", tags=["@todo"])
    osaka = verbs.add(root, "Stay in Osaka?", topic="trip/kyoto/", tags=["@todo"]).node
    verbs.done(root, osaka.address, "45 min each way", ruled_out=True)
    verbs.add(root, url="https://example.com/nara.html", topic="trip/kyoto/")
    verbs.add(root, "Kaiseki on the 10th", topic="trip/kyoto/food/")
    verbs.edit(root, cheaper.address, "Kikunoya is 12k cheaper")
    return root


def labels(text: str) -> list[str]:
    return [row.split(" ")[0] for row in text.splitlines() if row and not row.startswith(" ")]


def test_a_topic_reads_in_the_order_to_act(trip: Path) -> None:
    text = page.topic_text(trip, "kyoto/")
    first, said, *_ = text.splitlines()
    assert first.startswith("trip/kyoto/ ") and "updated just now · " in first and first.endswith("changes since")
    assert said == "Ryokan booked; Nara undecided"
    assert labels(text)[-7:] == ["Needs", "To", "To", "Decisions", "Findings", "Ruled", "Topics"]
    assert "to check: Kikunoya is 12k cheaper changed" in text
    assert "✗ Stay in Osaka? " in text and "→ 45 min each way" in text
    assert "food/" in text and "(1)" in text
    verbs.add(trip, "Metric units", topic="trip/kyoto/", tags=["@pinned"])
    assert labels(page.topic_text(trip, "kyoto/"))[-8:-6] == ["Needs", "Pinned"]


def test_a_topic_says_where_it_stands_under_its_sentence_one_line_a_kind(trip: Path) -> None:
    verbs.add(trip, "Book the tea ceremony", topic="trip/kyoto/", tags=["@todo"])
    verbs.add(trip, "Gion is busiest 5-7pm", topic="trip/kyoto/", sources=["japan-guide"], trigger="claude-code/2.1")
    rows = page.topic_text(trip, "kyoto/").splitlines()[2:7]
    assert rows == ["✓ Decided    Ryokan Kikunoya, not the Hilton",
                    "○ Open       Book the tea ceremony   +2 more",
                    "! Changed    Ryokan Kikunoya, not the Hilton: Kikunoya is 12k cheaper changed",
                    "+ New        Gion is busiest 5-7pm, this week",
                    "Needs you    ! Ryokan Kikunoya, not the Hilton [" + rows[4].split("[")[1]]


def test_a_long_group_is_cut_but_ruled_out_never(tmp_path: Path) -> None:
    init_hive(tmp_path / "h")
    for n in range(12):
        verbs.add(tmp_path / "h", f"Lead number {n} about topic {n * 7}", topic="x/", tags=["@todo"], new=True)
    text = page.topic_text(tmp_path / "h", "x/")
    assert "+2 more: hive list x/ --all" in text
    assert "+2 more" not in page.build(tmp_path / "h", "x", whole=True).text()


def test_filters_pick_items_across_topics(trip: Path) -> None:
    text = page.build(trip, tags=["@todo"]).text()
    assert "Nara or Uji" in text and "· trip/kyoto/" in text and "Kikunoya" not in text


def test_where_we_are_says_what_needs_you_and_each_topic_from_its_items(trip: Path) -> None:
    verbs.add(trip, "Call the bank", tags=["@todo"])
    text = home.home(trip)
    first, *rows = text.splitlines()
    assert first.startswith("Where we are ") and first.endswith(where.today())
    assert rows[1:3] == ["Needs you · 1", "  ! Ryokan Kikunoya, not the Hilton   Kikunoya is 12k cheaper changed"]
    assert "Kyoto  " in text and "  Ryokan booked; Nara undecided" in text
    assert "  ✓ Ryokan Kikunoya, not the Hilton · ○ 2 open · ! 1 to check" in text
    assert rows[-1].startswith("Inbox · 1") and rows[-1].endswith("sort them: hive list inbox/")
    assert "This week" not in text  # all of it is the person's own: nothing to tell them


def test_nothing_needs_you_says_so_and_quiet_topics_fold(tmp_path: Path) -> None:
    root = tmp_path / "h"
    init_hive(root)
    for name in ("house/", "garden/", "car/"):
        verbs.add(root, f"Notes on the {name.strip('/')}", topic=name)
    verbs.add(root, "Paint the fence", topic="garden/", tags=["@todo"])
    rows = home.home(root).splitlines()
    assert rows[1] == "Nothing needs you"
    assert rows[3].startswith("Garden ") and rows[4] == "  ○ 1 open"
    assert rows[-1] == "2 quiet topics: house/, car/" or rows[-1] == "2 quiet topics: car/, house/"


def test_since_you_were_here_tells_what_others_did_and_your_decisions(trip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def at(when: str) -> None:
        for name in ("HIVE_NOW", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
            monkeypatch.setenv(name, when)

    monkeypatch.setenv("HIVE_TRIGGER", "human:you")
    at("2030-11-19T09:00:00Z")
    assert "Since you were here" not in home.home(trip, visit=True)  # a first visit: nothing to compare with
    at("2030-11-20T09:00:00Z")
    for n in range(3):
        verbs.add(trip, f"Gion finding {n}", topic="trip/kyoto/", sources=["japan-guide"], trigger="claude-code/2.1")
    verbs.done(trip, "Nara or Uji", "Uji, for the tea", reasons=["Gion finding 0"])
    verbs.add(trip, "My own note", topic="trip/")
    text = home.home(trip, visit=True)
    since = text.split("Since you were here · yesterday\n")[1].split("\n\n")[0].splitlines()
    assert since == ["  ✓ You decided: Uji, for the tea",
                     "  + claude-code added 3 findings in trip/"]
    assert "! 1 to check · + 3 new" in text
    at("2030-11-20T09:30:00Z")  # a reload: still compared with yesterday
    assert "Since you were here · yesterday" in home.home(trip, visit=True)
    monkeypatch.setenv("HIVE_TRIGGER", "claude-code/2.1")  # an agent reading the home records no visit
    assert "This week" in home.home(trip, visit=True)


def test_read_shows_what_it_rests_on_and_what_rests_on_it(trip: Path) -> None:
    text = item.item_text(trip, "Ryokan Kikunoya")
    assert "Decision in trip/kyoto/" in text
    assert "Kikunoya is 12k cheaper" in text and "· changed" in text
    assert "Ryokan Kikunoya" in item.item_text(trip, "12k cheaper").split("Used in")[1]


def test_review_needs_you_then_tidy_up_and_an_answer_clears_it(trip: Path) -> None:
    verbs.add(trip, "Book the tea ceremony", topic="trip/kyoto/", reasons=["Sam loves tea"])
    found = check.check(trip, diff=True)
    assert found.needs == 1 and "+Kikunoya is 12k cheaper" in found.text
    assert "Tidy up\n  · Sam loves tea" in found.text and "no source: 1 item rests on it" in found.text
    verbs.reviewed(trip, "Ryokan Kikunoya", "still cheaper")
    assert check.check(trip).needs == 0


def test_a_stale_item_is_to_refresh_until_reviewed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "h"
    init_hive(root)
    monkeypatch.setenv("HIVE_NOW", "2026-01-01T00:00:00Z")
    verbs.add(root, "Sam prefers a ryokan", topic="trip/", sources=["Sam"], duration="1w")
    monkeypatch.setenv("HIVE_NOW", "2026-02-01T00:00:00Z")
    assert "⏱ Sam prefers a ryokan" in check.check(root).text
    verbs.reviewed(root, "Sam prefers", "asked again")
    assert check.check(root).needs == 0


def test_context_ranks_what_it_keeps_and_names_what_it_cuts(trip: Path) -> None:
    verbs.add(trip, "Metric units", topic="trip/", tags=["@pinned"])
    full = context.context(trip, "kyoto/")
    assert "Pinned\n- Metric units" in full and "Findings" in full and "Other topics" in full
    assert "· trip/kyoto/" not in full  # the topic shown is not among the others
    small = context.context(trip, "kyoto/", budget=1400)
    assert "Needs you" in small and "Ruled out" in small and "Metric units" in small
    assert "Cut to fit: " in small and "hive context TOPIC/" in small
    home = context.context(trip)
    assert "Topics\n" in home and home.index("Needs you") < home.index("Topics")


def test_what_waits_is_named_when_one_or_two_and_counted_beyond() -> None:
    from hive.core.store import Node
    from hive.views.lines import Names

    names = Names([Node(address=f"t/{x}", title=x.capitalize(), content="") for x in ("hotels", "trains", "food")])
    assert page.waits_on(names, ["t/hotels"]) == " · Hotels waits on it"
    assert page.waits_on(names, ["t/hotels", "t/trains"]) == " · Hotels and Trains wait on it"
    assert page.waits_on(names, ["t/hotels", "t/trains", "t/food"]) == " · 3 more wait on it"
