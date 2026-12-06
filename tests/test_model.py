from pathlib import Path

import pytest

from hive.core.store import HiveError, init_hive, iter_nodes, load
from hive.model import items, places, verbs
from hive.tracking import deps
from hive.views import page


@pytest.fixture
def hive(tmp_path: Path) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    return root


def node(root: Path, title: str):
    return next(n for n in iter_nodes(root) if n.title == title)


def test_place_is_a_folder_and_new_places_are_announced(hive: Path) -> None:
    made = verbs.add(hive, "Two weeks in April", place="trip/")
    assert made.node.address.startswith("trip/")
    assert made.lines[0] == "New topic trip/"
    verbs.add(hive, "Ryokan near Gion", place="trip/kyoto/")
    assert places.all_places(iter_nodes(hive)) == ["trip", "trip/kyoto"]


def test_shortcuts_resolve_one_place_and_refuse_two(hive: Path) -> None:
    verbs.add(hive, "Ryokan near Gion", place="trip/kyoto/")
    verbs.add(hive, "Heat pump quotes", place="house/heating/")
    nodes = iter_nodes(hive)
    assert places.resolve(nodes, "t/k/").path == "trip/kyoto"
    assert places.resolve(nodes, "kyoto/").path == "trip/kyoto"
    verbs.add(hive, "Kyoto office", place="work/kyoto/")
    with pytest.raises(HiveError, match="matches 2 topics"):
        places.resolve(iter_nodes(hive), "kyoto/")


def test_a_near_miss_place_is_refused(hive: Path) -> None:
    verbs.add(hive, "Ryokan near Gion", place="trip/kyoto/")
    with pytest.raises(HiveError, match="did you mean trip/kyoto/"):
        verbs.add(hive, "Temples", place="trip/kyto/")


def test_no_place_goes_to_the_inbox(hive: Path) -> None:
    made = verbs.add(hive, "Tell the bank", tags=["@todo"])
    assert made.node.address.startswith("inbox/")
    assert items.kind(made.node) == items.TODO_KIND


def test_kinds_follow_links(hive: Path) -> None:
    finding = verbs.add(hive, "Gion is busiest 5-7pm", place="trip/", sources=["a colleague"]).node
    assert items.kind(finding) == items.FINDING
    decision = verbs.add(hive, "Visit Gion in the morning", place="trip/", reasons=[finding.address]).node
    assert items.kind(decision) == items.DECISION
    choice = verbs.add(hive, "Nara or Uji on day 3?", place="trip/", tags=["@todo"]).node
    assert items.kind(choice) == items.TODO_KIND
    follow = verbs.add(hive, "Book the morning tour", place="trip/", tags=["@todo"], reasons=[decision.address]).node
    verbs.done(hive, follow.address, "booked")
    assert items.kind(load(hive, follow.address)) == items.TODO_KIND
    verbs.done(hive, choice.address, "Nara", reasons=[finding.address])
    assert items.kind(load(hive, choice.address)) == items.DECIDED
    assert items.kind(verbs.add(hive, "Budget £6,000", place="trip/").node) == items.NOTE


def test_url_and_text_make_one_finding_from_the_url(hive: Path) -> None:
    made = verbs.add(hive, "Otter lists action items, not decisions", url="https://otter.ai", place="competitors/")
    assert items.kind(made.node) == items.FINDING and items.said_sources(made.node) == ["https://otter.ai"]
    assert len(iter_nodes(hive)) == 1 and "from otter.ai" in made.lines[-1].replace("source: ", "from ")


def test_a_url_alone_is_a_to_do_to_read_and_what_it_said_makes_it_a_finding(hive: Path) -> None:
    made = verbs.add(hive, url="https://granola.ai/pricing", place="competitors/").node
    assert made.title == "Read: granola.ai/pricing" and items.to_read(made, iter_nodes(hive))
    assert page.group_of(made, iter_nodes(hive)) == "To read"
    said = verbs.done(hive, "granola", "Granola lists decisions only on its team plan")
    after = load(hive, made.address)
    assert said.lines[0].startswith('Finding "Granola lists decisions') and after.metadata["handle"] == made.metadata["handle"]
    assert items.kind(after) == items.FINDING and items.said_sources(after) == ["https://granola.ai/pricing"]
    assert not items.is_todo(after) and "resource" not in after.metadata


def test_a_link_saved_before_still_reads_as_to_read_and_closes_into_a_finding(hive: Path) -> None:
    (hive / "old").mkdir()
    (hive / "old" / "otter.md").write_text("---\ntype: Link\ntitle: otter.ai\nresource: https://otter.ai\n"
                                           "x-hive-handle: 0a1b\n---\nhttps://otter.ai\n")
    old = load(hive, "old/otter")
    assert items.to_read(old, iter_nodes(hive)) and page.group_of(old, iter_nodes(hive)) == "To read"
    verbs.done(hive, "otter", "Otter lists action items")
    assert items.kind(load(hive, "old/otter")) == items.FINDING
    assert load(hive, "old/otter").frontmatter()["type"] == "Note"


def test_a_place_written_before_still_reads_and_a_new_one_is_a_topic(hive: Path) -> None:
    verbs.edit(hive, "trip/", "Two weeks in Japan")
    assert load(hive, places.page_address("trip")).frontmatter()["type"] == "Topic"
    path = hive / "trip" / "README.md"
    path.write_text(path.read_text().replace("type: Topic", "type: Place"))
    assert places.standing(hive, "trip") == "Two weeks in Japan" and places.all_places(iter_nodes(hive)) == ["trip"]


def test_states_are_set_by_commands_only(hive: Path) -> None:
    with pytest.raises(HiveError, match="set by hive done"):
        verbs.add(hive, "Booked", place="trip/", tags=["@done"])


def test_a_text_reason_becomes_a_note(hive: Path) -> None:
    made = verbs.add(hive, "Book a ryokan", place="trip/", reasons=["Sam wants a ryokan"])
    reason = node(hive, "Sam wants a ryokan")
    assert items.reasons(made.node) == [reason.address]
    assert any("(a new note" in line for line in made.lines)


def test_an_open_todo_is_refused_as_a_reason(hive: Path) -> None:
    verbs.add(hive, "Skip Hiroshima to save a day?", place="trip/", tags=["@todo"])
    with pytest.raises(HiveError, match="still open"):
        verbs.add(hive, "Itinerary", place="trip/", reasons=["skip hiroshima"])


def test_a_question_closed_with_a_reason_is_decided(hive: Path) -> None:
    verbs.add(hive, "Rail pass or single tickets?", place="trip/", tags=["@todo", "@rail"])
    verbs.add(hive, "Single tickets cost ¥51,000 each", place="trip/", tags=["@rail"], sources=["smartex fares"])
    made = verbs.done(hive, "rail pass", "Single tickets", reasons=["@rail"])
    assert made.lines[0].startswith("Decided")
    assert items.kind(made.node) == items.DECIDED
    assert [load(hive, a).title for a in items.reasons(made.node)] == ["Single tickets cost ¥51,000 each"]


def test_a_tag_reason_is_expanded_once(hive: Path) -> None:
    verbs.add(hive, "Grant pays £7,500", place="house/", tags=["@boiler"], sources=["gov.uk"])
    decision = verbs.add(hive, "Heat pump", place="house/", reasons=["@boiler"]).node
    verbs.add(hive, "Survey says 7.2 kW", place="house/", tags=["@boiler"], sources=["survey"])
    assert len(items.reasons(load(hive, decision.address))) == 1


def test_a_changed_reason_flags_what_rests_on_it(hive: Path) -> None:
    fact = verbs.add(hive, "We land at 18:40", place="trip/", sources=["booking"]).node
    plan = verbs.add(hive, "Train to Shinjuku", place="trip/", reasons=[fact.address]).node
    verbs.edit(hive, fact.address, "We land at 22:50")
    assert [d.state for d in deps.check(hive, load(hive, plan.address))] == [deps.STALE]


def test_a_note_as_source_is_tracked(hive: Path) -> None:
    mika = verbs.add(hive, "Last bus 23:30", place="tokyo/").node
    finding = verbs.add(hive, "We can take the bus", place="trip/", sources=[mika.address]).node
    verbs.edit(hive, mika.address, "Last bus 22:45")
    assert [d.state for d in deps.check(hive, load(hive, finding.address))] == [deps.STALE]


def test_a_short_repeat_is_refused_only_with_the_same_words(hive: Path) -> None:
    verbs.add(hive, "Book the hall", place="move/", tags=["@todo"])
    with pytest.raises(verbs.RepeatError, match="Book the hall"):
        verbs.add(hive, "book the halls", place="move/", tags=["@todo"])
    verbs.add(hive, "Book the van", place="move/", tags=["@todo"])


def test_replacing_needs_the_same_kind(hive: Path) -> None:
    fact = verbs.add(hive, "Fares rose in October", place="trip/", sources=["jr"]).node
    old = verbs.add(hive, "No rail pass", place="trip/", reasons=[fact.address]).node
    with pytest.raises(HiveError, match="give its links"):
        verbs.add(hive, "Rail pass after all", place="trip/", replaces=[old.address], new=True)
    new = verbs.add(hive, "Rail pass after all", place="trip/", reasons=[fact.address], replaces=[old.address],
                    new=True).node
    assert load(hive, old.address).metadata["superseded_by"] == new.address


def test_a_repeat_is_refused_and_corroborate_adds_a_source(hive: Path) -> None:
    verbs.add(hive, "A 14-day rail pass costs ¥80,000 per adult", place="trip/", sources=["jrp.net"])
    with pytest.raises(verbs.RepeatError):
        verbs.add(hive, "A 14-day rail pass costs ¥80,000 per adult since October", place="trip/")
    made = verbs.add(hive, "A 14-day rail pass costs ¥80,000 per adult", sources=["japan-guide"], also=True)
    assert items.said_sources(made.node) == ["jrp.net", "japan-guide"]


def test_reading_a_source_does_not_flag_what_was_found_in_it(hive: Path) -> None:
    verbs.add(hive, url="https://www.japan-guide.com/", place="trip/", title="japan-guide.com")
    verbs.add(hive, "A 7-day pass costs ¥50,000", place="trip/", sources=["japan-guide"])
    assert items.said_sources(load(hive, "trip/a-7-day-pass-costs-50-000")) == ["https://www.japan-guide.com/"]
    assert deps.check(hive, load(hive, "trip/a-7-day-pass-costs-50-000")) == []
    read = node(hive, "Read: japan-guide.com")
    assert items.is_done(read) and read.metadata["result"] == "found: A 7-day pass costs ¥50,000"  # a finding came from it


def test_for_writes_stale_after(hive: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_NOW", "2026-01-01T00:00:00Z")
    made = verbs.add(hive, "Sam prefers a ryokan", place="trip/", sources=["Sam"], duration="3m").node
    assert made.metadata["x-hive-for"] == "3m"
    assert not items.stale(made)
    assert items.stale(made, "2026-04-02T00:00:00Z")


def test_editing_a_place_writes_its_page(hive: Path) -> None:
    verbs.edit(hive, "trip/", "Two weeks in Japan")
    assert places.standing(hive, "trip") == "Two weeks in Japan"
    assert (hive / "trip" / "README.md").exists()


def test_a_reason_on_a_place_is_its_page(hive: Path) -> None:
    verbs.edit(hive, "trip/kyoto/", "Ryokan booked")
    plan = verbs.add(hive, "Day trip to Nara", place="trip/", reasons=["trip/kyoto/"]).node
    assert items.reasons(plan) == ["trip/kyoto/README"]


def test_moving_an_item_keeps_its_id_and_links(hive: Path) -> None:
    fact = verbs.add(hive, "Tell the bank", tags=["@todo"]).node
    plan = verbs.add(hive, "Pack", place="trip/", reasons=["Bank told"]).node
    handle = fact.metadata["handle"]
    moved = verbs.move(hive, fact.address, "trip/").moved[0]
    assert moved.address.startswith("trip/") and moved.metadata["handle"] == handle
    assert not (hive / "inbox").exists()
    assert load(hive, plan.address) is not None


def test_moving_a_place_takes_everything_and_merging_keeps_the_target_page(hive: Path) -> None:
    verbs.edit(hive, "trip/osaka/", "One night")
    verbs.add(hive, "Dotonbori at night", place="trip/osaka/")
    verbs.edit(hive, "trip/kansai/", "Kyoto and Osaka")
    verbs.move(hive, "trip/osaka/", "trip/kansai/")
    assert places.standing(hive, "trip/kansai") == "Kyoto and Osaka"
    titles = {n.title for n in iter_nodes(hive) if places.inside(n.address, "trip/kansai")}
    assert "Dotonbori at night" in titles
    assert any(t.startswith("Where things stood in trip/osaka/") for t in titles)
    assert "trip/osaka" not in places.all_places(iter_nodes(hive))


def test_renaming_a_place_keeps_what_rests_on_its_items_fresh(hive: Path) -> None:
    note = verbs.add(hive, "Last bus 23:30", place="research/tokyo/").node
    verbs.add(hive, "Take the bus", place="plans/", reasons=[note.address])
    verbs.add(hive, "Buses are cheap", place="plans/", sources=[note.address])
    verbs.move(hive, "research/", "findings/")
    found = [d.state for n in iter_nodes(hive) if n.address.startswith("plans/") for d in deps.check(hive, n)]
    assert found == ["fresh", "fresh"]


def test_tag_only_changes_tags(hive: Path) -> None:
    item = verbs.add(hive, "Skip Hiroshima?", place="trip/", tags=["@todo"]).node
    verbs.tag(hive, item.address, ["@ask-sam", "@pinned"])
    tagged = load(hive, item.address)
    assert items.tags(tagged) == ["ask-sam"] and tagged.pinned
    verbs.tag(hive, "@ask-sam", remove=["@ask-sam"])
    assert items.tags(load(hive, item.address)) == []
    with pytest.raises(HiveError, match="set by hive done"):
        verbs.tag(hive, item.address, ["@done"])


def test_dropping_a_place_with_items_needs_force(hive: Path) -> None:
    verbs.add(hive, "Dotonbori", place="trip/osaka/")
    with pytest.raises(HiveError, match="holds 1 item"):
        verbs.drop(hive, "trip/osaka/")
    verbs.drop(hive, "trip/osaka/", force=True)
    assert not (hive / "trip").exists()


def test_a_dead_end_needs_why(hive: Path) -> None:
    verbs.add(hive, "A day trip to Nara?", place="trip/", tags=["@todo"])
    with pytest.raises(HiveError, match="say why it is ruled out"):
        verbs.done(hive, "nara", dead_end=True)
    made = verbs.done(hive, "nara", "No free day", dead_end=True)
    assert made.lines[0].startswith("Ruled out") and items.is_dead_end(made.node)


def test_edit_source_adds_up(hive: Path) -> None:
    item = verbs.add(hive, "Out Sat 3 April", place="trip/", sources=["booking"]).node
    verbs.edit(hive, item.address, "Out Sun 4 April", sources=["Sky Airways email"])
    assert items.said_sources(load(hive, item.address)) == ["booking", "Sky Airways email"]


def test_a_file_outside_a_repository_is_kept_home_relative(hive: Path, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.views import item

    home = tmp_path / "home"
    (home / "Docs").mkdir(parents=True)
    (home / "Docs" / "quote.txt").write_text("Roof: £6,400\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HIVE_CACHE", str(tmp_path / "cache"))
    made = verbs.add(hive, "The roofer quoted £6,400", place="house/", sources=[str(home / "Docs" / "quote.txt")]).node
    assert items.said_sources(made) == ["~/Docs/quote.txt"]
    assert [d.state for d in deps.check(hive, made)] == [deps.FRESH]
    (home / "Docs" / "quote.txt").write_text("Roof: £7,100\n")
    assert [d.state for d in deps.check(hive, made)] == [deps.STALE]
    (home / "Docs" / "quote.txt").unlink()
    (home / "Docs").rmdir()
    assert deps.check(hive, made) == []
    assert "~/Docs/quote.txt (can't check here)" in item.item_text(hive, made.address)


def test_what_the_trip_walkthrough_found(hive: Path) -> None:
    page = verbs.add(hive, url="https://smart-ex.jp/en/", place="trip/", title="smartEX").node
    assert verbs.add(hive, url="https://smart-ex.jp/en/", place="trip/").lines[0].startswith("Already saved: Read: smartEX")
    verbs.add(hive, "smartEX sells seats a month ahead", place="trip/", sources=["smartex"])
    fares = verbs.add(hive, "Single tickets cost 51k", place="trip/", sources=["smartex"]).node
    assert items.said_sources(fares) == [page.metadata["resource"]]
    assert items.is_done(load(hive, page.address))  # findings came from it: read
    dates = verbs.add(hive, "Out Sat 3 April", place="trip/", title="Dates and flights", sources=["booking"]).node
    verbs.edit(hive, dates.address, "Out Sun 4 April")
    assert load(hive, dates.address).title == "Dates and flights"
    plan = verbs.add(hive, "Itinerary (draft): Tokyo first", place="trip/", title="Itinerary", reasons=["dates"]).node
    verbs.edit(hive, plan.address, "Itinerary (draft): Kyoto first")
    assert load(hive, plan.address).title == "Itinerary"
    note = verbs.add(hive, "Budget 6k", place="trip/").node
    assert verbs.edit(hive, note.address, "Budget 7k").node.title == "Budget 7k"


def test_a_person_s_review_verifies_what_an_agent_wrote(hive: Path) -> None:
    from hive.views import item

    verbs.add(hive, "The ferry runs every 20 min", place="trip/", sources=["timetable"], trigger="claude-code/2.1")
    verbs.add(hive, "Take the 9:20 boat", place="trip/", reasons=["ferry runs"], trigger="claude-code/2.1")
    assert "not checked" in item.item_text(hive, "ferry runs")
    verbs.reviewed(hive, "ferry runs", "checked the timetable", trigger="human:you")
    assert "not checked" not in item.item_text(hive, "ferry runs")
    verbs.edit(hive, "ferry runs", "The ferry runs every 30 min", trigger="human:you")
    verbs.reviewed(hive, "9:20 boat", "30 min still fits", trigger="claude-code/2.1")
    assert "not checked" in item.item_text(hive, "9:20 boat")
    verbs.reviewed(hive, "9:20 boat", "read it", trigger="human:you")
    assert "not checked" not in item.item_text(hive, "9:20 boat")


def test_a_tag_written_without_at_is_a_tag(hive: Path) -> None:
    (hive / "trip").mkdir()
    (hive / "trip" / "hand.md").write_text("---\ntype: Note\ntitle: Written by hand\ntags: [roof, '@sam']\n---\nHi\n")
    node = load(hive, "trip/hand")
    assert items.tags(node) == ["roof", "sam"] and node.links == []


def test_a_place_rests_on_reasons_and_is_reviewed(hive: Path) -> None:
    from hive.views import check

    verbs.add(hive, "Errors are JSON envelopes", place="tally/contract/", name="errors", sources=["spec"])
    verbs.add(hive, "Old notes", place="tally/api-notes/", sources=["x"])
    verbs.edit(hive, "tally/api/", "FastAPI service")
    assert places.page(hive, "tally/api") is not None
    verbs.link(hive, "tally/api/", "reason", ["errors"])
    verbs.edit(hive, "errors", "Errors are problem+json")
    assert "! tally/api/ " in check.check(hive).text
    verbs.reviewed(hive, "tally/api/", "moved to problem+json")
    assert "tally/api/" not in check.check(hive).text


def test_closing_a_to_do_to_read_writes_the_finding(hive: Path) -> None:
    verbs.add(hive, "Why keyset beats offset", url="https://use-the-index-luke.com/no-offset", place="t/",
              tags=["@todo"])
    verbs.done(hive, "keyset", "Keyset needs a unique indexed sort key.")
    found = [n for n in iter_nodes(hive) if items.kind(n) == items.FINDING]
    assert [n.title for n in found] == ["Keyset needs a unique indexed sort key."] and len(iter_nodes(hive)) == 1


def test_what_is_closed_does_not_need_you(hive: Path) -> None:
    from hive.views import check

    verbs.add(hive, "Limits are 100/min", place="api/", name="limits", sources=["spec"])
    verbs.add(hive, "Show the limit", place="api/", tags=["@todo"], reasons=["limits"])
    verbs.done(hive, "show the limit", "shipped")
    verbs.edit(hive, "limits", "Limits are 50/min")
    assert "Show the limit" not in check.check(hive).text


def test_replaces_never_matches_the_item_being_added(hive: Path) -> None:
    verbs.add(hive, "Swift Movers £850", place="move/", sources=["quote"])
    made = verbs.add(hive, "Quotes: Swift Movers £850, Box Co £900", place="move/", sources=["quote"],
                     replaces=["swift movers £850"], new=True)
    assert made.replaced and made.replaced[0].startswith("Swift Movers £850")
