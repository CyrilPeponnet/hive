import json
import subprocess
from pathlib import Path

import pytest

from hive.cli.main import batch_commands, main
from hive.core.store import HiveError, about, iter_nodes, load
from hive.model import verbs
from hive.model.words import read_words
from hive.tracking import deps


@pytest.fixture
def hive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Path:
    root = tmp_path / "hive"
    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    capsys.readouterr()
    return root


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_words_are_read_by_what_they_contain() -> None:
    typed = read_words(["Call", "the", "bank", "@todo", "home/", "https://bank.example"])
    assert (typed.text, typed.tags, typed.topic, typed.url) == ("Call the bank", ["@todo"], "home/", "https://bank.example")
    assert read_words(["node.js", "config.py"]).text == "node.js config.py"
    with pytest.raises(HiveError, match="two topics"):
        read_words(["a/", "b/"])


def test_add_says_what_it_made_and_where(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "add", "Gion is busiest 5-7pm", "trip/kyoto/", "--source", "japan-guide.com")
    assert code == 0
    assert "✓ New topic trip/kyoto/" in out
    assert 'Finding "Gion is busiest 5-7pm"' in out and "· source: japan-guide.com" in out
    _, out = run(capsys, "add", "Call", "the", "bank", "@todo")
    assert "in inbox/" in out and "move it: hive move" in out


def test_a_folder_fills_in_a_missing_topic(hive: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "use", "dev/billing/")
    assert "topic: dev/billing/" in (tmp_path / ".hive.yaml").read_text()
    _, out = run(capsys, "add", "Retries back off with jitter")
    assert "in dev/billing/" in out and "(from .hive.yaml)" in out
    _, out = run(capsys, "add", "Buy milk", "home/")
    assert "in home/" in out
    _, out = run(capsys, "use")
    assert out.startswith("dev/billing/")


def test_list_shows_a_topic_and_nothing_shows_the_home(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, out = run(capsys)
    assert out.startswith("An empty hive") and "hive serve" in out and "hive mcp" in out
    run(capsys, "add", "Nara or Uji?", "trip/", "@todo")
    _, out = run(capsys, "list", "trip/")
    assert out.startswith("trip/") and "To do        ○ Nara or Uji? [" in out
    _, out = run(capsys)
    assert out.startswith("Home ") and "Trip" in out and "○ 1 open" in out
    assert str(hive.resolve()) in (hive.parent / "visits.json").read_text()  # the person's visit, beside the hives
    _, out = run(capsys, "list", "--json", "@todo")
    assert json.loads(out)[0]["kind"] == "to-do"


def test_done_based_on_something_decides(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "add", "Rail pass or single tickets?", "trip/", "@todo")
    run(capsys, "add", "Single tickets cost 51k each", "trip/", "--source", "smartex")
    code, out = run(capsys, "done", "rail pass", "Single", "tickets", "--based-on", "51k")
    assert code == 0 and 'Decided "Rail pass or single tickets?"' in out and "→ Single tickets" in out


def test_review_exits_1_while_something_is_to_review_and_keep_clears_it(
        hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "add", "We land at 18:40", "trip/", "--source", "booking")
    run(capsys, "add", "Train to Shinjuku", "trip/", "--based-on", "18:40")
    assert run(capsys, "review") == (0, "Nothing waiting for review\n")
    run(capsys, "edit", "18:40", "We land at 22:50")
    code, out = run(capsys, "review", "--diff")
    assert code == 1 and out.startswith("To review · 1\n") and "Train to Shinjuku" in out and "+We land at 22:50" in out
    code, out = run(capsys, "keep", "Shinjuku", "trains", "run", "until", "midnight")
    assert code == 0 and 'Kept "Train to Shinjuku": trains run until midnight' in out
    assert run(capsys, "review")[0] == 0


def test_link_move_tag_and_delete(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "add", "Mika says last bus 23:30", "tokyo/")
    run(capsys, "add", "Take the bus", "trip/")
    _, out = run(capsys, "link", "Take the bus", "based-on", "last bus")
    assert "· based on: Mika says last bus 23:30" in out
    _, out = run(capsys, "move", "last bus", "trip/")
    assert 'Moved "Mika says last bus 23:30" to trip/' in out
    assert "matches 2" in run(capsys, "tag", "bus", "@pinned")[1]
    run(capsys, "tag", "Take the bus", "@pinned")
    assert any(n.pinned for n in iter_nodes(hive))
    code, out = run(capsys, "delete", "Mika")
    assert code == 2 and "link to it" in out


def test_a_batch_reads_a_quote_over_several_lines_and_a_trailing_backslash() -> None:
    text = "# the trip\nadd 'Kyoto: two nights.\n\n  Near the station.' trip/\nadd 'Book the trains' \\\n  @todo trip/\n"
    assert batch_commands(text) == [
        (2, ["add", "Kyoto: two nights.\n\n  Near the station.", "trip/"]),
        (5, ["add", "Book the trains", "@todo", "trip/"]),
    ]
    with pytest.raises(HiveError, match="line 3: a quote opened here is never closed"):
        batch_commands("add 'fine' trip/\n\nadd 'never closed trip/\n")


def batch(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, text: str) -> tuple[int, str]:
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    return run(capsys, "batch", "-m", "together")


def test_a_batch_is_one_commit_or_none(hive: Path, capsys: pytest.CaptureFixture[str],
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    code, out = batch(capsys, monkeypatch, "add 'Bursts of 20.' limits/ --name burst\n"
                                           "add 'A token bucket' plans/ --name bucket --based-on limits/burst\n")
    assert code == 0 and "in one commit: together" in out
    assert [d.state for d in deps.check(hive, load(hive, "plans/bucket"))] == [deps.SAME]
    code, out = batch(capsys, monkeypatch, "add 'Osaka.' trip/\n\ndone 'no such thing'\n")
    assert code == 2 and "line 3 (done)" in out and "nothing was changed" in out
    assert not any("osaka" in n.address for n in iter_nodes(hive))
    assert batch(capsys, monkeypatch, "list trip/\n")[0] == 2


def test_read_and_context(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "add", "Metric units", "trip/", "@pinned")
    run(capsys, "add", "Gion is busiest 5-7pm", "trip/", "--source", "japan-guide.com")
    _, out = run(capsys, "read", "gion")
    assert "Finding in trip/" in out and "Source       japan-guide.com" in out
    _, out = run(capsys, "context", "trip/")
    assert "Pinned: every agent sees these\n- Metric units" in out and "Findings" in out


def test_completion_offers_topics_tags_and_names(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import argparse

    from hive.cli.main import complete

    run(capsys, "add", "Book the ryokan", "trip/kyoto/", "@todo", "@ask-sam")
    asked = argparse.Namespace(hive=str(hive))
    assert complete("t", asked) == ["trip/", "trip/kyoto/"]
    assert complete("@a", asked) == ["@ask-sam"]
    assert complete("book", asked) == ["book-the-ryokan"]


def test_completion_offers_your_hives_and_what_is_in_them(hive: Path, tmp_path: Path,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    import argparse

    from hive.cli.main import complete, complete_hive, complete_hives

    other = tmp_path / "mika"
    run(capsys, "--hive", str(other), "init")
    run(capsys, "--hive", str(other), "add", "Last bus at 22:45", "tokyo/")
    run(capsys, "hives", "add", "mika", str(other))
    asked = argparse.Namespace(hive=str(hive))
    assert complete_hive("m") == ["mika"]
    assert complete("mi", asked) == ["mika:"]
    assert complete("mika:", asked) == ["mika:last-bus-at-22-45", "mika:tokyo/"]
    assert complete_hives("", argparse.Namespace(what=[])) == ["add", "switch", "remove"]
    assert complete_hives("", argparse.Namespace(what=["switch"])) == ["mika"]
    assert complete_hives("", argparse.Namespace(what=["remove"])) == ["mika"]


def test_ruled_out_closes_a_lead_that_went_nowhere() -> None:
    from hive.cli.main import build_parser, parse

    assert parse(build_parser(), ["done", "nara", "no free day", "--ruled-out"]).ruled_out


def test_hives_are_listed_by_name_and_used_with_hive(hive: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    other = tmp_path / "other"
    assert main(["--hive", str(other), "init"]) == 0
    run(capsys, "--hive", str(other), "add", "Sam wants a ryokan", "trip/")
    _, out = run(capsys, "hives")
    assert "No hives listed" in out
    assert run(capsys, "hives", "add", "mine", str(hive))[0] == 0
    assert run(capsys, "hives", "add", "friend", str(other))[0] == 0
    assert run(capsys, "hives", "add", "a.b", str(other))[0] == 2
    assert "is not a hive" in run(capsys, "hives", "add", "nothing", str(tmp_path / "nothing"))[1]
    _, out = run(capsys, "hives")
    assert out.splitlines() == [f"* mine    {hive}", f"  friend  {other}"]
    _, out = run(capsys, "--hive", "friend", "list", "trip/")
    assert "Sam wants a ryokan" in out
    _, out = run(capsys, "hives", "remove", "friend")
    assert "not touched" in out and other.is_dir()
    code, out = run(capsys, "hives", "remove", "friend")
    assert code == 2 and "no hive named 'friend' (yours: mine)" in out


def test_switching_hives_by_name(hive: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                 monkeypatch: pytest.MonkeyPatch) -> None:
    other = tmp_path / "other"
    assert main(["--hive", str(other), "init"]) == 0
    run(capsys, "--hive", str(other), "add", "Sam wants a ryokan", "trip/")
    run(capsys, "hives", "add", "mine", str(hive))
    run(capsys, "hives", "add", "friend", str(other))
    code, out = run(capsys, "hives", "switch", "friend")
    assert code == 0 and "HIVE_HOME is set" in out  # it comes first
    monkeypatch.delenv("HIVE_HOME")
    assert run(capsys, "hives")[1].splitlines() == [f"  mine    {hive}", f"* friend  {other}"]
    assert "Sam wants a ryokan" in run(capsys, "list", "trip/")[1]
    assert run(capsys, "hives", "add", "third", str(hive))[0] == 0  # the switch stays
    assert "* friend" in run(capsys, "hives")[1]
    assert run(capsys, "hives", "switch", "nobody")[0] == 2
    monkeypatch.setenv("HIVE_HOME", str(hive))  # never the person's own ~/.hive, once the switch is gone
    run(capsys, "hives", "remove", "friend")
    assert "Sam wants a ryokan" not in run(capsys, "hives")[1]
    code, out = run(capsys, "use", "mine")
    assert code == 2 and "hive hives switch mine" in out and not (Path.cwd() / ".hive.yaml").exists()


def test_an_item_in_a_listed_hive_is_named_by_it(hive: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = tmp_path / "research"
    repo.mkdir()
    assert main(["--hive", str(repo / "notebook"), "init", "--in-repo"]) == 2  # not a repository yet
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "README.md").write_text("code\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], check=True)
    assert main(["--hive", str(repo / "notebook"), "init", "--in-repo"]) == 0
    run(capsys, "--hive", str(repo / "notebook"), "add", "Caching halves the cost", "cost/", "--name", "halves")
    run(capsys, "hives", "add", "research", str(repo / "notebook"))
    code, out = run(capsys, "add", "Cache the prompt", "dev/", "--source", "research:cost/halves")
    assert code == 0 and "source: research:cost/halves" in out
    node = next(n for n in iter_nodes(hive) if n.title == "Cache the prompt")
    assert [link.to for link in node.links] == [f"git+file://{repo.resolve()}#notebook/cost/halves.md"]
    _, out = run(capsys, "read", "research:cost/halves")
    assert "In another hive: research:cost/halves @" in out and "Cache the prompt" in out
    code, out = run(capsys, "add", "Something", "--source", "elsewhere:cost/halves")
    assert code == 2 and "no hive named 'elsewhere' (yours: research)" in out
    run(capsys, "hives", "remove", "research")
    _, out = run(capsys, "read", "Cache the prompt")
    assert "research: notebook/cost/halves" in out  # not listed: by its folder, as before


def test_open_says_how_to_start_a_server_when_none_runs(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "open")
    assert code != 0 and "hive serve --install" in out


def test_the_service_takes_port_8800_and_a_one_off_serve_any(monkeypatch: pytest.MonkeyPatch, hive: Path,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    from hive.web import service

    asked: list[int] = []
    monkeypatch.setattr(service, "install", lambda root, port, **_: asked.append(port) or service.url(port))
    code, out = run(capsys, "serve", "--install")
    assert code == 0 and asked == [8800] and "runs at login" in out
    run(capsys, "serve", "--install", "--port", "8801")
    assert asked == [8800, 8801]


def test_undo_takes_back_the_last_change_and_never_the_hive(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "add", "Mika says last bus 23:30", "tokyo/")
    code, out = run(capsys, "undo")
    assert code == 0 and out.startswith("✓ Undid ") and "Mika says last bus" in out and not iter_nodes(hive)
    code, out = run(capsys, "undo")
    assert code == 2 and "that change made the hive" in out


def test_a_hive_says_what_it_is_for_in_its_index_and_init_can_say_it(hive: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert run(capsys, "about") == (0, 'Nothing said yet: hive about "what goes in it, and what does not"\n')
    code, said = run(capsys, "about", "Trips:", "where,", "when", "and", "the", "bookings.")
    assert code == 0 and about(hive) == "Trips: where, when and the bookings." and "description: 'Trips:" in (hive / "index.md").read_text()
    assert run(capsys, "about", "x" * 301)[0] != 0 and about(hive) == "Trips: where, when and the bookings."
    other = tmp_path / "other"
    assert main(["--hive", str(other), "init", "--about", "Garden beds and seeds."]) == 0 and about(other) == "Garden beds and seeds."


def test_hives_made_from_outside_go_in_one_folder_of_the_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import argparse

    from hive.cli.main import _tilde, hives_folder

    monkeypatch.setenv("HOME", str(tmp_path))
    assert hives_folder(argparse.Namespace(public="", hives_folder="")) is None  # not served from outside: none
    assert hives_folder(argparse.Namespace(public="https://h.example", hives_folder="")) == tmp_path / "hives"
    assert hives_folder(argparse.Namespace(public="https://h.example", hives_folder=str(tmp_path / "x"))) == tmp_path / "x"
    assert _tilde(tmp_path / "hives") == "~/hives"  # as the start says it


def test_sync_every_sets_how_often_hive_serve_syncs_this_clone(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import subprocess

    code, out = run(capsys, "sync", "--every", "5m")
    assert code == 0 and "every 5m" in out
    assert subprocess.run(["git", "config", "hive.syncEvery"], cwd=hive, capture_output=True, text=True).stdout.strip() == "300"
    assert run(capsys, "sync", "--every", "off")[0] == 0
    assert subprocess.run(["git", "config", "hive.syncEvery"], cwd=hive, capture_output=True).returncode == 1
    code, out = run(capsys, "sync", "--every", "7m")
    assert code != 0 and "one of off, 1m, 5m" in out


def test_review_takes_a_topic(hive: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fact = verbs.add(hive, "The ferry leaves at 9:00", topic="trip/", new=True).node.address
    verbs.add(hive, "Take the 9:00 ferry", topic="trip/", based_on=[fact], new=True)
    verbs.add(hive, "Book the hotel by the pier", topic="stay/", based_on=[fact], new=True)
    verbs.edit(hive, fact, "The ferry leaves at 9:30")
    code, out = run(capsys, "review", "stay/")
    assert code == 1 and "Book the hotel" in out and "Take the 9:00 ferry" not in out
    _, out = run(capsys, "review")
    assert "Book the hotel" in out and "Take the 9:00 ferry" in out
