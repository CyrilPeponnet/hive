"""Who may reach which hive from outside: one SQLite file beside the list of hives, never in a hive.

It holds people (and whether they are admins), their passkeys' public keys, groups, grants, the return
addresses agents may use, and connected agents with their refresh token's hash: nothing in it signs anyone
in. The key that signs tokens is kept apart (tokens.key). Each person has a `gen`: tokens carry it, and a
new one (removed, or added again) invalidates everything they held.
"""

import json
import os
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hive.access import tokens
from hive.core import hives, okf
from hive.core.store import HiveError, now

INVITE_TTL = 15 * tokens.MINUTE
REFRESH_TTL = 30 * tokens.DAY  # an agent unused this long connects again
REDIRECT_HOST = re.compile(r"(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)+")
DEFAULT_REDIRECTS = ("claude.ai", "chatgpt.com", "localhost", "127.0.0.1")
LEVELS = ("read", "write")
HUB = "*"  # what an agent connected at the one address (URL/mcp) reaches: every hive its person may, as it is limited
MIGRATIONS = [
    """
    CREATE TABLE person (name TEXT PRIMARY KEY, admin INTEGER NOT NULL, gen TEXT NOT NULL, created TEXT NOT NULL);
    CREATE TABLE passkey (id TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES person ON DELETE CASCADE,
                          public_key BLOB NOT NULL, sign_count INTEGER NOT NULL, created TEXT NOT NULL, used TEXT);
    CREATE TABLE member (grp TEXT NOT NULL, person TEXT NOT NULL REFERENCES person ON DELETE CASCADE,
                         PRIMARY KEY (grp, person));
    CREATE TABLE grant_ (hive TEXT NOT NULL, who TEXT NOT NULL, is_group INTEGER NOT NULL, level TEXT NOT NULL,
                         PRIMARY KEY (hive, who, is_group));
    CREATE TABLE redirect (host TEXT PRIMARY KEY);
    CREATE TABLE agent (id TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES person ON DELETE CASCADE,
                        hive TEXT NOT NULL, client TEXT NOT NULL, name TEXT NOT NULL, refresh TEXT NOT NULL,
                        created TEXT NOT NULL, used TEXT NOT NULL);
    CREATE TABLE client (id TEXT PRIMARY KEY, info TEXT NOT NULL, created TEXT NOT NULL);
    CREATE TABLE used_invite (id TEXT PRIMARY KEY, at TEXT NOT NULL);
    CREATE TABLE setting (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    """
    CREATE TABLE signed_out (id TEXT PRIMARY KEY, until INTEGER NOT NULL);
    ALTER TABLE agent ADD COLUMN previous TEXT NOT NULL DEFAULT '';
    DELETE FROM grant_ WHERE is_group = 1 AND who NOT IN (SELECT grp FROM member);
    """,
    """
    ALTER TABLE passkey ADD COLUMN device TEXT NOT NULL DEFAULT '';
    ALTER TABLE passkey ADD COLUMN provider TEXT NOT NULL DEFAULT '';
    ALTER TABLE passkey ADD COLUMN synced INTEGER;
    ALTER TABLE passkey ADD COLUMN saved_from TEXT NOT NULL DEFAULT '';
    """,
    """
    ALTER TABLE agent ADD COLUMN only TEXT NOT NULL DEFAULT '';
    """,
    """
    CREATE TABLE code (id TEXT PRIMARY KEY, expires REAL NOT NULL, held TEXT NOT NULL);
    """,
]
DEVICE_MOST = 40
AGENT = "id, person, hive, client, name, created, used, only"


@dataclass
class Person:
    name: str
    admin: bool
    gen: str
    created: str
    passkeys: list[str] = field(default_factory=list)


@dataclass
class Agent:
    id: str
    person: str
    hive: str
    client: str
    name: str
    created: str
    used: str
    only: str = ""  # never more than its person: '' as them; read; tools:A,B (a toolbox's); both: read;tools:A,B.
    # At the one address (HUB), JSON: {"hives": {NAME: "read" | "off"}, "tools": {BOX: as above}}; one not named: as them

    @property
    def limits(self) -> dict[str, dict[str, str]]:
        """At the one address: each hive and toolbox it is held below its person in."""
        if not self.only.startswith("{"):
            return {"hives": {}, "tools": {}}
        said = json.loads(self.only)
        return {"hives": dict(said.get("hives") or {}), "tools": dict(said.get("tools") or {})}

    @property
    def said(self) -> str:
        """Its limit, in words: '' when there is none."""
        if self.hive == HUB:
            held = self.limits
            return "; ".join([*(f"{h}: {'read only' if v == 'read' else 'none'}" for h, v in held["hives"].items()),
                              *(f"{b}: {'none' if v == 'off' else _said(v) or 'every tool'}" for b, v in held["tools"].items())])
        return _said(self.only)

    def level(self, level: str | None, hive: str = "") -> str | None:
        """What it may do in a hive: its person's level, read when it is limited to reading, none when kept out."""
        if self.hive == HUB:
            held = self.limits["hives"].get(hive, "")
            return None if held == "off" else "read" if level and held == "read" else level
        return "read" if level and "read" in self.only.split(";") else level

    def tools_only(self, box: str) -> str:
        """Its limit on a toolbox's tools: read, tools:A,B, both, or '' (as its person)."""
        return self.limits["tools"].get(box, "") if self.hive == HUB else self.only


def _said(only: str) -> str:
    """A limit in words: read only, and the tools switched on, by name when there are one or two, else how many."""
    def tools(part: str) -> str:
        names = part.removeprefix("tools:").split(",")
        return "only " + ", ".join(names) if len(names) <= 2 else f"{len(names)} tools"
    return ", ".join("read only" if part == "read" else tools(part) for part in filter(None, only.split(";")))


def folder() -> Path:
    return hives.config_file().parent / "access"


def _private(path: Path) -> None:
    if path.stat().st_mode & 0o077:
        raise HiveError(f"{path} can be read by others: chmod {'700' if path.is_dir() else '600'} {path}")


class Access:
    def __init__(self, where: Path | None = None) -> None:
        self.folder = where or folder()
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        _private(self.folder)
        file = self.folder / "access.sqlite"
        if not file.exists():
            os.close(os.open(file, os.O_WRONLY | os.O_CREAT, 0o600))
        _private(file)
        self.file, self.mine, self.opened = file, threading.local(), list[sqlite3.Connection]()
        self._migrate()
        tokens.key(self.folder)

    @property
    def con(self) -> sqlite3.Connection:
        """This thread's connection: one shared by two gives a question the other's rows, or joins their transaction."""
        if not hasattr(self.mine, "con"):
            self.mine.con = sqlite3.connect(self.file, timeout=10.0, isolation_level=None, check_same_thread=False)
            self.mine.con.execute("PRAGMA foreign_keys = ON")
            self.opened.append(self.mine.con)
        return self.mine.con

    @property
    def secret(self) -> bytes:
        """Read each time: `hive access rotate` in a shell reaches a server that runs."""
        return tokens.key(self.folder)

    def _migrate(self) -> None:
        version = self.con.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            self.con.executescript(f"BEGIN; {script}; PRAGMA user_version = {number}; COMMIT;")

    def close(self) -> None:
        for con in self.opened:
            con.close()

    def _one(self, sql: str, *args: object) -> tuple | None:
        return self.con.execute(sql, args).fetchone()

    # ── people ────────────────────────────────────────────────────────────────

    def person(self, name: str) -> Person | None:
        row = self._one("SELECT name, admin, gen, created FROM person WHERE name = ?", name)
        if row is None:
            return None
        keys = [r[0] for r in self.con.execute("SELECT created FROM passkey WHERE person = ? ORDER BY created", (name,))]
        return Person(row[0], bool(row[1]), row[2], row[3], keys)

    def people(self) -> list[Person]:
        return [p for (name,) in self.con.execute("SELECT name FROM person ORDER BY name") if (p := self.person(name))]

    def invite(self, name: str, admin: bool = False, device: str = "") -> str:
        """An invite for `name` (added if new; an admin when asked): it saves one passkey, once, within 15 minutes,
        named after the `device` it is for."""
        hives.check_name(name)
        device = check_device(device, required=False)
        self.con.execute("INSERT INTO person (name, admin, gen, created) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT (name) DO UPDATE SET admin = admin OR excluded.admin",
                         (name, int(admin), secrets.token_hex(8), now()))
        person = self.person(name)
        assert person is not None
        named = {"d": device} if device else {}
        return tokens.sign(self.secret, "invite", INVITE_TTL, p=name, g=person.gen, id=secrets.token_hex(8), **named)

    def mirror(self, name: str, admin: bool) -> Person:
        person = self.person(name)
        if person is None or person.admin != admin:
            hives.check_name(name)
            self.con.execute("INSERT INTO person (name, admin, gen, created) VALUES (?, ?, ?, ?) "
                             "ON CONFLICT (name) DO UPDATE SET admin = excluded.admin",
                             (name, int(admin), secrets.token_hex(8), now()))
            person = self.person(name)
        assert person is not None
        return person

    def match(self, people: dict[str, bool]) -> None:
        for name, admin in people.items():
            self.mirror(name, admin)
        for person in self.people():
            if person.name not in people:
                self.remove(person.name)

    def signed(self, token: str, kind: str) -> tuple[dict[str, Any], Person] | None:
        """What a token of this kind says, and the person it is for, if they are still the one it was signed for."""
        claims = tokens.check(self.secret, token, kind)
        person = self.person(claims["p"]) if claims else None
        return (claims, person) if claims and person and person.gen == claims["g"] else None

    def check_invite(self, token: str) -> Person | None:
        """The person a valid invite, not used yet, is for."""
        found = self.signed(token, "invite")
        return found[1] if found and not self._one("SELECT 1 FROM used_invite WHERE id = ?", found[0]["id"]) else None

    def save_passkey(self, token: str, credential: str, public_key: bytes, sign_count: int, *, provider: str = "",
                     synced: bool | None = None, saved_from: str = "") -> Person:
        """The invite used and its passkey saved, both or neither, with the device the invite named, the provider
        that keeps it (its AAGUID), whether it is synced, and the browser it was saved from."""
        found = self.signed(token, "invite")
        if found is None:
            raise HiveError("this invite is not valid: ask for a new one")
        claims, person = found
        with self.con:
            self.con.execute("BEGIN IMMEDIATE")
            if self._one("SELECT 1 FROM used_invite WHERE id = ?", claims["id"]):
                raise HiveError("this invite was used already: ask for a new one")
            if self._one("SELECT 1 FROM passkey WHERE id = ?", credential):
                raise HiveError("this passkey is saved here already: sign in with it")
            self.con.execute("INSERT INTO used_invite (id, at) VALUES (?, ?)", (claims["id"], now()))
            self.con.execute("INSERT INTO passkey (id, person, public_key, sign_count, created, device, provider, synced, saved_from) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (credential, person.name, public_key, sign_count, now(), str(claims.get("d") or ""), provider,
                              None if synced is None else int(synced), saved_from))
        return person

    def remove(self, name: str) -> None:
        """The person, their passkeys, grants and agents; a group they leave empty goes, with its grants."""
        with self.con:
            self.con.execute("BEGIN IMMEDIATE")
            if self.person(name) is None:
                raise HiveError(f"no one named {name}")
            if self.last_admin(name):
                raise HiveError(f"{name} is the last admin: make someone else one first")
            self.con.execute("DELETE FROM person WHERE name = ?", (name,))
            self.con.execute("DELETE FROM grant_ WHERE who = ? AND is_group = 0", (name,))
            self.con.execute("DELETE FROM grant_ WHERE is_group = 1 AND who NOT IN (SELECT grp FROM member)")

    def has_admin(self) -> bool:
        return self._one("SELECT 1 FROM person WHERE admin") is not None

    def last_admin(self, name: str) -> bool:
        """Whether `name` is the only admin: removed, or no longer an admin, no one could manage access from outside."""
        return [r[0] for r in self.con.execute("SELECT name FROM person WHERE admin")] == [name]

    def set_admin(self, name: str, admin: bool) -> None:
        with self.con:  # checked and changed at once: two admins demoting each other leave one
            self.con.execute("BEGIN IMMEDIATE")
            if self.person(name) is None:
                raise HiveError(f"no one named {name}")
            if not admin and self.last_admin(name):
                raise HiveError(f"{name} is the last admin: make someone else one first")
            self.con.execute("UPDATE person SET admin = ? WHERE name = ?", (int(admin), name))

    # ── sessions signed out ───────────────────────────────────────────────────

    def sign_out(self, session: str, until: int) -> None:
        """That session ends now, not when it expires."""
        self.con.execute("DELETE FROM signed_out WHERE until < ?", (int(time.time()),))
        self.con.execute("INSERT OR IGNORE INTO signed_out (id, until) VALUES (?, ?)", (session, until))

    def signed_out(self, session: str) -> bool:
        return self._one("SELECT 1 FROM signed_out WHERE id = ?", session) is not None

    # ── passkeys ──────────────────────────────────────────────────────────────

    def passkey(self, credential: str) -> tuple[str, bytes, int] | None:
        row = self._one("SELECT person, public_key, sign_count FROM passkey WHERE id = ?", credential)
        return (row[0], row[1], row[2]) if row else None

    def passkey_ids(self, person: str) -> list[str]:
        return [r[0] for r in self.con.execute("SELECT id FROM passkey WHERE person = ?", (person,))]

    def passkeys(self, person: str) -> list[dict[str, Any]]:
        """A person's passkeys, oldest first: their id, when saved, when last used ('' never), the device named, the
        provider's AAGUID, whether synced (None: not known) and the browser it was saved from ('' not known)."""
        rows = self.con.execute("SELECT id, created, used, device, provider, synced, saved_from FROM passkey "
                                "WHERE person = ? ORDER BY created, rowid", (person,))
        return [{"id": r[0], "created": r[1], "used": r[2] or "", "device": r[3], "provider": r[4],
                 "synced": None if r[5] is None else bool(r[5]), "savedFrom": r[6]} for r in rows]

    def rename_passkey(self, person: str, credential: str, device: str) -> None:
        if credential not in [p["id"] for p in self.passkeys(person)]:
            raise HiveError(f"{person} has no such passkey")
        self.con.execute("UPDATE passkey SET device = ? WHERE id = ?", (check_device(device, required=False), credential))

    def forget(self, person: str, credential: str) -> None:
        """One passkey removed; the person signed out everywhere (their agents renew on their own)."""
        with self.con:
            self.con.execute("BEGIN IMMEDIATE")
            theirs = [p["id"] for p in self.passkeys(person)]
            if credential not in theirs:
                raise HiveError(f"{person} has no such passkey")
            if len(theirs) == 1:
                raise HiveError(f"this is {person}'s only passkey: remove {person} instead, or invite them for a new one first")
            self.con.execute("DELETE FROM passkey WHERE id = ?", (credential,))
            self.con.execute("UPDATE person SET gen = ? WHERE name = ?", (secrets.token_hex(8), person))

    def passkey_used(self, credential: str, sign_count: int, synced: bool | None = None) -> None:
        self.con.execute("UPDATE passkey SET sign_count = ?, used = ?, synced = coalesce(?, synced) WHERE id = ?",
                         (sign_count, now(), None if synced is None else int(synced), credential))

    # ── groups and grants ─────────────────────────────────────────────────────

    def group(self, name: str, members: list[str]) -> None:
        """The group's members, replaced; no members: the group and its grants are gone."""
        hives.check_name(name)
        missing = [m for m in members if self.person(m) is None]
        if missing:
            raise HiveError(f"no one named {', '.join(missing)}: hive access invite NAME first")
        with self.con:
            self.con.execute("BEGIN")
            self.con.execute("DELETE FROM member WHERE grp = ?", (name,))
            self.con.executemany("INSERT INTO member (grp, person) VALUES (?, ?)", [(name, m) for m in dict.fromkeys(members)])
            if not members:
                self.con.execute("DELETE FROM grant_ WHERE who = ? AND is_group = 1", (name,))

    def groups(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for grp, person in self.con.execute("SELECT grp, person FROM member ORDER BY grp, person"):
            out.setdefault(grp, []).append(person)
        return out

    def grant(self, hive: str, who: str, is_group: bool, level: str) -> None:
        assert level in LEVELS
        if is_group and who not in self.groups():
            raise HiveError(f"no group {who}: hive access group {who} NAME… first")
        if not is_group and self.person(who) is None:
            raise HiveError(f"no one named {who}: hive access invite {who} first")
        self.con.execute("INSERT OR REPLACE INTO grant_ (hive, who, is_group, level) VALUES (?, ?, ?, ?)",
                         (hive, who, int(is_group), level))

    def revoke(self, hive: str, who: str, is_group: bool) -> bool:
        """Their grant on `hive`, and on what is under it (a toolbox's tools)."""
        return self.con.execute("DELETE FROM grant_ WHERE (hive = ? OR substr(hive, 1, ?) = ?) AND who = ? AND is_group = ?",
                                (hive, len(hive) + 1, hive + "/", who, int(is_group))).rowcount > 0

    def held(self, target: str, who: str, is_group: bool) -> tuple[str | None, frozenset[str]]:
        """What one person or group has of a toolbox (tools/NAME): read (read only) or write, and its tools switched on."""
        rows = self.con.execute("SELECT hive, level FROM grant_ WHERE (hive = ? OR substr(hive, 1, ?) = ?) AND who = ? AND is_group = ?",
                                (target, len(target) + 1, target + "/", who, int(is_group))).fetchall()
        level = next((level for hive, level in rows if hive == target), "write" if rows else None)
        return level, frozenset(hive[len(target) + 1:] for hive, _ in rows if hive != target)

    def set_tools(self, target: str, who: str, is_group: bool, read_only: bool, tools: list[str]) -> None:
        """A person or group given a toolbox: the tools switched on for them, all, or only those that read (read only)."""
        self.grant(target, who, is_group, "read" if read_only else "write")
        self.con.execute("DELETE FROM grant_ WHERE substr(hive, 1, ?) = ? AND who = ? AND is_group = ?",
                         (len(target) + 1, target + "/", who, int(is_group)))
        for tool in sorted(set(tools)):
            self.grant(f"{target}/{tool}", who, is_group, "write")

    def revoke_all(self, target: str) -> None:
        """Every grant on `target` and on what is under it (a toolbox and each of its tools), and what assistants at
        the one address were limited to there: it is gone."""
        self.con.execute("DELETE FROM grant_ WHERE hive = ? OR substr(hive, 1, ?) = ?", (target, len(target) + 1, target + "/"))
        kind, name = ("tools", target.removeprefix("tools/")) if target.startswith("tools/") else ("hives", target)
        for agent in self.agents():
            held = agent.limits if agent.hive == HUB else {}
            if name in held.get(kind, {}):
                del held[kind][name]
                self.limit(agent.id, json.dumps({k: v for k, v in held.items() if v}) if any(held.values()) else "")

    def grants(self) -> dict[str, list[tuple[str, bool, str]]]:
        out: dict[str, list[tuple[str, bool, str]]] = {}
        for hive, who, is_group, level in self.con.execute("SELECT hive, who, is_group, level FROM grant_ ORDER BY hive, is_group DESC, who"):
            out.setdefault(hive, []).append((who, bool(is_group), level))
        return out

    def level(self, person: str, hive: str) -> str | None:
        """What `person` may do in `hive`: write, read, or nothing (None). An admin writes every hive."""
        admin = self._one("SELECT admin FROM person WHERE name = ?", person)
        if admin is None:
            return None
        if admin[0]:
            return "write"
        levels = {level for _, level in self._granted(person, hive)}
        return "write" if "write" in levels else "read" if levels else None

    def _granted(self, person: str, target: str) -> list[tuple[str, str]]:
        """The grants `person` has, theirs or their groups', on `target` and on what is under it (tools/NAME/TOOL)."""
        return list(self.con.execute(
            "SELECT hive, level FROM grant_ WHERE (hive = ? OR substr(hive, 1, ?) = ?) AND ((is_group = 0 AND who = ?) OR "
            "(is_group = 1 AND who IN (SELECT grp FROM member WHERE person = ?)))", (target, len(target) + 1, target + "/", person, person)))

    def tools(self, person: str, target: str) -> list[tuple[str, frozenset[str] | None]]:
        """What `person` may use of a toolbox (tools/NAME), grant by grant (theirs, each of their groups'): read only
        or not, and the tools switched on there. An admin: every tool (None)."""
        admin = self._one("SELECT admin FROM person WHERE name = ?", person)
        if admin is None:
            return []
        if admin[0]:
            return [("write", None)]
        groups = [g for g, members in self.groups().items() if person in members]
        held = [self.held(target, who, is_group) for who, is_group in [(person, False), *((g, True) for g in groups)]]
        return [(level, tools) for level, tools in held if level]

    def visible(self, person: str, names: list[str]) -> dict[str, str]:
        """Of these hives, those `person` may reach, with what they may do."""
        return {name: level for name in names if (level := self.level(person, name))}

    # ── return addresses ──────────────────────────────────────────────────────

    def redirects(self) -> list[str]:
        return [*DEFAULT_REDIRECTS, *(r[0] for r in self.con.execute("SELECT host FROM redirect ORDER BY host"))]

    def allow_redirect(self, host: str, allow: bool = True) -> None:
        """A host agents may send people back to, that one only; `*.example.com`: any name under it."""
        host = host.strip().lower()
        if host in DEFAULT_REDIRECTS:
            raise HiveError(f"{host} is always allowed")
        if allow and not REDIRECT_HOST.fullmatch(host):
            raise HiveError(f"{host!r}: give a host name with a dot, like agents.example.com or *.example.com")
        sql = "INSERT OR IGNORE INTO redirect (host) VALUES (?)" if allow else "DELETE FROM redirect WHERE host = ?"
        self.con.execute(sql, (host,))

    # ── clients: what agents registered as (RFC 7591) ──────────────────────────

    def add_client(self, client_id: str, info: str) -> None:
        """Kept; one that connected no agent within a day goes."""
        day_ago = okf.timestamp(datetime.fromtimestamp(time.time() - tokens.DAY, UTC))
        self.con.execute("DELETE FROM client WHERE created < ? AND id NOT IN (SELECT client FROM agent)", (day_ago,))
        self.con.execute("INSERT OR REPLACE INTO client (id, info, created) VALUES (?, ?, ?)", (client_id, info, now()))

    def client(self, client_id: str) -> str | None:
        row = self._one("SELECT info FROM client WHERE id = ?", client_id)
        return row[0] if row else None

    # ── agents ────────────────────────────────────────────────────────────────

    def connect(self, person: str, hive: str, client: str, name: str, only: str = "") -> str:
        """An agent connected by `person` to `hive`, limited to `only` (see Agent): its refresh token (only its hash is kept)."""
        agent, secret = secrets.token_hex(8), secrets.token_urlsafe(32)
        self.con.execute("INSERT INTO agent (id, person, hive, client, name, refresh, created, used, only) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (agent, person, hive, client, name, tokens.digest(secret), now(), now(), only))
        return f"{agent}.{secret}"

    def holder(self, token: str, client: str) -> Agent | None:
        """The agent a refresh token is the current one of; the one before, used again (stolen?), disconnects
        its agent; any other is refused."""
        agent_id, _, secret = token.partition(".")
        row = self._one("SELECT refresh, client, previous FROM agent WHERE id = ?", agent_id)
        if row is None or row[1] != client:
            return None
        agent, given = self.agent(agent_id), tokens.digest(secret)
        if given == row[2] or (given == row[0] and agent is not None and _age(agent.used) > REFRESH_TTL):
            self.disconnect_agent(agent_id)
            return None
        return agent if given == row[0] else None

    def refresh(self, token: str, client: str) -> tuple[Agent, str] | None:
        """The agent of a refresh token and its next one."""
        agent = self.holder(token, client)
        if agent is None:
            return None
        fresh = secrets.token_urlsafe(32)
        self.con.execute("UPDATE agent SET previous = refresh, refresh = ?, used = ? WHERE id = ?",
                         (tokens.digest(fresh), now(), agent.id))
        return agent, f"{agent.id}.{fresh}"

    def agent(self, agent_id: str) -> Agent | None:
        row = self._one(f"SELECT {AGENT} FROM agent WHERE id = ?", agent_id)
        return Agent(*row) if row else None

    def limit(self, agent_id: str, only: str) -> bool:
        """An agent limited to `only` (see Agent), or no longer ('')."""
        return self.con.execute("UPDATE agent SET only = ? WHERE id = ?", (only, agent_id)).rowcount > 0

    def agents(self, person: str | None = None) -> list[Agent]:
        sql = f"SELECT {AGENT} FROM agent" + (" WHERE person = ?" if person else "")
        return [Agent(*row) for row in self.con.execute(sql + " ORDER BY person, created", (person,) if person else ())]

    def disconnect_agent(self, agent_id: str) -> bool:
        return self.con.execute("DELETE FROM agent WHERE id = ?", (agent_id,)).rowcount > 0

    def disconnect(self, person: str, name: str = "") -> int:
        """The person's agents, or those that call themselves `name`, disconnected: how many."""
        if self.person(person) is None:
            raise HiveError(f"no one named {person}")
        sql, args = "DELETE FROM agent WHERE person = ?", [person]
        if name:
            sql, args = sql + " AND (name = ? OR id = ?)", [person, name, name]
        return self.con.execute(sql, args).rowcount

    def rotate(self) -> None:
        """A new key: every token signed before is void, and every agent connects again."""
        tokens.rotate(self.folder)
        self.con.execute("DELETE FROM agent")

    # ── settings ──────────────────────────────────────────────────────────────

    def setting(self, name: str, value: str | None = None) -> str:
        if value is not None:
            self.con.execute("INSERT OR REPLACE INTO setting (name, value) VALUES (?, ?)", (name, value))
            return value
        row = self._one("SELECT value FROM setting WHERE name = ?", name)
        return row[0] if row else ""


def _age(stamp: str) -> float:
    return time.time() - datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def check_device(device: str, required: bool = True) -> str:
    """A device's name as given: one line, 40 characters at most."""
    device = " ".join(str(device or "").split())
    if required and not device:
        raise HiveError("name the device: iPhone, work laptop…")
    if len(device) > DEVICE_MOST:
        raise HiveError(f"a device's name is {DEVICE_MOST} characters at most")
    return device
