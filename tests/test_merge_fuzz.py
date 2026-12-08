"""Random work on 3 to 5 clones of one hive, synced at random (idle merges and busy ones), then synced until
even: every clone has the same tree, every file checks, and nothing anyone wrote is lost, except what a later
change that had seen it took away (a delete, a rewrite of the text, an undo of it).

    HIVE_FUZZ_SEEDS=2000 pytest tests/test_merge_fuzz.py -n auto    # the long run (default: a few seeds)
    HIVE_FUZZ_SEED=1234 pytest tests/test_merge_fuzz.py             # one seed again
"""

import os
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from clones import Hives, environment, git, problems

from hive.core.store import HiveError, iter_nodes
from hive.model import verbs

FIRST = int(os.environ.get("HIVE_FUZZ_FIRST", "0"))
SEEDS = [int(os.environ["HIVE_FUZZ_SEED"])] if os.environ.get("HIVE_FUZZ_SEED") else range(
    FIRST, FIRST + int(os.environ.get("HIVE_FUZZ_SEEDS", "3")))
STEPS = int(os.environ.get("HIVE_FUZZ_STEPS", "24"))


@dataclass
class Fact:
    """Something written that must survive: a string in an item's file, or a tag on it."""

    handle: str
    said: str
    commits: set[str]  # the commits that wrote it
    kind: str = "text"  # text (in the body), tag, mark (anywhere in the file), item (the item itself)


@dataclass
class World:
    h: Hives
    rng: random.Random
    facts: list[Fact] = field(default_factory=list)
    removals: list[tuple[str, str, str]] = field(default_factory=list)  # (handle, what: delete|rewrite, commit)
    undone: set[str] = field(default_factory=set)  # commits an undo took back
    step: int = 0


def _head(root: Path) -> str:
    return git(root, "rev-parse", "HEAD")


def _made(root: Path, before: str) -> set[str]:
    out = git(root, "rev-list", f"{before}..HEAD") if before else ""
    return set(out.split())


def _items(root: Path) -> list:
    return [n for n in iter_nodes(root) if n.kind != "topic" and n.metadata.get("handle")]


def _act(w: World, name: str) -> None:
    """One random verb on clone `name`, its facts and removals recorded."""
    h, rng = w.h, w.rng
    root, who = h[name], h.who(name)
    w.step += 1
    tag = f"s{w.step}{name}"
    items = _items(root)
    roll = rng.random()
    before = _head(root)
    h.clock.tick()
    record: list[tuple[str, str, str]] = []
    try:
        if roll < 0.15 or not items:
            topic = rng.choice(["trip/", "work/", "trip/kyoto/"])
            made = verbs.add(root, f"Item {tag} says something", topic=topic, sources=[f"src {tag}"],
                             tags=["@todo"] if rng.random() < 0.5 else [], new=True, trigger=who).node
            record.append((str(made.metadata["handle"]), f"Item {tag}", "item"))
        else:
            node = rng.choice(items)
            ref = str(node.metadata["handle"])
            verb = rng.choice(["append", "append", "tag", "tag", "source", "content", "title", "done", "move",
                               "untag", "delete", "undo", "link", "summary", "pin"])
            if verb == "append":
                verbs.edit(root, ref, append=f"Paragraph {tag}", trigger=who)
                record.append((ref, f"Paragraph {tag}", "text"))
            elif verb == "tag":
                verbs.tag(root, ref, [f"@t-{tag}"], trigger=who)
                record.append((ref, f"t-{tag}", "tag"))
            elif verb == "untag":
                labels = sorted(node.labels - {"done", "ruled-out", "decided", "merge-conflict"})
                fuzz = [t for t in labels if t.startswith("t-")]
                if not fuzz:
                    return
                gone = rng.choice(fuzz)
                verbs.tag(root, ref, remove=[f"@{gone}"], trigger=who)
                w.removals.append((ref, f"untag:{gone}", _head(root)))
            elif verb == "source":
                verbs.edit(root, ref, sources=[f"source {tag}"], trigger=who)
                record.append((ref, f"source {tag}", "mark"))
            elif verb == "content":
                verbs.edit(root, ref, f"Rewritten {tag}", trigger=who)
                record.append((ref, f"Rewritten {tag}", "text"))
                w.removals.append((ref, "rewrite", _head(root)))
                w.removals.append((ref, "retitle", _head(root)))
            elif verb == "title":
                verbs.edit(root, ref, title=f"Title {tag}", trigger=who)
                record.append((ref, f"Title {tag}", "mark"))
                w.removals.append((ref, "retitle", _head(root)))
            elif verb == "done":
                verbs.done(root, ref, f"Result {tag}", ruled_out=rng.random() < 0.3, trigger=who)
                record.append((ref, f"Result {tag}", "text"))
            elif verb == "move":
                verbs.move(root, ref, rng.choice(["trip/", "work/", "elsewhere/"]), trigger=who)
            elif verb == "delete":
                verbs.delete(root, ref, trigger=who)
                w.removals.append((ref, "delete", _head(root)))
            elif verb == "undo":
                said = verbs.undo(root, trigger=who)
                undid = re.match(r"Undid ([0-9a-f]+)", said.lines[0])
                if undid:
                    w.undone.add(git(root, "rev-parse", undid.group(1)))
            elif verb == "link":
                other = rng.choice(items)
                if other.address == node.address:
                    return
                verbs.link(root, ref, "based-on", [str(other.metadata["handle"])], trigger=who)
                record.append((ref, f"/{other.address}.md", "link"))
            elif verb == "summary":
                verbs.edit(root, "trip/", f"Summary {tag}", trigger=who)
            elif verb == "pin":
                verbs.tag(root, ref, ["@pinned"], trigger=who)
    except HiveError:
        return  # refused (done twice, undo with nothing, delete of what others are based on): no change
    made = _made(root, before)
    for handle, said, kind in record:
        if kind == "link":
            continue  # the target may move: its path is not a fact
        w.facts.append(Fact(handle, said, made, kind))


def _is_ancestor(root: Path, a: str, b: str) -> bool:
    import subprocess

    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=root, check=False).returncode == 0


def _lost_on_purpose(w: World, fact: Fact, root: Path) -> bool:
    if fact.commits & w.undone:
        return True
    for handle, what, commit in w.removals:
        if handle != fact.handle or commit in fact.commits or not any(
                _is_ancestor(root, c, commit) for c in fact.commits):
            continue
        if what == "delete" or (what == "rewrite" and fact.kind == "text"):
            return True
        if what == "retitle" and fact.said.startswith("Title "):  # a later title, that had seen it
            return True
        if what == f"untag:{fact.said}" and fact.kind == "tag":
            return True
    return False


def _run(seed: int, place: Path) -> None:
    rng = random.Random(seed)
    names = "abcde"[: rng.randint(3, 5)]
    h = Hives(place, names)
    w = World(h, rng)
    for _ in range(3):
        _act(w, "a")
    h.even()
    for _ in range(STEPS):
        name = rng.choice(names)
        if rng.random() < 0.3:
            done = h.sync(name, busy=rng.random() < 0.4)
            assert done.state != "refused", (seed, done)
        else:
            _act(w, name)
    h.even()
    root = h["a"]
    tree = git(root, "rev-parse", "HEAD^{tree}")
    for name in names:
        assert git(h[name], "rev-parse", "HEAD^{tree}") == tree, seed
        assert not git(h[name], "status", "--porcelain"), seed
    assert not problems(root), (seed, problems(root))
    nodes = {str(n.metadata.get("handle")): n for n in iter_nodes(root) if n.metadata.get("handle")}
    for fact in w.facts:
        if _lost_on_purpose(w, fact, root):
            continue
        node = nodes.get(fact.handle)
        assert node is not None, (seed, "item lost", fact)
        raw = (root / f"{node.address}.md").read_text()
        if fact.kind == "tag":
            assert fact.said in node.labels, (seed, fact, sorted(node.labels))
        elif fact.kind != "item":
            assert fact.said in raw, (seed, fact, raw)


@pytest.mark.parametrize("seed", SEEDS)
def test_random_work_on_several_clones_converges(seed: int, tmp_path: Path) -> None:
    with environment():
        _run(seed, tmp_path)
