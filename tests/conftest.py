"""Every test starts from a clean environment, whatever the shell it runs in."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _clean_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Who is writing: an agent session exports HIVE_TRIGGER, and the tests check authorship themselves
    monkeypatch.delenv("HIVE_TRIGGER", raising=False)
    # Where: never the person's own hive, even for a test that forgets to say (it sets HIVE_HOME itself)
    monkeypatch.setenv("HIVE_HOME", str(tmp_path / "unset-hive-home"))
