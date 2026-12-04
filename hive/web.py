"""The hive in a browser.

One self-contained HTML page, no network needed. Served by `hive serve`, the same page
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
- **Whole hive**: every item at once, in one of two layouts. *Live*: laid out
  by pulls and pushes, each subject gathered into a named patch; drag an item and
  the rest follow, and each item keeps the room its name takes. *Mind maps*: each
  subject as a tree, every item on a line of its own. In both, hover lights up
  what an item connects to, and a click opens it on the map.

Colour does one job: state. Red is "needs review" and blue "changed", always
with a mark and a word, never colour alone. Subjects are told apart by place
and name, not by colour, so the view holds up for any number of subjects and
for colour-blind readers.
"""

import json
from datetime import datetime
from pathlib import Path

from hive import brief, files, notebook, okf, remote
from hive import review as reviewing
from hive.store import (
    DEPENDS_ON,
    clean_tag,
    handles,
    iter_nodes,
    link_resolver,
    replacements,
)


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
    return _PAGE.replace("/*DATA*/", payload)


_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Hive</title><link rel="icon" href="data:,">
<meta name="viewport" content="width=device-width, initial-scale=1">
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
#live .node.pulse .shape,#view .node.pulse .shape{stroke:var(--changed);animation:ring 1.2s ease-out 2}
#live .node.reading .shape,#view .node.reading .shape{stroke:var(--changed);stroke-width:3;stroke-dasharray:3 2}
@media (prefers-reduced-motion:reduce){.bc.pulse{animation:none;outline:2px solid var(--changed)}
  #live .node.pulse .shape,#view .node.pulse .shape{animation:none;stroke-width:3}}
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
.tagmenu{position:absolute;right:0;top:calc(100% + 6px);z-index:20;min-width:220px;max-height:60vh;overflow:auto;
  background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:8px;box-shadow:0 8px 24px rgba(0,0,0,.12)}
.tagmenu label{display:flex;gap:8px;align-items:center;padding:4px 6px;border-radius:6px;cursor:pointer;font-size:13px}
.tagmenu label:hover{background:var(--wash)}
.tagmenu .n{margin-left:auto;color:var(--muted);font-size:12px}
.tagmenu .row{display:flex;gap:6px;padding:4px 6px 8px;border-bottom:1px solid var(--hairline);margin-bottom:4px}
#tagbtn.some{background:var(--ink);color:var(--surface)}
/* the whole hive: a mind map per subject */
.hivebar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:6px}
.legend{display:flex;gap:14px;flex-wrap:wrap;color:var(--ink-2);font-size:12px;align-items:center}
.legend span{display:inline-flex;align-items:center;gap:5px}
.legend svg{width:20px;height:20px;overflow:visible}
.legend .swatch{width:16px;height:12px;border-radius:4px;background:var(--hull);border:1px solid var(--border)}
#graph{width:100%;height:min(72vh,760px);min-height:440px;display:block;cursor:grab;border-radius:8px;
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
#view.far .node:not(.flag) text.lbl{display:none}
/* the whole hive, live */
#live .hull{fill:var(--hull);stroke:var(--hull);stroke-width:56px;stroke-linejoin:round;stroke-linecap:round}
#live .hullname{fill:var(--ink-2);font-weight:700;text-anchor:middle;pointer-events:none;letter-spacing:.02em;
  paint-order:stroke;stroke:var(--surface);stroke-width:var(--hsw,4px);stroke-linejoin:round}
#live .edge{fill:none;stroke:var(--axis);stroke-width:1.2}
#live .edge.dep{stroke:var(--dep);stroke-width:1.3;opacity:.6}   /* what relies on what: there, quietly */
#live .edge.other{stroke:var(--k-link);stroke-dasharray:3 4;opacity:.7}   /* relations of one's own: covers, cites */
#live .edge.evidence{stroke:var(--muted);stroke-dasharray:1 3;opacity:.7}
#live .edge.stale{stroke:var(--stale);stroke-width:2.4;opacity:1}
#live .edge.hot{stroke:var(--ink);stroke-width:2.2;opacity:1}
#live .edge.stale.hot{stroke:var(--stale)}
#live .node .hit{fill:transparent}
#live .node.subject .shape{fill:var(--ink);stroke:var(--surface);stroke-width:2}
#live .node .mark{fill:#fff;font-size:10px;font-weight:700;text-anchor:middle;dominant-baseline:central;pointer-events:none}
#live .node.k-unread .mark{fill:var(--k-link)}
#live .node.k-dead .mark{fill:var(--k-dead)}
#live .node.k-dead text.lbl{fill:var(--muted)}
#live .node.done text.lbl{fill:var(--muted)}
#live .node.subject .mark{fill:var(--surface)}
#live .node text.lbl{fill:var(--ink-2);font-size:var(--lfs,12px);text-anchor:middle;dominant-baseline:hanging;display:none;
  paint-order:stroke;stroke:var(--surface);stroke-width:var(--lsw,3px);stroke-linejoin:round}
#live .node.stale text.lbl{fill:var(--stale)}
#live .node.changed text.lbl{fill:var(--changed)}
#live .node.named text.lbl{display:block}
#live .node:hover .shape{stroke:var(--ink);stroke-width:2.5}
#live .node.subject:hover .shape{stroke:var(--surface)}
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
/* marks keep a readable size when zoomed out (--ms: how much they are scaled up) */
#live .node .shape,#live .node .mark{transform:scale(var(--ms,1))}
#live .node .hit{transform:scale(var(--hs,1))}   /* about a fingertip across on screen, at any zoom */
/* the item selected in the whole hive: marked, and a card that says what it is */
#live .node.sel .shape,#view .node.sel .shape{stroke:var(--ink);stroke-width:3}
#view .root.sel rect{stroke:var(--changed);stroke-width:3}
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
          <button class="btn" id="fit">Fit</button>
        </div>
        <div class="graphwrap">
        <svg id="graph" role="img" aria-label="Every item in the hive and how they connect">
          <defs>
            <marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path class="arrow" d="M0 0L10 5L0 10z"/></marker>
            <marker id="ar-stale" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path class="arrow stale" d="M0 0L10 5L0 10z"/></marker>
          </defs>
          <g id="view" class="hide"><g id="hulls"></g><g id="edges"></g><g id="nodes"></g></g>
          <g id="live"><g id="lhulls"></g><g id="ledges"></g><g id="lnodes"></g><g id="lnames"></g></g>
        </svg>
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
function shownInHive(n) {
  if (n.external) return true;
  if (n.section === 'subject') return !hiddenTags.has(n.title);
  return !n.tags.length || n.tags.some(t => !hiddenTags.has(t));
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
  rootOf.clear();
}
derive();

const state = {focus: null, node: null, scope: DATA.scope || '', q: '', hiveSel: null};

// ── header, tiles ────────────────────────────────────────────────────────────
document.getElementById('path').textContent = DATA.path;
document.getElementById('foot').textContent = DATA.live
  ? 'Live: what changes in the hive shows here as it is committed, whoever made the change. `hive review --all --diff` shows the same in a terminal.'
  : 'A snapshot taken ' + DATA.generated + '. Run `hive serve --static` again to refresh it, or `hive serve` to follow it live; `hive review --all --diff` shows the same in a terminal.';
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
    if (mode === 'brain' && current !== null) render(null, false); else if (mode === 'hive') { lv.aspect = liveAspect(); showLayout(); }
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
// Every subject as a mind map, packed side by side: the subject in the middle of
// its patch, what sits under it branching out to both sides, and what sits under
// those further out. Everything has a parent, so every item has exactly one place
// and a line of its own: no name ever covers another. The lines between branches
// are what relies on what (red: needs review) and other links. Hover an item to
// light up what it connects to; click it to open it on the map.
const gsvg = document.getElementById('graph'), gview = document.getElementById('view');
const gBlocks = document.getElementById('hulls'), gEdges = document.getElementById('edges');
const gNodes = document.getElementById('nodes');
const circle = r => `M${-r} 0a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
const triangle = r => `M0 ${-r * 1.25}L${r * 1.2} ${r * 0.95}L${-r * 1.2} ${r * 0.95}z`;
const square = r => `M${-r} ${-r}h${2 * r}v${2 * r}h${-2 * r}z`;
const check = r => `M${-r} ${r * 0.05}L${-r * 0.3} ${r * 0.75}L${r} ${-r * 0.7}`;
const cross = r => `M${-r * 0.8} ${-r * 0.8}L${r * 0.8} ${r * 0.8}M${r * 0.8} ${-r * 0.8}L${-r * 0.8} ${r * 0.8}`;
// The shape each look is drawn with: a to-do is a circle while open, a check once done, a cross at a dead end
const SHAPE_OF = {subject: circle, note: square, todo: circle, done: check, dead: cross, link: circle, unread: circle,
  project: r => SHAPES.project(r)};
const SHAPES = {
  subject: circle,
  link: circle,
  note: r => `M0 ${-r * 1.25}L${r * 1.25} 0L0 ${r * 1.25}L${-r * 1.25} 0z`,
  todo: triangle,
  project: r => `M${-r} ${-r + 3}a3 3 0 0 1 3 -3h${2 * r - 6}a3 3 0 0 1 3 3v${2 * r - 6}a3 3 0 0 1 -3 3h${-(2 * r - 6)}a3 3 0 0 1 -3 -3z`,
};
// What an item is, as it is drawn: its colour and its mark
function looks(n) {
  if (n.section === 'subject') return 'subject';
  if (n.kind === 'project') return 'project';
  if (n.section === 'links' || n.kind === 'link') return n.external || !unread(n) ? 'link' : 'unread';
  if (n.section === 'todo') return 'todo';
  if (n.section === 'done') return n.dead_end ? 'dead' : 'done';
  return 'note';
}
const GLYPH = {subject: '@', todo: '', done: '', dead: '', link: '↗', unread: '•', project: '', note: ''};
const STATE = n => (n.stale ? ' stale' : '') + (n.changed ? ' changed' : '') + (n.upstream ? ' upstream' : '');
// A ring for what is wrong with it, and a badge for each thing to know: needs review, changed,
// no source, pinned, written by an agent no person reviewed
function decorate(g, n, r, at = [0, 0], badges = true) {
  if (n.stale || n.changed || n.upstream) {
    const ring = sv('path', {class: 'ring', d: circle(r * 1.35 + 2.5)});
    if (at[0] || at[1]) ring.setAttribute('transform', `translate(${at[0]},${at[1]})`);
    g.append(ring);
  }
  if (!badges || n.section === 'subject') return;   // a subject is named by its area, not flagged
  const marks = [n.stale ? ['stale', '!'] : n.changed ? ['changed', 'Δ'] : null, n.unsourced ? ['nosrc', '?'] : null,
                 n.pinned ? ['pin', '★'] : null].filter(Boolean);
  const spots = [[1, -1], [1, 1], [-1, -1], [-1, 1]];
  marks.forEach(([cls, txt], i) => {
    const [sx, sy] = spots[i], cx = at[0] + sx * r * 0.95, cy = at[1] + sy * r * 0.95;
    g.append(sv('circle', {class: 'badge-dot ' + cls, cx, cy, r: txt ? 4.2 : 3}));
    if (txt) { const t = sv('text', {class: 'badge-txt', x: cx, y: cy}); t.textContent = txt; g.append(t); }
  });
}
const hv = {built: false, items: new Map(), blocks: [], wires: [], q: '', hover: null};
const cam = {x: 0, y: 0, k: 1};
const ROW = 26, GAPX = 28, PAD = 22, GAPB = 44, LOOSE = '\u0000loose', OUTSIDE = '\u0000outside';
const pen = document.createElement('canvas').getContext('2d');
function widthOf(text, bold) {
  pen.font = (bold ? '700 14px ' : '13px ') + 'system-ui, -apple-system, "Segoe UI", sans-serif';
  return pen.measureText(text).width;
}
const clip = t => (t.length > 32 ? t.slice(0, 31).trimEnd() + '…' : t);
const prefix = n => (n.stale ? '! ' : n.changed ? 'Δ ' : '');

// Each item once, under its first parent; what has none goes in a patch of its own
function treesOf() {
  const under = new Map();
  const add = (key, n) => { if (!under.has(key)) under.set(key, []); under.get(key).push(n); };
  for (const n of DATA.nodes) {
    if (n.section === 'subject' || !shownInHive(n)) continue;
    if (n.external) { add(OUTSIDE, n); continue; }
    add((parentsOf.get(n.id) || []).find(p => byId.has(p) && shownInHive(byId.get(p))) || LOOSE, n);
  }
  for (const [key, list] of under) under.set(key, sortKids(list));
  return under;
}
function layoutBlock(rootId, label, under, seen) {
  const rootW = widthOf(label, true) + 30;
  const grow = n => {
    const kids = (under.get(n.id) || []).filter(k => !seen.has(k.id));
    kids.forEach(k => seen.add(k.id));
    const t = {n, kids: kids.map(grow)};
    t.rows = Math.max(1, t.kids.reduce((s, c) => s + c.rows, 0));
    return t;
  };
  const top = (under.get(rootId) || []).filter(k => !seen.has(k.id));
  top.forEach(k => seen.add(k.id));
  const trees = top.map(grow);
  // Branches on both sides of the subject suit a broad tree; all on one side, a deep one
  const one = arrange(trees, rootW, false), both = arrange(trees, rootW, true);
  const score = a => Math.max(a.w, a.h * 1.8);
  return {rootId, label, rootW, ...(trees.length > 1 && score(both) < score(one) ? both : one)};
}
function arrange(trees, rootW, both) {
  const right = [], left = [];
  let r = 0, l = 0;
  for (const t of trees) if (!both || r <= l) { right.push(t); r += t.rows; } else { left.push(t); l += t.rows; }
  const items = [];
  const side = (list, dir) => {
    let row = 0;
    const mine = [];
    const put = (t, x, parent) => {
      const text = prefix(t.n) + clip(t.n.title), w = widthOf(text) + 26;
      const me = {n: t.n, text, x, w, dir, parent};
      mine.push(me);
      if (!t.kids.length) me.y = row++ * ROW;
      else {
        const ys = t.kids.map(c => put(c, dir > 0 ? x + w + GAPX : x - w - GAPX, me));
        me.y = (ys[0] + ys[ys.length - 1]) / 2;
      }
      return me.y;
    };
    list.forEach(t => put(t, dir * (rootW / 2 + GAPX), null));
    mine.forEach(m => { m.y -= (row - 1) * ROW / 2; });
    items.push(...mine);
  };
  side(right, 1); side(left, -1);
  let x0 = -rootW / 2, x1 = rootW / 2, y0 = -16, y1 = 16;
  for (const m of items) {
    x0 = Math.min(x0, m.dir > 0 ? m.x : m.x - m.w); x1 = Math.max(x1, m.dir > 0 ? m.x + m.w : m.x);
    y0 = Math.min(y0, m.y - ROW / 2); y1 = Math.max(y1, m.y + ROW / 2);
  }
  return {items, x0: x0 - PAD, y0: y0 - PAD, w: x1 - x0 + 2 * PAD, h: y1 - y0 + 2 * PAD};
}
function buildHive() {
  if (hv.built) return;
  hv.built = true;
  const under = treesOf(), seen = new Set();
  const blocks = subjectNodes.filter(shownInHive).map(s => layoutBlock(s.id, s.title, under, seen));
  // anything not reached from a subject (no parent, or a loop of parents)
  const stray = DATA.nodes.filter(n => n.section !== 'subject' && !n.external && shownInHive(n) && !seen.has(n.id));
  if (stray.length) { under.set(LOOSE, sortKids(stray)); blocks.push(layoutBlock(LOOSE, 'Not under a subject', under, seen)); }
  if (under.has(OUTSIDE)) blocks.push(layoutBlock(OUTSIDE, 'In other hives', under, seen));
  // packed in rows to the shape of the window, tallest first, each row centred
  const box = gsvg.getBoundingClientRect(), aspect = box.width && box.height ? box.width / box.height : 1.3;
  const area = blocks.reduce((s, b) => s + (b.w + GAPB) * (b.h + GAPB), 0);
  const width = Math.max(...blocks.map(b => b.w), Math.sqrt(area * aspect));
  const rows = [[]];
  let x = 0;
  for (const b of blocks.slice().sort((a, c) => c.h - a.h)) {
    if (x > 0 && x + b.w > width) { rows.push([]); x = 0; }
    rows[rows.length - 1].push(b); x += b.w + GAPB;
  }
  const rowW = row => row.reduce((s, b) => s + b.w, 0) + (row.length - 1) * GAPB;
  const widest = Math.max(...rows.map(rowW));
  let y = 0;
  for (const row of rows) {
    let at = (widest - rowW(row)) / 2;
    for (const b of row) { b.ox = at - b.x0; b.oy = y - b.y0; at += b.w + GAPB; }
    y += Math.max(...row.map(b => b.h)) + GAPB;
  }
  hv.blocks = blocks;
  // draw: patches, then branches, then items
  for (const b of blocks) {
    gBlocks.append(sv('rect', {class: 'block', x: b.ox + b.x0, y: b.oy + b.y0, width: b.w, height: b.h, rx: 18}));
    const root = sv('g', {class: 'root' + (byId.has(b.rootId) ? '' : ' pseudo'), transform: `translate(${b.ox},${b.oy})`});
    root.append(sv('rect', {x: -b.rootW / 2, y: -15, width: b.rootW, height: 30, rx: 15}));
    const t = sv('text', {}); t.textContent = b.label; root.append(t);
    if (byId.has(b.rootId)) {
      root.setAttribute('tabindex', '0'); root.setAttribute('role', 'button');
      root.addEventListener('click', () => { if (!panned) selectHive(b.rootId); });
      root.addEventListener('keydown', ev => { if (ev.key === 'Enter') selectHive(b.rootId); });
      hv.items.set(b.rootId, {n: byId.get(b.rootId), el: root, cx: b.ox, cy: b.oy, wires: []});
    }
    gNodes.append(root);
    for (const m of b.items) {
      const wx = b.ox + m.x, wy = b.oy + m.y, n = m.n;
      const it = {n, m, cx: wx + m.dir * 9, cy: wy, wires: [], el: null, home: m.parent ? m.parent.n.id : b.rootId};
      const g = sv('g', {class: 'node k-' + looks(n) + ' ' + (m.dir > 0 ? 'right' : 'left') + (n.stale ? ' stale flag' : '') + (n.changed ? ' changed flag' : '') +
        (n.upstream ? ' upstream' : '') + (n.section === 'done' ? ' done' : '') + (n.external ? ' external' : ''),
        transform: `translate(${wx},${wy})`, tabindex: '0', role: 'button'});
      g.setAttribute('aria-label', n.title + ', ' + KIND_LABEL[n.kind] + (n.stale ? ', needs review' : n.changed ? ', changed' : ''));
      g.append(sv('rect', {class: 'hitbox', x: m.dir > 0 ? -2 : -m.w + 2, y: -ROW / 2 + 2, width: m.w, height: ROW - 4, rx: 6}));
      const shape = sv('path', {class: 'shape', d: SHAPE_OF[looks(n)](4.6)});
      shape.setAttribute('transform', `translate(${m.dir * 9},0)`);
      g.append(shape);
      decorate(g, n, 4.6, [m.dir * 9, 0], false);
      const label = sv('text', {class: 'lbl', x: m.dir * 19});
      label.textContent = m.text;
      g.append(label);
      g.addEventListener('pointerenter', ev => { hoverHive(it); tip(n, ev); });
      g.addEventListener('pointermove', ev => tip(n, ev));
      g.addEventListener('pointerleave', () => { hoverHive(null); hideTip(); });
      g.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); selectHive(n.id); } });
      g.addEventListener('click', () => { if (!panned) selectHive(n.id); });
      it.el = g; hv.items.set(n.id, it); gNodes.append(g);
      // the branch from what it sits under
      const from = m.parent
        ? {x: b.ox + m.parent.x + m.dir * m.parent.w, y: b.oy + m.parent.y}
        : {x: b.ox + m.dir * b.rootW / 2, y: b.oy};
      const mid = (from.x + wx) / 2;
      const path = sv('path', {class: 'branch', d: `M${from.x} ${from.y}C${mid} ${from.y} ${mid} ${wy} ${wx} ${wy}`});
      gEdges.append(path);
      const parentId = m.parent ? m.parent.n.id : b.rootId;
      const wire = {el: path, a: parentId, b: n.id};
      hv.wires.push(wire); it.wires.push(wire);
      if (hv.items.has(parentId)) hv.items.get(parentId).wires.push(wire);
    }
  }
  // links across branches: what relies on what, and the rest
  for (const e of edges) {
    const a = hv.items.get(e.s), z = hv.items.get(e.t);
    if (!a || !z) continue;
    if (e.rel === 'part-of' && a.home === e.t) continue;   // already its branch
    const bad = e.rel === 'depends-on' && e.state && e.state !== 'fresh';
    const dx = z.cx - a.cx, dy = z.cy - a.cy, bend = 0.18;
    const qx = (a.cx + z.cx) / 2 - dy * bend, qy = (a.cy + z.cy) / 2 + dx * bend;
    const path = sv('path', {class: 'cross ' + (e.rel === 'depends-on' ? 'dep' : e.rel === 'evidence' ? 'evidence' : 'other') + (bad ? ' stale' : ''),
      d: `M${a.cx} ${a.cy}Q${qx} ${qy} ${z.cx} ${z.cy}`});
    if (e.rel === 'depends-on') path.setAttribute('marker-end', bad ? 'url(#ar-stale)' : 'url(#ar)');
    gEdges.append(path);
    const wire = {el: path, a: e.s, b: e.t};
    hv.wires.push(wire); a.wires.push(wire); z.wires.push(wire);
  }
}
function applyCam() {
  gview.setAttribute('transform', `translate(${cam.x},${cam.y}) scale(${cam.k})`);
  gview.classList.toggle('far', cam.k < 0.55);   // names too small to read: keep those that need attention
}
function fitHive(animate = true) {
  const box = gsvg.getBoundingClientRect();
  if (!hv.blocks.length || !box.width) return;
  let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
  for (const b of hv.blocks) {
    x0 = Math.min(x0, b.ox + b.x0); x1 = Math.max(x1, b.ox + b.x0 + b.w);
    y0 = Math.min(y0, b.oy + b.y0); y1 = Math.max(y1, b.oy + b.y0 + b.h);
  }
  const k = Math.max(0.2, Math.min(1.3, (box.width - 32) / (x1 - x0), (box.height - 32) / (y1 - y0)));
  moveCam({k, x: box.width / 2 - (x0 + x1) / 2 * k, y: box.height / 2 - (y0 + y1) / 2 * k}, animate);
}
let camAnim = 0;
function moveCam(to, animate, c = cam, apply = applyCam) {
  cancelAnimationFrame(camAnim);
  if (!animate || matchMedia('(prefers-reduced-motion: reduce)').matches) { Object.assign(c, to); apply(); return; }
  const from = {...c}, start = performance.now(), ease = t => 1 - Math.pow(1 - t, 3);
  const step = now => {
    const t = Math.min(1, (now - start) / 380), e = ease(t);
    c.k = from.k + (to.k - from.k) * e; c.x = from.x + (to.x - from.x) * e; c.y = from.y + (to.y - from.y) * e;
    apply();
    if (t < 1) camAnim = requestAnimationFrame(step);
  };
  camAnim = requestAnimationFrame(step);
}
function hoverHive(it) {
  it = it || (state.hiveSel ? hv.items.get(state.hiveSel) : null) || null;   // pointing at nothing: the selection
  hv.hover = it;
  const q = hv.q, match = n => !q || (n.title + ' ' + n.description + ' ' + n.tags.join(' ')).toLowerCase().includes(q);
  const near = it ? new Set([it.n.id, ...it.wires.flatMap(w => [w.a, w.b])]) : null;
  for (const [id, x] of hv.items) x.el.classList.toggle('dim', near ? !near.has(id) : !match(x.n));
  for (const w of hv.wires) {
    const on = !!it && it.wires.includes(w);
    w.el.classList.toggle('dim', !!near && !on);
    w.el.classList.toggle('hot', on);
  }
}


// ── the whole hive, live ─────────────────────────────────────────────────────
// The same items, laid out by pulls and pushes: an item pulls towards what it sits
// under and what it relies on, everything pushes everything else away, and each
// keeps the room its name takes, so names do not pile up. Each subject gathers into
// a shaded patch with its name on it. Drag an item and the rest follow; hover to
// light up what it connects to; click to open it on the map.
const gLive = document.getElementById('live');
const lHulls = document.getElementById('lhulls'), lEdges = document.getElementById('ledges');
const lNodes = document.getElementById('lnodes'), lNames = document.getElementById('lnames');
const lv = {nodes: [], links: [], hulls: [], alpha: 0, target: 0, raf: 0, built: false, drag: null, aspect: 1.3, refit: false};
// The layout takes the shape of the window: wider than tall when the window is
function liveAspect() {
  const box = gsvg.getBoundingClientRect();
  return box.width && box.height ? Math.max(0.5, Math.min(2.4, box.width / box.height)) : 1.3;
}
const lcam = {x: 0, y: 0, k: 1};
// The forces, in one place: how hard items push each other away (and how far), how hard they are
// held in, and how long and how stiff each kind of link is. Overlaps are undone by each item's box
// (its mark and its name), so the pushing only needs to give the drawing some air. Measured on a
// hive of 33 items (2026-11-28): stronger pushing only spread it out, so that it fitted the window
// at a zoom where no name could be shown; these keep it compact and still with nothing overlapping.
const LIVE = {push: 120, pushSubject: 400, reach: 400, hold: 0.04,
              tree: 70, treeSubject: 100, dep: 90, other: 90, kTree: 0.5, kDep: 0.04, kOther: 0.03,
              ring: 80, kOut: 0.2};   // a ring per level of the tree; how hard a branch keeps pointing outward
// The subject an item belongs to on the drawing: the one at the top of its parents.
// An item can carry several subjects, but it sits in one tree, and one patch.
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
// `previous` (id → where it is) is the layout already on screen: what is still there stays
// where it is and moves little while the change settles; what is new starts next to what
// it sits under, or in its subject's patch.
function buildLive(previous) {
  if (lv.built && !previous) return;
  lv.built = true;
  lv.aspect = liveAspect();
  const subjects = subjectNodes.filter(shownInHive);
  const R = 140 + 150 * Math.sqrt(subjects.length), sx = Math.sqrt(lv.aspect), sy = 1 / sx;
  const anchor = new Map(subjects.map((s, i) => {
    const a = 2 * Math.PI * i / Math.max(1, subjects.length) - Math.PI / 2;
    return [s.title, {x: Math.cos(a) * R * sx, y: Math.sin(a) * R * sy}];
  }));
  const placed = new Map(previous || []);
  const spot = (n, i, trail = new Set()) => {   // where a new item starts
    if (placed.has(n.id)) return placed.get(n.id);
    const j = i * 2.399963, d = n.section === 'subject' ? 0 : 50 + (i % 7) * 22;
    let at = null;
    if (previous) {
      const up = (parentsOf.get(n.id) || []).map(p => byId.get(p)).find(p => p && !trail.has(p.id));
      if (up) at = spot(up, i + 1, new Set(trail).add(n.id));
      else {   // no parent on screen: the middle of its subject's patch
        const mates = lv.nodes.filter(s => rootSubject(s.n) === rootSubject(n));
        if (mates.length) at = {x: mates.reduce((t, s) => t + s.x, 0) / mates.length, y: mates.reduce((t, s) => t + s.y, 0) / mates.length};
      }
    }
    at = at || anchor.get(rootSubject(n)) || {x: 0, y: 0};
    const out = {x: at.x + Math.cos(j) * d, y: at.y + Math.sin(j) * d};
    placed.set(n.id, out);
    return out;
  };
  lv.nodes = DATA.nodes.filter(shownInHive).map((n, i) => {
    const kept = previous && previous.has(n.id), at = spot(n, i);
    return {n, x: at.x, y: at.y, vx: 0, vy: 0, r: 7, deg: 0, still: 1, fresh: !!previous && !kept};
  });
  if (previous) {   // while a change settles, what is near an added item makes room; what is far holds still
    const added = lv.nodes.filter(s => s.fresh);
    for (const s of lv.nodes) if (!s.fresh) {
      const d = Math.min(Infinity, ...added.map(a => Math.hypot(a.x - s.x, a.y - s.y)));
      s.still = d < 140 ? 0.35 : d < 320 ? 0.1 : 0.02;
    }
  }
  const at = new Map(lv.nodes.map(s => [s.n.id, s]));
  lv.links = edges.filter(e => at.has(e.s) && at.has(e.t)).map(e => {
    const tree = e.rel === 'part-of', dep = e.rel === 'depends-on';
    // what sits under what holds things together; the links across hold them only loosely
    return {e, a: at.get(e.s), b: at.get(e.t), k: tree ? LIVE.kTree : dep ? LIVE.kDep : LIVE.kOther,
            len: tree ? (at.get(e.t).n.section === 'subject' ? LIVE.treeSubject : LIVE.tree) : dep ? LIVE.dep : LIVE.other};
  });
  lv.links.forEach(l => { l.a.deg++; l.b.deg++; });
  const subjectAt = new Map(lv.nodes.filter(x => x.n.section === 'subject').map(x => [x.n.title, x]));
  lv.nodes.forEach(x => { x.root = subjectAt.get(rootSubject(x.n)) || null; });
  if (!previous) radialSeed();
  pen.font = '12px system-ui, -apple-system, "Segoe UI", sans-serif';
  lv.nodes.forEach(s => {
    s.r = s.n.section === 'subject' ? 11 : 6 + Math.min(3, Math.max(0, s.deg - 1));
    s.text = s.n.title.length > 28 ? s.n.title.slice(0, 27).trimEnd() + '…' : s.n.title;
    s.tw = pen.measureText(s.text).width;
    // The room it takes: its mark, and its name under it as names are drawn at zoom 1. Nothing
    // overlaps anything at that zoom; zoomed out, the names that would are left out (labelsLive)
    s.bw = (s.n.section === 'subject' ? 2 * s.r : Math.max(2 * s.r, s.tw)) + 16;
    s.bh = 2 * s.r + 24;
  });
  lHulls.replaceChildren(); lNames.replaceChildren(); lEdges.replaceChildren(); lNodes.replaceChildren();
  lv.hulls = subjects.map(s => ({
    members: lv.nodes.filter(x => x.n === s || (!x.n.external && rootSubject(x.n) === s.title)),
    el: lHulls.appendChild(sv('path', {class: 'hull'})),
    name: (() => { const t = sv('text', {class: 'hullname'}); t.textContent = s.title; lNames.append(t); return t; })(),
    tw: widthOf(s.title, true),   // its name, as drawn: 14px bold, whatever the zoom
  }));
  for (const l of lv.links) {
    const bad = l.e.rel === 'depends-on' && l.e.state && l.e.state !== 'fresh';
    l.el = sv('path', {class: 'edge ' + (l.e.rel === 'part-of' ? 'tree' : l.e.rel === 'depends-on' ? 'dep' : l.e.rel === 'evidence' ? 'evidence' : 'other') + (bad ? ' stale' : '')});
    if (l.e.rel === 'depends-on') l.el.setAttribute('marker-end', bad ? 'url(#ar-stale)' : 'url(#ar)');
    lEdges.append(l.el);
  }
  for (const s of lv.nodes) {
    const n = s.n;
    const kind = looks(n);
    const g = sv('g', {class: 'node k-' + kind + STATE(n) + (n.section === 'done' ? ' done' : '') +
      (n.section === 'subject' ? ' subject' : '') + (n.external ? ' external' : ''), tabindex: '0', role: 'button'});
    g.setAttribute('aria-label', n.title + ', ' + KIND_LABEL[n.kind] + (n.stale ? ', needs review' : n.changed ? ', changed' : ''));
    g.append(sv('circle', {class: 'hit', r: s.r + 9}));
    g.append(sv('path', {class: 'shape', d: SHAPE_OF[kind](s.r)}));
    if (GLYPH[kind]) { const m = sv('text', {class: 'mark'}); m.textContent = GLYPH[kind]; g.append(m); }
    decorate(g, n, s.r);
    const label = sv('text', {class: 'lbl', y: s.r + 4});
    label.textContent = s.text;
    g.append(label);
    g.addEventListener('pointerenter', ev => { if (!lv.drag) { hoverLive(s); tip(n, ev); } });
    g.addEventListener('pointermove', ev => { if (!lv.drag) tip(n, ev); });
    g.addEventListener('pointerleave', () => { if (!lv.drag) { hoverLive(null); hideTip(); } });
    g.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); selectHive(n.id); } });
    s.el = g; s.lbl = label; lNodes.append(g);
  }
  // What was already there keeps its centre while a change settles: added items push their
  // neighbours a little, they do not slide the whole drawing
  const kept = lv.nodes.filter(s => !s.fresh);
  lv.hold = previous && kept.length
    ? {nodes: kept, x: kept.reduce((t, s) => t + s.x, 0) / kept.length, y: kept.reduce((t, s) => t + s.y, 0) / kept.length} : null;
  if (previous) { lv.alpha = 0.25; return; }   // a change: settle on screen, the rest held almost still
  lv.alpha = 1;
  for (let i = 0; i < 450; i++) tickLive();   // most of the settling happens before the first frame…
  lv.alpha = 0.3;                              // …the rest on screen
}
// A subject's tree, laid out the first time as a radial tree: what sits under the subject on a
// ring around it, what sits under those on the next ring out, each branch in a slice of its own
// sized by the leaves it holds, so no line crosses another to begin with
function radialSeed() {
  const kids = new Map();
  for (const l of lv.links) if (l.e.rel === 'part-of') {
    if (!kids.has(l.b)) kids.set(l.b, []);
    if (l.a !== l.b && !kids.get(l.b).includes(l.a)) kids.get(l.b).push(l.a);
  }
  const seen = new Set(), leaves = new Map();
  const count = x => {   // the leaves under an item: the room its branch needs
    if (leaves.has(x)) return leaves.get(x);
    seen.add(x);
    const mine = (kids.get(x) || []).filter(c => !seen.has(c));
    const n = mine.length ? mine.reduce((t, c) => t + count(c), 0) : 1;
    leaves.set(x, n); return n;
  };
  const placed = new Set();
  const lay = (x, depth, from, to) => {
    placed.add(x);
    const mine = (kids.get(x) || []).filter(c => !placed.has(c) && c.n.section !== 'subject');
    const total = mine.reduce((t, c) => t + leaves.get(c), 0) || 1;
    let a = from;
    for (const c of mine) {
      const span = (to - from) * leaves.get(c) / total, mid = a + span / 2;
      const r = LIVE.treeSubject + LIVE.ring * depth, centre = x.root || x;   // rings around the subject
      c.x = centre.x + Math.cos(mid) * r; c.y = centre.y + Math.sin(mid) * r;
      lay(c, depth + 1, a, a + span);
      a += span;
    }
  };
  for (const root of lv.nodes.filter(x => x.n.section === 'subject')) {
    seen.clear(); count(root);
    lay(root, 0, -Math.PI / 2, 3 * Math.PI / 2);
  }
}
function tickLive() {
  const N = lv.nodes, A = lv.alpha;
  for (let i = 0; i < N.length; i++) {
    const p = N[i];
    for (let j = i + 1; j < N.length; j++) {
      const q = N[j];
      let dx = q.x - p.x, dy = q.y - p.y, d2 = dx * dx + dy * dy;
      if (d2 < 0.01) { dx = (i - j) * 0.1; dy = 0.1; d2 = dx * dx + dy * dy; }
      if (d2 > LIVE.reach * LIVE.reach) continue;   // farther than that: nothing worth pushing
      const w = -(p.n.section === 'subject' || q.n.section === 'subject' ? LIVE.pushSubject : LIVE.push) * A / d2;
      p.vx += dx * w; p.vy += dy * w; q.vx -= dx * w; q.vy -= dy * w;
    }
  }
  // A branch keeps pointing outward: what sits under an item is drawn to the spot past it, away
  // from its subject, so leaves fan out around their parent instead of folding back across others
  for (const l of lv.links) {
    const child = l.a, parent = l.b, root = parent.root;
    if (l.e.rel !== 'part-of' || !root || parent === root || child === lv.drag) continue;
    let ux = parent.x - root.x, uy = parent.y - root.y;
    const u = Math.hypot(ux, uy) || 1;
    ux /= u; uy /= u;
    const tx = parent.x + ux * l.len, ty = parent.y + uy * l.len;
    child.vx += (tx - child.x) * LIVE.kOut * A; child.vy += (ty - child.y) * LIVE.kOut * A;
  }
  for (const l of lv.links) {
    let dx = l.b.x + l.b.vx - l.a.x - l.a.vx, dy = l.b.y + l.b.vy - l.a.y - l.a.vy;
    const d = Math.sqrt(dx * dx + dy * dy) || 1, f = (d - l.len) / d * A * l.k, bias = l.a.deg / (l.a.deg + l.b.deg);
    dx *= f; dy *= f;
    l.b.vx -= dx * bias; l.b.vy -= dy * bias; l.a.vx += dx * (1 - bias); l.a.vy += dy * (1 - bias);
  }
  for (const s of N) {
    // Held in, a little more across the short side: subjects, and what floats free of one. What
    // sits in a subject's tree follows its subject, and so keeps its shape around it
    const lean = Math.sqrt(lv.aspect), held = s.n.section === 'subject' || !s.root ? 1 : 0.15;
    s.vx -= s.x * LIVE.hold * A * held / lean; s.vy -= s.y * LIVE.hold * A * held * lean;
    if (s === lv.drag) { s.vx = s.vy = 0; continue; }
    const m = s.still || 1;   // what was on screen before a change moves little while it settles
    s.vx *= 0.6; s.vy *= 0.6; s.x += s.vx * m; s.y += s.vy * m;
  }
  // Nothing sits on anything, names included: each item keeps the box its mark and its name
  // take. An overlap is undone the way the two sit from each other, side by side or one above
  // the other for their boxes' shape: undone the shorter way, wide boxes would stack in columns
  for (let pass = 0; pass < 3; pass++) for (let i = 0; i < N.length; i++) for (let j = i + 1; j < N.length; j++) {
    const p = N[i], q = N[j];
    const dx = q.x - p.x, dy = q.y + q.bh / 2 - p.y - p.bh / 2;
    const ox = (p.bw + q.bw) / 2 + 4 - Math.abs(dx), oy = (p.bh + q.bh) / 2 + 4 - Math.abs(dy);
    if (ox <= 0 || oy <= 0) continue;
    const mp = p === lv.drag ? 0 : p.still || 1, mq = q === lv.drag ? 0 : q.still || 1;
    const share = mp + mq ? [mp / (mp + mq), mq / (mp + mq)] : [0.5, 0.5];
    if (Math.abs(dx) / (p.bw + q.bw) > Math.abs(dy) / (p.bh + q.bh)) { const m = (dx < 0 ? -1 : 1) * ox; p.x -= m * share[0]; q.x += m * share[1]; }
    else { const m = (dy < 0 ? -1 : 1) * oy; p.y -= m * share[0]; q.y += m * share[1]; }
  }
  if (lv.hold && !lv.drag) {
    let x = 0, y = 0;
    for (const s of lv.hold.nodes) { x += s.x; y += s.y; }
    x = lv.hold.x - x / lv.hold.nodes.length; y = lv.hold.y - y / lv.hold.nodes.length;
    for (const s of N) { s.x += x; s.y += y; }
  }
  lv.alpha += (lv.target - lv.alpha) * 0.03;
}
function hull(points) {   // the convex hull (monotone chain)
  if (points.length < 3) return points;
  const p = points.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [], upper = [];
  for (const q of p) { while (lower.length > 1 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0) lower.pop(); lower.push(q); }
  for (const q of p.reverse()) { while (upper.length > 1 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0) upper.pop(); upper.push(q); }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}
function drawLive() {
  for (const s of lv.nodes) s.el.setAttribute('transform', `translate(${s.x},${s.y})`);
  for (const l of lv.links) {
    const dx = l.b.x - l.a.x, dy = l.b.y - l.a.y, d = Math.sqrt(dx * dx + dy * dy) || 1, ux = dx / d, uy = dy / d;
    const end = l.b.r + (l.e.rel === 'depends-on' ? 5 : 2);
    l.el.setAttribute('d', `M${l.a.x + ux * (l.a.r + 2)} ${l.a.y + uy * (l.a.r + 2)}L${l.b.x - ux * end} ${l.b.y - uy * end}`);
  }
  for (const h of lv.hulls) {
    const pts = hull(h.members.map(s => [s.x, s.y]));
    h.el.setAttribute('d', pts.length === 1 ? `M${pts[0][0]} ${pts[0][1]}l0.01 0` : 'M' + pts.map(p => p.join(' ')).join('L') + 'Z');
    const top = Math.min(...h.members.map(s => s.y)), xs = h.members.map(s => s.x);
    h.nx = (Math.min(...xs) + Math.max(...xs)) / 2; h.ny = top - 30 / Math.max(lcam.k, 0.6);
    h.name.setAttribute('x', h.nx); h.name.setAttribute('y', h.ny);
  }
  labelsLive();
}
function frameLive() {
  tickLive(); drawLive();
  if (lv.refit) fitLive(false);   // while it settles into its shape, the camera keeps all of it in view
  lv.raf = (lv.alpha > 0.003 || lv.target > 0) && mode === 'hive' && layout === 'live' ? requestAnimationFrame(frameLive) : 0;
  if (!lv.raf) { lv.refit = false; lv.hold = null; lv.nodes.forEach(s => { s.still = 1; }); }   // settled: free again
}
function heatLive(alpha) {
  lv.alpha = Math.max(lv.alpha, alpha);
  if (!lv.raf && mode === 'hive' && layout === 'live') lv.raf = requestAnimationFrame(frameLive);
}
const markScale = k => Math.max(1, 0.6 / k);   // how much a mark is drawn larger, zoomed out, to stay visible
function applyLiveCam() {
  gLive.setAttribute('transform', `translate(${lcam.x},${lcam.y}) scale(${lcam.k})`);
  gLive.style.setProperty('--ms', markScale(lcam.k).toFixed(3));   // a mark is never drawn smaller than about 4px
  gLive.style.setProperty('--hs', (1.4 / lcam.k).toFixed(3));        // the touch area: about 22px around, whatever the zoom
  lNames.style.fontSize = (14 / lcam.k) + 'px';
  lNames.style.setProperty('--hsw', (4 / lcam.k) + 'px');   // its halo stays 4px on screen, as the name stays 14px
  labelsLive();
}
function fitLive(animate = true) {
  const box = gsvg.getBoundingClientRect();
  if (!lv.nodes.length || !box.width) return;
  // The marks and the names under them. A name is a fixed size on screen, so the room
  // it takes in the drawing depends on the zoom being chosen: settle it in a few rounds.
  let k = 1, x0, x1, y0, y1;
  for (let round = 0; round < 4; round++) {
    x0 = 1e9; x1 = -1e9; y0 = 1e9; y1 = -1e9;
    for (const s of lv.nodes) {
      const half = (s.tw || 0) / 2 / k;
      x0 = Math.min(x0, s.x - half); x1 = Math.max(x1, s.x + half);
      y0 = Math.min(y0, s.y); y1 = Math.max(y1, s.y + s.r + 18 / k);
    }
    // room around the edges for the patches' shading and the subjects' names
    k = Math.max(0.12, Math.min(1.6, (box.width - 70) / (x1 - x0 + 1), (box.height - 90) / (y1 - y0 + 1)));
  }
  moveCam({k, x: box.width / 2 - (x0 + x1) / 2 * k, y: box.height / 2 - (y0 + y1) / 2 * k}, animate, lcam, applyLiveCam);
}
// Open where names can be read: all of it, when it fits at a zoom where names show; else at
// zoom 1 on the middle of the largest subject, every name in view shown (⤢ shows all of it)
function openLive() {
  fitLive(false);
  if (lcam.k >= 0.9) { lv.refit = true; return; }
  const largest = lv.hulls.slice().sort((a, b) => b.members.length - a.members.length)[0];
  const here = largest && largest.members.length ? largest.members : lv.nodes, box = gsvg.getBoundingClientRect();
  const cx = here.reduce((t, s) => t + s.x, 0) / here.length, cy = here.reduce((t, s) => t + s.y, 0) / here.length;
  lv.refit = false;
  moveCam({k: 1, x: box.width / 2 - cx, y: box.height / 2 - cy}, false, lcam, applyLiveCam);
}
// Names are drawn at one readable size whatever the zoom, and placed like on a map:
// most important first (what you point at and what it connects to, then what needs
// review, then the best connected), each only where it touches no name already
// placed, nor a subject's name. Zoomed out you get every name that fits cleanly;
// zoom in and the rest appear.
let lastNear = null;
function labelsLive(near = lastNear) {
  lastNear = near;
  const k = lcam.k, placed = [], ms = markScale(k);
  gLive.style.setProperty('--lfs', (12 / k) + 'px');
  gLive.style.setProperty('--lsw', (3 / k) + 'px');
  for (const s of lv.nodes) {   // every mark is a place no other name goes
    const half = s.r * ms * k + 3, cx = lcam.x + s.x * k, cy = lcam.y + s.y * k;
    placed.push({x: cx - half, y: cy - half, w: 2 * half, h: 2 * half, own: s});
  }
  // A subject's name too is placed, never drawn over another: the largest subject first, then each
  // where it covers no name already placed. Zoomed out, the rest wait until there is room for them
  const names = [];
  const bySize = lv.hulls.filter(h => h.nx !== undefined).sort((a, b) => b.members.length - a.members.length);
  for (const h of bySize) {
    const w = h.tw + 8, x = lcam.x + h.nx * k - w / 2, y = lcam.y + h.ny * k - 16, r = {x, y, w, h: 20};
    const free = names.every(o => x + w < o.x || o.x + o.w < x || r.y + r.h < o.y || o.y + o.h < r.y);
    h.name.classList.toggle('hide', !free);
    if (free) { names.push(r); placed.push(r); }
  }
  const rank = s => (near && near.has(s.n.id) ? 0 : s.n.stale || s.n.changed ? 1 : 2) * 1000 - s.deg;
  const order = lv.nodes.filter(s => s.n.section !== 'subject').sort((a, b) => rank(a) - rank(b));
  const clear = (list, x, y, w, h, s) => list.every(r => r.own === s || x + w < r.x || r.x + r.w < x || y + h < r.y || r.y + r.h < y);
  for (const s of order) {
    const w = s.tw + 6, x = lcam.x + s.x * k - w / 2, y = lcam.y + (s.y + s.r * ms) * k + 2, h = 15;
    // What you point at and what it connects to may cover a mark, never another name: two names
    // drawn over each other are no name at all. Zoom in and the rest have room
    const show = clear(placed, x, y, w, h, s) || (near && near.has(s.n.id) && clear(names, x, y, w, h, s));
    s.el.classList.toggle('named', !!show);
    if (show) { const r = {x, y, w, h}; placed.push(r); names.push(r); s.lbl.setAttribute('y', s.r * ms + 2 / k); }
  }
}
function hoverLive(s) {
  s = s || (state.hiveSel ? lv.nodes.find(x => x.n.id === state.hiveSel) : null) || null;   // pointing at nothing: the selection
  const q = hv.q, match = n => !q || (n.title + ' ' + n.description + ' ' + n.tags.join(' ')).toLowerCase().includes(q);
  let near = null;
  if (s) {
    near = new Set([s.n.id]);
    lv.links.forEach(l => { if (l.a === s) near.add(l.b.n.id); if (l.b === s) near.add(l.a.n.id); });
  }
  for (const x of lv.nodes) x.el.classList.toggle('dim', near ? !near.has(x.n.id) : !match(x.n));
  for (const l of lv.links) {
    l.el.classList.toggle('dim', near ? !(l.a === s || l.b === s) : !!q && !(match(l.a.n) && match(l.b.n)));
    l.el.classList.toggle('hot', !!near && (l.a === s || l.b === s));
  }
  labelsLive(near || (q ? new Set(lv.nodes.filter(x => match(x.n)).map(x => x.n.id)) : null));
}

// ── one view, two layouts ────────────────────────────────────────────────────
let layout = 'live';
try { if (localStorage.getItem('hive-layout') === 'mindmap') layout = 'mindmap'; } catch (e) { /* a file: page may refuse */ }
const fingers = matchMedia('(pointer: coarse)').matches;
const HINTS = fingers ? {
  live: 'Tap an item to light up what it connects to · pinch or + − to zoom · drag to move around · double-tap to fit',
  mindmap: 'Tap an item to light up what it connects to · pinch or + − to zoom · drag to move around · double-tap to fit',
} : {
  live: 'Click an item to light up what it connects to · double-click to open it on the map · drag an item and the rest follow · scroll to zoom',
  mindmap: 'Click an item to light up what it connects to · double-click to open it on the map · drag to move · scroll to zoom',
};
function setLayout(l) {
  layout = l;
  try { localStorage.setItem('hive-layout', l); } catch (e) { /* a file: page may refuse */ }
  for (const name of ['live', 'mindmap']) {
    const b = document.getElementById('layout-' + name);
    b.classList.toggle('on', name === l); b.setAttribute('aria-selected', name === l);
  }
  gview.classList.toggle('hide', l !== 'mindmap');
  gLive.classList.toggle('hide', l !== 'live');
  document.getElementById('hivehint').textContent = HINTS[l];
  if (mode === 'hive') showLayout();
}
function showLayout() {
  if (layout === 'live') {
    const first = !lv.built;
    buildLive(); drawLive();
    if (first) openLive(); else applyLiveCam();
    heatLive(0.3);
  } else {
    const first = !hv.built;
    buildHive();
    if (first) fitHive(false); else applyCam();
  }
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
  if (lv.built) lv.nodes.forEach(s => s.el.classList.toggle('sel', s.n.id === state.hiveSel));
  if (hv.built) for (const [key, it] of hv.items) it.el.classList.toggle('sel', key === state.hiveSel);
  if (layout === 'live' && lv.built) hoverLive(null);
  if (layout === 'mindmap' && hv.built) hoverHive(null);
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
  const box = gsvg.getBoundingClientRect(), c = camNow();
  const s = layout === 'live' ? lv.nodes.find(x => x.n.id === id) : null, it = layout === 'live' ? null : hv.items.get(id);
  const at = s ? {x: s.x, y: s.y} : it ? {x: it.cx, y: it.cy} : null;
  if (!at || !box.width) return;
  lv.refit = false;
  const k = Math.max(c.k, 1);
  moveCam({k, x: box.width / 2 - at.x * k, y: box.height / 2 - at.y * k}, true, c, applyNow);
}
addEventListener('keydown', ev => {
  if (ev.key === 'Escape' && mode === 'hive' && state.hiveSel && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) selectHive(null);
});
document.getElementById('layout-live').addEventListener('click', () => setLayout('live'));
document.getElementById('layout-mindmap').addEventListener('click', () => setLayout('mindmap'));
function hiveQuery(text) {
  hv.q = text.trim().toLowerCase();
  if (layout === 'live' && lv.built) hoverLive(null);
  if (layout === 'mindmap' && hv.built) hoverHive(null);
}

// Moving around: drag the background to pan, scroll to zoom; in the live layout,
// drag an item to move it (the rest follow)
let panning = null, panned = false, dragging = null;
const camNow = () => (layout === 'live' ? lcam : cam);
const applyNow = () => (layout === 'live' ? applyLiveCam() : applyCam());
// Zoom by `f` around a point on screen (default: the middle of the drawing)
function zoomAt(f, sx, sy) {
  cancelAnimationFrame(camAnim); lv.refit = false;
  const c = camNow(), box = gsvg.getBoundingClientRect();
  const x = sx ?? box.width / 2, y = sy ?? box.height / 2, k = Math.max(0.1, Math.min(4, c.k * f));
  moveCam({k, x: x - (x - c.x) * k / c.k, y: y - (y - c.y) * k / c.k}, true, c, applyNow);
}
// The item drawn nearest a point on screen, within a finger's reach
function nearestItem(clientX, clientY, reach = 30) {
  const box = gsvg.getBoundingClientRect(), x = clientX - box.left, y = clientY - box.top;
  let best = null, gap = reach;
  if (layout === 'live') for (const s of lv.nodes) {
    const d = Math.hypot(lcam.x + s.x * lcam.k - x, lcam.y + s.y * lcam.k - y);
    if (d < gap) { gap = d; best = s.n.id; }
  } else for (const [id, it] of hv.items) {
    const d = Math.hypot(cam.x + it.cx * cam.k - x, cam.y + it.cy * cam.k - y);
    if (d < gap) { gap = d; best = id; }
  }
  return best;
}
const fingersDown = new Map();   // the pointers on the drawing: two of them pinch
let pinch = null, lastTap = null;
gsvg.addEventListener('pointerdown', ev => {
  fingersDown.set(ev.pointerId, {x: ev.clientX, y: ev.clientY});
  if (fingersDown.size === 2) {   // two fingers: zoom around the point between them
    const [a, b] = [...fingersDown.values()], c = camNow();
    pinch = {d: Math.hypot(a.x - b.x, a.y - b.y) || 1, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2, cam: {...c}};
    panned = true; dragging = null; lv.drag = null; hideTip(); cancelAnimationFrame(camAnim); lv.refit = false;
    return;
  }
  if (fingersDown.size > 2) return;
  panning = {x: ev.clientX, y: ev.clientY, x0: ev.clientX, y0: ev.clientY, touch: ev.pointerType !== 'mouse'}; panned = false;
  const g = layout === 'live' && ev.target.closest && ev.target.closest('#live .node');
  dragging = g ? lv.nodes.find(s => s.el === g) : null;
});
gsvg.addEventListener('pointermove', ev => {
  if (fingersDown.has(ev.pointerId)) fingersDown.set(ev.pointerId, {x: ev.clientX, y: ev.clientY});
  if (pinch && fingersDown.size >= 2) {
    const [a, b] = [...fingersDown.values()], box = gsvg.getBoundingClientRect(), c = camNow(), o = pinch.cam;
    const k = Math.max(0.1, Math.min(4, o.k * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d));
    // what was under the fingers when they came down stays under them
    const px = (pinch.mx - box.left - o.x) / o.k, py = (pinch.my - box.top - o.y) / o.k;
    c.k = k; c.x = (a.x + b.x) / 2 - box.left - px * k; c.y = (a.y + b.y) / 2 - box.top - py * k;
    applyNow();
    return;
  }
  if (!panning) return;
  const dx = ev.clientX - panning.x, dy = ev.clientY - panning.y;
  // a finger is never still: it has to travel further than a mouse before it moves anything
  if (!panned && Math.hypot(ev.clientX - panning.x0, ev.clientY - panning.y0) < (panning.touch ? 10 : 4)) return;
  if (!panned) { panned = true; gsvg.setPointerCapture(ev.pointerId); hideTip(); if (dragging) { lv.drag = dragging; lv.hold = null; } lv.refit = false; }
  panning = {...panning, x: ev.clientX, y: ev.clientY};
  if (dragging) { dragging.x += dx / lcam.k; dragging.y += dy / lcam.k; lv.target = 0.12; heatLive(0.25); drawLive(); return; }
  const c = camNow(); c.x += dx; c.y += dy; applyNow();
});
function lift(ev) {
  fingersDown.delete(ev.pointerId);
  if (pinch) {   // the pinch ends when a finger lifts; neither finger's lift is a tap
    if (fingersDown.size < 2) { pinch = null; panning = null; dragging = null; setTimeout(() => { panned = false; }, 0); }
    return;
  }
  const tap = panning && !panned && ev.type === 'pointerup';
  // a tap on an item: the one whose mark is nearest, not whichever touch area was drawn on top
  if (tap && dragging) selectHive(nearestItem(ev.clientX, ev.clientY) ?? dragging.n.id);
  else if (tap && !(ev.target.closest && ev.target.closest('#live .node,#view .node,.root'))) {
    // a tap beside the items: the nearest one within reach; on nothing, it clears the selection,
    // and a second tap fits it all
    const id = panning.touch ? nearestItem(ev.clientX, ev.clientY) : null;
    if (id !== null) selectHive(id);
    else if (state.hiveSel) selectHive(null);
    if (id === null && panning.touch) {
      const now = performance.now();
      if (lastTap && now - lastTap.t < 350 && Math.hypot(ev.clientX - lastTap.x, ev.clientY - lastTap.y) < 30) {
        lastTap = null; if (layout === 'live') fitLive(); else fitHive();
      } else lastTap = {t: now, x: ev.clientX, y: ev.clientY};
    }
  }
  panning = null; dragging = null; lv.drag = null; lv.target = 0;
  setTimeout(() => { panned = false; }, 0);
}
gsvg.addEventListener('pointerup', lift);
gsvg.addEventListener('pointercancel', lift);
document.getElementById('zoom-in').addEventListener('click', () => zoomAt(1.5));
document.getElementById('zoom-out').addEventListener('click', () => zoomAt(1 / 1.5));
document.getElementById('zoom-fit').addEventListener('click', () => (layout === 'live' ? fitLive() : fitHive()));
gsvg.addEventListener('wheel', ev => {
  ev.preventDefault();
  cancelAnimationFrame(camAnim);
  lv.refit = false;
  const c = camNow(), box = gsvg.getBoundingClientRect(), mx = ev.clientX - box.left, my = ev.clientY - box.top;
  const k = Math.max(0.1, Math.min(4, c.k * Math.exp(-ev.deltaY * 0.0015)));
  c.x = mx - (mx - c.x) * k / c.k; c.y = my - (my - c.y) * k / c.k; c.k = k; applyNow();
}, {passive: false});
gsvg.addEventListener('dblclick', ev => {   // on an item: open it on the map; on nothing: fit it all
  const g = ev.target.closest && ev.target.closest('#live .node,#view .node,.root');
  if (g) {
    const s = lv.nodes.find(x => x.el === g), it = [...hv.items].find(([, x]) => x.el === g);
    const id = layout === 'live' ? s && s.n.id : it && it[0];
    if (id) go(id);
    return;
  }
  if (layout === 'live') fitLive(); else fitHive();
});
document.getElementById('fit').addEventListener('click', () => (layout === 'live' ? fitLive() : fitHive()));

// ── which tags the drawing shows ─────────────────────────────────────────────
const tagBtn = document.getElementById('tagbtn'), tagMenu = document.getElementById('tagmenu');
function applyTags() {
  try { localStorage.setItem('hive-hidden-tags', JSON.stringify([...hiddenTags])); } catch (e) { /* a file: page may refuse */ }
  tagBtn.textContent = hiddenTags.size ? `Tags · ${hiddenTags.size} hidden` : 'Tags';
  tagBtn.classList.toggle('some', hiddenTags.size > 0);
  rootOf.clear();
  if (lv.built) {
    const shown = new Map(lv.nodes.map(s => [s.n.id, {x: s.x, y: s.y}]));
    buildLive(shown);
    if (mode === 'hive' && layout === 'live') { drawLive(); applyLiveCam(); hoverLive(null); lv.refit = true; heatLive(0.35); }
  }
  if (hv.built) { resetMindmap(); if (mode === 'hive' && layout === 'mindmap') { buildHive(); fitHive(); hoverHive(null); } }
}
function renderTagMenu() {
  const count = t => DATA.nodes.filter(n => n.section !== 'subject' && n.tags.includes(t)).length;
  const tags = subjectNodes.map(s => s.title);
  const box = (t, on) => {
    const input = el('input', {type: 'checkbox'});
    input.checked = on;
    input.addEventListener('change', () => { if (input.checked) hiddenTags.delete(t); else hiddenTags.add(t); applyTags(); });
    return el('label', {}, input, el('span', {text: '@' + t}), el('span', {class: 'n', text: String(count(t))}));
  };
  const all = el('button', {class: 'btn', text: 'Show all', on: {click: () => { hiddenTags.clear(); renderTagMenu(); applyTags(); }}});
  const none = el('button', {class: 'btn', text: 'Hide all', on: {click: () => { tags.forEach(t => hiddenTags.add(t)); renderTagMenu(); applyTags(); }}});
  tagMenu.replaceChildren(el('div', {class: 'row'}, all, none), ...tags.map(t => box(t, !hiddenTags.has(t))));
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
function resetMindmap() {
  hv.built = false; hv.items.clear(); hv.blocks = []; hv.wires = [];
  gBlocks.replaceChildren(); gEdges.replaceChildren(); gNodes.replaceChildren();
}
function setFull(on, remember = true) {
  document.body.classList.toggle('full', on);
  fullBtn.textContent = on ? '⤡ Exit full view' : '⤢ Full view';
  fullBtn.setAttribute('aria-pressed', String(on));
  if (remember) try { localStorage.setItem('hive-full', on ? '1' : ''); } catch (e) { /* a file: page may refuse */ }
  if (mode === 'brain' && current !== null) render(null, false);
  if (mode === 'hive') {
    if (layout === 'live') { lv.aspect = liveAspect(); lv.refit = true; fitLive(false); heatLive(0.35); }
    else { resetMindmap(); showLayout(); }
  }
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
}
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
  const shown = lv.built ? new Map(lv.nodes.map(s => [s.n.id, {x: s.x, y: s.y}])) : null;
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
  if (shown) {
    buildLive(shown);
    if (mode === 'hive' && layout === 'live') { drawLive(); applyLiveCam(); hoverLive(null); heatLive(0.25); }
  }
  if (hv.built) { resetMindmap(); if (mode === 'hive' && layout === 'mindmap') { buildHive(); applyCam(); hoverHive(null); } }
  selectHive(state.hiveSel);   // kept while the item is there, its card said again
  if (act.open && act.target && !byId.has(act.target)) { act.open = null; act.message = message('err', 'The item you were acting on is gone.'); }
  renderAct();
  light(touched || [], 'pulse', 2600);
}
// Light up items wherever they are drawn: on the map, in the live layout, in the mind maps
function light(ids, cls, ms) {
  for (const id of ids) {
    const s = lv.nodes.find(x => x.n.id === id), it = hv.items.get(id);
    for (const e of [live.get(id), s && s.el, it && it.el]) {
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
  if (!DATA.live || !window.EventSource) return;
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
