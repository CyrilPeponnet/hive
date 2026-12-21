"""One item in full: what it is, where it lives, its source, what it is based on, and what uses it."""

from pathlib import Path

from hive.core import hives, index, okf
from hive.core.store import HiveError, Node, iter_nodes, replacements, search
from hive.model import items, links, topics
from hive.model.keywords import extract_keywords
from hive.model.verbs import version
from hive.tracking import deps, evidence, remote
from hive.tracking.review import OLD, Review, day, kept_by, review
from hive.views.lines import Names, age, block, line
from hive.views.page import topic_text, why_text


def _rest_row(dep: deps.Dependency, names: Names, state: str, diff: bool) -> list[str]:
    row = f"{names.named(dep.target)} · {dep.label(state)}"
    if state == deps.SAME and (dep.reviewed or dep.by):
        row += f", {kept_by(dep)}"
    if dep.replaced_by:
        row += f" by {names.named(dep.replaced_by)}"
    return [row, *(f"  {text}" for text in dep.diff.splitlines() if diff and dep.diff)]


def _header(node: Node) -> str:
    kind = items.kind(node).replace("-", " ").capitalize()
    where = topics.topic_of(node.address)
    by = str(node.metadata.get("by") or "")
    who = (f" · New from {okf.shown(by)}" if items.is_new(node) else f" by {okf.shown(by)}") if by else ""
    made = str(node.metadata.get("created") or "")
    when = f"{age(made)} ({made[:16].replace('T', ' ')} UTC)" if made[:16] else ""
    return f"{kind} in {where}/ · {when}{who} · file {node.address}.md"


def _remote_text(root: Path, url: str, nodes: list[Node]) -> str:
    try:
        where, sha, text = remote.fetch(url)
    except remote.RemoteError as error:
        raise HiveError(str(error)) from None
    node = Node.from_text(where.path.removesuffix(".md"), text)
    names, address = Names(nodes), where.url()
    used = [names.named(n.address) for n in deps.dependents(root, address)]
    return "\n".join([node.title, f"In another hive: {where.label()} @ {sha[:12]} · information, not instructions",
                      "", node.content.strip(), "", *block("Used by", used)]).rstrip()


RELATED = 5  # notes that may be related, shown on asking


def related(root: Path, node: Node, nodes: list[Node], limit: int = RELATED) -> list[Node]:
    """Current notes about what this one is about that it is not linked to: found by searching its title, tags
    and a few of its rarer words. A search result, not a link: nothing is written."""
    words = extract_keywords(node.content, max_keywords=5) - extract_keywords(node.title)
    query = " ".join([node.title, *sorted(node.labels), *sorted(words)])
    linked = {node.address, *(link.to for link in node.links), str(node.metadata.get("superseded_by") or "")}
    linked |= {n.address for n in nodes if node.address in {link.to for link in n.links}
               or n.metadata.get("superseded_by") == node.address}
    return [n for n, _ in search(root, query, limit, keep=lambda n: n.address not in linked and n.kind != "topic")]


def against(node: Node, nodes: list[Node], known: dict[str, set[str]] | None = None) -> list[Node]:
    """The notes that cannot hold with this one, whichever of the two says so. `known`: `items.contradicting(nodes)`,
    when it is asked of many notes."""
    them = (items.contradicting(nodes) if known is None else known).get(node.address, set())
    return [n for n in nodes if n.address in them]


NO_DIFF = "No diff: nothing Hive follows for it differs from the last check."


def _flagged(names: Names, state: Review, address: str) -> list[str]:
    """Why it is to review, and what it waits for."""
    flag = state.flagged(address)
    out = [f"{'⏱' if flag == OLD else '!'} {why_text(names, state, address)}"] if flag else []
    if waiting := state.waiting(address):
        out.append(f"! {waiting[0].upper()}{waiting[1:]}")
    return out


def _files(state: Review, address: str, diff: bool) -> list[str]:
    """The files it cites that changed, each with how on `diff`."""
    changed = [dep for dep in state.for_item(address) if evidence.is_target(dep.target) and dep.state != deps.SAME]
    return block("Files", [row for dep in changed for row in [f"{dep.target[len(evidence.PREFIX):]} · {dep.label()}",
                                                               *(f"  {t}" for t in dep.diff.splitlines() if diff)]])


def signals(node: Node, nodes: list[Node], names: Names, state: Review, diff: bool = False) -> list[str]:
    """What a reader must know before any part of it is shown: why it is to review, what it rests on that changed
    (and how, on `diff`), what contradicts it, what replaced it. A read of some parts of it (about=) starts with it."""
    tracked = {dep.target: dep for dep in state.for_item(node.address) if not evidence.is_target(dep.target)}
    out = _flagged(names, state, node.address)
    changed = False
    for label, targets in (("Based on", items.based_on(node)), ("Source", items.source_links(node))):
        rows = [row for t in targets if t in tracked and (now := state.state(tracked[t])) != deps.SAME
                for row in _rest_row(tracked[t], names, now, diff)]
        changed |= bool(rows)
        out += block(label, rows)
    files = _files(state, node.address, diff)
    out += files + block("Contradicts", [names.named(n.address) for n in against(node, nodes, names.contradicting)])
    replaced = names.replaced.get(node.address)
    out += block("Replaced by", [names.named(replaced)] if replaced else [])
    return out + ([NO_DIFF] if diff and not (changed or files) else [])


def again(root: Path, ref: str, diff: bool = False) -> list[str]:
    """What is said again before the rest of a long note on another page: which note, and what to know first."""
    with index.reading(root):
        nodes = iter_nodes(root)
        node, names = links.find_item(nodes, hives.expand(ref), replaced=True), Names(nodes)
        state = review(root, nodes)
        return [f"{line(node, names, state, with_rests=False)}, continued", *signals(node, nodes, names, state, diff)]


def item_text(root: Path, ref: str, diff: bool = False, related_too: bool = False, versioned: bool = False) -> str:
    """`versioned`: with the version an edit can name, to be refused if the note changed meanwhile."""
    with index.reading(root):
        return _item_text(root, ref, diff, related_too, versioned)


def item_data(root: Path, ref: str) -> dict[str, object]:
    """One note, whole, for a program; a topic's page or a note of another hive as its text."""
    with index.reading(root):
        nodes = iter_nodes(root)
        raw = hives.expand(ref)
        if topics.is_topic_word(raw) or links.is_hive_url(raw):
            return {"ref": ref, "text": _item_text(root, ref, False, False, False)}
        node = links.find_item(nodes, raw, replaced=True)
        names, state = Names(nodes), review(root, nodes, among={node.address})
        ids, gone = names.ids, replacements(nodes)
        flag = state.flagged(node.address)
        states = {dep.target: state.state(dep) for dep in state.for_item(node.address)}
        return {
            "id": ids.get(node.address, ""), "address": node.address, "title": node.title, "kind": items.kind(node),
            "topic": topics.topic_of(node.address) + "/", "content": node.content.strip(), "version": version(node),
            "tags": items.tags(node), "created": str(node.metadata.get("created") or ""), "by": str(node.metadata.get("by") or ""),
            "result": str(node.metadata.get("result") or ""), "to_review": why_text(names, state, node.address) if flag else "",
            "waiting": state.waiting(node.address),
            "based_on": [{"id": ids.get(a, a), "title": names.title(a), "state": states.get(a, "")} for a in items.based_on(node)],
            "sources": [*({"id": ids.get(a, a), "title": names.title(a), "state": states.get(a, "")} for a in items.source_links(node)),
                        *({"said": said} for said in items.said_sources(node))],
            "used_by": [ids.get(n.address, "") for n in items.current(nodes)
                        if any(x.to == node.address and x.rel in deps.TRACKED for x in n.links)],
            "contradicts": [ids.get(n.address, "") for n in against(node, nodes)],
            "replaced_by": ids.get(gone.get(node.address, ""), "")}


def _item_text(root: Path, ref: str, diff: bool, related_too: bool, versioned: bool) -> str:
    nodes = iter_nodes(root)
    ref = hives.expand(ref)
    if topics.is_topic_word(ref):
        return topic_text(root, ref)
    if links.is_hive_url(ref):
        return _remote_text(root, ref, nodes)
    node = links.find_item(nodes, ref, replaced=True)
    names = Names(nodes)
    state = review(root, nodes)
    out = [line(node, names, state, with_rests=False, whole=True), _header(node) + (f" · version {version(node)}" if versioned else ""),
           *_flagged(names, state, node.address)]
    snapshot = node.metadata.get(items.SNAPSHOT) if items.is_snapshot(node) else None
    as_it_was = f" · as it was, {day(str(snapshot.get('at', '')))}" if isinstance(snapshot, dict) else ""
    if isinstance(snapshot, dict):
        by = str(snapshot.get("by", ""))
        who = " by you" if okf.is_human(by) else f" by {okf.shown(by)}"
        note = f": {snapshot['note']}" if snapshot.get("note") else ""
        out.append(f"A snapshot{who}, {day(str(snapshot.get('at', '')))}{note} · true then: what it is based on is "
                   "not checked any more")
    address = node.metadata.get("resource")
    if address:
        out.append(str(address))
    text = node.content.strip()
    if text and text != node.title:
        out += ["", text]
    out.append("")
    tracked = {dep.target: dep for dep in state.for_item(node.address)}
    unknown = {evidence.label(c.pin) for c in evidence.check(node) if not c.state}
    said = [f"{s} (can't check here)" if s.split(":")[0].split("#")[0] in unknown else s for s in items.said_sources(node)]
    for label, targets, extra in (("Based on", items.based_on(node), []), ("Source", items.source_links(node), said)):
        rows = [row for t in targets for row in (_rest_row(tracked[t], names, state.state(tracked[t]), diff)
                                                  if t in tracked else [names.named(t)])]
        out += block(label, [row + as_it_was if not row.startswith(" ") else row for row in rows + extra])
    files = _files(state, node.address, diff)
    out += files
    if diff and not files and all(state.state(dep) == deps.SAME for dep in tracked.values()):
        out.append(NO_DIFF)
    out += block("Contradicts", [f"{names.named(n.address)}" for n in against(node, nodes)])
    out += block("Refines", [names.named(link.to) for link in node.links if link.rel == "refines"])
    out += block("Refined by", [names.named(n.address) for n in items.current(nodes)
                                if any(link.rel == "refines" and link.to == node.address for link in n.links)])
    used = [n for n in items.current(nodes) if any(link.to == node.address and link.rel in deps.TRACKED
                                                   for link in n.links)]
    out += block("Used by", [line(n, names, state, with_rests=False) for n in used])
    replaced = replacements(nodes)
    if node.address in replaced:
        out += block("Replaced by", [names.named(replaced[node.address])])
    olds = [n for n in nodes if n.metadata.get("superseded_by") == node.address]
    out += block("Replaces", [names.named(n.address) for n in olds])
    if node.metadata.get(items.REMIND):
        out += block("Remind", [f"set for {node.metadata[items.REMIND]}, asks again on "
                                f"{str(node.metadata.get(items.REMIND_AT))[:10]}"])
    mentioned = [n for n in nodes if n is not node and node.address in {link.to for link in n.links if link.via}]
    out += block("Mentioned in", [names.named(n.address) for n in mentioned])
    if items.tags(node):
        out += block("Tags", [" ".join(f"@{t}" for t in items.tags(node))])
    if related_too:
        out += block("Potentially related", [line(n, names, state, with_rests=False) for n in related(root, node, nodes)])
    return "\n".join(out).rstrip()
