"""The browser view: the same pages as the terminal, with links, and a History and a Map for each place."""

import html
import re
from pathlib import Path

from hive.core import git
from hive.core.store import HiveError, handles, iter_nodes
from hive.model import items, links, places
from hive.tracking.review import review
from hive.views import home, item, page
from hive.views.lines import WIDTH, age, short

_ID = re.compile(r"\[([0-9a-f]{4,8})\]")
_PLACE = re.compile(r"(?<![\w/.@-])([a-z0-9][a-z0-9._-]*(?:/[a-z0-9._-]+)*)/(?=[\s:)]|$)")
_MARK = {"!": "flag", "⏱": "stale", "✓": "done", "✗": "out", "○": "open", "↗": "read"}


def _linked(text: str, known: set[str], base: str) -> str:
    def place(found: re.Match[str]) -> str:
        path = found.group(1)
        full = path if path in known else f"{base}/{path}" if f"{base}/{path}" in known else ""
        return f'<a href="#/p/{full}">{path}/</a>' if full else found.group(0)

    escaped = _PLACE.sub(place, html.escape(text, quote=False))
    escaped = _ID.sub(r'<a class="id" href="#/i/\1">[\1]</a>', escaped)
    mark = escaped[:1]
    return f'<b class="{_MARK[mark]}">{mark}</b>{escaped[1:]}' if mark in _MARK and escaped[1:2] == " " else escaped


def to_html(text: str, known: set[str], base: str = "") -> str:
    rows: list[str] = []
    for n, raw in enumerate(text.splitlines()):
        label, rest = raw[:WIDTH].strip(), raw[WIDTH + 1:]
        if not raw.strip():
            rows.append('<div class="gap"></div>')
        elif n == 0 and not re.fullmatch(r"[A-Z][a-z]+(?: [a-z]+)?", raw.strip()):
            rows.append(f'<div class="head">{_linked(raw, known, base)}</div>')
        elif len(raw) > WIDTH and raw[WIDTH] == " " and (not label or label[0].isupper()) and rest.strip():
            rows.append(f'<div class="row"><span class="label">{html.escape(label)}</span>'
                        f"<span>{_linked(rest, known, base)}</span></div>")
        elif raw.startswith("  "):
            rows.append(f'<div class="row"><span class="label"></span><span>{_linked(raw.strip(), known, base)}</span></div>')
        elif re.fullmatch(r"[A-Z][a-z]+(?: [a-z]+)?", raw.strip()):
            rows.append(f"<h2>{html.escape(raw.strip())}</h2>")
        else:
            rows.append(f"<div>{_linked(raw, known, base)}</div>")
    return "\n".join(rows)


def view(root: Path, at: str) -> dict[str, str]:
    nodes = iter_nodes(root)
    known = set(places.all_places(nodes))
    kind, _, what = at.strip("/").partition("/")
    if kind == "p" and what:
        place = places.resolve(nodes, what).path
        return {"title": f"{place}/", "place": place, "html": to_html(page.build(root, place, nodes=nodes).text(),
                                                                       known, place)}
    if kind == "i" and what:
        node = links.find_item(nodes, what)
        base = places.place_of(node.address)
        return {"title": node.title, "place": base, "html": to_html(item.item_text(root, node.address), known, base)}
    return {"title": "Home", "place": "", "html": to_html(home.home(root), known)}


def history(root: Path, place: str, limit: int = 50) -> list[dict[str, str]]:
    return [{"when": age(stamp), "what": subject, "by": by}
            for stamp, subject, by in git.recent(root / place if place else root, limit)]


def graph(root: Path, place: str) -> dict[str, list[dict[str, object]]]:
    """Each place a hub its items hang from (the tree the layout follows), and reasons and sources across."""
    nodes = iter_nodes(root)
    ids, state = handles(nodes), review(root, nodes)
    shown = [n for n in items.current(nodes) if n.kind != "place" and (not place or places.under(n.address, place))]
    inside = {n.address for n in shown}
    hubs = [p for p in places.all_places(nodes) if not place or p == place or places.under(p, place)]

    def hub(path: str) -> str:
        return f"place:{path}" if path in hubs else ""

    elements: list[dict[str, object]] = [
        {"data": {"id": f"place:{p}", "label": f"{p.rsplit('/', 1)[-1]}/", "kind": "place", "path": p,
                  "top": p.split("/")[0], "flag": state.flagged(places.page_address(p))}} for p in hubs]
    elements += [
        {"data": {"id": n.address, "label": short(n.title, 32), "title": n.title, "kind": items.kind(n),
                  "ref": ids.get(n.address, ""), "place": places.place_of(n.address),
                  "top": n.address.split("/")[0], "flag": state.flagged(n.address),
                  "state": "dead" if items.is_dead_end(n) else "done" if items.is_done(n) else
                           "unread" if items.unread(n, nodes) else "", "pinned": n.pinned}} for n in shown]
    elements += [{"data": {"id": f"{p}>up", "source": f"place:{p}", "target": hub(places.place_of(p)), "rel": "tree"}}
                 for p in hubs if hub(places.place_of(p))]
    elements += [{"data": {"id": f"{n.address}>up", "source": n.address, "target": hub(places.place_of(n.address)),
                           "rel": "tree"}} for n in shown if hub(places.place_of(n.address))]
    changed = {(dep.dependent, dep.target) for dep in state.attention()}
    for node in shown:
        for rel, targets in (("reason", items.reasons(node)), ("source", items.source_links(node))):
            elements += [{"data": {"id": f"{node.address}>{t}", "source": node.address, "target": t, "rel": rel,
                                   "changed": (node.address, t) in changed}} for t in targets if t in inside]
    return {"elements": elements}


def render(root: Path, head: str = "") -> str:
    try:
        name = root.resolve().name
    except OSError as error:
        raise HiveError(str(error)) from None
    return SHELL.replace("{{name}}", html.escape(name)).replace("{{head}}", html.escape(head))


SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{name}} · hive</title>
<style>
:root { --bg:#fbfaf7; --fg:#22211f; --dim:#8a867e; --line:#e7e3da; --accent:#a3551b; --flag:#c0392b;
        --stale:#b7791f; --done:#2f855a; --open:#2b6cb0; --read:#6b46c1; }
@media (prefers-color-scheme: dark) { :root { --bg:#161513; --fg:#e8e4dc; --dim:#8f8a80; --line:#2c2a26;
        --accent:#e3964f; --flag:#ff6b5e; --stale:#e0b04f; --done:#5cc58a; --open:#6aa9ff; --read:#b794f4; } }
* { box-sizing:border-box } body { margin:0; background:var(--bg); color:var(--fg);
  font:15px/1.55 ui-sans-serif, -apple-system, "Segoe UI", sans-serif }
header { display:flex; gap:16px; align-items:baseline; padding:14px 20px; border-bottom:1px solid var(--line);
  position:sticky; top:0; background:var(--bg) } header a.home { font-weight:600; color:var(--fg) }
nav a { margin-right:12px; color:var(--dim) } nav a.on { color:var(--accent); font-weight:600 }
main { max-width:1180px; margin:0 auto; padding:18px 20px 60px } a { color:var(--accent); text-decoration:none }
a:hover { text-decoration:underline } a.id { color:var(--dim); font-size:.86em }
.head { font-size:1.15em; font-weight:600; margin:4px 0 12px } h2 { font-size:.8em; text-transform:uppercase;
  letter-spacing:.06em; color:var(--dim); margin:18px 0 4px } .gap { height:10px }
.row { display:grid; grid-template-columns:110px 1fr; gap:12px; padding:3px 0; border-top:1px solid transparent }
.row .label { color:var(--dim); font-size:.86em; padding-top:2px }
.flag { color:var(--flag) } .stale { color:var(--stale) } .done { color:var(--done) } .out { color:var(--dim) }
.open { color:var(--open) } .read { color:var(--read) } b { font-weight:600; margin-right:2px }
#map { height:78vh; border:1px solid var(--line); border-radius:8px }
.legend { display:flex; flex-wrap:wrap; gap:14px; margin-top:8px; color:var(--dim); font-size:.85em }
.legend span[class]::before { content:""; display:inline-block; width:9px; height:9px; margin-right:5px;
  vertical-align:-1px; background:currentColor }
.legend .k-decision::before { transform:rotate(45deg) scale(.85) } .legend .k-todo::before { background:none;
  border:2.5px solid currentColor; border-radius:50%; width:5px; height:5px } .legend .k-source::before { border-radius:50% }
.legend .k-flag::before { background:none; border:2.5px solid currentColor; border-radius:50%; width:6px; height:6px }
.k-decision { color:var(--accent) } .k-todo { color:var(--open) } .k-finding { color:var(--dim) }
.k-source { color:var(--read) } .k-flag { color:var(--flag) } .when { color:var(--dim); width:110px;
  display:inline-block } .by { color:var(--dim) } .err { color:var(--flag) }
@media (max-width:640px) { .row { grid-template-columns:1fr; gap:0 } .row .label:empty { display:none } }
</style></head>
<body data-head="{{head}}">
<header><a class="home" href="#/">{{name}}</a><nav id="tabs"></nav><span id="live" class="by"></span></header>
<main id="main">Loading…</main>
<script src="/static/cytoscape.min.js"></script><script src="/static/layout-base.js"></script>
<script src="/static/cose-base.js"></script><script src="/static/cytoscape-fcose.js"></script>
<script src="/static/cytoscape-layers.min.js"></script><script src="/static/cytoscape-bubblesets.min.js"></script>
<script>
const main = document.getElementById("main"), tabs = document.getElementById("tabs");
let current = "", shown = "page", place = "";
async function get(url) { const r = await fetch(url, {credentials: "same-origin"});
  const data = await r.json(); if (!r.ok) throw new Error(data.error || r.statusText); return data; }
function text(tag, cls, value) { const e = document.createElement(tag); if (cls) e.className = cls;
  e.textContent = value; return e; }
function setTabs() { tabs.replaceChildren();
  for (const [key, label] of [["page", "Page"], ["history", "History"], ["map", "Map"]]) {
    const a = text("a", key === shown ? "on" : "", label);
    a.href = "#/" + current + (key === "page" ? "" : "!" + key); tabs.appendChild(a); } }
async function draw() {
  const [at, tab] = (location.hash.replace(/^#\\/?/, "") || "").split("!");
  current = at; shown = ["history", "map"].includes(tab) ? tab : "page";
  try {
    const page = await get("/api/view?at=" + encodeURIComponent(at));
    place = page.place; document.title = page.title + " · hive"; setTabs();
    if (shown === "history") {
      const rows = await get("/api/history?place=" + encodeURIComponent(place)); main.replaceChildren();
      main.appendChild(text("div", "head", (place ? place + "/" : "Everything") + " · history"));
      for (const r of rows) { const d = document.createElement("div"); d.className = "row";
        d.append(text("span", "when", r.when), text("span", "", r.what + (r.by ? " · " + r.by : "")));
        main.appendChild(d); }
    } else if (shown === "map") {
      const data = await get("/api/graph?place=" + encodeURIComponent(place));
      const box = Object.assign(document.createElement("div"), {id: "map"});
      const legend = text("div", "legend", "");
      for (const [cls, label] of [["k-decision", "decision"], ["k-finding", "finding or note"], ["k-todo", "to-do"],
                                  ["k-source", "source"], ["k-flag", "may be affected"]])
        legend.append(text("span", cls, label));
      legend.append(text("span", "", "areas: places · → reason · ⇢ source · point at an item to see its links"));
      main.replaceChildren(text("div", "head", (place ? place + "/" : "Everything") + " · map"), box, legend);
      drawMap(data, box);
    } else { main.innerHTML = page.html; }
  } catch (error) { main.replaceChildren(text("p", "err", String(error.message || error))); }
}
// The map: each place a hub its items hang from, inside a coloured area (a bubble set) that bends
// around everything else; reasons and sources faint until an item is pointed at
const TOPIC = ["#2563eb", "#d97706", "#0d9488", "#65a30d", "#7c3aed", "#0891b2", "#ca8a04", "#4f46e5", "#059669",
               "#ea580c", "#0284c7", "#57534e"];
if (window.CytoscapeBubbleSets && typeof cytoscape("core", "bubbleSets") !== "function")
  cytoscape.use(CytoscapeBubbleSets.default || CytoscapeBubbleSets);
const tint = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, "0");
function seeded(run) {
  const real = Math.random; let seed = 20261204;
  Math.random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  try { return run(); } finally { Math.random = real; }
}
function drawMap(data, box) {
  const css = getComputedStyle(document.documentElement), c = (n) => css.getPropertyValue(n).trim();
  const tops = [...new Set(data.elements.filter((e) => e.data.top).map((e) => e.data.top))].sort();
  for (const e of data.elements) if (e.data.top) e.data.colour = TOPIC[tops.indexOf(e.data.top) % TOPIC.length];
  const ring = (colour) => ({"outline-width": 3, "outline-color": colour, "outline-offset": 2, "outline-opacity": 1});
  const map = cytoscape({ container: box, elements: data.elements, minZoom: 0.1, maxZoom: 3, boxSelectionEnabled: false,
    style: [
      {selector: "node", style: {width: 14, height: 14, label: "data(label)", "font-size": 10.5, color: c("--fg"),
        "text-valign": "bottom", "text-margin-y": 3, "text-background-color": c("--bg"), "text-background-opacity": 0.85,
        "text-background-padding": 1, "min-zoomed-font-size": 6, "border-width": 0, "background-color": c("--dim"),
        "overlay-opacity": 0}},
      {selector: "node[kind = 'finding'], node[kind = 'note']", style: {shape: "rectangle"}},
      {selector: "node[kind = 'decision'], node[kind = 'decided']", style: {shape: "diamond", width: 17, height: 17,
        "background-color": c("--accent")}},
      {selector: "node[kind = 'to-do']", style: {"background-color": c("--bg"), "border-width": 3, "border-color": c("--open")}},
      {selector: "node[kind = 'source']", style: {"background-color": c("--read")}},
      {selector: "node[state = 'unread']", style: {"background-color": c("--bg"), "border-width": 2.5, "border-color": c("--read")}},
      {selector: "node[state = 'done'], node[state = 'dead']", style: {"background-opacity": 0.3, "border-opacity": 0.4,
        color: c("--dim")}},
      {selector: "node[state = 'dead']", style: {"text-decoration": "line-through"}},
      {selector: "node[kind = 'place']", style: {width: 24, height: 24, "background-color": "data(colour)", "font-size": 14,
        "font-weight": 700, color: "data(colour)", "text-valign": "top", "text-margin-y": -5, "min-zoomed-font-size": 3}},
      {selector: "node[kind = 'place'][path *= '/']", style: {width: 17, height: 17, "font-size": 12, "background-opacity": 0.75}},
      {selector: "node[flag != '']", style: {...ring(c("--flag")), color: c("--flag"), "font-weight": 600}},
      {selector: "edge", style: {width: 1, "line-color": c("--line"), "curve-style": "straight"}},
      {selector: "edge[rel = 'reason'], edge[rel = 'source']", style: {"line-color": c("--accent"), opacity: 0.18,
        "target-arrow-shape": "triangle", "target-arrow-color": c("--accent"), "arrow-scale": 0.8, "curve-style": "bezier"}},
      {selector: "edge[rel = 'source']", style: {"line-style": "dashed", "line-color": c("--read"), "target-arrow-color": c("--read")}},
      {selector: "edge[?changed]", style: {"line-color": c("--flag"), "target-arrow-color": c("--flag"), width: 2.2, opacity: 1}},
      {selector: ".faded", style: {opacity: 0.12}},
      {selector: "edge.hot", style: {opacity: 1, width: 2}}] });
  const bubbles = map.bubbleSets({throttle: 120});
  const areas = () => {
    for (const path of bubbles.getPaths()) bubbles.removePath(path);
    for (const hub of map.nodes("[kind = 'place']").sort((a, b) => a.data("path").length - b.data("path").length)) {
      const at = hub.data("path"), top = !at.includes("/"), colour = hub.data("colour");
      const mine = map.nodes().filter((x) => x === hub || (x.data("kind") === "place" ? x.data("path").startsWith(at + "/")
                                                                                     : (x.data("place") + "/").startsWith(at + "/")));
      bubbles.addPath(mine, mine.edgesWith(mine).filter("[rel = 'tree']"), map.nodes().not(mine), {
        style: top ? {fill: tint(colour, 0.1), stroke: tint(colour, 0.5), strokeWidth: "1.2"}
                   : {fill: tint(colour, 0.08), stroke: tint(colour, 0.55), strokeWidth: "1", strokeDasharray: "3 3"},
        includeLabels: false, virtualEdges: true, nodeR0: 14, nodeR1: 40, edgeR0: 10, edgeR1: 22, morphBuffer: 8,
        pixelGroup: 6, interactive: false});
    }
  };
  const light = (x) => map.batch(() => {
    map.elements().removeClass("faded hot");
    if (!x) return;
    map.elements().not(x.closedNeighborhood()).addClass("faded");
    x.connectedEdges().addClass("hot");
  });
  map.on("mouseover", "node", (e) => { light(e.target); box.title = e.target.data("title") || e.target.data("label"); });
  map.on("mouseout", "node", () => { light(null); box.title = ""; });
  map.on("tap", "node", (e) => { const d = e.target.data();
    location.hash = d.kind === "place" ? "#/p/" + d.path + "!map" : "#/i/" + d.ref; });
  map.on("grab", "node", () => { for (const path of bubbles.getPaths()) bubbles.removePath(path); });
  map.on("free", "node", areas);
  const run = map.nodes().union(map.edges("[rel = 'tree']")).layout({name: "fcose", quality: "proof", randomize: true,
    animate: false, fit: true, padding: 30, packComponents: true, numIter: 2500, nodeDimensionsIncludeLabels: true,
    nodeSeparation: 75, gravity: 0.25, nodeRepulsion: (x) => (x.data("kind") === "place" ? 30000 : 8000),
    idealEdgeLength: (e) => (e.target().data("kind") === "place" && e.source().data("kind") === "place" ? 110 : 55),
    edgeElasticity: 0.45});
  run.one("layoutstop", () => {
    const zoom = Math.min(1.3, Math.max(0.45, map.zoom()));
    if (zoom !== map.zoom()) { map.zoom(zoom); map.center(); }
    areas();
  });
  seeded(() => run.run());
}
window.addEventListener("hashchange", draw); draw();
const events = new EventSource("/api/events");
events.addEventListener("commit", () => { if (shown !== "map") draw(); });
events.addEventListener("reset", draw);
events.onopen = () => { document.getElementById("live").textContent = "live"; };
events.onerror = () => { document.getElementById("live").textContent = "reconnecting…"; };
</script></body></html>
"""
