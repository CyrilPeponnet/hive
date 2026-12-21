"""Evidence files: a note pinned to the files it was written from, and what a change to them does."""

import json
import re
import subprocess
from pathlib import Path

import pytest

from hive.core.store import HiveError, init_hive, iter_nodes, load, node_path
from hive.model import items, verbs
from hive.tracking import deps, evidence, review
from hive.views import item, page
from hive.views.review import dated_ones, listing

PRICING = "FREE_SHIPPING_OVER = 50\nVAT = 0.2\n\ndef total(goods):\n    return goods\n"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),  # where each repository is stays in the test's folder
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "hive"
    init_hive(path)
    return path


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A code repository with one committed file, and the agent working in it."""
    repo = tmp_path / "shop"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "pricing.py").write_text(PRICING)
    _git(repo, "init", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "start")
    monkeypatch.chdir(repo)
    return repo


def _note(root: Path, text: str = "Free shipping starts at $50.", source: str = "src/pricing.py") -> str:
    return verbs.add(root, text, topic="shop/", sources=[source], new=True).node.address


def _gone(root: Path, address: str) -> dict[str, list[str] | None]:
    node = load(root, address)
    return {c.name: evidence.gone(node, c) for c in evidence.check(node)}


def _states(root: Path, address: str) -> dict[str, str]:
    return {dep.target: dep.state for dep in deps.check(root, load(root, address))}


def test_the_words_of_a_source_that_may_be_files() -> None:
    words = evidence.mentioned("read src/pricing.py:14-20 and `config.py`, see https://example.com/a.py; e.g. v1.2.")
    assert words[:2] == ["src/pricing.py", "config.py"]
    assert "a.py" not in words and "example.com/a.py" not in words  # a URL is not a file


def test_a_repository_has_the_same_name_however_its_origin_is_written(tmp_path: Path) -> None:
    for url in ("git@github.com:o/shop.git", "https://u:secret@github.com/o/shop.git", "ssh://git@github.com/o/shop"):
        repo = tmp_path / url.replace("/", "_").replace(":", "_").replace("@", "_")
        repo.mkdir()
        _git(repo, "init")
        _git(repo, "remote", "add", "origin", url)
        assert evidence.identity(repo.resolve()) == "github.com/o/shop"
    plain = tmp_path / "plain"
    plain.mkdir()
    _git(plain, "init")
    assert evidence.identity(plain.resolve()) == "local/plain"


def test_a_note_pins_the_files_its_evidence_names(root: Path, shop: Path) -> None:
    address = _note(root, source="src/pricing.py, the ticket, and nothing.txt")
    node = load(root, address)
    pins = evidence.pins_of(node)
    assert [(p["path"], p["repo"]) for p in pins] == [("src/pricing.py", "local/shop")]  # not a file: left alone
    assert pins[0]["blob"] == subprocess.run(
        ["git", "hash-object", "src/pricing.py"], cwd=shop, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert "x-hive-evidence-files" in node_path(root, address).read_text()  # kept in the note's frontmatter
    assert _states(root, address) == {"file:src/pricing.py": deps.SAME}
    assert address not in review.review(root).changed
    assert "Source       src/pricing.py, the ticket, and nothing.txt" in item.item_text(root, address)


def test_a_changed_file_makes_the_note_need_review_and_reading_it_shows_the_diff(root: Path, shop: Path) -> None:
    address = _note(root)
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))

    assert _states(root, address) == {"file:src/pricing.py": deps.CHANGED}
    assert address in review.review(root).changed
    assert "! source changed: src/pricing.py" in item.item_text(root, address)
    found = listing(root, diff=True)
    assert found.count == 1 and "source changed: src/pricing.py" in found.text
    assert "-FREE_SHIPPING_OVER = 50" in found.text and "+FREE_SHIPPING_OVER = 75" in found.text
    assert "To review    ! Free shipping starts at $50." in page.topic_text(root, "shop/")


def test_reading_the_parts_about_some_words_warns_first_as_a_full_read_does(root: Path, shop: Path) -> None:
    from hive.mcp import server

    read = server.tools(root)["hive_read"][0]
    shipping = _note(root, "Free shipping starts at $50.\n\nThe pricing code sets the minimum.", "src/pricing.py:1")
    vat = _note(root, "VAT is 20%.\n\nThe pricing code sets the rate.", "src/pricing.py:2")
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    for ref in (shipping, "shop/"):  # a note, and every note of a topic
        said = str(read(item=ref, about="pricing code"))
        assert said.index("! source changed: src/pricing.py:1") < said.index("Files") < said.index("sets the minimum")
        assert "-FREE_SHIPPING_OVER = 50" not in said and item.NO_DIFF not in said
    diffed = str(read(item=shipping, about="pricing code", diff=True))
    assert diffed.index("-FREE_SHIPPING_OVER = 50") < diffed.index("+FREE_SHIPPING_OVER = 75") < diffed.index("sets the minimum")
    same = str(read(item=vat, about="pricing code", diff=True))  # its line did not change: said so, not left out
    assert item.NO_DIFF in same and "!" not in same and "FREE_SHIPPING" not in same
    assert item.NO_DIFF in str(read(item=vat, diff=True))
    newer = verbs.add(root, "Free shipping starts at $75.", topic="shop/", sources=["src/pricing.py:1"], replaces=[shipping]).node
    other = verbs.add(root, "VAT is 10% in the pricing code.", topic="shop/", sources=["a person"]).node
    verbs.link(root, other.address, "contradicts", [vat])
    assert f"Replaced by  {page.Names(iter_nodes(root)).named(newer.address)}" in str(read(item=shipping, about="pricing code"))
    said = str(read(item=vat, about="pricing code"))
    assert said.index("Contradicts") < said.index("sets the rate") and "VAT is 10%" in said


def test_what_a_note_rests_on_too_long_for_a_page_is_said_to_go_on_with_a_call_that_shows_it(root: Path, shop: Path) -> None:
    from hive.mcp import server
    from hive.views import inside

    read = server.tools(root)["hive_read"][0]
    (shop / "src" / "pricing.py").write_text(PRICING + "".join(f"RATE_{n} = {n}\n" for n in range(400)))
    _git(shop, "commit", "-qam", "rates")
    shipping = _note(root, "Free shipping starts at $50.\n\nThe pricing code sets the minimum.")
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75") + "".join(f"RATE_{n} = {n + 1}\n" for n in range(400)))
    said = str(read(item=shipping, about="pricing code", diff=True))
    assert len(said) <= inside.READ and said.index("-FREE_SHIPPING_OVER = 50") < said.index("sets the minimum")
    then = re.search(r"\(What it rests on goes on: (hive_read\(item=\"(\w+)\", diff=true\)) shows all of it\.\)", said)
    assert then and said.index(then[0]) < said.index("sets the minimum")
    assert "+RATE_399 = 400" in str(read(item=then[2], diff=True))  # the call it gives does show all of it


def test_confirming_pins_the_file_again(root: Path, shop: Path) -> None:
    address = _note(root)
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    assert deps.confirm(root, address, "src/pricing.py", "agent", "checked the new minimum") == ["file:src/pricing.py"]
    assert _states(root, address) == {"file:src/pricing.py": deps.SAME}
    assert load(root, address).metadata["verified"]  # a record that someone looked


def test_a_deleted_file_needs_review_and_confirming_lets_the_pin_go(root: Path, shop: Path) -> None:
    address = _note(root)
    (shop / "src" / "pricing.py").unlink()
    assert _states(root, address) == {"file:src/pricing.py": deps.DELETED}
    assert "src/pricing.py" in listing(root).text
    assert deps.confirm(root, address) == ["file:src/pricing.py"]
    assert evidence.pins_of(load(root, address)) == []


def test_a_file_git_moved_is_followed(root: Path, shop: Path) -> None:
    address = _note(root, source="src/pricing.py:1-2")
    (shop / "lib").mkdir()
    _git(shop, "mv", "src/pricing.py", "lib/prices.py")
    _git(shop, "commit", "-m", "move pricing")
    assert _states(root, address) == {"file:src/pricing.py:1-2": deps.SAME}  # the same lines: nothing to do

    (shop / "lib" / "prices.py").write_text(PRICING.replace("= 50", "= 75"))
    found = listing(root, diff=True).text
    assert "src/pricing.py:1-2 moved to lib/prices.py and changed" in found and "+FREE_SHIPPING_OVER = 75" in found
    verbs.keep(root, address, "the minimum is 75 now")
    pin = evidence.pins_of(load(root, address))[0]
    assert (pin["path"], pin["moved"]) == ("src/pricing.py", "lib/prices.py")  # cited as before, read where it is
    assert _states(root, address) == {"file:src/pricing.py:1-2": deps.SAME}
    verbs.edit(root, address, sources=["src/pricing.py:1-2"])
    assert evidence.pins_of(load(root, address))  # its source still names it


def test_a_file_git_deleted_says_in_which_commit(root: Path, shop: Path) -> None:
    _note(root)
    _git(shop, "rm", "-q", "src/pricing.py")
    _git(shop, "commit", "-m", "drop the old pricing")
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=shop, capture_output=True, text=True).stdout.strip()
    assert f"src/pricing.py deleted in {sha}: drop the old pricing" in listing(root).text


def test_a_file_not_committed_keeps_its_diff_in_the_cache_not_in_the_repository(root: Path, shop: Path) -> None:
    draft = shop / "src" / "draft.py"
    draft.write_text("LIMIT = 10\n")
    address = _note(root, "The limit is 10.", "src/draft.py")
    draft.write_text("LIMIT = 20\n")
    assert _states(root, address) == {"file:src/draft.py": deps.CHANGED}
    diff = deps.check(root, load(root, address))[0].diff
    assert "-LIMIT = 10" in diff and "+LIMIT = 20" in diff
    blob = evidence.pins_of(load(root, address))[0]["blob"]
    assert subprocess.run(["git", "cat-file", "-e", blob], cwd=shop).returncode != 0  # nothing written to the repo


def test_a_file_git_ignores_or_outside_any_repository_keeps_its_fingerprint_only(
    root: Path, shop: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (shop / ".gitignore").write_text("secrets.yml\n")
    (shop / "secrets.yml").write_text("TOKEN=first-secret\n")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "notes.txt").write_text("PASSWORD=home-secret\n")
    empty = subprocess.run(["git", "hash-object", "-t", "blob", "--stdin"], input=b"", cwd=shop, capture_output=True).stdout.decode().strip()
    secret = _note(root, "The token is set.", f"secrets.yml @ {empty}")
    home = _note(root, "The password is set.", str(tmp_path / "notes.txt"))
    (shop / "secrets.yml").write_text("TOKEN=second-secret\n")
    (tmp_path / "notes.txt").write_text("PASSWORD=other\n")
    for address in (secret, home):
        assert set(_states(root, address).values()) == {deps.CHANGED}, address
        said = json.dumps([vars(c) for c in deps.check(root, load(root, address))], default=str)
        assert "-secret" not in said and "PASSWORD" not in said, said
    assert not any("-secret" in p.read_text(errors="ignore") for p in (tmp_path / "cache").rglob("*") if p.is_file())


def test_without_any_copy_of_the_pinned_version_it_still_says_it_changed(
    root: Path, shop: Path, tmp_path: Path
) -> None:
    import shutil

    draft = shop / "src" / "draft.py"
    draft.write_text("LIMIT = 10\n")
    address = _note(root, "The limit is 10.", "src/draft.py")
    shutil.rmtree(tmp_path / "cache" / "evidence")  # the cache was cleared
    draft.write_text("LIMIT = 20\n")
    assert _states(root, address) == {"file:src/draft.py": deps.CHANGED}
    assert "never committed, so what changed cannot be shown" in deps.check(root, load(root, address))[0].diff


def test_the_repository_is_found_from_elsewhere_and_unchecked_when_not_on_this_machine(
    root: Path, shop: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    address = _note(root)
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    monkeypatch.chdir(tmp_path)  # not in the repository: found where it was last seen
    assert _states(root, address) == {"file:src/pricing.py": deps.CHANGED}

    monkeypatch.setenv("HIVE_CACHE", str(tmp_path / "another-machine"))
    assert _states(root, address) == {}  # cannot be checked here: not counted as a change
    assert address not in review.review(root).changed
    assert "src/pricing.py (can't check here)" in item.item_text(root, address)


def test_a_new_source_pins_its_files_and_sources_add_up(root: Path, shop: Path) -> None:
    (shop / "src" / "rates.py").write_text("VAT = 0.2\n")
    address = _note(root)
    verbs.edit(root, address, sources=["src/rates.py"])
    assert sorted(p["path"] for p in evidence.pins_of(load(root, address))) == ["src/pricing.py", "src/rates.py"]
    verbs.add(root, "Free shipping starts at $50.", sources=["also docs, src/pricing.py"], also=True)
    assert sorted(evidence.label(p) for p in evidence.pins_of(load(root, address))) == [
        "src/pricing.py", "src/rates.py"]


def test_a_file_outside_home_and_any_repository_is_refused(root: Path, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    loose = tmp_path / "loose"
    loose.mkdir()
    (loose / "notes.txt").write_text("hello\n")
    monkeypatch.chdir(loose)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with pytest.raises(HiveError, match="keeps no absolute paths"):
        _note(root, "Hello is the greeting.", "notes.txt")


# ── a stale claim shows what changed wherever it is shown ─────────────────────


def test_lists_and_search_flag_a_stale_note(root: Path, shop: Path) -> None:
    _note(root)
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    _note(root, "VAT is 0.2.", "the tax office")
    shown = page.topic_text(root, "shop/")
    assert "! Free shipping starts at $50." in shown and "! VAT is 0.2." not in shown
    assert "! Free shipping starts at $50." in page.build(root, words=["free", "shipping"]).text()


# ── an agent's note no person reviewed is marked ─────────────────────────────


def test_an_agent_note_is_marked_until_a_person_reviews_it(root: Path, shop: Path) -> None:
    from hive.core.store import save

    address = verbs.add(root, "Totals are computed in checkout.", topic="shop/", trigger="claude-code/2.1").node.address
    assert "· New from claude-code/2.1" in item.item_text(root, address)
    node = load(root, address)
    node.metadata["verified"] = [{"by": "human:cyril", "at": "2026-11-25T00:00:00Z"}]
    save(root, node)
    assert "not checked" not in item.item_text(root, address)
    person = verbs.add(root, "Stage before production.", topic="shop/", trigger="operator").node.address
    assert "not checked" not in item.item_text(root, person)


# ── a note says the version it read ──────────────────────────────────────────


def test_a_note_is_pinned_at_the_version_it_says_it_read(root: Path, shop: Path) -> None:
    read_at = subprocess.run(["git", "rev-parse", "HEAD"], cwd=shop, capture_output=True, text=True,
                             check=True).stdout.strip()
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))  # changed before it is recorded
    address = _note(root, source=f"src/pricing.py:1 @ {read_at[:9]}")
    assert _states(root, address) == {"file:src/pricing.py:1": deps.CHANGED}  # read at that version, not as it is now


# ── the admission check ──────────────────────────────────────────────────────


def test_a_note_is_written_as_said_whatever_values_it_quotes(root: Path, shop: Path) -> None:
    assert evidence.values("On 2026-11-25, src/pricing.py:14 says `FREE_SHIPPING_OVER` is 50, VAT 0.2, see a.io/x") \
        == ["FREE_SHIPPING_OVER", "50", "0.2"]
    # 75 and 0.25 are not in the file: a derived or measured number often is not, so nothing marks it
    derived = _note(root, "Free shipping starts at $75 with tax at 0.25, by our sums.")
    assert "not in its evidence" not in item.item_text(root, derived) + listing(root).text
    assert _gone(root, derived) == {"file:src/pricing.py": None}  # the file never held them: nothing to look for
    path = node_path(root, derived)  # a mark the old check wrote is let go on the next save
    path.write_text(path.read_text().replace("---\n", "---\nx-hive-not-in-evidence:\n- '75'\n", 1))
    verbs.edit(root, derived, append="Checked.")
    assert "not-in-evidence" not in path.read_text()


def test_a_number_is_compared_as_a_value_not_as_characters(root: Path, shop: Path) -> None:
    rates = shop / "src" / "rates.py"
    rates.write_text("VAT = 0.20\nLIMIT = 1405\n")
    note = _note(root, "VAT is 0.2; the limit is 1405, not 40.", "src/rates.py")
    rates.write_text("VAT = 0.20\nLIMIT = 1405\nBURST = 9\n")
    assert _gone(root, note) == {"file:src/rates.py": []}  # 0.2 is 0.20
    rates.write_text("VAT = 0.20\nLIMIT = 1406\n")
    # 40 was never held: it is not a piece of 1405, so only 1405 is gone
    assert _gone(root, note) == {"file:src/rates.py": ["1405"]}


def test_a_changed_file_says_whether_the_values_the_note_quotes_are_still_there(root: Path, shop: Path) -> None:
    fact = _note(root, "Free shipping starts at $50.")
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    assert _gone(root, fact) == {"file:src/pricing.py": ["50"]}
    (shop / "src" / "pricing.py").write_text(PRICING + "\n# a comment\n")  # the fact holds, the file moved
    assert _gone(root, fact) == {"file:src/pricing.py": []}


def test_only_values_the_file_held_are_said_to_be_gone(root: Path, shop: Path) -> None:
    (shop / "src" / "rates.py").write_text("VAT = 0.2\n")
    both = _note(root, "Free shipping starts at $50; VAT is 0.2.", "src/pricing.py, src/rates.py")
    (shop / "src" / "rates.py").write_text("VAT = 0.25\n")
    (shop / "src" / "pricing.py").write_text(PRICING + "\n# moved\n")
    # 50 was never in rates.py, and is still in pricing.py
    assert _gone(root, both) == {"file:src/pricing.py": [], "file:src/rates.py": ["0.2"]}


def test_a_number_with_thousands_separators_is_one_value(root: Path, shop: Path) -> None:
    assert evidence.values("transcript 147,876 vs bounded 154,354 and 0.2") == ["147,876", "154,354", "0.2"]
    totals = shop / "src" / "totals.py"
    totals.write_text("TRANSCRIPT = 147876\nBOUNDED = 154354\n")
    note = _note(root, "Transcript 147,876; bounded 154,354.", "src/totals.py")
    totals.write_text("TRANSCRIPT = 147876\nBOUNDED = 150000\n")
    assert _gone(root, note) == {"file:src/totals.py": ["154,354"]}


# ── a part of a file ─────────────────────────────────────────────────────────

DESIGN = (
    "# Design\n\nIntro.\n\n## Costs\n\nReads cost 0.05.\n\n### Writes\n\nWrites cost 1.25.\n\n"
    "```\n# not a heading\n```\n\n## Rules\n\nReset past B*.\n"
)


def _design(shop: Path) -> Path:
    (shop / "docs").mkdir()
    path = shop / "docs" / "design.md"
    path.write_text(DESIGN)
    _git(shop, "add", "-A")
    _git(shop, "commit", "-m", "design")
    return path


def test_the_part_of_a_file_a_source_names() -> None:
    assert evidence.cited("docs/design.md#costs, src/pricing.py:14-20 @ 3f2a9c1 and src/pricing.py:14") == [
        ("docs/design.md", "#costs", ""), ("src/pricing.py", ":14-20", "3f2a9c1"), ("src/pricing.py", ":14", ""),
    ]
    lines = DESIGN.splitlines()
    start, end = evidence.span(lines, "#costs")  # type: ignore[misc]
    assert lines[start] == "## Costs" and lines[end] == "## Rules"  # its subsection and its code with it
    assert evidence.span(lines, "#not-a-heading") is None and evidence.span(lines, ":2-3") == (1, 3)
    assert evidence.slug("The cost law (J), again") == "the-cost-law-j-again"


def test_a_heading_pin_needs_review_only_when_its_part_changes(root: Path, shop: Path) -> None:
    path = _design(shop)
    address = _note(root, "Reads cost 0.05.", "docs/design.md#costs")
    target = "file:docs/design.md#costs"
    assert _states(root, address) == {target: deps.SAME}
    path.write_text("# Moved down\n\n" + DESIGN.replace("Reset past B*.", "Reset past 20k.") + "\n## Later\n\nMore.\n")
    assert _states(root, address) == {target: deps.SAME}  # changes elsewhere, and the part moved: not this note

    path.write_text(path.read_text().replace("Writes cost 1.25.", "Writes cost 2.50."))  # in its subsection
    dep = deps.check(root, load(root, address))[0]
    assert dep.state == deps.CHANGED and "-Writes cost 1.25." in dep.diff and "Reset past" not in dep.diff
    text = listing(root, diff=True).text
    assert "source changed: docs/design.md#costs" in text and "+Writes cost 2.50." in text

    assert deps.confirm(root, address) == [target]
    assert _states(root, address) == {target: deps.SAME}
    path.write_text(path.read_text().replace("## Costs", "## Prices"))  # the heading is gone
    assert _states(root, address) == {target: deps.DELETED}
    assert "docs/design.md#costs" in listing(root).text
    assert deps.confirm(root, address) == [target] and evidence.pins_of(load(root, address)) == []


def test_a_range_of_lines_is_unchanged_wherever_it_moves(root: Path, shop: Path) -> None:
    address = _note(root, "Free shipping starts at $50.", "src/pricing.py:1-2")
    target = "file:src/pricing.py:1-2"
    pricing = shop / "src" / "pricing.py"
    filler = "".join(f"# note {n}\n" for n in range(8))
    pricing.write_text("# Prices\n\n" + PRICING + filler + "\ndef tax(goods):\n    return goods\n")
    assert _states(root, address) == {target: deps.SAME}
    pricing.write_text(pricing.read_text().replace("= 50", "= 75"))
    dep = deps.check(root, load(root, address))[0]
    assert dep.state == deps.CHANGED and "+FREE_SHIPPING_OVER = 75" in dep.diff and "def tax" not in dep.diff
    assert _gone(root, address) == {target: ["50"]}


def test_a_part_the_file_does_not_have_pins_the_whole_file(root: Path, shop: Path) -> None:
    _design(shop)
    address = _note(root, "Reads cost 0.05.", "docs/design.md#no-such-heading and docs/design.md:400-410")
    assert _states(root, address) == {"file:docs/design.md": deps.SAME}


def test_a_line_cited_alone_is_checked_alone(root: Path, shop: Path) -> None:
    address = _note(root, "VAT is 20%.", "src/pricing.py:2")
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))  # line 1, not line 2
    assert _states(root, address) == {"file:src/pricing.py:2": deps.SAME}
    (shop / "src" / "pricing.py").write_text(PRICING.replace("0.2", "0.25"))
    assert _states(root, address) == {"file:src/pricing.py:2": deps.CHANGED}


def test_a_change_two_notes_are_based_on_is_one_entry_kept_at_once(root: Path, shop: Path) -> None:
    first = _note(root)
    second = _note(root, "VAT is 20%.", "src/pricing.py")
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    found = listing(root, diff=True)
    assert found.count == 1
    assert "! src/pricing.py changed · 2 notes based on it" in found.text
    assert "    Free shipping starts at $50." in found.text and "    VAT is 20%." in found.text
    assert found.text.count("+FREE_SHIPPING_OVER = 75") == 1  # the change, once

    [kept] = verbs.keep(root, "pricing.py", "the minimum is 75, VAT unchanged").lines
    assert kept.startswith("Kept 2 notes based on src/pricing.py (") and kept.endswith("]): the minimum is 75, VAT unchanged")
    assert "Free shipping starts at $50. [" in kept and "VAT is 20%. [" in kept  # each one kept, named
    assert not review.review(root).changed
    assert _states(root, first) == _states(root, second) == {"file:src/pricing.py": deps.SAME}
    log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=root, capture_output=True, text=True).stdout
    assert log.startswith("keep: what is based on src/pricing.py")  # one commit


def test_an_item_that_changed_checks_what_rests_on_it(root: Path, shop: Path) -> None:
    fact = _note(root)
    plans = [verbs.add(root, text, topic="shop/", based_on=[fact], new=True).node.address
             for text in ("Advertise free shipping", "Bundle two items")]
    verbs.edit(root, fact, "Free shipping starts at $75.")
    found = listing(root)
    assert found.count == 1 and "! Free shipping starts at $75. changed · 2 notes based on it" in found.text
    verbs.keep(root, fact, "both still make sense at $75")
    assert not {*plans} & review.review(root).changed


def test_a_change_kept_in_one_topic_leaves_what_others_rest_on_it_to_review(root: Path, shop: Path) -> None:
    fact = _note(root)
    ads = verbs.add(root, "Advertise free shipping", topic="ads/", based_on=[fact], new=True).node.address
    bundle = verbs.add(root, "Bundle two items", topic="shop/", based_on=[fact], new=True).node.address
    verbs.edit(root, fact, "Free shipping starts at $75.")
    [kept] = verbs.keep(root, fact, "the ads still hold", within="ads/").lines
    assert kept.startswith("Kept 1 note based on ") and " in ads/ (" in kept
    assert {ads, bundle} & review.review(root).changed == {bundle}
    with pytest.raises(HiveError, match="nothing in ads/ is to review"):
        verbs.keep(root, fact, within="ads/")


def test_a_snapshot_keeps_what_it_is_based_on_and_stops_flagging(root: Path, shop: Path) -> None:
    address = _note(root, "Run of 2026-11-30: free shipping at $50 converted 4% better.")
    (shop / "src" / "pricing.py").write_text(PRICING.replace("= 50", "= 75"))
    found = listing(root).text
    assert "? 1 says a date, maybe true then (" in found and "--snapshot" in found
    state = review.review(root)
    assert dated_ones(items.current(iter_nodes(root)), state) == {address: "2026-11-30"}

    verbs.keep(root, address, "the results of that run", snapshot=True)
    assert address not in review.review(root).changed
    assert listing(root).text == "Nothing waiting for review"
    shown = item.item_text(root, address)
    assert "A snapshot by you" in shown and ": the results of that run · true then" in shown
    assert evidence.pins_of(load(root, address))  # its sources stay


LONG = "".join(f"def step_{i}():\n    return {i}\n\n" for i in range(60)) + "def pin_of(x):\n    return x\n"


def _long(shop: Path) -> None:
    (shop / "src" / "steps.py").write_text(LONG)
    _git(shop, "add", "-A")
    _git(shop, "commit", "-m", "steps")


def _edit(shop: Path, old: str, new: str) -> None:
    path = shop / "src" / "steps.py"
    path.write_text(path.read_text().replace(old, new))


def test_a_whole_long_file_cited_is_told_to_name_what_was_read(root: Path, shop: Path) -> None:
    _long(shop)
    made = verbs.add(root, "`pin_of` returns what it is given", topic="shop/", sources=["src/steps.py"], new=True)
    assert made.hints == ["src/steps.py is 182 lines: name what you read, src/steps.py:120-160 or "
                          "src/steps.py#a-heading, so only a change there flags it"]
    assert not verbs.add(root, "Shipping is 50", topic="shop/", sources=["src/pricing.py"], new=True).hints
    assert not verbs.add(root, "step_3 returns 3", topic="shop/", sources=["src/steps.py:10-12"], new=True).hints


def test_a_change_elsewhere_in_a_whole_file_does_not_need_you(root: Path, shop: Path) -> None:
    _long(shop)
    address = verbs.add(root, "`pin_of` returns what it is given", topic="shop/", sources=["src/steps.py"],
                        new=True).node.address
    _edit(shop, "return 3\n", "return 33\n")
    state = review.review(root)
    assert address not in state.changed and state.elsewhere[address] == "nothing it names changed: pin_of"
    shown = listing(root)
    assert shown.count == 0 and "Nothing waiting for review; 1 changed elsewhere in the file they cite" in shown.text
    assert "pin_of" in listing(root, elsewhere=True).text
    verbs.keep(root, "steps.py", "only step_3 changed")
    assert address not in review.review(root).elsewhere


def test_a_change_to_what_an_item_names_still_needs_you(root: Path, shop: Path) -> None:
    _long(shop)
    named = verbs.add(root, "`pin_of` returns what it is given", topic="shop/", sources=["src/steps.py"],
                      new=True).node.address
    vague = verbs.add(root, "The steps run in order", topic="shop/", sources=["src/steps.py"], new=True).node.address
    numbers = verbs.add(root, "There are 60 steps", topic="shop/", sources=["src/steps.py"], new=True).node.address
    _edit(shop, "return 3\n", "return 33\n")
    state = review.review(root)
    assert {vague, numbers} <= state.changed  # it names nothing the file holds, or numbers only: Hive cannot tell
    _edit(shop, "    return x\n", "    return [x]\n")
    assert named in review.review(root).changed
