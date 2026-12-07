from pathlib import Path

import pytest

from hive.core.store import init_hive
from hive.model import verbs
from hive.views import check, context, home, item, page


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
    assert text.splitlines()[0].startswith("trip/kyoto/ — Ryokan booked; Nara undecided")
    assert labels(text)[1:] == ["Needs", "To", "To", "Decisions", "Findings", "Ruled", "Topics"]
    assert "to check: Kikunoya is 12k cheaper changed" in text
    assert "✗ Stay in Osaka? " in text and "→ 45 min each way" in text
    assert "food/" in text and "(1)" in text
    verbs.add(trip, "Metric units", topic="trip/kyoto/", tags=["@pinned"])
    assert labels(page.topic_text(trip, "kyoto/"))[1:3] == ["Needs", "Pinned"]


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


def test_home_says_what_needs_you_and_what_to_continue(trip: Path) -> None:
    verbs.add(trip, "Call the bank", tags=["@todo"])
    text = home.home(trip)
    assert labels(text) == ["Needs", "Continue", "Recent"]
    assert "○ 1 in inbox" in text
    assert "trip/" in text and "1 to do" in text
    assert "Added Call the bank" in text


def test_read_shows_what_it_rests_on_and_what_rests_on_it(trip: Path) -> None:
    text = item.item_text(trip, "Ryokan Kikunoya")
    assert "Decision in trip/kyoto/" in text
    assert "Kikunoya is 12k cheaper" in text and "· changed" in text
    assert "Ryokan Kikunoya" in item.item_text(trip, "12k cheaper").split("Used in")[1]


def test_review_needs_you_then_tidy_up_and_an_answer_clears_it(trip: Path) -> None:
    verbs.add(trip, "Book the tea ceremony", topic="trip/kyoto/", reasons=["Sam loves tea"])
    found = check.check(trip, diff=True)
    assert found.needs == 1 and "+Kikunoya is 12k cheaper" in found.text
    assert "Tidy up\n  · Sam loves tea" in found.text and "no source: relied on by 1" in found.text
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


def test_context_cuts_from_the_bottom_and_names_the_cut(trip: Path) -> None:
    verbs.add(trip, "Metric units", topic="trip/", tags=["@pinned"])
    full = context.context(trip, "kyoto/")
    assert "Pinned\n- Metric units" in full and "Findings" in full
    small = context.context(trip, "kyoto/", budget=700)
    assert "Needs you" in small and "Ruled out" in small and "Found " not in small
    assert "Cut to fit: " in small and "Topics: hive list trip/kyoto/" in small


def test_what_waits_is_named_when_one_or_two_and_counted_beyond() -> None:
    from hive.core.store import Node
    from hive.views.lines import Names

    names = Names([Node(address=f"t/{x}", title=x.capitalize(), content="") for x in ("hotels", "trains", "food")])
    assert page.waits_on(names, ["t/hotels"]) == " · Hotels waits on it"
    assert page.waits_on(names, ["t/hotels", "t/trains"]) == " · Hotels and Trains wait on it"
    assert page.waits_on(names, ["t/hotels", "t/trains", "t/food"]) == " · 3 more wait on it"
