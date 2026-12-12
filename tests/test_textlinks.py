"""Links written in an item's text: Markdown links to other items are typed links, read with the text."""

from pathlib import Path

import pytest

from hive.core.store import handles, init_hive, iter_nodes, load, node_path, replacements, save
from hive.model import verbs
from hive.tracking import deps, textlinks
from hive.views import item
from hive.web import page


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "hive"
    init_hive(path)
    return path


def _two(root: Path) -> tuple[str, str]:
    """Two notes in different topics: the target, and an address to link from."""
    target = verbs.add(root, "Reset only past the threshold B*.", topic="context/").node.address
    other = verbs.add(root, "Batching cut a third of the turns.", topic="tools/").node.address
    return target, other


def _dead(root: Path) -> list[tuple[str, str]]:
    return [(n.address, link.to) for n in iter_nodes(root) for link in n.links
            if link.via == "text" and load(root, link.to) is None]


# ── reading links from text ───────────────────────────────────────────────────


def test_a_relative_markdown_link_is_a_link_and_its_title_is_its_type() -> None:
    body = (
        "See [the rule](../context/reset.md) and [the test](trust.md \"based-on\").\n"
        "Also [odd](x.md 'a tooltip'), [twice](../context/reset.md)."
    )
    assert textlinks.links_in(body, "tools/batching") == [
        ("context/reset", "related"),
        ("tools/trust", "based-on"),
        ("tools/x", "related"),
    ]


def test_urls_anchors_images_code_and_paths_outside_the_hive_are_not_links() -> None:
    body = (
        "[web](https://example.com/a.md) [mail](mailto:a@b.md) [here](#top) ![pic](img.md)\n"
        "`[inline](a.md)` [out](../../etc/passwd.md) [abs](/x/y.md) [txt](notes.txt) [self](batching.md)\n"
        "```\n[fenced](b.md)\n```\n"
    )
    assert textlinks.links_in(body, "tools/batching") == []


def test_a_short_link_is_rewritten_into_markdown_and_unknown_ones_are_left() -> None:
    known = {"2293": ("context/trust-test", "The trust test"), "context/reset": ("context/reset", "Reset")}
    body = "Like [[2293]], [[context/reset|the rule|based-on]], [[nope]] and `[[2293]]`."
    out, unresolved = textlinks.expand(body, "tools/batching", known.get)
    assert out == (
        "Like [The trust test](../context/trust-test.md), [the rule](../context/reset.md \"based-on\"), "
        "[[nope]] and `[[2293]]`."
    )
    assert unresolved == ["nope"]
    assert textlinks.links_in(out, "tools/batching") == [
        ("context/trust-test", "related"), ("context/reset", "based-on"),
    ]


def test_href_and_to_address_agree_across_folders() -> None:
    for here, target in (("a/b", "a/c"), ("a/b", "x/y/z"), ("top", "a/b"), ("a/b/c", "top")):
        assert textlinks.to_address(textlinks.href(here, target), here) == target


# ── in a hive ─────────────────────────────────────────────────────────────────


def test_a_link_in_a_notes_text_is_a_link_and_stays_out_of_its_frontmatter(root: Path) -> None:
    target, _ = _two(root)
    source = verbs.add(root, f"Compaction at the threshold: see [the rule]({textlinks.href('tools/x', target)}).",
                       topic="tools/").node.address
    node = load(root, source)
    assert any(link.to == target and link.rel == "related" and link.via == "text" for link in node.links)
    assert "x-hive-links" not in node_path(root, source).read_text()  # the text holds it


def test_a_link_added_or_removed_by_hand_counts_at_once(root: Path) -> None:
    target, other = _two(root)
    path = node_path(root, other)
    path.write_text(path.read_text().rstrip() + f"\n\nWhy: [the rule]({textlinks.href(other, target)}).\n")
    assert any(link.to == target for link in load(root, other).links)
    path.write_text(path.read_text().replace("[the rule]", "the rule").split("(../")[0] + "\n")
    assert not any(link.to == target for link in load(root, other).links)


def test_a_short_link_written_through_hive_becomes_a_relative_link(root: Path) -> None:
    target, _ = _two(root)
    handle = handles(iter_nodes(root))[target]
    source = verbs.add(root, f"Batching depends on [[{handle}|the rule]].", topic="tools/").node.address
    text = node_path(root, source).read_text()
    assert f"[the rule]({textlinks.href(source, target)})" in text and "[[" not in text
    assert "Mentioned in" in item.item_text(root, target)


def test_the_page_shows_a_link_in_the_text_apart_from_what_it_is_based_on(root: Path) -> None:
    target, other = _two(root)
    verbs.edit(root, other, append=f"See [the rule]({textlinks.href(other, target)}) and [it]({textlinks.href(other, other)}).")
    graph = page.graph_data(root)
    assert graph["mentions"] == [{"s": other, "t": target, "rel": "related"}]
    assert not any(e["s"] == other and e["t"] == target for e in graph["edges"])


def test_a_based_on_link_in_the_text_is_pinned_and_changes(root: Path) -> None:
    target, other = _two(root)
    verbs.edit(root, other, append=f"It is based on [the rule]({textlinks.href(other, target)} \"based-on\").")
    states = {dep.target: dep.state for dep in deps.check(root, load(root, other))}
    assert states[target] == deps.SAME
    verbs.edit(root, target, "Reset only past the threshold B*, now 20k tokens.")
    states = {dep.target: dep.state for dep in deps.check(root, load(root, other))}
    assert states[target] == deps.CHANGED


def test_a_dependency_written_by_hand_is_unpinned_until_hive_saves_it(root: Path) -> None:
    target, other = _two(root)
    path = node_path(root, other)
    path.write_text(path.read_text().rstrip() + f"\n\n[the rule]({textlinks.href(other, target)} \"based-on\")\n")
    assert {d.target: d.state for d in deps.check(root, load(root, other))}[target] == deps.NOT_TRACKED
    save(root, load(root, other), "save")
    assert {d.target: d.state for d in deps.check(root, load(root, other))}[target] == deps.SAME


def test_saving_an_item_read_from_the_index_does_not_copy_its_text_links(root: Path) -> None:
    target, other = _two(root)
    verbs.edit(root, other, append=f"See [the rule]({textlinks.href(other, target)}).")
    node = next(n for n in iter_nodes(root) if n.address == other)
    save(root, node, "resave")
    assert "x-hive-links" not in node_path(root, other).read_text()
    assert any(link.to == target for link in load(root, other).links)


def test_moving_an_item_keeps_the_text_links_to_it_and_from_it(root: Path) -> None:
    target, other = _two(root)
    handle = handles(iter_nodes(root))[target]
    verbs.edit(root, other, append=f"See [[{handle}|the rule]].")
    moved = verbs.move(root, target, "archive/").moved[0]  # the item linked to changes folder
    assert _dead(root) == []
    assert any(link.to == moved.address for link in load(root, other).links)
    mover = verbs.move(root, other, "elsewhere/").moved[0]  # the item linking changes folder
    assert _dead(root) == []
    assert f"({textlinks.href(mover.address, moved.address)})" in node_path(root, mover.address).read_text()


def test_moving_a_replacement_keeps_what_it_replaced_out_of_view(root: Path) -> None:
    old = verbs.add(root, "Bounded is cheapest.", topic="context/").node.address
    new = verbs.add(root, "Compaction is cheapest.", topic="context/", replaces=[old], new=True).node.address
    moved = verbs.move(root, new, "policies/").moved[0]
    assert load(root, old).metadata["superseded_by"] == moved.address
    assert replacements(iter_nodes(root)).get(old) == moved.address  # still history, not current


def test_a_title_given_is_what_lists_show(root: Path) -> None:
    node = verbs.add(root, "Evidence: 40 of 40 stale.", topic="context/", title="Register D6: pin evidence").node
    assert node.description == "Register D6: pin evidence"


def test_moving_what_a_note_links_to_does_not_make_its_dependents_stale(root: Path) -> None:
    target, other = _two(root)
    plan = verbs.add(root, "Plan: compact at the threshold.", topic="plans/").node.address
    verbs.edit(root, other, append=f"See [the rule]({textlinks.href(other, target)}).")
    verbs.link(root, plan, "based-on", [other])  # the plan rests on `other`, which links to `target`
    verbs.move(root, target, "archive/")  # rewrites the path in `other`'s text
    assert {d.target: d.state for d in deps.check(root, load(root, plan))}[other] == deps.SAME
    verbs.edit(root, other, append="A real change.")
    assert {d.target: d.state for d in deps.check(root, load(root, plan))}[other] == deps.CHANGED


def test_a_title_that_writes_about_the_syntax_keeps_it(root: Path) -> None:
    target, _ = _two(root)
    handle = handles(iter_nodes(root))[target]
    node = verbs.add(root, "How links work.", topic="tools/",
                     title=f"[[id|label]] and `[[{handle}]]` stay; [[{handle}|this]] reads").node
    assert node.title == f"[[id|label]] and `[[{handle}]]` stay; this reads"
