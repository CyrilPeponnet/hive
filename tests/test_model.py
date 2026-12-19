from pathlib import Path

import pytest

from hive.core import git
from hive.core.store import HiveError, init_hive, iter_nodes, load
from hive.model import items, links, topics, verbs
from hive.tracking import deps
from hive.views import page


@pytest.fixture
def hive(tmp_path: Path) -> Path:
    root = tmp_path / "hive"
    init_hive(root)
    return root


def node(root: Path, title: str):
    return next(n for n in iter_nodes(root) if n.title == title)


def test_topic_is_a_folder_and_new_topics_are_announced(hive: Path) -> None:
    made = verbs.add(hive, "Two weeks in April", topic="trip/")
    assert made.node.address.startswith("trip/")
    assert made.lines[0] == "New topic trip/"
    verbs.add(hive, "Ryokan near Gion", topic="trip/kyoto/")
    assert topics.all_topics(iter_nodes(hive)) == ["trip", "trip/kyoto"]


def test_shortcuts_resolve_one_topic_and_refuse_two(hive: Path) -> None:
    verbs.add(hive, "Ryokan near Gion", topic="trip/kyoto/")
    verbs.add(hive, "Heat pump quotes", topic="house/heating/")
    nodes = iter_nodes(hive)
    assert topics.resolve(nodes, "t/k/").path == "trip/kyoto"
    assert topics.resolve(nodes, "kyoto/").path == "trip/kyoto"
    verbs.add(hive, "Kyoto office", topic="work/kyoto/")
    with pytest.raises(HiveError, match="matches 2 topics"):
        topics.resolve(iter_nodes(hive), "kyoto/")


def test_a_near_miss_topic_is_refused(hive: Path) -> None:
    verbs.add(hive, "Ryokan near Gion", topic="trip/kyoto/")
    with pytest.raises(HiveError, match="did you mean trip/kyoto/"):
        verbs.add(hive, "Temples", topic="trip/kyto/")


def test_no_topic_goes_to_the_inbox(hive: Path) -> None:
    made = verbs.add(hive, "Tell the bank", tags=["@todo"])
    assert made.node.address.startswith("inbox/")
    assert items.kind(made.node) == items.TODO_KIND


def test_kinds_follow_links(hive: Path) -> None:
    finding = verbs.add(hive, "Gion is busiest 5-7pm", topic="trip/", sources=["a colleague"]).node
    assert items.kind(finding) == items.FINDING
    decision = verbs.add(hive, "Visit Gion in the morning", topic="trip/", based_on=[finding.address]).node
    assert items.kind(decision) == items.DECISION
    choice = verbs.add(hive, "Nara or Uji on day 3?", topic="trip/", tags=["@todo"]).node
    assert items.kind(choice) == items.TODO_KIND
    follow = verbs.add(hive, "Book the morning tour", topic="trip/", tags=["@todo"], based_on=[decision.address]).node
    verbs.done(hive, follow.address, "booked")
    assert items.kind(load(hive, follow.address)) == items.TODO_KIND
    verbs.done(hive, choice.address, "Nara", based_on=[finding.address])
    assert items.kind(load(hive, choice.address)) == items.DECIDED
    assert items.kind(verbs.add(hive, "Budget £6,000", topic="trip/").node) == items.NOTE


def test_url_and_text_make_one_finding_from_the_url(hive: Path) -> None:
    made = verbs.add(hive, "Otter lists action items, not decisions", url="https://otter.ai", topic="competitors/")
    assert items.kind(made.node) == items.FINDING and items.said_sources(made.node) == ["https://otter.ai"]
    assert len(iter_nodes(hive)) == 1 and "from otter.ai" in made.lines[-1].replace("source: ", "from ")


def test_a_url_alone_is_a_to_do_to_read_and_what_it_said_makes_it_a_finding(hive: Path) -> None:
    made = verbs.add(hive, url="https://granola.ai/pricing", topic="competitors/").node
    assert made.title == "Read: granola.ai/pricing" and items.to_read(made)
    assert page.group_of(made, iter_nodes(hive)) == "To read"
    said = verbs.done(hive, "granola", "Granola lists decisions only on its team plan")
    after = load(hive, made.address)
    assert said.lines[0].startswith('Finding "Granola lists decisions') and after.metadata["handle"] == made.metadata["handle"]
    assert items.kind(after) == items.FINDING and items.said_sources(after) == ["https://granola.ai/pricing"]
    assert not items.is_todo(after) and "resource" not in after.metadata


def test_a_topic_page_is_written_as_a_topic(hive: Path) -> None:
    verbs.edit(hive, "trip/", "Two weeks in Japan")
    assert load(hive, topics.page_address("trip")).frontmatter()["type"] == "Topic"
    assert topics.summary(hive, "trip") == "Two weeks in Japan" and topics.all_topics(iter_nodes(hive)) == ["trip"]


def test_states_are_set_by_commands_only(hive: Path) -> None:
    with pytest.raises(HiveError, match="set by hive done"):
        verbs.add(hive, "Booked", topic="trip/", tags=["@done"])


def test_several_ids_in_one_based_on_are_each_read(hive: Path) -> None:
    one = verbs.add(hive, "Sam wants a ryokan", topic="trip/").node
    two = verbs.add(hive, "Kikunoya has a room on the 10th", topic="trip/").node
    ids = [f"[{n.metadata['handle']}]" for n in (one, two)]
    for given in (f"{ids[0]} {ids[1]}".replace("[", "").replace("]", ""), f"{ids[0]}, {ids[1]}"):
        made = verbs.add(hive, f"Book Kikunoya {given}", topic="trip/", based_on=[given], new=True).node
        assert sorted(items.based_on(made)) == sorted([one.address, two.address])


def test_a_based_on_that_names_no_note_is_refused_and_nothing_is_written(hive: Path) -> None:
    verbs.add(hive, "Sam wants a ryokan", topic="trip/")
    before = git.head(hive)
    with pytest.raises(HiveError, match="nothing matches 'Sam hates trains' to base it on"):
        verbs.add(hive, "Book a ryokan", topic="trip/", based_on=["Sam wants a ryokan", "Sam hates trains"])
    assert git.head(hive) == before and not git.dirty(hive)
    assert all(n.title != "Book a ryokan" and n.title != "Sam hates trains" for n in iter_nodes(hive))


def test_a_todo_based_on_notes_stays_a_todo_with_its_links(hive: Path) -> None:
    reason = verbs.add(hive, "Sam wants a ryokan", topic="trip/").node
    made = verbs.add(hive, "Book a ryokan", topic="trip/", tags=["@todo"], based_on=["Sam wants a ryokan"])
    assert items.kind(made.node) == items.TODO_KIND and items.based_on(made.node) == [reason.address]
    assert made.lines[-1].startswith('To do "Book a ryokan"')


def test_a_web_address_given_as_text_is_a_page_to_read(hive: Path) -> None:
    made = verbs.add(hive, " https://www.japan-guide.com/e/e2361.html ", topic="trip/")
    assert items.to_read(made.node) and made.node.metadata["resource"] == "https://www.japan-guide.com/e/e2361.html"


def test_a_long_todo_has_a_short_title_and_keeps_its_text(hive: Path) -> None:
    text = ("Book the four shinkansen legs on smartEX one month before each, Tokyo to Kyoto first, "
            "then Kyoto to Hiroshima, then back")
    made = verbs.add(hive, text, topic="trip/", tags=["@todo"])
    assert made.node.title == "Book the four shinkansen legs on smartEX one month before each, Tokyo to Kyoto…"
    assert made.node.content.strip() == text


def test_a_title_taken_from_a_heading_is_without_its_marks(hive: Path) -> None:
    made = verbs.add(hive, "## Getting around\n\n- JR Pass", topic="trip/")
    assert made.node.title == "Getting around" and made.node.content.startswith("## Getting around")
    assert verbs.add(hive, "#1 priority: the ryokan", topic="trip/").node.title == "#1 priority: the ryokan"


def test_an_open_todo_is_refused_as_a_reason(hive: Path) -> None:
    verbs.add(hive, "Skip Hiroshima to save a day?", topic="trip/", tags=["@todo"])
    with pytest.raises(HiveError, match="still open"):
        verbs.add(hive, "Itinerary", topic="trip/", based_on=["skip hiroshima"])


def test_a_question_closed_with_a_reason_is_decided(hive: Path) -> None:
    verbs.add(hive, "Rail pass or single tickets?", topic="trip/", tags=["@todo", "@rail"])
    verbs.add(hive, "Single tickets cost ¥51,000 each", topic="trip/", tags=["@rail"], sources=["smartex fares"])
    made = verbs.done(hive, "rail pass", "Single tickets", based_on=["@rail"])
    assert made.lines[0].startswith("Decided")
    assert items.kind(made.node) == items.DECIDED
    assert [load(hive, a).title for a in items.based_on(made.node)] == ["Single tickets cost ¥51,000 each"]


def test_a_tag_reason_is_expanded_once(hive: Path) -> None:
    verbs.add(hive, "Grant pays £7,500", topic="house/", tags=["@boiler"], sources=["gov.uk"])
    decision = verbs.add(hive, "Heat pump", topic="house/", based_on=["@boiler"]).node
    verbs.add(hive, "Survey says 7.2 kW", topic="house/", tags=["@boiler"], sources=["survey"])
    assert len(items.based_on(load(hive, decision.address))) == 1


def test_a_changed_reason_flags_what_rests_on_it(hive: Path) -> None:
    fact = verbs.add(hive, "We land at 18:40", topic="trip/", sources=["booking"]).node
    plan = verbs.add(hive, "Train to Shinjuku", topic="trip/", based_on=[fact.address]).node
    verbs.edit(hive, fact.address, "We land at 22:50")
    assert [d.state for d in deps.check(hive, load(hive, plan.address))] == [deps.CHANGED]


def test_a_new_title_flags_what_rests_on_it_and_shows_in_the_change(hive: Path) -> None:
    fact = verbs.add(hive, "The launch is on May 10", topic="launch/", sources=["plan"]).node
    plan = verbs.add(hive, "Send invitations on May 3", topic="launch/", based_on=[fact.address]).node
    verbs.edit(hive, fact.address, description="when we launch")  # not what it says
    assert [d.state for d in deps.check(hive, load(hive, plan.address))] == [deps.SAME]
    verbs.edit(hive, fact.address, title="The launch is on May 17")
    [dep] = deps.check(hive, load(hive, plan.address))
    assert dep.state == deps.CHANGED and "+# The launch is on May 17" in dep.diff


def test_a_note_as_source_is_tracked(hive: Path) -> None:
    mika = verbs.add(hive, "Last bus 23:30", topic="tokyo/").node
    finding = verbs.add(hive, "We can take the bus", topic="trip/", sources=[mika.address]).node
    verbs.edit(hive, mika.address, "Last bus 22:45")
    assert [d.state for d in deps.check(hive, load(hive, finding.address))] == [deps.CHANGED]


def test_a_short_repeat_is_refused_only_with_the_same_words(hive: Path) -> None:
    verbs.add(hive, "Book the hall", topic="move/", tags=["@todo"])
    with pytest.raises(verbs.RepeatError, match="Book the hall"):
        verbs.add(hive, "book the halls", topic="move/", tags=["@todo"])
    verbs.add(hive, "Book the van", topic="move/", tags=["@todo"])


def test_replacing_needs_the_same_kind(hive: Path) -> None:
    fact = verbs.add(hive, "Fares rose in October", topic="trip/", sources=["jr"]).node
    old = verbs.add(hive, "No rail pass", topic="trip/", based_on=[fact.address]).node
    with pytest.raises(HiveError, match="give its links"):
        verbs.add(hive, "Rail pass after all", topic="trip/", replaces=[old.address], new=True)
    new = verbs.add(hive, "Rail pass after all", topic="trip/", based_on=[fact.address], replaces=[old.address],
                    new=True).node
    assert load(hive, old.address).metadata["superseded_by"] == new.address


def test_a_replaced_note_moves_by_its_id(hive: Path) -> None:
    fact = verbs.add(hive, "Fares rose in October", topic="trip/", sources=["jr"]).node
    old = verbs.add(hive, "No rail pass", topic="trip/", based_on=[fact.address]).node
    verbs.add(hive, "Rail pass after all", topic="trip/", based_on=[fact.address], replaces=[old.address], new=True)
    handle = links.handles(iter_nodes(hive))[old.address]
    moved = verbs.move(hive, handle, "trip/rail/").moved[0]
    assert moved.address.startswith("trip/rail/") and links.handles(iter_nodes(hive))[moved.address] == handle


def test_a_replaced_note_can_be_retitled(hive: Path) -> None:
    fact = verbs.add(hive, "Fares rose in October", topic="trip/", sources=["jr"]).node
    old = verbs.add(hive, "No rail pass", topic="trip/", based_on=[fact.address]).node
    verbs.add(hive, "Rail pass after all", topic="trip/", based_on=[fact.address], replaces=[old.address], new=True)
    verbs.edit(hive, links.handles(iter_nodes(hive))[old.address], title="No rail pass (dropped)")
    assert load(hive, old.address).title == "No rail pass (dropped)"


def test_a_topic_from_the_top_is_that_path_not_a_deeper_one_of_its_name(hive: Path) -> None:
    verbs.add(hive, "Section one", topic="research/write-up/", sources=["doc"])
    with pytest.raises(HiveError, match=r"cannot move into itself \(a top-level topic: /write-up/\)"):
        verbs.move(hive, "research/write-up/", "write-up/")
    verbs.move(hive, "research/write-up/", "/write-up/")
    assert "write-up" in topics.all_topics(iter_nodes(hive))
    assert "research/write-up" not in topics.all_topics(iter_nodes(hive))
    assert topics.resolve(iter_nodes(hive), "/write-up/").path == "write-up"
    with pytest.raises(HiveError, match="no topic"):
        topics.resolve(iter_nodes(hive), "/up/")


def test_a_repeat_is_refused_and_corroborate_adds_a_source(hive: Path) -> None:
    verbs.add(hive, "A 14-day rail pass costs ¥80,000 per adult", topic="trip/", sources=["jrp.net"])
    with pytest.raises(verbs.RepeatError):
        verbs.add(hive, "A 14-day rail pass costs ¥80,000 per adult since October", topic="trip/")
    made = verbs.add(hive, "A 14-day rail pass costs ¥80,000 per adult", sources=["japan-guide"], also=True)
    assert items.said_sources(made.node) == ["jrp.net", "japan-guide"]


def test_reading_a_source_does_not_flag_what_was_found_in_it(hive: Path) -> None:
    verbs.add(hive, url="https://www.japan-guide.com/", topic="trip/", title="japan-guide.com")
    verbs.add(hive, "A 7-day pass costs ¥50,000", topic="trip/", sources=["japan-guide"])
    assert items.said_sources(load(hive, "trip/a-7-day-pass-costs-50-000")) == ["https://www.japan-guide.com/"]
    assert deps.check(hive, load(hive, "trip/a-7-day-pass-costs-50-000")) == []
    read = node(hive, "Read: japan-guide.com")
    assert items.is_done(read) and read.metadata["result"] == "found: A 7-day pass costs ¥50,000"  # a finding came from it


def test_remind_says_when_it_asks_again(hive: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_NOW", "2026-01-01T00:00:00Z")
    made = verbs.add(hive, "Sam prefers a ryokan", topic="trip/", sources=["Sam"], remind="3m").node
    assert made.metadata["x-hive-remind"] == "3m"
    assert not items.is_old(made)
    assert items.is_old(made, "2026-04-02T00:00:00Z")
    soon = verbs.add(hive, "The gate opens at nine", topic="trip/", sources=["Sam"], remind="30min").node
    assert soon.metadata["x-hive-remind-at"] == "2026-01-01T00:30:00Z"


def test_edit_for_sets_how_long_it_holds_from_now_and_nothing_resting_on_it_flags(hive: Path,
                                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIVE_NOW", "2026-01-01T00:00:00Z")
    sam = verbs.add(hive, "Sam prefers a ryokan", topic="trip/", sources=["Sam"], remind="1w").node
    plan = verbs.add(hive, "Book a ryokan in Kyoto", topic="trip/", based_on=[sam.address]).node
    monkeypatch.setenv("HIVE_NOW", "2026-02-01T00:00:00Z")
    assert items.is_old(load(hive, sam.address))
    verbs.edit(hive, sam.address, remind="3m")
    held = load(hive, sam.address)
    assert held.metadata["x-hive-remind"] == "3m" and not items.is_old(held) and items.is_old(held, "2026-05-02T00:00:00Z")
    assert {dep.state for dep in deps.check(hive, load(hive, plan.address))} == {deps.SAME}
    verbs.edit(hive, sam.address, remind="ever")
    assert "x-hive-remind-at" not in load(hive, sam.address).metadata


def test_editing_a_topic_writes_its_page(hive: Path) -> None:
    verbs.edit(hive, "trip/", "Two weeks in Japan")
    assert topics.summary(hive, "trip") == "Two weeks in Japan"
    assert (hive / "trip" / "README.md").exists()


def test_a_reason_on_a_topic_is_its_page(hive: Path) -> None:
    verbs.edit(hive, "trip/kyoto/", "Ryokan booked")
    plan = verbs.add(hive, "Day trip to Nara", topic="trip/", based_on=["trip/kyoto/"]).node
    assert items.based_on(plan) == ["trip/kyoto/README"]


def test_moving_an_item_keeps_its_id_and_links(hive: Path) -> None:
    fact = verbs.add(hive, "Tell the bank", tags=["@todo"]).node
    verbs.add(hive, "Bank told", topic="trip/")
    plan = verbs.add(hive, "Pack", topic="trip/", based_on=["Bank told"]).node
    handle = fact.metadata["handle"]
    moved = verbs.move(hive, fact.address, "trip/").moved[0]
    assert moved.address.startswith("trip/") and moved.metadata["handle"] == handle
    assert not (hive / "inbox").exists()
    assert load(hive, plan.address) is not None


def test_moving_a_topic_takes_everything_and_merging_keeps_the_target_page(hive: Path) -> None:
    verbs.edit(hive, "trip/osaka/", "One night")
    verbs.add(hive, "Dotonbori at night", topic="trip/osaka/")
    verbs.edit(hive, "trip/kansai/", "Kyoto and Osaka")
    verbs.move(hive, "trip/osaka/", "trip/kansai/")
    assert topics.summary(hive, "trip/kansai") == "Kyoto and Osaka"
    titles = {n.title for n in iter_nodes(hive) if topics.inside(n.address, "trip/kansai")}
    assert "Dotonbori at night" in titles
    assert any(t.startswith("The summary of trip/osaka/") for t in titles)
    assert "trip/osaka" not in topics.all_topics(iter_nodes(hive))


def test_renaming_a_topic_keeps_what_rests_on_its_items_fresh(hive: Path) -> None:
    note = verbs.add(hive, "Last bus 23:30", topic="research/tokyo/").node
    verbs.add(hive, "Take the bus", topic="plans/", based_on=[note.address])
    verbs.add(hive, "Buses are cheap", topic="plans/", sources=[note.address])
    verbs.move(hive, "research/", "findings/")
    found = [d.state for n in iter_nodes(hive) if n.address.startswith("plans/") for d in deps.check(hive, n)]
    assert found == ["same", "same"]


def test_tag_only_changes_tags(hive: Path) -> None:
    item = verbs.add(hive, "Skip Hiroshima?", topic="trip/", tags=["@todo"]).node
    verbs.tag(hive, item.address, ["@ask-sam", "@pinned"])
    tagged = load(hive, item.address)
    assert items.tags(tagged) == ["ask-sam"] and tagged.pinned
    verbs.tag(hive, "@ask-sam", remove=["@ask-sam"])
    assert items.tags(load(hive, item.address)) == []
    with pytest.raises(HiveError, match="set by hive done"):
        verbs.tag(hive, item.address, ["@done"])


def test_dropping_a_topic_with_items_needs_force(hive: Path) -> None:
    verbs.add(hive, "Dotonbori", topic="trip/osaka/")
    with pytest.raises(HiveError, match="holds 1 note"):
        verbs.delete(hive, "trip/osaka/")
    verbs.delete(hive, "trip/osaka/", force=True)
    assert not (hive / "trip").exists()


def test_a_ruled_out_needs_why(hive: Path) -> None:
    verbs.add(hive, "A day trip to Nara?", topic="trip/", tags=["@todo"])
    with pytest.raises(HiveError, match="say why it is ruled out"):
        verbs.done(hive, "nara", ruled_out=True)
    made = verbs.done(hive, "nara", "No free day", ruled_out=True)
    assert made.lines[0].startswith("Ruled out") and items.is_ruled_out(made.node)
    with pytest.raises(verbs.RepeatError, match="already ruled out → No free day"):
        verbs.add(hive, "A day trip to Nara", topic="trip/", tags=["@todo"])


def test_edit_source_adds_up(hive: Path) -> None:
    item = verbs.add(hive, "Out Sat 3 April", topic="trip/", sources=["booking"]).node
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
    made = verbs.add(hive, "The roofer quoted £6,400", topic="house/", sources=[str(home / "Docs" / "quote.txt")]).node
    assert items.said_sources(made) == ["~/Docs/quote.txt"]
    assert [d.state for d in deps.check(hive, made)] == [deps.SAME]
    (home / "Docs" / "quote.txt").write_text("Roof: £7,100\n")
    assert [d.state for d in deps.check(hive, made)] == [deps.CHANGED]
    (home / "Docs" / "quote.txt").unlink()
    (home / "Docs").rmdir()
    assert deps.check(hive, made) == []
    assert "~/Docs/quote.txt (can't check here)" in item.item_text(hive, made.address)


def test_the_same_page_is_saved_once_however_it_is_written(hive: Path) -> None:
    from hive.model.links import page_key

    assert page_key("https://www.example.com/a/?utm_source=x&id=2#top") == page_key("http://example.com/a?id=2")
    assert page_key("https://example.com/a?id=1") != page_key("https://example.com/a?id=2")
    page = verbs.add(hive, url="https://example.com/post?id=7&utm_source=feed", topic="reading/").node
    again = verbs.add(hive, "A post on caching, worth a read", url="https://www.example.com/post/?id=7",
                      topic="reading/", tags=["@todo"])
    assert again.lines[0].startswith("Already saved: ") and again.node.address == page.address
    assert page.metadata["resource"] == "https://example.com/post?id=7&utm_source=feed"  # as it was given
    other = verbs.add(hive, url="https://example.com/post?id=8", topic="reading/").node
    assert other.address != page.address
    assert verbs.add(hive, url="https://example.com/post?id=7", topic="reading/", new=True).node.address != page.address
    verbs.done(hive, other.address, "Caching halves the p95")  # read: now a finding from that page
    assert verbs.add(hive, url="https://example.com/post?id=8#intro", topic="reading/").node.address == other.address


def test_what_the_trip_walkthrough_found(hive: Path) -> None:
    page = verbs.add(hive, url="https://smart-ex.jp/en/", topic="trip/", title="smartEX").node
    assert verbs.add(hive, url="https://smart-ex.jp/en/", topic="trip/").lines[0].startswith("Already saved: Read: smartEX")
    verbs.add(hive, "smartEX sells seats a month ahead", topic="trip/", sources=["smartex"])
    fares = verbs.add(hive, "Single tickets cost 51k", topic="trip/", sources=["smartex"]).node
    assert items.said_sources(fares) == [page.metadata["resource"]]
    assert items.is_done(load(hive, page.address))  # findings came from it: read
    dates = verbs.add(hive, "Out Sat 3 April", topic="trip/", title="Dates and flights", sources=["booking"]).node
    verbs.edit(hive, dates.address, "Out Sun 4 April")
    assert load(hive, dates.address).title == "Dates and flights"
    plan = verbs.add(hive, "Itinerary (draft): Tokyo first", topic="trip/", title="Itinerary", based_on=["dates"]).node
    verbs.edit(hive, plan.address, "Itinerary (draft): Kyoto first")
    assert load(hive, plan.address).title == "Itinerary"
    note = verbs.add(hive, "Budget 6k", topic="trip/").node
    assert verbs.edit(hive, note.address, "Budget 7k").node.title == "Budget 7k"


def test_a_person_keeping_it_verifies_what_an_agent_wrote(hive: Path) -> None:
    from hive.views import item

    verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"], trigger="claude-code/2.1")
    verbs.add(hive, "Take the 9:20 boat", topic="trip/", based_on=["ferry runs"], trigger="claude-code/2.1")
    assert "New from" in item.item_text(hive, "ferry runs")
    verbs.keep(hive, "ferry runs", "checked the timetable", trigger="human:you")
    assert "New from" not in item.item_text(hive, "ferry runs")
    verbs.edit(hive, "ferry runs", "The ferry runs every 30 min", trigger="human:you")
    verbs.keep(hive, "9:20 boat", "30 min still fits", trigger="claude-code/2.1")
    assert "New from" in item.item_text(hive, "9:20 boat")
    verbs.keep(hive, "9:20 boat", "read it", trigger="human:you")
    assert "New from" not in item.item_text(hive, "9:20 boat")


def test_a_tag_written_without_at_is_a_tag(hive: Path) -> None:
    (hive / "trip").mkdir()
    (hive / "trip" / "hand.md").write_text("---\ntype: Note\ntitle: Written by hand\ntags: [roof, '@sam']\n---\nHi\n")
    node = load(hive, "trip/hand")
    assert items.tags(node) == ["roof", "sam"] and node.links == []


def test_a_topic_is_based_on_notes_and_is_kept(hive: Path) -> None:
    from hive.views import review

    verbs.add(hive, "Errors are JSON envelopes", topic="tally/contract/", name="errors", sources=["spec"])
    verbs.add(hive, "Old notes", topic="tally/api-notes/", sources=["x"])
    verbs.edit(hive, "tally/api/", "FastAPI service")
    assert topics.page(hive, "tally/api") is not None
    verbs.link(hive, "tally/api/", "based-on", ["errors"])
    verbs.edit(hive, "errors", "Errors are problem+json")
    assert "! tally/api/ " in review.listing(hive).text
    verbs.keep(hive, "tally/api/", "moved to problem+json")
    assert "tally/api/" not in review.listing(hive).text


def test_closing_a_to_do_to_read_writes_the_finding(hive: Path) -> None:
    verbs.add(hive, "Why keyset beats offset", url="https://use-the-index-luke.com/no-offset", topic="t/",
              tags=["@todo"])
    verbs.done(hive, "keyset", "Keyset needs a unique indexed sort key.")
    found = [n for n in iter_nodes(hive) if items.kind(n) == items.FINDING]
    assert [n.title for n in found] == ["Keyset needs a unique indexed sort key."] and len(iter_nodes(hive)) == 1


def test_what_is_closed_does_not_need_you(hive: Path) -> None:
    from hive.views import review

    verbs.add(hive, "Limits are 100/min", topic="api/", name="limits", sources=["spec"])
    verbs.add(hive, "Show the limit", topic="api/", tags=["@todo"], based_on=["limits"])
    verbs.done(hive, "show the limit", "shipped")
    verbs.edit(hive, "limits", "Limits are 50/min")
    assert "Show the limit" not in review.listing(hive).text


def test_replaces_never_matches_the_item_being_added(hive: Path) -> None:
    verbs.add(hive, "Swift Movers £850", topic="move/", sources=["quote"])
    made = verbs.add(hive, "Quotes: Swift Movers £850, Box Co £900", topic="move/", sources=["quote"],
                     replaces=["swift movers £850"], new=True)
    assert made.replaced and made.replaced[0].startswith("Swift Movers £850")


def test_what_it_replaces_is_never_where_it_comes_from(hive: Path) -> None:
    old = verbs.add(hive, "Sam prefers a ryokan.", topic="trip/", sources=["Sam"]).node.address
    made = verbs.add(hive, "Sam prefers a ryokan.", topic="trip/", sources=["Sam"], replaces=[old], remind="3m")
    assert made.sources == ["Sam"] and items.said_sources(made.node) == ["Sam"]
    assert not made.node.links


def test_keep_takes_an_optional_note_and_an_edit_of_one_to_review_keeps_it(hive: Path) -> None:
    from hive.tracking.review import CHANGED, review

    fact = verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    plan = verbs.add(hive, "Take the 9:20 boat", topic="trip/", based_on=[fact]).node.address
    other = verbs.add(hive, "Sit on the left", topic="trip/", based_on=[fact]).node.address
    seat = verbs.add(hive, "Book a seat on it", topic="trip/", based_on=[plan]).node.address
    verbs.edit(hive, fact, "The ferry runs every 30 min")
    assert review(hive).flagged(plan) == CHANGED
    assert verbs.keep(hive, other).lines[0].startswith('Kept "Sit on the left" · as they are now: The ferry runs every 30 min')
    said = verbs.edit(hive, plan, "Take the 9:30 boat")
    assert said.lines[0].startswith('Updated "Take the 9:30 boat" [') and said.lines[0].endswith(" · kept")
    assert not review(hive).flagged(plan) and review(hive).flagged(seat) == CHANGED  # the plan kept, not what is based on it
    assert verbs.edit(hive, plan, "Take the 9:40 boat").lines[0].startswith('Edited "Take the 9:40 boat"')


def test_an_appended_line_alone_leaves_it_to_review(hive: Path) -> None:
    from hive.tracking.review import CHANGED, review

    fact = verbs.add(hive, "The ferry runs every 20 min", topic="trip/", sources=["timetable"]).node.address
    plan = verbs.add(hive, "Take the 9:20 boat", topic="trip/", based_on=[fact]).node.address
    verbs.edit(hive, fact, "The ferry runs every 30 min")
    said = verbs.edit(hive, plan, append="2026-12-18: missed it once")
    assert said.lines[0].startswith('Edited "Take the 9:20 boat"') and not said.lines[0].endswith(" · kept")
    assert any(h.startswith("Still to review") for h in said.hints)
    assert review(hive).flagged(plan) == CHANGED


def test_a_move_and_an_edit_at_once_leave_one_note(hive: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each write verb looks its note up inside the lock: an edit cannot write back where a move just took it from."""
    import threading
    import time

    from hive.core.store import handles

    made = verbs.add(hive, "Fix the oplog window rule", tags=["@todo"], topic="data/").node
    ref = handles(iter_nodes(hive))[made.address]  # as an agent names it: the handle survives the move
    looked = verbs.iter_nodes

    def slow(root: Path) -> list:
        found = looked(root)
        time.sleep(0.3)  # the window between looking a note up and writing it back
        return found

    monkeypatch.setattr(verbs, "iter_nodes", slow)
    errors: list[BaseException] = []

    def run(verb) -> None:
        try:
            verb()
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    both = [threading.Thread(target=run, args=(lambda: verbs.move(hive, ref, "observability/"),)),
            threading.Thread(target=run, args=(lambda: verbs.edit(hive, ref, append="checked"),))]
    for thread in both:
        thread.start()
        time.sleep(0.05)
    for thread in both:
        thread.join()
    monkeypatch.setattr(verbs, "iter_nodes", looked)
    copies = [n for n in iter_nodes(hive) if n.title == "Fix the oplog window rule"]
    assert not errors
    assert len(copies) == 1 and copies[0].address.startswith("observability/") and "checked" in copies[0].content


def test_a_note_moved_meanwhile_is_not_written_back(hive: Path) -> None:
    made = verbs.add(hive, "Fix the oplog window rule", tags=["@todo"], topic="data/").node
    stale = load(hive, made.address)
    verbs.move(hive, made.address, "observability/")
    with pytest.raises(HiveError, match="moved or deleted while this ran"):
        verbs._unmoved(hive, stale)


def test_one_note_in_two_files_is_to_clean_up(hive: Path) -> None:
    from hive.views import review

    made = verbs.add(hive, "Fix the oplog window rule", tags=["@todo"], topic="data/").node
    path = hive / f"{made.address}.md"
    (hive / "observability").mkdir()
    (hive / "observability" / path.name).write_text(path.read_text())
    nodes = iter_nodes(hive)
    found = [c for c in review.cleanup(hive, nodes, review.review(hive, nodes)) if c.kind == "twice"]
    assert len(found) == 1 and found[0].count == 2 and "observability/" in found[0].said
