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
from typing import TYPE_CHECKING

from hive.core import hives
from hive.core.store import HiveError, Room, init_hive
from hive.model import operations

if TYPE_CHECKING:
    from hive.access.public import Public
    from hive.access.store import Person

GUESTS = 100
HIVES = 3  # each guest's
ROOM = Room(notes=200, size=5_000_000)  # each hive's, its history included
QUIET = 30 * 60  # seconds without a request after which a guest may make room for another
PREFIX = "guest-"
STARTS, CALLS = (20, 60.0), (240, 60.0)  # demos started by everyone, requests of one guest: so many in so many seconds
STARTS_FROM = (10, 600.0)  # demos started from one address: nobody fills the demo alone, an office still gets in
BY = "hive/demo"
SAMPLE = [
    {"op": "add", "as": "season", "args": {
        "title": "Cherry blossom peaks in the first week of April", "topic": "kyoto/", "source": "Kyoto tourism office",
        "text": "Most years the city is in full bloom between 1 and 8 April. Hotels fill up two months before."}},
    {"op": "add", "as": "rooms", "args": {
        "title": "A ryokan near Gion costs about ¥28,000 a night", "topic": "kyoto/", "source": "three quotes by email",
        "text": "Two guests, breakfast included. Free to cancel until 14 days before."}},
    {"op": "add", "args": {
        "title": "Go from 2 to 7 April", "topic": "kyoto/", "based_on": ["$season", "$rooms"],
        "text": "Inside the blossom week, and five nights fit the budget."}},
    {"op": "add", "args": {"text": "Book the ryokan", "topic": "kyoto/", "tags": ["todo"], "based_on": ["$rooms"]}},
    {"op": "add", "args": {"text": "Rail pass or single tickets?", "topic": "getting-around/", "tags": ["todo"]}},
]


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
        self.sample = folder / ".sample"
        shutil.rmtree(self.sample, ignore_errors=True)
        init_hive(self.sample)
        operations.apply(self.sample, operations.structured(self.sample, SAMPLE, BY), "a trip to try Hive with", BY)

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
        """A new guest, from `address` when known, with a small hive to look at."""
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
            self._make(name, "trip", self.sample)
            return person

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


