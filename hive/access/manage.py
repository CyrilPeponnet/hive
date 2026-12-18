"""/api/access: `hive access` for the page's Manage view, as JSON, and a new hive by name.

`hive serve --public` serves it on both listeners: from outside to an admin signed in by passkey (anyone
else gets the 404 of a route that is not there), on this machine to the token's holder, who has the
`hive access` command anyway. Each change comes from the page's own site. Making someone an admin,
removing a person and a new key want a confirmation: from outside, a passkey used in the last 5
minutes (else the page asks for it again); on this machine, a plain yes in the page. A new hive is made
in the one folder given at start-up (--hives-folder), by name only, and served at once.
"""

import functools
import inspect
import logging
import shlex
import shutil
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from hive.access import providers, tokens, toolbox
from hive.access.store import LEVELS, check_device
from hive.core import git, github, hives
from hive.core.store import HiveError, init_hive

if TYPE_CHECKING:
    from hive.access.public import Public

FRESH = 5 * tokens.MINUTE  # a passkey used this recently: no need to confirm it is them
WORDS = "reset"
NOT_FOUND = PlainTextResponse("Not Found", 404)
SLOW = {"new-hive", "github", "clone"}  # git or GitHub: off the event loop


class ConfirmError(Exception):
    """The change wants a confirmation first; the question, for a plain yes."""


def _who(given: object) -> tuple[str, bool]:
    """'person:sam' or 'group:family': the name, and whether it is a group."""
    kind, _, name = str(given or "").partition(":")
    if kind not in ("person", "group") or not name:
        raise HiveError("pick a person or a group")
    return name, kind == "group"


def _home(folder: Path) -> str:
    """A folder as this machine's page says it: under ~ when in the home folder."""
    home = Path.home().resolve()
    return "~/" + folder.resolve().relative_to(home).as_posix() if folder.resolve().is_relative_to(home) else folder.as_posix()


def _name(body: dict[str, Any]) -> str:
    return str(body.get("name") or "").strip()


class Manage:
    def __init__(self, public: "Public") -> None:
        self.public, self.access = public, public.access
        self.making = threading.Lock()  # one new hive at a time: the list of hives is one file
        self.actions: dict[str, Callable[[str, bool, dict[str, Any]], dict[str, Any]]] = {
            "invite": self.invite, "remove": self.remove, "admin": self.admin, "group": self.group, "grant": self.grant,
            "revoke": self.revoke, "disconnect": self.disconnect, "new-key": self.new_key, "new-hive": self.new_hive,
            "forget": self.forget, "rename": self.rename, "github": self.github, "clone": self.clone,
            "limit": self.limit, "mark": self.mark, "new-tools": self.new_tools, "edit-tools": functools.partial(self.new_tools, edit=True), "remove-tools": self.remove_tools, "tools-of": self.tools_of,
            "tools-for": self.tools_for}

    def state(self, me: str) -> dict[str, Any]:
        """Everything the view shows, `me` the admin asking ('' on this machine); no folder of the server."""
        grants, agents = self.access.grants(), self.access.agents()
        icons: dict[str, dict[str, str]] = {}

        def keys(person: str) -> list[dict[str, Any]]:
            """A person's passkeys, the provider by name; its icons once for all, in `providers`."""
            out = []
            for key in self.access.passkeys(person):
                aaguid = key.pop("provider")
                known = providers.provider(aaguid)
                if known.get("light"):
                    icons[aaguid] = {"light": known["light"], "dark": known.get("dark", known["light"])}
                out.append({**key, "provider": known.get("name", ""), "icon": aaguid if known.get("light") else ""})
            return out

        def given(who: str, group: bool) -> list[dict[str, str]]:
            return [{"hive": hive, "level": level} for hive, rows in grants.items() for w, g, level in rows
                    if w == who and g == group and not toolbox.name_of(hive)]

        boxes = toolbox.listed() if self.public.demo is None else {}
        holders = {name: sorted({(w, g) for t, rows in grants.items() if toolbox.name_of(t) == name for w, g, _ in rows},
                                key=lambda h: (not h[1], h[0])) for name in boxes}

        def has(name: str, who: str, group: bool) -> dict[str, Any]:
            level, tools = self.access.held(toolbox.target(name), who, group)
            return {"who": who, "group": group, "box": name, "readOnly": level == "read", "tools": sorted(tools)}

        def uses(who: str, group: bool) -> list[dict[str, Any]]:
            return [has(name, who, group) for name, held in holders.items() if (who, group) in held]

        people = [{"name": p.name, "admin": p.admin, "passkeys": len(p.passkeys), "keys": keys(p.name),
                   "grants": given(p.name, False), "tools": uses(p.name, False), "agents": sum(a.person == p.name for a in agents)} for p in self.access.people()]
        return {
            "me": me, "providers": icons, "newHive": self.public.hives_folder is not None, "github": github.ready(),
            "hivesAt": _home(self.public.hives_folder) if self.public.hives_folder is not None and not me else "",
            "hives": [{"name": name, "agents": sum(a.hive == name for a in agents),
                       "grants": [{"who": w, "group": g, "level": level} for w, g, level in grants.get(name, [])]}
                      for name in self.public.served],
            "people": people,
            "groups": [{"name": name, "members": members, "grants": given(name, True), "tools": uses(name, True)}
                       for name, members in self.access.groups().items()],
            "addTools": not me and self.public.demo is None,  # a toolbox runs a command here: added on this machine only
            "tools": [{"name": b.name, "each": b.each, "tools": b.tools, "command": "" if me else shlex.join(b.command),
                       "agents": sum(a.hive == toolbox.target(b.name) for a in agents),
                       "grants": [has(b.name, w, g) for w, g in holders[b.name]]} for b in boxes.values()],
            "agents": [{"id": a.id, "name": a.name, "person": a.person, "hive": a.hive, "used": a.used, "only": a.only, "said": a.said} for a in agents],
        }

    async def answer(self, request: Request, me: str, fresh: bool) -> Response:
        """POST /api/access/ACTION, JSON: one change. From outside (`me` signed in), `fresh` says a passkey was just
        used; on this machine, the body's `sure` is the yes. Else 403, with `confirm`: what to ask."""
        action = request.path_params["action"]
        if action not in self.actions:
            return NOT_FOUND
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return JSONResponse({"error": "Send the change as JSON."}, 415)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise HiveError("send the change as an object")
            run = functools.partial(self.actions[action], me, fresh if me else body.get("sure") is True, body)
            said = await run_in_threadpool(run) if action in SLOW else run()  # git, GitHub: off the event loop
            return JSONResponse(await said if inspect.isawaitable(said) else said)
        except ConfirmError as error:
            return JSONResponse({"error": "Confirm it is you" if me else str(error), "confirm": "passkey" if me else "ask"}, 403)
        except (HiveError, ValueError) as error:
            return JSONResponse({"error": str(error)[:1].upper() + str(error)[1:]}, 400)

    def invite(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """The link, told once: the server keeps no invite."""
        name, admin = hives.check_name(_name(body)), body.get("admin") is True
        device = check_device(str(body.get("device") or ""), required=False)
        there = self.access.person(name)
        if there is not None and not sure:  # whoever opens the link signs in as them
            on = f' on "{device}"' if device else ""
            raise ConfirmError(f"A new passkey for {name}{on}? Whoever opens the link signs in as {name}.")
        if admin and not sure and not getattr(there, "admin", False):
            raise ConfirmError(f"Make {name} an admin? They can manage everything.")
        token = self.access.invite(name, admin=admin, device=device)
        claims = tokens.check(self.access.secret, token, "invite") or {}
        return {"link": f"{self.public.url}/invite#{token}", "name": name, "device": device, "expires": claims.get("exp", 0)}

    def rename(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        name = _name(body)
        self.access.rename_passkey(name, str(body.get("passkey", "")), str(body.get("device") or ""))
        return {"done": f"Renamed a passkey of {name}"}

    def forget(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        name, passkey = _name(body), str(body.get("passkey", ""))
        if passkey not in [p["id"] for p in self.access.passkeys(name)]:
            raise HiveError(f"{name} has no such passkey")
        if len(self.access.passkeys(name)) > 1 and not sure:
            raise ConfirmError(f"Remove this passkey? The device that holds it can no longer sign in as {name}. "
                               f"{name} is signed out everywhere; their agents stay connected.")
        self.access.forget(name, passkey)
        return {"done": f"Removed a passkey of {name}"}

    def remove(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        name = _name(body)
        if name == me:
            raise HiveError("you cannot remove yourself")
        if self.access.last_admin(name):
            raise HiveError(f"{name} is the last admin")
        if self.access.person(name) is None:
            raise HiveError(f"no one named {name}")
        if not sure:
            raise ConfirmError(f"Remove {name}? Their passkeys and agents no longer reach any hive.")
        self.access.remove(name)
        return {"done": f"Removed {name}"}

    def admin(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        name, admin = _name(body), body.get("admin") is True
        was = getattr(self.access.person(name), "admin", admin)
        if admin != was and not sure:
            raise ConfirmError(f"Make {name} an admin? They can manage everything." if admin
                               else f"Make {name} a regular member? They keep the hives shared with them.")
        self.access.set_admin(name, admin)
        return {"done": name}

    def group(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        name, members = _name(body), body.get("members") or []
        if not isinstance(members, list):
            raise HiveError("members: a list of names")
        if body.get("new"):
            hives.check_name(name)
            if name in self.access.groups():
                raise HiveError(f"there is a group named {name} already")
            if not members:
                raise HiveError("pick its members")
        self.access.group(name, [str(m) for m in members])
        return {"done": name}

    def grant(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        hive, (who, group), level = str(body.get("hive") or ""), _who(body.get("who")), str(body.get("level") or "")
        if level not in LEVELS:
            raise HiveError("Read, or Read and write")
        if hive not in self.public.served:
            raise HiveError(f"no hive named {hive}")
        self.access.grant(hive, who, group, level)
        return {"done": who}

    def revoke(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        hive, (who, group) = str(body.get("hive") or ""), _who(body.get("who"))
        if not self.access.revoke(hive, who, group):
            raise HiveError(f"{who} had no grant on {hive}")
        return {"done": who}

    def tools_for(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """The tools of a toolbox one person or group may use, each switched on by name, and whether only those that
        read. Given it the first time: asked, it runs on this machine; the tools that read are on to start with."""
        if self.public.demo is not None:
            raise HiveError("no toolbox here")
        box, (who, group) = toolbox.check(toolbox.target(_name(body))), _who(body.get("who"))
        target, tools = toolbox.target(box.name), body.get("tools")
        new = self.access.held(target, who, group)[0] is None
        if new and not sure:
            raise ConfirmError(f"Let {who} use {box.name}? It runs on this machine.")
        if tools is None and new:
            tools = [t for t, kind in box.tools.items() if kind == "reads"]
        if not isinstance(tools, list) or any(str(t) not in box.tools for t in tools):
            raise HiveError(f"tools: some of {', '.join(box.tools) or 'none yet'}")
        self.access.set_tools(target, who, group, body.get("readOnly") is True, [str(t) for t in tools])
        return {"done": who}

    def new_tools(self, me: str, sure: bool, body: dict[str, Any], edit: bool = False) -> dict[str, Any]:
        """A toolbox, added or changed from the page on this machine only: it runs a command here, which no one from
        outside chooses. Changed, it starts again with the new command at the next call."""
        if me or self.public.demo is not None:
            raise HiveError("a toolbox is added and changed on the machine that serves Hive: hive tools add")
        name = hives.check_name(_name(body))
        if edit and name not in toolbox.listed():
            raise HiveError(f"no toolbox named {name}")
        if not edit and name in toolbox.listed():
            raise HiveError(f"there is a toolbox named {name} already")
        try:
            command = shlex.split(str(body.get("command") or ""))
        except ValueError as error:
            raise HiveError(f"the command: {error}") from None
        toolbox.add(name, command, "person" if body.get("each") == "person" else "shared")
        return {"done": name}

    def remove_tools(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        name = _name(body)
        if name not in toolbox.listed():
            raise HiveError(f"no toolbox named {name}")
        if not sure:
            raise ConfirmError(f"Remove the toolbox {name}? Its address stops answering, and who could use it no longer can.")
        toolbox.remove(name)
        self.access.revoke_all(toolbox.target(name))
        return {"done": f"Removed {name}"}

    async def tools_of(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """Every tool a toolbox's server lists, its kind and what it says it does. It is started, as the admin asking
        when one runs per person."""
        name = _name(body)
        if self.public.demo is not None or name not in toolbox.listed():
            raise HiveError(f"no toolbox named {name}")
        try:
            box, found = await self.public.toolbox_tools(name, me)
            return {"tools": [{"name": t.name, "kind": box.tools.get(t.name, "changes"), "description": t.description} for t in found]}
        except HiveError:
            raise
        except Exception as error:  # it stopped, or did not answer
            raise HiveError(f"{name} did not answer: {error or type(error).__name__}") from None

    def limit(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """What an agent may do, never more than its person: read only, and on a toolbox some of its tools (`tools`)."""
        agent, reads_only, picked = self.access.agent(str(body.get("agent") or "")), body.get("level") == "read", body.get("tools")
        if agent is None:
            raise HiveError("no such agent: it was disconnected already")
        box = toolbox.listed().get(toolbox.name_of(agent.hive))
        if box is not None:
            offered = toolbox.usable(box, self.access.tools(agent.person, agent.hive))
            only = toolbox.limit(box, offered, reads_only, [str(t) for t in picked] if isinstance(picked, list) else None)
        else:
            only = "read" if reads_only else ""
        self.access.limit(agent.id, only)
        return {"done": agent.name}

    def mark(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """A toolbox's tool: reads, or changes (things)."""
        toolbox.mark(_name(body), str(body.get("tool") or ""), str(body.get("kind") or ""))
        return {"done": str(body.get("tool"))}

    def disconnect(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        if not self.access.disconnect_agent(str(body.get("agent") or "")):
            raise HiveError("no such agent: it was disconnected already")
        return {"done": "Disconnected"}

    def new_key(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("words") != WORDS:
            raise HiveError('Type "reset" to go on.')
        if not sure:
            raise ConfirmError("Reset all tokens?")
        self.access.rotate()
        return {"done": "Reset"}

    def github(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """The hives on GitHub that are not here: the GitHub App's repositories no listed hive syncs with."""
        try:
            return {"repos": github.to_clone(), "clone": self.public.hives_folder is not None}
        except HiveError as error:
            logging.getLogger("hive").warning("the GitHub App's repositories could not be listed: %s", error)
            if not me:
                raise
            raise HiveError("GitHub could not be asked: the server's log may say why") from None

    def clone(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """A hive on GitHub cloned in --hives-folder, by the name given, listed and served at once."""
        folder, repo = self.public.hives_folder, github.repo_of(str(body.get("repo") or ""))
        if folder is None:
            raise HiveError("hives are not cloned from this page: the server has no --hives-folder")
        if repo is None:
            raise HiveError("pick a repository")
        name = hives.check_name(_name(body))
        with self.making:
            if name in hives.listed():
                raise HiveError(f"there is a hive named {name} already")
            if (folder / name).exists():
                raise HiveError(f"a folder named {name} is there already: pick another name")
            if "/".join(repo).lower() in github.here():
                raise HiveError(f"{'/'.join(repo)} is here already")
            try:
                found = github.clone(*repo, folder / name)
                try:
                    hives.add(name, str(found))
                except BaseException:
                    shutil.rmtree(folder / name, ignore_errors=True)
                    raise
            except (HiveError, git.GitError, OSError, subprocess.CalledProcessError) as error:
                logging.getLogger("hive").warning("%s could not be cloned: %s", "/".join(repo), error)
                if not me or "holds no hive yet" in str(error):  # this machine's page may see the server's words
                    raise HiveError(str(error)) from None
                raise HiveError(f"{'/'.join(repo)} could not be cloned: the server's log may say why") from None
        return {"done": name}

    def new_hive(self, me: str, sure: bool, body: dict[str, Any]) -> dict[str, Any]:
        """A hive made in --hives-folder, by its name alone, listed and served at once; no path is taken or told."""
        folder = self.public.hives_folder
        if folder is None:
            raise HiveError("hives are not made from this page: the server has no --hives-folder")
        name = hives.check_name(_name(body))
        with self.making:
            if name in hives.listed():
                raise HiveError(f"there is a hive named {name} already")
            where = folder / name
            if where.exists():
                raise HiveError(f"a folder named {name} is there already: pick another name")
            try:
                init_hive(where)
                hives.add(name, str(where))
            except (HiveError, git.GitError, OSError) as error:
                logging.getLogger("hive").warning("a new hive %s could not be made: %s", name, error)
                raise HiveError(f"{name} could not be made: the server's log may say why") from None
        return {"done": name}
