"""What changes a hive, by name and arguments: the agents' tools, and several at once as one change.

A verb of `hive.model.verbs` takes Python arguments; here each is an operation as an agent gives it (`op` and
`args`, named as the tool's), so one tool call, a line of a batch and an operation of a structured batch are the
same thing, checked the same way.
"""

import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hive.core import git
from hive.core.store import HiveError, Node, batch, changes, iter_nodes, writer
from hive.model import verbs

MOST = 200  # operations in one batch: more is several changes
_KEY = re.compile(r"[\w.:-]{1,80}")


def many(value: list[str] | str | None) -> list[str]:
    values = [value] if isinstance(value, str) else value or []
    return [str(v).strip() for v in values if str(v).strip()]


def tags(value: list[str] | str | None) -> list[str]:
    words = " ".join(many(value)).replace(",", " ").split()
    return [f"@{word.lstrip('@')}" for word in words if word.lstrip("@")]


def _add(root: Path, trigger: str, text: str = "", topic: str = "", url: str = "", tags_: Any = "", source: Any = None,
         based_on: Any = None, replaces: Any = None, remind: str = "", title: str = "", name: str = "",
         corroborate: bool = False, new: bool = False, kind: str = "", description: str = "",
         verdict: str = "") -> verbs.Result:
    if not topic and not corroborate:
        raise HiveError('a topic is required: topic="trip/kyoto/" (an existing topic, or a new one)')
    try:
        return verbs.add(root, text, url, topic, tags(tags_), sources=many(source), based_on=many(based_on),
                         replaces=many(replaces), remind=remind, title=title, name=name, new=bool(new),
                         also=bool(corroborate), kind=kind, description=description, verdict=verdict, trigger=trigger)
    except verbs.RepeatError as error:
        said = HiveError(error.hint("new=true", "corroborate=true"))
        said.code = error.code
        raise said from None


def _edit(root: Path, trigger: str, item: str, text: str = "", source: Any = None, append: str = "", title: str = "",
          remind: str = "", version: str = "", kind: str = "", find: str = "", correct: str = "", description: str = "",
          verdict: str = "", verdicts: Any = None) -> verbs.Result:
    return verbs.edit(root, item, text, sources=many(source), append=append, title=title, remind=remind, kind=kind,
                      find=find, correct=correct, description=description, verdict=verdict,
                      verdicts=None if verdicts is None else _listed(verdicts), trigger=trigger, as_read=version)


def _listed(value: Any) -> list[str]:
    """Words that may hold spaces: a list, or one string with commas between them."""
    return [str(v).strip() for v in (value if isinstance(value, list) else str(value).split(",")) if str(v).strip()]


def _link(root: Path, trigger: str, item: str, rel: str, to: Any, remove: bool = False) -> verbs.Result:
    return verbs.link(root, item, rel, many(to), bool(remove), trigger)


def _move(root: Path, trigger: str, item: str, to: str) -> verbs.Result:
    return verbs.move(root, item, to, trigger)


def _tag(root: Path, trigger: str, item: str, tags_: Any = "", remove: Any = "") -> verbs.Result:
    """`remove`: true takes the tags given off; as text (a terminal's, an older batch's), the tags it names."""
    if remove is True:
        return verbs.tag(root, item, [], tags(tags_), trigger)
    return verbs.tag(root, item, tags(tags_), tags(remove or ""), trigger)


def _done(root: Path, trigger: str, item: str, result: str = "", based_on: Any = None, replaces: Any = None,
          ruled_out: bool = False, source: Any = None, title: str = "", description: str = "",
          verdict: str = "") -> verbs.Result:
    return verbs.done(root, item, result, based_on=many(based_on), replaces=many(replaces), ruled_out=bool(ruled_out),
                      sources=many(source), title=title, description=description, verdict=verdict, trigger=trigger)


def _delete(root: Path, trigger: str, item: str, force: bool = False) -> verbs.Result:
    try:
        return verbs.delete(root, item, bool(force), trigger)
    except verbs.ForceError as error:
        said = HiveError(f"{error.why}: force=true deletes it all the same")
        said.code = error.code
        raise said from None


def _keep(root: Path, trigger: str, item: str, checked: str = "", snapshot: bool = False, note: str = "") -> verbs.Result:
    """`note`: what was checked, as the page names it."""
    return verbs.keep(root, item, checked or note, trigger, snapshot=bool(snapshot))


def _defer(root: Path, trigger: str, item: str, why: str = "", until: str = "") -> verbs.Result:
    return verbs.defer(root, item, why, until or verbs.DEFER, trigger)


OPS: dict[str, Callable[..., verbs.Result]] = {
    "add": _add, "edit": _edit, "link": _link, "move": _move, "tag": _tag, "done": _done, "delete": _delete, "keep": _keep,
    "defer": _defer}
NEEDS = {"edit": ("item",), "link": ("item", "rel", "to"), "move": ("item", "to"), "tag": ("item",), "done": ("item",),
         "delete": ("item",), "keep": ("item",), "defer": ("item", "why")}


def takes(op: str) -> tuple[str, ...]:
    """The arguments an operation takes, as an agent names them."""
    code = OPS[op].__code__
    return tuple(name.rstrip("_") for name in code.co_varnames[2:code.co_argcount])


def _mistyped(op: str, args: dict[str, Any]) -> str:
    """What is wrong with the kind of an argument, said: "force": "false" is text, and would count as true."""
    params = {name.rstrip("_"): p for name, p in inspect.signature(OPS[op]).parameters.items()}
    for name, value in args.items():
        if params[name].annotation is bool:
            if not isinstance(value, bool):
                return f"{name} is true or false, not {value!r}"
        elif isinstance(value, bool) and params[name].annotation is Any:
            continue  # tag's remove: true, or the tags as text
        elif isinstance(value, list) and params[name].annotation is Any:
            if not all(isinstance(v, str) for v in value):
                return f"{name} is a list of texts"
        elif value is not None and not isinstance(value, str):
            return f"{name} is text, not {value!r}"
    return ""


def run(root: Path, op: str, args: dict[str, Any], trigger: str = "") -> verbs.Result:
    """One operation, as an agent gives it."""
    return OPS[op](root, trigger, **{"tags_" if name == "tags" else name: value for name, value in args.items()})


@dataclass
class Step:
    """One change of a batch: what to run, and what it is called when it fails."""

    op: str
    do: Callable[[dict[str, str]], verbs.Result]  # given what the steps before it named: {"$x": address}
    where: str  # "line 3", "operation 3"
    named: str = ""  # `as`: what later steps call the note it made, $named
    fresh: bool = False  # it names a note an earlier step made ("$x")


@dataclass
class Receipt:
    """What a batch did, step by step, or would do (`dry`)."""

    steps: list[tuple[Step, verbs.Result]] = field(default_factory=list)
    change: str = ""
    warning: str = ""  # saved, and something about it to know
    dry: bool = False
    again: bool = False  # this key was used: what it made then is there, nothing was done now
    revision: str = ""  # the hive's version the batch was tried on, or left
    created: list[Node] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


class _Tried(Exception):  # noqa: N818 - not an error: it takes the batch back
    pass


def structured(root: Path, operations: list[dict[str, Any]], trigger: str = "") -> list[Step]:
    """Operations as data, every one checked before any runs: {"op": "add", "as": "x", "args": {…}}. A later one
    names what an earlier one made as "$x", in `item` or any argument that names notes."""
    steps: list[Step] = []
    known: set[str] = set()
    for at, given in enumerate(operations, 1):
        where = f"operation {at}"
        if not isinstance(given, dict) or given.get("op") not in OPS:
            raise HiveError(f'{where}: "op" is one of {", ".join(OPS)}; nothing was changed')
        op, args, named = str(given["op"]), given.get("args") or {}, str(given.get("as") or "").lstrip("$")
        if set(given) - {"op", "args", "as"} or not isinstance(args, dict):
            raise HiveError(f'{where} ({op}): give {{"op", "args", "as"}}, its arguments inside "args"; nothing was changed')
        if wrong := sorted(set(args) - set(takes(op))):
            raise HiveError(f"{where} ({op}) takes no {', '.join(wrong)}: {', '.join(takes(op))}; nothing was changed")
        if missing := [name for name in NEEDS.get(op, ()) if not args.get(name)]:
            raise HiveError(f"{where} ({op}) needs {', '.join(missing)}; nothing was changed")
        if wrong := _mistyped(op, args):
            raise HiveError(f"{where} ({op}): {wrong}; nothing was changed")
        args = {name: value for name, value in args.items() if value is not None}
        for ref in _refs(args):
            if ref not in known:
                raise HiveError(f'{where} ({op}): no operation before it is "as": "{ref}"; nothing was changed')
        if named:
            if not re.fullmatch(r"[A-Za-z_]\w*", named) or named in known:
                raise HiveError(f'{where}: "as" is a new name of letters, digits and _; nothing was changed')
            known.add(named)

        def do(made: dict[str, str], op: str = op, args: dict[str, Any] = args) -> verbs.Result:
            return run(root, op, _filled(args, made), trigger)

        steps.append(Step(op, do, where, named, fresh=bool(_refs({"item": args["item"]} if "item" in args else {}))))
    return steps


_NAMES = ("item", "to", "source", "based_on", "replaces")  # the arguments that name notes: a text may say $5


def _refs(args: dict[str, Any]) -> list[str]:
    said = [v for name in _NAMES if name in args for v in many(args[name])]
    return [v[1:] for v in said if re.fullmatch(r"\$[A-Za-z_]\w*", v)]


def _filled(args: dict[str, Any], made: dict[str, str]) -> dict[str, Any]:
    def fill(value: Any) -> Any:
        if isinstance(value, list):
            return [fill(v) for v in value]
        return made.get(str(value).strip(), value)

    return {name: fill(value) if name in _NAMES else value for name, value in args.items()}


def apply(root: Path, steps: list[Step], message: str, trigger: str = "", evidence: str = "", *, dry: bool = False,
          revision: str = "", key: str = "") -> Receipt:
    """Every step as one change, or none of them.

    Args:
        dry: Do it all, say what it did, and take it back: nothing is kept.
        revision: The hive's version this was planned on (a `dry` run's): refused when a note it changes, or
            rests on, was changed since.
        key: The caller's name for this change: asked again, it is not made again.
    """
    if len(steps) > MOST:
        raise HiveError(f"{len(steps)} operations: at most {MOST} in one batch")
    if key and not _KEY.fullmatch(key):
        raise HiveError("key: 1 to 80 letters, digits, . _ : and -")
    with writer(root):
        if key and (sha := git.keyed(key, root)):
            return Receipt(change=sha[:12], again=True)
        planned = git.commit_of(revision, root) if re.fullmatch(r"[0-9a-f]{4,40}", revision) else ""
        if revision and not planned:
            raise HiveError(f"revision {revision} is no version of this hive: take the one a dry run gives")
        receipt = Receipt(dry=dry)
        try:
            with changes() as made, batch(root, message, trigger, evidence, key=key):
                receipt.revision = git.head(root)[:12]
                before = {_id(n): n.address for n in iter_nodes(root)}
                names: dict[str, str] = {}
                for step in steps:
                    result = _run_step(step, names)
                    receipt.steps.append((step, result))
                    if step.named and result.node is not None:
                        names[f"${step.named}"] = result.node.address
                _count(root, receipt, before, planned)
                if dry:
                    raise _Tried
        except _Tried:
            return receipt
        if made:
            receipt.change, receipt.warning = made[-1].sha, made[-1].unpinned
            receipt.revision = git.head(root)[:12]
        return receipt


def _run_step(step: Step, names: dict[str, str]) -> verbs.Result:
    try:
        return step.do(names)
    except HiveError as error:
        why = str(error).rstrip(".")
        if step.op == "keep" and step.fresh and why.startswith("nothing to review"):  # measured: an agent kept one anyway
            why += ": it is new in this batch, made on what the notes it rests on say at its end. Leave this keep out"
        failed = HiveError(f"{step.where} ({step.op}): {why}; nothing was changed")
        failed.code = error.code
        raise failed from error


def _id(node: Node) -> str:
    return str(node.metadata.get("handle") or node.address)


def _count(root: Path, receipt: Receipt, before: dict[str, str], planned: str) -> None:
    """What the steps made of the notes, before it is committed; refused when others changed them since `planned`."""
    files = {path for status, path in git.pending(root) if status != "D"}
    after = {_id(n): n for n in iter_nodes(root)}
    receipt.created = [n for i, n in after.items() if i not in before and n.kind != "topic"]
    updated = [n for i, n in after.items() if i in before and (n.address != before[i] or f"{n.address}.md" in files)]
    gone = [address for i, address in before.items() if i not in after]
    receipt.counts = {"created": len(receipt.created), "updated": len(updated), "deleted": len(gone)}
    if planned:
        mine = {f"{n.address}.md" for n in (*receipt.created, *updated)} | {f"{before[_id(n)]}.md" for n in updated}
        mine |= {f"{a}.md" for a in gone} | {f"{link.to}.md" for n in (*receipt.created, *updated) for link in n.links}
        if met := sorted(mine & git.changed_since(planned, root)):
            raise verbs.ChangedError(f"changed since revision {planned[:7]}: {', '.join(p.removesuffix('.md') for p in met[:5])}; "
                                     "read them again and plan again; nothing was changed")
