"""Public access: the store of people, grants and agents, and the tokens Hive signs."""

import time
from concurrent.futures import ThreadPoolExecutor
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
    assert access.save_passkey(invite, "key-1", b"k", 0).name == "cyril"
    with pytest.raises(HiveError, match="used already"):
        access.save_passkey(invite, "key-2", b"k", 0)
    again = access.invite("cyril")
    assert access.person("cyril").admin  # type: ignore[union-attr]  # inviting again keeps an admin one
    access.invite("dana", admin=True)
    access.remove("cyril")
    access.invite("cyril")
    with pytest.raises(HiveError, match="not valid"):
        access.save_passkey(again, "key-3", b"k", 0)  # from before the removal


def test_an_expired_invite_is_refused(access: Access, monkeypatch: pytest.MonkeyPatch) -> None:
    invite = access.invite("alex")
    later = time.time() + 16 * 60
    monkeypatch.setattr(tokens.time, "time", lambda: later)
    with pytest.raises(HiveError, match="not valid"):
        access.save_passkey(invite, "key-4", b"k", 0)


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


def test_a_key_too_short_to_sign_with_is_refused(access: Access) -> None:
    (access.folder / "key").write_text("")
    with pytest.raises(HiveError, match="too short"):
        _ = access.secret
    access.rotate()
    assert len(access.secret) >= 32 and not list(access.folder.glob(".key.*"))


def test_a_group_left_empty_by_a_removal_takes_its_grants_with_it(access: Access) -> None:
    for name in ("cyril", "alex", "bob"):
        access.invite(name, admin=name == "cyril")
    access.group("ops", ["alex"])
    access.grant("secret", "ops", True, "write")
    access.remove("alex")
    access.group("ops", ["bob"])
    assert access.level("bob", "secret") is None


def test_the_last_admin_is_kept(access: Access) -> None:
    access.invite("cyril", admin=True)
    for change in (lambda: access.remove("cyril"), lambda: access.set_admin("cyril", False)):
        with pytest.raises(HiveError, match="last admin"):
            change()


def test_return_addresses_are_hosts_with_a_dot_and_a_star_for_those_under_one(access: Access) -> None:
    for host in ("com", "localhost2", "a b.com", "*.com", "https://x.com"):
        with pytest.raises(HiveError):
            access.allow_redirect(host)
    access.allow_redirect("agents.example.com")
    access.allow_redirect("*.tools.example.org")


def test_a_wrong_refresh_token_is_refused_and_only_the_one_before_disconnects(access: Access) -> None:
    access.invite("alex")
    token = access.connect("alex", "trip", "client-1", "agent")
    agent_id = token.split(".")[0]
    assert access.holder(f"{agent_id}.guessed", "client-1") is None and access.agent(agent_id) is not None
    refreshed = access.refresh(token, "client-1")
    assert refreshed is not None
    assert access.holder(token, "client-1") is None and access.agent(agent_id) is None  # the one before: stolen


def test_forgetting_a_passkey_signs_its_person_out_and_keeps_the_last_one(access: Access) -> None:
    access.save_passkey(access.invite("alex"), "phone", b"k", 0)
    with pytest.raises(HiveError, match="only passkey"):
        access.forget("alex", "phone")
    access.save_passkey(access.invite("alex"), "laptop", b"k", 0)
    session = tokens.sign(access.secret, "session", 60, p="alex", g=access.person("alex").gen, t=0)  # type: ignore[union-attr]
    access.forget("alex", "phone")
    assert [p["id"] for p in access.passkeys("alex")] == ["laptop"] and access.passkey("phone") is None
    assert access.signed(session, "session") is None
    with pytest.raises(HiveError, match="no such passkey"):
        access.forget("alex", "phone")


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


def test_the_last_admin_stays_one(access: Access) -> None:
    access.invite("cyril", admin=True)
    access.invite("alex")
    assert access.last_admin("cyril") and not access.last_admin("alex")
    with pytest.raises(HiveError, match="last admin"):
        access.set_admin("cyril", False)
    access.set_admin("alex", True)
    assert not access.last_admin("cyril")
    access.set_admin("cyril", False)
    assert not access.person("cyril").admin and access.last_admin("alex")  # type: ignore[union-attr]
    with pytest.raises(HiveError, match="no one named"):
        access.set_admin("sam", True)


APPLE = "fbfc3007-154e-4ecc-8c0b-6e020557d7bd"


def test_a_passkey_keeps_its_device_where_it_lives_and_what_saved_it(access: Access) -> None:
    access.save_passkey(access.invite("cyril", admin=True), "laptop", b"k", 0)
    access.save_passkey(access.invite("cyril", device="  iPhone "), "phone", b"k", 0, provider=APPLE, synced=True,
                        saved_from="Safari on iPhone")
    laptop, phone = access.passkeys("cyril")
    assert (laptop["device"], laptop["provider"], laptop["synced"], laptop["savedFrom"]) == ("", "", None, "")
    assert (phone["device"], phone["provider"], phone["synced"], phone["savedFrom"]) == ("iPhone", APPLE, True, "Safari on iPhone")
    access.passkey_used("laptop", 1, synced=False)
    access.passkey_used("phone", 1)  # not told: what was known stays
    assert [k["synced"] for k in access.passkeys("cyril")] == [False, True]
    access.rename_passkey("cyril", "laptop", "work laptop")
    assert access.passkeys("cyril")[0]["device"] == "work laptop"
    with pytest.raises(HiveError, match="40 characters"):
        access.rename_passkey("cyril", "laptop", "x" * 41)
    with pytest.raises(HiveError, match="no such passkey"):
        access.rename_passkey("alex", "laptop", "mine")


def test_where_a_passkey_lives_and_what_saved_it_said_in_words() -> None:
    from hive.access import providers

    assert providers.provider(APPLE.upper())["name"] == "Apple Passwords"
    assert providers.provider(APPLE)["light"].startswith("data:image/svg+xml;base64,")
    assert providers.provider(providers.UNKNOWN) == providers.provider("") == providers.provider("1234") == {}
    iphone = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/18.2 Mobile/15E148 Safari/604.1")
    edge = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
            "Safari/537.36 Edg/131.0.0.0")
    android = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    assert [providers.saved_from(ua) for ua in (iphone, edge, android, "curl/8.7", "")] == [
        "Safari on iPhone", "Edge on Windows", "Chrome on Android", "", ""]
    key = {"created": "2026-12-15T10:00:00Z", "used": "", "device": "iPhone", "provider": APPLE, "synced": True,
           "savedFrom": "Safari on iPhone"}
    assert providers.said(key) == "iPhone · Apple Passwords · synced · saved 2026-12-15 from Safari on iPhone · not used yet"
    assert providers.said({**key, "device": "", "synced": False, "savedFrom": ""}) == "Apple Passwords · this device only · saved 2026-12-15 · not used yet"
    assert providers.said({**key, "device": "", "provider": "", "synced": None, "used": "2026-12-16T08:00:00Z"}).startswith("Passkey · saved")


def test_a_passkey_for_a_device_from_the_command_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    from hive.cli.main import main

    def run(*argv: str) -> tuple[int, str]:
        code = main(["access", *argv])
        out = capsys.readouterr()
        return code, out.out + out.err

    code, said = run("invite", "cyril", "--admin", "--device", "iPhone", "--url", "https://hive.example.com")
    assert code == 0 and 'to save a passkey on "iPhone"' in said
    store = Access()
    store.save_passkey(said.strip().rsplit("#", 1)[1], "phone", b"k", 0, provider=APPLE, synced=True, saved_from="Safari on iPhone")
    assert "1  iPhone · Apple Passwords · synced · saved " in run("forget", "cyril")[1]
    assert run("rename", "cyril", "1", "Cyril's iPhone")[0] == 0
    assert "1  Cyril's iPhone · Apple Passwords" in run("forget", "cyril")[1]
    assert run("rename", "cyril", "2", "x")[0] == 2


def test_threads_asking_at_once_each_get_their_own_answer(access: Access) -> None:
    names = [f"p{i}" for i in range(8)]
    for name in names:
        access.invite(name)

    def ask(name: str) -> bool:
        return all((p := access.person(name)) is not None and p.name == name and len(access.people()) == len(names)
                   for _ in range(150))

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(ask, names))
