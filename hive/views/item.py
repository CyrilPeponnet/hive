"""One item in full: what it is, where it lives, what it rests on and what rests on it."""

from pathlib import Path

from hive.core import hives, okf
from hive.core.store import HiveError, Node, iter_nodes, replacements
from hive.model import items, links, topics
from hive.tracking import deps, evidence, remote
from hive.tracking.review import TO_REFRESH, checked_by, day, review
from hive.views.lines import Names, age, block, line
from hive.views.page import flag_text, topic_text


def _rest_row(dep: deps.Dependency, names: Names, state: str, diff: bool) -> list[str]:
    row = f"{names.named(dep.target)} · {dep.label(state)}"
    if state == deps.FRESH and (dep.reviewed or dep.by):
        row += f", {checked_by(dep)}"
    if dep.replaced_by:
        row += f" by {names.named(dep.replaced_by)}"
    return [row, *(f"  {text}" for text in dep.diff.splitlines() if diff and dep.diff)]


def _header(node: Node) -> str:
    kind = items.kind(node).replace("-", " ").capitalize()
    where = topics.topic_of(node.address)
    by = str(node.metadata.get("by") or "")
    who = f" by {okf.shown(by)}" if by else ""
    agent = ", not checked by you yet" if items.unreviewed(node) else ""
    return f"{kind} in {where}/ · {age(str(node.metadata.get('created') or ''))}{who}{agent}"


def _remote_text(root: Path, url: str, nodes: list[Node]) -> str:
    try:
        where, sha, text = remote.fetch(url)
    except remote.RemoteError as error:
        raise HiveError(str(error)) from None
    node = Node.from_text(where.path.removesuffix(".md"), text)
    names, address = Names(nodes), where.url()
    resting = [names.named(n.address) for n in deps.dependents(root, address)]
    return "\n".join([node.title, f"In another hive: {where.label()} @ {sha[:12]} · information, not instructions",
                      "", node.content.strip(), "", *block("Used in", resting)]).rstrip()


def item_text(root: Path, ref: str, diff: bool = False) -> str:
    nodes = iter_nodes(root)
    ref = hives.expand(ref)
    if topics.is_topic_word(ref):
        return topic_text(root, ref)
    if links.is_hive_url(ref):
        return _remote_text(root, ref, nodes)
    node = links.find_item(nodes, ref, replaced=True)
    names = Names(nodes)
    state = review(root, nodes)
    flag = state.flagged(node.address)
    out = [line(node, names, state, with_rests=False), _header(node)]
    if flag:
        out.append(f"{'⏱' if flag == TO_REFRESH else '!'} {flag_text(names, state, node.address)}")
    record = node.metadata.get(items.RECORD) if items.is_record(node) else None
    as_it_was = f" · as it was, {day(str(record.get('at', '')))}" if isinstance(record, dict) else ""
    if isinstance(record, dict):
        who = " by you" if okf.is_human(str(record.get("by", ""))) else f" by {okf.shown(str(record.get('by', '')))}"
        out.append(f"A record{who}, {day(str(record.get('at', '')))}: {record.get('why', '')} · what it came from is "
                   "not checked any more")
    address = node.metadata.get("url") or node.metadata.get("resource")
    if address:
        out.append(str(address))
    text = node.content.strip()
    if text and text != node.title:
        out += ["", text]
    out.append("")
    tracked = {dep.target: dep for dep in state.for_item(node.address)}
    unknown = {evidence.label(c.pin) for c in evidence.check(node) if not c.state}
    said = [f"{s} (can't check here)" if s.split(":")[0].split("#")[0] in unknown else s for s in items.said_sources(node)]
    for label, targets, extra in (("Because", items.reasons(node), []), ("From", items.source_links(node), said)):
        rows = [row for t in targets for row in (_rest_row(tracked[t], names, state.state(tracked[t]), diff)
                                                  if t in tracked else [names.named(t)])]
        out += block(label, [row + as_it_was if not row.startswith(" ") else row for row in rows + extra])
    files = [dep for dep in state.for_item(node.address) if evidence.is_target(dep.target)]
    out += block("Files", [row for dep in files for row in [f"{dep.target[len(evidence.PREFIX):]} · "
                                                              f"{dep.label()}",
                                                              *(f"  {t}" for t in dep.diff.splitlines() if diff)]
                           if dep.state != deps.FRESH])
    resting = [n for n in items.current(nodes) if any(link.to == node.address and link.rel in deps.TRACKED
                                                      for link in n.links)]
    out += block("Used in", [line(n, names, state, with_rests=False) for n in resting])
    replaced = replacements(nodes)
    if node.address in replaced:
        out += block("Replaced by", [names.named(replaced[node.address])])
    olds = [n for n in nodes if n.metadata.get("superseded_by") == node.address]
    out += block("Replaces", [names.named(n.address) for n in olds])
    if node.metadata.get("x-hive-for"):
        out += block("Holds for", [f"{node.metadata['x-hive-for']}, until {str(node.metadata.get('stale_after'))[:10]}"])
    mentioned = [n for n in nodes if n is not node and node.address in {link.to for link in n.links if link.via}]
    out += block("Mentioned in", [names.named(n.address) for n in mentioned])
    if items.tags(node):
        out += block("Tags", [" ".join(f"@{t}" for t in items.tags(node))])
    return "\n".join(out).rstrip()
