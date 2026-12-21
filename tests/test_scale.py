"""Work that does not grow with the hive: counted, not timed, so it holds on any machine.

A hive of chains of notes, each based on the one before, pinned to the version it saw, some sources changed since:
what a read asks git, what an add compares itself with, how often a command reads the hive, how much the review
works out. HIVE_SCALE=N times every tool on a hive of about N notes instead, and prints it (`-s` to see it).
"""

import json
import os
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from conftest import isolated

from hive.core import git, index
from hive.core.store import BASED_ON, Link, Node, commit, init_hive, iter_nodes, load, save
from hive.mcp import server
from hive.model import keywords
from hive.tracking.review import Review

WORDS = ["cache", "queue", "index", "shard", "replica", "lease", "token", "batch", "window", "budget", "ledger", "quota"]


def grown(root: Path, chains: int, length: int) -> list[str]:
    """`chains` topics of `length` notes, each after the first based on the one before; one note in five changed
    since: to review, and what follows it after it. The addresses, in order."""
    init_hive(root)
    made = [f"t{c}/n{i}" for c in range(chains) for i in range(length)]
    for n, address in enumerate(made):
        a, b = WORDS[n % len(WORDS)], WORDS[(n * 7 + 3) % len(WORDS)]
        save(root, Node(address, f"The {a} holds {n} entries", f"The {a} holds {n} entries when the {b} is full. "
                        f"Measured on run {n}, with {n % 5} retries.", metadata={"handle": f"{n:04x}"}))
    commit(root, "seed")
    seen = git.head(root)
    for before, address in zip(made, made[1:], strict=False):
        if before.split("/")[0] == address.split("/")[0]:
            node = load(root, address)
            node.links.append(Link(to=before, rel=BASED_ON, seen=seen))
            save(root, node)
    commit(root, "pins")
    for address in made[::5]:
        node = load(root, address)
        node.content += " Then measured again: twice that."
        save(root, node)
    commit(root, "measured again")
    return made


@pytest.fixture(scope="module")
def hive(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    where = tmp_path_factory.mktemp("scale")
    with pytest.MonkeyPatch.context() as patch:  # made before any test's own isolation
        isolated(patch, where)
        grown(where / "hive", 40, 15)
        yield where / "hive"


@contextmanager
def counted(*targets: tuple[Any, str]) -> Iterator[Counter[str]]:
    """How many times each of these functions is called inside."""
    calls: Counter[str] = Counter()

    def counting(fn: Callable[..., Any], name: str) -> Callable[..., Any]:
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            calls[name] += 1
            return fn(*args, **kwargs)
        return wrapped

    with pytest.MonkeyPatch.context() as patch:
        for owner, name in targets:
            patch.setattr(owner, name, counting(getattr(owner, name), name))
        yield calls


@pytest.fixture
def tool(hive: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., str]:
    monkeypatch.setenv("HIVE_CACHE", str(hive.parent / "cache"))  # its index, built once
    found = server.tools(hive)
    return lambda name, **args: str(found[name][0](**args))


def test_what_a_note_saw_of_its_sources_is_read_from_git_once_not_on_every_read(tool) -> None:
    tool("hive_context")
    with counted((git, "read")) as calls:
        tool("hive_context")
        tool("hive_review")
    assert calls["read"] < 10  # was a read per dependency, every time: 560 here


def test_a_read_checks_the_files_and_reads_the_notes_once(hive: Path, tool) -> None:
    notes = len(iter_nodes(hive))
    for name, args in (("hive_context", {}), ("hive_review", {}), ("hive_list", {"words": "cache"}),
                       ("hive_read", {"item": "t3/", "about": "cache"}), ("hive_read", {"item": "t3/n4"})):
        with counted((index, "_reconcile"), (index, "_from_data")) as calls:
            tool(name, **args)
        assert calls["_reconcile"] == 1 and calls["_from_data"] <= notes, (name, calls)


def test_what_is_to_review_is_worked_out_once_for_each_note_not_for_each_pair(hive: Path, tool) -> None:
    with counted((Review, "basis")) as calls:
        said = tool("hive_review", full=True)
    # once for each note after another (440 here): was once for each pair of them, 52,800
    assert "more after it" in said and calls["basis"] < len(iter_nodes(hive))


def test_an_add_compares_itself_with_the_closest_notes_not_with_every_one(hive: Path, tool) -> None:
    notes = len(iter_nodes(hive))
    with counted((keywords, "terms"), (index, "_reconcile")) as calls:
        said = tool("hive_add", text="The lease holds 9999 entries when the ledger is full.", topic="t1/",
                    source="https://example.com/run")
    assert "change" in said
    assert calls["terms"] < notes / 2 and calls["_reconcile"] <= 5, calls  # were every note twice, and 8 checks


def test_a_repeat_is_still_refused_and_found_among_the_closest(hive: Path, tool) -> None:
    said = tool("hive_add", text="The queue holds 1 entries when the ledger is full. Measured on run 1, with 1 retries.",
                topic="t0/", source="https://example.com/run")
    assert said.startswith("error:") and "[0001]" in said


def test_several_reading_a_hive_with_no_index_yet_parse_its_notes_once(hive: Path, monkeypatch) -> None:
    monkeypatch.setenv("HIVE_CACHE", str(hive.parent / "cold"))
    with counted((Node, "from_file")) as calls:
        readers = [threading.Thread(target=index.sync, args=(hive,)) for _ in range(3)]
        for reader in readers:
            reader.start()
        for reader in readers:
            reader.join()
    assert calls["from_file"] == len(iter_nodes(hive))  # was each of them parsing every note, and waiting to write it


@pytest.mark.skipif(not os.environ.get("HIVE_SCALE"), reason="HIVE_SCALE=N: times every tool on N notes")
def test_timings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    size = int(os.environ["HIVE_SCALE"])
    root = tmp_path / "hive"
    start = time.perf_counter()
    grown(root, max(size // 20, 1), 20)
    found = server.tools(root)
    took = {"notes": len(iter_nodes(root)), "made": round(time.perf_counter() - start, 1)}
    for name, args in (("hive_context", {}), ("hive_context", {"about": "cache ledger"}), ("hive_read", {"item": "t1/n3"}),
                       ("hive_read", {"item": "t1/", "about": "cache"}), ("hive_list", {"words": "ledger"}),
                       ("hive_review", {}), ("hive_add", {"text": "The quota holds 77 entries per hour", "topic": "t2/",
                                                          "source": "https://example.com/run"})):
        start = time.perf_counter()
        found[name][0](**args)
        took[f"{name} {json.dumps(args)[:30]}"] = round(time.perf_counter() - start, 3)
    print(json.dumps(took, indent=1))  # noqa: T201 - what it is for
