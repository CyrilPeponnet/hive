"""Hive always on: one token that stays, the servers that run, and the service, never installed for real."""

import os
import plistlib
import socket
import stat
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from hive.core import hives
from hive.core.store import HiveError, init_hive
from hive.web import service


class Runner:
    """Records the commands it is given instead of running them."""

    def __init__(self, failing: str = "") -> None:
        self.said: list[list[str]] = []
        self.failing = failing

    def __call__(self, command: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self.said.append(list(command))
        code = 1 if self.failing and self.failing in command else 0
        return subprocess.CompletedProcess(list(command), code, "", "it went wrong" if code else "")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    init_hive(tmp_path / "hive")
    return tmp_path / "hive"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_the_token_is_made_once_and_kept_for_you_only() -> None:
    made = service.token()
    file = hives.config_file().parent / "token"
    assert service.token() == made and file.read_text().strip() == made
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert service.url(8800, "trip") == f"http://127.0.0.1:8800/?token={made}#/p/trip"


def test_a_server_that_stopped_is_forgotten_and_the_service_comes_first(root: Path) -> None:
    with socket.socket() as one, socket.socket() as two:
        for sock in (one, two):
            sock.bind(("127.0.0.1", 0))
            sock.listen()
        service.announce(one.getsockname()[1], root, False)
        service.announce(two.getsockname()[1], root, True)
        gone = service.announce(_free_port(), root, False)
        found = service.running()
        assert [said["service"] for said in found] == [True, False] and not gone.exists()
        assert service.opening(root, "trip").startswith(f"http://127.0.0.1:{two.getsockname()[1]}/?token=")


def test_open_says_how_to_start_one_and_finds_a_listed_hive_under_its_name(root: Path, tmp_path: Path) -> None:
    with pytest.raises(HiveError, match="hive serve --install"):
        service.opening(root)
    other = tmp_path / "mika"
    init_hive(other)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        service.announce(sock.getsockname()[1], root, True)
        with pytest.raises(HiveError, match="hive hives add"):
            service.opening(other)
        hives.add("mika", str(other))
        assert f":{sock.getsockname()[1]}/h/mika/?token=" in service.opening(other)


def test_on_macos_a_launchd_agent_runs_it_at_login_and_whenever_it_stops(root: Path, tmp_path: Path) -> None:
    home, run = tmp_path / "home", Runner()
    address = service.install(root, _free_port(), platform="darwin", home=home, run=run)
    plist = home / "Library" / "LaunchAgents" / f"{service.LABEL}.plist"
    said = plistlib.loads(plist.read_bytes())
    assert said["RunAtLoad"] and said["KeepAlive"] and said["StandardOutPath"].endswith("Library/Logs/hive.log")
    program = said["ProgramArguments"]
    assert program[1:4] == ["--hive", str(root.resolve()), "serve"] and "--service" in program
    assert said["EnvironmentVariables"]["HIVE_CONFIG"] == str(hives.config_file())
    assert run.said[-1] == ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)]
    assert address.startswith("http://127.0.0.1:") and service.token() in address
    assert service.uninstall(platform="darwin", home=home, run=run) == plist and not plist.exists()
    assert run.said[-1] == ["launchctl", "bootout", f"gui/{os.getuid()}/{service.LABEL}"]
    assert service.uninstall(platform="darwin", home=home, run=run) is None


def test_on_linux_a_systemd_user_unit_restarts_it(root: Path, tmp_path: Path) -> None:
    home, run = tmp_path / "home", Runner()
    service.install(root, 8899, platform="linux", home=home, run=run)
    unit = (home / ".config" / "systemd" / "user" / "hive.service").read_text()
    assert "Restart=always" in unit and "--port 8899" in unit and "WantedBy=default.target" in unit
    assert ["systemctl", "--user", "enable", "--now", "hive.service"] in run.said
    with pytest.raises(HiveError, match="enable --now hive.service failed: it went wrong"):
        service.install(root, 8899, platform="linux", home=home, run=Runner(failing="enable"))


def test_it_is_not_installed_on_a_port_in_use_nor_where_there_is_no_service(root: Path, tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        with pytest.raises(HiveError, match="already listens"):
            service.install(root, sock.getsockname()[1], platform="darwin", home=tmp_path, run=Runner())
    with pytest.raises(HiveError, match="no service for win32"):
        service.install(root, platform="win32", home=tmp_path, run=Runner())


def test_the_service_path_is_where_git_is_not_this_shells(monkeypatch) -> None:
    from hive.web import service

    monkeypatch.setenv("PATH", "/a/session/shim:/usr/bin:/bin")
    path = service._environment()["PATH"].split(":")
    assert "/a/session/shim" not in path and "/usr/bin" in path


def test_the_service_finds_what_signs_commits(monkeypatch) -> None:
    from hive.web import service

    found = {"git": "/usr/bin/git", "gpg": "/opt/signer/bin/gpg"}
    monkeypatch.setattr(service.shutil, "which", found.get)
    assert "/opt/signer/bin" in service._environment()["PATH"].split(":")


def test_servers_starting_together_share_one_token() -> None:
    from concurrent.futures import ThreadPoolExecutor

    from hive.web import service

    with ThreadPoolExecutor(8) as pool:
        tokens = set(pool.map(lambda _: service.token(), range(32)))
    assert len(tokens) == 1 and (service.config_dir() / "token").read_text().strip() in tokens
    assert not list(service.config_dir().glob(".token-*"))


def test_installed_with_public_it_serves_from_outside_too_until_installed_again_without(root: Path, tmp_path: Path) -> None:
    home, run = tmp_path / "home", Runner()
    plist = home / "Library" / "LaunchAgents" / f"{service.LABEL}.plist"
    service.install(root, _free_port(), public="https://hive.example.com", public_port=_free_port(), platform="darwin", home=home, run=run)
    program = plistlib.loads(plist.read_bytes())["ProgramArguments"]
    assert program[-4:-1] == ["--public", "https://hive.example.com", "--public-port"]
    service.install(root, _free_port(), platform="darwin", home=home, run=run)
    assert "--public" not in plistlib.loads(plist.read_bytes())["ProgramArguments"]
    outside = _free_port()
    service.install(root, _free_port(), public="https://hive.example.com", public_port=outside, platform="linux", home=home, run=run)
    unit = (home / ".config" / "systemd" / "user" / "hive.service").read_text()
    assert f"--public https://hive.example.com --public-port {outside}" in unit
    service.install(root, _free_port(), public="https://hive.example.com", public_port=_free_port(), hives_folder=tmp_path / "made",
                    platform="darwin", home=home, run=run)
    assert plistlib.loads(plist.read_bytes())["ProgramArguments"][-2:] == ["--hives-folder", str(tmp_path / "made")]


def test_it_is_not_installed_with_public_where_something_listens_on_its_port(root: Path, tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        taken = sock.getsockname()[1]
        with pytest.raises(HiveError, match=f"already listens on port {taken}.*--public-port"):
            service.install(root, _free_port(), public="https://hive.example.com", public_port=taken,
                            platform="darwin", home=tmp_path, run=Runner())
        service.install(root, _free_port(), public_port=taken, platform="darwin", home=tmp_path, run=Runner())  # unused without --public
