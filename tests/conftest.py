"""Every test starts from a clean environment, whatever the shell it runs in."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from hive.core import log


@pytest.fixture(autouse=True)
def _clean_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    isolated(monkeypatch, tmp_path)
    yield
    log.stop()  # a server a test ran set up Hive's log: the next test starts without


def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Nothing of the person's: their hives, cache, home, log levels and git settings; a fixture wider than a test
    calls it itself."""
    # Who is writing: an agent session exports HIVE_TRIGGER (or AI_AGENT, CLAUDECODE), and the tests
    # check authorship themselves
    for name in ("HIVE_TRIGGER", "AI_AGENT", "CLAUDECODE"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HIVE_GITHUB_APP_ID", "HIVE_GITHUB_APP_KEY", "HIVE_GITHUB_API"):  # never the person's GitHub App
        monkeypatch.delenv(name, raising=False)
    for name in ("HIVE_LOG", "HIVE_LOG_FORMAT"):  # nor their log levels
        monkeypatch.delenv(name, raising=False)
    # Where: never the person's own hive, even for a test that forgets to say (it sets HIVE_HOME itself)
    monkeypatch.setenv("HIVE_HOME", str(tmp_path / "unset-hive-home"))
    monkeypatch.setenv("HIVE_CONFIG", str(tmp_path / "hives.yaml"))  # never the person's list of hives
    monkeypatch.setenv("HIVE_CACHE", str(tmp_path / "cache"))  # nor their cache
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # nor anything under ~ (~/hives, where hives made from outside go)
    # nor their git settings: their key would sign every commit made here
    settings = tmp_path / "gitconfig"
    settings.write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n[gc]\n\tauto = 0\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
