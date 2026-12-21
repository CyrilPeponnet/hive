from pathlib import Path

import pytest

from hive.core.store import init_hive, iter_nodes
from hive.model import items, verbs
from hive.views import context, home, item, page, review, where


@pytest.fixture
def trip(tmp_path: Path) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    verbs.edit(root, "trip/kyoto/", "Ryokan booked; Nara undecided")
    cheaper = verbs.add(root, "Kikunoya is 15k cheaper", topic="trip/kyoto/", sources=["booking"]).node
    verbs.add(root, "Ryokan Kikunoya, not the Hilton", topic="trip/kyoto/", based_on=[cheaper.address])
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
    assert first.startswith("trip/kyoto/ ") and first.endswith("updated just now")
    assert said == "Ryokan booked; Nara undecided"
    assert labels(text)[-7:] == ["To", "To", "To", "Decisions", "Findings", "Ruled", "Topics"]
    assert "\nTo review    ! Ryokan Kikunoya" in text
    assert "source changed: Kikunoya is 12k cheaper" in text
    assert "✗ Stay in Osaka? " in text and "→ 45 min each way" in text
    assert "food/" in text and "(1)" in text
    verbs.add(trip, "Metric units", topic="trip/kyoto/", tags=["@pinned"])
    assert labels(page.topic_text(trip, "kyoto/"))[-8:-6] == ["To", "Pinned"]


def test_a_topic_says_where_it_stands_under_its_sentence_one_line_a_kind(trip: Path) -> None:
    verbs.add(trip, "Book the tea ceremony", topic="trip/kyoto/", tags=["@todo"])
    verbs.add(trip, "Gion is busiest 5-7pm", topic="trip/kyoto/", sources=["japan-guide"], trigger="claude-code/2.1")
    rows = page.topic_text(trip, "kyoto/").splitlines()[2:7]
    assert rows == ["✓ Decided    Ryokan Kikunoya, not the Hilton",
                    "○ To do      Book the tea ceremony   +2 more",
                    "! Source changed Ryokan Kikunoya, not the Hilton: Kikunoya is 12k cheaper",
                    "+ New        Gion is busiest 5-7pm, this week",
                    "To review    ! Ryokan Kikunoya, not the Hilton [" + rows[4].split("[")[1]]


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


def test_where_we_are_says_what_is_to_review_and_each_topic_from_its_items(trip: Path) -> None:
    verbs.add(trip, "Call the bank", tags=["@todo"])
    text = home.home(trip)
    first, *rows = text.splitlines()
    assert first.startswith("Home ") and first.endswith(where.today())
    assert rows[1:3] == ["To review · 1", "  ! Ryokan Kikunoya, not the Hilton   source changed: Kikunoya is 12k cheaper"]
    assert "Kyoto  " in text and "  Ryokan booked; Nara undecided" in text
    assert "  ✓ Ryokan Kikunoya, not the Hilton · ○ 2 open · ! 1 to review" in text
    assert rows[-1].startswith("Inbox · 1") and rows[-1].endswith("sort them: hive list inbox/")
    assert "This week" not in text  # all of it is the person's own: nothing to tell them


def test_all_up_to_date_says_so_and_quiet_topics_fold(tmp_path: Path) -> None:
    root = tmp_path / "h"
    init_hive(root)
    for name in ("house/", "garden/", "car/"):
        verbs.add(root, f"Notes on the {name.strip('/')}", topic=name)
    verbs.add(root, "Paint the fence", topic="garden/", tags=["@todo"])
    rows = home.home(root).splitlines()
    assert rows[1] == "Nothing waiting for review"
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
    verbs.done(trip, "Nara or Uji", "Uji, for the tea", based_on=["Gion finding 0"])
    verbs.add(trip, "My own note", topic="trip/")
    text = home.home(trip, visit=True)
    since = text.split("Since you were here · yesterday\n")[1].split("\n\n")[0].splitlines()
    assert since == ["  ✓ You decided: Uji, for the tea",
                     "  + Claude Code added 3 findings in trip/"]
    assert "! 1 to review · + 3 new" in text
    at("2030-11-20T09:30:00Z")  # a reload: still compared with yesterday
    assert "Since you were here · yesterday" in home.home(trip, visit=True)
    monkeypatch.setenv("HIVE_TRIGGER", "claude-code/2.1")  # an agent reading the home records no visit
    home.home(trip, visit=True)
    monkeypatch.setenv("HIVE_TRIGGER", "human:you")
    assert "Since you were here · yesterday" in home.home(trip, visit=True)


def test_an_agent_is_told_what_came_after_its_own_last_change_by_id(trip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HIVE_NOW", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
        monkeypatch.setenv(name, "2030-11-20T09:00:00Z")
    verbs.add(trip, "Gion is busiest 5-7pm", topic="trip/kyoto/", sources=["japan-guide"], trigger="claude-code/2.1")
    for name in ("HIVE_NOW", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
        monkeypatch.setenv(name, "2030-11-21T09:00:00Z")
    verbs.done(trip, "Nara or Uji", "Uji, for the tea", trigger="human:you")
    text = context.context(trip, me="claude-code/2.2")
    since = text.split("Since your last change here · yesterday\n")[1].split("\n\n")[0].splitlines()
    assert len(since) == 1 and since[0].startswith("  ✓ ") and since[0].endswith("finished “Nara or Uji on day 3?”: Uji, for the tea ["
                                                                               + since[0].rsplit("[", 1)[1])
    assert "      rests on it: " not in text  # the decision is the one to review: nothing else rests on it
    assert "  next: Read: example.com/nara.html [" in text


def test_read_shows_what_it_is_based_on_and_what_uses_it(trip: Path) -> None:
    text = item.item_text(trip, "Ryokan Kikunoya")
    assert "Decision in trip/kyoto/" in text
    assert "Based on     Kikunoya is 12k cheaper" in text and "· changed" in text
    assert "Ryokan Kikunoya" in item.item_text(trip, "12k cheaper").split("Used by")[1]


def test_review_lists_what_is_to_review_then_what_to_clean_up_and_keep_clears_it(trip: Path) -> None:
    verbs.add(trip, "Sam loves tea", topic="trip/kyoto/")
    verbs.add(trip, "Book the tea ceremony", topic="trip/kyoto/", based_on=["Sam loves tea"])
    found = review.listing(trip, diff=True)
    assert found.count == 1 and "+Kikunoya is 12k cheaper" in found.text
    assert found.text.startswith("To review · 1\n  ! Ryokan Kikunoya, not the Hilton [")
    assert "Clean up\n  · Sam loves tea" in found.text and "source unknown · 1 note based on it" in found.text
    verbs.keep(trip, "Ryokan Kikunoya", "still cheaper")
    assert review.listing(trip).count == 0


def test_an_item_getting_old_is_to_review_until_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "h"
    init_hive(root)
    monkeypatch.setenv("HIVE_NOW", "2026-01-01T00:00:00Z")
    verbs.add(root, "Sam prefers a ryokan", topic="trip/", sources=["Sam"], remind="1w")
    monkeypatch.setenv("HIVE_NOW", "2026-02-01T00:00:00Z")
    assert "⏱ Sam prefers a ryokan [" in review.listing(root).text and "getting old: written 1 month ago" in review.listing(root).text
    verbs.keep(root, "Sam prefers", "asked again")
    assert review.listing(root).count == 0


def test_context_ranks_what_it_keeps_and_names_what_it_cuts(trip: Path) -> None:
    verbs.add(trip, "Metric units", topic="trip/", tags=["@pinned"])
    full = context.context(trip, "kyoto/")
    assert "Pinned: every agent sees these\n- Metric units" in full and "Findings" in full and "Other topics" in full
    assert "· trip/kyoto/" not in full  # the topic shown is not among the others
    small = context.context(trip, "kyoto/", budget=1400)
    assert "To review" in small and "Ruled out" in small and "Metric units" in small
    assert "Cut to fit: " in small and "hive_context(topic=TOPIC/)" in small
    home = context.context(trip)
    assert "Topics\n" in home and home.index("To review") < home.index("Topics")


def test_context_about_shows_what_a_decision_is_based_on_and_what_changed(trip: Path) -> None:
    old = verbs.add(trip, "Book the Hilton in Kyoto", topic="trip/kyoto/").node
    verbs.add(trip, "Book the Kikunoya ryokan in Kyoto", topic="trip/kyoto/", replaces=[old.address])
    about = context.context(trip, about="Why the ryokan?").split("About Why the ryokan?\n")[1].split("\n\n")[0]
    decision, why, evidence = about.splitlines()[:3]
    assert why == "      to review, do not build on it yet: source changed: Kikunoya is 12k cheaper"
    assert decision.startswith("! Ryokan Kikunoya, not the Hilton") and "←" not in decision
    assert evidence.startswith("      based on: Kikunoya is 12k cheaper [") and evidence.endswith(" · changed")
    assert "\nBook the Hilton" not in about and "      replaces: Book the Hilton in Kyoto [" in about  # history, said as such


@pytest.fixture
def lab(tmp_path: Path) -> Path:
    """A hive about Hive: its common words are in every note, and the note asked about is one of many."""
    root = tmp_path / "lab"
    init_hive(root)
    body = ("HarnessKG (arXiv 2612.19018)\n\nA memory written for one task, searched against a frozen executor.\n\n"
            "What Hive can use: keep whole blocks, never cut mid-way.\n\nThe searches ran three times each, on one machine. " + "Each run was timed. " * 30 + "\n\n"
            "Not for: stale notes; it says nothing on dependencies.")
    verbs.add(root, body, topic="papers/", sources=["https://arxiv.org/html/2612.19018v1"], name="kg")
    for n, said in enumerate(("keeps its notes in git", "adopts what a session found", "can quote a note as data",
                              "adopts one batch per change", "can serve several people")):
        verbs.add(root, f"Hive {said}, and what Hive can do from it is written here {n}", topic="design/", new=True, sources=["x"])
    found = verbs.add(root, "Agents lost what they knew between sessions", topic="design/", sources=["log"]).node
    verbs.add(root, "Knowledge goes across sessions and agents (D58)", topic="design/", based_on=[found.address], name="d58")
    for n in range(4):
        verbs.add(root, f"Test {n} (D58): check D58 with {n + 2} agents, D58 says how", topic="work/", tags=["@todo"], new=True)
    return root


def asked(root: Path, about: str, budget: int = 2400) -> list[str]:
    """The titles an answer gives, best first."""
    text = context.context(root, about=about, budget=budget)
    assert len(text) <= budget
    return [row for row in text.split(f"About {about}\n")[1].split("\n\n")[0].splitlines() if not row.startswith(" ")]


@pytest.mark.parametrize(("about", "first"), [
    ("HarnessKG", "HarnessKG"),
    ("What is HarnessKG and what can Hive adopt from it?", "HarnessKG"),
    ("HarnessKG graph evolution memory and its implications for agent knowledge reuse", "HarnessKG"),
    ("D58", "Knowledge goes across"),
    ("What did we decide in D58 and why?", "Knowledge goes across"),
    ("Test 3", "○ Test 3"),
    ("What is Test 3 about?", "○ Test 3"),
])
def test_a_question_finds_the_note_it_names_not_the_ones_that_share_its_common_words(lab: Path, about: str, first: str) -> None:
    for budget in (600, 2400, 16_000):
        assert asked(lab, about, budget)[0].startswith(first)


def test_an_id_inside_a_question_finds_its_note(lab: Path) -> None:
    handle = next(n for n in iter_nodes(lab) if n.address == "design/d58").metadata["handle"]
    assert asked(lab, f"why [{handle}] and what does Hive adopt")[0].startswith("Knowledge goes across")


def test_a_larger_budget_says_more_of_what_was_asked(lab: Path) -> None:
    small, large = (context.context(lab, about="What is HarnessKG?", budget=b) for b in (700, 4000))
    assert "A memory written for one task" in small and "Not for: stale notes" in small  # when it holds, before details
    assert 'shown in part: hive_context(about="What is HarnessKG?", full=true) shows more, hive_read(item=ID' in small
    assert "budget" not in small and "shown in part" not in large.split("Hive ")[0]  # no parameter an agent does not have
    assert small.count("Each run was timed") < 10 < large.count("Each run was timed") == 30 and "source: https://arxiv.org" in large


def test_an_empty_hive_asked_about_something_says_nothing_is_about_it(tmp_path: Path) -> None:
    init_hive(tmp_path / "h")
    said = context.context(tmp_path / "h", about="stale memory")
    assert said.startswith('Nothing in this hive is about "stale memory"') and "Hive is a memory" not in said


def test_a_description_that_only_says_the_title_again_is_not_shown_beside_it(trip: Path) -> None:
    same = verbs.add(trip, "Staleness: a finding knows its source changed", topic="trip/", sources=["a"],
                     description="Staleness: a finding knows when its evidence changed").node
    other = verbs.add(trip, "Memory in 2026's benchmarks: small gains", topic="trip/", sources=["b"],
                      description="A few points of tasks solved at best, and harm when misapplied").node
    assert items.headline(same) == "" and items.headline(other) == "A few points of tasks solved at best, and harm when misapplied"


def test_nothing_found_is_said_and_only_common_words_is_nothing(lab: Path) -> None:
    for about in ("zzqx", "Hive zzqx frobnicate"):
        text = context.context(lab, about=about)
        assert text.startswith(f'Nothing in this hive is about "{about}"') and "Topics" not in text


def test_an_agent_is_shown_what_changed_before_and_after(trip: Path) -> None:
    rows = context.context(trip).splitlines()
    at = next(i for i, row in enumerate(rows) if "Ryokan Kikunoya, not the Hilton" in row and row.startswith("  ! "))
    assert rows[at + 1:at + 3] == ["      was: Kikunoya is 15k cheaper", "      now: Kikunoya is 12k cheaper"]


def test_every_budget_is_kept_and_what_is_to_review_is_the_last_to_go(trip: Path) -> None:
    verbs.add(trip, "Metric units", topic="trip/", tags=["@pinned"])
    for budget in (200, 300, 600, 900, 1400, 3000):
        text = context.context(trip, "kyoto/", budget=budget)
        assert len(text) <= budget
        assert "To review · 1" in text or budget < 300
        assert len(context.context(trip, about="the ryokan", budget=budget)) <= budget
    warned = context.context(trip, about="Ryokan Kikunoya, not the Hilton", budget=420)
    assert "do not build on it yet" in warned


def test_what_contradicts_a_note_or_was_ruled_out_beside_it_comes_with_it(trip: Path) -> None:
    rail = verbs.add(trip, "The rail pass pays off over 14 days", topic="trip/", sources=["jrp"]).node
    verbs.add(trip, "Buy the rail pass", topic="trip/", based_on=[rail.address])
    lead = verbs.add(trip, "Rent a car instead?", topic="trip/", tags=["@todo"], based_on=[rail.address]).node
    verbs.done(trip, lead.address, "no parking in Kyoto", ruled_out=True)
    other = verbs.add(trip, "Single tickets are cheaper on our route", topic="trip/", sources=["hyperdia"]).node
    verbs.link(trip, other.address, "contradicts", [rail.address])
    assert "ruled out: Rent a car instead?" in context.context(trip, about="Buy the rail pass")
    assert "→ no parking in Kyoto" in context.context(trip, about="Buy the rail pass")
    for about in ("rail pass pays off", "Single tickets are cheaper"):
        assert "      contradicts: " in context.context(trip, about=about)
    assert "Contradicts  The rail pass pays off" in item.item_text(trip, other.address)
    assert "Contradicts  Single tickets are cheaper" in item.item_text(trip, rail.address)
    assert review.listing(trip).count == 1  # a contradiction is shown, never flagged by itself


def test_a_note_names_what_may_be_related_only_when_asked(trip: Path) -> None:
    verbs.add(trip, "Kikunoya ryokan serves kaiseki dinners", topic="trip/food/")
    verbs.add(trip, "Ferries to Shodoshima leave at 8:00", topic="trip/")
    plain = item.item_text(trip, "Kikunoya is 12k cheaper")
    asked = item.item_text(trip, "Kikunoya is 12k cheaper", related_too=True)
    assert "Potentially related" not in plain and asked.startswith(plain)
    related = asked.split("Potentially related")[1]
    assert "Kikunoya ryokan serves kaiseki" in related
    assert "Ryokan Kikunoya, not the Hilton" not in related and "Ferries" not in related  # linked already; unrelated


def test_what_comes_after_is_named_when_one_or_two_and_counted_beyond() -> None:
    from hive.core.store import Node
    from hive.views.lines import Names

    names = Names([Node(address=f"t/{x}", title=x.capitalize(), content="") for x in ("hotels", "trains", "food")])
    assert page.after_it(names, ["t/hotels"]) == " · Hotels after it"
    assert page.after_it(names, ["t/hotels", "t/trains"]) == " · Hotels and Trains after it"
    assert page.after_it(names, ["t/hotels", "t/trains", "t/food"]) == " · 3 more after it"


def _where(root: Path) -> where.Where:
    return home.look(root)


def test_one_change_is_one_entry_with_all_it_affects_and_what_it_changed(trip: Path) -> None:
    verbs.add(trip, "Book Kikunoya for 3 nights", topic="trip/kyoto/", tags=["@todo"], based_on=["12k cheaper"])
    verbs.add(trip, "Kyoto costs 40k a night", topic="trip/kyoto/", based_on=["12k cheaper"])
    verbs.edit(trip, "12k cheaper", "Kikunoya is 10k cheaper")
    (entry,) = _where(trip).review
    assert entry.what.startswith("Kikunoya is 10k cheaper") and entry.concern == "decision"
    titles = [n.title for n in iter_nodes(trip) if n.address in entry.affects]
    assert sorted(titles) == ["Book Kikunoya for 3 nights", "Kyoto costs 40k a night", "Ryokan Kikunoya, not the Hilton"]
    assert entry.now == "Kikunoya is 10k cheaper" and entry.was in ("Kikunoya is 12k cheaper", "Kikunoya is 15k cheaper")


def test_what_a_decision_rests_on_comes_before_what_open_work_or_nothing_rests_on(trip: Path) -> None:
    tip = verbs.add(trip, "The Gion walk takes 2h", topic="trip/kyoto/", sources=["guide"]).node
    verbs.add(trip, "Plan the Gion walk", topic="trip/kyoto/", tags=["@todo"], based_on=[tip.address])
    lone = verbs.add(trip, "Tea is 3k", topic="trip/kyoto/", sources=["menu"]).node
    verbs.add(trip, "Tea budget noted", topic="trip/kyoto/", sources=[lone.address])
    verbs.edit(trip, tip.address, "The Gion walk takes 3h")
    verbs.edit(trip, lone.address, "Tea is 4k")
    assert [e.concern for e in _where(trip).review] == ["decision", "open", "check"]


def test_what_came_of_the_work_leads_with_what_was_recorded(trip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_TRIGGER", "human:you")
    agent = "claude-code/2.1"
    task = verbs.add(trip, "Compare the ferry companies", topic="trip/", tags=["@todo"], trigger=agent).node
    verbs.add(trip, "Jet ferries take 2h", topic="trip/", sources=["timetable"], trigger=agent)
    verbs.done(trip, task.address, "Jet ferries: cheapest and fastest", trigger=agent)
    lead = verbs.add(trip, "Fly to Hiroshima?", topic="trip/", tags=["@todo"], trigger=agent).node
    verbs.done(trip, lead.address, "no direct flight", ruled_out=True, trigger=agent)
    changes = _where(trip).changes
    assert [c.action for c in changes][:2] == ["closed", "ruled out"] and changes[-1].action == "added"
    assert changes[0].text == "Claude Code finished “Compare the ferry companies”: Jet ferries: cheapest and fastest"
    assert changes[0].result == "Jet ferries: cheapest and fastest" and changes[0].items == [task.address]
    assert changes[1].text == "Claude Code ruled out “Fly to Hiroshima?”: no direct flight"
    (added,) = [c for c in changes if c.who == agent and c.action == "added"]
    assert added.text == "Claude Code added “Jet ferries take 2h” in trip/" and added.outcome is False


def test_a_topic_says_what_is_next_and_comes_first_when_it_needs_you(trip: Path) -> None:
    verbs.add(trip, "Pack the car", topic="move/", tags=["@todo"])
    found = {s.path: s for s in _where(trip).topics + _where(trip).quiet}
    kyoto = found["trip/kyoto"]
    assert kyoto.next is not None and kyoto.next.title == "Nara or Uji on day 3?"
    assert kyoto.rank == 0
    assert found["move"].rank == 2 and [s.path for s in _where(trip).topics].index("trip/kyoto") < \
        [s.path for s in _where(trip).topics].index("move")


def test_a_change_seen_by_two_notes_is_shown_once():
    seen = "@@ -1 +1 @@\n-Saturday\n+Sunday"
    one, two = f"--- a @ v1\n+++ a @ v3\n{seen}", f"--- a @ v2\n+++ a @ v3\n{seen}"
    assert page._once([one, "", two, "--- b\n+++ b\n@@ -2 +2 @@\n-x\n+y"]) == [one, "--- b\n+++ b\n@@ -2 +2 @@\n-x\n+y"]
