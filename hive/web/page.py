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
    """Each place a box holding its items and the places below it; reasons and sources as arrows."""
    nodes = iter_nodes(root)
    ids, state = handles(nodes), review(root, nodes)
    shown = [n for n in items.current(nodes) if n.kind != "place" and (not place or places.under(n.address, place))]
    inside = {n.address for n in shown}
    boxes = [p for p in places.all_places(nodes) if p == place or not place or places.under(p, place)]

    def box(path: str) -> str:
        return f"place:{path}" if path in boxes else ""

    elements: list[dict[str, object]] = [
        {"data": {"id": f"place:{p}", "label": f"{p.rsplit('/', 1)[-1]}/", "kind": "place", "path": p,
                  "flag": state.flagged(places.page_address(p)), **({"parent": box(places.place_of(p))}
                                                                   if box(places.place_of(p)) else {})}}
        for p in boxes]
    elements += [
        {"data": {"id": n.address, "label": short(n.title, 60), "kind": items.kind(n), "ref": ids.get(n.address, ""),
                  "flag": state.flagged(n.address), **({"parent": box(places.place_of(n.address))}
                                                      if box(places.place_of(n.address)) else {})}}
        for n in shown]
    for node in shown:
        for rel, targets in (("reason", items.reasons(node)), ("source", items.source_links(node))):
            elements += [{"data": {"id": f"{node.address}>{t}", "source": node.address, "target": t, "rel": rel}}
                         for t in targets if t in inside]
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
.legend span[class]::before { content:""; display:inline-block; width:10px; height:10px; border-radius:3px;
  margin-right:5px; vertical-align:-1px; border:1.5px solid currentColor }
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
      for (const [cls, label] of [["k-decision", "decision"], ["k-todo", "to-do"], ["k-finding", "finding or note"],
                                  ["k-source", "source"], ["k-flag", "may be affected"]])
        legend.append(text("span", cls, label));
      legend.append(text("span", "", "→ reason   ⇢ source"));
      main.replaceChildren(text("div", "head", (place ? place + "/" : "Everything") + " · map"), box, legend);
      const css = getComputedStyle(document.documentElement), c = (n) => css.getPropertyValue(n).trim();
      const kind = (k, color) => ({selector: k.map((x) => `node[kind = '${x}']`).join(", "),
                                   style: {"border-color": c(color), "background-color": c(color), "background-opacity": 0.12}});
      const map = cytoscape({ container: box, elements: data.elements, minZoom: 0.2, maxZoom: 2.5,
        layout: {name: "fcose", animate: false, quality: "proof", nodeDimensionsIncludeLabels: true, padding: 20,
                 nodeRepulsion: 6500, idealEdgeLength: 60, nestingFactor: 0.15, gravity: 0.3, gravityCompound: 1.2,
                 gravityRangeCompound: 1.8, tilingPaddingVertical: 14, tilingPaddingHorizontal: 14, packComponents: true},
        style: [
          {selector: "node", style: {label: "data(label)", "font-size": 11, color: c("--fg"), shape: "round-rectangle",
            width: (n) => Math.min(160, 6.2 * n.data("label").length),
            height: (n) => 14 * Math.ceil(6.2 * n.data("label").length / 160), padding: 6, "text-valign": "center", "text-halign": "center",
            "text-wrap": "wrap", "text-max-width": 150, "border-width": 1, "border-color": c("--dim"),
            "background-color": c("--bg")}},
          kind(["decision", "decided"], "--accent"), kind(["to-do"], "--open"), kind(["source"], "--read"),
          {selector: "node[flag != '']", style: {"border-color": c("--flag"), "border-width": 2.5}},
          {selector: "node[kind = 'place']", style: {"text-valign": "top", "text-halign": "center", "font-size": 13,
            "font-weight": 600, color: c("--dim"), padding: 18, "background-color": c("--fg"),
            "background-opacity": 0.03, "border-color": c("--line"), "border-width": 1, "text-margin-y": -4}},
          {selector: "edge", style: {width: 1.2, "line-color": c("--dim"), "target-arrow-shape": "triangle",
            "target-arrow-color": c("--dim"), "curve-style": "bezier", "arrow-scale": 0.8, opacity: 0.7}},
          {selector: "edge[rel = 'source']", style: {"line-style": "dashed"}}] })
        .on("tap", "node", (e) => { const d = e.target.data();
          location.hash = d.kind === "place" ? "#/p/" + d.path + "!map" : "#/i/" + d.ref; });
      const zoom = Math.min(1.1, Math.max(0.5, map.zoom()));
      if (zoom !== map.zoom()) { map.zoom(zoom); map.center(); }
    } else { main.innerHTML = page.html; }
  } catch (error) { main.replaceChildren(text("p", "err", String(error.message || error))); }
}
window.addEventListener("hashchange", draw); draw();
const events = new EventSource("/api/events");
events.addEventListener("commit", () => { if (shown !== "map") draw(); });
events.addEventListener("reset", draw);
events.onopen = () => { document.getElementById("live").textContent = "live"; };
events.onerror = () => { document.getElementById("live").textContent = "reconnecting…"; };
</script></body></html>
"""
