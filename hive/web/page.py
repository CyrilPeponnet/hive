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
_MARK = {"!": "flag", "⏱": "stale", "✓": "done", "✗": "out", "○": "open", "?": "open", "↗": "read"}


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
    nodes = iter_nodes(root)
    ids, state = handles(nodes), review(root, nodes)
    shown = [n for n in items.current(nodes) if n.kind != "place" and (not place or places.under(n.address, place))]
    inside = {n.address for n in shown}
    elements: list[dict[str, object]] = [
        {"data": {"id": n.address, "label": short(n.title, 40), "kind": items.kind(n), "ref": ids.get(n.address, ""),
                  "flag": state.flagged(n.address)}} for n in shown]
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
main { max-width:980px; margin:0 auto; padding:18px 20px 60px } a { color:var(--accent); text-decoration:none }
a:hover { text-decoration:underline } a.id { color:var(--dim); font-size:.86em }
.head { font-size:1.15em; font-weight:600; margin:4px 0 12px } h2 { font-size:.8em; text-transform:uppercase;
  letter-spacing:.06em; color:var(--dim); margin:18px 0 4px } .gap { height:10px }
.row { display:grid; grid-template-columns:110px 1fr; gap:12px; padding:3px 0; border-top:1px solid transparent }
.row .label { color:var(--dim); font-size:.86em; padding-top:2px }
.flag { color:var(--flag) } .stale { color:var(--stale) } .done { color:var(--done) } .out { color:var(--dim) }
.open { color:var(--open) } .read { color:var(--read) } b { font-weight:600; margin-right:2px }
#map { height:70vh; border:1px solid var(--line); border-radius:8px } .when { color:var(--dim); width:110px;
  display:inline-block } .by { color:var(--dim) } .err { color:var(--flag) }
@media (max-width:640px) { .row { grid-template-columns:1fr; gap:0 } .row .label:empty { display:none } }
</style></head>
<body data-head="{{head}}">
<header><a class="home" href="#/">{{name}}</a><nav id="tabs"></nav><span id="live" class="by"></span></header>
<main id="main">Loading…</main>
<script src="/static/cytoscape.min.js"></script>
<script>
const main = document.getElementById("main"), tabs = document.getElementById("tabs");
let current = "", shown = "page", place = "";
async function get(url) { const r = await fetch(url, {credentials: "same-origin"});
  const data = await r.json(); if (!r.ok) throw new Error(data.error || r.statusText); return data; }
function text(tag, cls, value) { const e = document.createElement(tag); if (cls) e.className = cls;
  e.textContent = value; return e; }
function setTabs() { tabs.replaceChildren(); if (!place) return;
  for (const [key, label] of [["page", "Page"], ["history", "History"], ["map", "Map"]]) {
    const a = text("a", key === shown ? "on" : "", label); a.href = "#"; a.onclick = (e) => { e.preventDefault();
      shown = key; draw(); }; tabs.appendChild(a); } }
async function draw() {
  const at = location.hash.replace(/^#\\/?/, "") || "";
  if (at !== current) { current = at; shown = "page"; }
  try {
    const page = await get("/api/view?at=" + encodeURIComponent(at));
    place = page.place; document.title = page.title + " · hive"; setTabs();
    if (shown === "history") {
      const rows = await get("/api/history?place=" + encodeURIComponent(place)); main.replaceChildren();
      main.appendChild(text("div", "head", place + "/ · history"));
      for (const r of rows) { const d = document.createElement("div"); d.className = "row";
        d.append(text("span", "when", r.when), text("span", "", r.what + (r.by ? " · " + r.by : "")));
        main.appendChild(d); }
    } else if (shown === "map") {
      const data = await get("/api/graph?place=" + encodeURIComponent(place));
      main.replaceChildren(text("div", "head", place + "/ · map"), Object.assign(document.createElement("div"), {id: "map"}));
      const css = getComputedStyle(document.documentElement), c = (n) => css.getPropertyValue(n).trim();
      cytoscape({ container: document.getElementById("map"), elements: data.elements, layout: {name: "cose", animate: false},
        style: [{selector: "node", style: {label: "data(label)", "font-size": 10, color: c("--fg"), "background-color": c("--dim"),
                 "text-wrap": "wrap", "text-max-width": 140, width: 12, height: 12}},
                {selector: "node[flag != '']", style: {"background-color": c("--flag")}},
                {selector: "node[kind = 'decision'], node[kind = 'decided']", style: {"background-color": c("--accent"), shape: "diamond"}},
                {selector: "node[kind = 'to-do'], node[kind = 'question']", style: {"background-color": c("--open")}},
                {selector: "edge", style: {width: 1, "line-color": c("--line"), "target-arrow-shape": "triangle",
                 "target-arrow-color": c("--line"), "curve-style": "bezier"}},
                {selector: "edge[rel = 'source']", style: {"line-style": "dashed"}}] })
        .on("tap", "node", (e) => { location.hash = "#/i/" + e.target.data("ref"); });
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
