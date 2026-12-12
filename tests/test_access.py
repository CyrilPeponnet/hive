"""Public access: the store of people, grants and agents, and the tokens Hive signs."""

import time
from pathlib import Path

import pytest

from hive.access import tokens
from hive.access.store import Access
from hive.core.store import HiveError


@pytest.fixture
def access(tmp_path: Path) -> Access:
    return Access(tmp_path / "access")


def test_the_store_is_readable_by_its_owner_only(tmp_path: Path, access: Access) -> None:
    for path in (access.folder, access.folder / "access.sqlite", access.folder / "key"):
        assert path.stat().st_mode & 0o077 == 0, path
    access.close()
    (tmp_path / "access" / "key").chmod(0o644)
    with pytest.raises(HiveError, match="can be read by others"):
        Access(tmp_path / "access")
    (tmp_path / "access" / "key").chmod(0o600)
    (tmp_path / "access").chmod(0o755)
    with pytest.raises(HiveError, match="can be read by others"):
        Access(tmp_path / "access")


def test_a_token_is_only_what_it_says_signed_by_this_key(access: Access) -> None:
    token = tokens.sign(access.secret, "session", 60, p="cyril")
    assert tokens.check(access.secret, token, "session")["p"] == "cyril"  # type: ignore[index]
    assert tokens.check(access.secret, token, "access") is None  # another kind
    assert tokens.check(b"another key, long enough to be one", token, "session") is None
    body, mac = token.split(".")
    forged = tokens._b64(tokens._unb64(body).replace(b"cyril", b"alexx")) + "." + mac
    assert tokens.check(access.secret, forged, "session") is None
    assert tokens.check(access.secret, tokens.sign(access.secret, "session", -1, p="cyril"), "session") is None
    assert tokens.check(access.secret, "not.a token", "session") is None


def test_the_key_can_come_from_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HIVE_ACCESS_KEY", "short")
    with pytest.raises(HiveError, match="too short"):
        Access(tmp_path / "a")
    monkeypatch.setenv("HIVE_ACCESS_KEY", "k" * 40)
    access = Access(tmp_path / "b")
    assert access.secret == b"k" * 40 and not (tmp_path / "b" / "key").exists()
    with pytest.raises(HiveError, match="HIVE_ACCESS_KEY"):
        access.rotate()


def test_an_invite_is_used_once_and_dies_with_its_person(access: Access) -> None:
    invite = access.invite("cyril", admin=True)
    assert access.use_invite(invite).name == "cyril"
    with pytest.raises(HiveError, match="used already"):
        access.use_invite(invite)
    again = access.invite("cyril")
    assert access.person("cyril").admin  # type: ignore[union-attr]  # inviting again keeps an admin one
    access.remove("cyril")
    access.invite("cyril")
    with pytest.raises(HiveError, match="not valid"):
        access.use_invite(again)  # from before the removal


def test_an_expired_invite_is_refused(access: Access, monkeypatch: pytest.MonkeyPatch) -> None:
    invite = access.invite("alex")
    later = time.time() + 16 * 60
    monkeypatch.setattr(tokens.time, "time", lambda: later)
    with pytest.raises(HiveError, match="not valid"):
        access.use_invite(invite)


def test_what_a_person_may_do_in_a_hive(access: Access) -> None:
    for name in ("cyril", "alex", "sam"):
        access.invite(name, admin=name == "cyril")
    access.group("eng", ["alex", "sam"])
    access.grant("trip", "eng", True, "read")
    access.grant("trip", "alex", False, "write")
    access.grant("research", "sam", False, "read")
    assert access.visible("cyril", ["trip", "research", "secret"]) == {"trip": "write", "research": "write", "secret": "write"}
    assert access.visible("alex", ["trip", "research", "secret"]) == {"trip": "write"}
    assert access.visible("sam", ["trip", "research", "secret"]) == {"trip": "read", "research": "read"}
    assert access.level("nobody", "trip") is None
    access.group("eng", ["alex"])
    assert access.level("sam", "trip") is None
    assert access.revoke("trip", "alex", False) and access.level("alex", "trip") == "read"
    access.group("eng", [])
    assert access.level("alex", "trip") is None and access.grants() == {"research": [("sam", False, "read")]}
    with pytest.raises(HiveError, match="no one named bob"):
        access.group("eng", ["bob"])
    with pytest.raises(HiveError, match="no group"):
        access.grant("trip", "eng", True, "read")


def test_an_agent_refreshes_once_per_token_and_a_reused_one_disconnects_it(access: Access) -> None:
    access.invite("alex")
    first = access.connect("alex", "trip", "client-1", "claude.ai")
    assert access.refresh(first, "client-2") is None  # another client's
    agent, second = access.refresh(first, "client-1")  # type: ignore[misc]
    assert agent.name == "claude.ai" and agent.hive == "trip"
    assert access.refresh(first, "client-1") is None  # used twice: stolen, or replayed
    assert access.agents() == [] and access.refresh(second, "client-1") is None


def test_disconnecting_and_removing_end_agents(access: Access) -> None:
    for name in ("alex", "sam"):
        access.invite(name)
    access.connect("alex", "trip", "c1", "claude.ai")
    access.connect("alex", "trip", "c2", "chatgpt")
    access.connect("sam", "trip", "c3", "claude.ai")
    assert access.disconnect("alex", "chatgpt") == 1
    assert [a.name for a in access.agents("alex")] == ["claude.ai"]
    access.remove("alex")
    assert [a.person for a in access.agents()] == ["sam"]
    access.rotate()
    assert access.agents() == []


def test_return_addresses_agents_may_use(access: Access) -> None:
    assert "claude.ai" in access.redirects()
    access.allow_redirect("Agents.Example.com")
    assert "agents.example.com" in access.redirects()
    access.allow_redirect("agents.example.com", allow=False)
    assert "agents.example.com" not in access.redirects()
    for bad in ("", "https://x.com/cb", "claude.ai"):
        with pytest.raises(HiveError):
            access.allow_redirect(bad)


def test_rotating_the_key_voids_what_it_signed(access: Access) -> None:
    session = tokens.sign(access.secret, "session", 60, p="cyril")
    access.rotate()
    assert tokens.check(access.secret, session, "session") is None


def test_hive_access_from_the_command_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from hive.cli.main import main

    monkeypatch.setenv("HIVE_HOME", str(tmp_path / "trip"))
    assert main(["init"]) == 0 and main(["hives", "add", "trip", str(tmp_path / "trip")]) == 0

    def run(*argv: str) -> tuple[int, str]:
        code = main(["access", *argv])
        out = capsys.readouterr()
        return code, out.out + out.err

    capsys.readouterr()
    assert run("invite", "cyril")[0] == 2  # no address yet
    code, said = run("invite", "cyril", "--admin", "--url", "https://hive.example.com/")
    assert code == 0 and "https://hive.example.com/invite#" in said
    assert "https://hive.example.com/invite#" in run("invite", "alex")[1]  # the address is remembered
    assert run("group", "eng", "alex")[0] == 0
    assert run("grant", "trip", "--group", "eng", "--write")[0] == 0
    assert run("grant", "nowhere", "alex")[0] == 2
    code, said = run()
    assert "cyril · admin · no passkey yet" in said and "eng: alex" in said and "trip: --group eng write" in said
    assert run("revoke", "trip", "--group", "eng")[0] == 0 and run("revoke", "trip", "--group", "eng")[0] == 2
    assert run("remove", "alex")[0] == 0 and run("remove", "alex")[0] == 2
    assert run("frobnicate")[0] == 2
