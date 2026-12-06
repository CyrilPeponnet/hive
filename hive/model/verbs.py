"""The verbs: add, edit, link, move, tag, done, drop and review. Each is one commit, and says what it did."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hive.core import okf
from hive.core.store import (
    DEPENDS_ON,
    SOURCE,
    HiveError,
    Node,
    batch,
    format_commit,
    handles,
    iter_nodes,
    load,
    new_handle,
    node_path,
    now,
    replacements,
    save,
    who,
)
from hive.model import items, links, places
from hive.model.places import INBOX
from hive.tracking import deps, evidence

_DURATION = re.compile(r"^(\d+)([hdwmy])$")
_UNITS = {"h": timedelta(hours=1), "d": timedelta(days=1), "w": timedelta(weeks=1),
          "m": timedelta(days=30), "y": timedelta(days=365)}
_STATE_HELP = {
    items.DONE: "@done is set by hive done, with what came of it",
    items.DEAD_END: "@dead-end is set by hive done --dead-end, with why",
    items.UNREAD: "@unread is set by saving a URL alone",
    items.DECIDED_STATE: "@decided is set by hive done --reason, with what was decided",
}


@dataclass
class Result:
    node: Node | None = None
    lines: list[str] = field(default_factory=list)
    moved: list[Node] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)

    def tail(self) -> str:
        said = [f"source{'s' * (len(self.sources) > 1)}: {', '.join(self.sources)}" if self.sources else "",
                f"reason{'s' * (len(self.reasons) > 1)}: {', '.join(self.reasons)}" if self.reasons else "",
                f"replaces {', '.join(self.replaced)}" if self.replaced else ""]
        return "".join(f" · {part}" for part in said if part)


class RepeatError(HiveError):
    """What is already there; each surface says how to add it anyway, in its own words (`hint`)."""

    def __init__(self, node: Node, ref: str) -> None:
        self.node, self.ref = node, ref
        said = f" → {str(node.metadata['result']).rstrip('.')}" if node.metadata.get("result") else ""
        super().__init__(f'this looks like {ref} "{node.title}"' + (f", already done{said}" if items.is_done(node) else ""))

    def hint(self, new: str, corroborate: str) -> str:
        if items.is_done(self.node):
            return f"{self}. Pass {new} if it is another one."
        return f"{self}. Pass {new} if it says something else, or {corroborate} to add your source to it."


class ForceError(HiveError):
    """Refused unless forced: `why` says what would be lost; the message adds how to force it on the command line."""

    def __init__(self, why: str, then: str) -> None:
        self.why = why
        super().__init__(f"{why}: {then}")


def _short(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _first_line(text: str) -> str:
    stripped = text.strip()
    return stripped.splitlines()[0].strip() if stripped else ""


def _ref(nodes: list[Node], address: str) -> str:
    return f"[{handles(nodes).get(address, address)}]"


def split_tags(words: list[str]) -> tuple[set[str], bool, bool]:
    own: set[str] = set()
    todo = pinned = False
    for word in words:
        name = places.slug(word.lstrip("@"))
        if name in (items.TODO, "to-do"):
            todo = True
        elif name == items.PINNED:
            pinned = True
        elif name in _STATE_HELP:
            raise HiveError(_STATE_HELP[name])
        elif name:
            own.add(name)
    return own, todo, pinned


def stale_after(duration: str) -> str:
    if duration in ("ever", "forever"):
        return ""
    found = _DURATION.match(duration.strip())
    if not found:
        raise HiveError(f"--for {duration}: a number and h, d, w, m (months) or y, or ever")
    start = datetime.fromisoformat(now().replace("Z", "+00:00")).astimezone(UTC)
    return okf.instant((start + int(found.group(1)) * _UNITS[found.group(2)]).isoformat())


def _set_for(node: Node, duration: str) -> None:
    if not duration:
        return
    when = stale_after(duration)
    node.metadata.pop("stale_after", None)
    node.metadata.pop("x-hive-for", None)
    if when:
        node.metadata["stale_after"] = when
        node.metadata["x-hive-for"] = duration


def where(nodes: list[Node], place: str, default: str = "") -> places.Resolved:
    if place:
        return places.resolve(nodes, place, create=True)
    if default:
        return places.Resolved(default, new=default not in places.all_places(nodes))
    return places.Resolved(INBOX)


def _ensure_source(root: Path, url: str, place: str, title: str, trigger: str, result: Result) -> Node:
    existing = next((n for n in items.current(iter_nodes(root)) if n.metadata.get("url") == url), None)
    if existing is not None:
        return existing
    shown = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
    address = places.free_address(root, place, title or shown)
    node = Node(
        address=address, title=_short(title or shown, 80), description=_short(title or shown, 200),
        content=url, metadata={"url": url, "handle": new_handle(root, address), "created": now(), "by": who(trigger)},
    )
    save(root, node, format_commit("save", node.title, trigger))
    result.lines.append(f"Source {node.title} {_ref(iter_nodes(root), address)} in {place}/")
    return node


def _add_said(node: Node, said: list[str], trigger: str) -> None:
    have = items.said_sources(node)
    for source in said:
        if source in have:
            continue
        if not node.metadata.get("evidence"):
            node.metadata["evidence"] = source
        else:
            later = list(node.metadata.get("corroborated") or [])
            node.metadata["corroborated"] = [*later, {"evidence": source, "by": who(trigger), "at": now()}]
        have.append(source)
    pins = evidence.pin(said, trigger=trigger)
    if pins:
        evidence.merge(node, pins)


def _track(root: Path, address: str, target: str, rel: str, trigger: str) -> None:
    if target.endswith("/" + places.PAGE) and load(root, target) is None:
        places.write_page(root, places.place_of(target), "", trigger)
    deps.depend(root, address, target, trigger, rel=rel)


def _quoted(node: Node) -> str:
    return f"{places.place_of(node.address)}/" if places.is_page(node) else f'"{node.title}"'


def _display(root: Path, value: links.Value) -> str:
    node = load(root, value.target) if value.kind == links.ITEM else None
    if node is None:
        return value.shown()
    title = f"{places.place_of(node.address)}/" if places.is_page(node) else node.title
    return f"{title} {_ref(iter_nodes(root), node.address)}"


def attach_sources(root: Path, node: Node, raws: list[str], trigger: str, result: Result) -> None:
    said: list[str] = []
    tracked: list[str] = []
    for raw in raws:
        value = links.read(iter_nodes(root), raw, node.address, prefer=items.is_source)
        if value.kind == links.GROUP:
            raise HiveError("a tag groups items; it is not where something came from")
        if value.kind == links.PAGE:
            page = _ensure_source(root, value.target, places.place_of(node.address), "", trigger, result)
            tracked.append(page.address)
            result.sources.append(f"{page.title} {_ref(iter_nodes(root), page.address)}")
            continue
        if value.kind in (links.ITEM, links.HIVE):
            tracked.append(value.target)
        else:
            said.append(value.target)
        result.sources.append(_display(root, value))
    fresh = load(root, node.address) or node
    if said:
        _add_said(fresh, said, trigger)
        save(root, fresh)
    for target in dict.fromkeys(tracked):
        _track(root, node.address, target, SOURCE, trigger)


def attach_reasons(root: Path, node: Node, raws: list[str], trigger: str, result: Result) -> None:
    for raw in raws:
        nodes = iter_nodes(root)
        value = links.read(nodes, raw, node.address)
        if value.kind in (links.PAGE, links.FILE):
            result.lines.append(f"{raw} is where it came from: a source")
            attach_sources(root, node, [raw], trigger, result)
            continue
        if value.kind == links.GROUP:
            targets = [n.address for n in links.group(nodes, value.target)]
            if not targets:
                raise HiveError(f"nothing carrying @{value.target} can be a reason (to-dos and sources are skipped)")
            result.reasons += [f"{n.title} {_ref(nodes, n.address)}" for n in links.group(nodes, value.target)]
        elif value.kind == links.TEXT:
            made = _write(root, places.place_of(node.address), value.raw, trigger=trigger)
            targets = [made.address]
            result.reasons.append(f"{value.raw} {_ref(iter_nodes(root), made.address)} (a new note)")
        else:
            target = load(root, value.target) if value.kind == links.ITEM else None
            if target is not None and items.is_open(target):
                raise HiveError(f"{target.title} is still open: close it first, then it can be a reason")
            targets = [value.target]
            result.reasons.append(_display(root, value))
        for target_address in targets:
            _track(root, node.address, target_address, DEPENDS_ON, trigger)


def _write(
    root: Path, place: str, text: str, *, todo: bool = False, tags: set[str] | None = None,
    pinned: bool = False, title: str = "", name: str = "", trigger: str = "",
) -> Node:
    head = title or _first_line(text)
    if name:
        address = f"{place}/{places.slug(name)}"
        if load(root, address) is not None:
            raise HiveError(f"{address} already exists: give it another --name")
    else:
        address = places.free_address(root, place, head)
    metadata = {"handle": new_handle(root, address), "created": now(), "by": who(trigger)}
    if todo:
        metadata["status"] = items.OPEN
    node = Node(
        address=address, title=_short(head, 200 if todo else 80),
        description=_short(title or _first_line(text), 200), content=text.strip(),
        labels=tags or set(), pinned=pinned, metadata=metadata,
    )
    save(root, node, format_commit("todo" if todo else "note", node.title, trigger))
    return node


def _refuse_repeat(root: Path, text: str, todo: bool, skip: set[str]) -> None:
    nodes = iter_nodes(root)
    same = items.similar(nodes, text, todo=todo, skip=skip)
    if same is not None:
        raise RepeatError(same, _ref(nodes, same.address))


def _named(nodes: list[Node], raws: list[str]) -> set[str]:
    found: set[str] = set()
    for raw in raws:
        try:
            value = links.read(nodes, raw)
        except HiveError:
            continue
        if value.kind == links.ITEM:
            found.add(value.target)
    return found


def corroborate(root: Path, text: str, sources: list[str], todo: bool, trigger: str) -> Result:
    nodes = iter_nodes(root)
    same = items.similar(nodes, text, todo=todo)
    if same is None:
        raise HiveError("nothing says this yet: write it without --corroborate")
    if not sources:
        raise HiveError("corroborate with what? Give --source")
    result = Result(node=same)
    with batch(root, same.title, trigger, kind="corroborate"):
        attach_sources(root, same, sources, trigger, result)
    result.node = load(root, same.address)
    result.lines.insert(0, f"Corroborated {same.title} {_ref(iter_nodes(root), same.address)}")
    return result


def add(
    root: Path, text: str = "", url: str = "", place: str = "", tags: list[str] | None = None, *,
    sources: list[str] | None = None, reasons: list[str] | None = None, replaces: list[str] | None = None,
    duration: str = "", title: str = "", name: str = "", new: bool = False, also: bool = False,
    default_place: str = "", trigger: str = "",
) -> Result:
    own, todo, pinned = split_tags(tags or [])
    sources, reasons = list(sources or []), list(reasons or [])
    if not text.strip() and not url:
        raise HiveError("nothing to add: give text or a URL")
    if url and not links.is_url(url):
        raise HiveError(f"not a URL: {url!r}")
    if also:
        return corroborate(root, text, ([url] if url else []) + sources, todo, trigger)
    nodes = iter_nodes(root)
    spot = where(nodes, place, default_place)
    if text.strip() and not new:
        _refuse_repeat(root, f"{title}\n{text}", todo, _named(nodes, sources + reasons + list(replaces or [])))
    result = Result()
    if spot.new:
        result.lines.append(f"New place {spot.path}/")
    head = title or _first_line(text) or url
    with batch(root, head, trigger, kind="add"):
        source = _ensure_source(root, url, spot.path, title if not text.strip() else "", trigger, result) if url else None
        if not text.strip() and not todo:
            assert source is not None
            if not any(line.startswith("Source ") for line in result.lines):
                result.lines.append(f"Already saved: {source.title} {_ref(iter_nodes(root), source.address)} "
                                    f"in {places.place_of(source.address)}/")
            if own or pinned:
                source.labels |= own
                source.pinned = source.pinned or pinned
                save(root, source)
            result.node = load(root, source.address)
            return result
        body = text.strip() or (f"Read {source.title}" if source else "")
        node = _write(root, spot.path, body, todo=todo, tags=own, pinned=pinned, title=title if text.strip() else "",
                      name=name, trigger=trigger)
        if source is not None:
            sources.insert(0, source.address)
        if sources:
            attach_sources(root, node, sources, trigger, result)
        if reasons:
            attach_reasons(root, node, reasons, trigger, result)
        node = load(root, node.address) or node
        if duration:
            _set_for(node, duration)
            save(root, node)
        if replaces:
            _replace(root, node, replaces, result)
        result.node = load(root, node.address)
    nodes = iter_nodes(root)
    shown = items.kind(result.node).replace("-", " ").capitalize()
    result.lines.append(f"{shown} \"{result.node.title}\" {_ref(nodes, result.node.address)} in {spot.path}/"
                        + result.tail())
    return result


def _replace(root: Path, node: Node, refs: list[str], result: Result) -> None:
    nodes = iter_nodes(root)
    gone = replacements(nodes)
    if items.is_todo(node) and not items.is_decision(node):
        raise HiveError("a to-do is edited or closed, never replaced")
    others = [n for n in nodes if n.address != node.address]
    for ref in refs:
        old = links.find_item(others, ref)
        if old.address in gone:
            raise HiveError(f"{old.title} was already replaced by {gone[old.address]}")
        if items.is_todo(old) and not items.is_decision(old):
            raise HiveError(f"{old.title} is a to-do: a to-do is edited or closed, never replaced")
        if not items.same_kind(node, old):
            listed = ", ".join(items.reasons(old) or items.source_links(old) or items.said_sources(old)) or "none"
            raise HiveError(f"{old.title} is a {items.kind(old)}, this is a {items.kind(node)}: give its links "
                            f"again (it had: {listed})")
        old.metadata["superseded_by"] = node.address
        save(root, old)
        result.replaced.append(f"{old.title} {_ref(nodes, old.address)}")


def closable(nodes: list[Node], ref: str) -> Node:
    current = items.current(nodes)
    pool = [n for n in current if items.is_open(n) or (items.is_source(n) and not items.is_done(n))]
    found = [n for n in links.match_items(nodes, ref) if n in pool]
    if len(found) == 1:
        return found[0]
    if found:
        raise HiveError(f"{ref!r} matches {len(found)} open items: " + "; ".join(n.title for n in found[:5]))
    node = links.find_item(nodes, ref)
    raise HiveError(f"{node.title} is {'already done' if items.is_done(node) else 'not a to-do or a source to read'}")


def done(
    root: Path, ref: str, outcome: str = "", *, reasons: list[str] | None = None,
    replaces: list[str] | None = None, dead_end: bool = False, trigger: str = "",
) -> Result:
    nodes = iter_nodes(root)
    node = closable(nodes, ref)
    if dead_end and not outcome.strip():
        raise HiveError("a dead end needs its reason, so nobody tries it again")
    result = Result()
    with batch(root, node.title, trigger, outcome, kind="dead-end" if dead_end else "done"):
        node.metadata.update({"status": items.DONE, "done": now(), "done_by": who(trigger)})
        if dead_end:
            node.labels.add(items.DEAD_END)
        elif reasons:
            node.labels.add(items.DECIDED_STATE)
        if outcome.strip():
            node.metadata["result"] = outcome.strip()
            node.content = node.content.rstrip() + "\n\n**Result.** " + outcome.strip()
        save(root, node)
        if reasons:
            attach_reasons(root, node, reasons, trigger, result)
        node = load(root, node.address) or node
        if replaces:
            _replace(root, node, replaces, result)
        pages = [t for t in items.source_links(node) if (page := load(root, t)) and items.is_source(page)]
        if pages and outcome.strip() and not dead_end and items.is_todo(node) and not reasons:
            found = add(root, outcome.strip(), place=places.place_of(node.address), sources=pages, new=True,
                        trigger=trigger).node
            result.lines.append(f"Finding \"{_short(found.title, 80)}\" {_ref(iter_nodes(root), found.address)}"
                                f" from {', '.join(_display(root, links.Value(p, links.ITEM, p)) for p in pages)}")
        result.node = load(root, node.address)
    word = "Ruled out" if dead_end else "Decided" if items.is_decision(result.node) else "Done"
    result.lines.insert(0, f"{word} \"{result.node.title}\" {_ref(iter_nodes(root), node.address)}"
                        + (f" → {_short(outcome, 80)}" if outcome.strip() else "") + result.tail())
    return result


def edit(
    root: Path, ref: str, text: str = "", *, sources: list[str] | None = None, append: str = "",
    title: str = "", description: str = "", trigger: str = "",
) -> Result:
    nodes = iter_nodes(root)
    if places.is_place_word(ref):
        spot = places.resolve(nodes, ref, create=True, shortcut=False)
        if not text.strip():
            raise HiveError("say where things stand: the text is empty")
        with batch(root, f"where things stand in {spot.path}/", trigger, kind="edit"):
            page = places.write_page(root, spot.path, text, trigger)
        lines = ([f"New place {spot.path}/"] if spot.new else []) + [f"Where things stand in {spot.path}/"]
        return Result(node=page, lines=lines)
    node = links.find_item(nodes, ref)
    if not (text.strip() or sources or append.strip() or title or description):
        raise HiveError("edit what? Give the new text, --append, --title, --description or --source")
    result = Result()
    with batch(root, node.title, trigger, kind="edit"):
        if text.strip():
            derived = node.title == _short(_first_line(node.content), 200 if items.is_todo(node) else 80)
            node.content = text.strip()
            if not title and derived:
                node.title = _short(_first_line(text), 200 if items.is_todo(node) else 80)
        if append.strip():
            node.content = node.content.rstrip() + "\n\n" + append.strip()
        if title:
            node.title = _short(title, 200)
        if description or text.strip():
            node.description = _short(description or _first_line(node.content), 200)
            node.described = True
        save(root, node)
        if sources:
            attach_sources(root, node, sources, trigger, result)
        result.node = load(root, node.address)
    result.lines.insert(0, f"Edited \"{result.node.title}\" {_ref(iter_nodes(root), node.address)}" + result.tail())
    return result


def link(root: Path, ref: str, rel: str, targets: list[str], remove: bool = False, trigger: str = "") -> Result:
    if rel not in ("source", "reason"):
        raise HiveError(f"link {rel}? A link is a source or a reason: hive link ITEM source|reason ITEM")
    nodes = iter_nodes(root)
    node = links.find_item(nodes, ref)
    result = Result()
    with batch(root, f"{rel} of {node.title}", trigger, kind="link"):
        if remove:
            _unlink(root, node, rel, targets, result)
        elif rel == "source":
            attach_sources(root, node, targets, trigger, result)
        else:
            attach_reasons(root, node, targets, trigger, result)
        result.node = load(root, node.address)
    if not remove:
        result.lines.insert(0, f"Linked {_quoted(node)} {_ref(iter_nodes(root), node.address)}" + result.tail())
    return result


def _unlink(root: Path, node: Node, rel: str, targets: list[str], result: Result) -> None:
    nodes = iter_nodes(root)
    wanted = DEPENDS_ON if rel == "reason" else SOURCE
    for raw in targets:
        value = links.read(nodes, raw)
        before = len(node.links)
        node.links = [link for link in node.links if not (link.rel == wanted and link.to == value.target)]
        if rel == "source" and len(node.links) == before:
            kept = [s for s in items.said_sources(node) if s != value.target]
            if len(kept) == len(items.said_sources(node)):
                raise HiveError(f"{node.title} has no {rel} {raw}")
            node.metadata.pop("evidence", None)
            node.metadata.pop("corroborated", None)
            _add_said(node, kept, "")
        elif len(node.links) == before:
            raise HiveError(f"{node.title} has no {rel} {raw}")
        result.lines.append(f"removed {rel}: {value.shown()}")
    save(root, node)


def _picked(nodes: list[Node], ref: str) -> list[Node]:
    if ref.startswith("@"):
        tag = places.slug(ref[1:])
        found = [n for n in items.current(nodes) if tag in n.labels]
        if not found:
            raise HiveError(f"nothing carries @{tag}")
        return found
    return [links.find_item(nodes, ref)]


def move(root: Path, ref: str, to: str, trigger: str = "") -> Result:
    if not places.is_place_word(to):
        raise HiveError(f"move it where? A place ends with /: hive move {ref} {to}/")
    nodes = iter_nodes(root)
    if places.is_place_word(ref):
        return _move_place(root, places.resolve(nodes, ref).path, to, trigger)
    spot = places.resolve(nodes, to, create=True)
    result = Result(lines=[f"New place {spot.path}/"] if spot.new else [])
    picked = _picked(nodes, ref)
    with batch(root, f"{f'{len(picked)} items' if len(picked) > 1 else picked[0].title} to {spot.path}/", trigger,
               kind="move"):
        for node in picked:
            if node.kind == "place":
                raise HiveError("move a place by its path: hive move trip/kyoto/ trip/kansai/")
            target = places.free_address(root, spot.path, node.address.rsplit("/", 1)[-1])
            if places.place_of(node.address) != spot.path:
                places.relocate(root, node, target)
            result.moved.append(node)
            result.lines.append(f"Moved \"{node.title}\" to {spot.path}/")
    result.node = result.moved[0] if len(result.moved) == 1 else None
    return result


def _move_place(root: Path, source: str, to: str, trigger: str) -> Result:
    nodes = iter_nodes(root)
    existing = places.all_places(nodes)
    try:
        target = places.resolve(nodes, to).path
    except HiveError:
        target = places.resolve(nodes, to, create=True).path
    if target == source or places.under(target, source):
        raise HiveError(f"{source}/ cannot move into itself")
    merging = target in existing
    result = Result(lines=[f"{'Merged' if merging else 'Moved'} {source}/ into {target}/"])
    with batch(root, f"{source}/ to {target}/", trigger, kind="move"):
        kept_page = places.page(root, target) if merging else None
        for node in [n for n in nodes if places.under(n.address, source)]:
            current = load(root, node.address)
            if current is None:
                continue
            rest = node.address[len(source) + 1:]
            if current.kind == "place" and rest == places.PAGE and kept_page is not None:
                if current.content.strip():
                    _write(root, target, f"Where things stood in {source}/\n\n{current.content.strip()}",
                           trigger=trigger)
                node_path(root, current.address).unlink()
                continue
            destination = f"{target}/{rest}"
            if load(root, destination) is not None:
                destination = places.free_address(root, places.place_of(destination), rest.rsplit("/", 1)[-1])
            places.relocate(root, current, destination)
        places.prune_folders(root, root / source)
    return result


def tag(root: Path, ref: str, add_tags: list[str] | None = None, remove: list[str] | None = None,
        trigger: str = "") -> Result:
    added, _, pin = split_tags(add_tags or [])
    taken, _, unpin = split_tags(remove or [])
    if not (added or taken or pin or unpin):
        raise HiveError("which tags? hive tag ITEM @tag… [--remove @tag…]")
    nodes = iter_nodes(root)
    picked = _picked(nodes, ref)
    result = Result()
    with batch(root, f"{len(picked)} items" if len(picked) > 1 else picked[0].title, trigger, kind="tag"):
        for node in picked:
            node.labels = (node.labels | added) - taken
            node.pinned = (node.pinned or pin) and not unpin
            save(root, node)
            result.moved.append(node)
    shown = " ".join([*(f"+@{t}" for t in sorted(added)), *(f"-@{t}" for t in sorted(taken)),
                      *(["+@pinned"] if pin else []), *(["-@pinned"] if unpin else [])])
    result.lines.append(f"Tagged {len(picked)} item{'s' * (len(picked) != 1)}: {shown}")
    result.node = picked[0] if len(picked) == 1 else None
    return result


def drop(root: Path, ref: str, force: bool = False, trigger: str = "") -> Result:
    nodes = iter_nodes(root)
    if places.is_place_word(ref):
        place = places.resolve(nodes, ref).path
        inside = [n for n in nodes if places.under(n.address, place) and n.kind != "place"]
        if inside and not force:
            raise ForceError(f"{place}/ holds {len(inside)} item(s)", "move them first, or --force to drop them too")
        picked = [n for n in nodes if places.under(n.address, place)]
        label = f"{place}/"
    else:
        picked = _picked(nodes, ref)
        label = picked[0].title if len(picked) == 1 else ref
    gone = {n.address for n in picked}
    inbound = [n for n in nodes if n.address not in gone and any(link.to in gone for link in n.links)]
    if inbound and not force:
        listed = ", ".join(n.title for n in inbound[:5])
        raise ForceError(f"{len(inbound)} item(s) link to it ({listed})", "--force to cut those links")
    with batch(root, label, trigger, kind="drop"):
        for other in inbound:
            other.links = [link for link in other.links if link.to not in gone]
            save(root, other)
        for node in picked:
            path = node_path(root, node.address)
            path.unlink()
            places.prune_folders(root, path.parent)
    return Result(lines=[f"Dropped {label}"])


def reviewed(root: Path, ref: str, why: str, trigger: str = "") -> Result:
    if not why.strip():
        raise HiveError('say why it still holds: hive review ITEM "why"')
    nodes = iter_nodes(root)
    node = links.find_item(nodes, ref)
    changed = [dep for dep in deps.check(root, node) if dep.state not in (deps.FRESH, deps.MISSING)]
    person = okf.is_human(who(trigger))
    unverified = person and items.unreviewed(node)
    if not changed and not items.stale(node) and not unverified:
        raise HiveError(f'nothing to review on "{node.title}"')
    if changed:
        deps.confirm(root, node.address, trigger=trigger, evidence=why)
    if unverified and not changed:  # confirming records the review as a verification already
        with batch(root, node.title, trigger, evidence=why, kind="review"):
            fresh = load(root, node.address) or node
            fresh.metadata["verified"] = [*fresh.metadata.get("verified", []), {"by": who(trigger), "at": now()}]
            save(root, fresh)
    if items.stale(node):
        with batch(root, node.title, trigger, evidence=why, kind="review"):
            fresh = load(root, node.address) or node
            _set_for(fresh, str(fresh.metadata.get("x-hive-for") or "ever"))
            save(root, fresh)
    return Result(node=load(root, node.address), lines=[f"Reviewed {_quoted(node)}: {why.strip()}"])
