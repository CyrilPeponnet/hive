"""hive.core.merge: the three-way rules, key class by key class, and the driver as git runs it."""

import itertools
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from hive.core import merge, sync
from hive.core.frontmatter import parse_node
from hive.core.merge import CONFLICT, MISSING, OTHER, RECORD, Merge, merge_body, merge_texts
from hive.core.store import Node
from hive.core.sync import problems_in

T1, T2, T3 = "2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z", "2026-12-03T10:00:00Z"


def meta(b: dict, o: dict, t: dict) -> tuple[dict, list]:
    job = Merge()
    return job.mapping(b, o, t, ()), job.conflicts


def file(fm: dict | None, body: str = "Text\n") -> str:
    return merge.dump(fm, body) if fm else body


def merged(b: str, o: str, t: str) -> tuple[dict, str, list]:
    text, records = merge_texts(b, o, t)
    assert not problems_in("x.md", text)
    fm, body = parse_node(text)
    return fm, body, records


def both_ways(b: str, o: str, t: str) -> tuple[tuple[dict, str, list], tuple[dict, str, list]]:
    return merged(b, o, t), merged(b, t, o)


# --- scalars: every combination ----------------------------------------------

#: one side's state of a key: as the base has it, removed, or set to one of two values
STATES = ("same", "removed", "x", "y")
SCALARS = ["type", "title", "description", "resource", "status", "superseded_by", "x-unknown"]


def _side(base: Any, state: str) -> Any:
    return {"same": base, "removed": MISSING, "x": "value x", "y": "value y"}[state]


@pytest.mark.parametrize("key", SCALARS)
@pytest.mark.parametrize("had", [True, False], ids=["in-base", "added"])
@pytest.mark.parametrize(("mine", "yours"), list(itertools.product(STATES, STATES)))
def test_a_scalar_takes_the_change_and_records_a_clash(key: str, had: bool, mine: str, yours: str) -> None:
    base = "value b" if had else MISSING
    if not had and "removed" in (mine, yours):
        pytest.skip("nothing to remove")
    o, t = _side(base, mine), _side(base, yours)
    b_d, o_d, t_d = ({} if v is MISSING else {key: v} for v in (base, o, t))
    out, conflicts = meta(b_d, o_d, t_d)
    got = out.get(key, MISSING)
    if o == t:
        assert got == o and not conflicts
    elif o == base:
        assert got == t and not conflicts
    elif t == base:
        assert got == o and not conflicts
    elif MISSING in (o, t):  # removed against changed: the change
        assert got == (t if o is MISSING else o) and not conflicts
    else:
        assert got == o
        assert conflicts == [{"key": key, "kept": o, "other": t}]


def test_a_clash_tags_the_item_and_records_both_values() -> None:
    b = file({"type": "Note", "title": "Boat"})
    fm, _, records = merged(b, file({"type": "Note", "title": "Ferry"}), file({"type": "Note", "title": "Bus"}))
    assert fm["title"] == "Ferry" and CONFLICT in fm["tags"]
    assert fm[RECORD] == [{"key": "title", "kept": "Ferry", "other": "Bus"}] and records


def test_timestamps_take_the_later_whatever_the_key() -> None:
    out, conflicts = meta({"updated": T1}, {"updated": T2}, {"updated": T3})
    assert out["updated"] == T3 and not conflicts
    out, _ = meta({"updated": T1}, {"updated": T3}, {"updated": T2})
    assert out["updated"] == T3


def test_handle_and_version_are_the_same_on_every_clone() -> None:
    for o, t in (("ab12", "cd34"), ("cd34", "ab12")):
        out, conflicts = meta({}, {"x-hive-handle": o}, {"x-hive-handle": t})
        assert out["x-hive-handle"] == "ab12" and not conflicts
    out, _ = meta({"okf_version": "0.3"}, {"okf_version": "0.10"}, {"okf_version": "0.4"})
    assert out["okf_version"] == "0.10"


# --- tags --------------------------------------------------------------------

TAGS = ["@pinned", "@done", "@urgent", "@ruled-out", "@decided", "plain"]


def _expected_tags(b: set, o: set, t: set) -> set:
    return (o | t) - ((b - o) | (b - t))


def test_tags_every_combination_of_small_sets() -> None:
    pool = TAGS[:4]
    subsets = [set(c) for n in range(len(pool) + 1) for c in itertools.combinations(pool, n)]
    for b, o, t in itertools.product(subsets, repeat=3):
        out, conflicts = meta({"tags": sorted(b)} if b else {}, {"tags": sorted(o)} if o else {},
                              {"tags": sorted(t)} if t else {})
        assert not conflicts
        want = _expected_tags(b, o, t)
        got = out.get("tags", [])
        assert set(got) == want, (b, o, t)
        if o != t and o != b and t != b:
            assert got == merge.sort_tags(list(want))  # as hive writes them, the same both ways


def test_tags_as_hive_writes_them_quoted_and_in_order() -> None:
    b = file({"type": "To-do", "title": "Bank", "tags": ["@urgent"]})
    o = file({"type": "To-do", "title": "Bank", "tags": ["@done", "@urgent"]})
    t = file({"type": "To-do", "title": "Bank", "tags": ["@pinned", "@urgent", "@zebra"]})
    (fo, _, _), (ft, _, _) = both_ways(b, o, t)
    assert fo["tags"] == ft["tags"] == ["@pinned", "@done", "@urgent", "@zebra"]
    assert "- '@pinned'" in merge_texts(b, o, t)[0]


def test_tags_compare_without_case_or_spaces() -> None:
    out, _ = meta({"tags": ["@Urgent"]}, {"tags": ["@urgent", "@a"]}, {"tags": [" @URGENT", "@b"]})
    assert out["tags"] == ["@a", "@b", "@urgent"]


def test_a_tag_given_as_one_string_is_a_list_of_one() -> None:
    out, _ = meta({"tags": "@x"}, {"tags": ["@x", "@y"]}, {"tags": "@z"})
    assert out["tags"] == ["@y", "@z"]


# --- lists of entries ----------------------------------------------------------


def src(resource: str, **more: Any) -> dict:
    return {"resource": resource, **more}


def test_sources_added_on_both_sides_are_all_kept_in_one_order() -> None:
    base = {"sources": [src("timetable")]}
    o = {"sources": [src("timetable"), src("paper", **{"x-hive-added-by": "a", "x-hive-added-at": T2})]}
    t = {"sources": [src("timetable"), src("radio", **{"x-hive-added-by": "b", "x-hive-added-at": T1})]}
    one, _ = meta(base, o, t)
    two, _ = meta(base, t, o)
    assert one == two
    assert [s["resource"] for s in one["sources"]] == ["timetable", "radio", "paper"]


def test_a_source_removed_on_one_side_goes_unless_the_other_changed_it() -> None:
    pin = {"seen": "aaa", "reviewed": T1, "by": "a"}
    newer = {"seen": "bbb", "reviewed": T2, "by": "b"}
    base = {"sources": [src("timetable"), src("/trip/ferry.md", **{"x-hive-based-on": pin})]}
    removed = {"sources": [src("timetable")]}
    out, _ = meta(base, removed, base)
    assert out["sources"] == [src("timetable")]
    kept = {"sources": [src("timetable"), src("/trip/ferry.md", **{"x-hive-based-on": newer})]}
    out, conflicts = meta(base, removed, kept)
    assert out["sources"][1]["x-hive-based-on"] == newer and not conflicts


@pytest.mark.parametrize("first", [True, False])
def test_a_pin_both_sides_reviewed_is_the_later_review_whole(first: bool) -> None:
    old = {"seen": "aaa", "reviewed": T1, "by": "a"}
    mine = {"seen": "bbb", "reviewed": T2, "by": "b", "evidence": "checked"}
    yours = {"seen": "ccc", "reviewed": T3, "by": "c"}
    entry = lambda p: {"sources": [src("/x.md", **{"x-hive-based-on": p})]}  # noqa: E731
    o, t = (mine, yours) if first else (yours, mine)
    out, conflicts = meta(entry(old), entry(o), entry(t))
    assert out["sources"][0]["x-hive-based-on"] == yours and not conflicts


def test_added_by_keeps_who_added_the_source_first() -> None:
    a = src("paper", **{"x-hive-added-by": "a", "x-hive-added-at": T2})
    b = src("paper", **{"x-hive-added-by": "b", "x-hive-added-at": T1})
    for o, t in ((a, b), (b, a)):
        out, conflicts = meta({}, {"sources": [o]}, {"sources": [t]})
        assert out["sources"] == [b] and not conflicts


def test_x_hive_links_by_target_and_rel_with_their_pins() -> None:
    base = {"x-hive-links": [{"to": "/a.md", "rel": "related"}]}
    o = {"x-hive-links": [{"to": "/a.md", "rel": "related", "seen": "1", "reviewed": T1},
                          {"to": "/b.md", "rel": "uses"}]}
    t = {"x-hive-links": [{"to": "/a.md", "rel": "related", "seen": "2", "reviewed": T2},
                          {"to": "/a.md", "rel": "uses"}]}
    out, conflicts = meta(base, o, t)
    assert not conflicts
    assert out["x-hive-links"][0] == {"to": "/a.md", "rel": "related", "seen": "2", "reviewed": T2}
    assert {(e["to"], e["rel"]) for e in out["x-hive-links"]} == {("/a.md", "related"), ("/b.md", "uses"),
                                                                  ("/a.md", "uses")}


def test_evidence_files_by_file_and_part_take_the_later_version() -> None:
    pin = lambda blob, at, section="": {"repo": "r", "path": "a.py", "blob": blob, "at": at, "by": "x",  # noqa: E731
                                        **({"section": section} if section else {})}
    base = {"x-hive-evidence-files": [pin("b0", T1)]}
    o = {"x-hive-evidence-files": [pin("b1", T2), pin("s1", T2, "10-20")]}
    t = {"x-hive-evidence-files": [pin("b2", T3)]}
    out, conflicts = meta(base, o, t)
    assert not conflicts
    assert out["x-hive-evidence-files"] == [pin("b2", T3), pin("s1", T2, "10-20")]


def test_plain_lists_union_without_duplicates() -> None:
    out, _ = meta({"x-hive-under": ["/a.md"]}, {"x-hive-under": ["/a.md", "/b.md"]}, {"x-hive-under": ["/c.md"]})
    assert out["x-hive-under"] == ["/b.md", "/c.md"]
    v1, v2 = {"by": "human:a", "at": T1}, {"by": "human:b", "at": T2}
    out, _ = meta({}, {"verified": [v2, v1]}, {"verified": [v1]})
    assert out["verified"] == [v1, v2]
    out, _ = meta({"verified": [v1]}, {"verified": [v1, v2]}, {"verified": [v1, {"by": "c", "at": T3}]})
    assert out["verified"] == [v1, v2, {"by": "c", "at": T3}]


# --- units ---------------------------------------------------------------------


@pytest.mark.parametrize("key", ["x-hive-closed", "x-hive-snapshot"])
def test_close_and_snapshot_are_the_later_whole(key: str) -> None:
    a, b = {"by": "a", "at": T2, "note": "x"}, {"by": "b", "at": T3}
    for o, t in ((a, b), (b, a)):
        out, conflicts = meta({key: {"by": "z", "at": T1}}, {key: o}, {key: t})
        assert out[key] == b and not conflicts
        out, _ = meta({}, {key: o}, {key: t})
        assert out[key] == b
    out, _ = meta({key: a}, {}, {key: b})  # removed and changed: the change
    assert out[key] == b


def test_generated_is_the_later_pair_and_keeps_other_producers_keys() -> None:
    base = {"generated": {"by": "a", "at": T1, "tool": "x"}}
    o = {"generated": {"by": "b", "at": T3, "tool": "x"}}
    t = {"generated": {"by": "c", "at": T2, "tool": "y"}}
    out, conflicts = meta(base, o, t)
    assert out["generated"] == {"by": "b", "at": T3, "tool": "y"} and not conflicts


def test_remind_asks_the_sooner_and_a_date_beats_ever() -> None:
    base = {"x-hive-remind": "1w", "x-hive-remind-at": T1}
    soon = {"x-hive-remind": "1d", "x-hive-remind-at": T2}
    late = {"x-hive-remind": "3m", "x-hive-remind-at": T3}
    for o, t in ((soon, late), (late, soon)):
        out, conflicts = meta(base, o, t)
        assert {k: out[k] for k in soon} == soon and not conflicts
    out, _ = meta(base, {}, late)  # one said ever, the other a new date
    assert {k: out[k] for k in late} == late
    out, _ = meta(base, {}, base)
    assert "x-hive-remind" not in out and "x-hive-remind-at" not in out


def test_nested_unknown_mappings_merge_key_by_key() -> None:
    out, conflicts = meta({"x": {"a": 1, "b": 2}}, {"x": {"a": 1, "b": 3}}, {"x": {"a": 5, "b": 2, "c": 1}})
    assert out["x"] == {"a": 5, "b": 3, "c": 1} and not conflicts


def test_a_value_changing_shape_is_a_clash() -> None:
    out, conflicts = meta({"x": 1}, {"x": [1]}, {"x": {"a": 1}})
    assert out["x"] == [1] and conflicts[0]["key"] == "x"


# --- text ----------------------------------------------------------------------


def test_text_one_side_changed() -> None:
    assert merge_body("A\n", "A\n", "B\n") == ("B\n", False)
    assert merge_body("A\n", "B\n", "A\n") == ("B\n", False)
    assert merge_body("A\n", "B\n", "B\n") == ("B\n", False)


def test_text_both_appended_keeps_both_theirs_first() -> None:
    assert merge_body("A\n", "A\n\nmine\n", "A\n\nyours\n") == ("A\n\nyours\n\nmine\n", False)
    assert merge_body("A\n", "A\n\nsame\n", "A\n\nsame\n") == ("A\n\nsame\n", False)
    assert merge_body("A\n", "A\n\nx\n\nmine\n", "A\n\nx\n") == ("A\n\nx\n\nmine\n", False)


def test_text_an_append_goes_with_an_edit() -> None:
    assert merge_body("A\n", "A changed\n", "A\n\nadded\n") == ("A changed\n\nadded\n", False)
    assert merge_body("A\n", "A\n\nadded\n", "A changed\n") == ("A changed\n\nadded\n", False)


def test_text_separate_edits_merge_line_by_line() -> None:
    b = "one\n\ntwo\n\nthree\n"
    assert merge_body(b, "ONE\n\ntwo\n\nthree\n", "one\n\ntwo\n\nTHREE\n") == ("ONE\n\ntwo\n\nTHREE\n", False)


def test_text_both_rewrote_keeps_both() -> None:
    text, conflict = merge_body("A\n", "B\n", "C\n")
    assert conflict and text == f"B\n\n{OTHER}\n\nC\n"


def test_the_result_stays_last() -> None:
    b = "Call the bank\n"
    done = "Call the bank\n\n**Result.** called\n"
    added = "Call the bank\n\nThey close at 5.\n"
    for o, t in ((done, added), (added, done)):
        text, conflict = merge_body(b, o, t)
        assert text == "Call the bank\n\nThey close at 5.\n\n**Result.** called\n" and not conflict
    text, conflict = merge_body(b, done, "Call the bank\n\n**Result.** emailed\n")
    assert conflict and text.endswith("**Result.** called\n") and "emailed" in text
    node = Node.from_text("x", merge.dump({"type": "To-do", "title": "x", "tags": ["@done"]}, text))
    assert node.metadata["result"] == "called"


def test_text_added_on_both_sides() -> None:
    assert merge_body("", "Same\n", "Same\n") == ("Same\n", False)
    assert merge_body("", "Same\n\nmore\n", "Same\n") == ("Same\n\nmore\n", False)
    assert merge_body("", "Mine\n", "Yours\n")[1]


def test_line_endings_and_the_final_newline_do_not_count() -> None:
    assert merge_body("A\n", "A", "A\n\nB\n") == ("A\n\nB\n", False)
    b = file({"type": "Note", "title": "x"}, "A\n")
    o = b.replace("\n", "\r\n").replace("A\r\n", "A\r\n\r\nmine\r\n")
    t = b.replace("A\n", "A\n\nyours\n")
    text, records = merge_texts(b, o, t)
    assert not records and "\r\n" in text and "\n" not in text.replace("\r\n", "")
    assert parse_node(text.replace("\r\n", "\n"))[1] == "A\n\nyours\n\nmine\n"


def test_non_ascii_and_quoted_values_survive() -> None:
    b = file({"type": "Note", "title": "Café à Kyōto", "tags": ["@été"], "x": "0.3", "seen": "0123"}, "Ça va — oui\n")
    o = b.replace("Ça va — oui\n", "Ça va — oui\n\n日本語\n")
    t = b.replace("'@été'", "'@été'\n- '@ñ'")
    fm, body, records = merged(b, o, t)
    assert fm["title"] == "Café à Kyōto" and fm["x"] == "0.3" and fm["seen"] == "0123"
    assert fm["tags"] == ["@été", "@ñ"] and body == "Ça va — oui\n\n日本語\n" and not records


# --- files ---------------------------------------------------------------------


def test_files_without_frontmatter_are_merged_as_text() -> None:
    text, _ = merge_texts("A\n", "A\n\nmine\n", "A\n\nyours\n")
    assert text == "A\n\nyours\n\nmine\n"
    text, records = merge_texts("A\n", "B\n", "C\n")
    assert records and text.startswith("B\n") and not text.startswith("---")


def test_index_and_topic_pages_merge_like_items() -> None:
    index = file({"okf_version": "0.3", "title": "kev", "description": "A notebook."}, "# kev\n")
    o = index.replace("A notebook.", "A notebook.\ncontext_budget: 20000")
    t = index.replace("okf_version: '0.3'", "okf_version: '0.4'")
    fm, _, records = merged(index, o, t)
    assert fm == {"okf_version": "0.4", "title": "kev", "description": "A notebook.", "context_budget": 20000}
    page = file({"type": "Topic", "title": "trip", "x-hive-handle": "5f35"}, "Two weeks\n")
    fm, body, records = merged(page, page.replace("Two weeks", "Three weeks"), page.replace("Two weeks", "Ten days"))
    assert CONFLICT in fm["tags"] and "Three weeks" in body and "Ten days" in body


def test_add_add_from_an_empty_or_missing_base() -> None:
    o = file({"type": "Note", "title": "x", "x-hive-handle": "ab12", "generated": {"by": "a", "at": T1}}, "Same\n")
    t = file({"type": "Note", "title": "x", "x-hive-handle": "ab12", "generated": {"by": "b", "at": T2}}, "Same\n")
    fm, body, records = merged("", o, t)
    assert fm["generated"] == {"by": "b", "at": T2} and body == "Same\n" and not records


@pytest.mark.parametrize("bad", ["---\nbad: [\n---\nx\n", "---\n- a list\n---\nx\n", "---\njust text\n---\nx\n",
                                 "---\na: 1\na: [\n---\n", "<<<<<<< HEAD\n---\n", "\x00\xff garbage"])
def test_an_unreadable_side_keeps_both_and_tags(bad: str) -> None:
    good = file({"type": "Note", "title": "x", "x-hive-handle": "ab12"}, "Mine\n")
    for o, t in ((good, bad), (bad, good)):
        text, records = merge_texts(good, o, t)
        assert not problems_in("x.md", text)
        fm, body = parse_node(text)
        assert records and CONFLICT in fm["tags"] and "Mine" in body and bad.strip() in body


def test_an_unreadable_base_is_as_if_both_added() -> None:
    o = file({"type": "Note", "title": "x"}, "Same\n")
    text, records = merge_texts("---\nbad: [\n---\n", o, o)
    assert text == o and not records


def test_both_unreadable_keeps_both_untagged() -> None:
    text, records = merge_texts("", "---\na: [\n---\nmine\n", "---\nb: [\n---\nyours\n")
    assert records and "mine" in text and "yours" in text and OTHER in text


# --- fuzz: random three versions, the invariants -------------------------------


def _random_meta(rng: random.Random, base: dict | None) -> dict:
    out = dict(base or {})
    for _ in range(rng.randint(0, 4)):
        key = rng.choice(["title", "tags", "sources", "x-hive-closed", "x-hive-remind-at", "description", "x"])
        roll = rng.random()
        if roll < 0.2:
            out.pop(key, None)
        elif key == "tags":
            out["tags"] = rng.sample(TAGS, rng.randint(0, 3))
        elif key == "sources":
            out["sources"] = [src(r, **({"x-hive-added-at": rng.choice([T1, T2, T3])} if rng.random() < .5 else {}))
                              for r in rng.sample(["a", "b", "c", "d"], rng.randint(0, 3))]
        elif key in ("x-hive-closed",):
            out[key] = {"by": rng.choice("abc"), "at": rng.choice([T1, T2, T3])}
        elif key == "x-hive-remind-at":
            out[key] = rng.choice([T1, T2, T3])
        else:
            out[key] = rng.choice(["v1", "v2", "v3", "Ünï", "'q'"])
    return out


def _random_body(rng: random.Random, base: str) -> str:
    paras = [p for p in base.split("\n\n") if p.strip()]
    roll = rng.random()
    if roll < 0.3:
        paras.append(rng.choice(["appended", "more", "日本", "**Result.** done"]))
    elif roll < 0.5 and paras:
        paras[rng.randrange(len(paras))] = rng.choice(["edited", "rewritten"])
    elif roll < 0.6 and paras:
        paras.pop(rng.randrange(len(paras)))
    return "\n\n".join(paras) + "\n" if paras else ""


def test_fuzz_three_versions_merge_to_a_readable_file_losing_nothing() -> None:
    for seed in range(400):
        rng = random.Random(seed)
        bm = {"type": "Note", **_random_meta(rng, None)}
        bb = _random_body(rng, "first paragraph")
        b = file(bm, bb) if rng.random() < .9 else ""
        o, t = (file({**_random_meta(rng, bm), "type": "Note"}, _random_body(rng, bb)) for _ in range(2))
        text, records = merge_texts(b, o, t)
        assert not problems_in("x.md", text), seed
        fm, body = parse_node(text)
        po, pt = parse_node(o), parse_node(t)
        for side in (po, pt):  # every appended paragraph and every added tag is there
            for para in side[1].split("\n\n"):
                if para.strip() and para.strip() not in bb:
                    assert para.strip() in body, (seed, para)
            pb_tags = set(merge._tags_of(bm.get("tags")))
            for tag in set(merge._tags_of(side[0].get("tags"))) - pb_tags:
                assert tag in fm.get("tags", []), (seed, tag)
        if records:
            assert CONFLICT in fm["tags"]


# --- the driver as git runs it -------------------------------------------------


def test_the_driver_writes_ours_and_exits_0(tmp_path: Path) -> None:
    for name, text in (("o", "A\n"), ("a", "A\n\nmine\n"), ("b", "A\n\nyours\n")):
        (tmp_path / name).write_text(text)
    run = subprocess.run([sys.executable, "-m", "hive", "merge-driver", *(str(tmp_path / n) for n in "oab"), "x.md"],
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0 and (tmp_path / "a").read_text() == "A\n\nyours\n\nmine\n"


def test_the_driver_never_stops_a_merge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(merge, "merge_texts", boom)
    for name, text in (("o", "A\n"), ("a", "mine\n"), ("b", "yours\n")):
        (tmp_path / name).write_text(text)
    assert merge.driver(*(str(tmp_path / n) for n in "oab"), "x.md") == 0
    out = (tmp_path / "a").read_text()
    assert "mine" in out and "yours" in out and OTHER in out
    assert merge.driver(str(tmp_path / "missing"), str(tmp_path / "a"), str(tmp_path / "gone"), "x.md") == 0
    assert merge.main([]) == 2


def test_an_item_the_driver_could_not_merge_is_tagged_for_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(merge, "merge_body", boom)
    item = "---\ntitle: Ferry\ntags:\n- '@todo'\n---\nFerry\n\n"
    for name, text in (("o", item + "base\n"), ("a", item + "mine\n"), ("b", item + "yours\n")):
        (tmp_path / name).write_text(text)
    assert merge.driver(*(str(tmp_path / n) for n in "oab"), "x.md") == 0
    fm, body = parse_node((tmp_path / "a").read_text())
    assert CONFLICT in fm["tags"] and "@todo" in fm["tags"]
    assert fm[merge.RECORD] == [{"key": "file", "other": "boom"}]
    assert "mine" in body and "yours" in body and OTHER in body


def test_once_the_python_it_was_set_up_with_is_gone_the_driver_is_hive_on_the_path(tmp_path: Path) -> None:
    shim = tmp_path / "bin" / "hive"
    shim.parent.mkdir()
    shim.write_text(f'#!/bin/sh\necho "$@" > {tmp_path / "called"}\n')
    shim.chmod(0o755)
    line = sync.command(str(tmp_path / "gone" / "python"))
    for key, value in {"%O": "o", "%A": "a", "%B": "b", "%P": "x.md"}.items():
        line = line.replace(key, value)
    assert subprocess.run(["sh", "-c", line], env={"PATH": f"{shim.parent}:/usr/bin:/bin"}, check=False).returncode == 0
    assert (tmp_path / "called").read_text() == "merge-driver o a b x.md\n"
