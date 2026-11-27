"""The commands as they are typed: what several words mean, batches over several lines, moves that keep a branch."""

import io
from pathlib import Path

import pytest

from hive import brief, mcp_server, notebook
from hive.cli import batch_commands, main
from hive.store import HiveError, handles, init_hive, iter_nodes, load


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


@pytest.fixture
def cli(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the CLI against the test hive: (exit code, stdout, stderr)."""
    monkeypatch.setenv("HIVE_HOME", str(root))
    monkeypatch.setenv("HIVE_PLAIN", "0")

    def run(*argv: str, stdin: str = "") -> tuple[int, str, str]:
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        capsys.readouterr()
        code = main(list(argv))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run


def _id(root: Path, address: str) -> str:
    return handles(iter_nodes(root))[address]


def _relies_on(root: Path, address: str) -> set[str]:
    return {link.to for link in load(root, address).links if link.rel == "depends-on"}  # type: ignore[union-attr]


def _parents(root: Path, address: str) -> list[str]:
    return notebook.parents_of(load(root, address))  # type: ignore[arg-type]


# ── about: a subject whole ────────────────────────────────────────────────────


def test_a_long_subject_is_cut_short_unless_all_is_asked(cli, root: Path) -> None:
    for n in range(30):
        notebook.note(root, f"Finding number {n}.", ["big"], evidence="a run")
    cut = brief.about_text(root, "big")
    assert "Finding number 0." not in cut or "Finding number 29." not in cut
    assert "… 5 more; all=true lists them" in cut
    whole = brief.about_text(root, "big", whole=True)
    assert all(f"Finding number {n}." in whole for n in range(30)) and "more;" not in whole
    assert "Finding number 0." in mcp_server.call(root, "hive_about", {"subject": "big", "all": "true"})
    assert "Finding number 29." in mcp_server.call(root, "hive_about", {"subject": "big", "all": "true"})
    code, out, _ = cli("about", "big", "--all")
    assert code == 0 and "Finding number 0." in out and "Finding number 29." in out


# ── batch: a command over several lines ───────────────────────────────────────


def test_a_batch_reads_a_quote_over_several_lines_and_a_trailing_backslash() -> None:
    text = (
        "# the trip\n"
        "note 'Kyoto: two nights.\n"
        "\n"
        "  Near the station.' --about trip\n"
        "todo 'Book the trains' \\\n"
        "  --about trip\n"
    )
    assert batch_commands(text) == [
        (2, ["note", "Kyoto: two nights.\n\n  Near the station.", "--about", "trip"]),
        (5, ["todo", "Book the trains", "--about", "trip"]),
    ]
    with pytest.raises(HiveError, match="line 3: a quote opened here is never closed"):
        batch_commands("note 'fine' --about trip\n\nnote 'never closed --about trip\n")


def test_a_batch_writes_a_note_of_several_paragraphs_and_names_the_line_that_fails(cli, root: Path) -> None:
    code, out, _ = cli("batch", "-m", "Kyoto", stdin="note 'Kyoto: two nights.\n\nNear the station.' --about trip --name kyoto\n")
    assert code == 0 and "1 change in one commit" in out
    assert load(root, "trip/kyoto").content.strip() == "Kyoto: two nights.\n\nNear the station."  # type: ignore[union-attr]
    code, _, error = cli("batch", "-m", "Osaka", stdin="note 'Osaka.' --about trip\n\ndone 'no such thing'\n")
    assert code == 2 and "line 3 (done): nothing matches" in error and "nothing was changed" in error
    assert not any("osaka" in n.address for n in iter_nodes(root))
    code, _, error = cli("batch", stdin="note 'Nara.' --about trip\nnote --no-such-option x\n")
    assert code == 2 and "line 2: hive note cannot take these arguments" in error
    assert not any("nara" in n.address for n in iter_nodes(root))


# ── an option written about, not swallowed ────────────────────────────────────


def test_an_option_in_code_is_written_about_and_one_in_prose_was_swallowed(root: Path) -> None:
    node = notebook.note(root, "Give the subject with `--about`; a fence too:\n```\nhive note x --under y\n```", ["cli"])
    assert "`--about`" in load(root, node.address).content  # type: ignore[union-attr]
    with pytest.raises(HiveError, match="swallowed"):
        notebook.note(root, "Rate limits --about limits", ["cli"])
