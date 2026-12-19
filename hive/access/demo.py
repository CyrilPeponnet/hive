"""hive serve --demo: Hive to try, with no account. Whoever opens it gets a hive of their own, as a guest.

A guest is a person with no passkey, signed in by the cookie they got when they started: what they reach is
checked as for anyone served from outside, and that is their own hives, no one else's. There is no admin, no
Manage, no remote. A demo is small and thrown away: hives, notes and requests are limited, and a guest gone quiet
makes room for the next. Where the host forgets its disk (a free one does), everything goes with it.
"""

import secrets
import shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hive.core import hives
from hive.core.store import HiveError, Room, describe, init_hive
from hive.model import operations

if TYPE_CHECKING:
    from hive.access.public import Public
    from hive.access.store import Person

GUESTS = 100
HIVES = 4  # each guest's, the two they start with included
ROOM = Room(notes=200, size=5_000_000)  # each hive's, its history included
QUIET = 30 * 60  # seconds without a request after which a guest may make room for another
PREFIX = "guest-"
STARTS, CALLS = (20, 60.0), (240, 60.0)  # demos started by everyone, requests of one guest: so many in so many seconds
STARTS_FROM = (10, 600.0)  # demos started from one address: nobody fills the demo alone, an office still gets in
BY = "hive/demo"
ABOUT = {"move": "Moving house: the date, the movers, the van, what is left to pack.",
         "api": "A team's API work: decisions, the limits found, what to do next."}
ASSISTANT = "claude-code"
# Two small hives to look at, each built in steps, then changed: a fact moves, and what is based on it is to review.
# Each step is its own change, by whom and why: an assistant's research among them, for the page to tell how the
# knowledge got there. A step names a note of an earlier one by its words.
SAMPLES: dict[str, list[tuple[str, str, list[dict[str, Any]]]]] = {
    "move": [
        (BY, "an example to try Hive with", [
            {"op": "add", "args": {"text": "Moving day: Saturday 14 March.", "topic": "move/", "source": "the sale contract"}},
            {"op": "add", "args": {"text": "Pack the kitchen", "topic": "move/", "tags": ["todo"]}},
            {"op": "add", "args": {"text": "Tell the bank the new address", "topic": "move/", "tags": ["todo"]}},
        ]),
        (ASSISTANT, "compared three movers", [
            {"op": "add", "args": {
                "title": "Swift Movers: £850 for a two-bedroom flat", "topic": "move/", "source": "swiftmovers.example.com, price calculator",
                "text": "Packing included. The cheapest of three quotes with packing."}},
            {"op": "add", "as": "vans", "args": {"text": "Budget Vans: £620, van and driver only", "topic": "move/",
                                                 "source": "budgetvans.example.com", "tags": ["todo"]}},
            {"op": "done", "args": {"item": "$vans", "ruled_out": True,
                                    "result": "No packing, and no Saturday slot left in March."}},
        ]),
        (BY, "an example to try Hive with", [
            {"op": "add", "args": {"text": "Swift Movers booked for Saturday 14 March, 8am.", "topic": "move/",
                                   "based_on": ["Moving day: Saturday 14 March", "Swift Movers: £850"]}},
            {"op": "add", "args": {"text": "Parking permit for the van on moving day.", "topic": "move/",
                                   "based_on": ["Moving day: Saturday 14 March"]}},
        ]),
        (BY, "an example to try Hive with", [
            {"op": "edit", "args": {"item": "Moving day: Saturday 14 March", "text": "Moving day: Saturday 21 March.",
                                    "source": "the buyers asked for one more week"}},
        ]),
    ],
    "api": [
        (ASSISTANT, "looked into how long tokens should last", [
            {"op": "add", "args": {
                "title": "A refresh token in a browser must be rotated on each use", "topic": "sign-in/",
                "source": "RFC 9700, OAuth 2.0 security best practice",
                "text": "When a stolen one is used, the second use of the same token gives the theft away."}},
            {"op": "add", "as": "long", "args": {"text": "Access tokens that last a day, with no refresh token", "topic": "sign-in/",
                                                 "source": "RFC 9700, OAuth 2.0 security best practice", "tags": ["todo"]}},
            {"op": "done", "args": {"item": "$long", "ruled_out": True,
                                    "result": "A stolen token would work for a whole day, and nothing would give the theft away."}},
        ]),
        (BY, "an example to try Hive with", [
            {"op": "add", "as": "life", "args": {"text": "Access tokens last 60 minutes; a refresh token renews them.", "topic": "sign-in/",
                                                 "based_on": ["A refresh token in a browser must be rotated"]}},
            {"op": "add", "args": {"text": "The web app renews the access token every 50 minutes, on a timer.", "topic": "sign-in/", "based_on": ["$life"]}},
            {"op": "add", "args": {"text": "The mobile app keeps the refresh token in the keychain, never the access token.", "topic": "sign-in/", "based_on": ["$life"]}},
            {"op": "add", "args": {"text": "Add sign-out from every device", "topic": "sign-in/", "tags": ["todo"]}},
        ]),
        (BY, "an example to try Hive with", [
            {"op": "edit", "args": {"item": "Access tokens last 60 minutes", "text": "Access tokens last 15 minutes; a refresh token renews them.",
                                    "source": "incident: a token leaked in a HAR file was used 40 minutes later"}},
        ]),
    ],
}
FIRST = "move"

class BusyError(HiveError):
    """Too much at once: asked again in a while, it works."""


class Demo:
    def __init__(self, public: "Public", folder: Path) -> None:
        self.public, self.access, self.folder = public, public.access, folder
        mine = folder.resolve()
        if any(not p.name.startswith(PREFIX) for p in self.access.people()) or \
                any(not path.resolve().is_relative_to(mine) for path in hives.listed().values()):
            raise HiveError("--demo is for a server of its own: this one has people or hives already")
        self.seen: dict[str, float] = {}  # when each guest last asked for something
        self.asked: dict[str, tuple[float, int]] = {}  # per caller: since when, how many
        self.samples = folder / ".sample"
        shutil.rmtree(self.samples, ignore_errors=True)
        for name, stages in SAMPLES.items():
            init_hive(self.samples / name)
            describe(self.samples / name, ABOUT[name], BY)
            for by, why, stage in stages:  # each its own change: the last is what the others are to review for
                operations.apply(self.samples / name, operations.structured(self.samples / name, stage, by), why, by)

    def many(self, caller: str, most: tuple[int, float]) -> bool:
        """Whether `caller` asked more often than `most` allows."""
        count, span = most
        now = time.monotonic()
        since, so_far = self.asked.get(caller, (now, 0))
        if now - since > span:
            since, so_far = now, 0
        if len(self.asked) > 10 * GUESTS:
            self.asked = {k: v for k, v in self.asked.items() if now - v[0] <= span}
        self.asked[caller] = (since, so_far + 1)
        return so_far >= count

    def saw(self, guest: str) -> None:
        self.seen[guest] = time.monotonic()

    def theirs(self, guest: str) -> list[str]:
        return [hive for hive, rows in self.access.grants().items() if any(who == guest for who, _, _ in rows)]

    def start(self, address: str = "") -> "Person":
        """A new guest, from `address` when known, with the examples to look at."""
        with self.public.manage.making:
            if address and self.many("start " + address, STARTS_FROM):
                raise BusyError("many demos were started from where you are: try again in ten minutes")
            if self.many("start", STARTS):
                raise BusyError("many people are starting a demo: try again in a minute")
            guests = [p.name for p in self.access.people()]
            if len(guests) >= GUESTS:
                now = time.monotonic()
                oldest = min(guests, key=lambda name: self.seen.get(name, 0.0))
                if now - self.seen.get(oldest, 0.0) < QUIET:
                    raise BusyError("the demo is full: try again in half an hour")
                self._erase(oldest)
            name = PREFIX + secrets.token_hex(3)
            self.access.invite(name)
            person = self.access.person(name)
            assert person is not None
            self.saw(name)
            for sample in SAMPLES:
                self._make(name, sample, self.samples / sample)
            return person

    def first(self, guest: str, wanted: str = "") -> str:
        """The hive a new guest opens on: the example they asked for, else the move."""
        return f"{wanted if wanted in SAMPLES else FIRST}-{guest.removeprefix(PREFIX)}"

    def examples(self, guest: str) -> dict[str, str]:
        """The hive of each example `guest` started with, by example."""
        return {sample: f"{sample}-{guest.removeprefix(PREFIX)}" for sample in SAMPLES}

    def new_hive(self, guest: str, name: str) -> str:
        """An empty hive for `guest`, named with their own ending: a name says nothing of other guests' hives."""
        with self.public.manage.making:
            if len(self.theirs(guest)) >= HIVES:
                raise HiveError(f"a demo has {HIVES} hives at most")
            return self._make(guest, hives.check_name(name.strip()[:40]))

    def _make(self, guest: str, name: str, copy: Path | None = None) -> str:
        name = f"{name}-{guest.removeprefix(PREFIX)}"
        where = self.folder / name
        if where.exists():
            raise HiveError("you have a hive of that name already")
        if copy is not None:
            shutil.copytree(copy, where, symlinks=True)
        else:
            init_hive(where)
        hives.add(name, str(where))
        self.access.grant(name, guest, False, "write")
        return name

    def erase(self, guest: str) -> None:
        with self.public.manage.making:
            self._erase(guest)

    def _erase(self, guest: str) -> None:
        """The guest, their assistants and their hives."""
        theirs = self.theirs(guest)
        self.access.remove(guest)
        self.seen.pop(guest, None)
        for name in theirs:
            where = hives.remove(name)
            if where.parent == self.folder:
                shutil.rmtree(where, ignore_errors=True)


