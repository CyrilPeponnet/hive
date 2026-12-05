"""The hive in a browser.

One HTML page, served by `hive serve` with the libraries it draws the whole hive with
(hive/static/: Cytoscape.js and its layouts and bubble sets; nothing from another site). It
follows the hive live: each commit, whoever made it, redraws every view where it was,
and what the change touched lights up (see the end of the script). It acts too: an Act
panel adds notes, to-dos and links, closes, edits, moves and links items, records what
relies on what and confirms reviews, from the item selected, as the person. The left column is the
answer, in two tabs: the **notebook** (what is to do, known, saved and done,
by subject) and **needs review** (each item that changed, the difference, what
relies on it and has not been reviewed against it, and what no source backs).

The right column is the map, in two views:

- **Map**: one item at a time, as a brain map. The item in the middle, what it
  sits under above, what sits under it below, what it relies on to the left and
  what relies on it to the right, each a card that says its state in words.
  Clicking a card moves there, and the cards travel to their new places, so the
  way you came stays visible. It starts at the hive itself, with its subjects.
- **Whole hive**: every item at once, in one of two layouts. *Live*: each topic a tree
  (topic, its sections, their items) spread out by a force layout that follows the tree
  only; links across it are faint until an item is pointed at. *Mind maps*: each topic as a
  tree, left to right. Each topic has its colour and an area around its items; a Tags menu
  shows or hides topics, sections and labels; positions are kept per hive. Hover lights up
  what an item connects to, a double-click opens it on the map.

What an item is gives its shape and colour (a note a square, a to-do a red circle, a check
once done, a cross at a dead end, a link a disc); what is wrong with it is a ring and a
badge drawn on top: magenta for needs review, orange for its basis, blue for changed, each
with its mark (! Δ) and a word in the card, never colour alone.
"""

import json
from datetime import datetime
from pathlib import Path

from hive.core import files, okf
from hive.core.store import (
    DEPENDS_ON,
    clean_tag,
    handles,
    iter_nodes,
    link_resolver,
    replacements,
)
from hive.model import notebook
from hive.tracking import remote
from hive.tracking import review as reviewing
from hive.views import brief


def graph_data(root: Path) -> dict[str, object]:
    """Nodes, links and where each dependency stands, as plain data."""
    everything = iter_nodes(root)
    resolve_link = link_resolver(everything)
    state = reviewing.review(root, everything)
    found = {(d.dependent, d.target): d for d in state.found}
    # Replaced items are history: not drawn, not listed. A note says what it replaced.
    replaced = replacements(everything)
    nodes = [node for node in everything if node.address not in replaced]
    under_all = notebook.children_by_parent(everything)
    by_address = {node.address: node for node in everything}
    edges = []
    for node in nodes:
        for link in node.links:
            target = resolve_link(link.to)
            if target in replaced and link.rel != DEPENDS_ON:
                continue
            dep = found.get((node.address, link.to)) if link.rel == DEPENDS_ON else None
            if target is None and dep is None:
                continue  # a dead link that is not a dependency: `hive review` reports it
            edges.append(
                {
                    "s": node.address,
                    "t": target or link.to,
                    "rel": link.rel,
                    "state": dep.state if dep else "",
                    "seen": dep.seen if dep else "",
                    "diff": dep.diff if dep else "",
                    "reviewed": reviewing.when(dep.reviewed) if dep else "",
                    "by": okf.shown(dep.by) if dep else "",
                    "evidence": dep.evidence if dep else "",
                }
            )
    try:
        shown = "~/" + root.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        shown = str(root)
    refs = handles(everything)  # the same short ids as everywhere else

    # Items in another hive that something here relies on: drawn, and listed when they change
    home = Path.home().as_posix()
    outside = [
        {
            "id": target,
            "shown": target.replace(home, "~"),
            "ref": "",
            "title": remote.parse(target)[0].label(),
            "description": "In another hive: " + remote.parse(target)[0].label(),
            "kind": "link",
            "external": True,
            "pinned": False,
            "labels": [],
            "tags": [],
            "content": "",
            "section": "",
            "url": target.replace(home, "~"),
            "when": "",
            "status": "",
            "result": "",
            "agent": False,
        }
        for target in sorted({str(e["t"]) for e in edges if remote.is_external(str(e["t"]))})
    ]
    return {
        "path": shown,
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "nodes": [
            {
                "id": node.address,
                "title": node.title,
                "description": node.description,
                "ref": "[" + refs[node.address] + "]",
                "kind": notebook.kind(node),  # which decides how it is drawn
                "external": False,
                "pinned": node.pinned,
                "labels": sorted(node.labels),
                "tags": sorted(node.tags),
                "content": node.content.strip(),
                "section": notebook.section(node),
                "url": str(node.metadata.get("url") or ""),
                "when": str(node.metadata.get("done") or node.metadata.get("created") or "")[:10],
                "status": str(node.metadata.get("status") or ""),
                "result": str(node.metadata.get("result") or ""),
                "agent": notebook.by_agent(node),
                "reviewed": brief.reviewed_by_person(node),  # an agent's note a person looked at: no longer only data
                "dead_end": notebook.is_dead_end(node),
                "by": okf.shown(str(node.metadata.get("by") or "")),
                # read: something sat under it once, even if that was folded into another note since
                "read": notebook.is_link(node) and notebook.picked_up(node, under_all),
                "summary": notebook.summary(node) if notebook.is_subject(node) else "",
                "sources": notebook.sources(node),
                "replaces": [by_address[a].title for a in notebook.replaces(everything, node.address)],
                "unsourced": state.unsourced.get(node.address, ""),
                "upstream": node.address in state.upstream,
                "files": [
                    {"name": name, "size": size, "href": where.resolve().as_uri()}
                    for name, size, where in files.listing(root, node)
                ],
            }
            for node in nodes
        ]
        + outside,
        "edges": edges,
    }


def render(root: Path, tag: str = "", extra: dict[str, object] | None = None) -> str:
    """The page, with the data embedded; `tag` is the scope it opens on.

    `extra` joins the data: `hive serve` says the page is live (`live`, and the commit it
    shows, `head`), and the page then follows the hive's events and redraws as it changes.
    """
    data = {**graph_data(root), "scope": clean_tag(tag), **(extra or {})}
    # "</" must not appear inside a <script> block
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return _PAGE.replace("/*ICON*/", _ICON).replace("/*DATA*/", payload)


# The mark (docs/img/logo.png) at 64px; inline, as the page takes images from data: only
_ICON = "data:image/png;base64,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"

_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Hive</title><link rel="icon" href="/*ICON*/">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="/static/cytoscape.min.js"></script><script src="/static/layout-base.js"></script>
<script src="/static/cose-base.js"></script><script src="/static/cytoscape-fcose.js"></script>
<script src="/static/cytoscape-layers.min.js"></script><script src="/static/cytoscape-bubblesets.min.js"></script>
<script src="/static/cytoscape-dagre.min.js"></script>
<style>
:root{color-scheme:light;
  --plane:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink-2:#52514e;--muted:#898781;
  --hairline:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);--wash:rgba(11,11,11,.04);
  --changed:#2563eb;--stale:#c026d3;--good:#0ca30c;--warning:#f59e0b;
  --k-note:#5fb8ad;--k-todo:#dc2626;--k-done:#16a34a;--k-dead:#a8a29e;--k-link:#0e7490;--k-project:#7c3aed;
  --s-agent:#8b5cf6;--s-pin:#ca8a04;--s-nosrc:#d97706;--dep:#78716c;
  --add:#006300;--del:#b42a2a;--add-bg:rgba(12,163,12,.10);--del-bg:rgba(208,59,59,.10);--hull:rgba(11,11,11,.05)}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;
  --plane:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink-2:#c3c2b7;--muted:#898781;
  --hairline:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--wash:rgba(255,255,255,.05);
  --changed:#3b82f6;--stale:#e879f9;--good:#0ca30c;--warning:#f59e0b;
  --k-note:#7fd1c6;--k-todo:#f87171;--k-done:#22c55e;--k-dead:#8a8784;--k-link:#22d3ee;--k-project:#a78bfa;
  --s-agent:#a78bfa;--s-pin:#eab308;--s-nosrc:#f59e0b;--dep:#a8a29e;
  --add:#0ca30c;--del:#e66767;--add-bg:rgba(12,163,12,.14);--del-bg:rgba(208,59,59,.18);--hull:rgba(255,255,255,.065)}}
:root[data-theme="dark"]{color-scheme:dark;
  --plane:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink-2:#c3c2b7;--muted:#898781;
  --hairline:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--wash:rgba(255,255,255,.05);
  --changed:#3b82f6;--stale:#e879f9;--good:#0ca30c;--warning:#f59e0b;
  --k-note:#7fd1c6;--k-todo:#f87171;--k-done:#22c55e;--k-dead:#8a8784;--k-link:#22d3ee;--k-project:#a78bfa;
  --s-agent:#a78bfa;--s-pin:#eab308;--s-nosrc:#f59e0b;--dep:#a8a29e;
  --add:#0ca30c;--del:#e66767;--add-bg:rgba(12,163,12,.14);--del-bg:rgba(208,59,59,.18);--hull:rgba(255,255,255,.065)}
*{box-sizing:border-box}
html,body{margin:0;background:var(--plane);color:var(--ink);
  font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
button,input,select{font:inherit;color:inherit}
.page{max-width:1480px;margin:0 auto;padding:20px 24px 40px}
header{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:16px}
header h1{font-size:18px;margin:0;font-weight:650}
header .sub{color:var(--ink-2)}
header .path{color:var(--muted);margin-left:auto}
.btn{background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:3px 10px;cursor:pointer}
.btn:hover{background:var(--wash)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px}
.tiles{display:grid;grid-template-columns:2fr 1fr 1fr 1fr;gap:12px;margin-bottom:16px}
.tile{padding:14px 16px}
.tile .label{color:var(--ink-2);font-size:12px}
.tile .value{font-size:28px;font-weight:650;line-height:1.2}
.tile .note{color:var(--muted);font-size:12px}
.tile.hero .value{font-size:34px}
.cols{display:grid;grid-template-columns:minmax(360px,460px) minmax(0,1fr);gap:16px;align-items:start}
.cols>section{min-width:0}
@media (max-width:980px){.cols{grid-template-columns:1fr}.tiles{grid-template-columns:1fr 1fr}}
.tabs{display:flex;gap:4px;margin-bottom:12px;border-bottom:1px solid var(--hairline)}
.tab{background:none;border:0;border-bottom:2px solid transparent;padding:6px 12px;cursor:pointer;color:var(--ink-2);font-weight:600}
.tab.on{color:var(--ink);border-bottom-color:var(--ink)}
.tab .count{display:inline-block;min-width:18px;padding:0 5px;border-radius:999px;background:var(--stale);color:#fff;font-size:11px;text-align:center}
.tab .count:empty{display:none}
.block{padding:12px 16px;margin-bottom:12px}
.block h3{font-size:13px;margin:0 0 4px;font-weight:650}
.block h3 small{color:var(--muted);font-weight:500}
.subject{font-size:18px;font-weight:650;margin:0 0 10px;display:flex;align-items:baseline;gap:10px}
.subject a{font-size:12px;font-weight:500;color:var(--ink-2);cursor:pointer;text-decoration:underline dotted}
.card.summary{white-space:pre-wrap;padding:12px 16px;margin-bottom:12px}
.card.summary .label{font-size:12px;font-weight:650;color:var(--ink-2);margin-bottom:6px}
.items{list-style:none;margin:0;padding:0}
.items li{display:grid;grid-template-columns:18px 1fr;gap:6px;padding:4px 6px;border-radius:6px;cursor:pointer}
.items li:hover{background:var(--wash)}
.items li>div{min-width:0;overflow-wrap:anywhere}
.items.nest{margin:4px 0 0;border-left:1px solid var(--hairline);padding-left:6px}
.items .res{color:var(--ink)}
.items .m{color:var(--ink-2);text-align:center}
.items .m.open{color:var(--ink)}.items .m.ok{color:var(--good)}
.items .sub2{color:var(--muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.items a{color:var(--changed)}
td.n{text-align:right;font-variant-numeric:tabular-nums}
h2{font-size:13px;font-weight:650;margin:0 0 10px;color:var(--ink-2);letter-spacing:.01em}
.badge{display:inline-flex;align-items:center;gap:5px;font-size:12px;font-weight:600;white-space:nowrap}
.badge i{font-style:normal;display:inline-grid;place-items:center;width:16px;height:16px;border-radius:50%;
  color:#fff;font-size:11px;font-weight:700}
.badge.stale i{background:var(--stale)}.badge.changed i{background:var(--changed)}
.badge.todo i{background:transparent;border:1.5px solid var(--muted);color:var(--ink-2)}
.badge.fresh i{background:var(--good)}.badge.other i{background:var(--warning);color:#0b0b0b}
.change{padding:14px 16px;margin-bottom:12px;cursor:pointer}
.change.on{outline:2px solid var(--changed);outline-offset:-1px}
.change .head{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.change .title{font-weight:650;font-size:15px}
.change .addr{color:var(--muted)}
.change .desc{color:var(--ink-2);margin:2px 0 8px}
.tag{color:var(--ink-2);font-size:12px;border:1px solid var(--border);border-radius:999px;padding:0 7px;margin-right:4px}
.diff{border:1px solid var(--hairline);border-radius:6px;margin:8px 0;overflow:hidden}
.diff .since{color:var(--muted);padding:4px 8px;border-bottom:1px solid var(--hairline);font-size:12px}
.diff div.l{padding:1px 8px;white-space:pre-wrap;word-break:break-word}
.diff .a{background:var(--add-bg);color:var(--add)}.diff .d{background:var(--del-bg);color:var(--del)}
.diff .c{color:var(--ink-2)}
.who{list-style:none;margin:6px 0 0;padding:0}
.who li{display:flex;align-items:baseline;gap:8px;padding:3px 6px;border-radius:6px;cursor:pointer}
.who li:hover{background:var(--wash)}
.who-note{margin:-2px 0 4px 34px}
.who .name{font-weight:550;white-space:nowrap}
.who .badge{flex:none}
.who .addr{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}
.sect{color:var(--ink-2);font-size:12px;margin-top:10px}
.hint{color:var(--muted);font-size:12px;margin-top:8px}
.calm{padding:28px 20px;text-align:center}
.calm .big{font-size:20px;font-weight:650;margin-top:6px}
.mapcard{padding:12px 14px}
.stick{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto}
@media (max-width:980px){.stick{position:static;max-height:none}}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px}
.bar input{background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:4px 8px;width:190px;margin-left:auto}
.seg{display:inline-flex;border:1px solid var(--border);border-radius:7px;overflow:hidden}
.seg button{background:var(--surface);border:0;padding:4px 12px;cursor:pointer;color:var(--ink-2);font-weight:600}
.seg button+button{border-left:1px solid var(--border)}
.seg button.on{background:var(--ink);color:var(--surface)}
.btn:disabled{opacity:.4;cursor:default}
.crumbs{display:flex;align-items:center;gap:4px;min-width:0;flex:1;overflow:hidden;white-space:nowrap}
.crumbs>*{flex-shrink:0}
.crumb{background:none;border:0;padding:2px 4px;border-radius:5px;cursor:pointer;color:var(--ink-2);max-width:220px;overflow:hidden;text-overflow:ellipsis}
.crumbs>.crumb.here{flex-shrink:1;min-width:0}
.crumb:hover{background:var(--wash);color:var(--ink)}
.crumb.here{color:var(--ink);font-weight:650;cursor:default}
.crumbs .sep{color:var(--muted)}
/* the map: cards that travel */
.brain{position:relative;min-height:380px;transition:height .45s cubic-bezier(.2,.7,.2,1)}
.brain>svg{position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible;pointer-events:none}
.wire{fill:none;stroke:var(--axis);stroke-width:1.5;transition:stroke .15s,stroke-width .15s}
.wire.dep{stroke:var(--muted)}
.wire.other{stroke-dasharray:4 4}
.wire.stale{stroke:var(--stale);stroke-width:2.25}
.wire.hot{stroke:var(--ink);stroke-width:2.5}
.wire.stale.hot{stroke:var(--stale);stroke-width:3}
.mk{fill:var(--muted)}.mk.stale{fill:var(--stale)}
.bc{position:absolute;left:0;top:0;background:var(--surface);border:1px solid var(--border);border-radius:10px;
  padding:8px 11px 9px;cursor:pointer;font-size:13px;line-height:1.35;box-shadow:0 1px 2px rgba(0,0,0,.05);
  transition:transform .45s cubic-bezier(.2,.7,.2,1),opacity .35s ease,box-shadow .15s,border-color .15s;will-change:transform}
.bc:hover{box-shadow:0 6px 18px rgba(0,0,0,.12);border-color:var(--axis)}
.bc:focus-visible{outline:2px solid var(--changed);outline-offset:2px}
.bc .t{font-weight:600;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
.bc .g{display:inline-block;min-width:16px;color:var(--muted);font-weight:700;margin-right:3px}
.bc .d{color:var(--ink-2);margin-top:4px;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
.bc .m{color:var(--muted);font-size:11.5px;margin-top:3px;overflow-wrap:anywhere}
.bc .res{color:var(--ink);margin-top:4px}
.bc .chips{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
.bc.center{cursor:default;padding:14px 16px 15px;border:1.5px solid var(--ink-2);box-shadow:0 10px 30px rgba(0,0,0,.12)}
.bc.center .t{font-size:17px;line-height:1.3;-webkit-line-clamp:4}
.bc.center .g{font-size:15px}
.bc.hub .t{font-size:14px}
.bc.stale{border-color:var(--stale)}
.bc.center.stale{border-color:var(--stale);box-shadow:0 10px 30px rgba(208,59,59,.18)}
.bc.external{border-style:dashed}
.bc.more{display:grid;place-items:center;color:var(--ink-2);font-weight:600;border-style:dashed;min-height:58px}
.chip{display:inline-block;font-size:11px;font-weight:600;line-height:1.45;padding:1px 7px;border-radius:999px;
  border:1px solid var(--border);color:var(--ink-2);background:var(--surface)}
.chip.stale{background:var(--stale);border-color:transparent;color:#fff}
.chip.changed{background:var(--changed);border-color:transparent;color:#fff}
.chip.warn{background:var(--warning);border-color:transparent;color:#0b0b0b}
.chip.fresh{color:var(--add);border-color:var(--add-bg);background:var(--add-bg)}
.bh{position:absolute;left:0;top:0;font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;
  color:var(--muted);text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  transition:transform .45s cubic-bezier(.2,.7,.2,1),opacity .3s}
@media (prefers-reduced-motion:reduce){.bc,.bh,.brain{transition:none}}
/* live: whether the page follows the hive, and what a change touched or an agent reads */
.livestate{font-size:12px;border:1px solid var(--border);border-radius:999px;padding:1px 9px;color:var(--muted);white-space:nowrap}
.livestate.on{color:var(--good);border-color:currentColor}
.livestate.wait{color:var(--warning)}
.livestate.off{color:var(--stale)}
@keyframes pulse{0%{box-shadow:0 0 0 0 var(--changed)}100%{box-shadow:0 0 0 14px transparent}}
.bc.pulse{animation:pulse 1.2s ease-out 2}
.bc.reading{outline:2px dashed var(--changed);outline-offset:3px}
@keyframes ring{0%{stroke-width:0;stroke-opacity:.9}100%{stroke-width:16;stroke-opacity:0}}
@media (prefers-reduced-motion:reduce){.bc.pulse{animation:none;outline:2px solid var(--changed)}}
/* full view: the map takes the window. Only where there is a window to take: on a phone the map's
   tab already fills the screen, and a full view remembered there would hide every other tab */
@media (min-width:701px){
body.full .page{max-width:none;padding-top:14px}
body.full .tiles,body.full .cols>section:first-child,body.full details.all,body.full footer{display:none}
body.full .cols{grid-template-columns:minmax(0,1fr)}
body.full .stick{position:static;max-height:none}
body.full #graph{height:calc(100vh - 170px)}
body.full .brain{min-height:calc(100vh - 150px)}
}
#full[aria-pressed="true"]{background:var(--ink);color:var(--surface)}
.tagpick{position:relative}
.tagmenu{position:absolute;right:0;top:calc(100% + 6px);z-index:20;width:300px;max-height:70vh;overflow:auto;
  background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:8px;box-shadow:0 8px 24px rgba(0,0,0,.12)}
.tagmenu label{display:flex;gap:8px;align-items:center;padding:4px 6px;border-radius:6px;cursor:pointer;font-size:13px}
.tagmenu label:hover{background:var(--wash)}
.tagmenu .tg .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tagmenu .tg.nest{padding-left:26px;font-size:12px}
.tagmenu .n{color:var(--muted);font-size:12px;min-width:2.5em;text-align:right;font-variant-numeric:tabular-nums}
.tagmenu .pill{font:inherit;font-size:11px;padding:1px 8px;border-radius:999px;border:1px solid var(--border);background:none;
  color:var(--muted);cursor:pointer;white-space:nowrap}
.tagmenu .pill.on{background:var(--ink);color:var(--surface);border-color:var(--ink)}
.tagmenu .sub{font-size:11px;font-weight:650;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;padding:8px 6px 2px}
.tagmenu .row{display:flex;gap:6px;padding:4px 6px 8px;border-bottom:1px solid var(--hairline);margin-bottom:4px}
#tagbtn.some{background:var(--ink);color:var(--surface)}
/* the whole hive: a mind map per subject */
.hivebar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:6px}
.legend{display:flex;gap:14px;flex-wrap:wrap;color:var(--ink-2);font-size:12px;align-items:center}
.legend span{display:inline-flex;align-items:center;gap:5px}
.legend svg{width:20px;height:20px;overflow:visible}
.legend .swatch{width:16px;height:12px;border-radius:4px;background:var(--hull);border:1px solid var(--border)}
#graph{width:100%;height:min(72vh,760px);min-height:440px;display:block;border-radius:8px;
  background:var(--surface);touch-action:none;user-select:none}
#graph:active{cursor:grabbing}
.block{fill:var(--hull);stroke:var(--border);stroke-width:1}
.root rect{fill:var(--ink)}
.root text{fill:var(--surface);font-size:14px;font-weight:700;text-anchor:middle;dominant-baseline:central}
.root{cursor:pointer}.root.pseudo{cursor:default}
.root.pseudo rect{fill:var(--surface);stroke:var(--ink-2);stroke-dasharray:4 3}
.root.pseudo text{fill:var(--ink-2)}
.root:hover rect,.root:focus rect{fill:var(--ink-2)}
.root:focus{outline:none}
.branch{fill:none;stroke:var(--axis);stroke-width:1.6}
.cross{fill:none;stroke:var(--dep);stroke-width:1.3;opacity:.7}
.cross.other{stroke:var(--k-link);stroke-dasharray:3 4}
.cross.evidence{stroke:var(--muted);stroke-dasharray:1 3}
.cross.stale{stroke:var(--stale);stroke-width:2.2;opacity:1}
.branch.hot,.cross.hot{stroke:var(--ink);stroke-width:2.2;opacity:1}
.cross.stale.hot{stroke:var(--stale)}
.arrow{fill:var(--muted)}.arrow.stale{fill:var(--stale)}
.node{cursor:pointer}
.node:focus{outline:none}
.node .hitbox{fill:transparent}
.node:hover .hitbox,.node:focus .hitbox{fill:var(--wash);stroke:var(--axis)}
.node .shape{fill:var(--surface);stroke:var(--muted);stroke-width:1.5}
/* what an item is: its colour; what is wrong with it: a ring around it, and a badge */
.node.k-subject .shape{fill:var(--ink);stroke:var(--ink)}
.node.k-note .shape{fill:var(--k-note);stroke:var(--k-note)}
.node.k-todo .shape{fill:var(--surface);stroke:var(--k-todo);stroke-width:2.6}
.node.k-done .shape{fill:none;stroke:var(--k-done);stroke-width:3;stroke-linecap:round;stroke-linejoin:round}
.node.k-dead .shape{fill:none;stroke:var(--k-dead);stroke-width:2.6;stroke-linecap:round}
.node.k-link .shape{fill:var(--k-link);stroke:var(--k-link)}
.node.k-unread .shape{fill:var(--surface);stroke:var(--k-link);stroke-width:2}
.node.k-project .shape{fill:var(--k-project);stroke:var(--k-project)}
.node.external .shape{stroke-dasharray:3 2;fill-opacity:.35}
.node .ring{fill:none;stroke-width:2.2;pointer-events:none}
.node.stale .ring{stroke:var(--stale);stroke-width:2.6}
.node.upstream .ring{stroke:var(--warning)}
.node.changed .ring{stroke:var(--changed)}
.node .badge-dot{stroke:var(--surface);stroke-width:1.2}
.node .badge-dot.stale{fill:var(--stale)}.node .badge-dot.changed{fill:var(--changed)}
.node .badge-dot.nosrc{fill:var(--s-nosrc)}.node .badge-dot.pin{fill:var(--s-pin)}.node .badge-dot.agent{fill:var(--s-agent)}
.node .badge-txt{fill:#fff;font-size:6.5px;font-weight:800;text-anchor:middle;dominant-baseline:central;pointer-events:none}
.node text.lbl{fill:var(--ink);font-size:13px;dominant-baseline:central;pointer-events:none}
.node.left text.lbl{text-anchor:end}
.node.done text.lbl,.node.k-dead text.lbl{fill:var(--muted)}
.node.stale text.lbl{fill:var(--stale);font-weight:650}
.node.changed text.lbl{fill:var(--changed);font-weight:650}
.dim{opacity:.14;transition:opacity .15s}
.hide{display:none}
#detail{margin-top:12px;padding:14px 16px}
#detail .title{font-size:16px;font-weight:650}
#detail pre{white-space:pre-wrap;word-break:break-word;margin:10px 0 0;padding-top:10px;border-top:1px solid var(--hairline);
  font:13px/1.55 ui-monospace,SFMono-Regular,Menlo,monospace}
#detail .rows{margin-top:8px}
#detail .row{display:flex;flex-wrap:wrap;gap:4px 8px;align-items:baseline;padding:2px 0;cursor:pointer}
#detail .row .badge{white-space:normal}
#detail .row:hover{background:var(--wash)}
#detail .rel{color:var(--muted);min-width:92px}
#tip{position:fixed;pointer-events:none;background:var(--surface);border:1px solid var(--border);border-radius:8px;
  padding:8px 10px;max-width:320px;box-shadow:0 6px 24px rgba(0,0,0,.14);display:none;z-index:5}
#tip .t{font-weight:650}#tip .d{color:var(--ink-2)}#tip .k{color:var(--muted);font-size:12px}
details.all{margin-top:16px;padding:12px 16px}
details.all summary{cursor:pointer;font-weight:650;color:var(--ink-2);font-size:13px}
table{border-collapse:collapse;width:100%;margin-top:10px}
th{font-weight:600;color:var(--muted);font-size:12px;text-align:left;padding:4px 8px;border-bottom:1px solid var(--axis)}
td{padding:5px 8px;border-bottom:1px solid var(--hairline);vertical-align:top}
tbody tr{cursor:pointer}tbody tr:hover{background:var(--wash)}
footer{color:var(--muted);font-size:12px;margin-top:18px}
/* acting: the panel, its forms, and completion under a field */
.acthead{padding:12px 14px;margin-bottom:10px}
.acthead .label{font-size:12px;color:var(--ink-2);font-weight:650}
.acttitle{display:flex;gap:6px;align-items:baseline;font-weight:650;font-size:15px;margin-top:2px;overflow-wrap:anywhere}
.acttitle .g{color:var(--muted);font-weight:700}
.acttitle .addr{white-space:nowrap;font-weight:400;color:var(--muted)}
.actbuttons{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:6px;margin-top:10px}
.actbuttons .btn{padding:7px 8px;font-weight:600;border-radius:8px}
.actbuttons .btn.on{background:var(--ink);color:var(--surface);border-color:var(--ink)}
.actform{padding:12px 14px;margin-bottom:10px;display:grid;gap:10px}
.actform h3{margin:0;font-size:14px}
.actform label{display:grid;gap:4px;font-size:12px;color:var(--ink-2);font-weight:600}
.actform label.check{display:flex;gap:8px;align-items:center;font-weight:500;color:var(--ink)}
.actform input[type=text],.actform input[type=url],.actform textarea,.actform select{font:inherit;font-size:14px;padding:7px 9px;
  border:1px solid var(--border);border-radius:8px;background:var(--surface);color:var(--ink);width:100%;box-sizing:border-box}
.actform textarea{resize:vertical;min-height:64px}
.actform .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.actform .go{background:var(--ink);color:var(--surface);border-color:var(--ink);font-weight:650;padding:7px 14px}
.actform .more{justify-self:start;font-size:12px}
.field{position:relative}
.suggest{position:absolute;left:0;right:0;top:100%;margin-top:2px;z-index:8;background:var(--surface);border:1px solid var(--border);
  border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.14);max-height:264px;overflow:auto}
.suggest div{display:flex;gap:6px;align-items:baseline;padding:7px 9px;cursor:pointer}
.suggest div.on,.suggest div:hover{background:var(--wash)}
.suggest .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.suggest .g,.suggest .addr{color:var(--muted);flex:none}
.actmsg{padding:10px 14px;margin-bottom:10px;display:grid;gap:8px}
.actmsg.ok{border-color:var(--good)}.actmsg.err{border-color:var(--stale)}
.actmsg .said{overflow-wrap:anywhere}
/* zoom buttons over the drawing (fingers have no wheel) */
.graphwrap{position:relative}
.zoomctl{position:absolute;right:10px;bottom:10px;display:flex;flex-direction:column;gap:6px}
.zoomctl button{width:40px;height:40px;border-radius:10px;border:1px solid var(--border);background:var(--surface);
  color:var(--ink);font-size:20px;line-height:1;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.08)}
.zoomctl button:hover{background:var(--wash)}
/* the item selected in the whole hive: marked, and a card that says what it is */
.selcard{position:absolute;left:10px;bottom:10px;z-index:2;max-width:min(380px,calc(100% - 72px));background:var(--surface);
  border:1px solid var(--border);border-radius:12px;padding:10px 12px;box-shadow:0 6px 24px rgba(0,0,0,.14)}
.selcard .st{display:flex;gap:6px;align-items:flex-start}
.selcard .g{color:var(--muted);font-weight:700;min-width:14px}
.selcard .t{font-weight:650;flex:1;min-width:0;overflow-wrap:anywhere}
.selcard .x{background:none;border:0;font-size:22px;line-height:.9;color:var(--muted);cursor:pointer;padding:0 2px}
.selcard .d{color:var(--ink-2);margin-top:4px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.selcard .m{color:var(--muted);margin-top:4px}
.selcard .badge{margin-top:6px}
.selcard .open{margin-top:8px;font-weight:650;padding:6px 12px}
/* a phone: the map, the notebook and what needs review are three tabs, and the map fills the screen */
.phonebar{display:none}
@media (max-width:700px){
  .page{padding:10px 10px calc(70px + env(safe-area-inset-bottom))}
  header{margin-bottom:8px;gap:8px;align-items:center}
  header .sub,header .path{display:none}
  header .livestate{margin-left:auto}
  .phonebar{display:flex;gap:4px;position:fixed;left:0;right:0;bottom:0;z-index:6;background:var(--surface);
    border-top:1px solid var(--border);padding:6px 8px calc(6px + env(safe-area-inset-bottom))}
  .phonebar button{flex:1;background:none;border:0;border-radius:10px;padding:10px 4px;font-size:15px;font-weight:650;color:var(--ink-2)}
  .phonebar button.on{color:var(--ink);background:var(--wash)}
  .phonebar .count{display:inline-block;min-width:18px;padding:0 5px;border-radius:999px;background:var(--stale);color:#fff;font-size:11px}
  .phonebar .count:empty{display:none}
  .cols{display:block}
  .tabs{display:none}
  body.ph-map .tiles,body.ph-map .cols>section:first-child,body.ph-map details.all,body.ph-map footer{display:none}
  body:not(.ph-map) .cols>section.stick{display:none}
  body.ph-act .tiles,body.ph-act details.all,body.ph-act footer{display:none}
  .actform input[type=text],.actform input[type=url],.actform textarea,.actform select{font-size:16px}   /* no zoom on focus */
  .tiles{grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px}
  .tile{padding:10px 12px}.tile .value,.tile.hero .value{font-size:22px}
  .mapcard{padding:8px}
  .bar{gap:6px;margin-bottom:6px}
  .bar input{width:auto;min-width:0;flex:1 1 90px;margin-left:0;font-size:16px;padding:6px 8px}
  #hive{position:relative}
  .hivebar{position:absolute;top:8px;left:8px;z-index:2;margin:0}   /* over the drawing: one row less above it */
  .crumbs{order:3;flex-basis:100%}
  #full,#fit,.legend{display:none}
  .seg button{padding:7px 12px}
  #graph{height:calc(100svh - 196px - env(safe-area-inset-bottom));min-height:300px}
  .hint{font-size:11px}
  .items li{padding:7px 6px}
}
</style></head><body><div class="page">
<header>
  <h1>Hive</h1><span class="sub">a shared notebook for you and your agents</span>
  <span class="path mono" id="path"></span>
  <span class="livestate hide" id="livestate" role="status" aria-live="polite"></span>
  <button class="btn" id="theme" title="Switch between light and dark">Theme: auto</button>
</header>
<section class="tiles" id="tiles"></section>
<div class="cols">
  <section>
    <div class="tabs" role="tablist">
      <button class="tab hide" id="tab-act" role="tab">Act</button>
      <button class="tab" id="tab-notebook" role="tab">Notebook</button>
      <button class="tab" id="tab-changes" role="tab">Needs review <span class="count" id="tabcount"></span></button>
    </div>
    <div id="pane-act" class="hide act" aria-live="polite"></div>
    <div id="pane-notebook"></div>
    <div id="pane-changes" class="hide"><h2 id="listtitle">Changed</h2><div id="changes"></div></div>
  </section>
  <section class="stick">
    <div class="card mapcard" id="mapcard">
      <div class="bar">
        <div class="seg" role="tablist" aria-label="View">
          <button id="mode-brain" role="tab" title="One item at a time, with everything around it">Map</button>
          <button id="mode-hive" role="tab" title="Every item at once">Whole hive</button>
        </div>
        <button class="btn" id="back" title="Back to where you were (Esc)" aria-label="Back">←</button>
        <nav class="crumbs" id="crumbs" aria-label="Where you are"></nav>
        <input id="q" list="names" placeholder="Go to…" autocomplete="off" aria-label="Go to an item">
        <datalist id="names"></datalist>
        <button class="btn" id="full" aria-pressed="false" title="Hide the notebook and use the whole window (F)">⤢ Full view</button>
      </div>
      <div id="brain" class="brain" aria-live="polite">
        <svg aria-hidden="true">
          <defs>
            <marker id="mk" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="mk" d="M0 0L10 5L0 10z"/></marker>
            <marker id="mk-stale" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="mk stale" d="M0 0L10 5L0 10z"/></marker>
          </defs>
          <g id="wirelayer"></g>
        </svg>
      </div>
      <div id="hive" class="hide">
        <div class="hivebar">
          <div class="seg" role="tablist" aria-label="Layout">
            <button id="layout-live" role="tab" title="Laid out by pulls and pushes: drag things around">Live</button>
            <button id="layout-mindmap" role="tab" title="Each subject as a tree, every item on a line of its own">Mind maps</button>
          </div>
          <div class="legend" id="legend"></div>
          <div class="tagpick" style="margin-left:auto">
            <button class="btn" id="tagbtn" aria-haspopup="true" aria-expanded="false" title="Choose the tags the drawing shows">Tags</button>
            <div class="tagmenu hide" id="tagmenu" role="menu"></div>
          </div>
          <button class="btn" id="relayout" title="Lay the whole hive out again, from scratch">Re-layout</button>
          <button class="btn" id="fit">Fit</button>
        </div>
        <div class="graphwrap">
        <div id="graph" role="img" aria-label="Every item in the hive and how they connect"></div>
        <div class="selcard hide" id="selcard" role="region" aria-label="The selected item"></div>
        <div class="zoomctl">
          <button id="zoom-in" aria-label="Zoom in" title="Zoom in">+</button>
          <button id="zoom-out" aria-label="Zoom out" title="Zoom out">−</button>
          <button id="zoom-fit" aria-label="Fit everything in view" title="Fit everything in view">⤢</button>
        </div>
        </div>
        <div class="hint" id="hivehint"></div>
      </div>
    </div>
    <div class="card hide" id="detail"></div>
  </section>
</div>
<details class="card all"><summary>All items as a table</summary>
  <table><thead><tr><th>State</th><th>Kind</th><th>Node</th><th>Description</th><th>Tags</th></tr></thead><tbody id="rows"></tbody></table>
</details>
<footer id="foot"></footer>
<nav class="phonebar" id="phonebar" aria-label="Show">
  <button id="ph-map">Map</button><button id="ph-act" class="hide">Act</button><button id="ph-notebook">Notebook</button>
  <button id="ph-review">Review <span class="count" id="phcount"></span></button>
</nav>
</div><div id="tip"></div>
<script>
let DATA = /*DATA*/;
const NS = 'http://www.w3.org/2000/svg';
// Everything that comes from the hive is inserted as text, never as HTML.
function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'text') e.textContent = v; else if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else e.setAttribute(k, v);
  }
  for (const kid of kids) if (kid) e.append(kid);
  return e;
}
function sv(tag, attrs) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; }
const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));

// ── the model ────────────────────────────────────────────────────────────────
// Everything here is worked out from DATA by derive(). Served live, the page runs it
// again on each change and draws every view again from it (refresh, at the end).
let byId, edges, depEdges, attention, staleEdges, otherProblems, changedIds, staleIds, dependentsOf, outOf,
  unsourced, changes, subjectNames, hasKids, unreadCount, kidsOf, parentsOf, subjectNodes, loose, names, present;
const rootOf = new Map();   // the subject each item is drawn in (rootSubject), worked out once per DATA
// The tags the drawing leaves out: a hidden tag's subject goes, and an item goes once every tag it
// carries is hidden; until then it stays, in a subject still shown
const hiddenTags = new Set((() => { try { return JSON.parse(localStorage.getItem('hive-hidden-tags') || '[]'); } catch (e) { return []; } })());
const hiddenSubject = id => { const x = byId.get(id); return !!x && x.section === 'subject' && hiddenTags.has(x.title); };
// A tag is a topic when an item is filed in the folder named after it, or when nothing carries
// it yet: it has a hub and an area. Any other tag (@literature, @fix, @event) is carried by items
// filed in other topics: a section across them, drawn as an outline only when asked for
let topicSet = null;
const folderOf = n => n.id.split('/').slice(-2, -1)[0] || '';   // the folder its file is in, wherever the hive sits
function isTopic(title) {
  if (!topicSet) {
    const items = DATA.nodes.filter(n => n.section !== 'subject' && !n.external);
    const folders = new Set(items.map(folderOf)), carried = new Set(items.flatMap(n => n.tags));
    topicSet = new Set(DATA.nodes.filter(n => n.section === 'subject' && (folders.has(n.title) || !carried.has(n.title))).map(n => n.title));
  }
  return topicSet.has(title);
}
const outlinedTags = new Set((() => { try { return JSON.parse(localStorage.getItem('hive-outlined-tags') || '[]'); } catch (e) { return []; } })());
// A section inside a topic: a tag that is not a topic and whose items are (at least 80% of them)
// drawn in one topic. It has a small hub of its own, hung from its topic's, and its items hang
// from it: topic → section → items. A section running across topics has no hub
let nestSet = null;
function sectionOf(title) {   // the topic a section sits inside; '' for one across topics, or a topic
  if (!nestSet) {
    nestSet = new Map();
    for (const s of DATA.nodes.filter(n => n.section === 'subject' && !isTopic(n.title))) {
      const items = DATA.nodes.filter(n => n.section !== 'subject' && !n.external && n.tags.includes(s.title));
      const homes = new Map();
      for (const n of items) homes.set(homeOf(n), (homes.get(homeOf(n)) || 0) + 1);
      const [best, count] = [...homes].sort((a, b) => b[1] - a[1])[0] || ['', 0];
      if (best && count >= 2 && count >= 0.8 * items.length) nestSet.set(s.title, best);
    }
    // a tag whose items mostly carry another section of the same topic too is a label across those
    // sections (@context-manager on most of @context), not one of them: no hub, no area
    const label = new Set();
    for (const [tag, topic] of nestSet) {
      const items = DATA.nodes.filter(n => n.section !== 'subject' && n.tags.includes(tag));
      const shared = items.filter(n => n.tags.some(t => t !== tag && nestSet.get(t) === topic)).length;
      if (shared > 0.5 * items.length) label.add(tag);
    }
    for (const tag of label) nestSet.delete(tag);
  }
  return nestSet.get(title) || '';
}
function shownInHive(n) {
  if (n.external) return true;
  if (n.section === 'subject') {
    if (hiddenTags.has(n.title)) return false;
    const inside = !isTopic(n.title) && sectionOf(n.title);
    return isTopic(n.title) || (!!inside && !hiddenTags.has(inside));
  }
  return !n.tags.length || n.tags.some(t => !hiddenTags.has(t));
}
// The hub an item hangs from: a section of its topic it carries, else its topic
function hubOf(n) {
  const home = homeOf(n);
  return n.tags.find(t => t !== home && sectionOf(t) === home && !hiddenTags.has(t)) || home;
}
// The topic an item is drawn in and pulled by: the one its folder is named after, else the first
// topic it carries; its other tags show as the areas it sits in, not as pulls
function homeOf(n) {
  const folder = folderOf(n);
  if (isTopic(folder) && !hiddenTags.has(folder)) return folder;
  return n.tags.find(t => isTopic(t) && !hiddenTags.has(t)) || rootSubject(n);
}
function downstream(id) {            // everything that depends on id, directly or not
  const seen = new Set(), queue = [id];
  while (queue.length) for (const e of dependentsOf.get(queue.pop()) || []) if (!seen.has(e.s)) { seen.add(e.s); queue.push(e.s); }
  return seen;
}
function derive() {
  byId = new Map(DATA.nodes.map(n => [n.id, n]));
  edges = DATA.edges.filter(e => byId.has(e.s));
  depEdges = edges.filter(e => e.rel === 'depends-on');
  attention = depEdges.filter(e => e.state && e.state !== 'fresh');
  staleEdges = attention.filter(e => e.state === 'stale' && byId.has(e.t));
  otherProblems = attention.filter(e => !(e.state === 'stale' && byId.has(e.t)));
  changedIds = new Set(staleEdges.map(e => e.t));
  staleIds = new Set(attention.map(e => e.s));
  DATA.nodes.forEach(n => { n.changed = changedIds.has(n.id); n.stale = staleIds.has(n.id); });
  dependentsOf = new Map(); outOf = new Map();
  depEdges.forEach(e => { if (!dependentsOf.has(e.t)) dependentsOf.set(e.t, []); dependentsOf.get(e.t).push(e); });
  edges.forEach(e => { if (!outOf.has(e.s)) outOf.set(e.s, []); outOf.get(e.s).push(e.t); });
  unsourced = DATA.nodes.filter(n => n.unsourced);
  // One entry per item that changed: what relies on it and was reviewed against it, and what was not.
  changes = [...changedIds].map(id => {
    const all = dependentsOf.get(id) || [];
    const behind = all.filter(e => e.state === 'stale');
    const direct = new Set(all.map(e => e.s));
    return {node: byId.get(id), behind, inLine: all.filter(e => e.state === 'fresh'),
            further: [...downstream(id)].filter(x => !direct.has(x))};
  }).sort((a, b) => b.behind.length - a.behind.length || a.node.id.localeCompare(b.node.id));
  // Everything has a parent: a child points at it with a part-of link
  kidsOf = new Map(); parentsOf = new Map();
  DATA.edges.filter(e => e.rel === 'part-of' && byId.has(e.s) && byId.has(e.t)).forEach(e => {
    if (!kidsOf.has(e.t)) kidsOf.set(e.t, []); kidsOf.get(e.t).push(byId.get(e.s));
    if (!parentsOf.has(e.s)) parentsOf.set(e.s, []); parentsOf.get(e.s).push(e.t);
  });
  subjectNames = [...new Set(DATA.nodes.flatMap(n => n.tags))].sort();
  hasKids = new Set(DATA.edges.filter(e => e.rel === 'part-of').map(e => e.t));
  unreadCount = DATA.nodes.filter(n => n.section === 'links' && n.status !== 'done' && !n.read && !hasKids.has(n.id)).length;
  subjectNodes = DATA.nodes.filter(n => n.section === 'subject').sort((a, b) => a.title.localeCompare(b.title));
  loose = DATA.nodes.filter(n => !n.external && n.section !== 'subject' && !(parentsOf.get(n.id) || []).length);
  names = DATA.nodes.filter(n => !n.external).map(n => [n.section === 'subject' ? '@' + n.title : n.title + ' ' + n.ref, n.id]);
  present = new Set(DATA.nodes.map(n => n.kind));
  rootOf.clear(); topicSet = null; nestSet = null;
}
derive();

const state = {focus: null, node: null, scope: DATA.scope || '', q: '', hiveSel: null};

// ── header, tiles ────────────────────────────────────────────────────────────
document.getElementById('path').textContent = DATA.path;
document.getElementById('foot').textContent = DATA.live
  ? 'Live: what changes in the hive shows here as it is committed, whoever made the change. `hive review --all --diff` shows the same in a terminal.'
  : 'As of ' + DATA.generated + '. `hive review --all --diff` shows the same in a terminal.';
function badge(kind, mark, text) { return el('span', {class: 'badge ' + kind}, el('i', {text: mark}), el('span', {text})); }
function tile(label, value, note, hero) {
  return el('div', {class: 'card tile' + (hero ? ' hero' : '')},
    el('div', {class: 'label', text: label}), el('div', {class: 'value', text: String(value)}), el('div', {class: 'note', text: note}));
}
const tiles = document.getElementById('tiles');
const inSection = s => DATA.nodes.filter(n => n.section === s);
function renderTiles() {
  tiles.replaceChildren(
  tile('To do', inSection('todo').length,
       (inSection('todo').length ? 'open, across ' + plural(new Set(inSection('todo').flatMap(n => n.tags)).size, 'subject') : 'Nothing open') +
       (unreadCount ? ' · ' + plural(unreadCount, 'link') + ' unread' : ''), true),
  tile('Done', inSection('done').length, 'finished, with what came of it'),
  tile('Notes and links', inSection('notes').length + inSection('links').length, 'under ' + plural(subjectNames.length, 'subject')),
  tile('Needs review', staleIds.size,
       (staleIds.size ? (staleIds.size === 1 ? 'relies' : 'rely') + ' on something that changed since reviewed'
        : depEdges.length ? 'none of ' + plural(depEdges.length, 'recorded dependency', 'recorded dependencies') + ' changed'
        : 'no dependencies recorded') + (unsourced.length ? ' · ' + unsourced.length + ' with no source' : '')));
}

// ── the notebook ─────────────────────────────────────────────────────────────
// Everything has a parent: a child points at it with a part-of link. An item is
// picked up when something sits under it or it was marked done.
const SECTIONS = [['todo', 'To do'], ['links', 'Links'], ['notes', 'Notes'], ['done', 'Done']];
const MARK = {todo: ['○', 'open'], done: ['✓', 'ok'], links: ['↗', ''], notes: ['·', ''], subject: ['@', '']};
const byWhen = (a, b) => a.when.localeCompare(b.when) || a.id.localeCompare(b.id);
const unread = n => n.section === 'links' && n.status !== 'done' && !n.read && !(kidsOf.get(n.id) || []).length;
// A file kept with an item: its name, which opens it, and its size
const fileLink = (f, cls) => el('div', {class: cls}, '📎 ',
  el('a', {href: f.href, target: '_blank', text: f.name, on: {click: ev => ev.stopPropagation()}}), ' · ' + f.size);
function itemRow(n, withSubjects, inside, seen) {
  const [mark, cls] = MARK[n.section] || ['·', ''];
  const head = el('div', {text: ['todo', 'done', 'links'].includes(n.section) ? n.title : n.description});
  if (unread(n)) head.append(' ', badge('other', '!', 'Unread'));
  if (n.stale) head.append(' ', badge('stale', '!', 'Needs review'));
  else if (n.upstream) head.append(' ', badge('other', '!', 'Basis needs review'));
  if (n.unsourced) head.append(' ', badge('other', '!', 'No source'));
  const body = el('div', {}, head);
  if (n.section === 'links') {
    if (/^https?:\/\//.test(n.url)) body.append(el('div', {class: 'sub2'}, el('a', {href: n.url, target: '_blank', rel: 'noopener noreferrer', text: n.url, on: {click: ev => ev.stopPropagation()}})));
    if (n.description !== n.title) body.append(el('div', {class: 'sub2', text: n.description}));
  }
  if (n.result) body.append(el('div', {class: 'res', text: '→ ' + n.result}));
  (n.files || []).forEach(f => body.append(fileLink(f, 'sub2')));
  const said = (n.sources || []).length > 1 ? ' · ' + n.sources.length + ' sources' : '';
  const meta = el('div', {class: 'sub2 mono', text: (n.agent ? 'agent · ' : '') + (n.when ? n.when + ' · ' : '') + (n.ref || n.id) + said});
  if (withSubjects) n.tags.forEach(t => meta.prepend(el('span', {class: 'tag', text: '@' + t})));
  n.labels.forEach(l => meta.append(el('span', {class: 'tag', text: '@' + l})));
  body.append(meta);
  const row = el('li', {on: {click: ev => { ev.stopPropagation(); select(n.id); }}}, el('span', {class: 'm ' + cls, text: mark}), body);
  // a to-do or a link nested under something is shown in full in its own section, so stop there
  const stop = seen.has(n.id) || (seen.size && (n.section === 'todo' || n.section === 'links'));
  const kids = stop ? [] : (kidsOf.get(n.id) || []).filter(k => !inside || inside.has(k.id)).sort(byWhen);
  if (kids.length) {
    const sub = el('ul', {class: 'items nest'});
    const deeper = new Set(seen).add(n.id);
    kids.forEach(k => sub.append(itemRow(k, false, inside, deeper)));
    body.append(sub);
  }
  return row;
}
function block(title, list, withSubjects, inside) {
  const ul = el('ul', {class: 'items'});
  list.forEach(n => ul.append(itemRow(n, withSubjects, inside, new Set())));
  const h = el('h3', {text: title + ' '}); h.append(el('small', {text: String(list.length)}));
  return el('div', {class: 'card block'}, h, ul);
}
function renderNotebook() {
  const host = document.getElementById('pane-notebook');
  host.replaceChildren();
  const subject = state.scope;
  if (subject) {
    host.append(el('div', {class: 'subject'}, el('span', {text: subject}), el('a', {text: 'all subjects', on: {click: () => setScope('')}})));
    const own = DATA.nodes.find(n => n.section === 'subject' && n.title === subject);
    if (own && own.summary) host.append(el('div', {class: 'card summary'}, el('div', {class: 'label', text: 'Where things stand'}), el('div', {text: own.summary})));
    const mine = DATA.nodes.filter(n => n.tags.includes(subject) && n.section !== 'subject');
    const inside = new Set(mine.map(n => n.id));
    // top level: whatever does not sit under another item of this subject
    // (open to-dos are always listed at the top too, wherever they sit)
    const roots = mine.filter(n => n.section === 'todo' || n.section === 'links' || !(parentsOf.get(n.id) || []).some(p => inside.has(p)));
    for (const [key, title] of SECTIONS) {
      const list = roots.filter(n => n.section === key).sort(byWhen);
      if (key === 'links') list.sort((a, b) => unread(b) - unread(a));   // unread first
      else if (key !== 'todo') list.reverse();                           // to do: oldest first; the rest: newest first
      if (list.length) host.append(block(title, list, false, inside));
    }
    return;
  }
  const open = inSection('todo').sort(byWhen), toRead = inSection('links').filter(unread).sort(byWhen);
  if (!subjectNames.length) {
    host.append(el('div', {class: 'card calm'}, el('div', {class: 'big', text: 'Nothing is filed yet'}),
      el('div', {class: 'hint mono', text: "hive add '<something worth keeping>' @<tag>"}),
      el('div', {class: 'hint mono', text: "hive add <url> '<what it says>' @<tag>"}),
      el('div', {class: 'hint mono', text: "hive add '<what>' @todo @<tag>"})));
    return;
  }
  if (open.length) host.append(block('To do', open, true, null));
  if (toRead.length) host.append(block('To read', toRead, true, null));
  const table = el('table', {}), body = el('tbody', {});
  table.append(el('thead', {}, el('tr', {}, ...['Subject', 'To do', 'Unread', 'Done', 'Notes', 'Links'].map((t, i) => el('th', {text: t, class: i ? 'n' : ''})))), body);
  for (const name of subjectNames) {
    const mine = DATA.nodes.filter(n => n.tags.includes(name));
    const cell = c => el('td', {class: 'n', text: c ? String(c) : '·'});
    const count = k => cell(mine.filter(n => n.section === k).length);
    body.append(el('tr', {on: {click: () => setScope(name)}}, el('td', {}, el('span', {class: 'tag', text: '@' + name})),
      count('todo'), cell(mine.filter(unread).length), count('done'), count('notes'), count('links')));
  }
  host.append(el('div', {class: 'card block'}, el('h3', {text: 'Subjects'}), table));
}
function setTab(name) {
  state.tab = name;
  for (const t of ['act', 'notebook', 'changes']) {
    document.getElementById('tab-' + t).classList.toggle('on', t === name);
    document.getElementById('pane-' + t).classList.toggle('hide', t !== name);
  }
  if (name === 'act') renderAct();
}
document.getElementById('tab-act').addEventListener('click', () => setTab('act'));
document.getElementById('tab-notebook').addEventListener('click', () => setTab('notebook'));
document.getElementById('tab-changes').addEventListener('click', () => setTab('changes'));
function renderCounts() {
  const said = attention.length ? String(attention.length) : '';
  document.getElementById('tabcount').textContent = said;
  document.getElementById('phcount').textContent = said;
}

// ── the list of changes ──────────────────────────────────────────────────────
function diffBlock(seen, diff) {
  const box = el('div', {class: 'diff mono'}, el('div', {class: 'since', text: seen ? 'What changed since it was reviewed at ' + seen : 'What changed since it was reviewed'}));
  for (const line of diff.split('\n')) {
    if (line.startsWith('---') || line.startsWith('+++') || line.startsWith('@@')) continue;
    const kind = line.startsWith('+') ? 'a' : line.startsWith('-') ? 'd' : 'c';
    box.append(el('div', {class: 'l ' + kind, text: (kind === 'a' ? '+ ' : kind === 'd' ? '− ' : '  ') + line.slice(1)}));
  }
  return box;
}
function whoRow(id, kind, mark, text, note) {
  const n = byId.get(id);
  const row = el('li', {on: {click: ev => { ev.stopPropagation(); select(id); }}},
    badge(kind, mark, text), el('span', {class: 'name', text: n ? n.title : id}), el('span', {class: 'addr mono', text: (n && n.ref) || id}));
  return note ? el('div', {}, row, el('div', {class: 'hint who-note', text: note})) : row;
}
function renderChanges() {
  const host = document.getElementById('changes');
  host.replaceChildren();
  document.getElementById('listtitle').textContent = changes.length
    ? plural(changes.length, 'item') + ' changed — what relies on ' + (changes.length === 1 ? 'it' : 'them') + ' needs review'
    : 'Needs review';
  if (!changes.length && !otherProblems.length) {
    host.append(el('div', {class: 'card calm'}, badge('fresh', '✓', 'Nothing to review'),
      el('div', {class: 'big', text: 'Nothing changed since it was reviewed'}),
      el('div', {class: 'hint', text: depEdges.length
        ? 'None of the ' + plural(depEdges.length, 'recorded dependency', 'recorded dependencies') + ' changed since ' +
          (depEdges.length === 1 ? 'it was' : 'they were') + ' reviewed. Only recorded dependencies are checked: ' +
          'a basis nobody recorded, or a change nobody wrote down, is not seen.'
        : 'No dependencies are recorded, so nothing here can be checked. Record what a plan relies on with `hive link <plan> <item> --type depends-on`.'})));
  }
  for (const c of changes) {
    const card = el('div', {class: 'card change' + (state.focus === c.node.id ? ' on' : ''), tabindex: '0',
      on: {click: () => focusOn(state.focus === c.node.id ? null : c.node.id)}});
    card.append(el('div', {class: 'head'}, badge('changed', 'Δ', 'Changed'),
      el('span', {class: 'title', text: c.node.title}), el('span', {class: 'addr mono', text: c.node.ref || ''})));
    const desc = el('div', {class: 'desc', text: c.node.description + ' '});
    c.node.tags.forEach(t => desc.append(el('span', {class: 'tag', text: '@' + t})));
    card.append(desc);
    // Dependents that last saw different versions see different changes
    const groups = new Map();
    c.behind.forEach(e => {
      const k = e.diff.split('\n').filter(l => !l.startsWith('---') && !l.startsWith('+++')).join('\n');
      if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e);
    });
    for (const [diff, group] of groups) {
      if (diff) card.append(diffBlock(groups.size > 1 ? group.map(e => e.seen).join(', ') : '', diff));
      card.append(el('div', {class: 'sect', text: 'Needs review against this version (' + group.length + ')'}));
      const list = el('ul', {class: 'who'});
      group.forEach(e => list.append(whoRow(e.s, 'stale', '!', 'Needs review', reviewNote(e, 'last reviewed'))));
      card.append(list);
    }
    if (c.inLine.length) {
      card.append(el('div', {class: 'sect', text: 'Already reviewed against this version (' + c.inLine.length + ')'}));
      const list = el('ul', {class: 'who'});
      c.inLine.forEach(e => list.append(whoRow(e.s, 'fresh', '✓', 'Reviewed', reviewNote(e, 'reviewed'))));
      card.append(list);
    }
    if (c.further.length)
      card.append(el('div', {class: 'hint', text: plural(c.further.length, 'more item') + ' rest on those, so their basis needs review too: ' +
        c.further.map(id => byId.get(id).title).join(', ')}));
    // The command to record each review, for the items that need one
    new Set(c.behind.map(e => ((byId.get(e.s) || {}).ref || '').replace(/[\[\]]/g, '') || e.s)).forEach(r =>
      card.append(el('div', {class: 'hint mono', text: "hive review " + r + " '<what you checked>'   # after reviewing it"})));
    host.append(card);
  }
  if (otherProblems.length) {
    const card = el('div', {class: 'card change'}, el('div', {class: 'head'}, badge('other', '?', 'Needs a look')),
      el('div', {class: 'desc', text: 'Dependencies that cannot be checked.'}));
    const list = el('ul', {class: 'who'});
    otherProblems.forEach(e => list.append(el('li', {on: {click: () => select(e.s)}},
      el('span', {class: 'name', text: byId.get(e.s).title}),
      el('span', {class: 'addr mono', text: (STATE_WORDS[e.state] || e.state) + ': ' + e.t}))));
    card.append(list); host.append(card);
  }
  if (unsourced.length) {
    const card = el('div', {class: 'card change'}, el('div', {class: 'head'}, badge('other', '!', 'No source')),
      el('div', {class: 'desc', text: 'Nothing recorded backs these, so Hive cannot tell whether they were ever right.'}));
    const list = el('ul', {class: 'who'});
    unsourced.forEach(n => list.append(el('li', {on: {click: ev => { ev.stopPropagation(); select(n.id); }}},
      el('span', {class: 'name', text: n.title}), el('span', {class: 'addr', text: n.unsourced}),
      el('span', {class: 'addr mono', text: n.ref}))));
    card.append(list);
    card.append(el('div', {class: 'hint mono', text: "hive edit <item> --evidence '<how you know>'"}));
    host.append(card);
  }
}
const STATE_WORDS = {fresh: 'unchanged', stale: 'changed', unpinned: 'not reviewed', missing: 'missing', unreachable: 'unreachable', replaced: 'replaced'};
function reviewNote(e, lead) {
  if (!e.reviewed && !e.by) return '';
  return lead + (e.reviewed ? ' ' + e.reviewed : '') + (e.by ? ' by ' + e.by : '') + (e.evidence ? ': ' + e.evidence : '');
}

// ── the map ──────────────────────────────────────────────────────────────────
// Where you are, as a brain map: the item in the middle; what it sits under above;
// what sits under it below; what it relies on to the left; what relies on it, and
// what it links to, to the right. Click a card to go there: the cards travel to
// their new places, so you can see where you went. Everything has a parent, so up
// always leads to a subject, and from a subject to the whole hive.
const KIND_LABEL = {subject: 'Subject', link: 'Link', note: 'Note', todo: 'To do', project: 'Project', home: 'Hive'};
const home = {id: '', title: 'Your hive', description: '', section: 'home', kind: 'home', tags: [], ref: '', content: '', when: '', files: []};
const nodeOf = id => (id === '' ? home : byId.get(id));
const ORDER = {todo: 0, links: 1, notes: 2, other: 3, done: 4};
function glyph(n) {
  if (n.kind === 'home') return '⌂';
  if (n.external) return '⇱';
  return {subject: '@', todo: '○', done: '✓', links: '↗'}[n.section] || (n.kind === 'project' ? '▣' : '¶');
}
function sortKids(list) {
  return list.slice().sort((a, b) => ((ORDER[a.section] ?? 5) - (ORDER[b.section] ?? 5)) || (unread(b) - unread(a)) ||
    (a.section === 'todo' ? byWhen(a, b) : byWhen(b, a)));
}
function holds(name) {   // what a subject holds, in words
  const mine = DATA.nodes.filter(n => n.tags.includes(name) && n.section !== 'subject');
  const c = s => mine.filter(n => n.section === s).length;
  const parts = [[c('todo'), 'to do'], [mine.filter(unread).length, 'unread'], [c('notes'), 'note'], [c('links'), 'link'], [c('done'), 'done']];
  return parts.filter(([k]) => k).map(([k, w]) => (w === 'note' || w === 'link') ? plural(k, w) : k + ' ' + w).join(' · ') || 'nothing yet';
}
function around(id) {
  const n = nodeOf(id);
  if (id === '') return {n, parents: [], kids: [...subjectNodes, ...sortKids(loose)], relies: [], reliedBy: [], linked: []};
  const parents = (parentsOf.get(id) || []).map(p => byId.get(p)).filter(Boolean);
  if (!parents.length && !n.external) parents.push(home);
  const other = id2 => byId.get(id2);
  return {
    n, parents,
    kids: sortKids(kidsOf.get(id) || []),
    relies: depEdges.filter(e => e.s === id && byId.has(e.t)).map(e => ({node: other(e.t), edge: e})),
    reliedBy: depEdges.filter(e => e.t === id && byId.has(e.s)).map(e => ({node: other(e.s), edge: e})),
    linked: edges.filter(e => e.rel !== 'part-of' && e.rel !== 'depends-on' && (e.s === id || e.t === id))
      .map(e => ({node: other(e.s === id ? e.t : e.s), edge: e})).filter(x => x.node),
  };
}
function ancestry(id) {   // the way up: the hive › a subject › … › the item
  const chain = [], seen = new Set();
  let at = id;
  while (at !== '' && at !== undefined && !seen.has(at)) {
    seen.add(at); chain.unshift(at);
    const n = byId.get(at), up = parentsOf.get(at) || [];
    at = up.length ? up[0] : (n && n.external ? undefined : '');
  }
  if (at === '') chain.unshift('');
  return chain;
}

// What a card says about state: words and a mark, never colour alone
function chip(kind, text) { return el('span', {class: 'chip ' + kind, text}); }
function stateChips(n, brief) {
  const out = [];
  if (n.stale) out.push(chip('stale', '! Needs review'));
  else if (n.upstream) out.push(chip('warn', '! Basis needs review'));
  if (n.changed) out.push(chip('changed', 'Δ Changed'));
  if (unread(n)) out.push(chip('warn', '! Unread'));
  if (n.unsourced) out.push(chip('warn', '! No source'));
  if (!brief && n.section === 'todo') out.push(chip('', '○ To do'));
  if (!brief && n.section === 'done') out.push(chip('fresh', '✓ Done'));
  return out;
}
const when = e => (e.reviewed ? ' ' + e.reviewed : '') + (e.by ? ' by ' + e.by : '');
function depChip(e, side) {
  if (side === 'left') {   // the item in the middle relies on this one
    if (e.state === 'fresh') return chip('fresh', '✓ Unchanged since reviewed' + when(e));
    if (e.state === 'stale') return chip('stale', '✗ Changed since reviewed' + when(e));
  } else {                 // this one relies on the item in the middle
    if (e.state === 'fresh') return chip('fresh', '✓ Reviewed against it' + when(e));
    if (e.state === 'stale') return chip('stale', '! Needs review against it');
  }
  return chip('warn', '? ' + (STATE_WORDS[e.state] || e.state));
}
function fillCard(c, n, role, rel) {
  c.dataset.role = role;
  c.className = 'bc ' + role + (n.stale ? ' stale' : '') + (n.external ? ' external' : '') +
    (n.kind === 'home' || n.section === 'subject' ? ' hub' : '');
  const below = n.id === '' ? subjectNodes.length : (kidsOf.get(n.id) || []).length;
  const files = n.files && n.files.length ? plural(n.files.length, 'file') : '';
  const parts = [el('div', {class: 't'}, el('span', {class: 'g', text: glyph(n)}), n.title)];
  if (role === 'center') {
    const items = DATA.nodes.filter(x => x.section !== 'subject' && !x.external).length;
    const desc = n.id === '' ? plural(items, 'item') + ' under ' + plural(subjectNodes.length, 'subject')
      : n.section === 'subject' ? (n.summary ? n.summary.split('\n')[0] : holds(n.title))
      : (n.description && n.description !== n.title ? n.description : '');
    if (desc) parts.push(el('div', {class: 'd', text: desc}));
    if (n.result) parts.push(el('div', {class: 'res', text: '→ ' + n.result}));
    const meta = n.id === '' ? DATA.path
      : [KIND_LABEL[n.kind], n.ref, n.when, n.agent ? 'by ' + (n.by || 'agent') : '', files].filter(Boolean).join(' · ');
    parts.push(el('div', {class: 'm mono', text: meta}));
    if (n.section !== 'subject' && n.tags.length) {
      const tags = el('div', {class: 'm'}); n.tags.forEach(t => tags.append(el('span', {class: 'tag', text: '@' + t}))); parts.push(tags);
    }
    const chips = n.id === '' ? [
      staleIds.size ? chip('stale', '! ' + staleIds.size + ' need' + (staleIds.size === 1 ? 's' : '') + ' review') : null,
      inSection('todo').length ? chip('', '○ ' + inSection('todo').length + ' to do') : null,
      unreadCount ? chip('warn', '! ' + unreadCount + ' unread') : null,
      unsourced.length ? chip('warn', '! ' + unsourced.length + ' with no source') : null,
    ].filter(Boolean) : stateChips(n, false);
    if (chips.length) parts.push(el('div', {class: 'chips'}, ...chips));
  } else {
    const meta = n.id === '' ? plural(subjectNodes.length, 'subject')
      : n.section === 'subject' ? holds(n.title)
      : [n.external ? 'in another hive' : n.ref, below ? below + ' under it' : '', files].filter(Boolean).join(' · ');
    parts.push(el('div', {class: 'm mono', text: meta}));
    const chips = [];
    const dep = rel && rel.rel === 'depends-on' && (role === 'left' || role === 'right');
    if (dep) chips.push(depChip(rel, role));
    if (rel && role === 'link') chips.push(chip('', rel.rel));
    // the dependency's own chip already says it: changed (on the left), needs review (on the right)
    const said = dep && rel.state === 'stale' ? (role === 'left' ? 'Δ Changed' : '! Needs review') : '';
    chips.push(...stateChips(n, true).filter(c => c.textContent !== said));
    if (chips.length) parts.push(el('div', {class: 'chips'}, ...chips));
  }
  c.replaceChildren(...parts);
  c.setAttribute('aria-label', (role === 'center' ? 'You are on: ' : 'Go to: ') + n.title);
  c._go = role === 'center' ? null : () => go(n.id, c);
}

const brain = document.getElementById('brain'), wireLayer = document.getElementById('wirelayer');
const live = new Map(), heads = new Map(), wires = new Map(), trail = [];
const KID_CAP = 12;
let current = null, expanded = false, plan = [], mode = 'brain';
function newCard(key) {
  const c = el('div', {class: 'bc', tabindex: '0', role: 'button'});
  c.addEventListener('click', () => c._go && c._go());
  c.addEventListener('keydown', ev => { if ((ev.key === 'Enter' || ev.key === ' ') && c._go) { ev.preventDefault(); c._go(); } });
  c.addEventListener('pointerenter', () => { const w = wires.get(key); if (w) w.classList.add('hot'); });
  c.addEventListener('pointerleave', () => { const w = wires.get(key); if (w) w.classList.remove('hot'); });
  brain.append(c);
  return c;
}
function heading(key, text, x, y, width) {
  let h = heads.get(key);
  if (!h) {
    h = el('div', {class: 'bh'}); heads.set(key, h); brain.append(h);
    h.style.transition = 'none'; h.style.transform = `translate(${x}px,${y}px)`; h.style.opacity = 0; h.offsetWidth; h.style.transition = '';
  }
  h.textContent = text; h.style.width = width + 'px'; h.style.transform = `translate(${x}px,${y}px)`; h.style.opacity = 1; h._used = true;
}
function sizes(W) {
  const P = 14;
  if (W < 700) { const full = W - 2 * P; return {wide: false, center: full, side: full, parent: Math.min(280, full), kid: Math.min(210, full)}; }
  const center = Math.min(380, Math.round(W * 0.37));
  const side = Math.max(160, Math.min(240, Math.floor((W - center - 2 * 56 - 2 * P) / 2)));
  return {wide: true, center, side, parent: 250, kid: W >= 960 ? 200 : 180};
}

// Lay the cards out, then move them there. `origin` is where a click came from:
// new cards grow out of it, so the eye follows the move.
function render(origin, animate = true) {
  const a = around(current), W = brain.clientWidth || 800, S = sizes(W), P = 14, GY = 46, HEAD = 22, GAP = 10;
  const want = [], seen = new Set();
  const add = (n, role, rel) => { if (n && !seen.has(n.id)) { seen.add(n.id); want.push({key: n.id, n, role, rel}); } };
  add(a.n, 'center');
  a.parents.forEach(p => add(p, 'parent'));
  a.relies.forEach(x => add(x.node, 'left', x.edge));
  a.reliedBy.forEach(x => add(x.node, 'right', x.edge));
  a.linked.forEach(x => add(x.node, 'link', x.edge));
  const kids = a.kids.filter(k => !seen.has(k.id));
  const cut = !expanded && kids.length > KID_CAP;
  (cut ? kids.slice(0, KID_CAP - 1) : kids).forEach(k => add(k, 'kid'));
  if (cut) want.push({key: '\u0000more', role: 'kid', more: kids.length - KID_CAP + 1});

  // keep the cards still shown (they travel), add the new ones, let the rest go
  const keep = new Set(want.map(w => w.key));
  for (const [key, c] of live) if (!keep.has(key)) {
    live.delete(key); c.style.opacity = 0; c.style.pointerEvents = 'none'; c._go = null; setTimeout(() => c.remove(), 400);
  }
  for (const w of want) {
    w.fresh = !live.has(w.key);
    if (w.fresh) live.set(w.key, newCard(w.key));
    const c = w.c = live.get(w.key);
    c.style.pointerEvents = '';
    if (w.more) {
      c.className = 'bc kid more'; c.replaceChildren(el('span', {text: '+' + w.more + ' more · show all'}));
      c.setAttribute('aria-label', 'Show ' + w.more + ' more'); c._go = () => { expanded = true; render(c._box); };
    } else fillCard(c, w.n, w.role, w.rel);
    w.w = w.role === 'center' ? S.center : w.role === 'parent' ? S.parent : w.role === 'kid' ? S.kid : S.side;
    c.style.width = w.w + 'px';
  }
  want.forEach(w => { w.h = w.c.offsetHeight; });

  heads.forEach(h => { h._used = false; });
  const group = r => want.filter(w => w.role === r);
  let y = P;
  const parents = group('parent');
  if (parents.length) {
    const rowW = parents.length * S.parent + (parents.length - 1) * GAP;
    let x = (W - rowW) / 2;
    heading('up', 'Sits under', x, y, rowW); y += HEAD;
    parents.forEach(w => { w.x = x; w.y = y; x += S.parent + GAP; });
    y += Math.max(...parents.map(w => w.h)) + GY;
  }
  const center = want[0];
  center.x = (W - S.center) / 2; center.y = y;
  let bottom = y + center.h;
  const column = (groups, x, top) => {
    let yy = top;
    for (const [key, label, list] of groups) {
      if (!list.length) continue;
      heading(key, label, x, yy, S.side); yy += HEAD;
      list.forEach(w => { w.x = x; w.y = yy; yy += w.h + GAP; });
      yy += 10;
    }
    return yy - 10 - GAP;
  };
  const leftGroups = [['relies', 'Relies on', group('left')]];
  const rightGroups = [['reliedby', 'Relied on by', group('right')], ['linked', 'Linked', group('link')]];
  if (S.wide) bottom = Math.max(bottom, column(leftGroups, P, y), column(rightGroups, W - P - S.side, y));
  else if (want.some(w => ['left', 'right', 'link'].includes(w.role))) bottom = column([...leftGroups, ...rightGroups], P, bottom + GY);
  const shown = group('kid');
  if (shown.length) {
    y = bottom + GY;
    const cols = Math.max(1, Math.floor((W - 2 * P + GAP) / (S.kid + GAP)));
    const gridW = Math.min(cols, shown.length) * (S.kid + GAP) - GAP, x0 = (W - gridW) / 2;
    heading('down', (current === '' ? 'Subjects' : 'Under it') + ' · ' + kids.length, x0, y, gridW); y += HEAD;
    for (let i = 0; i < shown.length; i += cols) {
      const row = shown.slice(i, i + cols);
      row.forEach((w, j) => { w.x = x0 + j * (S.kid + GAP); w.y = y; w.row = i / cols; });
      y += Math.max(...row.map(w => w.h)) + GAP;
    }
    bottom = y - GAP;
  }
  heads.forEach(h => { if (!h._used) h.style.opacity = 0; });
  brain.style.height = (bottom + P) + 'px';

  for (const w of want) {
    const c = w.c;
    if (w.fresh || !animate) {
      c.style.transition = 'none';
      const from = w.fresh && animate && origin
        ? {x: origin.x + origin.w / 2 - w.w / 2, y: origin.y + origin.h / 2 - w.h / 2} : {x: w.x, y: w.y};
      c.style.transform = `translate(${from.x}px,${from.y}px)` + (w.fresh && animate ? ' scale(.92)' : '');
      c.style.opacity = w.fresh && animate ? 0 : 1;
      c.offsetWidth;   // start from there before the transition takes over
      c.style.transition = '';
    }
    c.style.transform = `translate(${w.x}px,${w.y}px)`;
    c.style.opacity = 1;
    c._box = {x: w.x, y: w.y, w: w.w, h: w.h};
  }
  plan = want;
  traceWires(animate ? 560 : 0);
}

// The wires follow the cards while they move
function boxOf(c) {
  const b = c.getBoundingClientRect(), o = brain.getBoundingClientRect();
  return {x: b.left - o.left, y: b.top - o.top, w: b.width, h: b.height};
}
const curve = (x1, y1, x2, y2, vertical) => {
  if (vertical) { const m = (y2 - y1) / 2; return `M${x1} ${y1}C${x1} ${y1 + m} ${x2} ${y2 - m} ${x2} ${y2}`; }
  const m = (x2 - x1) / 2; return `M${x1} ${y1}C${x1 + m} ${y1} ${x2 - m} ${y2} ${x2} ${y2}`;
};
function drawWires() {
  if (!plan.length || mode !== 'brain') return;
  const C = boxOf(plan[0].c), cx = C.x + C.w / 2, cy = C.y + C.h / 2, drawn = new Set();
  for (const w of plan.slice(1)) {
    if (w.more || (w.role === 'kid' && w.row)) continue;
    drawn.add(w.key);
    const B = boxOf(w.c), dep = w.rel && w.rel.rel === 'depends-on';
    const bad = dep && w.rel.state && w.rel.state !== 'fresh';
    let d;
    if (w.role === 'parent') d = curve(cx, C.y, B.x + B.w / 2, B.y + B.h, true);
    else if (w.role === 'kid') d = curve(cx, C.y + C.h, B.x + B.w / 2, B.y, true);
    else if (B.x + B.w <= C.x) d = curve(C.x, cy, B.x + B.w, B.y + B.h / 2, false);          // to the left: the middle relies on it
    else if (B.x >= C.x + C.w) d = w.role === 'right'
      ? curve(B.x, B.y + B.h / 2, C.x + C.w, cy, false)                                        // it relies on the middle
      : curve(C.x + C.w, cy, B.x, B.y + B.h / 2, false);
    else d = w.role === 'right' ? curve(B.x + B.w / 2, B.y, cx, C.y + C.h, true) : curve(cx, C.y + C.h, B.x + B.w / 2, B.y, true);
    let path = wires.get(w.key);
    if (!path) { path = sv('path', {}); wires.set(w.key, path); wireLayer.append(path); }
    path.setAttribute('class', 'wire' + (dep ? ' dep' : w.role === 'link' ? ' other' : '') + (bad ? ' stale' : ''));
    if (dep) path.setAttribute('marker-end', bad ? 'url(#mk-stale)' : 'url(#mk)'); else path.removeAttribute('marker-end');
    path.setAttribute('d', d);
  }
  for (const [key, path] of wires) if (!drawn.has(key)) { path.remove(); wires.delete(key); }
}
let traceUntil = 0;
function traceWires(ms) {
  const start = !traceUntil;
  traceUntil = Math.max(traceUntil, performance.now() + ms);
  if (!start) return;
  const frame = () => {
    drawWires();
    if (performance.now() < traceUntil) requestAnimationFrame(frame); else { traceUntil = 0; drawWires(); }
  };
  requestAnimationFrame(frame);
}

function crumbs() {
  const nav = document.getElementById('crumbs');
  nav.replaceChildren();
  const chain = ancestry(current);
  chain.forEach((id, i) => {
    const n = nodeOf(id), last = i === chain.length - 1;
    if (i) nav.append(el('span', {class: 'sep', text: '›'}));
    const label = n.section === 'subject' ? '@' + n.title : n.title;
    nav.append(last ? el('span', {class: 'crumb here', text: label, title: n.title})
                    : el('button', {class: 'crumb', text: label, title: n.title, on: {click: () => go(id)}}));
  });
}
function go(id, from, remember = true) {
  if (nodeOf(id) === undefined) return;
  if (mode !== 'brain') setMode('brain', false);
  if (remember && current !== null && current !== id) trail.push(current);
  const origin = from && from._box ? from._box : null, first = current === null;
  current = id; expanded = false;
  render(origin, !first);
  crumbs();
  document.getElementById('back').disabled = !trail.length;
  detail(id !== '' && byId.get(id).section !== 'subject' ? id : null);
  markChanges();
  renderAct();
  try { history.replaceState(null, '', id ? '#node=' + encodeURIComponent(id) : location.pathname); } catch (e) { /* a file: page may refuse */ }
}
function back() { if (trail.length) go(trail.pop(), null, false); }
document.getElementById('back').addEventListener('click', back);
addEventListener('keydown', ev => {
  if (ev.key === 'Escape' && mode === 'brain' && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) back();
});

// On a phone the map, the notebook and what needs review are three tabs; the map fills the screen
const phone = matchMedia('(max-width: 700px)');
function setPhone(tab) {
  state.phone = tab;
  for (const t of ['map', 'act', 'notebook', 'review']) {
    document.body.classList.toggle('ph-' + t, t === tab);
    document.getElementById('ph-' + t).classList.toggle('on', t === tab);
  }
  if (tab === 'notebook') setTab('notebook'); else if (tab === 'review') setTab('changes'); else if (tab === 'act') setTab('act');
  if (tab === 'map') {   // laid out again for the room it now has
    if (mode === 'brain' && current !== null) render(null, false); else if (mode === 'hive') showLayout();
  }
  scrollTo(0, 0);
}
for (const t of ['map', 'act', 'notebook', 'review']) document.getElementById('ph-' + t).addEventListener('click', () => setPhone(t));
// The notebook and the list of changes open things here (on a phone, on the map's tab)
function select(id) { state.focus = null; if (phone.matches && state.phone !== 'map') setPhone('map'); go(id); }
function focusOn(id) { state.focus = id; if (id) { if (phone.matches && state.phone !== 'map') setPhone('map'); go(id); } else markChanges(); }
function markChanges() {
  document.querySelectorAll('.change').forEach((c, i) => c.classList.toggle('on', !!changes[i] && changes[i].node.id === state.focus));
}
function setScope(tag) {
  state.scope = tag; renderNotebook();
  const s = subjectNodes.find(n => n.title === tag);
  go(s ? s.id : '');
}

// Go to: any item by a few words of its title
const datalist = document.getElementById('names');
function renderNames() { datalist.replaceChildren(...names.map(([label]) => el('option', {value: label}))); }
const qBox = document.getElementById('q');
function lookup(text) {
  const v = text.trim().toLowerCase();
  if (!v) return null;
  const hit = names.find(([label]) => label.toLowerCase() === v) ||
    names.find(([label]) => label.toLowerCase().startsWith(v)) || names.find(([label]) => label.toLowerCase().includes(v));
  return hit ? hit[1] : null;
}
qBox.addEventListener('change', () => {
  const id = lookup(qBox.value);
  if (id === null) return;
  qBox.value = ''; qBox.blur(); hiveQuery('');
  if (mode === 'hive' && id !== '') { selectHive(id); centerOn(id); } else go(id);
});
qBox.addEventListener('input', () => { if (mode === 'hive') hiveQuery(qBox.value); });

// ── the whole hive ───────────────────────────────────────────────────────────
// Every item at once, drawn with Cytoscape.js (served with the page: /static/). Two layouts of
// the same graph: Live, a force-directed layout (fcose) that spreads each subject's tree and
// pushes leaves apart, and Mind maps, each subject as a tree (breadthfirst). A subject's area is
// a bubble set: an outline around its items only, bending around everything else. What an item
// is gives its colour and shape; what is wrong with it, a ring and a badge. Click an item to
// light up what it connects to; double-click it to open it on the map.
const cyBox = document.getElementById('graph');
const circle = r => `M${-r} 0a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
const square = r => `M${-r} ${-r}h${2 * r}v${2 * r}h${-2 * r}z`;
const check = r => `M${-r} ${r * 0.05}L${-r * 0.3} ${r * 0.75}L${r} ${-r * 0.7}`;
const cross = r => `M${-r * 0.8} ${-r * 0.8}L${r * 0.8} ${r * 0.8}M${r * 0.8} ${-r * 0.8}L${-r * 0.8} ${r * 0.8}`;
const rounded = r => `M${-r} ${-r + 3}a3 3 0 0 1 3 -3h${2 * r - 6}a3 3 0 0 1 3 3v${2 * r - 6}a3 3 0 0 1 -3 3h${-(2 * r - 6)}a3 3 0 0 1 -3 -3z`;
// The shape each look is drawn with in the legend: a to-do is a circle while open, a check once done, a cross at a dead end
const SHAPE_OF = {subject: circle, note: square, todo: circle, done: check, dead: cross, link: circle, unread: circle, project: rounded};
// What an item is, as it is drawn: its colour and its mark
function looks(n) {
  if (n.section === 'subject') return 'subject';
  if (n.kind === 'project') return 'project';
  if (n.section === 'links' || n.kind === 'link') return n.external || !unread(n) ? 'link' : 'unread';
  if (n.section === 'todo') return 'todo';
  if (n.section === 'done') return n.dead_end ? 'dead' : 'done';
  return 'note';
}
const STATE = n => (n.stale ? ' stale' : '') + (n.changed ? ' changed' : '') + (n.upstream ? ' upstream' : '');
// The things to know about an item, each a badge: needs review, changed, no source, pinned
const badgesOf = n => n.section === 'subject' ? [] : [n.stale ? ['stale', '!'] : n.changed ? ['changed', 'Δ'] : null,
  n.unsourced ? ['nosrc', '?'] : null, n.pinned ? ['pin', '★'] : null].filter(Boolean);
// The legend's small drawings: a ring for what is wrong, a badge for each thing to know
function decorate(g, n, r) {
  if (n.stale || n.changed || n.upstream) g.append(sv('path', {class: 'ring', d: circle(r * 1.35 + 2.5)}));
  badgesOf(n).forEach(([cls, txt], i) => {
    const [sx, sy] = [[1, -1], [1, 1], [-1, -1], [-1, 1]][i], cx = sx * r * 0.95, cy = sy * r * 0.95;
    g.append(sv('circle', {class: 'badge-dot ' + cls, cx, cy, r: 4.2}));
    const t = sv('text', {class: 'badge-txt', x: cx, y: cy}); t.textContent = txt; g.append(t);
  });
}
const hv = {q: ''};
let cy = null, bubbles = null, cyRun = null;
// The subject an item belongs to on the drawing: the one at the top of its parents, skipping a
// subject left out. An item can carry several subjects, but it sits in one tree, and one area.
function rootSubject(n) {
  if (!rootOf.has(n.id)) {
    let at = n.id, found = null;
    const seen = new Set();
    while (at && !seen.has(at)) {
      seen.add(at);
      const x = byId.get(at);
      if (x && x.section === 'subject' && !hiddenTags.has(x.title)) { found = x.title; break; }
      const ups = parentsOf.get(at) || [];
      at = ups.find(p => !hiddenSubject(p)) ?? ups[0];
    }
    rootOf.set(n.id, found || n.tags.find(t => !hiddenTags.has(t)) || null);
  }
  return rootOf.get(n.id);
}
const cssOf = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const svgUri = body => 'data:image/svg+xml;utf8,' +
  encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="-16 -16 32 32">${body}</svg>`);
// What is drawn over an item's shape: its mark (@ ↗ • ✓ ✗) and its badges, as one picture
function iconOf(n, look) {
  const parts = [], font = 'font-family="system-ui,-apple-system,sans-serif" text-anchor="middle" dominant-baseline="central"';
  const mark = {subject: ['@', cssOf('--surface')], link: ['↗', '#fff'], unread: ['•', cssOf('--k-link')]}[look];
  if (mark) parts.push(`<text ${font} font-size="${look === 'subject' ? 12 : 11}" font-weight="700" fill="${mark[1]}">${mark[0]}</text>`);
  if (look === 'done') parts.push(`<path d="M-8 0.5L-2.5 6L8 -6" fill="none" stroke="${cssOf('--k-done')}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>`);
  if (look === 'dead') parts.push(`<path d="M-6.5 -6.5L6.5 6.5M6.5 -6.5L-6.5 6.5" fill="none" stroke="${cssOf('--k-dead')}" stroke-width="3.2" stroke-linecap="round"/>`);
  const colour = {stale: '--stale', changed: '--changed', nosrc: '--s-nosrc', pin: '--s-pin'};
  badgesOf(n).forEach(([cls, txt], i) => {
    const [sx, sy] = [[1, -1], [1, 1], [-1, -1], [-1, 1]][i], x = sx * 10.5, y = sy * 10.5;
    parts.push(`<circle cx="${x}" cy="${y}" r="5" fill="${cssOf(colour[cls])}" stroke="${cssOf('--surface')}" stroke-width="1.2"/>`,
               `<text x="${x}" y="${y}" ${font} font-size="7" font-weight="800" fill="#fff">${txt}</text>`);
  });
  return parts.length ? svgUri(parts.join('')) : 'none';
}
const cut = (t, k) => (t.length > k ? t.slice(0, k - 1).trimEnd() + '…' : t);
// A colour for each subject, kept whatever else is shown or hidden
// (no red, magenta or pink: those are a to-do still open and what needs review)
const TOPIC = ['#2563eb', '#d97706', '#0d9488', '#65a30d', '#7c3aed', '#0891b2', '#ca8a04', '#4f46e5', '#059669', '#ea580c', '#0284c7', '#57534e'];
function topicColour(name) {   // its place among every subject, shown or hidden: two never share one until there are 12
  const i = subjectNodes.findIndex(n => n.title === name);
  return i < 0 ? cssOf('--muted') : TOPIC[i % TOPIC.length];
}
const tint = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, '0');
// The graph Cytoscape draws: the items the tags shown pick, and the links between them
function elementsOf() {
  const shown = DATA.nodes.filter(shownInHive), ids = new Set(shown.map(n => n.id));
  const nodes = shown.map(n => {
    const look = looks(n);
    const inside = look === 'subject' && !isTopic(n.title) ? sectionOf(n.title) : '';
    return {group: 'nodes', data: {id: n.id, label: look === 'subject' ? n.title : cut(n.title, 30), icon: iconOf(n, look),
                                   topic: topicColour(look === 'subject' ? inside || n.title : homeOf(n))},
            classes: look + (inside ? ' nested' : '') + STATE(n) + (n.external ? ' external' : '')};
  });
  const seen = new Set(), lines = [];
  const hubId = new Map(shown.filter(n => n.section === 'subject').map(n => [n.title, n.id]));
  const hang = (child, title) => {   // a line from what hangs to the hub it hangs from
    const to = hubId.get(title), id = child + '\u0000' + to + '\u0000part-of';
    if (to && to !== child && !seen.has(id)) {
      seen.add(id);
      lines.push({group: 'edges', data: {id, source: child, target: to, rel: 'part-of'}, classes: 'tree'});
    }
  };
  for (const n of shown) {
    if (n.section === 'subject') { const inside = sectionOf(n.title); if (inside && !isTopic(n.title)) hang(n.id, inside); }
    else if (!n.external && (parentsOf.get(n.id) || []).some(p => (byId.get(p) || {}).section === 'subject')) hang(n.id, hubOf(n));
  }
  for (const e of edges) {
    const id = e.s + '\u0000' + e.t + '\u0000' + e.rel;
    if (e.s === e.t || !ids.has(e.s) || !ids.has(e.t) || seen.has(id)) continue;
    const to = byId.get(e.t);
    if (e.rel === 'part-of' && to && to.section === 'subject') continue;   // under a subject: drawn above, from its hub
    seen.add(id);
    const kind = e.rel === 'part-of' ? 'tree' : e.rel === 'depends-on' ? 'dep' : e.rel === 'evidence' ? 'evidence' : 'other';
    lines.push({group: 'edges', data: {id, source: e.s, target: e.t, rel: e.rel},
                classes: kind + (e.rel === 'depends-on' && e.state && e.state !== 'fresh' ? ' stale' : '')});
  }
  return [...nodes, ...lines];
}
function cyStyle() {
  const c = cssOf, ink = c('--ink'), muted = c('--muted');
  const ring = (colour, w = 3) => ({'outline-width': w, 'outline-color': colour, 'outline-offset': 2, 'outline-opacity': 1});
  return [
    {selector: 'node', style: {width: 16, height: 16, 'background-color': c('--surface'), 'border-width': 0, label: 'data(label)',
      'font-size': 11, 'font-family': 'system-ui, -apple-system, "Segoe UI", sans-serif', color: c('--ink-2'),
      'text-valign': 'bottom', 'text-margin-y': 4, 'text-background-color': c('--plane'), 'text-background-opacity': 0.85,
      'text-background-padding': 1, 'text-background-shape': 'roundrectangle', 'min-zoomed-font-size': 7,
      'background-image': 'data(icon)', 'background-width': 32, 'background-height': 32, 'background-clip': 'none',
      'background-image-containment': 'over', 'bounds-expansion': 10, 'overlay-opacity': 0}},
    {selector: 'node[icon = "none"]', style: {'background-image': 'none'}},
    {selector: 'node.subject', style: {width: 26, height: 26, 'background-color': 'data(topic)', 'font-size': 15, 'font-weight': 700,
      color: 'data(topic)', 'text-valign': 'top', 'text-margin-y': -6, 'min-zoomed-font-size': 3, 'text-background-opacity': 0.85}},
    {selector: 'node.subject.nested', style: {width: 18, height: 18, 'font-size': 12, 'text-margin-y': -4, 'background-opacity': 0.75}},
    {selector: 'node.note', style: {shape: 'rectangle', 'background-color': c('--k-note')}},
    {selector: 'node.todo', style: {'border-width': 3, 'border-color': c('--k-todo')}},
    {selector: 'node.done, node.dead', style: {'background-opacity': 0, color: muted}},
    {selector: 'node.link', style: {'background-color': c('--k-link')}},
    {selector: 'node.unread', style: {'border-width': 2.5, 'border-color': c('--k-link')}},
    {selector: 'node.project', style: {shape: 'round-rectangle', 'background-color': c('--k-project')}},
    {selector: 'node.external', style: {'background-opacity': 0.35, 'border-width': 1.5, 'border-style': 'dashed', 'border-color': muted}},
    {selector: 'node.upstream', style: ring(c('--warning'))},
    {selector: 'node.changed', style: {...ring(c('--changed')), color: c('--changed'), 'font-weight': 600}},
    {selector: 'node.stale', style: {...ring(c('--stale'), 3.5), color: c('--stale'), 'font-weight': 600}},
    {selector: 'edge', style: {width: 1.2, 'line-color': c('--axis'), 'curve-style': 'straight', opacity: 0.9}},
    // the links across the tree, faint until an item that has them is pointed at or selected
    {selector: 'edge.dep', style: {'line-color': c('--dep'), opacity: 0.12, 'target-arrow-shape': 'triangle',
      'target-arrow-color': c('--dep'), 'arrow-scale': 0.8}},
    {selector: 'edge.other', style: {'line-color': c('--k-link'), 'line-style': 'dashed', 'line-dash-pattern': [4, 4], opacity: 0.1}},
    {selector: 'edge.evidence', style: {'line-color': muted, 'line-style': 'dotted', opacity: 0.1}},
    {selector: 'edge.stale', style: {'line-color': c('--stale'), 'target-arrow-color': c('--stale'), width: 2.4, opacity: 1}},
    {selector: '.faded', style: {opacity: 0.14}},
    {selector: 'edge.hot', style: {'line-color': ink, 'target-arrow-color': ink, width: 2.2, opacity: 1}},
    {selector: 'node.sel', style: {'underlay-color': ink, 'underlay-opacity': 0.12, 'underlay-padding': 9, 'underlay-shape': 'ellipse'}},
  ];
}
// Each subject's area: an outline around its items, avoiding every other item. One set of
// outlines per drawing, cleared before it is drawn again; drawn once a layout has settled,
// not on every frame of it, and around the marks and lines only, not their names
function clearAreas() { if (bubbles) for (const path of bubbles.getPaths()) bubbles.removePath(path); }
function drawAreas() {
  if (!cy) return;
  if (!bubbles) bubbles = cy.bubbleSets({throttle: 120});
  clearAreas();
  const wanted = subjectNodes.filter(s => !hiddenTags.has(s.title) &&
    (isTopic(s.title) || (sectionOf(s.title) && shownInHive(s)) || outlinedTags.has(s.title)));
  for (const s of wanted) {
    // every item carrying the tag: an item with several is in several areas, which overlap there
    const mine = cy.nodes().filter(x => {
      const n = byId.get(x.id());
      return !!n && (n === s || (!n.external && (n.tags.includes(s.title) || homeOf(n) === s.title)));
    });
    if (!mine.length) continue;
    const inside = !isTopic(s.title) && sectionOf(s.title), colour = topicColour(inside || s.title), topic = isTopic(s.title);
    bubbles.addPath(mine, mine.edgesWith(mine).filter('.tree'), cy.nodes().not(mine), {
      style: topic ? {fill: tint(colour, 0.1), stroke: tint(colour, 0.5), strokeWidth: '1.2'}
        : inside ? {fill: tint(colour, 0.1), stroke: tint(colour, 0.55), strokeWidth: '1', strokeDasharray: '3 3'}   // a section inside its topic
        : {fill: 'none', stroke: colour, strokeWidth: '1.6', strokeDasharray: '5 4'},   // a section across topics: an outline
      includeLabels: false,
      // routed around the items in the way, so a topic spread out is still one area (without it, none is drawn)
      virtualEdges: true, nodeR0: 12, nodeR1: 34, edgeR0: 6, edgeR1: 14, morphBuffer: 8, pixelGroup: 6, interactive: false});
  }
}
// What is lit: the selected item and what it connects to, or what matches the search
let pointed = null;   // the item under the pointer: lit like the selection while it is there
function lightHive() {
  if (!cy) return;
  const at = pointed || state.hiveSel;
  const sel = at ? cy.getElementById(at) : cy.collection();
  cy.batch(() => {
    cy.elements().removeClass('faded hot sel');
    if (sel.nonempty()) {
      sel.addClass('sel');
      cy.elements().not(sel.closedNeighborhood()).addClass('faded');
      sel.connectedEdges().addClass('hot');
    } else if (hv.q) {
      const match = cy.nodes().filter(x => {
        const n = byId.get(x.id());
        return !!n && (n.title + ' ' + n.description + ' ' + n.tags.join(' ')).toLowerCase().includes(hv.q);
      });
      cy.elements().not(match).addClass('faded');
    }
  });
}
// Where each item sits in the Live layout, kept in the browser for this hive: a reload, an
// update or a trip to the mind maps puts everything back where it was, and only what is new
// finds a place
const SPOTS = 'hive-spots:' + DATA.path;
let spots = (() => { try { return JSON.parse(localStorage.getItem(SPOTS) || '{}'); } catch (e) { return {}; } })();
function keepSpots() {
  if (!cy || layout !== 'live') return;
  cy.nodes().forEach(x => { const p = x.position(); spots[x.id()] = [Math.round(p.x), Math.round(p.y)]; });
  try { localStorage.setItem(SPOTS, JSON.stringify(spots)); } catch (e) { /* storage may be refused */ }
}
// The first layout of a hive comes out the same each time: the layout's random start, seeded
function seeded(run) {
  const real = Math.random;
  let seed = 20261204;
  Math.random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  try { return run(); } finally { Math.random = real; }
}
const FORCES = {
  nodeDimensionsIncludeLabels: true, nodeSeparation: 75, gravity: 0.25,
  nodeRepulsion: x => (x.hasClass('subject') ? 30000 : 8000),
  idealEdgeLength: e => (e.hasClass('tree') ? (e.target().hasClass('subject') ? 90 : 60) : 160),
  edgeElasticity: e => (e.hasClass('tree') ? 0.45 : 0.05),
};
function settled() { cyRun = null; keepSpots(); drawAreas(); lightHive(); }
// What the layout follows: the items and the tree they hang in (topic, section, item, what sits
// under it). The other links (relies on, cites, related) are drawn but do not pull, so however
// many there are, each item stays in its place in the tree
const shape = () => cy.nodes().union(cy.edges('.tree'));
function runLayout(fresh) {
  if (!cy) return;
  if (cyRun) cyRun.stop();
  clearAreas();
  if (layout === 'mindmap') {   // a tree from its subject, left to right (an edge goes from an item to its parent)
    cyRun = cy.nodes().union(cy.edges('.tree')).layout({name: 'dagre', rankDir: 'RL', rankSep: 60, nodeSep: 6, edgeSep: 4,
      ranker: 'tight-tree', nodeDimensionsIncludeLabels: true, animate: !fresh, animationDuration: 400, fit: true, padding: 30});
    cyRun.one('layoutstop', settled); cyRun.run();
    return;
  }
  let known = cy.nodes().filter(x => spots[x.id()]);
  if (known.length < cy.nodes().length / 2) { spots = {}; known = cy.collection(); }   // mostly new to them: start again
  const fresh_ = cy.nodes().not(known);
  if (!fresh_.length) {   // every item has its place: put them there
    cyRun = cy.layout({name: 'preset', positions: x => ({x: spots[x.id()][0], y: spots[x.id()][1]}),
                       animate: !fresh, animationDuration: 350, fit: fresh, padding: 30});
    cyRun.one('layoutstop', settled); cyRun.run();
    return;
  }
  if (!known.length) {   // nothing placed yet: the whole layout, the same each time
    cyRun = shape().layout({name: 'fcose', quality: 'default', randomize: true, animate: false, fit: true, padding: 30,
                       packComponents: true, numIter: 2500, ...FORCES});
    cyRun.one('layoutstop', settled);
    seeded(() => cyRun.run());
    return;
  }
  // some new: each starts next to what it sits under, and finds its place while the rest stay put
  known.forEach(x => x.position({x: spots[x.id()][0], y: spots[x.id()][1]}));
  fresh_.forEach(x => {
    const up = x.outgoers('edge.tree').targets().filter(p => spots[p.id()])[0];
    const at = up ? spots[up.id()] : [0, 0];
    x.position({x: at[0] + (Math.random() - 0.5) * 80, y: at[1] + (Math.random() - 0.5) * 80});
  });
  cyRun = shape().layout({name: 'fcose', quality: 'default', randomize: false, animate: !fresh, animationDuration: 450,
                     fit: fresh, padding: 30, packComponents: false, numIter: 1500, ...FORCES,
                     fixedNodeConstraint: known.map(x => ({nodeId: x.id(), position: {x: spots[x.id()][0], y: spots[x.id()][1]}}))});
  cyRun.one('layoutstop', settled); cyRun.run();
}
// Draw the hive, or draw it again as it is now: what was there keeps its place, what is new
// starts next to what it sits under, and the layout settles from there
function buildCy(relayout = false) {
  const els = elementsOf();
  if (!cy) {
    if (cytoscape.use && window.cytoscapeFcose) cytoscape.use(window.cytoscapeFcose);
    if (window.cytoscapeDagre) cytoscape.use(window.cytoscapeDagre);
    if (window.CytoscapeBubbleSets && typeof cytoscape('core', 'bubbleSets') !== 'function') cytoscape.use(CytoscapeBubbleSets.default || CytoscapeBubbleSets);
    cy = cytoscape({container: cyBox, elements: els, style: cyStyle(), minZoom: 0.05, maxZoom: 4,
                    boxSelectionEnabled: false, selectionType: 'single'});
    cy.on('tap', 'node', ev => selectHive(ev.target.id()));
    cy.on('tap', ev => { if (ev.target === cy) selectHive(null); });
    cy.on('dbltap', 'node', ev => go(ev.target.id()));
    cy.on('dbltap', ev => { if (ev.target === cy) fitAll(); });
    cy.on('mouseover', 'node', ev => {
      const n = byId.get(ev.target.id());
      if (n) { pointed = n.id; lightHive(); tip(n, ev.originalEvent); }
    });
    cy.on('mousemove', 'node', ev => { const n = byId.get(ev.target.id()); if (n) tip(n, ev.originalEvent); });
    cy.on('mouseout', 'node', () => { pointed = null; lightHive(); hideTip(); });
    cyBox.addEventListener('mouseleave', () => { if (pointed) { pointed = null; lightHive(); } hideTip(); });
    // An item dropped somewhere: the rest settle around it, from where they are
    cy.on('grab', 'node', () => clearAreas());
    cy.on('free', 'node', ev => { if (layout === 'live') settleAround(ev.target); else drawAreas(); });
    cy.on('pan zoom', () => hideTip());
    runLayout(true);
    return;
  }
  keepSpots();   // where things are now, before they are drawn again
  const was = new Map(cy.nodes().map(x => [x.id(), {...x.position()}]));
  clearAreas();
  cy.batch(() => { cy.elements().remove(); cy.add(els); });
  cy.nodes().forEach(x => { const at = was.get(x.id()); if (at) x.position(at); });
  const changed = relayout || cy.nodes().some(x => !was.has(x.id())) || was.size !== cy.nodes().length;
  // Live: what has a place goes back to it, only what is new finds one. Mind maps: laid out again if anything changed
  if (layout === 'live' || changed) runLayout(false); else { drawAreas(); lightHive(); }
}
function settleAround(x) {   // an item dropped: it stays where it was put, the rest make room around it
  if (!cy) return;
  if (cyRun) cyRun.stop();
  const p = x.position();
  clearAreas();
  cyRun = shape().layout({name: 'fcose', quality: 'default', randomize: false, animate: true, animationDuration: 450, fit: false,
                     packComponents: false, numIter: 600, ...FORCES, fixedNodeConstraint: [{nodeId: x.id(), position: {x: p.x, y: p.y}}]});
  cyRun.one('layoutstop', settled); cyRun.run();
}
// What just happened, drawn as it happens: a commit's items ring out, what an agent reads glows
function flash(x, cls) {
  const colour = cssOf('--changed');
  if (cls === 'reading') {
    x.style({'underlay-color': colour, 'underlay-shape': 'ellipse'});
    x.animate({style: {'underlay-opacity': 0.28, 'underlay-padding': 14}}, {duration: 300})
     .delay(3200).animate({style: {'underlay-opacity': 0, 'underlay-padding': 6}}, {duration: 500, complete: () => x.removeStyle('underlay-color underlay-shape underlay-opacity underlay-padding')});
    return;
  }
  let n = 0;
  const ring = () => {
    if (n++ >= 2) { x.removeStyle('underlay-color underlay-shape underlay-opacity underlay-padding'); return; }
    x.style({'underlay-color': colour, 'underlay-shape': 'ellipse', 'underlay-opacity': 0.55, 'underlay-padding': 2});
    x.animate({style: {'underlay-opacity': 0, 'underlay-padding': 22}}, {duration: 1100, easing: 'ease-out', complete: ring});
  };
  ring();
}
function fitAll() { if (cy) cy.animate({fit: {eles: cy.elements(), padding: 30}}, {duration: 300}); }
// The colours follow the theme: drawn again in the new one
function restyleCy() {
  if (!cy) return;
  cy.style(cyStyle());
  cy.nodes().forEach(x => { const n = byId.get(x.id()); if (n) x.data('icon', iconOf(n, looks(n))); });
  drawAreas();
}

// ── one view, two layouts ────────────────────────────────────────────────────
let layout = 'live';
try { if (localStorage.getItem('hive-layout') === 'mindmap') layout = 'mindmap'; } catch (e) { /* storage may be refused */ }
const fingers = matchMedia('(pointer: coarse)').matches;
const HINTS = fingers ? {
  live: 'Tap an item to light up what it connects to · pinch or + − to zoom · drag to move around · double-tap to fit',
  mindmap: 'Tap an item to light up what it connects to · pinch or + − to zoom · drag to move around · double-tap to fit',
} : {
  live: 'Click an item to light up what it connects to · double-click to open it on the map · drag an item to move it · scroll to zoom',
  mindmap: 'Click an item to light up what it connects to · double-click to open it on the map · drag to move · scroll to zoom',
};
function setLayout(l) {
  const before = layout;
  layout = l;
  try { localStorage.setItem('hive-layout', l); } catch (e) { /* storage may be refused */ }
  for (const name of ['live', 'mindmap']) {
    const b = document.getElementById('layout-' + name);
    b.classList.toggle('on', name === l); b.setAttribute('aria-selected', name === l);
  }
  document.getElementById('hivehint').textContent = HINTS[l];
  if (mode === 'hive' && cy && before !== l) runLayout(false);
  else if (mode === 'hive') showLayout();
}
function showLayout() {
  if (!cy) buildCy(); else { cy.resize(); drawAreas(); }
  selectHive(state.hiveSel);
}

// ── the selected item ────────────────────────────────────────────────────────
// A click (a tap) on an item in the whole hive selects it: it and what it connects to
// stay lit and the rest dims, and a card says what it is, with the way to open it on
// the map. A click on nothing lets it go; a double-click on an item opens it at once.
const selCard = document.getElementById('selcard');
function selectHive(id) {
  state.hiveSel = id && byId.has(id) ? id : null;
  hideTip();
  lightHive();
  const n = state.hiveSel && byId.get(state.hiveSel);
  renderAct();
  if (!n) { selCard.classList.add('hide'); return; }
  const relies = depEdges.filter(e => e.s === n.id && byId.has(e.t)).length;
  const reliedOn = depEdges.filter(e => e.t === n.id && byId.has(e.s)).length;
  const under = (kidsOf.get(n.id) || []).length, st = stateOf(n);
  const facts = [KIND_LABEL[n.kind], n.ref, under ? under + ' under it' : '',
                 relies ? 'relies on ' + relies : '', reliedOn ? plural(reliedOn, 'item') + ' rely on it' : ''];
  selCard.replaceChildren(...[   // replaceChildren would write a null out as the word
    el('div', {class: 'st'}, el('span', {class: 'g', text: glyph(n)}), el('span', {class: 't', text: n.title}),
       el('button', {class: 'x', title: 'Clear the selection', 'aria-label': 'Clear the selection', text: '×',
                     on: {click: () => selectHive(null)}})),
    n.description && n.description !== n.title ? el('div', {class: 'd', text: n.description}) : null,
    el('div', {class: 'm mono', text: facts.filter(Boolean).join(' · ')}),
    st ? badge(...st) : null,
    el('div', {class: 'row'}, el('button', {class: 'btn open', text: 'Open on the map →', on: {click: () => go(n.id)}}),
       DATA.live ? el('button', {class: 'btn open', text: 'Act on it', on: {click: () => showAct()}}) : null)].filter(Boolean));
  selCard.classList.remove('hide');
}
// Bring an item to the middle of the drawing, close enough to read
function centerOn(id) {
  if (!cy) return;
  const x = cy.getElementById(id);
  if (x.nonempty()) cy.animate({center: {eles: x}, zoom: Math.max(cy.zoom(), 1)}, {duration: 300});
}
addEventListener('keydown', ev => {
  if (ev.key === 'Escape' && mode === 'hive' && state.hiveSel && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) selectHive(null);
});
document.getElementById('layout-live').addEventListener('click', () => setLayout('live'));
document.getElementById('layout-mindmap').addEventListener('click', () => setLayout('mindmap'));
function hiveQuery(text) { hv.q = text.trim().toLowerCase(); lightHive(); }
const zoomBy = f => {
  if (!cy) return;
  const box = cyBox.getBoundingClientRect();
  cy.animate({zoom: {level: Math.max(0.05, Math.min(4, cy.zoom() * f)), renderedPosition: {x: box.width / 2, y: box.height / 2}}}, {duration: 200});
};
document.getElementById('zoom-in').addEventListener('click', () => zoomBy(1.5));
document.getElementById('zoom-out').addEventListener('click', () => zoomBy(1 / 1.5));
document.getElementById('zoom-fit').addEventListener('click', fitAll);
document.getElementById('fit').addEventListener('click', fitAll);
document.getElementById('relayout').addEventListener('click', () => {   // forget where things were, and lay it all out again
  spots = {};
  try { localStorage.removeItem(SPOTS); } catch (e) { /* storage may be refused */ }
  runLayout(true);
});

// ── which tags the drawing shows ─────────────────────────────────────────────
const tagBtn = document.getElementById('tagbtn'), tagMenu = document.getElementById('tagmenu');
function applyTags() {
  try {
    localStorage.setItem('hive-hidden-tags', JSON.stringify([...hiddenTags]));
    localStorage.setItem('hive-outlined-tags', JSON.stringify([...outlinedTags]));
  } catch (e) { /* storage may be refused */ }
  tagBtn.textContent = hiddenTags.size ? `Tags · ${hiddenTags.size} hidden` : 'Tags';
  tagBtn.classList.toggle('some', hiddenTags.size > 0);
  rootOf.clear(); topicSet = null; nestSet = null;
  if (cy) buildCy(true);
}
function renderTagMenu() {
  const count = t => DATA.nodes.filter(n => n.section !== 'subject' && n.tags.includes(t)).length;
  const tags = subjectNodes.map(s => s.title), topics = tags.filter(isTopic), sections = tags.filter(t => !isTopic(t) && !sectionOf(t));
  const nested = topic => tags.filter(t => !isTopic(t) && sectionOf(t) === topic);
  const tick = (on, change, title) => {
    const input = el('input', {type: 'checkbox', title});
    input.checked = on;
    input.addEventListener('change', () => { change(input.checked); applyTags(); });
    return input;
  };
  const shown = t => tick(!hiddenTags.has(t), on => (on ? hiddenTags.delete(t) : hiddenTags.add(t)), 'Show the items carrying it');
  const row = t => el('label', {class: 'tg'}, shown(t), el('span', {class: 't', text: '@' + t, title: '@' + t}),
                      el('span', {class: 'n', text: String(count(t))}));
  // a section: shown or not, and, at a click on Outline, drawn as an outline around its items across topics
  const sectionRow = t => {
    const line = row(t), on = outlinedTags.has(t);
    const pill = el('button', {class: 'pill' + (on ? ' on' : ''), text: 'Outline', title: 'Draw an outline around its items, across topics',
      on: {click: ev => { ev.preventDefault(); if (outlinedTags.has(t)) outlinedTags.delete(t); else outlinedTags.add(t); renderTagMenu(); applyTags(); }}});
    line.insertBefore(pill, line.lastChild);
    return line;
  };
  const all = el('button', {class: 'btn', text: 'Show all', on: {click: () => { hiddenTags.clear(); renderTagMenu(); applyTags(); }}});
  const none = el('button', {class: 'btn', text: 'Hide all', on: {click: () => { tags.forEach(t => hiddenTags.add(t)); renderTagMenu(); applyTags(); }}});
  const head = (text, hint) => el('div', {class: 'sub', text, title: hint});
  tagMenu.replaceChildren(el('div', {class: 'row'}, all, none),
    head('Topics', 'A tag items are filed under: it has a hub and an area; its sections hang from it'),
    ...topics.flatMap(t => [row(t), ...nested(t).map(x => { const r = row(x); r.classList.add('nest'); return r; })]),
    ...(sections.length ? [head('Across topics', 'A tag carried by items filed under other topics: no hub; Outline draws it'),
                           ...sections.map(sectionRow)] : []));
}
tagBtn.addEventListener('click', ev => {
  ev.stopPropagation();
  const open = tagMenu.classList.toggle('hide') === false;
  tagBtn.setAttribute('aria-expanded', String(open));
  if (open) renderTagMenu();
});
tagMenu.addEventListener('click', ev => ev.stopPropagation());
document.addEventListener('click', () => { tagMenu.classList.add('hide'); tagBtn.setAttribute('aria-expanded', 'false'); });
for (const t of [...hiddenTags]) if (!subjectNodes.some(s => s.title === t)) hiddenTags.delete(t);   // a tag gone since
tagBtn.textContent = hiddenTags.size ? `Tags · ${hiddenTags.size} hidden` : 'Tags';
tagBtn.classList.toggle('some', hiddenTags.size > 0);

// ── full view ────────────────────────────────────────────────────────────────
// The notebook, the tiles and the footer step aside and the map takes the window.
// Both views lay themselves out again for the room they now have.
const fullBtn = document.getElementById('full');
function setFull(on, remember = true) {
  document.body.classList.toggle('full', on);
  fullBtn.textContent = on ? '⤡ Exit full view' : '⤢ Full view';
  fullBtn.setAttribute('aria-pressed', String(on));
  if (remember) try { localStorage.setItem('hive-full', on ? '1' : ''); } catch (e) { /* a file: page may refuse */ }
  if (mode === 'brain' && current !== null) render(null, false);
  if (mode === 'hive' && cy) { cy.resize(); fitAll(); }
}
fullBtn.addEventListener('click', () => setFull(!document.body.classList.contains('full')));
addEventListener('keydown', ev => {
  if ((ev.key === 'f' || ev.key === 'F') && !ev.metaKey && !ev.ctrlKey && !ev.altKey &&
      !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) {
    ev.preventDefault(); setFull(!document.body.classList.contains('full'));
  }
});

function setMode(m, refresh = true) {
  mode = m;
  document.getElementById('mode-brain').classList.toggle('on', m === 'brain');
  document.getElementById('mode-hive').classList.toggle('on', m === 'hive');
  document.getElementById('mode-brain').setAttribute('aria-selected', m === 'brain');
  document.getElementById('mode-hive').setAttribute('aria-selected', m === 'hive');
  brain.classList.toggle('hide', m !== 'brain');
  document.getElementById('hive').classList.toggle('hide', m !== 'hive');
  document.getElementById('crumbs').classList.toggle('hide', m !== 'brain');
  document.getElementById('back').classList.toggle('hide', m !== 'brain');
  if (m === 'hive') {
    showLayout(); hiveQuery(qBox.value);
    try { history.replaceState(null, '', '#view=hive'); } catch (e) { /* a file: page may refuse */ }
  } else if (refresh && current !== null) {
    render(null, false);
    try { history.replaceState(null, '', current ? '#node=' + encodeURIComponent(current) : location.pathname); } catch (e) { /* as above */ }
  }
}
document.getElementById('mode-brain').addEventListener('click', () => setMode('brain'));
document.getElementById('mode-hive').addEventListener('click', () => setMode('hive'));
addEventListener('resize', () => { if (mode === 'brain' && current !== null) render(null, false); });

// ── tooltip and detail ───────────────────────────────────────────────────────
const tipEl = document.getElementById('tip');
function stateOf(n) {
  return n.stale ? ['stale', '!', 'Needs review'] : n.upstream ? ['other', '!', 'Basis needs review']
    : n.changed ? ['changed', 'Δ', 'Changed']
    : n.section === 'todo' ? ['todo', '○', 'To do'] : n.section === 'done' ? ['fresh', '✓', 'Done'] : null;
}
function tip(n, ev) {
  tipEl.replaceChildren(el('div', {class: 't', text: n.title}), el('div', {class: 'k mono', text: KIND_LABEL[n.kind] + (n.ref ? ' · ' + n.ref : '')}),
    el('div', {class: 'd', text: n.description}));
  const s = stateOf(n); if (s) tipEl.append(badge(...s));
  tipEl.append(el('div', {class: 'k', text: 'Click to select it · double-click to open it on the map'}));
  tipEl.style.display = 'block';
  const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  tipEl.style.left = Math.min(innerWidth - w - 8, ev.clientX + 14) + 'px';
  tipEl.style.top = Math.min(innerHeight - h - 8, ev.clientY + 14) + 'px';
}
function hideTip() { tipEl.style.display = 'none'; }
function detail(id) {
  const box = document.getElementById('detail');
  if (!id) { box.classList.add('hide'); return; }
  const n = byId.get(id), s = stateOf(n);
  box.classList.remove('hide'); box.replaceChildren();
  box.append(el('div', {class: 'head'}, el('span', {class: 'title', text: n.title + ' '}), s ? badge(...s) : null));
  box.append(el('div', {class: 'mono', text: KIND_LABEL[n.kind] + ' · ' + (n.shown || n.id) + (n.pinned ? ' · pinned' : '')}));
  const rows = el('div', {class: 'rows'});
  const row = (rel, other, note, kind) => rows.append(el('div', {class: 'row', on: {click: () => byId.has(other) && go(other)}},
    el('span', {class: 'rel mono', text: rel}), el('span', {text: byId.has(other) ? byId.get(other).title : other}),
    note ? badge(kind, kind === 'fresh' ? '✓' : '!', note) : null));
  edges.filter(e => e.s === id && e.rel === 'depends-on').forEach(e => row('relies on →', e.t,
    e.state === 'stale' ? 'Changed since reviewed' : e.state === 'fresh' ? reviewNote(e, 'Unchanged since reviewed') : STATE_WORDS[e.state] || '',
    e.state === 'fresh' ? 'fresh' : 'stale'));
  (n.sources || []).forEach(source => rows.append(el('div', {class: 'row'}, el('span', {class: 'rel mono', text: 'source'}), el('span', {text: source}))));
  (n.replaces || []).forEach(title => rows.append(el('div', {class: 'row'}, el('span', {class: 'rel mono', text: 'replaces'}), el('span', {text: title}))));
  if (rows.children.length) box.append(rows);
  if (n.unsourced) box.append(el('div', {class: 'hint'}, badge('other', '!', 'No source'),
    el('span', {text: ' ' + n.unsourced + ": add one with hive edit --evidence '<how you know>'"})));
  if (/^https?:\/\//.test(n.url)) box.append(el('div', {}, el('a', {href: n.url, target: '_blank', rel: 'noopener noreferrer', text: n.url, style: 'color:var(--changed)'})));
  (n.files || []).forEach(f => box.append(fileLink(f, '')));
  box.append(el('pre', {text: n.content}));
  if (DATA.live) box.append(el('div', {}, el('button', {class: 'btn', text: 'Act on it', on: {click: () => showAct()}})));
}

// ── controls ─────────────────────────────────────────────────────────────────
const legend = document.getElementById('legend');
function legendShape(look, cls, n) {
  const s = sv('svg', {viewBox: '-11 -11 22 22'}), g = sv('g', {class: 'node ' + (cls || '')});
  g.append(sv('path', {class: 'shape', d: SHAPE_OF[look](6)}));
  if (n) decorate(g, n, 6);
  s.append(g); return s;
}
// What each colour, ring and badge means: the kinds this hive has, then what can be wrong with one
const LOOKS = [['subject', 'subject', 'A subject'], ['note', 'note', 'Note'], ['todo', 'todo', 'To do'], ['done', 'done', 'Done'],
  ['dead', 'dead', 'Dead end'], ['link', 'link', 'Link'], ['unread', 'unread', 'Unread'], ['project', 'project', 'Project']];
function renderLegend() {
  const have = new Set(DATA.nodes.map(looks));
  legend.replaceChildren(...LOOKS.filter(([k]) => have.has(k)).map(([k, shape, label]) =>
    el('span', {}, legendShape(shape, 'k-' + k), el('span', {text: label}))));
  const any = f => DATA.nodes.some(f);
  const states = [[n => n.stale, {stale: true}, 'Needs review'], [n => n.upstream, {upstream: true}, 'Basis needs review'],
    [n => n.changed, {changed: true}, 'Changed'], [n => n.unsourced, {unsourced: 'x'}, 'No source'],
    [n => n.pinned, {pinned: true}, 'Pinned']];
  for (const [has, n, label] of states) {
    if (!any(has)) continue;
    const cls = (n.stale ? ' stale' : '') + (n.upstream ? ' upstream' : '') + (n.changed ? ' changed' : '');
    legend.append(el('span', {}, legendShape('note', 'k-note' + cls, n), el('span', {text: label})));
  }
}
const themeBtn = document.getElementById('theme'), THEMES = ['auto', 'light', 'dark'];
function setTheme(t) {
  if (t === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.setAttribute('data-theme', t);
  themeBtn.textContent = 'Theme: ' + t; themeBtn.dataset.t = t;
  restyleCy();   // the drawing takes the theme's colours
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => restyleCy());
themeBtn.addEventListener('click', () => setTheme(THEMES[(THEMES.indexOf(themeBtn.dataset.t || 'auto') + 1) % 3]));

// the table view: every node, reachable without the graph
const rows = document.getElementById('rows');
function renderRows() {
rows.replaceChildren();
DATA.nodes.slice().sort((a, b) => (b.stale - a.stale) || (b.changed - a.changed) || a.id.localeCompare(b.id)).forEach(n => {
  const s = stateOf(n), tags = el('td', {}); n.tags.forEach(t => tags.append(el('span', {class: 'tag', text: '@' + t})));
  rows.append(el('tr', {on: {click: () => { select(n.id); document.getElementById('mapcard').scrollIntoView({behavior: 'smooth', block: 'start'}); }}},
    el('td', {}, s ? badge(...s) : el('span', {class: 'addr', text: '—'})), el('td', {text: KIND_LABEL[n.kind]}),
    el('td', {}, el('div', {text: n.title}), el('div', {class: 'mono addr', text: n.id})), el('td', {text: n.description}), tags));
});
}

// ── acting ───────────────────────────────────────────────────────────────────
// Served live, the page acts too. Every action starts from the item selected (on the map,
// the one in the middle; in the whole hive, the one picked) and goes through the function its
// command calls, as the person (hive serve, /api/do). A field that names an item or a subject
// completes as it is typed, from what the page already holds. An item to change is loaded with
// its version, and a change sent against an older one is refused with what changed since.
const ACTIONS = [
  {key: 'note', label: '+ Note', when: () => true},
  {key: 'todo', label: '+ To-do', when: () => true},
  {key: 'save', label: '+ Link', when: () => true},
  {key: 'done', label: '✓ Done', when: n => n && (n.section === 'todo' || (n.section === 'links' && n.status !== 'done'))},
  {key: 'edit', label: 'Edit', when: n => n && n.section !== 'subject', loads: true},
  {key: 'move', label: 'Move', when: n => n && n.section !== 'subject', loads: true},
  {key: 'link', label: 'Link to…', when: n => n && n.section !== 'subject'},
  {key: 'use', label: 'Relies on…', when: n => n && n.section !== 'subject'},
  {key: 'confirm', label: 'Reviewed', when: n => n && n.stale},
];
const TITLES_OF = {note: 'Note', todo: 'To-do', save: 'Save a link', done: 'Done', edit: 'Edit', move: 'Move',
                   link: 'Link it to another item', use: 'What it relies on', confirm: 'Record a review'};
const act = {open: null, target: '', form: null, fields: {}, loaded: null, message: null};
function actTarget() {
  const id = mode === 'hive' ? (state.hiveSel ?? current) : current;
  return id && byId.has(id) ? id : '';
}
function showAct() { if (phone.matches) setPhone('act'); else setTab('act'); }
function message(kind, text, ...more) {
  return el('div', {class: 'card actmsg ' + kind}, el('div', {class: 'said', text}), ...more.filter(Boolean));
}
function renderAct() {
  const host = document.getElementById('pane-act');
  if (!DATA.live || !host) return;
  if (!act.open) act.target = actTarget();
  const n = act.target ? byId.get(act.target) : null;
  const head = el('div', {class: 'card acthead'}, el('div', {class: 'label', text: n ? 'Acting on' : 'Acting on your hive'}),
    n ? el('div', {class: 'acttitle'}, el('span', {class: 'g', text: glyph(n)}), el('span', {text: n.title}),
          el('span', {class: 'mono addr', text: n.ref || ''}))
      : el('div', {class: 'hint', text: 'Select an item on the map to act on it, or add something to a subject.'}));
  const buttons = el('div', {class: 'actbuttons'});
  for (const a of ACTIONS) if (a.when(n)) {
    buttons.append(el('button', {class: 'btn' + (act.open === a.key ? ' on' : ''), type: 'button', text: a.label,
                                 on: {click: () => (act.open === a.key ? closeAction() : openAction(a.key))}}));
  }
  head.append(buttons);
  host.replaceChildren(...[act.message, head, act.open ? act.form : null].filter(Boolean));
}
function closeAction() { act.open = null; act.form = null; act.loaded = null; renderAct(); }

// A field that names an item: the words typed find it; its [id] or title is kept
function itemField(value, placeholder) {
  const wrap = el('div', {class: 'field'});
  const input = el('input', {type: 'text', autocomplete: 'off', spellcheck: 'false',
                             placeholder: placeholder || 'a few words of its title, or its [id]'});
  const list = el('div', {class: 'suggest hide', role: 'listbox'});
  if (value && byId.has(value)) { input.value = byId.get(value).title; input.dataset.id = value; }
  let shown = [], on = -1;
  const close = () => { list.classList.add('hide'); on = -1; };
  const pick = n => { input.value = n.title; input.dataset.id = n.id; close(); };
  const draw = () => {
    list.replaceChildren(...shown.map((n, i) => el('div', {class: i === on ? 'on' : '', role: 'option',
      on: {pointerdown: ev => { ev.preventDefault(); pick(n); }}},
      el('span', {class: 'g', text: glyph(n)}), el('span', {class: 't', text: n.title}), el('span', {class: 'mono addr', text: n.ref}))));
    list.classList.toggle('hide', !shown.length);
  };
  const find = () => {
    const q = input.value.trim().toLowerCase(), words = q.split(/\s+/).filter(Boolean);
    if (!words.length) { shown = []; draw(); return; }
    const said = n => (n.title + ' ' + n.ref + ' ' + n.id).toLowerCase();
    // first what begins with what was typed, then what holds it as typed, then what holds its words
    const rank = n => { const t = n.title.toLowerCase(); return t.startsWith(q) || n.ref.toLowerCase() === q ? 0 : t.includes(q) ? 1 : 2; };
    shown = DATA.nodes.filter(n => !n.external && n.section !== 'subject' && words.every(w => said(n).includes(w)))
      .sort((a, b) => rank(a) - rank(b) || a.title.length - b.title.length)
      .slice(0, 8);
    on = shown.length ? 0 : -1; draw();
  };
  input.addEventListener('input', () => { delete input.dataset.id; find(); });
  input.addEventListener('focus', () => { if (!input.dataset.id) find(); });
  input.addEventListener('blur', () => setTimeout(close, 150));
  input.addEventListener('keydown', ev => {
    if (list.classList.contains('hide')) return;
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); on = (on + (ev.key === 'ArrowDown' ? 1 : shown.length - 1)) % shown.length; draw(); }
    else if (ev.key === 'Enter' && on >= 0) { ev.preventDefault(); pick(shown[on]); }
    else if (ev.key === 'Escape') { ev.preventDefault(); close(); }
  });
  wrap.append(input, list);
  wrap.read = () => input.dataset.id || input.value.trim();   // words the server finds, if nothing was picked
  wrap.input = input;
  return wrap;
}
// Subjects, separated by commas: the one being typed completes from those the hive has; a new one is fine
function subjectsField(values) {
  const wrap = el('div', {class: 'field'});
  const input = el('input', {type: 'text', autocomplete: 'off', spellcheck: 'false', placeholder: 'subjects, separated by commas',
                             value: (values || []).join(', ')});
  const list = el('div', {class: 'suggest hide', role: 'listbox'});
  let shown = [], on = -1;
  const close = () => { list.classList.add('hide'); on = -1; };
  const parts = () => input.value.split(',');
  const pick = name => { const p = parts(); p[p.length - 1] = ' ' + name; input.value = p.join(',').replace(/^\s+/, '') + ', '; close(); input.focus(); };
  const draw = () => {
    list.replaceChildren(...shown.map((name, i) => el('div', {class: i === on ? 'on' : '', role: 'option',
      on: {pointerdown: ev => { ev.preventDefault(); pick(name); }}}, el('span', {class: 'g', text: '@'}), el('span', {class: 't', text: name}))));
    list.classList.toggle('hide', !shown.length);
  };
  input.addEventListener('input', () => {
    const q = parts().pop().trim().toLowerCase(), taken = new Set(parts().slice(0, -1).map(x => x.trim()));
    shown = q ? subjectNames.filter(name => name.toLowerCase().includes(q) && !taken.has(name)).slice(0, 8) : [];
    on = shown.length ? 0 : -1; draw();
  });
  input.addEventListener('blur', () => setTimeout(close, 150));
  input.addEventListener('keydown', ev => {
    if (list.classList.contains('hide')) return;
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); on = (on + (ev.key === 'ArrowDown' ? 1 : shown.length - 1)) % shown.length; draw(); }
    else if (ev.key === 'Enter' && on >= 0) { ev.preventDefault(); pick(shown[on]); }
    else if (ev.key === 'Escape') { ev.preventDefault(); close(); }
  });
  wrap.append(input, list);
  wrap.read = () => input.value.split(',').map(x => x.trim().replace(/^#/, '')).filter(Boolean);
  return wrap;
}
// Several items: one field each, and one more on demand
function itemsField() {
  const wrap = el('div', {class: 'field'}), rows = el('div', {style: 'display:grid;gap:6px'});
  const add = () => rows.append(itemField(''));
  add();
  wrap.append(rows, el('button', {class: 'btn more', type: 'button', text: '+ another', on: {click: add}}));
  wrap.read = () => [...rows.children].map(f => f.read()).filter(Boolean);
  return wrap;
}
function textBox(value, rows, placeholder) {
  const e = rows ? el('textarea', {rows: String(rows), placeholder: placeholder || ''}) : el('input', {type: 'text', placeholder: placeholder || ''});
  e.value = value || '';
  e.read = () => e.value;
  return e;
}
// Each action's fields: what it asks for, filled from the item it starts from
function fieldsFor(key, n, it) {
  const subject = n && n.section === 'subject', under = n && !subject ? n.id : '', about = subject ? [n.title] : [];
  const F = {};
  if (key === 'note') Object.assign(F, {text: ['What', textBox('', 4, 'a finding, a decision, a dead end, and why')], title: ['Title (optional)', textBox('')],
    under: ['Under', itemField(under)], about: ['Subjects', subjectsField(about)], evidence: ['Source: how you know', textBox('')],
    relies_on: ['Relies on', itemsField()]});
  if (key === 'todo') Object.assign(F, {text: ['What to do', textBox('', 2)], under: ['Under', itemField(under)],
    about: ['Subjects', subjectsField(about)], relies_on: ['Relies on', itemsField()]});
  if (key === 'save') Object.assign(F, {url: ['Address', textBox('', 0, 'https://…')], title: ['Title (optional)', textBox('')],
    note: ['Why it is worth reading', textBox('', 2)], under: ['Under', itemField(under)], about: ['Subjects', subjectsField(about)]});
  if (key === 'done') Object.assign(F, {result: ['What came of it', textBox('', 3)]});
  if (key === 'edit') Object.assign(F, {title: ['Title', textBox(it.title)], content: ['Text', textBox(it.content, 8)],
    evidence: ['Source', textBox(it.evidence)]});
  if (key === 'move') {
    const top = el('input', {type: 'checkbox'}), branch = el('input', {type: 'checkbox'});
    top.read = () => top.checked; branch.read = () => branch.checked;
    Object.assign(F, {about: ['To subjects', subjectsField([])], under: ['Under', itemField('', 'another item, or leave it where it is')],
      top: ['Out from under its parent', top], branch: ['With everything under it', branch]});
  }
  if (key === 'link') {
    const rel = el('select', {}, ...['related', 'uses', 'caused-by', 'evidence', 'contradicts', 'supersedes', 'part-of', 'depends-on']
      .map(r => el('option', {value: r, text: r})));
    rel.read = () => rel.value;
    Object.assign(F, {target: ['To', itemField('')], rel: ['As', rel]});
  }
  if (key === 'use') Object.assign(F, {target: ['It relies on', itemField('')]});
  if (key === 'confirm') Object.assign(F, {evidence: ['What you checked', textBox('', 2)]});
  return F;
}
async function openAction(key) {
  const a = ACTIONS.find(x => x.key === key);
  act.open = key; act.target = actTarget(); act.message = null; act.loaded = null;
  const n = act.target ? byId.get(act.target) : null;
  if (a.loads) {   // what is changed is loaded first, with its version
    act.form = el('div', {class: 'card actform'}, el('div', {class: 'hint', text: 'Loading…'}));
    renderAct();
    try {
      const res = await fetch('/api/item?id=' + encodeURIComponent(act.target), {credentials: 'same-origin', cache: 'no-store'});
      act.loaded = await res.json();
      if (!res.ok) throw new Error(act.loaded.error || 'HTTP ' + res.status);
    } catch (e) { act.open = null; act.message = message('err', 'Could not load it: ' + e.message); renderAct(); return; }
    if (act.open !== key) return;
  } else if (key === 'done' || key === 'confirm' || key === 'link' || key === 'use') act.loaded = null;
  act.fields = fieldsFor(key, n, act.loaded || {});
  const form = el('form', {class: 'card actform'}, el('h3', {text: TITLES_OF[key] + (n ? ': ' + n.title : '')}));
  for (const [name, [label, field]] of Object.entries(act.fields)) {
    form.append(field.type === 'checkbox' ? el('label', {class: 'check'}, field, el('span', {text: label}))
                                          : el('label', {}, el('span', {text: label}), field));
    field.dataset.name = name;
  }
  const status = el('div', {class: 'hint'});
  form.append(el('div', {class: 'row'}, el('button', {class: 'btn go', type: 'submit', text: TITLES_OF[key] === 'Edit' ? 'Save' : 'Do it'}),
    el('button', {class: 'btn', type: 'button', text: 'Cancel', on: {click: closeAction}}), status));
  form.addEventListener('submit', ev => { ev.preventDefault(); send(key, {}, status); });
  act.form = form;
  renderAct();
  const first = form.querySelector('textarea,input[type=text]');
  if (first && !fingers) first.focus();
}
// Send an action; what came of it is said above the panel, and what it made is selected
async function send(key, extra, status) {
  const body = {...extra};
  for (const [name, [, field]] of Object.entries(act.fields)) body[name] = field.read();
  if (act.target && !['note', 'todo', 'save'].includes(key)) body.item = act.target;
  if (act.loaded) body.version = act.loaded.version;
  if (key === 'edit') {   // only what was changed
    for (const name of ['title', 'content']) if (body[name] === act.loaded[name]) body[name] = null;
    if (body.evidence === act.loaded.evidence) body.evidence = '';
  }
  if (status) status.textContent = 'Sending…';
  let res, said;
  try {
    res = await fetch('/api/do/' + key, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
                                         body: JSON.stringify(body)});
    said = await res.json();
  } catch (e) { if (status) status.textContent = 'Could not reach the hive: ' + e.message; return; }
  if (res.ok) {
    act.open = null; act.form = null; act.loaded = null;
    try { await fetchGraph([said.id]); } catch (e) { /* the events will bring it */ }
    const n = byId.get(said.id);
    act.message = message('ok', '✓ ' + said.done[0].toUpperCase() + said.done.slice(1) + (n ? ': ' + n.title + ' ' + (n.ref || '') : ''),
      n ? el('div', {class: 'row'}, el('button', {class: 'btn', type: 'button', text: 'Show it on the map',
            on: {click: () => { if (phone.matches) setPhone('map'); go(n.id); }}})) : null);
    // What it made lights up where it now sits, and the panel stays on what it was acting on: several
    // added in a row sit side by side, not each under the last. A moved item is followed where it went.
    if (n && key === 'move') { if (mode === 'hive') { selectHive(n.id); centerOn(n.id); } else go(n.id); }
    renderAct();
    return;
  }
  if (status) status.textContent = '';
  if (res.status === 409 && said.again) {   // said already: say so, and offer to add it anyway
    act.message = message('err', said.error, el('div', {class: 'row'},
      el('button', {class: 'btn', type: 'button', text: 'Add it anyway', on: {click: () => send(key, {new: true}, status)}})));
  } else if (res.status === 409) {   // changed since it was opened: what changed, and a fresh copy to work from
    act.message = message('err', said.error, said.diff ? diffBlock('', said.diff) : null,
      el('div', {class: 'row'}, el('button', {class: 'btn', type: 'button', text: 'Open the version as it is now', on: {click: () => openAction(key)}})));
  } else act.message = message('err', said.error || 'It did not work: HTTP ' + res.status);
  renderAct();
}

// ── start ────────────────────────────────────────────────────────────────────
// The address bar can say what to open on: #node=<address>, #focus=<address> (a change),
// #tab=changes, #view=hive, #layout=live|mindmap, #full=1, #theme=dark
const hash = new URLSearchParams(location.hash.slice(1));
setTheme(THEMES.includes(hash.get('theme')) ? hash.get('theme') : 'auto');
renderTiles(); renderCounts(); renderNames(); renderLegend(); renderRows();
renderChanges(); renderNotebook();
const startTab = hash.get('tab') === 'changes' || changedIds.has(hash.get('focus')) ? 'changes' : 'notebook';
setTab(startTab);
const scoped = subjectNodes.find(n => n.title === state.scope);
const startAt = byId.has(hash.get('node')) ? hash.get('node')
  : changedIds.has(hash.get('focus')) ? hash.get('focus')
  : startTab === 'changes' && changes.length ? changes[0].node.id
  : scoped ? scoped.id : '';
let fullAtStart = hash.get('full') === '1';
try { fullAtStart = fullAtStart || localStorage.getItem('hive-full') === '1'; } catch (e) { /* a file: page may refuse */ }
if (fullAtStart) setFull(true, false);
setMode('brain', false);
setLayout(['live', 'mindmap'].includes(hash.get('layout')) ? hash.get('layout') : layout);
if (changedIds.has(startAt)) focusOn(startAt); else go(startAt, null, false);
if (hash.get('view') === 'hive') setMode('hive');
if (DATA.live) {   // served: the page acts too
  document.getElementById('tab-act').classList.remove('hide');
  document.getElementById('ph-act').classList.remove('hide');
  if (startTab !== 'changes' && !hash.get('tab')) setTab('act');
}
setPhone(startTab === 'changes' ? 'review' : 'map');

// ── live ─────────────────────────────────────────────────────────────────────
// Served by `hive serve`, the page follows the hive: each commit, whoever made it (a
// person, an agent through MCP, another session, a pull), fetches the graph again and
// every view is drawn again from it, each where it was. The map stays on its item, or
// the nearest one left above it; the live layout keeps every item where it is and starts
// a new one next to what it sits under; the camera stays put. What the change touched
// lights up for a moment, and so does what an agent is reading.
function refresh(data, touched) {
  const before = current === null ? [] : ancestry(current);
  DATA = data; derive();
  renderTiles(); renderCounts(); renderNames(); renderLegend(); renderRows();
  renderNotebook(); renderChanges();
  for (let i = trail.length - 1; i >= 0; i--) if (nodeOf(trail[i]) === undefined) trail.splice(i, 1);
  if (current !== null) {
    if (nodeOf(current) === undefined) current = before.reverse().find(id => nodeOf(id) !== undefined) ?? '';
    if (mode === 'brain') render(null, true);
    crumbs();
    document.getElementById('back').disabled = !trail.length;
    detail(current !== '' && byId.get(current).section !== 'subject' ? current : null);
    markChanges();
  }
  rootOf.clear(); topicSet = null; nestSet = null;
  if (cy) buildCy();
  selectHive(state.hiveSel);   // kept while the item is there, its card said again
  if (act.open && act.target && !byId.has(act.target)) { act.open = null; act.message = message('err', 'The item you were acting on is gone.'); }
  renderAct();
  light(touched || [], 'pulse', 2600);
}
// Light up items wherever they are drawn: on the map, in the live layout, in the mind maps
function light(ids, cls, ms) {
  for (const id of ids) {
    const x = cy && cy.getElementById(id);
    if (x && x.nonempty()) flash(x, cls);
    for (const e of [live.get(id)]) {
      if (!e) continue;
      e.classList.remove(cls); e.getBoundingClientRect();   // start the animation again
      e.classList.add(cls);
      clearTimeout(e['_' + cls]); e['_' + cls] = setTimeout(() => e.classList.remove(cls), ms);
    }
  }
}
// The graph as it is now, drawn again
async function fetchGraph(touched = []) {
  const res = await fetch('/api/graph', {credentials: 'same-origin', cache: 'no-store'});
  if (!res.ok) throw Object.assign(new Error('HTTP ' + res.status), {status: res.status});
  const data = await res.json();
  refresh({...data, scope: DATA.scope, live: true}, touched);
  return data;
}
function follow() {
  // ?still=1: a picture of the page, taken once it is drawn; it does not stay open for what comes next
  if (!DATA.live || !window.EventSource || new URLSearchParams(location.search).has('still')) return;
  const pill = document.getElementById('livestate');
  const say = (cls, text) => { pill.className = 'livestate ' + cls; pill.textContent = text; };
  let head = DATA.head || '', timer = 0, fetching = false, waiting = new Set();
  say('wait', '◌ Connecting…');
  const source = new EventSource('/api/events');
  const pull = async () => {
    if (fetching) { timer = setTimeout(pull, 300); return; }
    fetching = true;
    const touched = [...waiting]; waiting = new Set();
    try {
      const data = await fetchGraph(touched);
      head = data.head || head;
    } catch (e) {   // the server is busy or away: try again in a moment, with the same items to light up
      if (e.status === 401) { source.close(); say('off', '○ Not signed in: open the address hive serve printed'); return; }
      touched.forEach(id => waiting.add(id)); timer = setTimeout(pull, 2000);
    } finally { fetching = false; }
  };
  const soon = ids => { ids.forEach(id => waiting.add(id)); clearTimeout(timer); timer = setTimeout(pull, 250); };
  source.addEventListener('open', () => say('on', '● Live'));
  source.addEventListener('error', () => say('wait', '◌ Reconnecting…'));
  source.addEventListener('hello', ev => { say('on', '● Live'); const d = JSON.parse(ev.data); if (d.head && d.head !== head) soon([]); });
  source.addEventListener('commit', ev => soon(JSON.parse(ev.data).touched || []));
  source.addEventListener('reset', () => soon([]));
  source.addEventListener('attention', ev => light(JSON.parse(ev.data).items || [], 'reading', 4000));
}
follow();
</script></body></html>
"""
