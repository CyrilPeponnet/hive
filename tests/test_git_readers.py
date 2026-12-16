"""The git processes kept open to read with: so many at most, and one that stopped is no trouble."""

from pathlib import Path

import pytest

from hive.core import git


def test_readers_are_bounded_even_when_one_stopped_by_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(git, "_READERS", {})
    monkeypatch.setattr(git, "_READERS_MOST", 2)
    (tmp_path / "plain").mkdir()
    git._reader(tmp_path / "plain")[0].stdin.close()  # type: ignore[union-attr]  # as read() does once git stopped by itself
    for name in "abc":
        (tmp_path / name).mkdir()
        git.init(tmp_path / name)
        assert git.read("HEAD", tmp_path / name) is None
    assert [Path(key).name for key in git._READERS] == ["b", "c"]
    for key in list(git._READERS):
        git._close(key)
