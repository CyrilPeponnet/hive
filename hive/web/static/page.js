'use strict';
let DATA = JSON.parse(document.getElementById('data').textContent);
// The hive in a browser. Two drawings in the middle (Map: one item and what is around it; Whole hive:
// every topic an area, every item a mark), the topics and tags on the left, and an inspector on the
// right for whatever is selected. Everything that comes from the hive is inserted as text, never as HTML.

// ── basics ───────────────────────────────────────────────────────────────────
const NS = 'http://www.w3.org/2000/svg';
function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'text') e.textContent = v; else if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid) e.append(kid);
  return e;
}
function sv(tag, attrs) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; }
const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
const cut = (t, k) => (t.length > k ? t.slice(0, k - 1).replace(/\s+\S*$/, '').replace(/[\s,;:]+$/, '') + '…' : t);
// Every date in the reader's own time: "5 Nov", with the year when it is not this one
function dayOf(stamp) {
  const d = stamp ? new Date(stamp.length === 10 ? stamp + 'T12:00:00' : stamp) : null;
  if (!d || isNaN(d)) return stamp || '';
  return d.toLocaleDateString(undefined, {day: 'numeric', month: 'short', ...(d.getFullYear() === new Date().getFullYear() ? {} : {year: 'numeric'})});
}
const whenOf = stamp => stamp ? new Date(stamp).toLocaleString() : '';
const UNITS = {min: 'minute', h: 'hour', d: 'day', w: 'week', m: 'month', y: 'year'};
const DURATION = /^(\d+)(min|[hdwmy])$/;
const span = d => { const m = DURATION.exec(d || ''); return m ? plural(+m[1], UNITS[m[2]]) : d; };
// When an item to remind in `d` from now is getting old, as `x-hive-remind-at` will say it
function remindAt(d) {
  const m = DURATION.exec(d || ''), at = new Date();
  if (!m) return '';
  const k = +m[1], step = {min: () => at.setMinutes(at.getMinutes() + k), h: () => at.setHours(at.getHours() + k), d: () => at.setDate(at.getDate() + k),
    w: () => at.setDate(at.getDate() + 7 * k), m: () => at.setMonth(at.getMonth() + k), y: () => at.setFullYear(at.getFullYear() + k)};
  step[m[2]]();
  return at.toISOString();
}
function agoOf(stamp) {
  const days = Math.floor((Date.now() - new Date(stamp)) / 864e5);
  if (isNaN(days)) return '';
  return days < 1 ? 'today' : days < 14 ? plural(days, 'day') + ' ago' : days < 60 ? plural(Math.floor(days / 7), 'week') + ' ago'
    : days < 730 ? plural(Math.floor(days / 30), 'month') + ' ago' : plural(Math.floor(days / 365), 'year') + ' ago';
}
const byWho = who => (who === 'You' ? 'you' : who);
const $ = id => document.getElementById(id);
const typing = () => /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) || document.activeElement.isContentEditable
  || !!document.activeElement.closest('.apanel');
const store = {
  get(key, fallback) { try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch (e) { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage may be refused */ } },
};
const ICONS = {
  tool: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.1L4 16.7 7.3 20l5.3-5.3a4 4 0 0 0 5.1-5.4l-2.4 2.4-2.6-.7-.7-2.6z"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m10.8 12.2 8.7-8.7M17 6l3 3M14.5 8.5l2 2"/>',
  book: '<path d="M12 6.5C10.5 5 8 4.5 4 4.5v14c4 0 6.5.5 8 2 1.5-1.5 4-2 8-2v-14c-4 0-6.5.5-8 2z"/><path d="M12 6.5v14"/>',
  branch: '<circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="6" r="2.2"/><path d="M6 4v11.8M18 8.2c0 5-6 4.5-11.2 8.3"/>',
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/>',
  full: '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>',
  alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16.2h.01"/>',
  circle: '<circle cx="12" cy="12" r="8"/>',
  read: '<path d="M7 17 17 7M9 7h8v8"/>',
  cleanup: '<path d="M14.5 3.5 20.5 9.5 12 18H6v-6z"/><path d="M3 21l3-3M9.5 8.5l6 6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  auto: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  up: '<path d="M6 15l6-6 6 6"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  down: '<path d="M6 9l6 6 6-6"/>',
  pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  ban: '<circle cx="12" cy="12" r="9"/><path d="m5.6 5.6 12.8 12.8"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M3 3l18 18"/><path d="M10.6 5.1A10.5 10.5 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-2.7 3.6M6.6 6.6C3.8 8.4 2 12 2 12s3.5 7 10 7c1.8 0 3.4-.5 4.8-1.3"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  outline: '<circle cx="12" cy="12" r="8" stroke-dasharray="3.2 3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  dots: '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
  fit: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  legend: '<circle cx="7" cy="7" r="3"/><rect x="14" y="4" width="6" height="6" rx="1"/><path d="M7 14l3 6H4z"/><path d="M14 17h6"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
  shield: '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.3 7.5 9.5 4.4-1.2 7.5-4.9 7.5-9.5V6z"/><path d="m9 12 2 2 4-4"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
  map: '<rect x="8.5" y="3" width="7" height="5" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/><rect x="14" y="16" width="7" height="5" rx="1"/><path d="M12 8v4M6.5 16v-2h11v2"/>',
  hive: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="8" r="2.5"/><circle cx="9" cy="18" r="2.5"/><path d="M8.4 6.5l7.2 1.2M6.8 8.4l1.5 7.2M16.4 10l-5.6 6.2"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
  tag: '<path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8.3 8.3a1 1 0 0 1 0 1.4l-7.3 7.3a1 1 0 0 1-1.4 0z"/><circle cx="8" cy="8" r="1.4"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.2h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  trash: '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5M10 11v5M14 11v5"/>',
  later: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M8 3v4M16 3v4M9 14.5h6M13 12.5l2 2-2 2"/>',
  dockright: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M14 4v16"/><path d="M14 4h5a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-5z" fill="currentColor" stroke="none" opacity=".35"/>',
  dockbottom: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 13h18"/><path d="M3 13h18v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" fill="currentColor" stroke="none" opacity=".35"/>',
  dockfloat: '<rect x="3" y="4" width="18" height="16" rx="2" stroke-dasharray="2.6 2.2"/><rect x="7" y="8" width="10" height="8" rx="1.2" fill="currentColor" fill-opacity=".35"/>',
  pin: '<path d="M12 17v5M8 3h8l-1 6 3 3v2H6v-2l3-3z"/>',
  play: '<path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none"/>',
  pause: '<path d="M8 5.5v13M16 5.5v13" stroke-width="3"/>',
  prev: '<path d="M15 6l-6 6 6 6"/>',
  next: '<path d="M9 6l6 6-6 6"/>',
  first: '<path d="M6 5v14M17 6l-6 6 6 6"/>',
  last: '<path d="M18 5v14M7 6l6 6-6 6"/>',
  target: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
  unwatch: '<path d="M3 3l18 18M10.6 6.1A9.8 9.8 0 0 1 12 6c5 0 9 6 9 6a17 17 0 0 1-3.2 3.7M6.6 6.6A17 17 0 0 0 3 12s4 6 9 6a9.3 9.3 0 0 0 4.4-1.1M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  file: '<path d="M14 3H7a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7z"/><path d="M14 3v4h4"/>',
  sync: '<path d="M20 11A8 8 0 0 0 6.3 6.3L4 8.5M4 4v4.5h4.5"/><path d="M4 13a8 8 0 0 0 13.7 4.7l2.3-2.2M20 20v-4.5h-4.5"/>',
  reload: '<path d="M20 12a8 8 0 1 1-2.3-5.7"/><path d="M20 4v4h-4"/>',
  free: '<circle cx="6" cy="7" r="2"/><circle cx="17" cy="5" r="2"/><circle cx="11" cy="13" r="2"/><circle cx="18" cy="17" r="2"/><circle cx="5" cy="18" r="2"/>',
  cog: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  term: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M13 15h4"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  plug: '<path d="M9 2v6M15 2v6M6 8h12v3a6 6 0 0 1-12 0zM12 17v5"/>',
  bot: '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 8V4.5M9 13v1.5M15 13v1.5M2 13v2M22 13v2"/><circle cx="12" cy="3.5" r="1"/>',
  shield: '<path d="M12 3l7.5 2.8v5.4c0 4.6-3.1 8-7.5 9.8-4.4-1.8-7.5-5.2-7.5-9.8V5.8z"/><path d="m8.8 12 2.3 2.3 4.2-4.4"/>',
  people: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 5.2a3 3 0 0 1 0 5.6M18 14.3c1.8.8 3 2.6 3 4.7"/>',
  trees: '<circle cx="5" cy="12" r="2.2"/><circle cx="19" cy="5" r="2"/><circle cx="19" cy="12" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7.2 12H17M7 10.8l10-5M7 13.2l10 5"/>',
};
function ic(name) { const s = el('span', {class: 'ic', 'aria-hidden': 'true'}); s.innerHTML = `<svg viewBox="0 0 24 24">${ICONS[name]}</svg>`; return s; }
function chip(kind, text, title) { return el('span', {class: 'chip ' + kind, text, title}); }
// A tag in its own colour, as in the sidebar; in the inspector it lists the notes that have it
function tagChip(t, go = false) {
  return el(go ? 'button' : 'span', {class: 'chip tag', style: '--c:' + tagColour(t), ...(go ? {type: 'button', title: 'Every note tagged @' + t, on: {click: () => showList('@' + t)}} : {})},
    el('span', {class: 'dot', 'aria-hidden': 'true'}), '@' + t);
}
const tagRow = n => {
  const add = canAct(n) && !isTopic(n) ? el('button', {class: 'chip addtag', type: 'button', title: 'Add a tag, or pin it (T)', on: {click: () => openPanel(n, 'tag')}}, ic('plus'), 'Tag') : null;
  return n.tags.length || add ? el('div', {class: 'tagrow'}, ...n.tags.map(t => tagChip(t, true)), add) : null;
};
const BASE = DATA.base || '';
const ROOT = /^\/w\/[A-Za-z0-9]+$/.test(DATA.root) ? DATA.root : '';  // the path served from: before every shared address
// What the server says about the page itself, kept when the hive's data comes again
const SAID = Object.fromEntries(['base', 'root', 'up', 'outside', 'public', 'readonly', 'signed', 'manage', 'demo'].filter(k => k in DATA).map(k => [k, DATA[k]]));
const WRITES = DATA.live && !DATA.readonly;  // a read grant (hive mcp --public) sees the hive, changes nothing
const sync = {state: null, bar: null};  // the last hive sync, as hive serve tells it (── Sync)
async function getJSON(url) {
  const res = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
  const data = await res.json();
  if (!res.ok) throw Object.assign(new Error(data.error || 'HTTP ' + res.status), {status: res.status});
  return data;
}
const post = (key, body) => postTo(BASE + '/api/act/' + key, body);
async function postTo(url, body) {
  try {
    const res = await fetch(url, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
                                  body: JSON.stringify(body)});
    return {ok: res.ok, status: res.status, said: await res.json()};
  } catch (e) { return {ok: false, status: 0, said: {error: 'Could not reach the hive: ' + e.message}}; }
}
// What an action said, and what it would have you do better next time (name the lines of a long file)
function told(said, ...rest) { toast(said.done, ...rest); hinted(said); }
function hinted(said) {
  for (const h of said.hints || []) toast(h, 'warn');
  if (said.against) toast('This seems to disagree with “' + cut(said.against.title, 70) + '”.', 'warn', [['Link them', async () => {
    const {ok, said: linked} = await post('link', {item: said.id, rel: CONTRADICTS, targets: [said.against.id]});
    if (!ok) return toast(linked.error || 'It did not work', 'err');
    await fetchGraph([said.id]);
    told(linked, 'ok', undoOf(linked));
  }], ['Leave it', () => {}]], true);
}
// A toast says what happened; its buttons open what was made, or undo it (one [label, run] or a list of them)
function toast(text, kind = 'ok', actions = null, stay = false) {
  const list = !actions ? [] : typeof actions[0] === 'string' ? [actions] : actions.filter(Boolean);
  const t = el('div', {class: 'toast ' + kind, role: kind === 'err' ? 'alert' : 'status'}, ic(kind === 'ok' ? 'check' : 'alert'), el('span', {text}),
    ...list.map(([label, run]) => el('button', {type: 'button', text: label, on: {click: () => { run(); t.remove(); }}})));
  $('toasts').append(t);
  if (!stay) setTimeout(() => t.remove(), list.length ? 8000 : kind === 'ok' ? 4500 : 8000);
  return t;
}

// ── the model ────────────────────────────────────────────────────────────────
// Everything here is worked out from DATA by derive(); served live, it runs again on each change.
let byId, edges, depEdges, mentions, attention, changedEdges, otherProblems, causeIds, dependentsOf,
  quietOnes, changes, tagNames, kidsOf, parentsOf, topicNodes, loose, causeOf, colours;
const hiddenTopics = new Set(store.get('hive-hidden-topics', [])), hiddenTags = new Set(store.get('hive-hidden-tags', []));
const outlinedTags = new Set(store.get('hive-outlined-tags', []));
const isTopic = n => n.kind === 'topic';
const CONTRADICTS = 'contradicts';
const within = (path, topic) => path === topic || (path || '').startsWith(topic + '/');
const topicHidden = path => [...hiddenTopics].some(p => within(path, p));
const fileCount = () => DATA.nodes.filter(n => n.external && n.kind === 'file').length;
const filesShown = () => store.get('hive-files', null) ?? fileCount() <= 15;
function shownInHive(n) {
  if (n.external) return n.kind !== 'file' || filesShown();
  if (topicHidden(isTopic(n) ? n.path : n.topic)) return false;
  return isTopic(n) || !n.tags.length || n.tags.some(t => !hiddenTags.has(t));
}
function downstream(id) {
  const seen = new Set(), queue = [id];
  while (queue.length) for (const e of dependentsOf.get(queue.pop()) || []) if (!seen.has(e.s)) { seen.add(e.s); queue.push(e.s); }
  return seen;
}
function derive() {
  byId = new Map(DATA.nodes.map(n => [n.id, n]));
  edges = DATA.edges.filter(e => byId.has(e.s));
  depEdges = edges.filter(e => e.rel !== 'tree');
  mentions = (DATA.mentions || []).filter(e => byId.has(e.s) && byId.has(e.t));
  attention = depEdges.filter(e => e.state && e.state !== 'same');
  changedEdges = attention.filter(e => e.state === 'changed' && byId.has(e.t));
  otherProblems = attention.filter(e => !(e.state === 'changed' && byId.has(e.t)));
  causeIds = new Set(changedEdges.map(e => e.t));
  DATA.nodes.forEach(n => {
    n.cause = causeIds.has(n.id); n.changed = n.flag === 'changed';
    n.after = n.flag === 'after'; n.old = n.flag === 'old';
  });
  causeOf = new Map();
  (DATA.causes || []).forEach(c => c.items.forEach(id => causeOf.set(id, c)));
  dependentsOf = new Map();
  depEdges.forEach(e => { if (!dependentsOf.has(e.t)) dependentsOf.set(e.t, []); dependentsOf.get(e.t).push(e); });
  quietOnes = DATA.nodes.filter(n => n.elsewhere);
  changes = [...causeIds].map(id => {
    const all = dependentsOf.get(id) || [];
    const direct = new Set(all.map(e => e.s));
    return {node: byId.get(id), behind: all.filter(e => e.state === 'changed'), inLine: all.filter(e => e.state === 'same'),
            further: [...downstream(id)].filter(x => !direct.has(x) && byId.has(x))};
  }).sort((a, b) => b.behind.length - a.behind.length || a.node.id.localeCompare(b.node.id));
  kidsOf = new Map(); parentsOf = new Map();
  edges.filter(e => e.rel === 'tree' && byId.has(e.t)).forEach(e => {
    if (!kidsOf.has(e.t)) kidsOf.set(e.t, []); kidsOf.get(e.t).push(byId.get(e.s));
    if (!parentsOf.has(e.s)) parentsOf.set(e.s, []); parentsOf.get(e.s).push(e.t);
  });
  tagNames = [...new Set(DATA.nodes.flatMap(n => n.tags))].sort();
  topicNodes = DATA.nodes.filter(isTopic).sort((a, b) => a.path.localeCompare(b.path));
  colours = new Map();
  loose = DATA.nodes.filter(n => !n.external && !isTopic(n) && !parentsOf.has(n.id));
  for (const t of [...hiddenTags]) if (!tagNames.includes(t)) hiddenTags.delete(t);
  for (const p of [...hiddenTopics]) if (!topicNodes.some(n => n.path === p)) hiddenTopics.delete(p);
}
derive();

const state = {hiveSel: null};
const inGroup = g => DATA.nodes.filter(n => n.group === g);
const items = () => DATA.nodes.filter(n => !isTopic(n) && !n.external);
// What is to review, as entries: a change several notes are based on is one, then each with a source changed, then
// each getting old; what only comes after one of them clears with it. The count, the list and the review agree.
// `at`, a topic: only what is in it, a change with its notes there (the rest stays to review in their own topics)
function entries(at = '') {
  const changes = new Set((DATA.causes || []).map(c => c.id));  // a note to review that is also a change others rest on: two steps
  const mine = f => sortKids(DATA.nodes.filter(n => !n.external && inScope(n, at) && f(n)))
    .map(node => ({node, key: changes.has(node.id) ? node.id + '#own' : node.id}));
  const here = ids => ids.filter(id => byId.has(id) && inScope(byId.get(id), at));
  const causes = at ? (DATA.causes || []).map(c => ({...c, items: here(c.items), after: here(c.after), within: at})).filter(c => c.items.length)
    : DATA.causes || [];
  return [...causes.map(cause => ({cause, key: cause.id})), ...mine(n => n.changed && !causeOf.has(n.id)),
          ...mine(n => n.old && !n.changed && !n.after)];
}
// The topic reviewed, '' for the whole hive: the list, its count and the review follow it, the count on the left does not
let scope = '';
const inScope = (n, at) => !at || within(topicOf(n), at);
const toReview = (at = '') => DATA.nodes.filter(n => (n.changed || (n.old && !n.after)) && inScope(n, at));
const UP_TO_DATE = 'Nothing your notes are based on changed, and none is getting old.';
// Why it is to review, in one line: what it is based on that changed, or how old it is
const WHICH = {changed: 'which changed', deleted: 'which was deleted', 'not-tracked': 'which is not tracked',
               unreachable: "which Hive can't reach", replaced: 'which was replaced'};
const titleOf = id => (byId.get(id) || {}).title || id.replace(/^file:/, '');
const named = list => cut(list[0], 60) + (list.length > 1 ? (list.length === 2 ? ' and ' + cut(list[1], 40) : ' and ' + (list.length - 1) + ' more') : '');
function whyOf(n) {
  if (n.changed) {
    const on = depEdges.filter(e => e.s === n.id && WHICH[e.state]), state = (on[0] || {}).state;
    return on.length ? 'Based on ' + named(on.filter(e => e.state === state).map(e => titleOf(e.t))) + ', ' + WHICH[state]
      : 'Something it is based on changed';
  }
  if (n.old) return ['Written ' + agoOf(n.written || n.when), n.remind ? 'reminder set for ' + span(n.remind) : ''].filter(Boolean).join(', ');
  return '';
}
// What is based on an item to review, and clears with it
const basedOnIt = k => plural(k, 'note') + (k === 1 ? ' is' : ' are') + ' based on it';
const alsoOf = id => [...downstream(id)].map(x => byId.get(x)).filter(x => x && x.after && !x.changed);
const reviewCount = (at = '') => entries(at).length;
const KIND_LABEL = {topic: 'Topic', note: 'Note', finding: 'Finding', decision: 'Decision', 'to-do': 'To-do', decided: 'Decided',
                    source: 'Page', external: 'In another hive', file: 'Cited file', home: 'Hive'};
const KIND_TIP = {note: 'A note that does not say where it came from', finding: 'A note that says where it came from',
                  decision: 'A note based on other notes', decided: 'A question, closed with a decision', 'to-do': 'A note to act on'};
const GROUPS = ['Pinned', 'To do', 'To read', 'Decisions', 'Findings', 'Notes', 'Done', 'Ruled out'];
const home = {id: '', title: 'Your hive', description: '', kind: 'home', group: 'home', tags: [], ref: '', content: '', when: '', topic: ''};
const nodeOf = id => (id === '' ? home : byId.get(id));
const byWhen = (a, b) => a.when.localeCompare(b.when) || a.id.localeCompare(b.id);
const topicOf = n => (!n || n.id === '' ? '' : isTopic(n) ? n.path : n.topic || '');
function sortKids(list) {
  const rank = n => (isTopic(n) ? -1 : GROUPS.indexOf(n.group));
  return list.slice().sort((a, b) => (rank(a) - rank(b)) || (isTopic(a) ? a.path.localeCompare(b.path) : a.open ? byWhen(a, b) : byWhen(b, a)));
}
function holds(path) {
  const mine = items().filter(n => within(n.topic, path));
  const c = g => mine.filter(n => n.group === g).length;
  const parts = [[c('To do'), 'to do'], [c('To read'), 'to read'], [c('Decisions'), 'decision'], [c('Findings'), 'finding'],
                 [c('Notes'), 'note'], [c('Done') + c('Ruled out'), 'done']];
  return parts.filter(([k]) => k).map(([k, w]) => ['note', 'decision', 'finding'].includes(w) ? plural(k, w) : k + ' ' + w).join(' · ') || 'nothing yet';
}
function around(id) {
  const n = nodeOf(id);
  if (id === '') return {n, parents: [], kids: [...topicNodes.filter(p => !p.topic), ...sortKids(loose)], basedOn: [], sources: [], usedBy: [], against: [], linksTo: [], linkedFrom: []};
  const parents = (parentsOf.get(id) || []).map(p => byId.get(p)).filter(Boolean);
  if (!parents.length && !n.external) parents.push(home);
  const out = rel => depEdges.filter(e => e.s === id && e.rel === rel && byId.has(e.t)).map(e => ({node: byId.get(e.t), edge: e}));
  return {n, parents, kids: sortKids(kidsOf.get(id) || []), basedOn: out('based-on'), sources: out('source'),
          usedBy: depEdges.filter(e => e.t === id && byId.has(e.s)).map(e => ({node: byId.get(e.s), edge: e})),
          against: againstOf(id), linksTo: mentioned('s', id).map(e => ({node: byId.get(e.t), edge: e})),
          linkedFrom: mentioned('t', id).map(e => ({node: byId.get(e.s), edge: e}))};
}
const mentioned = (end, id) => mentions.filter(e => e[end] === id && e.rel !== CONTRADICTS);
// The notes that cannot hold with this one, whichever of the two says so
const againstOf = id => [...new Map(mentions.filter(e => e.rel === CONTRADICTS && (e.s === id || e.t === id))
  .map(e => [e.s === id ? e.t : e.s, e])).entries()].map(([other, edge]) => ({node: byId.get(other), edge}));
function ancestry(id) {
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

// What an item is, as it is drawn, and its mark: the same shapes and colours as in the whole hive
const circle = r => `M${-r} 0a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
const square = r => `M${-r} ${-r}h${2 * r}v${2 * r}h${-2 * r}z`;
const check = r => `M${-r} ${r * 0.05}L${-r * 0.3} ${r * 0.75}L${r} ${-r * 0.7}`;
const cross = r => `M${-r * 0.8} ${-r * 0.8}L${r * 0.8} ${r * 0.8}M${r * 0.8} ${-r * 0.8}L${-r * 0.8} ${r * 0.8}`;
const rounded = r => `M${-r} ${-r + 3}a3 3 0 0 1 3 -3h${2 * r - 6}a3 3 0 0 1 3 3v${2 * r - 6}a3 3 0 0 1 -3 3h${-(2 * r - 6)}a3 3 0 0 1 -3 -3z`;
const diamond = r => `M0 ${-r * 1.2}L${r * 1.2} 0L0 ${r * 1.2}L${-r * 1.2} 0z`;
const SHAPE_OF = {topic: circle, note: square, decision: diamond, todo: circle, done: check, dead: cross,
                  unread: circle, external: circle, file: rounded};
function looks(n) {
  if (isTopic(n)) return 'topic';
  if (n.external) return n.kind;
  if (n.ruled_out) return 'dead';
  if (n.unread) return 'unread';
  if (n.kind === 'to-do') return n.open ? 'todo' : 'done';
  return n.kind === 'decision' || n.kind === 'decided' ? 'decision' : 'note';
}
const STATE = n => (n.changed ? ' changed' : '') + (n.cause ? ' cause' : '') + (n.after ? ' after' : '') + (n.old ? ' old' : '');
const badgesOf = n => [n.changed ? ['changed', '!'] : n.cause ? ['cause', 'Δ'] : n.old ? ['old', '!'] : null,
  n.unknown_source ? ['nosrc', '?'] : null, n.pinned ? ['pin', '★'] : null].filter(Boolean);
function decorate(g, n, r) {
  if (n.changed || n.cause || n.after || n.old) g.append(sv('path', {class: 'ring', d: circle(r * 1.35 + 2.5)}));
  badgesOf(n).forEach(([cls, txt], i) => {
    const [sx, sy] = [[1, -1], [1, 1], [-1, -1], [-1, 1]][i], cx = sx * r * 0.95, cy = sy * r * 0.95;
    g.append(sv('circle', {class: 'badge-dot ' + cls, cx, cy, r: 4.2}));
    const t = sv('text', {class: 'badge-txt', x: cx, y: cy}); t.textContent = txt; g.append(t);
  });
}
function shapeSvg(look, cls, n, r = 6) {
  const s = sv('svg', {viewBox: '-11 -11 22 22', class: 'mark', 'aria-hidden': 'true'}), g = sv('g', {class: 'node ' + (cls || '')});
  g.append(sv('path', {class: 'shape', d: SHAPE_OF[look](r)}));
  if (n) decorate(g, n, r);
  s.append(g); return s;
}
function markOf(n) {
  if (!n || n.kind === 'home') return ic('home');
  const look = looks(n), s = shapeSvg(look, 'k-' + look, null, look === 'topic' ? 5.5 : 6.5);
  if (look === 'topic') s.querySelector('.shape').style.fill = colourOf(n.path);
  return s;
}

// What a thing says about its state: words and a mark, never colour alone
function stateChips(n, brief) {
  const out = [];
  if (n.changed) out.push(chip('warn', 'Needs review', whyOf(n)));
  else if (n.old) out.push(chip('warn', 'Getting old', whyOf(n)));
  if (n.cause) out.push(chip('', 'Changed', 'What is based on it is to review'));
  if (n.unread) out.push(chip('warn', 'To read'));
  if (n.unknown_source) out.push(chip('warn', 'Source unknown'));
  if (brief) return out;
  if (n.new) out.push(chip('', 'New from ' + (n.by || 'an assistant')));
  if (n.pinned) out.push(chip('', '★ Pinned', 'Every assistant sees it'));
  if (n.deferred) out.push(chip('', 'Later: ' + dayOf(n.deferred.until), 'Left for later: ' + n.deferred.why));
  if (n.open && n.kind !== 'to-do') out.push(chip('', 'To do'));  // a to-do says so by its kind
  else if (n.ruled_out) out.push(chip('', 'Ruled out'));
  else if (n.done && n.kind !== 'decided') out.push(chip('good', 'Done'));  // a decided one says so by its kind
  return out;
}
const whenBy = e => (e.by ? ' by ' + byWho(e.by) : '') + (e.reviewed ? ', ' + dayOf(e.reviewed) : '') + (e.evidence ? ': ' + e.evidence : '');
// What a link says of what it points at: the same as when it was kept, changed, or gone
const STATE_WORDS = {same: ['good', '✓ Same'], changed: ['warn', 'Changed'], 'not-tracked': ['warn', 'Not tracked'], deleted: ['warn', 'Deleted'],
                     unreachable: ['warn', "Can't reach"], replaced: ['warn', 'Replaced']};
// A link shows its state only when it says something: changed, gone, moved; the same as kept shows nothing
function depChip(e) {
  if (!e.state || (e.state === 'same' && !e.said)) return null;
  const [kind, word] = e.said && e.state === 'same' ? ['', 'Moved'] : STATE_WORDS[e.state] || ['warn', e.state];
  const said = e.said ? e.said[0].toUpperCase() + e.said.slice(1) : e.state === 'same' ? 'The same as when it was kept' + whenBy(e)
    : e.state === 'changed' ? 'Changed since it was last checked' + whenBy(e) : null;
  return chip(kind, word, said);
}
// What changed, in words: what it said and what it says now, the lines next to them dimmed, the version small
const plainText = t => t.replace(/\*\*(.+?)\*\*/g, '$1').replace(/`([^`]+)`/g, '$1').replace(/^\s*[-*+] /, '• ').replace(/^#+\s*/, '');
function diffBlock(diff, {seen = '', when = '', title = 'What changed since it was last checked', of = ''} = {}) {
  const code = of.startsWith('file:');
  const box = el('div', {class: 'diff' + (code ? ' code' : '')}, el('div', {class: 'since'},
    el('span', {text: title + (when ? ', ' + dayOf(when) : '')}),
    seen ? el('span', {class: 'sha mono', title: 'The version that was kept: ' + seen, text: seen.slice(0, 7)}) : null));
  const lines = diff.split('\n').filter(l => !/^(---|\+\+\+|@@)/.test(l) && l.slice(1).trim());
  if (!lines.some(l => /^[+-]/.test(l))) return box.appendChild(el('div', {class: 'l none', text: diff.trim().replace(/^\((.*)\)$/, '$1').replace(/^./, c => c.toUpperCase()) + '.'})), box;
  let was = '';
  lines.forEach((line, i) => {
    const kind = line[0] === '+' ? 'a' : line[0] === '-' ? 'd' : 'c';
    if (kind === 'c' && ![lines[i - 1], lines[i + 1]].some(x => x && /^[+-]/.test(x))) {
      if (was !== 'gap') box.append(el('div', {class: 'l gap', text: '…'}));
      was = 'gap'; return;
    }
    box.append(el('div', {class: 'l ' + kind}, el('span', {class: 'lw', text: kind === was ? '' : {a: 'Now', d: 'Was', c: ''}[kind]}),
      el('span', {text: code ? line.slice(1) : plainText(line.slice(1))})));
    was = kind;
  });
  return box;
}

// ── the top bar and the sidebar ──────────────────────────────────────────────
if (DATA.up) $('path').parentElement.before(el('a', {class: 'upto', href: DATA.up.href, text: DATA.up.text}), el('span', {class: 'uptosep', 'aria-hidden': 'true', text: '/'}));
const hiveHref = (name, address) => ROOT + '/h/' + encodeURIComponent(name) + '/' + (address ? '#node=' + encodeURIComponent(address) : '');
function hiveMenu() {
  const at = $('path'), listed = DATA.hives || [];
  at.replaceChildren(DATA.name || DATA.hive);
  at.title = DATA.path;
  at.disabled = !DATA.live;
  at.nextElementSibling?.remove();
  if (at.disabled) return;
  at.append(ic('down'));
  const list = el('div', {class: 'menu hide', role: 'menu', on: {click: ev => ev.stopPropagation()}});
  const row = (name, path, href, here, listedHere = false) => el('div', {class: 'hrow'},
    el('a', {role: 'menuitem', href, class: here ? 'here' : '', title: path}, el('span', {class: 'nm', text: name}),
      el('span', {class: 'pth mono', text: shortPath(path)}), here ? ic('check') : null),
    here || DATA.public ? null : el('button', {class: 'btn icon xs', type: 'button', title: `Take ${name} off your list (its folder stays)`,
      'aria-label': `Remove ${name} from your list`, on: {click: () => changeHives('remove', {name})}}, ic('x')));
  const rows = () => list.replaceChildren(
    ...(DATA.hive ? [] : [row(DATA.name, DATA.path, location.pathname, true)]),
    ...listed.map(h => row(h.name, h.path, h.here ? location.pathname : hiveHref(h.name), h.here, true)),
    ...(DATA.public ? [] : [el('button', {class: 'addhive', type: 'button', on: {click: () => list.replaceChildren(addHiveForm(rows))}}, ic('plus'), 'Add a hive')]),
    ...(DATA.demo && listed.length < DATA.demo.hives ? [el('button', {class: 'addhive', type: 'button', on: {click: () => { list.classList.add('hide'); demoHive(); }}}, ic('plus'), 'New hive')] : []));
  rows();
  at.after(list);
  at.onclick = ev => { ev.stopPropagation(); rows(); list.classList.toggle('hide'); };
}
// Everything for assistants in one place, from its button at the bottom left: how to connect one, what it reaches,
// and, signed in from outside, your own, to disconnect
const whereOf = a => a.hive === '*' ? 'every hive you reach' : a.hive;
function assistantsPanel() {
  const chip = (icon, name) => el('span', {class: 'mcpchip ' + icon}, ic(icon), name);
  const hivesHere = (DATA.hives || []).length ? DATA.hives.map(h => h.name) : [DATA.name || DATA.hive];
  const reach = DATA.outside ? el('div', {class: 'mcpsec'}, el('div', {class: 'mcphead', text: 'What it reaches'}),
    el('div', {class: 'muted', text: 'What you give it when it signs in, never more than you. A hive shared with you later is there at its next call.'}),
    el('div', {class: 'mcpchips'}, ...hivesHere.map(n => chip('hive', n)), ...(DATA.tools || []).map(n => chip('tool', n)))) : null;
  const mine = el('div', {class: 'mcpsec hide'});
  const draw = agents => {
    mine.classList.toggle('hide', !agents.length);
    mine.replaceChildren(el('div', {class: 'mcphead', text: 'Your assistants'}), ...agents.map(a => el('div', {class: 'mcpagent'},
      el('span', {class: 'mcpav'}, ic('bot')), el('span', {class: 'nm', text: a.name}), el('span', {class: 'sub', text: whereOf(a) + ' · Connected ' + dayOf(a.created)}),
      el('button', {class: 'btn sm', type: 'button', text: 'Disconnect', on: {click: async () => {
        const {ok, said} = await postTo(ROOT + '/api/agents', {agent: a.id});
        if (!ok) return toast(said.error || 'It did not work', 'err');
        draw(said);
      }}}))));
  };
  if (DATA.signed) getJSON(ROOT + '/api/agents').then(draw, () => null);
  dialogOf('Connect an assistant', agentsCard('Connect an assistant'), reach, mine, DATA.live ? firstRead() : null);
}
function dialogOf(label, ...parts) {
  const box = el('dialog', {class: 'mdlg mcpdlg', 'aria-label': label, on: {keydown: ev => ev.stopPropagation(), close: () => box.remove()}},
    ...parts, el('div', {class: 'arow'}, el('button', {class: 'btn', type: 'button', text: 'Close', on: {click: () => box.close()}})));
  document.body.append(box);
  box.showModal();
}
// Line by line, from one text to the other: ' ' kept, '-' gone, '+' new (a longest common subsequence)
function lineDiff(a, b) {
  const x = a.split('\n'), y = b.split('\n'), L = x.map(() => new Array(y.length + 1).fill(0)).concat([new Array(y.length + 1).fill(0)]);
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  let i = 0, j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { out.push(' ' + x[i]); i++; j++; }
    else if (i < x.length && (j === y.length || L[i + 1][j] >= L[i][j + 1])) out.push('-' + x[i++]);
    else out.push('+' + y[j++]);
  }
  return out.join('\n');
}
// What a new assistant reads first, word for word as hive_context gives it: its size and Copy, the text itself folded;
// `before`, what it read before this review: what changed for it, shown first
function firstRead(before = '') {
  const sec = el('div', {class: 'mcpsec'}, el('div', {class: 'mcphead', text: 'What your assistant reads first'}),
    el('div', {class: 'muted', text: 'The same text a new assistant gets when it starts: what to review and what changed, what is pinned, each topic and what is next.'}));
  getJSON(BASE + '/api/context').then(got => {
    if (before && before !== got.text) sec.append(diffBlock(lineDiff(before, got.text), {title: 'What changed for your assistant with this review'}));
    const text = el('pre', {class: 'firstread mono hide', text: got.text});
    const show = el('button', {class: 'btn sm', type: 'button', 'aria-expanded': 'false', text: 'Show the text', on: {click: () => {
      const hidden = text.classList.toggle('hide');
      show.textContent = hidden ? 'Show the text' : 'Hide the text'; show.setAttribute('aria-expanded', String(!hidden));
    }}});
    sec.append(el('div', {class: 'frfoot'}, el('span', {class: 'muted', text: 'About ' + got.tokens.toLocaleString() + ' tokens'}),
      el('span', {class: 'spacer'}), show, copyButton(got.text)), text);
  }, e => sec.append(el('div', {class: 'muted', text: 'Could not load it: ' + e.message})));
  return sec;
}
$('theme').before(el('button', {class: 'btn ghost icon', id: 'mcpbtn', type: 'button', title: 'Connect an assistant (MCP)', 'aria-label': 'Connect an assistant',
  on: {click: assistantsPanel}}, ic('bot')));
// From outside, signed in: who, and Sign out
if (DATA.signed && !DATA.demo) {
  $('dock').prepend(el('div', {class: 'dockwho'},
    el('span', {class: 'whoname', text: DATA.signed}), el('span', {'aria-hidden': 'true', text: '·'}),
    el('button', {class: 'linkish', type: 'button', text: 'Sign out', on: {click: async () => {
      await fetch(ROOT + '/signout', {method: 'POST', credentials: 'same-origin'}).catch(() => null);
      location.href = ROOT + '/';
    }}})));
}
// A folder as people tell it apart: its last two parts, under ~ when it is in the home folder
const shortPath = p => { const parts = p.split('/').filter(Boolean); return parts.length > 3 ? (p.startsWith('~') ? '~/…/' : '…/') + parts.slice(-2).join('/') : p; };
// A hive by its name and folder; a folder that is no hive yet can be made one
function addHiveForm(back) {
  const name = el('input', {class: 'field', placeholder: 'a name: research', autocomplete: 'off', spellcheck: 'false'});
  const path = el('input', {class: 'field mono', placeholder: 'its folder: ~/notes', autocomplete: 'off', spellcheck: 'false'});
  const about = el('textarea', {class: 'field', rows: '2', maxlength: '300', placeholder: 'What it is for (assistants read it): what goes in it, and what does not'});
  const said = el('div', {class: 'hint'}), go = el('div', {class: 'row'});
  const add = async create => {
    const {ok, said: back_} = await changeHives('add', {name: name.value.trim(), path: path.value.trim(), about: about.value, create});
    if (ok) return;
    said.textContent = back_.error || 'It did not work';
    if (back_.again === 'create') go.replaceChildren(el('button', {class: 'btn primary sm', type: 'button', text: 'Make it a hive and add it',
      on: {click: () => add(true)}}), el('button', {class: 'btn sm', type: 'button', text: 'Cancel', on: {click: back}}));
  };
  const keys = ev => { if (ev.key === 'Enter') { ev.preventDefault(); add(false); } else if (ev.key === 'Escape') back(); };
  name.addEventListener('keydown', keys); path.addEventListener('keydown', keys);
  go.append(el('button', {class: 'btn primary sm', type: 'button', text: 'Add', on: {click: () => add(false)}}),
    el('button', {class: 'btn sm', type: 'button', text: 'Cancel', on: {click: back}}));
  setTimeout(() => name.focus());
  return el('form', {class: 'addhiveform', on: {submit: ev => ev.preventDefault()}},
    el('div', {class: 'nm', text: 'Add a hive'}), name, path, about, said, go);
}
async function changeHives(action, body) {
  const res = await postTo(ROOT + '/api/hives/' + action, body);
  if (!res.ok) { if (res.said.again !== 'create') toast(res.said.error || 'It did not work', 'err'); return res; }
  toast(res.said.done);
  await fetchGraph();
  hiveMenu();
  return res;
}
hiveMenu();
$('menu').append(ic('menu'));
$('mode-brain').append(ic('map'), el('span', {class: 'lbl', text: 'Focus'}));
$('mode-hive').append(ic('hive'), el('span', {class: 'lbl', text: 'Map'}));
$('layout-live').append(ic('free')); $('layout-mindmap').append(ic('trees')); $('relayout').append(ic('reload'));
$('insptoggle').append(ic('panel'));
$('back').append(ic('back'));
$('zoom-in').append(ic('plus')); $('zoom-out').append(ic('minus')); $('zoom-fit').append(ic('fit'));
$('legendbtn').append(ic('legend'), el('span', {text: 'Legend'}));
$('find').prepend(ic('search'));

const LISTS = {
  review: {title: 'To review', icon: 'alert', of: () => toReview(scope), about: ['Still applies: you checked, and the note is kept as it is. Update note: change it, with what changed in view. Later: not now; it comes back on a date you pick. Leave for now: move on; it stays waiting.', 'R goes through them one by one.']},
  open: {title: 'To do', icon: 'circle', of: () => inGroup('To do'), about: ['To-dos still open, by topic.', '✓ marks one done. Pick one to close it with what came of it, decided or ruled out (D).'], says: 'to do', none: ['Nothing to do', 'Add one with A: write it, with @todo.']},
  read: {title: 'To read', icon: 'read', of: () => DATA.nodes.filter(n => n.unread), about: ['Pages saved to read later.', '↗ opens the page, ✓ marks it read. Pick one to say what it said: that becomes a finding.'], says: 'to read', none: ['Nothing to read', 'Add a web address with A to read it later.']},
  cleanup: {title: 'Clean up', icon: 'cleanup', of: () => cleanupRows().map(cleanupNode).filter(Boolean), about: ['Hive can only watch what a note says it came from.', 'Add a source and Hive tells you when it changes. Split a topic too big to read in one go.']},
  pinned: {title: 'Pinned', icon: 'pin', of: () => DATA.nodes.filter(n => n.pinned), about: ['Every assistant reads these first, in full, in every conversation.', 'Keep them short, and true everywhere.'], says: 'pinned', none: ['Nothing pinned', 'Tag a note @pinned and every assistant reads it first.']},
  manage: {title: 'Manage', icon: 'cog', of: () => [], about: ['Who reaches your hives from outside, what they may do, and their assistants.']},
  files: {title: 'Cited files', icon: 'file', of: () => DATA.nodes.filter(n => n.external && n.kind === 'file'), about: ['The files your notes cite.', 'When one changes, the notes that cite it are to review.'], says: 'cited', none: ['No cited files', 'A note that cites a file, like src/pricing.py:14, is to review when the file changes.']},
};
// What `hive check` lists under Tidy up, from the server: an item with no source, a topic whose where
// things stand is behind, a group longer than a screen, pins that no longer fit
const cleanupRows = () => DATA.cleanup || [];
const cleanupNode = t => (t.address ? byId.get(t.address) : t.topic ? topicNodes.find(x => x.path === t.topic) : null);
const listCount = key => (key === 'review' ? reviewCount(scope) : key === 'cleanup' ? cleanupRows().length : listOf(key).of().length);
const listOf = key => (key.startsWith('@') ? {title: key, icon: null, of: () => DATA.nodes.filter(n => n.tags.includes(key.slice(1)))} : LISTS[key]);

// Manage: a cog at the bottom of the side pane, for whoever may manage
if (DATA.manage) $('theme').before(el('button', {class: 'btn ghost icon', id: 'managebtn', type: 'button', 'data-key': 'manage',
  title: 'Manage: who reaches your hives from outside', 'aria-label': 'Manage', on: {click: () => showList('manage')}}, ic('cog')));
function renderNav() {
  const row = (key, label, icon, n, alert, title) => el('button', {type: 'button', 'data-key': key, title: title || (n ? `${label}: ${n}` : label), on: {click: () => (key === 'home' ? goHome() : key === 'review' ? reviewIn('') : showList(key))}},
    ic(icon), el('span', {text: label}), n ? el('span', {class: 'n' + (alert ? ' alert' : ''), text: String(n)}) : null);
  const pinned = LISTS.pinned.of().length;
  $('nav').replaceChildren(row('home', 'Home', 'home'), row('review', 'To review', 'alert', reviewCount(), true),
    row('open', 'To do', 'circle', inGroup('To do').length), row('read', 'To read', 'read', LISTS.read.of().length),
    cleanupRows().length ? row('cleanup', 'Clean up', 'cleanup', cleanupRows().length) : '', pinned ? row('pinned', 'Pinned', 'pin', pinned, false, 'Every assistant sees it') : '');
}
function toggleButton(on, name, title, change, extra = '') {
  return el('button', {class: 'tg' + (on ? ' on' : '') + extra, type: 'button', title, 'aria-label': title,
    on: {click: ev => { ev.stopPropagation(); change(); }}}, ic(name));
}
// The topics above a path, nearest last: a/b/c is under a and a/b
const above = path => path.split('/').slice(0, -1).map((_, i, parts) => parts.slice(0, i + 1).join('/'));
const depthOf = path => path.split('/').length;
// How many levels of topics, from the top, hold no more than `most` of them: one at least
function levelsWithin(most) {
  let levels = 1;
  while (topicNodes.some(p => depthOf(p.path) > levels) && topicNodes.filter(p => depthOf(p.path) <= levels + 1).length <= most) levels++;
  return levels;
}
// Topics folded on the left: those you folded; at first, as many levels open as fit in about 30 rows
const parentTopics = () => new Set(topicNodes.map(p => p.topic).filter(Boolean));
function foldedTopics() {
  const saved = store.get('hive-folded-topics', null);
  if (saved) return new Set(saved);
  const open = levelsWithin(30);
  return new Set([...parentTopics()].filter(path => depthOf(path) >= open));
}
function foldTopic(path, shut) {
  const folded = foldedTopics();
  if (shut === folded.has(path)) return;
  if (shut) folded.add(path); else folded.delete(path);
  store.set('hive-folded-topics', [...folded]);
  renderTree();
}
function renderTree() {
  const deep = new Map(), tagged = new Map(), parents = parentTopics(), folded = foldedTopics();
  for (const n of items()) for (const t of [...above(n.topic || ''), n.topic]) if (t) deep.set(t, (deep.get(t) || 0) + 1);
  for (const n of DATA.nodes) for (const t of n.tags) tagged.set(t, (tagged.get(t) || 0) + 1);
  $('topics').replaceChildren(...topicNodes.filter(p => !above(p.path).some(t => folded.has(t))).map(p => {
    const hidden = hiddenTopics.has(p.path), parent = parents.has(p.path), shut = folded.has(p.path);
    const row = el('div', {class: 'row' + (hidden || topicHidden(p.topic || '\u0000') ? ' off' : ''), role: 'button', tabindex: '0', 'data-id': p.id,
      style: `padding-left:${4 + 14 * (p.path.split('/').length - 1)}px`, 'aria-expanded': parent ? String(!shut) : null,
      on: {click: () => openAt(p.id),
           keydown: ev => { if (ev.key === 'Enter') openAt(p.id); else if (parent && /^Arrow(Left|Right)$/.test(ev.key)) foldTopic(p.path, ev.key === 'ArrowLeft'); },
           mouseenter: () => popArea(p.path), mouseleave: () => popArea(null)}},
      parent ? el('button', {class: 'fold' + (shut ? ' shut' : ''), type: 'button', tabindex: '-1', title: shut ? 'Show the topics in it' : 'Hide the topics in it',
        'aria-label': shut ? 'Show the topics in it' : 'Hide the topics in it', on: {click: ev => { ev.stopPropagation(); foldTopic(p.path, !shut); }}}, ic('down'))
        : el('span', {class: 'fold'}),
      el('span', {class: 'dot', style: 'background:' + colourOf(p.path)}), el('span', {class: 't', text: p.path.split('/').pop() + '/', title: p.path + '/'}),
      el('span', {class: 'n', text: String(deep.get(p.path) || 0)}),
      toggleButton(hidden, hidden ? 'eyeOff' : 'eye', hidden ? 'Show it on the Map' : 'Hide it on the Map',
        () => { if (hidden) hiddenTopics.delete(p.path); else hiddenTopics.add(p.path); applyTags(); }));
    return row;
  }));
  $('tagshead').classList.toggle('hide', !tagNames.length);
  $('tags').replaceChildren(...tagNames.map(t => {
    const hidden = hiddenTags.has(t), outlined = outlinedTags.has(t);
    return el('div', {class: 'row' + (hidden ? ' off' : ''), role: 'button', tabindex: '0', 'data-key': '@' + t,
      on: {click: () => showList('@' + t), keydown: ev => { if (ev.key === 'Enter') showList('@' + t); },
           mouseenter: () => pointTag(t), mouseleave: () => pointTag(null)}},
      el('span', {class: 'dot', style: 'background:' + tagColour(t)}), el('span', {class: 't', text: '@' + t}),
      el('span', {class: 'n', text: String(tagged.get(t) || 0)}),
      toggleButton(outlined, 'outline', outlined ? 'Stop outlining it' : 'Outline its notes on the Map',
        () => { if (outlined) outlinedTags.delete(t); else outlinedTags.add(t); applyTags(); }, ' outl'),
      toggleButton(hidden, hidden ? 'eyeOff' : 'eye', hidden ? 'Show its notes' : 'Hide its notes',
        () => { if (hidden) hiddenTags.delete(t); else hiddenTags.add(t); applyTags(); }));
  }));
  const files = fileCount(), on = filesShown();
  $('files').replaceChildren(...(files ? [el('div', {class: 'row' + (on ? '' : ' off'), role: 'button', tabindex: '0', title: 'Files notes cite as sources',
    'data-key': 'files', on: {click: () => showList('files'), keydown: ev => { if (ev.key === 'Enter') showList('files'); }}},
    ic('file'), el('span', {class: 't', text: 'Cited files'}), el('span', {class: 'n', text: String(files)}),
    toggleButton(!on, on ? 'eye' : 'eyeOff', on ? 'Hide them on the Map' : 'Show them on the Map', () => { store.set('hive-files', !on); applyTags(); }))] : []));
  $('showall').classList.toggle('hide', !(hiddenTopics.size + hiddenTags.size));
  markSide();
}
$('showall').addEventListener('click', () => { hiddenTopics.clear(); hiddenTags.clear(); applyTags(); });
function applyTags() {
  store.set('hive-hidden-topics', [...hiddenTopics]); store.set('hive-hidden-tags', [...hiddenTags]); store.set('hive-outlined-tags', [...outlinedTags]);
  renderTree();
  if (cy) buildCy(true);
}
// What the inspector shows is marked on the left
function markSide() {
  const key = shown.kind === 'list' ? shown.key : shown.kind === 'review' ? 'review' : shown.kind === 'node' && shown.id === '' ? 'home' : '';
  const id = shown.kind === 'node' ? shown.id : null;
  document.querySelectorAll('#nav button, #tags .row, #files .row, #managebtn').forEach(b => b.classList.toggle('on', b.dataset.key === key));
  const topic = id && byId.get(id), folded = foldedTopics(), shut = topic && isTopic(topic) ? above(topic.path).filter(t => folded.has(t)) : [];
  if (shut.length) { store.set('hive-folded-topics', [...folded].filter(t => !shut.includes(t))); renderTree(); return; }  // the topic you are in is shown
  document.querySelectorAll('#topics .row').forEach(r => r.classList.toggle('on', r.dataset.id === id));
  const at = shown.kind === 'review' ? shown.id || shown.key : id;  // a note's row, or a change's card
  document.querySelectorAll('#listview [data-id]').forEach(r => r.classList.toggle('on', r.dataset.id === at));
}

// Go to: any topic or item by a few words
// An item in a list ends on its date; its id is for the details, and a tooltip away
const dateTag = n => isTopic(n) || !n.when ? null : el('span', {class: 'ref', text: dayOf(n.when), title: whenOf(n.when) + (n.ref ? ' · ' + n.ref : '')});
const nodeOption = n => [markOf(n), el('span', {class: 't', text: isTopic(n) ? n.path + '/' : n.title}), dateTag(n)];
const wordOption = mark => w => [el('span', {class: 'ic muted', text: mark}), el('span', {class: 't', text: w})];
function suggest(input, find, pick, show = nodeOption, group = null) {
  const list = el('div', {class: 'suggest hide', role: 'listbox'});
  input.parentElement.append(list);
  let shown_ = [], on = -1;
  const close = () => { list.classList.add('hide'); on = -1; };
  const draw = () => {
    let was = null;
    list.replaceChildren(...shown_.flatMap((n, i) => {
      const head = group ? group(n) : null, row = el('div', {class: i === on ? 'on' : '', role: 'option',
        on: {pointerdown: ev => { ev.preventDefault(); close(); pick(n, ev); }}}, show(n));
      const out = head !== null && head !== was ? [el('div', {class: 'gh', text: head}), row] : [row];
      was = head;
      return out;
    }));
    list.classList.toggle('hide', !shown_.length);
    const r = input.getBoundingClientRect(), below = innerHeight - r.bottom - 16, above = r.top - 16;
    if (group) {  // grouped results are wide: over the canvas, under the box, wherever its column ends, and never narrower than the box
      Object.assign(list.style, {position: 'fixed', left: r.left + 'px', right: 'auto', top: r.bottom + 6 + 'px',
        width: Math.min(Math.max(520, r.width), innerWidth - r.left - 16) + 'px', maxHeight: Math.max(160, below) + 'px'});
    } else {  // on the screen, always: above the box when there is no room under it
      const up = below < 180 && above > below;
      list.classList.toggle('up', up);
      list.style.maxHeight = Math.max(120, Math.min(300, up ? above : below)) + 'px';
    }
    list.querySelector('.on')?.scrollIntoView({block: 'nearest'});
  };
  const update = () => { shown_ = find(input.value); on = shown_.length ? 0 : -1; draw(); };
  input.addEventListener('input', update);
  input.addEventListener('focus', () => { if (input.value) update(); });
  input.addEventListener('blur', () => setTimeout(close, 120));
  input.addEventListener('keydown', ev => {
    if (list.classList.contains('hide')) { if (ev.key === 'Escape' && input.tagName === 'INPUT') input.blur(); return; }
    if (ev.key === 'Escape') { ev.stopPropagation(); close(); return; }
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); on = (on + (ev.key === 'ArrowDown' ? 1 : shown_.length - 1)) % shown_.length; draw(); }
    else if ((ev.key === 'Enter' || ev.key === 'Tab') && on >= 0) { ev.preventDefault(); ev.stopPropagation(); const n = shown_[on]; close(); pick(n, ev); }
  });
  return {close};
}
// A topic named exactly what was typed comes first: "memory" is memory/, before what mentions it
const exactTopic = (n, q) => isTopic(n) && [n.path, n.path.split('/').pop()].includes(q.replace(/\/$/, ''));
function findNodes(text, filter = () => true, limit = 8) {
  const q = text.trim().toLowerCase(), words = q.split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const said = n => ((isTopic(n) ? n.path + '/' : n.title) + ' ' + n.ref + ' ' + n.id).toLowerCase();
  const rank = n => { const t = (isTopic(n) ? n.path : n.title).toLowerCase(); return exactTopic(n, q) ? -1 : t.startsWith(q) || n.ref.toLowerCase() === q ? 0 : t.includes(q) ? 1 : 2; };
  return DATA.nodes.filter(n => !n.external && filter(n) && words.every(w => said(n).includes(w)))
    .sort((a, b) => rank(a) - rank(b) || (isTopic(b) - isTopic(a)) || a.title.length - b.title.length).slice(0, limit);
}
// Go to finds what items say: plurals folded as hive list folds them, a title that starts with the words first
const fold = w => w.length > 4 && w.endsWith('ies') ? w.slice(0, -3) + 'y'
  : w.length > 4 && /(sses|xes|ches|shes)$/.test(w) ? w.slice(0, -2)
  : w.length > 4 && w.endsWith('s') && !/(ss|us|is)$/.test(w) ? w.slice(0, -1) : w;
const wordsOf = t => (t.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).map(fold);
const saysOf = n => [n.description, n.content, n.result, ...(n.sources || []), n.url, ...(n.tags || []).map(t => '@' + t)]
  .filter(Boolean).join(' · ');
const searched = new Map();
function searchNodes(text, limit = 30) {
  const q = text.trim().toLowerCase(), want = wordsOf(q);
  if (!want.length) return [];
  const has = (words, w) => words.some(x => x.startsWith(w));
  const found = [];
  for (const n of DATA.nodes) {
    if (n.external) continue;
    if (!searched.has(n.id)) searched.set(n.id, {name: wordsOf((isTopic(n) ? n.path : n.title) + ' ' + n.ref + ' ' + n.id), says: wordsOf(saysOf(n))});
    const {name, says} = searched.get(n.id);
    if (!want.every(w => has(name, w) || has(says, w))) continue;
    const t = (isTopic(n) ? n.path : n.title).toLowerCase();
    found.push({n, rank: exactTopic(n, q) ? -1 : t.startsWith(q) || n.ref.toLowerCase() === q ? 0 : want.every(w => has(name, w)) ? 1 : 2});
  }
  found.sort((a, b) => a.rank - b.rank || isTopic(b.n) - isTopic(a.n) || a.n.title.length - b.n.title.length);
  const top = found.slice(0, limit), order = [];
  for (const f of top) { const k = topicLabel(f.n); if (!order.includes(k)) order.push(k); }
  return top.sort((a, b) => order.indexOf(topicLabel(a.n)) - order.indexOf(topicLabel(b.n)) || a.rank - b.rank).map(f => ({...f.n, hit: f.rank === 2 ? q : ''}));
}
const topicLabel = n => isTopic(n) ? 'Topics' : n.topic ? n.topic + '/' : 'Inbox';
// The words around the first match, the matching words marked
function snippet(text, q) {
  const want = wordsOf(q), parts = text.split(/([\p{L}\p{N}]+)/u);
  const at = parts.findIndex(p => want.some(w => fold(p.toLowerCase()).startsWith(w)));
  if (at < 0) return null;
  const from = Math.max(0, at - 8), shown = parts.slice(from, at + 14);
  return el('span', {class: 'snip'}, from ? '…' : '', shown.map(p => want.some(w => p && fold(p.toLowerCase()).startsWith(w)) ? el('mark', {text: p}) : p),
    at + 14 < parts.length ? '…' : '');
}
const searchOption = n => [markOf(n), el('span', {class: 't'}, el('span', {text: isTopic(n) ? n.path + '/' : n.title}),
  n.hit ? snippet(saysOf(n), n.hit) : null), dateTag(n)];

// ⌘K, from anywhere: a note or a topic as you type, or with / first, another of your hives
const goto = {box: $('goto'), input: $('gotoq')};
const yourHives = () => !DATA.live ? [] : [...(DATA.hive ? [] : [{name: DATA.name, path: DATA.path, here: true}]), ...(DATA.hives || [])];
function gotoFind(text) {
  asked.drop();
  if (!text.startsWith('/')) return [...searchNodes(text, 12), ...(DATA.live && /[\p{L}\p{N}]{2}/u.test(text) ? [{ask: text.trim()}] : [])];
  const q = text.slice(1).trim().toLowerCase();
  return yourHives().filter(h => !q || h.name.toLowerCase().includes(q) || h.path.toLowerCase().includes(q)).map(h => ({...h, hive: true}));
}
const hiveOption = h => [ic('hive'), el('span', {class: 't', text: h.name}), el('span', {class: 'ref mono', text: h.here ? 'this one' : shortPath(h.path)})];
// What the notes say of a question, quoted, in the panel it was asked in
const asked = {box: $('asked'), turn: 0, drop() { this.turn++; this.box.classList.add('hide'); this.box.replaceChildren(); }};
async function askNotes(question, more = false) {
  const turn = ++asked.turn, fill = (...kids) => { asked.box.replaceChildren(...kids.filter(Boolean)); asked.box.classList.remove('hide'); };
  if (more) asked.box.focus(); else fill(el('div', {class: 'muted', text: 'Looking…'}));  // its button goes: the panel keeps the focus
  let got;
  try { got = await getJSON(BASE + '/api/ask?q=' + encodeURIComponent(question) + (more ? '&more=1' : '')); }
  catch (e) { if (turn === asked.turn) fill(errorBox(e.message)); return; }
  if (turn !== asked.turn) return;
  if (!got.hits.length) return fill(el('div', {class: 'muted', text: 'Your notes say nothing about this.'}));
  const open = id => { closeGoto(); openAt(id); closeSide(); };
  const fact = (label, text) => el('div', {class: 'afact'}, el('span', {text: label}), el('span', {text}));
  fill(el('div', {class: 'gh', text: 'From your notes, best match first'}), ...got.hits.map(h => {
    const n = byId.get(h.address), from = h.sources.map(s => s.title || s.said), on = h.based_on.map(s => s.title);
    return el('div', {class: 'ahit'},
      el('button', {class: 'atitle', type: 'button', on: {click: () => open(h.address)}}, n ? markOf(n) : null, el('span', {class: 't', text: h.title}),
        h.to_review ? chip('warn', 'Needs review', h.to_review) : null, n && n.ruled_out ? chip('kind', 'Ruled out') : null, el('span', {class: 'sub', text: h.topic})),
      h.excerpt ? md(h.excerpt, h.address, open) : null,
      from.length ? fact('Source', from.join(' · ')) : null, on.length ? fact('Based on', on.join(' · ')) : null,
      ...h.beside.map(b => fact({contradicts: 'Contradicts', 'ruled out': 'Ruled out', replaces: 'Replaces'}[b.rel], b.title)));
  }), got.left_out ? el('div', {class: 'amore'}, el('span', {text: plural(got.left_out, 'more note') + ' about this'}),
    more ? null : el('button', {class: 'btn ghost sm', type: 'button', text: 'Show more', on: {click: () => askNotes(question, true)}})) : null);
  if (!more) asked.box.scrollTop = 0;
}
const askOption = x => [ic('search'), el('span', {class: 't', text: 'What do my notes say about “' + x.ask + '”?'})];
suggest(goto.input, gotoFind, x => { if (x.ask) return askNotes(x.ask); closeGoto(); if (!x.hive) { openAt(x.id); closeSide(); } else if (!x.here) location.href = hiveHref(x.name); },
  x => x.ask ? askOption(x) : x.hive ? hiveOption(x) : searchOption(x), x => x.ask ? null : x.hive ? 'Your hives' : topicLabel(x));
function openGoto() {
  if (!cmd.box.classList.contains('hide')) closeAdd();
  const many = yourHives().length > 1;
  $('gotohives').classList.toggle('hide', !many);
  goto.input.placeholder = many ? 'Search, ask a question, or / for a hive…' : 'Search, or ask a question…';
  goto.box.classList.remove('hide');
  goto.input.value = ''; asked.drop();
  goto.input.focus();
}
$('find').addEventListener('click', () => { closeSide(); openGoto(); });
goto.box.addEventListener('keydown', ev => { if (ev.key === 'Escape') { ev.stopPropagation(); closeGoto(); } });
function closeGoto() { asked.drop(); goto.box.classList.add('hide'); goto.input.blur(); }
goto.input.addEventListener('keydown', ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeGoto(); } });
goto.input.addEventListener('blur', () => setTimeout(() => { if (!goto.box.contains(document.activeElement)) closeGoto(); }, 150));

// ── the inspector ────────────────────────────────────────────────────────────
// Whatever is selected, as one page: an item, a topic, a list, or home when nothing is.
let shown = {kind: 'node', id: ''};
const app = $('app'), insp = $('insp'), inspBody = $('inspbody');
// Where it opens, kept in this browser: beside the page, under it, or over it in the middle
const DOCKS = {right: 'Notes on the right', bottom: 'Notes at the bottom', float: 'Notes in the middle, over the page'};
let dock = 'right';
const dockPick = () => el('div', {class: 'dockpick', role: 'group', 'aria-label': 'Where notes open'}, ...Object.entries(DOCKS).map(([d, t]) =>
  el('button', {type: 'button', class: d === dock ? 'on' : '', title: t, 'aria-label': t, 'aria-pressed': String(d === dock), 'data-d': d,
    on: {click: () => setDock(d)}}, ic('dock' + d))));
function placeDock(d) { dock = Object.hasOwn(DOCKS, d) ? d : 'right'; for (const k in DOCKS) app.classList.toggle('dock-' + k, k === dock); }
placeDock(store.get('hive-dock', 'right'));
function setDock(d) {
  placeDock(d); store.set('hive-dock', d);
  for (const b of insp.querySelectorAll('.dockpick button')) { b.classList.toggle('on', b.dataset.d === d); b.setAttribute('aria-pressed', String(b.dataset.d === d)); }
  dockIdle();
  if (d === 'float' && app.classList.contains('insp-idle')) toast('Notes now open in the middle, over the page.');
}
// At the bottom or in the middle, nothing to show for a list; in the middle, only a note, a change or a review
const openNote = () => ['review', 'change'].includes(shown.kind) || (shown.kind === 'node' && shown.id !== '' && !isTopic(nodeOf(shown.id)));
const dockIdle = () => app.classList.toggle('insp-idle', dock !== 'right' && (shown.kind === 'list' || (dock === 'float' && !openNote())));
const histories = new Map();
// What it showed before, for its ← and the browser's Back
const seen = [];
let backing = false;
const sameView = (a, b) => a.kind === b.kind && a.id === b.id && a.key === b.key;
function inspect(what) {
  if (!['node', 'review'].includes(what.kind) || what.id !== act.id) act.id = act.panel = act.form = null;
  if (!backing && !sameView(shown, what) && what.kind !== 'review' && shown.kind !== 'review') {
    seen.push({shown, listing});
    try { history.pushState({hive: seen.length}, '', location.href); } catch (e) { /* a file: page may refuse */ }
  }
  shown = what;
  renderInspector();
  markSide();
  const picked = (what.kind === 'node' && what.id) || what.kind === 'review';  // an item picked, or a review, opens a closed inspector
  if (picked || store.get('hive-insp-off', false) === false) app.classList.remove('insp-off');
}
function inspectBack() {
  const was = seen.pop();
  if (!was) return;
  backing = true;
  try {
    if (was.listing !== listing) { if (was.listing) showList(was.listing); else closeList(); }
    if (was.shown.kind === 'node') select(was.shown.id); else inspect(was.shown);
  } finally { backing = false; }
}
addEventListener('popstate', () => { if (seen.length) inspectBack(); });
// A list is drawn in the main pane, wide; the inspector shows what is picked in it, and Esc goes back a step
let listing = null;
function showList(key) {
  listing = key;
  if (key === 'manage') { mg.github = null; loadAccess(); }
  state.hiveSel = null; lightHive();
  showMain();
  inspect({kind: 'list', key});
  if (key === 'manage') app.classList.add('insp-off');  // nothing in it to show beside
  closeSide(); sheet(false);
}
function closeList() { if (listing) { listing = null; showMain(); } }
function goHome() { closeList(); if (mode === 'hive') setMode('brain', false); select(''); }
function openAt(id) { closeList(); select(id); }
function irow(n, ...trail) {
  if (!n) return null;
  return el('div', {class: 'irow', role: 'button', tabindex: '0', 'data-id': n.id,
    on: {click: () => select(n.id), keydown: ev => { if (ev.key === 'Enter') select(n.id); },
         mouseenter: () => pointAt(n.id), mouseleave: () => pointAt(null)}},
    markOf(n), el('span', {class: 't', text: isTopic(n) ? n.path + '/' : n.title, title: n.title}),
    ...trail, dateTag(n));
}
function section(title, ...kids) {
  const body = kids.flat().filter(Boolean);
  if (!body.length) return null;
  return el('div', {class: 'isec'}, el('h4', {text: title}), ...body);
}
// Details and History start folded, so a note reads light at first; one opened stays open in this browser
function folded(title, ...kids) {
  const body = kids.flat().filter(Boolean), key = 'hive-open-' + title.toLowerCase();
  if (!body.length) return null;
  const box = el('details', {class: 'isec fold', on: {toggle: () => store.set(key, box.open)}}, el('summary', {}, el('h4', {text: title})), ...body);
  box.open = store.get(key, false);
  return box;
}
// A section that says what it means, for a reader new to the words
function explained(title, meaning, ...kids) {
  const box = section(title, ...kids);
  if (box) box.firstChild.append(el('span', {class: 'means', text: meaning}));
  return box;
}
const isWeb = s => /^https?:\/\//.test(s || '');
const NOT_WATCHED = 'Hive keeps the address. It does not watch the page: it asks again when the note gets old.';
// Who wrote it and when, and the last time someone checked it still applies: a record, not proof
// Under the title: what kind of note it is, then who added it and when
function byline(n) {
  if (!n || n.kind === 'home') return null;
  const done = n.done && n.when && n.when !== n.written, decided = n.kind === 'decided' && done;
  const kind = el('span', {class: 'ikind', text: (KIND_LABEL[n.kind] || n.kind) + (decided ? ' ' + dayOf(n.when) : ''), title: KIND_TIP[n.kind] || ''});
  if (n.external || isTopic(n)) return el('div', {class: 'byline'}, kind);
  const checks = depEdges.filter(e => e.s === n.id && e.reviewed && e.by && e.reviewed > (n.written || '') && (e.evidence || e.reviewed.slice(0, 16) !== (n.written || '').slice(0, 16)))
    .sort((a, b) => b.reviewed.localeCompare(a.reviewed));
  const closed = n.ruled_out ? 'ruled out ' : n.unread === false && n.url ? 'read ' : 'done ';
  const said = [n.written ? 'Added' + (n.by ? ' by ' + byWho(n.by) : '') + ' · ' + dayOf(n.written) : n.by ? 'By ' + byWho(n.by) : '',
    done && !decided ? closed + dayOf(n.when) : ''].filter(Boolean).join(' · ');
  const check = checks[0], ref = n.ref ? el('button', {class: 'iref', type: 'button', text: n.ref, title: 'Its ID, to name it to an assistant or in a hive command: click to copy',
    on: {click: async ev => { if (await copied(n.ref, ev.currentTarget)) toast('Copied ' + n.ref); }}}) : null;
  // who checked it last, when it asks again (once it does, the line under says so), that it is no longer watched:
  // each in its colour, with what it means on hover
  const mark = (kind, icon, text, more) => el('span', {class: 'bmark ' + kind, 'data-tip': more}, ic(icon), text);
  return el('div', {class: 'byline'}, el('span', {}, kind, said ? ' · ' + said : '', ref ? ' · ' : '', ref),
    check ? mark('checked', 'check', check.by + ' checked it · ' + dayOf(check.reviewed),
      'Checked that it still holds' + (check.evidence ? ': ' + check.evidence : '')) : null,
    n.remind_at && n.remind && n.remind !== 'ever' && !n.old ? mark('asks', 'clock', 'asks again ' + dayOf(n.remind_at),
      'Reminder set for ' + span(n.remind) + ': on that day it asks you if it is still true') : null,
    n.snapshot ? mark('still', 'unwatch', 'not watched' + (n.snapshot === 'unknown' ? '' : ' since ' + dayOf(n.snapshot)),
      'True on that day: Hive no longer watches what it is based on, so it is never flagged again') : null);
}
function rowsOf(list, trail = () => [], acts = () => []) {
  return list.length ? el('div', {class: 'rows'}, list.map(n => { const row = irow(n, ...trail(n)); row.append(...acts(n).filter(Boolean)); return row; })) : null;
}
// Where something is, one breadcrumb for the map and the inspector: Home / trip / kyoto, the last one where you are
function crumbTrail(box, chain, pick, last = true) {
  box.replaceChildren();
  chain.forEach((id, i) => {
    const n = nodeOf(id), label = id === '' ? 'Home' : isTopic(n) ? n.path.split('/').pop() : n.title;
    if (i) box.append(el('span', {class: 'sep', text: '/'}));
    box.append(last && i === chain.length - 1 ? el('span', {class: 'crumb here', text: label, title: n.title})
      : el('button', {class: 'crumb', type: 'button', text: label, title: n.title, on: {click: () => pick(id)}}));
  });
  return box;
}
function where(n) {
  const chain = ancestry(n.id).slice(0, -1).filter(id => nodeOf(id));
  return chain.length ? crumbTrail(el('nav', {class: 'crumbs where', 'aria-label': 'Where it is'}), chain, select, false) : null;
}
function head(n, title, chips, extra) {
  const back = seen.length ? el('button', {class: 'btn ghost icon xs iback', type: 'button', title: 'Back to what you saw before',
    'aria-label': 'Back', on: {click: () => history.back()}}, ic('back')) : null;
  return el('div', {class: 'ihead'}, el('div', {class: 'itop'}, back, n ? where(n) : null),
    el('h2', {}, n ? markOf(n) : null, el('span', {text: title})), byline(n), n && whyOf(n) ? el('div', {class: 'why', text: whyOf(n)}) : null,
    chips && chips.length ? el('div', {class: 'chips'}, chips) : null, extra || null,
    dockPick(),
    readable(n) ? el('button', {class: 'btn ghost icon full', type: 'button', title: 'Full page (F)', 'aria-label': 'Full page', on: {click: () => readIt(n.id)}}, ic('full')) : null,
    el('button', {class: 'btn ghost icon x', type: 'button', title: 'Close', 'aria-label': 'Close the inspector', on: {click: closeInspector}}, ic('x')));
}
function historyBlock(key, url, own = '', fold = true) {
  const box = el('div', {class: 'hist'});
  const again = r => DATA.live && r.change && !phone.matches;  // a change of the hive, replayed on the Map
  const fill = rows => box.replaceChildren(...rows.map(r => el('div', again(r) ? {class: 'replayable', role: 'button', tabindex: '0',
      title: 'See the hive as it was then, on the Map', on: {click: () => { if (mode !== 'hive') setMode('hive'); replay(r.change); }}} : {},
    el('span', {class: 'when', text: r.when, title: whenOf(r.at)}),
    el('span', {}, r.did ? r.did + (r.text && r.text !== own ? ' · ' + r.text : '') : r.what, r.by ? el('span', {class: 'by', text: ' · ' + r.by}) : null))));
  if (histories.has(key)) fill(histories.get(key));
  if (DATA.live) getJSON(url).then(rows => { histories.set(key, rows); if (box.isConnected) fill(rows); }).catch(() => {});
  return (fold ? folded : section)('History', box);
}
function renderInspector() {
  const keep = insp.scrollTop;
  app.classList.toggle('reviewing', shown.kind === 'review');  // wider while reviewing: the change, the note and its text side by side
  let page;
  if (shown.kind === 'list') page = listPage(shown.key);
  else if (shown.kind === 'review') page = reviewPage();
  else if (shown.kind === 'change') page = changePage(shown.id);
  else {
    if (shown.id !== '' && !byId.has(shown.id)) shown = {kind: 'node', id: ''};
    const n = nodeOf(shown.id);
    page = n.id === '' ? homePage() : isTopic(n) ? topicPage(n) : itemPage(n);
  }
  inspBody.replaceChildren(...page.filter(Boolean));
  // on a phone, no sheet that only repeats the page under it: Home, or a list with nothing picked
  insp.classList.toggle('idle', shown.kind === 'list' || (shown.kind === 'node' && shown.id === '' && mode === 'brain' && current === ''));
  dockIdle();
  insp.scrollTop = keep;
  sayTitle();
}
function homePage() {
  // the dashboard in the middle says where things stand; beside it, what was done, newest first
  const recent = DATA.nodes.filter(n => !isTopic(n) && !n.external && n.when).sort((a, b) => b.when.localeCompare(a.when)).slice(0, 6);
  return [head(null, 'Your hive', [chip('kind', plural(items().length, 'note')), chip('kind', plural(topicNodes.length, 'topic'))]), el('div', {class: 'ibody'},
    section('Latest', rowsOf(recent)),
    historyBlock('', BASE + '/api/history?limit=12', '', false))];
}
// A topic reads as a page: what needs a look, then what is known, decided and next, then what is behind
const TOPIC_PARTS = [['Pinned', ['Pinned']], ['What we know', ['Findings', 'Notes']], ['What we decided', ['Decisions']],
                     ["What's next", ['To do']], ['To read', ['To read']], ['Completed work', ['Done']], ['Ruled out', ['Ruled out']]];
function topicPage(n) {
  const mine = items().filter(x => x.topic === n.path);
  const subs = topicNodes.filter(p => p.topic === n.path);
  const chips = stateChips(n, true);
  const inHere = a => { const x = nodeOf(a); return x && within(topicOf(x), n.path); };
  const review = DATA.where ? DATA.where.review.filter(e => [e.address, ...e.affects].some(inHere)) : [];
  return [head(n, n.path + '/', chips, actionBar(n)), panelFor(n), el('div', {class: 'ibody'},
    explained('Summary', 'as written: Hive does not check it', editing(n) || editable(n, n.summary ? md(n.summary, n.id) : el('div', {class: 'prose dim', text: 'No summary yet: click to say what this topic is about.'})),
      cleanupRows().filter(t => t.topic === n.path).map(t => el('div', {class: 'hint warn', text: cleanupSaid(t)}))),
    review.length ? section('Needs review · ' + review.length, el('div', {class: 'drows'}, review.map(attentionRow)),
      reviewCount(n.path) ? el('div', {class: 'actbar'}, el('button', {class: 'btn primary sm', type: 'button', title: 'One at a time, only in ' + n.path + '/',
        on: {click: () => reviewIn(n.path, true)}}, ic('check'), 'Review ' + reviewCount(n.path))) : null) : null,
    section('Topics', rowsOf(subs, p => [el('span', {class: 'sub', text: holds(p.path)})])),
    ...TOPIC_PARTS.map(([title, groups]) => {
      const list = sortKids(mine.filter(x => groups.includes(x.group)));
      return list.length ? section(title + ' · ' + list.length, rowsOf(list, x => stateChips(x, true).filter(c => c.textContent !== title).slice(0, 1))) : null;
    }),
    !mine.length && !subs.length ? empty('Nothing here yet', 'Add a note, a to-do or a link with A: it goes in this topic.') : null,
    historyBlock('p:' + n.path, BASE + '/api/history?limit=15&topic=' + encodeURIComponent(n.path)))];
}
// What changed in what it is based on: each one, and what it said and says now
const changeRows = n => depEdges.filter(e => e.s === n.id && e.state === 'changed' && e.diff).map(e => el('div', {},
  irow(byId.get(e.t), depChip(e)) || el('div', {class: 'irow static'}, el('span', {class: 't', text: titleOf(e.t)}), depChip(e)),
  diffBlock(e.diff, {seen: e.seen, when: e.reviewed, of: e.t})));
function changedBlock(n) { const rows = changeRows(n); return rows.length ? section('What changed', rows) : null; }
function textOf(n) {
  const written = n.content && n.content !== n.url ? n.content : n.description !== n.title ? n.description : '';
  const text = n.result ? written.replace(/\s*\*\*Result\.\*\*[\s\S]*$/, '') : written;  // what came of it has its own section
  return text.trim() === n.title ? '' : text;  // a one-line note is its title: not said twice
}
// A note on the whole page, to read: its text, what came of it, what it links to; Back (Esc) returns to it in the inspector
const reader = el('div', {class: 'reader hide', role: 'dialog', 'aria-modal': 'true', tabindex: '-1'});
document.body.append(reader);
const readable = n => n && !isTopic(n) && !n.external;
const reading = () => !reader.classList.contains('hide');
reader.addEventListener('click', ev => {  // its rows read the note they name, here
  const row = ev.target.closest('.irow[data-id]');
  if (row) { ev.stopPropagation(); readIt(row.dataset.id); } else if (ev.target.closest('.crumb')) reader.classList.add('hide');
}, true);
function readIt(id) {
  const n = byId.get(id);
  if (!readable(n)) { reader.classList.add('hide'); return select(id); }
  reader.dataset.id = id;
  const rows = (list, other) => list.length ? el('div', {class: 'rows'}, list.map(e => irow(byId.get(other(e))))) : null;
  const body = textOf(n);
  reader.replaceChildren(el('article', {class: 'rpage'},
    el('div', {class: 'rtop'}, el('button', {class: 'btn sm', type: 'button', on: {click: closeReader}}, ic('back'), 'Back (Esc)'), where(n),
      canAct(n) ? el('button', {class: 'btn sm redit', type: 'button', title: 'Edit the text (e)', text: 'Edit', on: {click: () => writeIt(id)}}) : null),
    el('h1', {}, markOf(n), el('span', {text: n.title})), byline(n),
    el('div', {class: 'chips'}, ...stateChips(n, false), tagRow(n)),
    el('div', {class: 'rbody'}, body ? md(body, n.id, readIt) : null),
    n.result ? section(n.ruled_out ? 'Why it was ruled out' : 'What came of it', md(n.result, n.id, readIt)) : null,
    section('Based on', rows(depEdges.filter(e => e.s === id && e.rel === 'based-on'), e => e.t)),
    section('Used by', rows(depEdges.filter(e => e.t === id), e => e.s)),
    section('Contradicts', againstOf(id).map(x => irow(x.node))),
    section('Links to', mentionRows(mentioned('s', id), e => e.t)),
    section('Linked from', mentionRows(mentioned('t', id), e => e.s))));
  reader.classList.remove('hide'); reader.scrollTop = 0; reader.focus();
  try { history.replaceState(null, '', '#read=' + encodeURIComponent(id)); } catch (e) { /* a file: page may refuse */ }
}
// Written on the full page: the text and how it will look, side by side
async function writeIt(id) {
  const n = byId.get(id), loaded = canAct(n) ? await loadItem(n) : null;
  if (!loaded || !reading() || reader.dataset.id !== id) return;
  const text = noteEditor(loaded.content, id, 'Its text', true), title = titleField(n);
  const form = panel('', [title, text], async f => {
    f.busy(true);
    const {ok, status, said} = await post('edit', {item: id, text: text.changed() ? text.read() : '', title: title.read(), version: loaded.version});
    f.busy(false);
    if (!ok) return failed(f, {status, said}, {item: id});
    try { await fetchGraph([id]); } catch (e) { /* drawn again on the next change */ }
    readIt(id); told(said, 'ok', undoOf(said));
  }, 'Save');
  form.unsaved = () => text.changed() || !!title.read(); form.close = () => readIt(id);
  reader.querySelector('.rpage').classList.add('writing');
  reader.querySelector('.rbody').replaceChildren(form);
  form.querySelector('textarea').focus();
}
reader.addEventListener('keydown', ev => {
  if (ev.key === 'e' && !typing() && !ev.metaKey && !ev.ctrlKey && !ev.altKey) { ev.preventDefault(); writeIt(reader.dataset.id); }
});
const writing = () => reading() && !!reader.querySelector('.apanel');
function closeReader() {
  if (!reading()) return;
  reader.classList.add('hide');
  select(reader.dataset.id);
}
const mentionRows = (list, other) => list.length ? el('div', {class: 'rows'}, list.map(e =>
  irow(byId.get(other(e)), e.rel === 'related' ? null : el('span', {class: 'sub', text: e.rel.replace('-', ' ')})))) : null;
function itemPage(n) {
  const out = rel => depEdges.filter(e => e.s === n.id && e.rel === rel);
  const edgeRows = (list, side) => list.length ? el('div', {class: 'rows'}, list.map(e => {
    const other = byId.get(side === 'right' ? e.s : e.t);
    const cut = side === 'right' ? null : unlinkButton(n, e.rel, e.t);
    const state = side === 'right' ? (e.state && e.state !== 'same' ? chip('warn', 'Needs review', 'It is based on this, which changed') : null) : depChip(e);
    return other ? irow(other, state, cut) : el('div', {class: 'irow static'}, el('span', {class: 't', text: e.t}), state, cut);
  })) : null;
  const linked = new Set(out('source').map(e => (byId.get(e.t) || {}).title));
  const said = (n.sources || []).filter(s => !linked.has(s));
  const chips = [...stateChips(n, false), tagRow(n)].filter(Boolean);
  const url = /^https?:\/\//.test(n.url) ? n.url : '';
  const body = textOf(n);
  const updating = act.id === n.id && act.panel === 'update';
  return [head(n, cut(n.title, 90), chips, actionBar(n)), panelFor(n), el('div', {class: 'ibody'},
    updating ? null : changedBlock(n),
    n.deferred ? section('Left for later', el('div', {class: 'prose', text: n.deferred.why}),
      el('div', {class: 'hint', text: 'Back to review on ' + dayOf(n.deferred.until) + (n.deferred.by ? ', left by ' + byWho(n.deferred.by) : '') + '.'})) : null,
    n.hive ? section('In another hive', el('a', {href: hiveHref(n.hive[0], n.hive[1]), class: 'irow static', style: 'cursor:pointer'},
      ic('external'), el('span', {class: 't', text: 'Open it in ' + n.hive[0]}))) : null,
    url ? section('Address', el('a', {href: url, target: '_blank', rel: 'noopener noreferrer', class: 'irow static', style: 'cursor:pointer'},
      ic('external'), el('span', {class: 't', text: url})), el('div', {class: 'hint', text: NOT_WATCHED})) : null,
    updating ? null : editing(n) ? section('Text', editing(n)) : body && !n.hive ? section(n.external ? 'In another hive' : 'Text', editable(n, md(body, n.id))) : null,
    n.result ? section(n.ruled_out ? 'Why it was ruled out' : 'What came of it', (b => { b.classList.add('result'); return b; })(md(n.result, n.id))) : null,
    explained('Source', 'where it came from', edgeRows(out('source'), 'left'), said.length ? el('div', {class: 'rows'}, said.map(s => el('div', {class: 'irow static'}, ic(isWeb(s) ? 'external' : 'read'), el('span', {class: 't', text: s}), unlinkButton(n, 'source', s)))) : null,
      !url && [...said, ...out('source').map(e => e.t)].some(isWeb) ? el('div', {class: 'hint', text: NOT_WATCHED}) : null),
    explained('Based on', 'what it depends on: if one changes, this comes back to review', edgeRows(out('based-on'), 'left')),
    explained('Used by', 'what depends on this', edgeRows(depEdges.filter(e => e.t === n.id), 'right')),
    explained('Contradicts', 'they can’t both be true: check which one holds',
      againstOf(n.id).map(x => irow(x.node, unlinkButton(byId.get(x.edge.s), CONTRADICTS, x.edge.t)))),
    section('Links to', mentionRows(mentioned('s', n.id), e => e.t)),
    section('Linked from', mentionRows(mentioned('t', n.id), e => e.s)),
    n.changed ? section('Also based on this', rowsOf(alsoOf(n.id))) : null,
    section('Replaces', (n.replaces || []).map(t => el('div', {class: 'irow static'}, el('span', {class: 't', text: t})))),
    n.unknown_source ? section('Source unknown', el('div', {class: 'prose dim', text: 'Nothing says where it came from (' + n.unknown_source + '), so Hive cannot tell you when that changes.'}),
      canAct(n) ? el('div', {class: 'actbar'}, doIt('Add a source', () => openPanel(n, 'source'))) : null) : null,
    n.external ? null : historyBlock('i:' + n.id, BASE + '/api/history?limit=15&item=' + encodeURIComponent(n.id), n.title))];
}
const empty = (title, text) => el('div', {class: 'empty'}, title ? el('b', {text: title}) : null, text ? el('p', {text}) : null);
// What is to review in one topic, or in the whole hive: the list, then (`go`) one at a time
function reviewIn(at, go = false) {
  scope = at;
  showList('review');
  if (go) reviewAt(0);
}
// Which to review: the whole hive, or one of its projects, those with something to review
function scopeBar() {
  const tops = topicNodes.filter(p => !p.topic).map(p => [p.path, reviewCount(p.path)]).filter(([, k]) => k).sort((a, b) => b[1] - a[1]);
  if (scope && !tops.some(([at]) => at === scope)) tops.unshift([scope, reviewCount(scope)]);
  if (tops.length < 2 && !scope) return null;  // one project or none: nothing to pick
  const pick = (at, label, k) => el('button', {type: 'button', class: at === scope ? 'on' : null, 'aria-pressed': String(at === scope),
    title: at ? 'Review only ' + at + '/' : 'Review the whole hive', on: {click: () => reviewIn(at)}}, label, el('span', {class: 'n', text: String(k)}));
  return el('div', {class: 'seg scope'}, pick('', 'All', reviewCount()), ...tops.map(([at, k]) => pick(at, at + '/', k)));
}
// A topic gone through: said, and the rest of the hive offered
function reviewedSaid() {
  const rest = reviewCount();
  return scope ? [empty(scope + '/ is reviewed', ''), rest ? el('div', {class: 'arow center'}, el('button', {class: 'btn sm', type: 'button',
    text: `Review the rest (${rest})`, on: {click: () => reviewIn('', shown.kind === 'review')}})) : null]
    : [empty('Nothing waiting for review', UP_TO_DATE)];
}
// What a list says about itself, and what can be done with it all: in the inspector while nothing in it is picked
function listHead(key) {
  const count = listCount(key);
  if (key === 'manage') return [];
  if (key === 'cleanup') return [chip(count ? 'warn' : 'good', count ? count + ' to clean up' : 'All clean')];
  if (key !== 'review') return [chip('kind', listOf(key).says ? count + ' ' + listOf(key).says : plural(count, 'note'))];
  const notes = toReview(scope).length, more = notes > count ? plural(notes, 'note') : '';
  const changes = entries(scope).every(e => e.cause || e.node.changed);  // none of them only getting old
  return [chip(count ? 'warn' : 'good', !count ? 'Nothing to review' : changes ? plural(count, 'change') + (more && ' · affecting ' + more)
    : count + ' to review' + (more && ' · ' + more))];
}
function listActions(key) {
  if (key !== 'review' || !reviewCount(scope)) return null;
  return el('div', {class: 'actbar'}, el('button', {class: 'btn primary sm', type: 'button', title: 'One at a time (R)',
    on: {click: () => reviewAt(0)}}, ic('check'), 'Go through them'));
}
function listPage(key) {
  return [head(null, listOf(key).title, listHead(key)), el('div', {class: 'ibody'},
    ...(listOf(key).about || []).map(text => el('p', {class: 'about', text})),
    empty('', listCount(key) ? 'Pick one in the list to see it here.' : ''))];
}
const doIt = (label, run) => el('button', {class: 'btn sm', type: 'button', text: label, on: {click: ev => { ev.stopPropagation(); run(); }}});
const plainCount = (n, group) => n + ' ' + (n === 1 ? group.toLowerCase().replace(/s$/, '') : group.toLowerCase());
function cleanupSaid(t) {
  if (t.kind === 'overflow') return plainCount(t.count, t.group) + ', too many to read in one go: split some into a sub-topic.';
  return '';
}
async function unpin(n) {
  const {ok, said} = await post('tag', {item: n.id, remove: ['@pinned']});
  if (!ok) return toast(said.error || 'It did not work', 'err');
  await fetchGraph([n.id]);
  told(said, 'ok', undoOf(said));
}
function cleanupBody() {
  const of = kind => cleanupRows().filter(t => t.kind === kind && cleanupNode(t));
  const rows = (list, trail) => el('div', {class: 'rows'}, list.map(t => irow(cleanupNode(t), ...trail(t, cleanupNode(t)))));
  const part = (kind, title, hint, trail) => of(kind).length
    ? section(title + ' · ' + of(kind).length, el('div', {class: 'hint', text: hint}), rows(of(kind), trail)) : null;
  const live = (label, run) => (WRITES ? doIt(label, run) : null);
  const pins = cleanupRows().find(t => t.kind === 'pins');
  return [
    part('source', 'No source', 'Nothing says where these came from, yet other notes are based on them or an assistant wrote them. Add the page, person or file, and Hive tells you when it changes.',
      (t, n) => [el('span', {class: 'sub', text: t.said}), live('Add a source', () => openPanel(n, 'source'))]),
    part('twice', 'One note in several files', 'The same note is in more than one file, so a change reaches only one of them. Keep the right one and delete the others: hive delete PATH.',
      (t, n) => [el('span', {class: 'sub', text: t.said})]),
    part('overflow', 'Topics that got big', 'Too many of one kind to read in one go. Open the topic, then move the notes that belong together into a sub-topic (⋯ › Move to a topic).',
      (t, n) => [el('span', {class: 'sub', text: plainCount(t.count, t.group)}), doIt('Open it', () => select(n.id))]),
    pins ? section('Too many pins · ' + pins.count, el('div', {class: 'hint', text: 'Every assistant reads pinned notes in full before anything else, and these no longer fit. Unpin the ones that are not true everywhere.'}),
      rowsOf(LISTS.pinned.of(), n => [live('Unpin', () => unpin(n))])) : null,
    cleanupRows().length ? null : empty('All clean', 'Every note says where it came from, and every topic reads in one go.')];
}
// The list itself, in the main pane
// In a list, a to-do is done and a page read in one click, and the page opens from its row
function quickActs(n) {
  if (!canAct(n)) return [];
  const stop = ev => ev.stopPropagation(), url = /^https?:\/\//.test(n.url) ? n.url : '';
  const close = (tip, said) => el('button', {class: 'btn sm yn yes', type: 'button', title: tip, 'aria-label': tip,
    on: {click: ev => { stop(ev); closeIt(n, said); }, keydown: stop}}, ic('check'));
  return [n.unread && url ? el('a', {class: 'btn sm yn', href: url, target: '_blank', rel: 'noopener noreferrer', title: 'Open the page',
      'aria-label': 'Open the page', on: {click: stop, keydown: stop}}, ic('external')) : null,
    n.unread ? close('Mark it read', 'Read') : n.open ? close('Done', 'Done') : null];
}
async function closeIt(n, said) {
  const {ok, said: out} = await post('done', {item: n.id, result: ''});
  if (!ok) return toast(out.error || 'It did not work', 'err');
  answered([n.id], said + ': “' + cut(n.title.replace(/^Read: /, ''), 60) + '”', out);
}
function listBody(key) {
  const list = listOf(key).of();
  if (key === 'cleanup') return cleanupBody();
  if (key === 'manage') return manageBody();
  if (key === 'review') {
    const quiet = quietOnes.filter(n => inScope(n, scope));
    const part = (title, f) => { const l = sortKids(list.filter(f)); return l.length ? section(title + ' · ' + l.length, l.map(askRow)) : null; };
    return [el('p', {class: 'intro', text: 'Hive watches what your notes are based on. When something changes, or a note gets old, it shows up here.'}),
      scopeBar(), ...entries(scope).filter(e => e.cause).map(e => causeCard(e.cause)),
      part('Something it relies on changed', n => n.changed && !causeOf.has(n.id)),
      part('Getting old', n => n.old && !n.changed && !n.after),
      quiet.length ? el('details', {class: 'quiet'}, el('summary', {text: 'Changed elsewhere in the file · ' + quiet.length}),
        el('div', {class: 'hint', text: 'A file they cite changed, but nothing they name in it. Not counted above.'}),
        rowsOf(quiet, n => [el('span', {class: 'sub', text: cut(n.elsewhere, 90)})])) : null,
      ...(!reviewCount(scope) ? reviewedSaid() : []),
      !reviewCount() && cleanupRows().length ? el('div', {class: 'actbar'}, doIt(cleanupRows().length + ' to clean up', () => showList('cleanup'))) : null];
  }
  const byTopic = new Map();
  sortKids(list).forEach(n => { const p = n.topic || ''; if (!byTopic.has(p)) byTopic.set(p, []); byTopic.get(p).push(n); });
  return list.length ? [key === 'pinned' ? el('p', {class: 'intro', text: 'Every assistant sees these, in full, before anything else.'}) : null, ...[...byTopic].map(([p, l]) => section(p ? p + '/' : 'Elsewhere', rowsOf(l, n => stateChips(n, true).slice(0, 2), quickActs)))]
    : [empty(...(listOf(key).none || ['Nothing here', '']))];
}
function drawList() {
  const key = listing, def = listOf(key);
  $('listview').replaceChildren(el('div', {class: 'lbox'},
    el('header', {class: 'lhead'}, el('h1', {}, def.icon ? ic(def.icon) : null, el('span', {text: def.title})), el('div', {class: 'chips'}, listHead(key)),
      el('span', {class: 'spacer'}), listActions(key)),
    ...listBody(key).filter(Boolean)));
  markSide();
}

// ── Manage: who reaches the hives from outside ───────────────────────────────
// What `hive access` does, for an admin signed in from outside, or on this machine with --public (/api/access).
// Making an admin, removing a person and a new key are confirmed first: from outside with the passkey again
// (Confirm it is you), here with a plain yes.
const mg = {state: null, open: new Set(), tab: 'hives'};
async function loadAccess() {
  try { mg.state = await getJSON(ROOT + '/api/access'); } catch (e) { mg.state = {error: e.message}; }
  if (listing === 'manage') drawList();
}
// One change; `say` tells what went wrong (a toast, or the dialog it came from). The answer, or null.
async function askFor(path, body, say) {
  let res = await postTo(ROOT + path, body);
  if (res.status === 403 && res.said.confirm) {
    if (!await confirmed(res.said)) { say('Cancelled: nothing was changed.'); return null; }
    res = await postTo(ROOT + path, {...body, sure: true});
  }
  if (!res.ok) { say(res.said.error || 'It did not work'); return null; }
  return res;
}
async function access(action, body, say = text => toast(text, 'err')) {
  let made = {};
  if (mg.state && mg.state.external && (action === 'invite' || action === 'remove')) {
    const there = await askFor('/people/' + action, {name: body.name}, say);
    if (!there) return null;
    made = there.said;
  }
  const res = await askFor('/api/access/' + action, body, say);
  if (!res) return null;
  await loadAccess();
  if (action === 'new-hive' || action === 'clone') { await fetchGraph(); hiveMenu(); }  // a hive more, in the list at the top left
  return {...res.said, ...made};
}
// A dialog of the page: a title, fields, the button that runs it (true: done, it closes) and Cancel; Esc cancels
function dialog(title, body, go, run, danger = false) {
  return new Promise(resolve => {
    const said = el('p', {class: 'dsaid', role: 'status'}), button = el('button', {class: danger ? 'btn danger' : 'btn primary', type: 'submit', text: go});
    let done = false;
    const box = el('dialog', {class: 'mdlg', 'aria-label': title, on: {keydown: ev => ev.stopPropagation(), close: () => { box.remove(); resolve(done); }}},
      el('form', {on: {submit: async ev => {
        ev.preventDefault(); button.disabled = true; said.textContent = '';
        try { if (await run(text => { said.textContent = text; }, box)) { done = true; box.close(); } } catch (e) { said.textContent = e.message; }
        button.disabled = false;
      }}}, el('h2', {text: title}), ...body, said,
      el('div', {class: 'arow'}, button, el('button', {class: 'btn', type: 'button', text: 'Cancel', on: {click: () => box.close()}}))));
    document.body.append(box);
    box.showModal();
  });
}
const confirmed = asked => asked.confirm === 'passkey'
  ? dialog('Confirm it is you', [el('p', {text: 'Your device asks for Touch ID, a PIN or the like.'})], 'Confirm',
    async say => { try { await passkey.use('confirm'); return true; } catch (e) { say(passkey.failed(e)); return false; } })
  : dialog(asked.error, [], 'Confirm', async () => true);
const dfield = (label, attrs = {}) => {
  const input = el('input', {class: 'field', autocomplete: 'off', spellcheck: 'false', required: '', ...attrs});
  return [el('label', {class: 'dlabel'}, el('span', {text: label}), input), input];
};
const tick = (label, on, change) => el('label', {class: 'dcheck'}, el('input', {type: 'checkbox', checked: on ? '' : null, on: change ? {change} : {}}), label);
const members = (people, now = []) => el('fieldset', {class: 'dmembers'}, el('legend', {text: 'Members'}),
  people.map(p => tick(p.name, now.includes(p.name))));
const membersOf = box => [...box.querySelectorAll('.dmembers input:checked')].map(c => c.parentElement.textContent);
const counted = (n, one, many) => (n ? [plural(n, one, many)] : []);
// An invite's link is never kept by the server: this tab keeps it until it expires, for Copy link
const INVITE = 'hive-invite:';
function inviteKept(name) {
  const kept = JSON.parse(sessionStorage.getItem(INVITE + name) || 'null'), left = kept ? Math.ceil((kept.until * 1000 - Date.now()) / 60000) : 0;
  if (left > 0) return {link: kept.link, left};
  sessionStorage.removeItem(INVITE + name);
  return null;
}
const LEVEL = {read: 'Read', write: 'Read & write'};
// A person's mark: their first letter, in a colour of their own; a group, a hive or an assistant has its icon
const face = name => el('span', {class: 'mgface', style: `--h:${[...name].reduce((h, c) => (h * 31 + c.codePointAt(0)) % 360, 7)}`, 'aria-hidden': 'true', text: [...name][0].toUpperCase()});
const badge = icon => el('span', {class: 'mgface mgicon i-' + icon}, ic(icon));  // tinted by what it stands for (page.css)
// A row of Manage: its mark, its name over a line about it, and what is done with it at the end
const mgRow = (mark, name, about, ...end) => el('div', {class: 'mgrow'}, mark,
  el('div', {class: 'mgname'}, el('div', {class: 'mgtop'}, ...[name].flat()), about ? el('div', {class: 'sub', text: about}) : null), ...end);
// A row that opens on its details
function mgCard(key, mark, name, about, facts, ...body) {
  return el('details', {class: 'mgcard', open: mg.open.has(key) ? '' : null, on: {toggle: ev => { mg.open[ev.target.open ? 'add' : 'delete'](key); }}},
    el('summary', {}, mgRow(mark, name, about, el('div', {class: 'mgfacts'}, ...facts), ic('next'))), el('div', {class: 'mgbody'}, ...body));
}
const fact = (icon, n, one, many) => n ? el('span', {class: 'mgfact', title: plural(n, one, many), 'aria-label': plural(n, one, many)}, ic(icon), String(n)) : null;
const mgSub = (title, button, ...rows) => el('section', {class: 'mgsub'}, el('header', {}, el('h5', {text: title}), button), ...rows);
const mgNone = text => el('p', {class: 'mgnone', text});
const mgAdd = (label, run) => el('button', {class: 'btn sm', type: 'button', text: label, on: {click: run}});
const mgCut = (label, run) => el('button', {class: 'btn ghost sm mgcut', type: 'button', text: label, on: {click: run}});
const lastUsed = a => !a.used ? 'not used yet' : 'last used ' + (new Date(a.used).toDateString() === new Date().toDateString() ? 'today' : dayOf(a.used));
// What each tab of Manage holds, said under the tabs
const TAB_SAYS = {
  hives: 'The hives served from here, what each is for, and who can read or change it.',
  people: 'Everyone who can sign in: their passkeys, the hives they reach, and their assistants.',
  groups: 'Share a hive or a toolbox with several people at once.',
  tools: 'Tools that run on this machine for people\'s assistants: how each runs, and who can use which tool.',
  logs: 'What this server logged lately: assistants\' calls, sign-ins, and what went wrong.',
  security: 'Disconnect every assistant and sign everyone out at once.'};
function manageBody() {
  const s = mg.state;
  if (!s) return [];
  if (s.error) return [empty('', s.error)];
  const tabs = [['hives', 'Hives', 'hive', s.hives.length], ['people', 'People', 'people', s.people.length], ['groups', 'Groups', 'free', s.groups.length],
    ...(s.tools.length || !DATA.demo ? [['tools', 'Toolboxes', 'tool', s.tools.length]] : []), ...(DATA.demo ? [] : [['logs', 'Logs', 'term']]),
    ['security', 'Security', 'shield']];
  const add = {hives: s.newHive ? ['New hive', newHive] : !s.me && !DATA.public ? ['Add a hive', addHiveDialog] : null, people: ['Invite', invite], groups: ['New group', () => newGroup(s.people)],
    tools: s.addTools ? ['Add a toolbox', () => toolboxDialog()] : null}[mg.tab];
  return [
    el('p', {class: 'intro', text: listOf('manage').about[0]}),
    el('div', {class: 'mgtabs', role: 'tablist', 'aria-label': 'Manage'}, ...tabs.map(([key, label, icon, n]) =>
      el('button', {type: 'button', role: 'tab', 'aria-selected': String(mg.tab === key), on: {click: () => { mg.tab = key; drawList(); }}}, ic(icon), label, n === undefined ? null : el('span', {class: 'n', text: String(n)})))),
    el('div', {class: 'mgsays'}, el('span', {class: 'muted', text: TAB_SAYS[mg.tab]}), add ? el('button', {class: 'btn primary sm', type: 'button', on: {click: add[1]}}, ic('plus'), add[0]) : null),
    el('div', {class: 'mgpage', role: 'tabpanel'}, ...{hives: manageHives, people: managePeople, groups: manageGroups, tools: manageTools, logs: manageLogs, security: manageSecurity}[mg.tab](s).filter(Boolean))];
}
const mgX = (label, run) => el('button', {class: 'btn icon mgx', type: 'button', title: label, 'aria-label': label, on: {click: ev => { ev.preventDefault(); ev.stopPropagation(); run(); }}}, ic('x'));
// What someone may do, changed where it is said, and the cross that takes it away
const levelOf = (hive, who, level) => el('span', {class: 'mgpair'},
  el('select', {class: 'field mglevel', 'aria-label': 'Access', on: {change: ev => access('grant', {hive, who, level: ev.target.value})}},
    ...Object.entries(LEVEL).map(([value, text]) => el('option', {value, text, selected: value === level ? '' : null}))),
  mgX('Remove access', () => access('revoke', {hive, who})));
// What a person may do in each hive: theirs and their groups' grants, the most of them; an admin writes every one
function levelsOf(person) {
  const s = mg.state, p = s.people.find(x => x.name === person), out = {};
  if (!p) return out;
  if (p.admin) return Object.fromEntries(s.hives.map(h => [h.name, 'write']));
  for (const g of [...p.grants, ...s.groups.filter(x => x.members.includes(person)).flatMap(x => x.grants)])
    if (out[g.hive] !== 'write') out[g.hive] = g.level;
  return out;
}
// An assistant: what it may do, never more than its person, said at its end; opened, switches as a person's, each
// change kept at once; the cross disconnects it. At the one address: each hive (on, read only) and each toolbox's tools
// An assistant, opened on what it may do: in a hive's card or a toolbox's (`scope`), on that one only
function assistantRow(a, about, scope = null) {
  const hub = a.hive === '*' ? hubLimits(a, scope) : null, said = hub && scope ? hub.said : a.said || 'As ' + a.person;
  const open = 'agent:' + a.id, body = hub ? hub.body : [toolSwitches({}, [], {readOnly: a.only === 'read', tools: []},
    to => access('limit', {agent: a.id, level: to.readOnly ? 'read' : ''}), true)];
  return el('details', {class: 'mguse', open: mg.open.has(open) ? '' : null, on: {toggle: ev => { mg.open[ev.target.open ? 'add' : 'delete'](open); }}},
    el('summary', {}, mgRow(badge('bot'), el('b', {text: a.name}), [about, lastUsed(a)].filter(Boolean).join(' · '),
      el('span', {class: 'mgfixed', text: said, title: said}), ic('next'), mgX('Disconnect', () => access('disconnect', {agent: a.id})))),
    el('div', {class: 'mglimits'}, ...body));
}
const HUB_LEVELS = [['off', 'None', 'ban'], ['read', 'Read', 'eye'], ['write', 'Read & write', 'pen']];  // what an assistant gets of a hive, never more than its person
function hubLimits(a, scope = null) {
  const levels = levelsOf(a.person), held = a.limits || {hives: {}, tools: {}};
  const hives = scope?.box ? [] : mg.state.hives.filter(h => levels[h.name] && (!scope || h.name === scope.hive));
  const said = [];
  const hive = h => {
    const now = held.hives[h.name] || levels[h.name], options = HUB_LEVELS.filter(([k]) => k !== 'write' || levels[h.name] === 'write');
    said.push(HUB_LEVELS.find(([k]) => k === now)[1]);
    return el('div', {class: 'tkrow' + (now === 'off' ? ' off' : '')}, el('span', {class: 'tkkind'}, ic('hive')),
      el('div', {class: 'tkname'}, el('b', {text: h.name}), h.about ? el('div', {class: 'tkdesc', text: h.about, title: h.about}) : null),
      seg(options, now, level => access('limit', {agent: a.id, hive: h.name, level})));
  };
  const boxes = (scope?.hive ? [] : mg.state.tools).filter(b => !scope || b.name === scope.box).map(b => [b, usableBy(a.person, b)]).filter(([, offered]) => offered.length).map(([b, offered]) => {
    const parts = (held.tools[b.name] || '').split(';'), picked = parts.find(p => p && p !== 'read')?.replace(/^tools:/, '').split(',');
    const now = {readOnly: parts.includes('read'), tools: parts.includes('off') ? [] : picked ? offered.filter(t => picked.includes(t)) : offered};
    said.push(now.tools.length ? `${now.tools.length} of ${offered.length} tools` + (now.readOnly ? ' · read only' : '') : 'None');
    return toolSwitches(b.tools, offered, now, to => access('limit', {agent: a.id, box: b.name, readOnly: to.readOnly, tools: to.tools}),
      offered.some(t => b.tools[t] === 'changes'), aboutOf(b.name), 'Toolbox ' + b.name);
  });
  const body = [hives.length ? el('div', {class: 'tklist'}, el('div', {class: 'tkhead'}, el('span', {text: 'Hives'})), ...hives.map(hive))
    : scope ? null : mgNone('No hive yet.'), ...boxes].filter(Boolean);
  return {body, said: said.join('; ')};
}
function manageHives(s) {
  const admins = s.people.filter(p => p.admin), membersOfGroup = name => (s.groups.find(g => g.name === name) || {members: []}).members;
  return [...s.hives.map(h => {
    const taken = new Set(h.grants.map(g => (g.group ? 'group:' : 'person:') + g.who)), agents = s.agents.filter(a => a.reaches.includes(h.name));
    const free = [['Groups', s.groups.map(g => 'group:' + g.name)], ['People', s.people.filter(p => !p.admin).map(p => 'person:' + p.name)]]
      .map(([label, all]) => [label, all.filter(x => !taken.has(x))]).filter(([, all]) => all.length);
    const reach = [...new Set([...admins.map(p => p.name), ...h.grants.flatMap(g => g.group ? membersOfGroup(g.who) : [g.who])])];
    const who = el('select', {class: 'field', 'aria-label': 'Person or group'}, ...free.map(([label, all]) => el('optgroup', {label}, ...all.map(x => el('option', {value: x, text: x.slice(x.indexOf(':') + 1)})))));
    const level = el('select', {class: 'field', 'aria-label': 'Access'}, ...Object.entries(LEVEL).map(([value, text]) => el('option', {value, text})));
    return mgCard('hive:' + h.name, badge('hive'), el('b', {text: h.name}), h.grants.length ? 'Shared with ' + h.grants.map(g => g.who).join(', ') : 'Only admins',
      [el('span', {class: 'mgfaces', title: reach.join(', ')}, ...reach.slice(0, 4).map(face), reach.length > 4 ? el('span', {class: 'mgface mgmore', text: '+' + (reach.length - 4)}) : null), fact('bot', agents.length, 'assistant')],
      mgSub('What it is for', mgAdd(h.about ? 'Edit' : 'Say it', () => aboutHive(h)),
        h.about ? el('p', {class: 'mgabout', text: h.about}) : mgNone('Not said yet. An assistant that reaches several hives reads it to pick this one.')),
      mgSub('Who has access', null,
        free.length ? el('form', {class: 'mgshare', on: {submit: ev => { ev.preventDefault(); access('grant', {hive: h.name, who: who.value, level: level.value}); }}}, who, level, el('button', {class: 'btn', type: 'submit', text: 'Share'})) : null,
        ...h.grants.map(g => mgRow(g.group ? badge('people') : face(g.who), el('b', {text: g.who}), g.group ? 'Group · ' + membersOfGroup(g.who).join(', ') : '', levelOf(h.name, (g.group ? 'group:' : 'person:') + g.who, g.level))),
        ...admins.map(p => mgRow(face(p.name), el('b', {text: p.name}), '', el('span', {class: 'mgfixed', text: 'Admin: every hive'})))),
      agents.length ? mgSub('Assistants', null, ...agents.map(a => assistantRow(a, 'for ' + a.person, {hive: h.name}))) : null);
  }), s.github ? el('div', {class: 'mggit'}, el('h5', {}, ic('branch'), 'On GitHub'), onGitHub()) : null];
}
// What a hive is for, in a sentence or two: what goes in it, and what does not; kept in the hive, for every assistant
function aboutHive(h) {
  const text = el('textarea', {class: 'field', rows: '3', maxlength: '300', placeholder: 'Team infra: decisions, runbooks, incidents. Not personal notes.', text: h.about || ''});
  dialog('What ' + h.name + ' is for', [el('p', {class: 'dsub', text: 'What goes in it, and what does not. Assistants that reach several hives read it to choose where a note goes.'}), text],
    'Save', async say => !!await access('about', {name: h.name, about: text.value}, say));
}
function managePeople(s) {
  return s.people.map(p => {
    const kept = p.passkeys ? null : inviteKept(p.name), agents = s.agents.filter(a => a.person === p.name);
    const through = s.groups.filter(g => g.members.includes(p.name)).flatMap(g => g.grants.map(x => ({...x, via: g.name})));
    const reach = p.admin ? [] : [...p.grants, ...through.filter((g, i) => !p.grants.some(x => x.hive === g.hive) && through.findIndex(x => x.hive === g.hive && x.level === (through.some(y => y.hive === g.hive && y.level === 'write') ? 'write' : 'read')) === i)];
    const also = hive => through.filter(g => g.hive === hive).map(g => `${LEVEL[g.level].toLowerCase()} through ${g.via}`).join(', ');
    const about = p.admin ? 'Every hive' : [...reach.map(g => g.hive), ...new Set(p.tools.map(x => x.box))].join(', ') || 'Nothing shared yet';
    return mgCard('person:' + p.name, face(p.name), [el('b', {text: p.name}), p.admin ? chip('mgadmin', 'Admin') : null, p.name === s.me ? chip('kind', 'You') : null,
      p.passkeys || s.external ? null : chip('warn', kept ? `Invited, link expires in ${kept.left} min` : 'No passkey yet')], about,
      [s.external ? null : fact('key', p.passkeys, 'passkey'), fact('bot', agents.length, 'assistant')],
      s.external ? null : mgSub('Passkeys', el('span', {class: 'mgpair'}, kept ? copyLink(kept.link) : null, mgAdd('Add a passkey', () => addPasskey(p.name))),
        ...(p.keys || []).map(k => passkeyRow(s, p, k)), p.passkeys ? null : mgNone('They sign in once they open their link on their device.')),
      mgSub('Assistants', null, ...agents.map(a => assistantRow(a, whereOf(a))), agents.length ? null : mgNone('None connected.')),
      mgSub('Hives', null, ...(p.admin ? [mgNone('An admin reaches every hive, and manages them.')] : reach.map(g => mgRow(badge('hive'), el('b', {text: g.hive}), g.via ? 'through ' + g.via : also(g.hive) && 'Also ' + also(g.hive),
        g.via ? el('span', {class: 'mgfixed', text: LEVEL[g.level]}) : levelOf(g.hive, 'person:' + p.name, g.level)))), p.admin || reach.length ? null : mgNone('Share one with them in Hives.')),
      s.tools.length ? mgSub('Toolboxes', null, ...(p.admin ? [mgNone('An admin can use every toolbox.')] : toolRows([...p.tools, ...s.groups.filter(g => g.members.includes(p.name))
        .flatMap(g => g.tools.map(x => ({...x, via: g.name})))], 'person:' + p.name, 'Let them use one in Toolboxes.'))) : null,
      s.external ? (p.name === s.me ? null : el('footer', {class: 'mgfoot'}, mgCut('Remove ' + p.name + ' from this workspace', () => access('remove', {name: p.name}))))
        : el('footer', {class: 'mgfoot'}, tick('Admin: can manage everything', p.admin, async ev => { if (!await access('admin', {name: p.name, admin: ev.target.checked})) drawList(); }),
        p.name === s.me ? null : mgCut('Remove ' + p.name, () => access('remove', {name: p.name}))));
  });
}
// A passkey: the device named, where it lives (its icon when well known), synced or not, saved from, last used
function passkeyRow(s, p, k) {
  const icon = s.providers[k.icon];
  const mark = icon ? el('span', {class: 'mgface mgicon'}, el('img', {class: 'pkicon light', src: icon.light, alt: ''}), el('img', {class: 'pkicon dark', src: icon.dark, alt: ''})) : badge('key');
  const about = [k.device ? k.provider : '', k.synced === true ? 'synced' : k.synced === false ? 'this device only' : '',
    `saved ${dayOf(k.created)}${k.savedFrom ? ' from ' + k.savedFrom : ''}`, lastUsed(k)].filter(Boolean).join(' · ');
  return mgRow(mark, el('b', {text: k.device || k.provider || 'Passkey'}), about, el('span', {class: 'mgpair'},
    mgCut('Rename', () => renamePasskey(p.name, k)), p.keys.length > 1 ? mgCut('Remove', () => access('forget', {name: p.name, passkey: k.id})) : null));
}
function manageGroups(s) {
  if (!s.groups.length) return [empty('No groups yet', 'A group shares a hive with several people at once.')];
  return s.groups.map(g => {
    const others = s.people.map(p => p.name).filter(n => !g.members.includes(n)), save = members => access('group', {name: g.name, members});
    const who = el('select', {class: 'field', 'aria-label': 'Person'}, ...others.map(n => el('option', {value: n, text: n})));
    return mgCard('group:' + g.name, badge('people'), el('b', {text: g.name}), [...g.grants.map(x => x.hive), ...new Set(g.tools.map(x => x.box))].join(', ') || 'Nothing shared yet',
      [el('span', {class: 'mgfaces', title: g.members.join(', ')}, ...g.members.slice(0, 4).map(face), g.members.length > 4 ? el('span', {class: 'mgface mgmore', text: '+' + (g.members.length - 4)}) : null)],
      mgSub('Members', null, others.length ? el('form', {class: 'mgshare', on: {submit: ev => { ev.preventDefault(); save([...g.members, who.value]); }}}, who, el('button', {class: 'btn', type: 'submit', text: 'Add'})) : null,
        ...g.members.map(n => mgRow(face(n), el('b', {text: n}), '', g.members.length > 1 ? mgX(`Remove ${n} from ${g.name}`, () => save(g.members.filter(m => m !== n))) : null))),
      mgSub('Hives', null, ...g.grants.map(x => mgRow(badge('hive'), el('b', {text: x.hive}), '', levelOf(x.hive, 'group:' + g.name, x.level))), g.grants.length ? null : mgNone('Share one with this group in Hives.')),
      s.tools.length ? mgSub('Toolboxes', null, ...toolRows(g.tools, 'group:' + g.name, 'Let this group use one in Toolboxes.')) : null);
  });
}
// ── Toolboxes: an MCP server on this machine, its tools offered at the one address to the people chosen ──
const toolTarget = (box, tool) => 'tools/' + box + (tool ? '/' + tool : '');
// What one person or group may use of a toolbox: the tools switched on, those that read only when read only
const usedOf = (kinds, g) => g.tools.filter(t => kinds[t] && (!g.readOnly || kinds[t] === 'reads'));
const toolSummary = (kinds, g) => {
  const n = usedOf(kinds, g).length, all = Object.keys(kinds).length;
  return (n === all && n ? 'Every tool' : n ? `${n} of ${all} tools` : 'No tool yet') + (g.readOnly ? ' · Read only' : '');
};
// What a person may use of a toolbox, theirs and their groups': an admin, every tool
function usableBy(person, b) {
  const p = mg.state.people.find(x => x.name === person);
  if (!p || p.admin) return Object.keys(b.tools);
  const mine = b.grants.filter(g => g.group ? mg.state.groups.find(x => x.name === g.who)?.members.includes(person) : g.who === person);
  return Object.keys(b.tools).filter(t => mine.some(g => usedOf(b.tools, g).includes(t)));
}
// A toolbox on a person's or a group's card: what they may use, and the cross (not through a group)
const toolRows = (list, who, none) => list.length ? list.map(x => {
  const b = mg.state.tools.find(t => t.name === x.box);
  return mgRow(badge('tool'), el('b', {text: x.box}), x.via ? 'through ' + x.via : '', el('span', {class: 'mgpair'},
    el('span', {class: 'mgfixed', text: b ? toolSummary(b.tools, x) : ''}), x.via ? null : mgX('Remove access', () => access('revoke', {hive: toolTarget(x.box), who}))));
}) : [mgNone(none)];
// A tool's mark: an eye, it reads; a pen, it changes things
const kindMark = kind => el('span', {class: 'tkkind' + (kind === 'changes' ? ' writes' : ''), title: kind === 'changes' ? 'Changes things' : 'Reads'}, ic(kind === 'changes' ? 'pen' : 'eye'));
const toolName = (name, about) => el('div', {class: 'tkname'}, el('code', {text: name}), about ? el('div', {class: 'tkdesc', text: about, title: about}) : null);
const tkSwitch = (label, on, change, disabled = false) => el('label', {class: 'tkswitch'}, el('input', {type: 'checkbox', role: 'switch', 'aria-label': label,
  checked: on ? '' : null, disabled: disabled ? '' : null, on: {change: ev => change(ev.target.checked)}}), el('span'));
// The switches of what someone may use: each tool on or off, under a bar that says how many, with Read only when some
// tool changes things. Read only is a preset: every tool that reads on, those that change things off and held so
function toolSwitches(kinds, tools, now, changed, readOnly = true, about = {}, title = '') {
  const box = el('div', {class: 'tklist'}), set = to => { now = to; changed(now); draw(); };
  const draw = () => {
    const on = now.tools.filter(t => tools.includes(t) && !(now.readOnly && kinds[t] === 'changes')).length;
    box.replaceChildren(el('div', {class: 'tkhead'},
      el('span', {text: (title ? title + ' · ' : '') + (tools.length ? `${on} of ${tools.length} tools on` : now.readOnly ? 'It reads, and changes nothing' : 'It reads and changes things')}),
      readOnly ? el('label', {class: 'tkro'}, 'Read only', tkSwitch('Read only', now.readOnly,
        ro => set({readOnly: ro, tools: ro ? tools.filter(t => kinds[t] === 'reads') : now.tools}))) : null),
    ...tools.map(t => {
      const held = now.readOnly && kinds[t] === 'changes';
      return el('div', {class: 'tkrow' + (held ? ' off' : ''), title: held ? 'Read only: it changes things' : null}, kindMark(kinds[t]), toolName(t, about[t]),
        tkSwitch(t, now.tools.includes(t) && !held, on => set({...now, tools: on ? [...now.tools, t] : now.tools.filter(x => x !== t)}), held));
    }));
  };
  draw();
  return box;
}
// The tools its server lists, asked once (which starts it): what each does, and why it does not start
const TOOLS = {};
function toolsOf(name) {
  if (!(name in TOOLS)) {
    TOOLS[name] = null;
    access('tools-of', {name}, text => { TOOLS[name] = {error: text}; drawList(); }).then(got => { if (got) { TOOLS[name] = got; drawList(); } });
  }
  return TOOLS[name];
}
const aboutOf = name => Object.fromEntries((TOOLS[name]?.tools || []).map(t => [t.name, t.description.split('\n')[0]]));
// Each tool: what it does, as its server says (one that does not say changes things), and who may use it
const TOOLS_SHOWN = 6;  // more than that, a toolbox's tools are folded under their count
function toolList(b, who) {
  const known = toolsOf(b.name), about = aboutOf(b.name), names = Object.keys(b.tools);
  const mark = (t, kind) => el('span', {class: 'tkkind' + (kind === 'changes' ? ' writes' : ''), title: kind === 'changes' ? 'Changes things, as its server says (or it says nothing)' : 'Reads, as its server says',
    'aria-label': `${t}: ${kind === 'changes' ? 'changes things' : 'reads'}`}, ic(kind === 'changes' ? 'pen' : 'eye'));
  const list = el('div', {class: 'tklist'}, ...names.map(t => {
    const users = who(t);
    return el('div', {class: 'tkrow'}, mark(t, b.tools[t]), toolName(t, about[t]),
      el('span', {class: 'tkwho' + (users.length ? '' : ' none'), text: users.length ? users.join(', ') : 'Nobody yet'}));
  }));
  const reads = names.filter(t => b.tools[t] === 'reads').length, open = 'tools:' + b.name;
  const folded = () => el('details', {class: 'tkfold', open: mg.open.has(open) ? '' : null, on: {toggle: ev => { mg.open[ev.target.open ? 'add' : 'delete'](open); }}},
    el('summary', {}, el('b', {text: `${names.length} tools`}), el('span', {class: 'muted', text: `${reads} read, ${names.length - reads} change things`}), ic('next')), list);
  return mgSub('Its tools', el('span', {class: 'tklegend'}, ic('eye'), 'Reads', ic('pen'), 'Changes things'),
    !names.length ? null : names.length > TOOLS_SHOWN ? folded() : list,
    !known ? mgNone('Starting it to see its tools…') : known.error ? mgNone(known.error) : names.length ? null : mgNone('It lists no tool.'));
}
function manageTools(s) {
  if (!s.tools.length) return [empty('No toolboxes yet', STDIO + ' Its tools are offered to the assistants of the people you choose.'
    + (s.addTools ? '' : ' A toolbox is added on the machine Hive runs on: Manage on the page there, or hive tools add.'))];
  const admins = s.people.filter(p => p.admin), membersOfGroup = name => (s.groups.find(g => g.name === name) || {members: []}).members;
  return s.tools.map(b => {
    const agents = s.agents.filter(a => a.hive === '*' && usableBy(a.person, b).length && a.limits.tools[b.name] !== 'off'), key = g => (g.group ? 'group:' : 'person:') + g.who;
    const users = b.grants.map(g => g.who), reach = [...new Set([...admins.map(p => p.name), ...b.grants.flatMap(g => g.group ? membersOfGroup(g.who) : [g.who])])];
    const taken = new Set(b.grants.map(key)), who = el('select', {class: 'field', 'aria-label': 'Person or group'},
      ...[['Groups', s.groups.map(g => 'group:' + g.name)], ['People', s.people.filter(p => !p.admin).map(p => 'person:' + p.name)]]
        .map(([label, all]) => [label, all.filter(x => !taken.has(x))]).filter(([, all]) => all.length)
        .map(([label, all]) => el('optgroup', {label}, ...all.map(x => el('option', {value: x, text: x.slice(x.indexOf(':') + 1)})))));
    const add = ev => { ev.preventDefault(); mg.open.add(`use:${b.name}:${who.value}`); access('tools-for', {name: b.name, who: who.value}); };
    const grant = g => {
      const open = `use:${b.name}:${key(g)}`, save = now => access('tools-for', {name: b.name, who: key(g), readOnly: now.readOnly, tools: now.tools});
      return el('details', {class: 'mguse', open: mg.open.has(open) ? '' : null, on: {toggle: ev => { mg.open[ev.target.open ? 'add' : 'delete'](open); }}},
        el('summary', {}, mgRow(g.group ? badge('people') : face(g.who), el('b', {text: g.who}), g.group ? 'Group · ' + membersOfGroup(g.who).join(', ') : '',
          el('span', {class: 'mgfixed', text: toolSummary(b.tools, g)}), ic('next'), mgX('Remove access', () => access('revoke', {hive: toolTarget(b.name), who: key(g)})))),
        toolSwitches(b.tools, Object.keys(b.tools), {readOnly: g.readOnly, tools: g.tools}, save, Object.values(b.tools).includes('changes'), aboutOf(b.name)));
    };
    return mgCard('tools:' + b.name, badge('tool'), el('b', {text: b.name}), users.length ? 'Used by ' + users.join(', ') : 'Only admins',
      [el('span', {class: 'mgfaces', title: reach.join(', ')}, ...reach.slice(0, 4).map(face), reach.length > 4 ? el('span', {class: 'mgface mgmore', text: '+' + (reach.length - 4)}) : null), fact('bot', agents.length, 'assistant')],
      mgSub('How it runs', null, mgRow(badge('cog'), el('b', {text: b.run === 'isolated' ? 'Isolated · one per person, in their own folder' : 'Shared · one server for everyone'}), b.command)),
      toolList(b, t => [...admins.map(p => p.name), ...b.grants.filter(g => usedOf(b.tools, g).includes(t)).map(g => g.who)]),  // an admin uses every tool
      mgSub('Who can use it', null,
        who.options.length ? el('form', {class: 'mgshare', on: {submit: add}}, who, el('button', {class: 'btn', type: 'submit', text: 'Add'})) : null,
        ...b.grants.map(grant),
        ...admins.map(p => mgRow(face(p.name), el('b', {text: p.name}), '', el('span', {class: 'mgfixed', text: 'Admin: every tool'})))),
      agents.length ? mgSub('Assistants', null, ...agents.map(a => assistantRow(a, 'for ' + a.person, {box: b.name}))) : null,
      el('footer', {class: 'mgfoot'}, s.addTools ? mgAdd('Edit', () => toolboxDialog(b)) : el('span'), mgCut('Remove ' + b.name, () => access('remove-tools', {name: b.name}))));
  });
}
const STDIO = 'A toolbox is an MCP server that Hive starts on this machine with a command, and talks to over stdio. A server reached at a URL cannot be one.';
// Add a toolbox, or change one (b): its command and how it runs; on this machine only
function toolboxDialog(b) {
  const [label, name] = dfield('Name', b ? {value: b.name, disabled: ''} : {});
  const [said, command] = dfield('The command that starts it', {class: 'field mono', placeholder: 'python3 /path/to/server.py', value: b ? b.command : ''});
  const runs = [['shared', 'Shared', 'One server for everyone it is given to'], ['isolated', 'Isolated', 'One per person, in their own folder: no one sees another\'s']]
    .map(([value, title, sub]) => el('label', {class: 'dradio'}, el('input', {type: 'radio', name: 'run', value, checked: b && b.run === value ? '' : null}),
      el('span', {}, el('b', {text: title}), el('span', {class: 'muted', text: sub}))));
  dialog(b ? 'Edit ' + b.name : 'Add a toolbox', [el('p', {class: 'dsub', text: STDIO + (b ? ' Changed, it starts again with the new command at the next call.' : ' Its tools are offered at the one address for assistants, to the people you choose.')}),
    label, said, el('fieldset', {class: 'druns'}, el('legend', {text: 'How it runs'}), ...runs)], b ? 'Save' : 'Add',
    async say => {
      const run = runs.map(r => r.querySelector('input')).find(i => i.checked)?.value || '';
      const done = await access(b ? 'edit-tools' : 'new-tools', {name: name.value.trim(), command: command.value, run}, say);
      if (done) { delete TOOLS[done.done]; drawList(); }
      return !!done;
    });
}
const manageSecurity = () => [el('div', {class: 'mgcard mgplain mgdanger'}, mgRow(badge('shield'), el('b', {text: 'Reset all tokens'}), '',
  el('button', {class: 'btn sm mgred', type: 'button', text: 'Reset', on: {click: resetTokens}})),
  el('p', {class: 'mgsay', text: 'If you think a token or a link leaked. Every assistant is disconnected and everyone is signed out; invites not used yet stop working. People, passkeys and what is shared stay.'}))];
// ── Logs: the server's last lines, the newest first, and each part's level, as hive log sets it ──
const LOG_PARTS = [['calls', 'Calls', 'bot', 'Each tool an assistant calls'], ['access', 'Access', 'key', 'Sign-ins, assistants allowed, changes made here'],
  ['sync', 'Sync', 'sync', 'Each sync round'], ['toolbox', 'Toolboxes', 'tool', 'Toolbox servers starting, stopping, failing'],
  ['github', 'GitHub', 'branch', 'Problems with the GitHub App'], ['server', 'Server', 'term', 'Started, errors']];
const LOG_LEVELS = [['debug', 'Debug'], ['info', 'Info'], ['warning', 'Warnings'], ['error', 'Errors'], ['off', 'Off']];
const LOG_SHOWN = [['', 'Everything'], ['warning', 'Warnings and errors'], ['error', 'Errors only']];
const LOG_KEPT = 2000;  // as many as the server keeps
mg.log = {part: '', level: '', lines: [], levels: null, set: '', box: null, timer: 0, asked: 0};
const logLine = l => {
  const at = new Date(l.time);
  return el('div', {class: 'mgline lv-' + l.level}, el('time', {datetime: l.time, title: at.toLocaleString(), text: at.toLocaleTimeString([], {hour12: false})}),
    el('span', {class: 'lv', text: l.level.toUpperCase()}), el('span', {class: 'pt', text: l.part}), el('span', {class: 'tx', text: l.text}));
};
// The lines after those shown, of the part and level picked; `fresh`: all of them again. The latest ask wins.
async function logMore(fresh = false) {
  const L = mg.log, asked = ++L.asked, first = !L.levels;
  const {ok, said} = await postTo(ROOT + '/api/access/log', {part: L.part, level: L.level, after: fresh || !L.lines.length ? 0 : L.lines[0].n});
  if (!ok || asked !== L.asked) return;
  const got = said.lines.reverse();
  L.levels = said.levels; L.set = said.set;
  L.lines = (fresh ? got : [...got, ...L.lines]).slice(0, LOG_KEPT);
  if (first) { if (listing === 'manage' && mg.tab === 'logs') drawList(); return; }
  if (!L.box || !L.box.isConnected || !(fresh || got.length)) return;
  if (fresh || !L.box.querySelector('.mgline')) L.box.replaceChildren(...(L.lines.length ? L.lines.map(logLine) : [mgNone('Nothing logged yet.')]));
  else L.box.prepend(...got.map(logLine));
  while (L.box.childElementCount > LOG_KEPT) L.box.lastChild.remove();
}
async function logLevel(body) {
  const {ok, said} = await postTo(ROOT + '/api/access/log-level', body);
  if (!ok) return toast(said.error || 'It did not work', 'err');
  mg.log.levels = said.levels;
  await logMore();
  drawList();
}
function manageLogs() {
  const L = mg.log;
  if (!L.timer) L.timer = setInterval(() => { if (listing === 'manage' && mg.tab === 'logs' && !document.hidden) logMore(); }, 5000);
  if (!L.levels) logMore(true);
  const pick = (label, now, choices, change) => el('select', {class: 'field mglevel', 'aria-label': label, on: {change: ev => change(ev.target.value)}},
    ...choices.map(([value, text]) => el('option', {value, text, selected: value === now ? '' : null})));
  L.box = el('div', {class: 'mglog', role: 'log'}, ...(L.lines.length ? L.lines.map(logLine) : [mgNone('Nothing logged yet.')]));
  const reset = el('button', {class: 'btn sm', type: 'button', text: 'Reset', title: 'Back to how the server started (HIVE_LOG)',
    disabled: L.set ? null : '', on: {click: () => logLevel({reset: true})}});
  return [
    el('div', {class: 'mglogbar'}, pick('Part', L.part, [['', 'All parts'], ...LOG_PARTS.map(([key, label]) => [key, label])], v => { L.part = v; logMore(true); }),
      pick('Level', L.level, LOG_SHOWN, v => { L.level = v; logMore(true); })),
    L.box,
    el('p', {class: 'mgnone'}, 'The last 2,000 lines, kept until the server restarts. All of them are where its output goes (',
      el('code', {text: 'docker compose logs hive'}), ').'),
    L.levels ? mgSub('What is logged', reset, ...LOG_PARTS.map(([key, label, icon, about]) => mgRow(badge(icon), el('b', {text: label}), about,
      pick(label, L.levels[key], LOG_LEVELS, level => logLevel({part: key, level}))))) : null];
}
function copyLink(link) {
  const b = copyButton(link);
  b.lastChild.textContent = 'Copy link';
  b.addEventListener('click', () => setTimeout(() => { b.lastChild.textContent = 'Copy link'; }, 1700));
  return b;
}
// On this machine, a hive from a folder, as the menu's Add a hive does: made a hive first when it is not one yet
function addHiveDialog() {
  const [nameLabel, name] = dfield('Name', {placeholder: 'a name: research'}), [pathLabel, path] = dfield('Its folder', {placeholder: '~/notes', class: 'field mono'});
  const about = el('textarea', {class: 'field', rows: '2', maxlength: '300', placeholder: 'What goes in it, and what does not'});
  let create = false;
  dialog('Add a hive', [nameLabel, pathLabel, el('label', {class: 'dlabel'}, el('span', {text: 'What it is for (assistants read it)'}), about)], 'Add', async say => {
    const {ok, said} = await changeHives('add', {name: name.value.trim(), path: path.value.trim(), about: about.value, create});
    if (ok) { loadAccess(); return true; }
    create = said.again === 'create';
    say(create ? said.error.replace(/\.$/, '') + ': Add again to make it a hive.' : said.error || 'It did not work');
    return false;
  });
}
function newHive() {
  const [label, name] = dfield('Name of the new hive'), at = mg.state.hivesAt;
  const where = at ? el('p', {class: 'dsub'}) : null, tell = () => { if (where) where.textContent = `It goes in ${at}/${name.value.trim() || 'NAME'}`; };
  name.addEventListener('input', tell); tell();
  const about = el('textarea', {class: 'field', rows: '2', maxlength: '300', placeholder: 'What goes in it, and what does not'});
  dialog('New hive', [label, where, el('label', {class: 'dlabel'}, el('span', {text: 'What it is for (assistants read it)'}), about)], 'Create',
    async say => !!await access('new-hive', {name: name.value.trim(), about: about.value}, say));
}
// The hives on GitHub that are not here, from the GitHub App's repositories: asked for when Manage opens
function onGitHub() {
  const g = mg.github;
  if (!g) { mg.github = {}; access('github', {}, text => { mg.github = {error: text}; drawList(); }).then(got => { if (got) { mg.github = got; drawList(); } }); }
  if (!g || (!g.repos && !g.error)) return el('p', {class: 'mgnone', text: 'Looking…'});
  if (g.error) return el('p', {class: 'mgnone', text: g.error});
  if (!g.repos.length) return el('p', {class: 'mgnone', text: 'Every hive the GitHub App reaches is here.'});
  return g.repos.map(r => mgRow(badge('branch'), [el('b', {text: r.name}), r.private ? chip('kind', 'private') : null], '',
    g.clone ? el('button', {class: 'btn sm', type: 'button', text: 'Clone', on: {click: () => cloneHive(r.name)}})
      : el('code', {class: 'sub', text: 'hive github clone ' + r.name})));
}
function cloneHive(repo) {
  const [label, name] = dfield('Name of the hive', {value: repo.split('/')[1].replace(/[^A-Za-z0-9_-]/g, '-')}), at = mg.state.hivesAt;
  const where = at ? el('p', {class: 'dsub'}) : null, tell = () => { if (where) where.textContent = `It goes in ${at}/${name.value.trim() || 'NAME'}`; };
  name.addEventListener('input', tell); tell();
  dialog('Clone ' + repo, [label, where], 'Clone', async say => {
    const done = await access('clone', {repo, name: name.value.trim()}, say);
    if (done) { mg.github = null; drawList(); toast('Cloned: ' + done.done); }
    return !!done;
  });
}
function newGroup(people) {
  const [label, name] = dfield('Name of the new group'), box = members(people);
  dialog('New group', [label, box], 'Create', async say => !!await access('group', {name: name.value.trim(), members: membersOf(box), new: true}, say));
}
function resetTokens() {
  const [label, words] = dfield('Type "reset" to go on.');
  dialog('Reset all tokens?', [label], 'Reset', async say => !!await access('new-key', {words: words.value}, say), true);
}
// The link that saves a passkey, shown once in the dialog that made it
function showLink(box, made, title, said) {
  sessionStorage.setItem(INVITE + made.name, JSON.stringify({link: made.link, until: made.expires}));
  drawList();
  const code = el('div', {class: 'qr', role: 'img', 'aria-label': 'Code to scan for the link'});
  box.firstChild.replaceChildren(el('h2', {text: title}), el('p', {text: said}), code, el('code', {class: 'mono dlink', text: made.link}),
    el('div', {class: 'arow'}, copyButton(made.link, 'Copy link'), el('button', {class: 'btn', type: 'button', text: 'Close', on: {click: () => box.close()}})));
  drawQR(code, made.link);
  return false;
}
// The link as a code a phone's camera reads: dark on light whatever the theme, as scanners expect
let qrLoaded;
async function drawQR(box, text) {
  qrLoaded ||= new Promise((ok, no) => document.head.append(el('script', {src: ROOT + '/static/qrcode.js', on: {load: ok, error: no}})));
  try { await qrLoaded; } catch { box.remove(); return; }
  const qr = qrcode(0, 'L'); qr.addData(text); qr.make();  // a screen is not smudged: the least correction, the fewest dots
  const n = qr.getModuleCount(), dots = [];
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) dots.push(`M${c + 4} ${r + 4}h1v1h-1z`);
  box.innerHTML = `<svg viewBox="0 0 ${n + 8} ${n + 8}" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#fff"/><path fill="#000" d="${dots.join('')}"/></svg>`;
}
function invite() {
  const [label, name] = dfield('Their name'), [deviceLabel, device] = dfield('Name of their device (optional)', {required: null, maxlength: '40'});
  const admin = tick('Admin: can manage everything', false);
  if (mg.state.external) return dialog('Invite', [label], 'Create invite', async (say, box) => {
    const made = await access('invite', {name: name.value.trim()}, say);
    if (!made) return false;
    if (made.link) return showLink(box, made, 'Invite', 'Send this link, or let them scan the code. It works once, for 7 days.');
    toast(made.name + ' has an account already: they sign in as usual.');
    return true;
  });
  dialog('Invite', [label, deviceLabel, admin], 'Create invite', async (say, box) => {
    const made = await access('invite', {name: name.value.trim(), device: device.value.trim(), admin: admin.firstChild.checked}, say);
    return made ? showLink(box, made, 'Invite', 'Send this link, or let them scan the code. It works once, for 15 minutes.') : false;
  });
}
function addPasskey(person) {
  const [label, device] = dfield('Name of the device', {placeholder: 'iPhone, work laptop…', maxlength: '40'});
  dialog('Add a passkey for ' + person, [label], 'Create link', async (say, box) => {
    const made = await access('invite', {name: person, device: device.value.trim()}, say);
    return made ? showLink(box, made, 'Add a passkey for ' + person, 'Scan this code with the device\'s camera, or open the link on it. It works once, for 15 minutes.') : false;
  });
}
function renamePasskey(person, key) {
  const [label, device] = dfield('Name of the device', {value: key.device, required: null, maxlength: '40'});
  dialog('Rename this passkey', [label], 'Save', async say => !!await access('rename', {name: person, passkey: key.id, device: device.value.trim()}, say));
}
// A change several notes are based on: said once, what changed in view, kept for all of them at once; `alone`
// in the review, under its own head, with a note to say what you checked
const causeSaid = c => '“' + c.name.replace(/\.$/, '') + '” ' + c.said;
function causeCard(c, alone = false) {
  const keepAll = async note => {
    const {ok, said} = await post('keep', {item: c.keep, note, within: c.within || ''});
    if (!ok) return toast(said.error || 'It did not work', 'err');
    answered([], plural(c.items.length, 'note') + ' based on ' + cut(c.name, 50) + ': still apply', said);
  };
  return el('div', {class: 'isec cause', 'data-id': c.id}, alone ? null : el('h4', {text: causeSaid(c)}),
    el('div', {class: 'hint', text: basedOnIt(c.items.length) + ': do they still apply?'}), rowsOf(c.items.map(id => byId.get(id)).filter(Boolean)),
    c.diff ? el('div', {class: 'diffs'}, diffBlock(c.diff, {of: c.id})) : null,
    WRITES ? ask({keep: keepAll, update: () => reviewTo(c.id), note: alone, many: true,
      keepLabel: `All ${c.items.length} still apply`, updateLabel: 'Go through them one by one',
      keepTip: `You checked all ${c.items.length}: they still apply`, updateTip: 'Check each note on its own'}) : null,
    alsoBlock(c.after.map(id => byId.get(id)).filter(Boolean)));
}
// One to review, in the list: what it is, why it is there, and the question
function askRow(n) {
  return el('div', {class: 'qitem'}, el('div', {class: 'qmain'}, irow(n), el('div', {class: 'why', text: whyOf(n)})),
    askItem(n), alsoBlock(alsoOf(n.id)));
}
// what clears with it, folded when it is long
const alsoBlock = list => list.length ? el('details', {class: 'also', open: list.length <= 3 ? '' : null},
  el('summary', {class: 'hint', text: 'Also based on this · ' + list.length}), rowsOf(list)) : null;
function sayTitle() {
  const n = shown.kind === 'node' ? nodeOf(shown.id) : null;
  document.title = (n && n.id !== '' ? (isTopic(n) ? n.path + '/' : n.title) + ' · ' : shown.kind === 'list' ? listOf(shown.key).title + ' · ' : shown.kind === 'review' ? 'Review · ' : '') + 'Hive';
}
function closeInspector() {
  if (listing && shown.kind !== 'list') inspect({kind: 'list', key: listing});
  if (phone.matches) { sheet(false); return; }
  app.classList.add('insp-off');
  if (dock !== 'float') store.set('hive-insp-off', true);  // closing what is over the page does not fold the panel away
}
$('insptoggle').addEventListener('click', () => {
  if (phone.matches) { sheet(!insp.classList.contains('up')); return; }
  const off = !app.classList.contains('insp-off');
  app.classList.toggle('insp-off', off); store.set('hive-insp-off', off);
});
if (store.get('hive-insp-off', false)) app.classList.add('insp-off');
// Its size, once dragged, is kept as a share of the window, so it follows the window: a width on the right, a
// height at the bottom; a double-click goes back to the default
const shares = {w: '--insp-pct', h: '--insp-hpct'}, rootStyle = document.documentElement.style;
for (const k in shares) { const v = store.get('hive-insp-share-' + k, null); if (v) rootStyle.setProperty(shares[k], v); }
const bound = (lo, hi, v) => Math.max(lo, Math.min(hi, v));
const grip = $('grip'), gripSide = () => (dock === 'bottom' ? 'h' : 'w');
grip.addEventListener('pointerdown', ev => {
  const k = gripSide(), box = insp.getBoundingClientRect(), x = ev.clientX, y = ev.clientY;
  const share = e => Math.round(10 * (k === 'h' ? bound(20, 80, 100 * (box.height + y - e.clientY) / innerHeight)
    : bound(20, 70, 100 * (box.width + x - e.clientX) / innerWidth))) / 10;
  let moved = false;
  grip.setPointerCapture(ev.pointerId); grip.classList.add('on');
  const move = e => { moved = true; rootStyle.setProperty(shares[k], share(e)); };
  const up = e => { grip.classList.remove('on'); grip.removeEventListener('pointermove', move); if (moved) store.set('hive-insp-share-' + k, share(e)); };
  grip.addEventListener('pointermove', move); grip.addEventListener('pointerup', up, {once: true});
});
grip.addEventListener('dblclick', () => { const k = gripSide(); rootStyle.removeProperty(shares[k]); store.set('hive-insp-share-' + k, null); });
// In the middle, a note is over the page: the rest waits behind it, and a click beside it or Esc closes it
let floated = false, focusedBefore = null;
function floatCheck() {
  const on = dock === 'float' && !phone.matches && !app.classList.contains('insp-off') && !app.classList.contains('insp-idle');
  if (on === floated) return;
  floated = on;
  for (const x of app.children) if (x !== insp) x.inert = on;
  if (on) { focusedBefore = document.activeElement; insp.focus({preventScroll: true}); }
  else if (focusedBefore && focusedBefore.isConnected) focusedBefore.focus({preventScroll: true});
}
new MutationObserver(floatCheck).observe(app, {attributes: true, attributeFilter: ['class']});
app.addEventListener('click', ev => { if (ev.target === app && floated) closeInspector(); });
// Its header moves it, never so far that its top leaves the window; where it was put stays while the page is open
let shift = [0, 0];
function moveFloat(x, y) {
  const r = insp.getBoundingClientRect(), left = r.left - shift[0], top = r.top - shift[1];  // where it is when not moved
  shift = [bound(120 - left - r.width, innerWidth - 120 - left, x), bound(-top, innerHeight - 48 - top, y)];
  insp.style.setProperty('--fx', shift[0] + 'px'); insp.style.setProperty('--fy', shift[1] + 'px');
}
insp.addEventListener('pointerdown', ev => {
  if (!floated || ev.button !== 0 || !ev.target.closest('.ihead,.qbar') || ev.target.closest('button,a,input,textarea,select,label,[contenteditable]')) return;
  ev.preventDefault();
  const [x, y] = shift, from = [ev.clientX, ev.clientY];
  const move = e => moveFloat(x + e.clientX - from[0], y + e.clientY - from[1]);
  addEventListener('pointermove', move);
  addEventListener('pointerup', () => removeEventListener('pointermove', move), {once: true});
});
addEventListener('resize', () => { if (floated) moveFloat(...shift); });
// On a phone: the inspector is a sheet from the bottom, the topics a drawer from the left
const phone = matchMedia('(max-width: 760px)');
phone.addEventListener('change', floatCheck);
function sheet(up, full = false) { if (phone.matches) { insp.classList.toggle('up', up); insp.classList.toggle('full', up && full); } }
let swiped = 0;
insp.addEventListener('click', ev => { if (phone.matches && !insp.classList.contains('up') && !ev.target.closest('.x') && Date.now() - swiped > 400) sheet(true); });
// Its top dragged up opens it, then to the full height; dragged down, a step back
insp.addEventListener('pointerdown', ev => {
  if (!phone.matches || !ev.target.closest('.ihead') || ev.target.closest('button,a,input,textarea,select')) return;
  const y = ev.clientY;
  addEventListener('pointerup', e => {
    const dy = e.clientY - y, up = insp.classList.contains('up');
    if (Math.abs(dy) < 40) return;
    swiped = Date.now();
    if (dy < 0) sheet(true, up); else sheet(insp.classList.contains('full'));
  }, {once: true});
});
function closeSide() { $('side').classList.remove('open'); }
$('menu').addEventListener('click', ev => { ev.stopPropagation(); $('side').classList.toggle('open'); });
// The logo folds the side panel to its icons, with their counts; again unfolds it
function foldSide(on) {
  $('app').classList.toggle('folded', on); store.set('hive-folded', on);
  $('brand').title = on ? 'Unfold the side panel' : 'Fold the side panel';
}
$('brand').addEventListener('click', () => foldSide(!$('app').classList.contains('folded')));
foldSide(store.get('hive-folded', false));
$('canvas').addEventListener('pointerdown', closeSide);

// One way to select, whichever drawing is shown
function select(id, from) {
  if (listing) inspect({kind: 'node', id: id || ''});
  else if (mode === 'hive') { selectHive(id || null); if (id) centerOn(id); inspect({kind: 'node', id: id || ''}); }
  else go(id, from);
  sheet(true);
}
function pointAt(id) { if (mode === 'hive' && cy) { pointed = id; lightHive(); } }

// ── acting ─────
// Served live, the inspector acts on what it shows, through the verbs, as the person. What is to review
// asks Still true? (Keep it, or Update it); a to-do is closed, a page to read says what it said; its text is
// edited where it is shown; the rest is in the ⋯ menu. One panel at a time, under the head.
const act = {id: null, panel: null, form: null};
const canAct = n => WRITES && n && n.id !== '' && !n.external;
// A new version replaces an item of the same kind (`add --replaces`); a to-do is edited or closed instead
const replaceable = n => n && !isTopic(n) && !n.external && n.kind !== 'to-do' && !n.unread;
const asksOld = n => n.old && !n.changed;  // Getting old: Later asks when to ask again
const PANELS = {
  done: {label: 'Done', hint: 'close it with what came of it', group: 'Now', icon: 'check', key: 'D', when: n => n.open},
  said: {label: 'Write what it said', hint: 'close the page to read with what you found', group: 'Now', icon: 'check', key: 'D', when: n => n.unread},
  move: {label: 'Move to a topic', hint: 'file it somewhere else', group: 'Organise', icon: 'folder', key: 'M', when: () => true,
    topicLabel: 'Rename or move', topicHint: 'a new path renames it, everything in it follows'},
  tag: {label: 'Tags', hint: 'group it with others, pin it for every assistant', group: 'Organise', icon: 'tag', key: 'T', when: n => !isTopic(n)},
  source: {label: 'Add a source', hint: 'where it came from: a page, a person, a file', group: 'Links', icon: 'external', when: n => !isTopic(n)},
  basedOn: {label: 'Add what it is based on', hint: 'the notes it follows from', group: 'Links', icon: 'branch', when: n => !isTopic(n) || n.page},
  pick: {label: 'Link to another note', hint: 'then pick it, in Focus or on the Map', group: 'Links', icon: 'link', key: 'L', when: n => !isTopic(n) || n.page},
  replace: {label: 'Write a new version', hint: 'the old one stays in its history', group: 'Over time', icon: 'reload', when: n => replaceable(n)},
  remind: {label: 'Remind me', hint: 'when to ask again if it is still true', group: 'Over time', icon: 'clock', when: n => replaceable(n) && !asksOld(n)},
  snapshot: {label: 'Stop watching it', hint: 'true then: Hive does not ask about it again', group: 'Over time', icon: 'unwatch',
    when: n => !isTopic(n) && !n.snapshot && !n.dated && (n.changed || n.after)},
  delete: {label: 'Delete', hint: 'one commit: Undo brings it back', group: '', danger: true, icon: 'trash', when: () => true},
  update: {label: 'Update', when: () => false},  // the answer's own button
  link: {label: 'Link', when: () => false},  // opened with what was picked on the map
};
function actionBar(n) {
  if (!canAct(n) || (act.id === n.id && act.panel === 'update')) return null;
  const first = n.changed || n.old ? null : n.open ? 'done' : n.unread ? 'said' : null;
  const rest = Object.keys(PANELS).filter(k => k !== first && PANELS[k].group !== undefined && PANELS[k].when(n));
  const more = menuButton(rest.map(k => {
    const p = PANELS[k], topic = isTopic(n) && p.topicLabel;
    return {label: topic ? p.topicLabel : p.label, hint: topic ? p.topicHint : p.hint, group: p.group, danger: p.danger, key: p.key, icon: p.icon,
      run: k === 'pick' ? () => linkFrom(n.id) : () => openPanel(n, k)};
  }));
  if (n.changed || n.old) return askItem(n, [more], true);
  return el('div', {class: 'actbar'},
    first ? el('button', {class: 'btn primary sm', type: 'button', on: {click: () => openPanel(n, first)}}, ic('check'), PANELS[first].label) : null,
    n.new && !first ? el('button', {class: 'btn sm', type: 'button', title: 'You read what the assistant wrote, and it looks right: it is no longer new', on: {click: () => keepIt(n, LOOKED)}}, ic('check'), 'Looks right') : null,
    el('button', {class: 'btn sm', type: 'button', title: 'Edit the text (e)', on: {click: () => openPanel(n, 'edit')}}, ic('pen'), 'Edit'), more);
}
// Still true? Keep it in one click (a note says what you checked), or Update it: edited, it counts as kept
const KEPT = 'Checked: still applies', UPDATED = 'Updated after the change', LOOKED = 'Read it: looks right';
const REMIND = [['1w', '1 week'], ['2w', '2 weeks'], ['1m', '1 month'], ['3m', '3 months'], ['6m', '6 months'], ['1y', '1 year'], ['ever', 'Never']];
const UNIT_WORDS = [['min', 'minutes'], ['h', 'hours'], ['d', 'days'], ['w', 'weeks'], ['m', 'months'], ['y', 'years']];
// The day it comes to; within a day, the time too
const askAgain = k => {
  const at = new Date(remindAt(k)), today = at.toDateString() === new Date().toDateString();
  return at - Date.now() < 864e5 ? 'at ' + at.toLocaleString(undefined, {...(today ? {} : {weekday: 'short'}), hour: 'numeric', minute: '2-digit'}) : 'on ' + dayOf(at.toISOString());
};
// When to ask again: a quick pick, or any number of days, weeks, months or years, with the day it comes to
function remindChooser(now) {
  const said = el('div', {class: 'hint'});
  const tell = k => { said.textContent = k === 'ever' ? 'It asks only when what it is based on changes.' : 'It asks again ' + askAgain(k) + '.'; };
  const chips = REMIND.map(([k, label]) => el('button', {class: 'rchip', type: 'button', 'data-k': k, text: label, on: {click: () => choose(k)}}));
  const num = el('input', {class: 'field rnum', type: 'number', min: '1', max: '999', value: '2', 'aria-label': 'How many'});
  const unit = el('select', {class: 'field runit', 'aria-label': 'Days, weeks, months or years'}, UNIT_WORDS.map(([v, t]) => el('option', {value: v, text: t})));
  const set = DURATION.exec(now || '');  // the custom fields say the one it has, when no chip does
  if (set && !REMIND.some(([k]) => k === now)) { num.value = set[1]; unit.value = set[2]; } else unit.value = 'w';
  const custom = () => Math.max(1, Math.min(999, parseInt(num.value, 10) || 1)) + unit.value;
  const choose = k => { box.value = k; chips.forEach(c => c.classList.toggle('on', c.dataset.k === k)); tell(k); };
  for (const field of [num, unit]) field.addEventListener('input', () => choose(custom()));
  const box = el('div', {class: 'remind'}, el('div', {class: 'rchips'}, chips), el('div', {class: 'rcustom'}, el('span', {text: 'In'}), num, unit), said);
  box.value = now;
  chips.forEach(c => c.classList.toggle('on', c.dataset.k === now));
  tell(now);
  return box;
}
// Still applies keeps it, Update note edits it; for a change several notes rest on, going through them comes
// first and keeping them all second; a note about a past day has a third: stop watching it, true on that day
function ask({keep, update, keepLabel = 'Still applies', updateLabel = 'Update note', keepTip = 'You checked: it still applies',
  updateTip = 'It needs changing: edit it', record = null, also = [], note = false, many = false}) {
  const said = note ? el('input', {class: 'field', type: 'text', placeholder: 'What did you check? (optional)', 'aria-label': 'What did you check? (optional)'}) : null;
  const yes = () => keep((said && said.value.trim()) || KEPT);
  said?.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); yes(); } else if (ev.key === 'Escape') said.blur(); });
  const box = el('div', {class: 'ask'},
    el('div', {class: 'actbar'},
      ...(many ? [1, 0] : [0, 1]).map(first => first
        ? el('button', {class: 'btn sm ans no', type: 'button', title: updateTip, on: {click: update}}, many ? null : ic('pen'), updateLabel)
        : el('button', {class: 'btn sm ans yes', type: 'button', title: keepTip, on: {click: yes}}, ic('check'), keepLabel)),
      record ? el('button', {class: 'btn sm rec', type: 'button', title: record.tip, on: {click: () => record.run((said && said.value.trim()) || record.note)}},
        ic('unwatch'), record.label) : null, ...also),
    said, record && note ? el('div', {class: 'hint', text: record.hint}) : null);
  return Object.assign(box, {keep: yes, update});
}
const recordOf = n => {
  if (!n.dated || n.snapshot) return null;
  const day = dayOf(n.dated);
  return {label: 'Stop watching', note: 'True on ' + day, run: note => keepIt(n, note, true),
    tip: `True on ${day}: stop watching what it is based on`,
    hint: `This note is about ${day}. If it only says what happened that day, stop watching it: the change since does not make it wrong.`};
};
const askItem = (n, more = [], note = false) => canAct(n) ? ask({keep: note => keepIt(n, note), update: () => openPanel(n, 'update'), note, record: recordOf(n),
  also: [el('button', {class: 'btn sm later', type: 'button', title: asksOld(n) ? 'Not now: pick when it asks again' : 'Not now: say why, and it comes back to review later',
    on: {click: () => openPanel(n, 'defer')}}, ic('later'), 'Later'), ...more]}) : null;
// An answer given: everything drawn again from the hive, the next one to review in view
async function answered(ids, text, said = {}) {
  act.id = act.panel = act.form = null;
  try { await fetchGraph(ids); } catch (e) { /* the live feed brings it */ }
  if (shown.kind === 'review') reviewAt(shown.i); else renderInspector();
  if (listing) drawList();
  toast(text, 'ok', undoOf(said));
}
async function keepIt(n, note = KEPT, snapshot = false) {
  const {ok, said} = await post('keep', {item: n.id, note, ...(snapshot ? {snapshot} : {})});
  if (!ok) return toast(said.error || 'It did not work', 'err');
  answered([n.id], snapshot ? 'Stopped watching “' + cut(n.title, 60) + '”' : '“' + cut(n.title, 60) + (note === LOOKED ? '” looks right' : '” still applies'), said);
}
async function remindIn(n, k, form = null) {
  const {ok, status, said} = await post('edit', {item: n.id, remind: k});
  if (!ok) return form ? failed(form, {status, said}, {}) : toast(said.error || 'It did not work', 'err');
  answered([n.id], k === 'ever' ? 'It will not ask about it again' : 'It asks again ' + askAgain(k), said);
}
// What the page did, taken back as `hive undo CHANGE` does: a new commit, refused if a later change touched it
async function undo(change) {
  const {ok, said} = await post('undo', {change});
  if (!ok) { toast(said.error || 'It could not be undone', 'err'); return; }
  if (shown.id && !byId.has(shown.id)) select('');
  try { await fetchGraph([]); } catch (e) { /* the live feed brings it */ }
  told(said);
}
const undoOf = said => said && said.change ? ['Undo', () => undo(said.change)] : null;
// A source or a reason taken off: one click, and Undo puts it back
function unlinkButton(n, rel, target) {
  if (!canAct(n)) return null;
  const word = {'based-on': 'No longer based on this', [CONTRADICTS]: 'Take this off'}[rel] || 'Take this source off';
  return el('button', {class: 'btn icon xs cut', type: 'button', title: word, 'aria-label': word,
    on: {click: async ev => {
      ev.stopPropagation();
      const {ok, said} = await post('link', {item: n.id, rel, targets: [target], remove: true});
      if (!ok) return toast(said.error || 'It did not work', 'err');
      await fetchGraph([n.id]);
      told(said, 'ok', undoOf(said));
    }}}, ic('x'));
}
// A menu opens under its button, or over it when there is more room there; fixed to the window, so no pane
// cuts it, and scrolled when taller than the room
function place(list, btn) {
  if (list.classList.contains('hide')) return;
  list.style.maxHeight = '';
  const b = btn.getBoundingClientRect(), below = innerHeight - b.bottom - 12, above = b.top - 12, up = list.offsetHeight > below && above > below;
  Object.assign(list.style, {position: 'fixed', right: 'auto', left: bound(8, innerWidth - 8 - list.offsetWidth, b.left) + 'px',
    top: up ? 'auto' : b.bottom + 4 + 'px', bottom: up ? innerHeight - b.top + 4 + 'px' : 'auto', maxHeight: (up ? above : below) + 'px'});
}
// it stays where it opened: a scroll or a resize closes it
const unplace = ev => {
  if (ev.target instanceof Element && ev.target.closest('.menu, .tagpick')) return;
  document.querySelectorAll('.menu.acts').forEach(m => m.classList.add('hide'));
  document.querySelectorAll('.tagpick').forEach(x => x.close());
};
addEventListener('scroll', unplace, true);
addEventListener('resize', unplace);
// Entries in groups, each with a line saying what it does; on a ⋯, or on a button that says it (`face`)
function menuButton(entries, face = '') {
  const wrap = el('div', {class: 'menuwrap'});
  const list = el('div', {class: 'menu acts hide', role: 'menu'}, entries.flatMap((e, i) => [
    i && e.group !== entries[i - 1].group ? el('div', {class: 'msep', role: 'separator'}, e.group ? el('span', {text: e.group}) : null)
      : !i && e.group ? el('div', {class: 'msep first'}, el('span', {text: e.group})) : null,
    el('button', {type: 'button', role: 'menuitem', class: e.danger ? 'danger' : null, on: {click: () => { list.classList.add('hide'); e.run(); }}},
      el('span', {class: 'ml'}, e.icon ? ic(e.icon) : null, e.label, e.key ? el('span', {class: 'kbd', 'aria-hidden': 'true', text: e.key}) : null),
      e.hint ? el('span', {class: 'mh', text: e.hint}) : null)]));
  const btn = el('button', {class: face ? 'btn sm' : 'btn sm icon', type: 'button', title: face ? null : 'More', 'aria-label': face || 'More actions', 'aria-haspopup': 'true',
    on: {click: ev => {
      ev.stopPropagation(); document.querySelectorAll('.menu').forEach(m => m !== list && m.classList.add('hide'));
      // open, it sits on the page itself, so no pane it was in can cut it; one left from before goes
      document.querySelectorAll('body>.menu.acts').forEach(m => m !== list && m.remove());
      if (list.parentElement !== document.body) document.body.append(list);
      list.classList.toggle('hide'); place(list, btn);
    }}},
    face ? [face, ic('down')] : ic('dots'));
  wrap.append(btn, list);
  return wrap;
}
document.addEventListener('click', () => document.querySelectorAll('.menu').forEach(m => m.classList.add('hide')));
const editing = n => (act.id === n.id && act.panel === 'edit' ? act.form : null);
function editable(n, block) {
  if (!canAct(n)) return block;
  block.classList.add('editable');
  block.title = 'Click to edit';
  block.addEventListener('click', ev => { if (!getSelection().toString() && !ev.target.closest('a')) openPanel(n, 'edit'); });
  return block;
}
const panelFor = n => (act.id === n.id && act.panel && act.panel !== 'edit' ? act.form : null);
function closePanel() { act.id = act.panel = act.form = null; renderInspector(); }

// The fields: a few words that find an item (several, as chips), a topic, tags
function pickList(placeholder, filter = n => !isTopic(n)) {
  const chosen = [], box = el('div', {class: 'picks'}), input = el('input', {class: 'field', type: 'text', placeholder, autocomplete: 'off', spellcheck: 'false'});
  const wrap = el('div', {class: 'fieldwrap'}, box, input);
  const draw = () => box.replaceChildren(...chosen.map((c, i) => el('span', {class: 'chip pick'}, c.n ? markOf(c.n) : null, el('span', {text: c.label}),
    el('button', {type: 'button', 'aria-label': 'Remove', on: {click: () => { chosen.splice(i, 1); draw(); }}}, ic('x')))));
  const add = (value, label, n) => { chosen.push({value, label, n}); input.value = ''; draw(); };
  suggest(input, text => findNodes(text, filter, 6), n => add(n.id, isTopic(n) ? n.path + '/' : n.title, n));
  input.addEventListener('keydown', ev => { if (ev.key === 'Enter' && input.value.trim() && !ev.metaKey && !ev.ctrlKey) { ev.preventDefault(); add(input.value.trim(), input.value.trim()); } });
  wrap.read = () => [...chosen.map(c => c.value), ...(input.value.trim() ? [input.value.trim()] : [])];
  wrap.focus = () => input.focus();
  wrap.add = add;
  return wrap;
}
function topicField(value) {
  const input = el('input', {class: 'field', type: 'text', placeholder: 'a topic: trip/kyoto/', autocomplete: 'off', spellcheck: 'false', value: value || ''});
  const wrap = el('div', {class: 'fieldwrap'}, input);
  suggest(input, text => { const q = text.trim().toLowerCase(); return q ? topicNodes.map(p => p.path + '/').filter(p => p.includes(q) && p !== q).slice(0, 8) : []; },
    p => { input.value = p; }, wordOption('/'));
  wrap.read = () => input.value.trim();
  wrap.focus = () => input.focus();
  return wrap;
}
// + Tag, as GitHub's labels: every tag of the hive, the note's own ticked and first, filtered as you type; a word
// no tag has is a new one, Pinned shows it to every assistant. Saved as one change when it closes
const NOT_TAGS = ['done', 'ruled-out', 'unread', 'decided', 'todo', 'to-do', 'pinned'];
function tagPicker(n, anchor) {
  if (Date.now() - (anchor.closedAt || 0) < 400) return;  // a click on + Tag again closes it
  document.querySelectorAll('.tagpick').forEach(x => x.close());
  const had = new Set([...n.tags, ...(n.pinned ? ['pinned'] : [])]), on = new Set(had), made = [], count = new Map();
  for (const x of DATA.nodes) for (const t of x.tags) count.set(t, (count.get(t) || 0) + 1);
  const uses = t => count.get(t) || 0;
  const order = [...tagNames].sort((a, b) => (had.has(b) - had.has(a)) || (uses(b) - uses(a)) || a.localeCompare(b));
  const input = el('input', {class: 'field', type: 'text', placeholder: 'Find a tag, or type a new one', autocomplete: 'off', spellcheck: 'false', 'aria-label': 'Find a tag, or type a new one'});
  const list = el('div', {class: 'tplist', role: 'listbox', 'aria-multiselectable': 'true', 'aria-label': 'Tags'});
  const box = el('div', {class: 'tagpick', role: 'dialog', 'aria-label': 'Tags of this note'}, input, list);
  let rows = [], at = 0;
  const flip = t => { on.has(t) ? on.delete(t) : on.add(t); };
  const row = (t, face, run) => el('button', {class: 'tprow', type: 'button', role: 'option', 'aria-selected': String(t ? on.has(t) : false), tabindex: '-1',
    on: {mousedown: ev => ev.preventDefault(), click: () => { run(); if (input.value) input.value = ''; draw(); input.focus(); }}}, ...face);
  function draw() {
    const q = slug(input.value.replace(/^[@#]/, ''));
    const tags = [...made, ...order].filter(t => !q || t.includes(q));
    rows = tags.map(t => row(t, [el('span', {class: 'tick'}, ic('check')), el('span', {class: 'dot', style: '--c:' + tagColour(t)}), el('span', {class: 'nm', text: '@' + t}),
      el('span', {class: 'n', text: made.includes(t) ? 'new' : String(uses(t))})], () => flip(t)));
    if (q && !tags.includes(q) && !NOT_TAGS.includes(q))
      rows.push(row('', [el('span', {class: 'tick on'}, ic('plus')), el('span'), el('span', {class: 'nm', text: 'New tag @' + q})], () => { made.unshift(q); on.add(q); }));
    if (!q || 'pinned'.includes(q))
      rows.push(row('pinned', [el('span', {class: 'tick'}, ic('check')), el('span', {class: 'star', text: '★'}), el('span', {class: 'nm', text: 'Pinned'}),
        el('span', {class: 'n', text: 'every assistant sees it'})], () => flip('pinned')));
    at = Math.min(at, rows.length - 1);
    rows.forEach((r, i) => r.classList.toggle('at', i === at));
    list.replaceChildren(...rows.length ? rows : [el('div', {class: 'hint', text: 'Type a word to make a tag.'})]);
    rows[at]?.scrollIntoView({block: 'nearest'});
  }
  input.addEventListener('input', () => { at = 0; draw(); });
  input.addEventListener('keydown', ev => {
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); at = (at + (ev.key === 'ArrowDown' ? 1 : -1) + rows.length) % Math.max(rows.length, 1); draw(); }
    else if (ev.key === 'Enter') { ev.preventDefault(); rows[at]?.click(); }
    else if (ev.key === 'Escape' || ev.key === 'Tab') { ev.preventDefault(); ev.stopPropagation(); box.close(); }
  });
  const outside = ev => { if (box.contains(ev.target)) return; if (anchor.contains(ev.target)) anchor.closedAt = Date.now(); box.close(); };
  box.close = async () => {
    if (!box.isConnected) return;
    box.remove(); removeEventListener('pointerdown', outside, true);
    if (anchor.isConnected) anchor.focus({preventScroll: true});
    const add = [...on].filter(t => !had.has(t)), remove = [...had].filter(t => !on.has(t));
    if (!add.length && !remove.length) return;
    const {ok, said} = await post('tag', {item: n.id, add, remove});
    if (!ok) return toast(said.error || 'It did not work', 'err');
    answered([n.id], 'Tags of “' + cut(n.title, 50) + '”: ' + [...add.map(t => '+@' + t), ...remove.map(t => '−@' + t)].join(' '), said);
  };
  document.body.append(box);
  draw();
  place(box, anchor);
  addEventListener('pointerdown', outside, true);
  input.focus();
}
function textArea(value, placeholder, rows = 3) {
  const t = el('textarea', {class: 'field', rows: String(rows), placeholder});
  t.value = value || ''; t.read = () => t.value;
  return t;
}
// A note's text: written, or seen as it will look (P), or both side by side as it is written; [[ and a few words links a note
// A note's title, to change: what it reads is the new title, or nothing when it was left as it is
function titleField(n) {
  const input = el('input', {class: 'field', type: 'text', value: n.title, 'aria-label': 'Title', placeholder: 'Title', maxlength: '200', autocomplete: 'off'});
  input.read = () => (input.value.trim() && input.value.trim() !== n.title ? input.value.trim() : '');
  return input;
}
function noteEditor(value, here, placeholder, side = false) {
  const text = grown(textArea(value, placeholder, 8)), view = el('div', {class: 'mdview hide', tabindex: '0'});
  const hint = el('div', {class: 'hint hide', text: 'Link a note: a few words or its ID · Tab: based on it'});
  const tabs = seg([['write', 'Write'], ['preview', 'Preview']], 'write', k => {
    const on = k === 'preview';
    text.classList.toggle('hide', on); view.classList.toggle('hide', !on); hint.classList.add('hide');
    if (on) draw();
    (on ? view : text).focus();
  });
  const draw = () => view.replaceChildren(text.value.trim() ? md(text.value, here, () => {}) : el('div', {class: 'prose dim', text: 'Nothing to show yet'}));
  tabs.title = 'Write · Preview (P)';
  const flip = ev => { ev.preventDefault(); tabs.children[tabs.value === 'write' ? 1 : 0].click(); };
  const asked = () => { const m = text.value.slice(0, text.selectionStart).match(/\[\[([^\]|\n]*)$/); return m ? m[1] : null; };
  const wrap = el('div', {class: 'fieldwrap noteeditor'}, tabs, text, view, hint);
  suggest(text, () => { const q = asked(); hint.classList.toggle('hide', q === null); return q && q.trim() ? findNodes(q, n => n.id !== here, 6) : []; },
    (n, ev) => {
      const at = text.selectionStart, from = text.value.lastIndexOf('[[', at), closed = text.value.startsWith(']]', at);
      text.setRangeText('[[' + n.ref.replace(/[[\]]/g, '') + (ev.key === 'Tab' ? '||based-on' : '') + ']]', from, at + (closed ? 2 : 0), 'end');
      hint.classList.add('hide'); text.focus();
    });
  if (side) {
    let soon = 0;
    wrap.classList.add('side'); tabs.classList.add('hide'); view.classList.remove('hide'); draw();
    text.addEventListener('input', () => { clearTimeout(soon); soon = setTimeout(draw, 150); });
  } else {
    text.addEventListener('keydown', ev => { if (ev.key.toLowerCase() === 'p' && (ev.metaKey || ev.ctrlKey)) flip(ev); });
    view.addEventListener('keydown', ev => { if (ev.key.toLowerCase() === 'p' && !ev.altKey) flip(ev); });
  }
  wrap.read = () => text.value;
  wrap.changed = () => text.value !== (value || '');
  return wrap;
}
function seg(options, value, change) {
  const box = el('div', {class: 'seg', role: 'radiogroup'});
  const draw = v => box.replaceChildren(...options.map(([k, label, icon]) => el('button', {type: 'button', role: 'radio', class: `lv-${k}` + (k === v ? ' on' : ''),
    'aria-checked': String(k === v), on: {click: () => { box.value = k; draw(k); change(k); }}}, icon ? ic(icon) : null, label)));
  box.value = value; draw(value);
  return box;
}

// A panel: its fields, its button, what went wrong said under it
function panel(title, fields, submit, label, extra, also) {
  const err = el('div', {class: 'ferr hide', role: 'alert'});
  const go = el('button', {class: 'btn primary sm', type: 'submit', text: label});
  const ask = el('div', {class: 'aask hide', role: 'alert'}, el('span', {text: 'Throw away your changes?'}),
    el('button', {class: 'btn sm', type: 'button', text: 'Keep writing', on: {click: () => stay()}}),
    el('button', {class: 'btn sm bad', type: 'button', text: 'Throw away', on: {click: () => close()}}));
  const close = () => (form.close || closePanel)();
  const stay = () => { ask.classList.add('hide'); form.querySelector('textarea:not(.hide), .mdview:not(.hide), input')?.focus(); };
  const leave = () => !ask.classList.contains('hide') ? stay()
    : form.unsaved && form.unsaved() ? (ask.classList.remove('hide'), ask.querySelector('button').focus()) : close();
  const form = el('form', {class: 'apanel'}, title ? el('div', {class: 'atitle', text: title}) : null, extra || null,
    ...fields.filter(Boolean), err, ask,
    el('div', {class: 'arow'}, go, also || null, el('button', {class: 'btn ghost sm', type: 'button', text: 'Cancel', on: {click: leave}}),
      el('span', {class: 'hint', text: (navigator.platform.includes('Mac') ? '⌘' : 'Ctrl') + '↵'})));
  form.say = (text, ...more) => { err.replaceChildren(el('div', {text}), ...more.filter(Boolean)); err.classList.remove('hide'); };
  form.busy = on => { go.disabled = on; go.textContent = on ? 'Saving…' : label; };
  form.addEventListener('submit', ev => { ev.preventDefault(); submit(form); });
  form.addEventListener('keydown', ev => {
    if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); submit(form); }
    if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); leave(); }
  });
  return form;
}
const labelled = (text, field) => el('label', {class: 'alabel'}, el('span', {text}), field);
// a set of buttons is named, not labelled: a click in a label goes to its first button
const grouped = (text, field) => el('div', {class: 'alabel', role: 'group', 'aria-label': text}, el('span', {text}), field);
async function openPanel(n, key) {
  if (!canAct(n)) return;
  if (!['node', 'review'].includes(shown.kind) || shown.id !== n.id) select(n.id);
  if (key === 'tag') return tagPicker(n, insp.querySelector('.ihead .addtag') || insp.querySelector('.ihead h2'));
  act.id = n.id; act.panel = key;
  const form = await buildPanel(n, key);
  if (act.id !== n.id || act.panel !== key) return;
  if (!form) { closePanel(); return; }
  act.form = form;
  renderInspector();
  insp.scrollTop = 0;  // the panel sits under the head
  if (app.classList.contains('insp-off')) { app.classList.remove('insp-off'); store.set('hive-insp-off', false); }
  sheet(true);
  const first = act.form.querySelector('[data-first]') || act.form.querySelector('textarea, input');
  if (first && !matchMedia('(pointer: coarse)').matches) first.focus({preventScroll: true});
}
async function buildPanel(n, key) {
  const ref = n.id;
  if (key === 'done' || key === 'said') {
    const result = textArea('', key === 'said' ? 'What it said: the part that matters here' : 'What came of it', 3);
    const basedOn = pickList('what it is based on: a few words of each, or its [id]');
    const basedOnRow = labelled('Decided, based on', basedOn);
    basedOnRow.classList.add('hide');
    const how = key === 'done' ? seg([['done', 'Done'], ['decided', 'Decided'], ['dead', 'Ruled out']], 'done', k => {
      basedOnRow.classList.toggle('hide', k !== 'decided');
      result.placeholder = k === 'dead' ? 'Why it went nowhere' : k === 'decided' ? 'What was decided' : 'What came of it';
    }) : null;
    return panel(key === 'said' ? 'Close it with what it said' : 'Close it', [how, result, basedOnRow], f => send(f, 'done', {item: ref, result: result.read(),
      based_on: how && how.value === 'decided' ? basedOn.read() : [], ruled_out: !!how && how.value === 'dead'}), 'Close it');
  }
  if (key === 'update') return updatePanel(n);
  if (key === 'defer') return deferPanel(n);
  if (key === 'replace') return replacePanel(n);
  if (key === 'remind') { const holds = remindField(n); return panel('Remind me', [holds], f => remindIn(n, holds.read(), f), 'Save'); }
  if (key === 'delete') {
    const what = isTopic(n) ? n.path + '/ and everything in it' : '“' + cut(n.title, 60) + '”';
    return panel('Delete ' + what + '?', [el('div', {class: 'hint', text: 'It is one commit: Undo brings it back.'})], async f => {
      f.busy(true);
      const {ok, said} = await post('delete', {item: isTopic(n) ? n.path + '/' : ref, force: !!f.force});
      f.busy(false);
      if (!ok) {
        f.say(said.error || 'It did not work', said.again === 'force' ? el('button', {class: 'btn sm', type: 'button',
          text: isTopic(n) ? 'Delete it all' : 'Delete it and cut the links', on: {click: () => { f.force = true; f.requestSubmit(); }}}) : null);
        return;
      }
      act.id = act.panel = act.form = null;
      if (shown.id === n.id) select(listing ? '' : n.topic ? (topicNodes.find(t => t.path === n.topic) || {id: ''}).id : '');
      try { await fetchGraph([]); } catch (e) { renderInspector(); }
      toast('Deleted ' + what, 'ok', undoOf(said));
    }, 'Delete');
  }
  if (key === 'snapshot') {
    const note = textArea('', 'What happened that day (optional): a run, what was built, what was said', 2);
    return panel('Stop watching it', [el('div', {class: 'hint', text: 'It was true then. Hive stops checking what it is based on, and does not ask about it again.'}), note],
      async f => {
        const body = {item: ref, note: note.read().trim() || 'True then', snapshot: true};
        f.busy(true);
        const done = await post('keep', body);
        f.busy(false);
        if (!done.ok) return failed(f, done, body);
        answered([ref], 'Stopped watching “' + cut(n.title, 60) + '”', done.said);
      }, 'Stop watching');
  }
  if (key === 'move') {
    if (isTopic(n)) {  // a new path renames it; an existing topic takes everything in it
      const to = topicField(n.path + '/');
      return panel('Rename or move it, and everything in it', [labelled('New path', to), el('div', {class: 'hint',
        text: 'A new name renames it; an existing topic takes everything in it. What is based on its notes stays as it was.'})],
        f => send(f, 'move', {item: ref, to: to.read()}), 'Rename or move');
    }
    const to = topicField('');
    return panel('Move it', [labelled('To', to)], f => send(f, 'move', {item: ref, to: to.read()}), 'Move');
  }
  if (key === 'link' || key === 'basedOn') {
    const preset = act.preset && byId.get(act.preset);
    act.preset = null;
    let rel = key === 'basedOn' || (preset && preset.kind !== 'source') ? 'based-on' : 'source';
    const how = key === 'basedOn' ? null : seg([['source', 'Source: where it came from'], ['based-on', 'Based on: what it follows from'], [CONTRADICTS, 'Contradicts: they can’t both be true']], rel, k => { rel = k; });
    const targets = pickList('a few words of a note, its [id], a URL or a file');
    if (preset) targets.add(preset.id, isTopic(preset) ? preset.path + '/' : preset.title, preset);
    return panel(key === 'basedOn' ? 'What it is based on' : 'Link', [how, targets], f => { const to = targets.read();
      send(f, 'link', {item: ref, rel, targets: to}); }, 'Link');
  }
  if (key === 'source') {
    const from = pickList('a note, a URL, a file, or where it came from');
    return panel('Source: where it came from', [from], f => { const to = from.read();
      send(f, 'edit', {item: ref, source: to}); }, 'Add');
  }
  const loaded = await loadItem(n);
  if (!loaded) return null;
  const text = noteEditor(loaded.content, n.id, isTopic(n) ? 'The summary: two or three lines' : 'Its text');
  const title = isTopic(n) ? null : titleField(n);
  const form = panel('', [title, text], f => send(f, 'edit', {item: ref, text: text.changed() ? text.read() : '', title: title ? title.read() : '', version: loaded.version}), 'Save');
  form.unsaved = () => text.changed() || !!(title && title.read());
  return form;
}
async function loadItem(n) {
  try { return await getJSON(BASE + '/api/item?id=' + encodeURIComponent(n.id)); } catch (e) { toast('Could not load it: ' + e.message, 'err'); return null; }
}
// Update: what changed in view, its text to edit; saved, it counts as kept
// To review, but not now: why it waits, and when it comes back; assistants see it as not settled, with why.
// Getting old, nothing changed: when to ask again first, and why only if in doubt
const LATER = [['1d', 'A day'], ['1w', 'A week'], ['1m', 'A month']];
function deferPanel(n) {
  const why = el('input', {class: 'field', type: 'text', maxlength: '300', placeholder: 'For instance: waiting for the movers to answer', 'data-first': ''});
  const old = asksOld(n), holds = old ? remindField(n, n.remind && n.remind !== 'ever' ? n.remind : '1m') : null;
  let until = '1w';
  const chips = LATER.map(([k, text]) => el('button', {class: 'rchip' + (k === until ? ' on' : ''), type: 'button', 'data-k': k, text,
    on: {click: () => { until = k; chips.forEach(c => c.classList.toggle('on', c.dataset.k === k)); }}}));
  const fields = old ? [grouped('Ask again in', holds), labelled('Why it waits (optional)', why),
    el('div', {class: 'hint', text: 'Say why only if it is in doubt: your assistants then see it as not settled until then.'})]
    : [labelled('Why it waits', why), grouped('Back to review in', el('div', {class: 'rchips'}, chips)),
      el('div', {class: 'hint', text: 'It leaves the review until then. Your assistants see it as not settled, with why.'})];
  return panel('Leave it for later', fields, async f => {
    const said = why.value.trim(), when = old ? holds.read() : until;
    if (old && !said) return remindIn(n, when, f);
    if (!said) return f.say('Say why it waits, so whoever sees it next knows.');
    if (when === 'ever') return f.say('Pick when it comes back, or leave why empty: Never does not come back.');
    f.busy(true);
    const done = await post('defer', {item: n.id, why: said, until: when});
    f.busy(false);
    if (!done.ok) return failed(f, done, {item: n.id});
    answered([n.id], 'Left “' + cut(n.title, 60) + '” for later', done.said);
  }, 'Leave for later');
}
async function updatePanel(n) {
  const loaded = await loadItem(n);
  if (!loaded) return null;
  const text = grown(textArea(loaded.content, isTopic(n) ? 'The summary: two or three lines' : 'What is true now', 6));
  const diffs = changeRows(n);
  // what the change leaves to do, when the note is right again but the work is not done: a to-do based on it
  const left = isTopic(n) ? null : el('input', {class: 'field', type: 'text', maxlength: '300', placeholder: 'For instance: rebook the movers for the new date'});
  return panel('Update note', [diffs.length ? el('div', {class: 'diffs'}, diffs) : el('div', {class: 'hint', text: whyOf(n) + '.'}), text,
    left ? labelled('Still to do (optional): a to-do, based on this note', left) : null], async f => {
    f.busy(true);
    // the to-do goes in the same change, so Undo takes back both
    const todo = left ? left.value.trim() : '', edited = text.read().trim() !== loaded.content.trim();
    const body = edited ? {item: n.id, text: text.read(), version: loaded.version, todo} : {item: n.id, note: UPDATED, todo};
    const done = await post(edited ? 'edit' : 'keep', body);  // an edit keeps it too
    f.busy(false);
    if (!done.ok) return failed(f, done, body);
    answered([n.id], (edited ? 'Updated “' : 'Kept “') + cut(n.title, 60) + '”' + (todo ? ', and a to-do' : ''), done.said);
  }, 'Save', null, replaceable(n) ? doIt('Write a new version instead', () => openPanel(n, 'replace')) : null);
}
// When to ask again if it is still true (`--remind`, from today)
function remindField(n, now = n.remind || 'ever') {
  const box = remindChooser(now);
  box.read = () => box.value;
  return box;
}
// A new version of an item, written as `hive add … --replaces` it: its text, where it came from, why, when to
// ask again
async function replacePanel(n) {
  const loaded = await loadItem(n);
  if (!loaded) return null;
  const from = pickList('a note, a URL, or where it came from'), because = pickList('what it is based on: a few words, or its [id]', canBaseOn);
  const linked = rel => depEdges.filter(e => e.s === n.id && e.rel === rel).map(e => [e.t, byId.get(e.t)]).filter(([, x]) => x && x.kind !== 'file');
  linked('source').forEach(([id, x]) => from.add(id, x.title, x));
  const titles = new Set(linked('source').map(([, x]) => x.title));
  (n.sources || []).filter(s => !titles.has(s)).forEach(s => from.add(s, s));
  linked('based-on').forEach(([id, x]) => because.add(id, x.title, x));
  const files = depEdges.filter(e => e.s === n.id && e.rel === 'source' && (byId.get(e.t) || {}).kind === 'file').map(e => byId.get(e.t).title);
  const holds = remindField(n), usedBy = depEdges.filter(e => e.t === n.id).length;
  const text = grown(textArea(loaded.content, 'What is true now', 6));
  const titled = n.title && !loaded.content.startsWith(n.title.replace(/…$/, ''));
  const title = el('input', {class: 'field', type: 'text', value: n.title, placeholder: 'Its title'});
  const after = usedBy ? basedOnIt(usedBy) + ': ' + (usedBy === 1 ? 'it is' : 'they are') + ' then to review against the new one.' : '';
  const fields = [text, titled ? labelled('Title', title) : null, labelled('Source', from), labelled('Based on', because),
    files.length ? el('div', {class: 'hint', text: 'It cites ' + files.join(', ') + ': cite ' + (files.length === 1 ? 'it' : 'them') + ' again from the terminal, hive add … --replaces ' + n.ref + '.'}) : null,
    grouped('Remind me in', holds), after ? el('div', {class: 'hint', text: after}) : null];
  return panel('Write a new version', fields, f => send(f, 'add', {
    text: text.read(), title: titled ? title.value.trim() : '', topic: n.topic ? n.topic + '/' : '',
    tags: [...n.tags, ...(n.pinned ? ['pinned'] : [])], source: from.read(), based_on: because.read(), replaces: [n.id], remind: holds.read()}),
    'Save the new version');
}
// A text box as tall as what it holds, up to most of the screen
function grown(t) {
  const fit = () => { t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight + 2, innerHeight * 0.6) + 'px'; };
  t.addEventListener('input', fit);
  requestAnimationFrame(fit);
  return t;
}
// What went wrong, said in the panel: an item changed since it was opened shows what changed
function failed(form, {status, said}, body) {
  if (status === 409 && said.diff !== undefined) {
    form.say(said.error, said.diff ? diffBlock(said.diff, {title: 'What changed since you opened it'}) : null,
      el('button', {class: 'btn sm', type: 'button', text: 'Edit the version as it is now', on: {click: () => openPanel(byId.get(body.item) || {id: body.item}, 'edit')}}));
  } else form.say(said.error || 'It did not work: HTTP ' + status);
}
// Sent through the verb; what was made can be opened, or undone
async function send(form, key, body) {
  form.busy(true);
  const {ok, status, said} = await post(key, body);
  form.busy(false);
  if (!ok) return failed(form, {status, said}, body);
  act.id = act.panel = act.form = null;
  try { await fetchGraph([said.id]); } catch (e) { renderInspector(); }
  if (shown.kind === 'review') { reviewAt(shown.i); told(said, 'ok', undoOf(said)); return; }
  const made = byId.get(said.id);
  if (made && (key === 'move' || body.replaces)) select(made.id); else renderInspector();
  told(said, 'ok', [made && shown.id !== made.id ? ['Open', () => select(made.id)] : null, undoOf(said)]);
}

// ── adding ───────────────────────────────────────────────────────────────────
// `a`: one line, as `hive add` takes it (a topic ends with /, tags start with @, @todo makes a
// to-do, a URL saves a link). The hive reads it the same way the command does and says what it will be.
// What a save makes, as its button says, by the rule hive add and hive_add follow: a web address alone, or with
// @todo, is a page to read; with words, a finding from it, unless Read later is picked (it adds @todo)
const SAVE_AS = {note: 'Save note', finding: 'Save finding', decision: 'Save decision', 'to-do': 'Save to-do', read: 'Save to read'};
const intentOf = (p, kind, read) => !p || !p.kind ? 'note' : p.url && (p.todo || !p.text || read) ? 'read' : p.todo ? 'to-do' : SAVE_AS[kind] ? kind : 'note';
const withRead = (line, read) => read && !/(^|\s)@todo(\s|$)/.test(line) ? line + ' @todo' : line;
function linkChoice(name, read, pick) {
  const opt = (value, label, hint) => el('label', {class: 'lchoice'},
    el('input', {type: 'radio', name, checked: read === value, on: {change: () => pick(value)}}),
    el('span', {}, el('b', {text: label}), el('span', {class: 'muted', text: hint})));
  return el('div', {class: 'lchoices', role: 'radiogroup', 'aria-label': 'What to do with this page'},
    opt(false, 'Save a finding', 'Something learned from this page'), opt(true, 'Read later', 'Keep this page to read'));
}
// What was saved, where: Saved to Inbox., Added to To read., Decision saved to moving-house/.
function savedSaid(n) {
  if (!n) return 'Saved.';
  const where = !n.topic || n.topic === 'inbox' ? 'Inbox' : n.topic + '/';
  if (n.unread) return 'Added to To read · ' + where + '.';
  const what = n.open ? 'To-do' : n.kind === 'decision' ? 'Decision' : n.kind === 'finding' ? 'Finding' : 'Note';
  return (what === 'Note' ? 'Saved' : what + ' saved') + ' to ' + where + '.';
}
const cmd = {box: $('cmdk'), input: $('cmdq'), prev: $('cmdprev'), msg: $('cmdmsg'), ask: el('div', {class: 'cmdask'}), seq: 0, timer: 0, back: null,
  go: $('cmdgo'), read: false, sending: false, into: null};
cmd.msg.before(cmd.ask);
// and two plain questions below the line: Source is its --source, Based on its --reason
const canBaseOn = n => !isTopic(n) && !n.open && !n.unread && !n.ruled_out;
function askAdd() {
  cmd.details = textArea('', 'the rest of the note, in full (optional)', 3);
  cmd.details.setAttribute('aria-label', 'Details');
  cmd.source = el('input', {class: 'field', type: 'text', placeholder: 'where you learnt it: a page, a person (optional)',
    autocomplete: 'off', spellcheck: 'false', 'aria-label': 'Source'});
  cmd.basedOn = pickList('what it is based on (optional)', canBaseOn);
  cmd.ask.replaceChildren(el('label', {text: 'Details'}), el('div', {class: 'cmddetails'}, cmd.details, el('div', {class: 'hint', text: '⌘Enter saves it'})),
    el('label', {text: 'Source'}), cmd.source, el('label', {text: 'Based on'}), cmd.basedOn);
}
// what they answer changes what it is: a source makes a finding, a reason a decision, as the words do
const askedKind = p => p.todo || !p.kind ? p.kind : cmd.basedOn.read().length ? 'decision' : cmd.source.value.trim() ? 'finding' : p.kind;
for (const on of ['input', 'click', 'keyup']) cmd.ask.addEventListener(on, () => { if (cmd.last) drawPreview(cmd.last); });
cmd.ask.addEventListener('keydown', ev => {
  if (ev.defaultPrevented) return;
  if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeAdd(); }
  else if (ev.key === 'Enter' && !ev.isComposing && (ev.metaKey || ev.ctrlKey || ev.target !== cmd.details)) { ev.preventDefault(); sendAdd(); }
});
function hereNow() {
  const n = shown.kind === 'node' ? nodeOf(shown.id) : null;
  return !n || n.external || n.kind === 'home' ? '' : isTopic(n) ? n.path : n.topic || '';
}
// The draft stays until it is saved: closing and opening again finds it as it was, unless `text` is given
function openAdd(text = '', into = null) {
  if (DATA.readonly) return;
  cmd.back = document.activeElement;
  cmd.box.classList.remove('hide');
  cmd.into = into; cmd.practice = false;
  if (text || !cmd.details) { cmd.input.value = text; cmd.read = false; askAdd(); }
  cmd.msg.replaceChildren(); cmd.last = null;
  cmd.input.focus();
  previewAdd();
}
function closeAdd() {
  cmd.box.classList.add('hide'); cmd.seq++;
  if (cmd.back && cmd.back.focus && document.contains(cmd.back)) cmd.back.focus();
}
const ADD_HINT = [['topic/', 'where it goes'], ['@tag', 'a tag'], ['@todo', 'a to-do'], ['https://…', 'a page to read']];
function previewAdd() {
  clearTimeout(cmd.timer);
  const line = cmd.input.value.trim(), seq = ++cmd.seq;
  cmd.error = '';
  if (!line) {
    const here = cmd.into ?? hereNow();
    cmd.go.textContent = SAVE_AS.note;
    cmd.prev.replaceChildren(el('div', {class: 'cmdhint'}, ...ADD_HINT.map(([w, d]) => el('span', {}, el('code', {text: w}), ' ' + d))),
      el('div', {class: 'muted', text: here ? 'Goes in ' + here + '/ unless you name a topic.' : 'Goes in the inbox unless you name a topic.'}));
    return;
  }
  cmd.timer = setTimeout(async () => {
    let p;
    try { p = await getJSON(BASE + '/api/preview?q=' + encodeURIComponent(line) + '&in=' + encodeURIComponent(cmd.into ?? hereNow())); }
    catch (e) { p = {error: e.message}; }
    if (seq === cmd.seq) drawPreview(p);
  }, 110);
}
// "kyto/ would be a new topic, close to trip/kyoto/: did you mean trip/kyoto/?": the topic meant is a button
function errorBox(error) {
  const m = /^(\S+) would be a new topic.*did you mean (.+)\?$/.exec(error) || /^no topic (\S+): did you mean (.+)\?$/.exec(error);
  const fixes = m ? m[2].match(/[\w.-]+(?:\/[\w.-]+)*\//g) || [] : [];
  const use = to => {
    const typed = m[1].replace(/\/$/, '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    cmd.input.value = cmd.input.value.replace(new RegExp('(^|\\s)' + typed + '/?(?=\\s|$)'), '$1' + to);
    cmd.input.focus(); previewAdd();
  };
  return el('div', {class: 'ferr'}, el('span', {text: error}),
    fixes.length ? el('div', {class: 'arow'}, fixes.map(to => el('button', {class: 'btn sm', type: 'button', text: 'Use ' + to, on: {click: () => use(to)}}))) : null);
}
function drawPreview(p) {
  cmd.last = p.kind ? p : null;
  cmd.error = p.error || '';
  if (p.error) { cmd.prev.replaceChildren(errorBox(p.error)); return; }
  if (!p.kind) { cmd.prev.replaceChildren(el('div', {class: 'muted', text: 'Nothing to save yet: write what it says.'})); return; }
  const kind = askedKind(p), intent = intentOf(p, kind, cmd.read), fake = {kind, open: p.todo || intent === 'read', unread: intent === 'read'};
  cmd.go.textContent = SAVE_AS[intent];
  const host = p.url ? p.url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '') : '';
  const line = el('div', {class: 'cmdline'}, markOf(fake), el('b', {text: intent === 'read' ? 'To read' : p.todo ? 'To-do' : KIND_LABEL[kind] || kind}),
    el('span', {class: 'muted', text: 'in'}),
    el('span', {class: 'chip'}, el('span', {class: 'dot', style: 'background:' + colourOf(p.topic)}), p.topic + '/'),
    p.new_topic ? chip('warn', 'New topic') : null,
    !p.typed_topic && p.topic !== 'inbox' ? el('span', {class: 'muted', text: 'where you are'}) : null,
    ...p.tags.map(t => tagChip(t)), p.pinned ? chip('', 'Pinned') : null,
    host ? el('span', {class: 'chip', title: p.url}, ic('external'), host.length > 40 ? host.slice(0, 39) + '…' : host) : null);
  const parts = [line];
  if (p.text) parts.push(el('div', {class: 'cmdtext', text: p.text}));
  if (p.url && p.text && !p.todo) parts.push(linkChoice('cmdlink', cmd.read, read => { cmd.read = read; drawPreview(p); }));
  if (p.same) parts.push(el('div', {class: 'cmdsame'}, ic('alert'),
    el('span', {text: 'Looks like ' + (p.same.ref ? '[' + p.same.ref + '] ' : '') + '“' + p.same.title + '”' + (p.same.done ? ', already done' : '')}),
    byId.has(p.same.id) ? el('button', {class: 'btn ghost sm', type: 'button', text: 'Open note', on: {click: () => { closeAdd(); select(p.same.id); }}}) : null));
  cmd.prev.replaceChildren(...parts);
}
// One save at a time: the button waits for the answer; a failure keeps every field as it was
async function sendAdd(anyway = false) {
  const line = cmd.input.value.trim();
  if (!line || cmd.sending) return;
  if (cmd.error && !anyway) { cmd.prev.querySelector('.ferr button, .ferr')?.focus?.(); return; }  // said above already
  const url = cmd.last && cmd.last.url && cmd.last.text && !cmd.last.todo;
  cmd.sending = true; cmd.go.disabled = true;
  cmd.msg.replaceChildren(el('div', {class: 'muted', text: 'Saving…'}));
  const {ok, status, said} = await post('add', {line: withRead(line, url && cmd.read), default: cmd.into ?? hereNow(), new: anyway,
    details: cmd.details.value.trim(), source: cmd.source.value.trim(), based_on: cmd.basedOn.read()});
  cmd.sending = false; cmd.go.disabled = false;
  if (!ok) {
    const again = status === 409 && said.again === 'new';
    const above = again && cmd.prev.querySelector('.cmdsame');
    if (!again && said.error && said.error === cmd.error) { cmd.msg.replaceChildren(); return; }
    if (!again && (!status || status >= 500)) {
      cmd.msg.replaceChildren(el('div', {class: 'ferr', role: 'alert'}, el('b', {text: "Couldn't save. Your draft is still here."}),
        el('div', {text: said.error || 'HTTP ' + status}), status ? null : el('div', {class: 'muted', text: 'If the hive was reached, it may be saved already: it tells you so if you save again.'})));
      return;
    }
    cmd.msg.replaceChildren(!again && said.error ? errorBox(said.error) : el('div', {class: 'ferr'}, el('span', {text: above ? 'Not saved yet: is it another one?' : said.error || 'It did not work: HTTP ' + status}),
      again ? el('div', {class: 'arow'},
        el('button', {class: 'btn sm primary', type: 'button', text: 'Save anyway', on: {click: () => sendAdd(true)}}),
        said.id && byId.has(said.id) && !above ? el('button', {class: 'btn sm', type: 'button', text: 'Open note', on: {click: () => { closeAdd(); select(said.id); }}}) : null) : null));
    return;
  }
  const here = hereNow(), wasTopic = shown.kind === 'node' && isTopic(nodeOf(shown.id) || {});
  cmd.input.value = ''; cmd.details = null; cmd.into = null; cmd.read = false;
  closeAdd();
  try { await fetchGraph([said.id]); } catch (e) { /* the live feed brings it */ }
  // the view goes to the topic it went in, or stays there: the note is one click away
  const made = byId.get(said.id), into = made && topicNodes.find(t => t.path === made.topic);
  if (cmd.practice) { cmd.practice = false; goHome(); if (made) inspect({kind: 'node', id: made.id}); }  // Try it yourself: Home stays in view
  else if (into && !(wasTopic && here === into.path)) select(into.id); else renderInspector();
  toast(savedSaid(made), 'ok', [made ? ['Open note', () => select(made.id)] : null, undoOf(said)]);
  hinted(said);
}

// ── the first visit ──────────────────────────────────────────────────────────
// An empty hive opens on one box: write something worth keeping, in the inbox unless a topic is picked. It
// saves as Add does, by the same rule, with the same button words; the first note saved ends it.
const MCP_LINE = 'claude mcp add --scope user hive -- hive mcp';
const EXAMPLE = 'https://github.com/CyrilPeponnet/hive/blob/main/docs/learn/3-based-on.md';
const slug = text => text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
// Empty means nothing worth keeping yet: a topic folder with nothing written in it, or a page of another hive, does not count
const hasContent = () => DATA.nodes.some(n => !n.external && (!isTopic(n) || (n.summary || '').trim()));
const first = {text: '', topic: '', fresh: '', read: false, p: null, seq: 0, timer: 0, sending: false};
function renderWelcome() {
  const on = !DATA.readonly && !hasContent();
  $('app').classList.toggle('first', on);
  $('welcome').classList.toggle('hide', !on);
  if (on && !$('welcome').contains(document.activeElement)) drawWelcome();
}
// To the clipboard; where the page may not, `shown` selected to copy by hand
async function copied(text, shown) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) {
    const range = document.createRange(); range.selectNodeContents(shown);
    getSelection().removeAllRanges(); getSelection().addRange(range); return false;
  }
}
function copyButton(text, label = 'Copy') {
  const b = el('button', {class: 'btn sm', type: 'button', title: 'Copy it'}, ic('copy'), el('span', {text: label}));
  b.addEventListener('click', async () => {
    if (!await copied(text, b.previousElementSibling)) return;
    b.lastChild.textContent = 'Copied'; setTimeout(() => { b.lastChild.textContent = label; }, 1600);
  });
  return b;
}
function drawWelcome() {
  const msg = el('div', {class: 'wmsg', role: 'status'}), said = el('div', {class: 'wsaid'});
  const input = el('input', {class: 'field', id: 'wtext', value: first.text, placeholder: 'An idea, a useful link, or the next thing to do…',
    autocomplete: 'off', spellcheck: 'false'});
  const go = el('button', {class: 'btn primary', type: 'submit', text: SAVE_AS.note});
  const fresh = el('input', {class: 'field', value: first.fresh, placeholder: 'Name of the topic, such as Moving house', 'aria-label': 'Name of the new topic',
    autocomplete: 'off', on: {input: () => { first.fresh = fresh.value; }}});
  const NEW = '+new';  // no topic's path has a +
  const where = el('select', {class: 'field wwhere', 'aria-label': 'Topic', on: {change: () => { first.topic = where.value; fresh.classList.toggle('hide', where.value !== NEW); if (where.value === NEW) fresh.focus(); look(); }}},
    el('option', {value: '', text: 'Inbox'}), topicNodes.filter(t => t.path !== 'inbox').map(t => el('option', {value: t.path, text: t.name})),
    el('option', {value: NEW, text: 'New topic'}));
  where.value = first.topic;
  fresh.classList.toggle('hide', first.topic !== NEW);
  // what it would be, as the server reads it: the button says so, a page with words asks finding or read later
  const show = () => {
    const p = first.p, intent = intentOf(p, p && p.kind, first.read);
    go.textContent = SAVE_AS[intent];
    said.replaceChildren(p && p.url && p.text && !p.todo ? linkChoice('wlink', first.read, read => { first.read = read; show(); }) : '');
  };
  const look = () => {
    clearTimeout(first.timer);
    const seq = ++first.seq, line = input.value.trim();
    if (!line) { first.p = null; show(); return; }
    first.timer = setTimeout(async () => {
      let p = null;
      try { p = await getJSON(BASE + '/api/preview?q=' + encodeURIComponent(line) + '&in=' + encodeURIComponent(first.topic === NEW ? '' : first.topic)); } catch (e) { /* the button says Save note */ }
      if (seq === first.seq) { first.p = p && !p.error ? p : null; show(); }
    }, 110);
  };
  input.addEventListener('input', () => { first.text = input.value; msg.replaceChildren(); look(); });
  const save = async ev => {
    ev.preventDefault();
    const line = input.value.trim();
    if (!line || first.sending) { input.focus(); return; }
    if (first.topic === NEW && !slug(fresh.value)) { fresh.focus(); return; }
    first.sending = true; go.disabled = true; go.textContent = 'Saving…';
    const link = first.p && first.p.url && first.p.text && !first.p.todo;
    const {ok, status, said: got} = await post('add', {line: withRead(line, link && first.read),
      ...(first.topic === NEW ? {start: fresh.value.trim()} : {default: first.topic})});
    first.sending = false; go.disabled = false; show();
    if (!ok) {
      msg.replaceChildren(el('div', {class: 'ferr', role: 'alert'}, el('b', {text: "Couldn't save. Your draft is still here."}),
        el('div', {text: got.error || 'HTTP ' + status})));
      return;
    }
    Object.assign(first, {text: '', fresh: '', read: false, p: null});
    try { await fetchGraph([got.id]); } catch (e) { /* the live feed brings it */ }
    const made = byId.get(got.id);
    goHome();  // Home, with the note just saved open beside it
    if (made) inspect({kind: 'node', id: made.id});
    toast(savedSaid(made), 'ok', [undoOf(got)]);
    hinted(got);
  };
  const details = el('button', {class: 'wskip', type: 'button', text: '+ Add details', title: 'Where it came from, what it is based on, more text',
    on: {click: () => openAdd(input.value.trim() + (first.topic === NEW && slug(fresh.value) ? ' ' + slug(fresh.value) + '/' : ''), first.topic === NEW ? null : first.topic)}});
  const promise = (icon, title, line) => el('div', {class: 'wpromise'}, el('span', {class: 'wpi'}, ic(icon)), el('div', {}, el('b', {text: title}), el('span', {text: line})));
  $('welcome').replaceChildren(el('div', {class: 'wbox'},
    el('h1', {text: 'Start with something worth keeping.'}),
    el('p', {class: 'wsub', text: 'A shared memory for you and your AI assistants. Save a note, a link or something to do. Sort it into topics later.'}),
    el('form', {class: 'wform', on: {submit: save}},
      el('label', {class: 'wlabel', for: 'wtext', text: 'What would you like to save?'}),
      el('div', {class: 'wrow'}, input, go), said,
      el('div', {class: 'wopts'}, el('span', {class: 'muted', text: 'Topic'}), where, fresh, el('span', {class: 'spacer'}), details), msg),
    el('div', {class: 'wpromises'},
      promise('book', 'Remember', 'Keep what you and your assistants discover, decide and learn.'),
      promise('people', 'Share', 'Every connected assistant and collaborator can build on previous work.'),
      promise('branch', 'Understand', 'Know not only what was decided, but why and what supports it.'),
      promise('sync', 'Stay informed', 'Know when something you previously relied on has changed.')),
    practiceOpen() ? practiceCard(TRY.title, TRY.intro) : el('button', {class: 'wtry', type: 'button', on: {click: tryExample}}, el('span', {class: 'wpi'}, ic('play')),
      el('span', {}, el('b', {text: 'Try it: one date changes, two plans to review'}), el('span', {text: 'A one-minute example, played here. Nothing is saved.'})),
      el('span', {class: 'wgo', 'aria-hidden': 'true', text: '→'})),
    agentsCard()));
  show(); look();
  setTimeout(() => input.focus(), 0);
}
// The example, played here and kept here: nothing of it is sent, so it never reaches a hive
function tryExample() {
  const st = {changed: false, notes: [
    {id: 'day', title: 'Moving day: Saturday 14 March', sub: 'Source · the sale contract', mark: 'note'},
    {id: 'movers', title: 'Swift Movers booked for 14 March, 8 AM', sub: 'Based on · Moving day', mark: 'decision', state: ''},
    {id: 'permit', title: 'Parking permit for the van on 14 March', sub: 'Based on · Moving day', mark: 'decision', state: ''}]};
  const body = el('div', {class: 'demo'}), box = el('dialog', {class: 'mdlg demodlg', 'aria-label': 'Example: one date changes',
    on: {keydown: ev => ev.stopPropagation(), close: () => { box.remove(); $('wtext')?.focus(); }}}, body);
  const plans = () => st.notes.filter(x => x.mark === 'decision'), waiting = () => plans().filter(x => x.state === '' || x.state === 'left');
  const STATE = {kept: ['good', 'Checked: still applies'], updated: ['good', 'Updated'], left: ['warn', 'Still to review'], '': ['warn', 'Needs review']};
  const card = x => {
    const plan = x.mark === 'decision', open = st.changed && plan && (x.state === '' || x.state === 'left');
    const title = x.editing ? el('input', {class: 'field', value: x.draft, 'aria-label': 'What is true now', on: {input: ev => { x.draft = ev.target.value; }}})
      : el('b', {text: x.title});
    const acts = x.editing ? [el('button', {class: 'btn sm primary', type: 'button', text: 'Save', on: {click: () => { x.title = x.draft.trim() || x.title; x.editing = false; x.state = 'updated'; draw(); }}}),
        el('button', {class: 'btn sm', type: 'button', text: 'Cancel', on: {click: () => { x.editing = false; draw(); }}})]
      : open ? [el('button', {class: 'btn sm', type: 'button', text: 'Update note', on: {click: () => { x.editing = true; x.draft = x.title.replace('14 March', '21 March'); draw(); }}}),
        el('button', {class: 'btn sm ans yes', type: 'button', on: {click: () => { x.state = 'kept'; draw(); }}}, ic('check'), 'Still applies'),
        el('button', {class: 'btn sm ghost', type: 'button', text: 'Leave for now', on: {click: () => { x.state = 'left'; draw(); }}})] : [];
    const chipOf = plan && st.changed ? chip(...STATE[x.state]) : x.id === 'day' && st.changed ? chip('', 'Changed') : null;
    return el('div', {class: 'dcardx' + (open ? ' open' : '')}, el('div', {class: 'dtop'}, markOf({kind: x.mark === 'decision' ? 'decision' : 'note', id: x.id, tags: []}), title, chipOf),
      el('div', {class: 'dsub', text: x.sub}),
      x.id === 'day' && st.changed ? el('div', {class: 'wasnow'}, el('s', {text: '14 March'}), ' → ', el('b', {text: '21 March'})) : null,
      plan && st.changed && open ? el('div', {class: 'dwhy', text: 'Based on Moving day, which changed. Does this still apply?'}) : null,
      acts.length ? el('div', {class: 'actbar'}, acts) : null);
  };
  const draw = () => {
    const left = waiting().length, done = st.changed && !plans().some(x => x.state === '' || x.editing) && plans().every(x => x.state !== 'left');
    const say = !st.changed ? 'You saved the moving date, with where it came from, and two plans based on it.'
      : done ? 'Nothing waiting for review.' : plans().every(x => x.state === '') ? 'The date moved. Hive shows the two plans based on it: does each still apply?'
      : plural(left, 'plan') + ' still waiting for review.';
    body.replaceChildren(...[
      el('div', {class: 'dhead'}, el('h2', {text: 'One date changes'}), el('span', {class: 'chip kind', text: 'Example: nothing is saved'}),
        el('button', {class: 'btn ghost icon', type: 'button', 'aria-label': 'Close the example', on: {click: () => box.close()}}, ic('x'))),
      el('p', {class: 'dsay', role: 'status', text: say}),
      el('div', {class: 'dcards'}, st.notes.map(card)),
      !st.changed ? el('div', {class: 'actbar'}, el('button', {class: 'btn primary', type: 'button', text: 'Move the date to 21 March',
        on: {click: () => { st.changed = true; st.notes[0].title = 'Moving day: Saturday 21 March'; draw(); }}})) : null,
      st.changed && !done && plans().some(x => x.state === 'left') ? el('p', {class: 'hint', text: 'Left for now stays waiting, and in the count: nothing was marked.'}) : null,
      done ? el('div', {class: 'dend'}, el('p', {text: 'That is the whole idea. Say what a plan is based on, and Hive tells you when to look at it again.'}),
        el('div', {class: 'actbar'}, el('button', {class: 'btn primary', type: 'button', text: 'Start my hive', on: {click: () => box.close()}}),
          el('a', {class: 'btn', href: EXAMPLE, target: '_blank', rel: 'noopener noreferrer', text: 'Read the lesson'}))) : null].filter(Boolean));
    body.querySelector('.dcardx input')?.focus();
  };
  draw();
  document.body.append(box);
  box.showModal();
}
// Two ways in: `hive mcp` on the machine that has the hive (--hive NAME for any but the one the server started
// with), and with --public its address, which the assistant signs in to with a passkey; from outside, that one first
function agentsCard(title = 'Pick this up with an assistant') {
  const name = BASE ? decodeURIComponent(BASE.slice(3)) : '';
  const local = name ? `claude mcp add --scope user ${name} -- hive --hive ${name} mcp` : MCP_LINE;
  const cmd = text => el('div', {class: 'wcmd'}, el('code', {class: 'mono', text}), copyButton(text));
  const said = text => el('div', {class: 'muted', text});
  // one way to connect: its icon, in its own colour, what to do, and what to copy
  const way = (kind, icon, text, copy, more) => el('div', {class: 'wway ' + kind}, el('span', {class: 'wwi'}, ic(icon)),
    el('div', {class: 'wwb'}, said(text), cmd(copy), more ? said(more) : null));
  const here = [way('local', 'term', 'On the machine that has the hive, in Claude Code:', local)];
  let ways = [way('local', 'term', 'In Claude Code, run:', local, 'Any assistant that speaks MCP works with hive mcp.')];
  if (DATA.outside) {
    const url = `${DATA.outside}/mcp`, code = `claude mcp add --transport http --scope user hive ${url}`;
    const anywhere = [way('remote', 'globe', 'From anywhere, signed in with your passkey (type /mcp in Claude Code to sign in):', code),
      way('web', 'plug', 'In claude.ai, ChatGPT or any assistant that speaks MCP, add a connector with this address:', url)];
    ways = DATA.demo ? [way('web', 'plug', 'In ChatGPT or claude.ai, add a custom connector with this address, then choose Allow in this browser:', url),
        way('remote', 'term', 'In Claude Code, run this, then type /mcp to allow it:', code)]
      : DATA.public ? [...anywhere, ...here] : [...here, ...anywhere];
  }
  return el('div', {class: 'wagent'},
    el('div', {class: 'whead'}, el('span', {class: 'wpi wbot'}, ic('bot')), el('div', {},
      el('div', {class: 'wlabel', text: title}),
      said(DATA.outside ? 'One address reaches every hive and toolbox you may use, as you allow it.' : 'A connected assistant reads and writes this same hive.'))),
    ...ways);
}

// ── a demo (hive serve --demo) ────────────────────────────────────────────────
// Said all along: it is theirs alone and does not last. While the page is in view it asks now and then whether the
// demo is still there, which also keeps a host that sleeps awake; the live stream alone sends nothing to it.
const DEMO_ASKS = 5 * 60 * 1000;
function demoBar(gone = false) {
  const bar = $('notice'), button = (text, click, cls = 'btn sm') => el('button', {class: cls, type: 'button', text, on: {click}});
  bar.replaceChildren(ic('alert'), ...(gone
    ? [el('span', {text: 'This demo was erased. Remove the old Hive connector from your assistant.'}), button('Start a new one', () => { location.href = ROOT + '/'; })]
    : [el('span', {text: 'Demo: only you see it, and it can be erased at any time.'}), button('Connect an assistant', demoConnect), button('Erase it', demoErase, 'btn ghost sm')]));
  bar.classList.remove('hide');
  document.documentElement.style.setProperty('--notice-h', bar.offsetHeight + 'px');
}
async function demoAlive() {
  const res = await fetch('/demo/alive', {credentials: 'same-origin', cache: 'no-store'}).catch(() => null);
  if (res && res.status === 401) demoBar(true);
}
const demoConnect = assistantsPanel;
const demoErase = () => dialog('Erase this demo?', [el('p', {class: 'dsub', text: 'Your hives go, and your assistants are disconnected. This cannot be undone.'})], 'Erase', async say => {
  const {ok, said} = await postTo('/demo/erase', {});
  if (ok) location.href = ROOT + '/'; else say(said.error);
  return ok;
}, true);
function demoHive() {
  const [label, name] = dfield('Name of the new hive', {maxlength: '40'});
  return dialog('New hive', [label], 'Create', async say => {
    const {ok, said} = await postTo('/demo/hive', {name: name.value.trim()});
    if (ok) location.href = hiveHref(said.done); else say(said.error);
    return ok;
  });
}
if (DATA.demo) {
  demoBar();
  setInterval(() => { if (!document.hidden) demoAlive(); }, DEMO_ASKS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) demoAlive(); });
}

// A demo's example opens on what Hive is for: one change, what rests on it to review, then an assistant on the same hive
const GUIDE = {
  move: {title: 'See how Hive catches an outdated plan', go: 'Review the two plans', done: 'Both plans reviewed', other: 'Or try the coding example',
    says: 'The moving day just moved from 14 to 21 March. The movers and the parking permit were planned for the old date, so Hive asks you to review both: update what needs it, keep what still applies.',
    ask: '“What changed in my move, and what’s left to do?”',
    how: 'Before that, an assistant compared three movers: it saved Swift Movers’ quote with its source, and ruled out Budget Vans, saying why.'},
  api: {title: 'See how Hive catches an outdated decision', go: 'Review the two decisions', done: 'Both decisions reviewed', other: 'Or try the house move',
    says: 'After an incident, access tokens last 15 minutes instead of 60. The web app’s renewal timer and the mobile app’s token storage were decided for 60, so Hive asks you to review both: update what needs it, keep what still applies.',
    ask: '“What changed in sign-in, and what’s left to do?”',
    how: 'Before that, an assistant looked into how long tokens should last: it saved what the security guidance says, with its source, and ruled out day-long tokens, saying why.'},
};
const guideOff = () => 'hive-guide-off-' + DATA.demo.example;
const guided = () => !!(DATA.demo && GUIDE[DATA.demo.example] && !store.get(guideOff(), false));
function demoGuide(w) {
  if (!guided()) return null;
  const say = GUIDE[DATA.demo.example], done = !w.review.length || !!practiceSaid().started;
  if (done && practiceOpen()) return practiceCard('Now try it yourself', 'You’ve seen how Hive catches an outdated decision. Create one yourself in three steps.');
  const other = Object.keys(DATA.demo.examples || {}).find(e => e !== DATA.demo.example && GUIDE[e]);
  const button = (text, click, cls) => el('button', {class: cls, type: 'button', text, on: {click}});
  const asked = !store.get(tourOff(), false) && !store.get(toured(), false);  // one tour starts by itself per demo, not one per example
  if (!done && asked) setTimeout(tourStart, 300);
  const before = 'hive-read-before-' + DATA.hive;  // what a new assistant read before the review, for the end: before and after
  if (!done && !store.get(before, '')) getJSON(BASE + '/api/context').then(got => store.set(before, got.text), () => null);
  const ruled = [...byId.values()].find(n => n.ruled_out);  // how the knowledge got there: an assistant's lead, ruled out
  const knows = () => dialogOf('What your assistant reads first', firstRead(store.get(before, '') || readBefore));
  return el('section', {class: 'guide' + (done ? ' done' : ''), 'aria-labelledby': 'guideh'},
    el('div', {class: 'gtext'},
      el('h2', {id: 'guideh'}, el('span', {class: 'gmark', 'aria-hidden': 'true'}, ic(done ? 'check' : 'alert')), done ? say.done : say.title),
      el('p', {text: done ? 'That is Hive: something changes, it shows what rests on it, and you settle each one. A new assistant now starts '
        + 'from what you checked, not from the old plan. See what it reads, or connect one and ask ' + say.ask : say.says}),
      !done && ruled ? el('p', {class: 'ghow'}, ic('bot'), el('span', {text: say.how + ' '}),
        el('button', {class: 'linkish', type: 'button', text: 'See what it ruled out', on: {click: () => select(ruled.id)}})) : null,
      el('div', {class: 'grow'},
        ...(done ? [button('See what your assistant now knows', knows, 'btn primary'), button('Connect an assistant', demoConnect, 'btn'),
          el('a', {class: 'btn', href: 'https://gethive.peponnet.fr/#install', target: '_blank', rel: 'noopener', text: 'Install Hive'})]
          : [button(say.go, reviewEach, 'btn primary')]),
        !done && !tour.on && !asked ? button('Show me around', () => { store.set(tourOff(), false); tourStart(); }, 'btn') : null,
        other ? button(say.other, () => { location.href = hiveHref(DATA.demo.examples[other]); }, 'btn') : null,
        button(done ? 'Close' : 'Explore on your own', () => { store.set(guideOff(), true); drawDash(); }, 'btn ghost'))));
}

// The tour of an example: the page itself, one element at a time, moving on as the person acts (driver.js, loaded here
// only). What is shown follows where they are: Home, a note to review, its update, then all reviewed.
const TOUR = {
  move: {change: 'The moving day went from 14 to 21 March. The movers and the parking permit were planned for the 14th, so Hive puts them here, first.',
    notes: [[/permit/i, 'It still applies', 'The permit is for the van on moving day, whichever day that is.', 'Click <b>Still applies</b>.'],
      [/movers/i, 'It no longer holds', 'The movers are booked for Saturday 14 March.', 'Click <b>Update note</b>.',
        'Change 14 to 21, then <b>Save</b>. The old version stays in the history.']]},
  api: {change: 'Access tokens went from 60 to 15 minutes. The web app’s renewal timer and the mobile app’s token storage were decided for 60, so Hive puts them here, first.',
    notes: [[/mobile|keychain/i, 'It still applies', 'The mobile app keeps the refresh token, never the access token: how long an access token lasts makes no difference.', 'Click <b>Still applies</b>.'],
      [/web app|renews/i, 'It no longer holds', 'The web app renews every 50 minutes: with 15-minute tokens, users would be signed out.', 'Click <b>Update note</b>.',
        'Say what it does now, for instance that it renews every 10 minutes, then <b>Save</b>.']]},
};
const tour = {on: false, at: '', run: null, welcomed: false, diff: false, timer: 0};
const tourOff = () => 'hive-tour-off-' + DATA.demo.example;
const toured = () => 'hive-toured-' + Object.values(DATA.demo.examples || {}).sort().join(',');  // this demo's examples: a new demo tours again
const loaded = src => new Promise((ok, no) => document.head.append(src.endsWith('.css')
  ? el('link', {rel: 'stylesheet', href: src, on: {load: ok, error: no}}) : el('script', {src, on: {load: ok, error: no}})));
let tourLib = null;
async function tourStart() {
  if (tour.on || !guided() || !TOUR[DATA.demo.example]) return;
  tour.on = true; store.set(toured(), true);
  try { await (tourLib ||= Promise.all([loaded(ROOT + '/static/driver.css'), loaded(ROOT + '/static/driver.js')])); } catch (e) { tour.on = false; return; }
  tour.timer = setInterval(tourFollow, 400);
  tourFollow();
}
function tourStop(off) {
  clearInterval(tour.timer); tour.on = false; tour.at = '';
  const run = tour.run; tour.run = null; run?.destroy();
  if (off) { store.set(tourOff(), true); drawDash(); }
}
// Where the person is: on Home, in the review of the change or of one note, updating it, or done
function tourWhere() {
  if (practiceOpen() && (practiceSaid().started || !(DATA.where && DATA.where.review.length))) return 'practice';
  if (shown.kind === 'review') return !shown.key ? 'done' : !shown.id ? 'cause' : (document.querySelector('#inspbody .apanel') ? 'edit:' : 'ask:') + shown.id;
  return DATA.where && DATA.where.review.length ? 'home' : 'done';
}
function tourFollow() {
  const at = tourWhere();
  if (at === tour.at) return;
  tour.at = at;
  if (at === 'done' && shown.kind === 'review') { leaveReview(); tour.at = ''; return; }  // back to Home, where the guide says what is next
  const steps = tourSteps(at);
  const run = tour.run; tour.run = null; run?.destroy();
  if (!steps.length) return;
  tour.run = window.driver.js.driver({steps, popoverClass: 'hive-tour', stagePadding: 6, stageRadius: 10, overlayOpacity: .45,
    overlayClickBehavior: 'none', waitForElement: 4000, smoothScroll: true, nextBtnText: 'Next', prevBtnText: 'Back', doneBtnText: 'Done',
    onDestroyed: (el, step, o) => { if (o.reason !== 'api' && o.reason !== 'replaced' && tour.run && o.driver === tour.run) tourStop(true); }});
  tour.run.drive();
}
const tourAct = (element, title, description, instruction) => ({element, popover: {title, description: description + (instruction ? `<p class="tdo">${instruction}</p>` : ''),
  showButtons: ['close']}});
function tourSteps(at) {
  const say = TOUR[DATA.demo.example], steps = [];
  if (at === 'home') {
    if (!tour.welcomed) {
      tour.welcomed = true;
      steps.push({popover: {title: 'A minute with Hive', description: 'This hive is yours, with an example in it. Something in it just changed: see what Hive does about it.',
        showButtons: ['next', 'close'], nextBtnText: 'Show me'}});
    }
    steps.push({element: '#dattention .drow', popover: {title: 'Something changed', description: say.change, showButtons: ['next', 'close'], side: 'bottom'}});
    steps.push(document.querySelector('.guide .btn.primary')
      ? tourAct('.guide .btn.primary', 'Look at each one', 'Hive doesn’t change your plans: it asks you.', 'Click <b>' + GUIDE[DATA.demo.example].go + '</b>.')
      : tourAct('#dattention .drow', 'Look at each one', 'Hive doesn’t change your plans: it asks you.', 'Click it.'));
  } else if (at === 'cause') {
    steps.push(tourAct('#inspbody .ask .actbar', 'One at a time', 'Each note may need something different.', 'Click <b>Go through them one by one</b>.'));
  } else if (at.startsWith('ask:') || at.startsWith('edit:')) {
    const n = nodeOf(at.split(':')[1]), [, verdict, why, click, update] = say.notes.find(([re]) => n && re.test(n.title)) || [null, 'Your call', 'Does it still hold with the change?', 'Click <b>Still applies</b> or <b>Update note</b>.'];
    if (at.startsWith('edit:')) steps.push({...tourAct('#inspbody .apanel', 'Update it', update || 'Write what holds now, then <b>Save</b>.'), disableActiveInteraction: false});
    else {
      if (!tour.diff) {
        tour.diff = true;
        steps.push({element: '#inspbody .diff', popover: {title: 'What changed', description: 'Before and after, as it was when this was decided, and as it is now.', showButtons: ['next', 'close']}});
      }
      steps.push(tourAct('#inspbody .ask .actbar', verdict, why, click));
    }
  } else if (at === 'done' && document.querySelector('.guide.done')) {
    steps.push({element: '.guide.done', popover: {title: 'Now with your assistant', description: 'ChatGPT, Claude or Codex read this same hive. '
      + 'See what a new one now reads first, or connect one and ask it what changed.', showButtons: ['next'], doneBtnText: 'Done'}});
  }
  return steps;
}

// ── Try it yourself ──────────────────────────────────────────────────────────
// A fact, a decision based on it, the fact changed, and the review that brings: made with the page's own controls, in
// a topic of its own, a hint beside each control. After the demo's review, and on a new hive's first screen; Skip leaves it.
const TRY = {title: 'Try it yourself', intro: 'See how Hive catches an outdated decision: create one yourself in three steps.'};
const PRACTICE = {topic: 'example', fact: 'Our product launches on May 10.', plan: 'Send invitations on May 3.', moved: 'The launch has moved to May 17.'};
const practiceKey = () => 'hive-practice-' + (DATA.hive || DATA.name || '');
const practiceSaid = () => store.get(practiceKey(), {});
const practiceSet = more => store.set(practiceKey(), {...practiceSaid(), ...more});
const practiceOpen = () => DATA.live && !DATA.readonly && !practiceSaid().over;
const basedOnOf = n => depEdges.filter(e => e.s === n.id && e.rel === 'based-on').map(e => e.t);
// Where it stands, read from the hive: the fact and the decision in its topic, and whether the change came to review
function practiceNow() {
  const said = practiceSaid(), mine = said.started ? DATA.nodes.filter(n => n.topic === PRACTICE.topic && !isTopic(n) && !n.external) : [];
  const fact = mine.find(n => !basedOnOf(n).length), plan = fact && mine.find(n => basedOnOf(n).includes(fact.id));
  if (plan && plan.changed && !said.flagged) practiceSet({flagged: true});
  const step = !fact ? 1 : !plan ? 2 : plan.changed || said.flagged ? 4 : 3;
  return {fact, plan, step};
}
function practiceCard(title, intro) {
  const p = practiceNow(), end = p.step === 4;
  const button = (text, click, cls) => el('button', {class: cls, type: 'button', text, on: {click}});
  const steps = [['Save a fact', PRACTICE.fact, '', 'Save fact', practiceFact], ['Make a decision', PRACTICE.plan, 'This depends on the launch date.', 'Link and save', () => practicePlan(p.fact)],
    ['Change the original fact', PRACTICE.moved, '', 'Change launch date', () => practiceMove(p.fact)]];
  if (end && !practiceSaid().pointed) { practiceSet({pointed: true}); setTimeout(() => practicePoint(() => $('dattention'), 'Here it is.', 'The invitation plan was decided for May 10.'), 400); }
  return el('section', {class: 'guide practice' + (end ? ' done' : ''), 'aria-labelledby': 'practiceh'},
    el('div', {class: 'gtext'},
      el('h2', {id: 'practiceh'}, el('span', {class: 'gmark', 'aria-hidden': 'true'}, ic(end ? 'check' : 'branch')), end ? 'You created your first dependency.' : title),
      el('p', {text: end ? 'Whenever the launch date changes, Hive knows to ask whether the invitation plan still makes sense. Your assistant can create these relationships for you too.' : intro}),
      end ? null : el('ol', {class: 'psteps'}, steps.map(([what, says, why, go, run], i) => {
        const at = i + 1 < p.step ? 'pdone' : i + 1 === p.step ? 'pnow' : 'plater';
        return el('li', {class: at}, el('span', {class: 'pn', 'aria-hidden': 'true'}, at === 'pdone' ? ic('check') : String(i + 1)),
          el('div', {class: 'pt'}, el('b', {text: `Step ${i + 1} — ${what}`}), el('span', {class: 'pq', text: says}), why ? el('span', {class: 'muted', text: why}) : null),
          at === 'pnow' ? button(go, run, 'btn primary sm') : null);
      })),
      el('div', {class: 'grow'}, ...(end ? [p.plan && p.plan.changed ? button('Review it', () => practiceReview(p), 'btn primary') : null,
        DATA.demo ? null : button('Remove the example', practiceRemove, 'btn'), button('Close', practiceOver, 'btn ghost')]
        : [button('Skip', practiceOver, 'btn ghost')]))));
}
function practiceOver() { unpoint(); practiceSet({over: true}); drawDash(); if (!$('welcome').classList.contains('hide')) drawWelcome(); }
function practiceFact() {
  practiceSet({started: true});
  openAdd(PRACTICE.fact + ' ' + PRACTICE.topic + '/'); cmd.practice = true;
  practicePoint(() => cmd.box.querySelector('.cmdbox'), 'Save it.', 'Click <b>Save note</b>.');
}
function practicePlan(fact) {
  openAdd(PRACTICE.plan + ' ' + PRACTICE.topic + '/'); cmd.practice = true;
  cmd.basedOn.add(fact.id, fact.title, fact); previewAdd();
  practicePoint(() => cmd.box.querySelector('.cmdbox'), 'It rests on the launch date.', 'If that changes, Hive asks about this. Click <b>Save decision</b>.');
}
async function practiceMove(fact) {
  inspect({kind: 'node', id: fact.id});  // beside Home, which stays in view
  await openPanel(fact, 'edit');
  const text = act.form && act.id === fact.id && act.form.querySelector('.noteeditor textarea');
  if (!text) return;
  text.value = PRACTICE.moved; text.dispatchEvent(new Event('input'));
  const form = act.form;
  practicePoint(() => form, 'Correct the fact.', 'Click <b>Save</b>.');
}
function practiceReview(p) {
  unpoint();
  const e = (DATA.where.review || []).find(e => e.address === p.fact.id || e.affects.includes(p.plan.id));
  if (e) reviewFromHome(e); else select(p.plan.id);
}
async function practiceRemove() {
  unpoint();
  const {ok, said} = await post('delete', {item: PRACTICE.topic + '/', force: true});
  if (!ok) { toast(said.error || 'It could not be removed.', 'err'); return; }
  practiceSet({over: true});
  try { await fetchGraph([]); } catch (e) { /* the live feed brings it */ }
  toast('The example is removed.', 'ok', [undoOf(said)]);
}
// A hint beside one control, the page still usable around it: it follows the control when the page draws it again,
// and goes once the control does
let pointer = null;
async function practicePoint(find, title, text) {
  if (!find()) return;
  try { await (tourLib ||= Promise.all([loaded(ROOT + '/static/driver.css'), loaded(ROOT + '/static/driver.js')])); } catch (e) { return; }
  unpoint();
  const run = window.driver.js.driver({popoverClass: 'hive-tour', stagePadding: 6, stageRadius: 10, overlayOpacity: .25, allowPageInteraction: true, smoothScroll: true, animate: false,
    onDestroyed: (e, step, o) => { if (o.reason !== 'api' && o.reason !== 'replaced' && pointer && pointer.run === run) unpoint(); }});  // closed: not shown again
  const show = element => { pointer.element = element; run.highlight({element, popover: {title, description: text, showButtons: ['close']}}); };
  pointer = {run, timer: setInterval(() => {
    const now = find();
    if (!now || !now.isConnected || now.closest('.hide')) unpoint(); else if (now !== pointer.element) show(now);
  }, 300)};
  show(find());
}
function unpoint() {
  const p = pointer; pointer = null;
  if (p) { clearInterval(p.timer); p.run.destroy(); }
}

// ── home ───────────────────────────────────────────────────────────────────────
// Home is a dashboard of DATA.where, which the server builds as the terminal's `hive` does: what needs
// you, what changed since you were here, each topic as it stands. The graph is one click away.
const MARK_CLASS = {'✓': 'decided', '○': 'open', '!': 'changed', '⏱': 'old', '+': 'new', '✗': 'out', '·': 'quiet'};
const markChip = (mark, text, title) => el('span', {class: 'mk ' + (MARK_CLASS[mark] || ''), title},
  el('b', {text: mark, 'aria-hidden': 'true'}), el('span', {text}));
const goTo = id => () => { if (nodeOf(id) !== undefined) select(id); };
function tile(label, n, hint, on, tone) {
  return el('button', {class: 'tile' + (n && tone ? ' ' + tone : '') + (n ? '' : ' zero'), type: 'button', on: {click: on}},
    el('span', {class: 'tl', text: label}), el('span', {class: 'tn', text: String(n)}), el('span', {class: 'th', text: hint}));
}
// Where things stand: a topic a row: what is next (or what it says), what needs you, when it last moved
function topicRow(t) {
  const counts = [t.open ? plural(t.open, 'thing') + ' to do' : '', t.decisions ? plural(t.decisions, 'decision') : ''].filter(Boolean).join(' · ');
  const flags = [t.review ? plural(t.review, 'note') + ' to review' : '', t.old ? plural(t.old, 'note') + ' getting old' : ''].filter(Boolean);
  const open = goTo(t.id);
  return el('div', {class: 'trow', role: 'button', tabindex: '0', on: {click: open, keydown: ev => { if (ev.key === 'Enter' && ev.target === ev.currentTarget) open(); }}},
    el('span', {class: 'tname'}, el('span', {text: t.name}), el('span', {class: 'tpath mono', text: t.path + '/'})),
    el('span', {class: 'tmain'},
      el('span', {class: 'tsay' + (t.sentence ? '' : ' muted'), text: t.sentence || 'No summary yet.'}),
      t.next ? el('span', {class: 'tnext'}, el('b', {text: 'Next '}), t.next.text) : null,
      counts || flags.length ? el('span', {class: 'tflags'}, counts ? el('span', {class: 'muted', text: counts}) : null,
        flags.map(f => el('button', {class: 'chip warn', type: 'button', text: f, title: 'Review only ' + t.path + '/',
          on: {click: ev => { ev.stopPropagation(); reviewIn(t.path); }}}))) : null),
    el('span', {class: 'tlast', text: t.last || ''}));
}
// Needs your attention: one entry a change, under what rests on it; Review opens it in the inspector, Home stays
const CONCERN = {decision: 'Affects a decision', open: 'Affects open work', merged: 'Two versions kept', check: 'To check', old: 'Getting old'};
const ATTENTION = 5, SINCE = 6;
const unref = text => text.replace(/\s\[[^\]]+\]$/, '');
function topicName(id) {
  const n = nodeOf(id), path = n ? (isTopic(n) ? n.path : n.topic || '') : '';
  const w = DATA.where, t = [...w.topics, ...w.quiet].find(t => t.path === path);
  return t ? t.name : path ? path.split('/').pop() : '';
}
function reviewFromHome(e) {
  const n = nodeOf(e.address);
  scope = '';
  inspect({kind: 'review', key: e.address, id: n ? n.id : null, i: 0, from: 'home'});
  sheet(true);
}
// Each note of each change on its own, from Home: what the demo's guide starts with
function reviewEach() {
  scope = '';
  for (const c of DATA.causes || []) oneByOne.add(c.id);
  const at = steps()[0];
  if (at) { inspect({kind: 'review', key: at.key, id: at.node ? at.node.id : null, i: 0, from: 'home'}); sheet(true); }
}
// Reviewing from Home stays on Home: the list is not opened, and Esc goes back to Home's own page
const leaveReview = () => shown.from === 'home' ? inspect({kind: 'node', id: ''}) : showList('review');
// What changed, in a few words: the part of the line that differs, Was → Now
function wasNow(was, now) {
  if (!was || !now || was === now) return null;
  let i = 0; while (i < was.length && was[i] === now[i]) i++;
  let j = 0; while (j < was.length - i && j < now.length - i && was[was.length - 1 - j] === now[now.length - 1 - j]) j++;
  const start = was.lastIndexOf(' ', i - 1) + 1;
  const part = t => {  // from the word where they differ to the word after where they agree again
    const at = t.indexOf(' ', t.length - j), end = at < 0 ? t.length : t.indexOf(' ', at + 1);
    return t.slice(start, end < 0 ? t.length : end).trim();
  };
  return el('span', {class: 'wasnow'}, el('s', {text: cut(part(was) || was, 40)}), ' → ', el('b', {text: cut(part(now) || now, 40)}));
}
function attentionRow(e) {
  const others = e.affects.filter(a => a !== e.address), [said] = e.why.split(' · ');
  const affects = others.length ? plural(others.length, 'note') + ' to check: ' + others.slice(0, 2).map(a => cut(titleOf(a), 30)).join(', ') + (others.length > 2 ? ` +${others.length - 2} more` : '') : '';
  return el('button', {class: 'drow', type: 'button', on: {click: () => reviewFromHome(e)}},
    el('b', {class: 'mk ' + (e.concern === 'old' ? 'old' : 'changed'), text: e.concern === 'old' ? '⏱' : '!', 'aria-hidden': 'true'}),
    el('span', {class: 'dw'}, el('span', {class: 'dt', text: unref(e.what)}), wasNow(e.was, e.now),
      el('span', {class: 'ds', text: [topicName(e.affects[0] || e.address), affects || said].filter(Boolean).join(' · ')})),
    el('span', {class: 'dgo', text: 'Review'}));
}
function needsYou(w) {
  if (!w.review.length) return el('p', {class: 'calm', text: 'Nothing needs reviewing right now.'});
  const shown = w.review.slice(0, ATTENTION), out = [];
  shown.forEach((e, i) => {
    if (!i || shown[i - 1].concern !== e.concern) out.push(el('div', {class: 'agroup', text: CONCERN[e.concern] || ''}));
    out.push(attentionRow(e));
  });
  if (w.review.length > ATTENTION) out.push(el('button', {class: 'dmore', type: 'button', text: `All ${w.review.length} to review`,
    on: {click: () => reviewIn('')}}));
  return el('div', {class: 'drows'}, out);
}
// Since you were here: what came of the work first, what it touched after; new ones wait until asked for
const home_ = {changes: null};
const changeKey = c => c.when + c.text;
function changeRow(c) {
  const one = c.items.length === 1 ? c.items[0] : '';
  const row = el('li', {class: one && nodeOf(one) !== undefined ? 'go' : '', on: {click: () => { if (one && nodeOf(one) !== undefined) inspect({kind: 'node', id: one}); }}},
    el('b', {class: 'mk ' + (MARK_CLASS[c.mark] || ''), text: c.mark}), el('span', {text: c.text}));
  if (c.items.length < 2) return row;
  return el('li', {class: 'many'}, el('details', {}, el('summary', {}, el('b', {class: 'mk ' + (MARK_CLASS[c.mark] || ''), text: c.mark}), el('span', {text: c.text})),
    el('ul', {class: 'sitems'}, c.items.map(id => el('li', {}, el('button', {type: 'button', class: 'link', text: titleOf(id),
      on: {click: () => inspect({kind: 'node', id})}}))))));
}
function sinceHere(w) {
  const fresh = home_.changes === null;
  const list = fresh ? w.changes : home_.changes;
  if (fresh) home_.changes = w.changes;
  const known = new Set(list.map(changeKey)), waiting = w.changes.filter(c => !known.has(changeKey(c))).length;
  const day = w.since.split(' · ')[1];
  const big = list.filter(c => c.action !== 'kept' && c.action !== 'changed'), small = list.filter(c => !big.includes(c));
  return [
    waiting ? el('button', {class: 'btn sm waiting', type: 'button', text: `${plural(waiting, 'new change')} · Show them`,
      on: {click: () => { home_.changes = null; drawDash(); }}}) : null,
    !list.length ? el('p', {class: 'calm', text: day ? `Nothing new from others since ${day}.` : 'Nothing new from others this week.'}) : null,
    big.length ? el('ol', {class: 'tl'}, big.slice(0, SINCE).map(changeRow)) : null,
    big.length > SINCE || small.length ? el('details', {class: 'dquiet'},
      el('summary', {text: plural(big.slice(SINCE).length + small.length, 'smaller change') + ' · Show'}),
      el('ol', {class: 'tl'}, [...big.slice(SINCE), ...small].map(changeRow))) : null,
    DATA.live ? el('button', {class: 'dmore', type: 'button', text: 'Every change, on the Map', on: {click: () => { feed.open = true; setMode('hive'); }}}) : null];
}
function dashSync() {
  const s = sync.state, last = s && s.last;
  return last && last.state === 'refused' && !s.running
    ? el('div', {class: 'dsync', role: 'status'}, ic('alert'), el('span', {text: 'Not up to date: the last sync failed.'}),
        el('button', {class: 'link', type: 'button', text: 'Why', on: {click: () => toast(syncSaid(last), 'err')}})) : null;
}
// "1 change, affecting 2 notes": said so when each is a change, and some affect more than one note
function reviewHint(w) {
  const n = w.review.length, notes = new Set(w.review.flatMap(e => e.affects.length ? e.affects : [e.address])).size;
  if (!n) return 'nothing waiting';
  return w.review.some(e => e.concern === 'old') || notes <= n ? 'needs your attention' : `${n === 1 ? 'change' : 'changes'}, affecting ${plural(notes, 'note')}`;
}
function drawDash() {
  const w = DATA.where;
  if (!w) return;
  const box = $('dash'), top = box.scrollTop, pending = w.review.length, clean = cleanupRows().length;
  const inbox = topicNodes.find(t => t.path === 'inbox'), day = w.since.split(' · ')[1];
  const card = (title, count, body, id) => el('section', {class: 'dcard', id},
    el('h3', {}, el('span', {text: title}), count ? el('span', {class: 'n', text: String(count)}) : null), body);
  box.replaceChildren(el('div', {class: 'dbox'},
    el('header', {class: 'dhead'},
      el('div', {}, el('h1', {text: 'Home'}), el('div', {class: 'ddate'}, el('span', {text: w.date}),
        pending ? null : el('span', {class: 'calm', text: 'Nothing waiting for review'})))),
    el('div', {id: 'dsync'}, dashSync()),
    demoGuide(w),
    !DATA.demo && practiceOpen() && practiceSaid().started ? practiceCard(TRY.title, TRY.intro) : null,
    el('div', {class: 'tiles'},
      tile('To review', pending, reviewHint(w), () => reviewIn(''), 'alert'),
      tile('To do', w.todo, 'open to-dos', () => showList('open'), 'todo'),
      tile('To read', w.read, 'pages saved to read', () => showList('read'), 'read'),
      tile('Clean up', clean, 'no source, or too big', () => showList('cleanup')),
      w.inbox ? tile('Inbox', w.inbox, 'to sort into topics', inbox ? goTo(inbox.id) : () => {}, 'inbox') : null),
    miniFrame(),
    // what needs you, then what others did, then where to carry on; a card with nothing in it is left out
    pending || w.changes.length || home_.changes?.length ? el('div', {class: 'dpair' + (pending && (w.changes.length || home_.changes?.length) ? '' : ' one')},
      pending ? card('Needs your attention', pending, needsYou(w), 'dattention') : null,
      w.changes.length || home_.changes?.length ? card(day ? 'Since you were here · ' + day : 'This week', w.changes.length, sinceHere(w), 'dsince') : null) : null,
    card('Your topics', w.topics.length, [
      w.topics.length ? el('div', {class: 'trows'}, w.topics.map(topicRow)) : el('p', {class: 'calm', text: 'No open work in any topic.'}),
      w.quiet.length ? el('details', {class: 'dquiet'}, el('summary', {text: plural(w.quiet.length, 'quiet topic') + ': nothing open, nothing changed'}),
        el('div', {class: 'qlist'}, w.quiet.map(t => el('button', {type: 'button', class: 'qtopic', on: {click: goTo(t.id)}},
          el('span', {text: t.name}), el('span', {class: 'muted', text: t.last}))))) : null], 'dtopics'),
    DATA.live ? card('Latest changes', 0, el('div', {class: 'dlatest', id: 'dlatest'}), 'dhistory') : null));
  fillLatest();
  box.scrollTop = top;
  mountMini();
}
// The latest changes of the whole hive, as the Map lists them: a click replays one there
const LATEST = 10;
function fillLatest() {
  const box = $('dlatest');
  if (!box) return;
  const rows = feed.rows.slice(0, LATEST).map(r => el('button', {class: 'frow', type: 'button', title: r.text + '\n' + longWhen(r.at) + '\nClick: the hive as it was then, on the Map',
    on: {click: () => { setMode('hive'); replay(r.change); }}},
    el('span', {class: 'when', text: shortWhen(r.at)}), didChip(r) || el('span'), el('span', {class: 'what', text: r.text}), el('span', {class: 'by', text: r.by || ''})));
  box.replaceChildren(rows.length ? el('div', {class: 'flist'}, ...rows) : el('p', {class: 'calm', text: 'No changes yet.'}),
    rows.length ? el('button', {class: 'dmore', type: 'button', text: 'Every change, on the Map', on: {click: () => { feed.open = true; setMode('hive'); }}}) : null);
}
// Home shows the Map small, live: the Map itself, laid over this frame (the graph is never moved: taken out of the
// page it would stop listening), so it is drawn once and follows the hive. Here it is only looked at: pointing
// shows, a click on a note opens it, anywhere else opens the Map; a wheel over it scrolls the page.
let mapView = null;
const isMini = () => $('hive').classList.contains('mini');
function miniFrame() {
  if (!DATA.nodes.length) return null;
  return el('section', {class: 'dmap'}, el('div', {class: 'dmapframe', id: 'minimap'}),
    el('div', {class: 'dmaphead'}, el('h3', {text: 'Your hive'})));
}
function mountMini() {
  if (!$('minimap')) return;
  const hive = $('hive'), fresh = !isMini();
  if (fresh && cy) mapView = {zoom: cy.zoom(), pan: {...cy.pan()}};
  hive.classList.add('mini'); hive.classList.remove('hide');
  placeMini();
  requestAnimationFrame(() => {
    if (!isMini()) return;
    if (!cy) buildCy();
    cy.userZoomingEnabled(false); cy.userPanningEnabled(false); cy.autoungrabify(true);
    cy.resize(); fitMini();
  });
}
// Small, the Map is read for its topics: their names and the notes as dots, at a size that reads whatever the zoom
function fitMini() {
  cy.fit(cy.elements(), 14);
  const z = cy.zoom(), at = px => px / z;
  state.hiveSel = null; pointed = null; lightHive();
  cy.batch(() => {
    cy.nodes().not('.topic').style({width: Math.max(16, at(5)), height: Math.max(16, at(5))});
    cy.nodes('.topic').style({width: Math.max(26, at(9)), height: Math.max(26, at(9))});
    cy.nodes('.topic').not('.nested').style({'font-size': at(13), 'text-margin-y': -at(5)});
    cy.nodes('.topic.nested').style({'font-size': at(10), 'text-margin-y': -at(4)});
  });
  const head = document.querySelector('.dmaphead');
  frameIn(cy.elements(), 14, head ? head.offsetHeight - 12 : 0);
}
// Fit and centre in what the frame leaves under its title, labels and all
function frameIn(eles, pad, top) {
  const bb = eles.boundingBox(), w = cy.width(), h = cy.height() - top;
  const z = Math.min((w - 2 * pad) / bb.w, (h - 2 * pad) / bb.h, 1);  // a small hive is not blown up
  cy.viewport({zoom: z, pan: {x: (w - bb.w * z) / 2 - bb.x1 * z, y: top + (h - bb.h * z) / 2 - bb.y1 * z}});
}
function placeMini() {
  const frame = $('minimap');
  if (!isMini() || !frame) return;
  const f = frame.getBoundingClientRect(), c = $('canvas').getBoundingClientRect(), d = $('dash').getBoundingClientRect();
  const hidden = [Math.max(0, d.top - f.top), Math.max(0, f.bottom - d.bottom)];  // the part scrolled out of the page
  Object.assign($('hive').style, {left: f.left - c.left + 'px', top: f.top - c.top + 'px', width: f.width + 'px', height: f.height + 'px',
    clipPath: `inset(${hidden[0]}px 0 ${hidden[1]}px 0 round 12px)`});
  if (cy && (cy.width() !== Math.round(f.width) || cy.height() !== Math.round(f.height))) { cy.resize(); fitMini(); }
}
function unmountMini() {
  if (!isMini()) return;
  const hive = $('hive');
  hive.classList.remove('mini'); hive.style.cssText = '';
  if (!cy) return;
  cy.userZoomingEnabled(true); cy.userPanningEnabled(true); cy.autoungrabify(false);
  cy.nodes().removeStyle('width height');
  labelZoom = 0;
  cy.resize();
  if (mapView) cy.viewport(mapView); else cy.fit(cy.elements(), 40);
  fitLabels();
}
$('dash').addEventListener('scroll', () => requestAnimationFrame(placeMini), {passive: true});
addEventListener('resize', () => requestAnimationFrame(placeMini));
$('hive').addEventListener('wheel', ev => { if (isMini()) $('dash').scrollTop += ev.deltaY; }, {passive: true});
// The main pane shows one thing: a list, the dashboard at Home, the map around an item, or everything
function showMain() {
  const list = !!listing, dash = !list && mode === 'brain' && current === '';
  if ((mode === 'hive' && !list) || !dash) unmountMini();
  if (dash && $('dash').classList.contains('hide')) home_.changes = null;  // back at Home: everything new is shown
  const show = (id, on) => $(id).classList.toggle('hide', !on);
  show('listview', list); show('dash', dash);
  show('brainwrap', !list && !dash && mode === 'brain'); show('maptool', !list && !dash && mode === 'brain');
  show('hive', !list && mode === 'hive'); show('hivetool', !list && mode === 'hive');
  if (list) drawList(); else if (dash) drawDash();
  drawFeed();
}
// A topic's own block, under its sentence: the newest decision, to-do, change and what is new, one line each

cmd.input.addEventListener('input', () => { cmd.msg.replaceChildren(); previewAdd(); });
suggest(cmd.input, text => {
  const word = (text.match(/\S*$/) || [''])[0].toLowerCase();
  if (word.startsWith('@')) return [...new Set(['todo', 'pinned', ...tagNames])].filter(t => t.startsWith(word.slice(1)) && t !== word.slice(1)).slice(0, 8).map(t => '@' + t);
  if (word.includes('/') && !word.endsWith('/')) return topicNodes.map(p => p.path + '/').filter(p => p.includes(word.replace(/\/$/, '')) && p !== word).slice(0, 8);
  return [];
}, w => { cmd.input.value = cmd.input.value.replace(/\S*$/, w + ' '); cmd.input.focus(); previewAdd(); },
  w => [el('span', {class: 'ic muted', text: w.startsWith('@') ? '@' : '/'}), el('span', {class: 't', text: w})]);
cmd.input.addEventListener('keydown', ev => {
  if (ev.defaultPrevented) return;
  if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeAdd(); }
  else if (ev.key === 'Enter' && !ev.isComposing) { ev.preventDefault(); sendAdd(); }
});
cmd.box.addEventListener('pointerdown', ev => { if (ev.target === cmd.box) closeAdd(); });
$('addbtn').append(ic('plus'), el('span', {text: 'Add'}), el('span', {class: 'kbd', text: 'A'}));
$('addbtn').addEventListener('click', () => openAdd());
$('addbtn').classList.toggle('hide', !!DATA.readonly);
cmd.go.addEventListener('click', () => sendAdd());

// ── the review queue ─────────────────────────────────────────────────────────
// What is to review, one entry at a time, as the list and the count have it: a change several notes are
// based on is one step (or its notes one by one, when asked), then each with a source changed, then each
// getting old. Y keeps it, U updates it, J/K move, Esc goes back to the list.
const REASON = [['Something it relies on changed', n => n.changed], ['Getting old', n => n.old]];
const oneByOne = new Set();
const run = new Set();  // every step of this review run: one done leaves the list, the count keeps it (2 of 2, not 1 of 1)
let readBefore = '';  // what a new assistant read when this review run started
function steps() {
  return entries(scope).flatMap(e => e.cause && oneByOne.has(e.key)
    ? e.cause.items.filter(id => byId.has(id)).map(id => ({node: byId.get(id), key: id, of: e.cause})) : [e]);
}
function reviewAt(i) {
  const list = steps();
  if (shown.kind !== 'review') {
    run.clear(); readBefore = '';
    if (list.length && DATA.live) getJSON(BASE + '/api/context').then(got => { readBefore = got.text; }, () => null);
  }
  const from = shown.kind === 'review' ? shown.from : undefined;
  if (!listing && from !== 'home') { listing = 'review'; showMain(); }
  if (!list.length) { inspect({kind: 'review', key: null, id: null, i: 0, from}); return; }
  i = Math.max(0, Math.min(i, list.length - 1));
  const at = list[i];
  inspect({kind: 'review', key: at.key, id: at.node ? at.node.id : null, i, from});
  document.querySelector('#listview .on')?.scrollIntoView({block: 'nearest'});
  sheet(true);
}
function reviewTo(id) {
  const cause = (DATA.causes || []).find(c => c.id === id);
  if (cause) oneByOne.add(cause.id);
  const list = steps(), i = list.findIndex(s => s.key === id || s.cause?.items.includes(id) || (cause && s.of === cause));
  if (i >= 0) reviewAt(i); else if (id) select(id);
}
const keyHints = keys => keys.map(([k, d]) => el('span', {}, ...k.split(' ').map(x => el('span', {class: 'kbd', text: x})), ' ' + d));
function reviewPage() {
  const list = steps();
  if (!list.length || shown.key === null) {
    const reviewed = run.size && DATA.live;  // just gone through: what the next assistant starts from now
    return [head(null, 'Review', [chip('good', 'Nothing to review')]), el('div', {class: 'ibody'},
      ...(scope ? reviewedSaid() : [reviewed ? empty('All reviewed', 'Your next assistant starts from what you just checked.') : empty('Nothing waiting for review', UP_TO_DATE)]),
      el('div', {class: 'arow center'}, reviewed ? el('button', {class: 'btn sm', type: 'button', text: 'See what it reads first',
        on: {click: () => dialogOf('What your assistant reads first', firstRead(readBefore))}}) : null,
        el('button', {class: 'btn sm', type: 'button', text: 'Back to the hive', on: {click: goHome}})))];
  }
  let i = list.findIndex(s => s.key === shown.key);
  if (i < 0) { i = Math.min(shown.i || 0, list.length - 1); shown.key = list[i].key; shown.id = list[i].node ? list[i].node.id : null; }
  shown.i = i;
  list.forEach(s => run.add(s.key)); oneByOne.forEach(id => run.delete(id));  // a change gone through one by one: its notes count, not it
  const done = [...run].filter(k => !list.some(s => s.key === k)).length;
  const at = list[i], n = at.node, why = n ? (REASON.find(([, f]) => f(n)) || [''])[0] : 'Something it relies on changed';
  const step = d => el('button', {class: 'btn ghost icon sm', type: 'button', title: d < 0 ? 'Previous (K)' : 'Next (J)', 'aria-label': d < 0 ? 'Previous' : 'Next',
    disabled: d < 0 ? i === 0 : i === list.length - 1, on: {click: () => reviewAt(i + d)}}, ic(d < 0 ? 'up' : 'down'));
  const bar = el('div', {class: 'qbar'},
    el('span', {class: 'qtitle'}, ic('check'), scope ? 'Review · ' + scope + '/' : 'Review'), why ? chip('warn', why) : null, el('span', {class: 'spacer'}),
    el('button', {class: 'btn ghost sm', type: 'button', title: 'Nothing is written: it stays to review',
      on: {click: () => i < list.length - 1 ? reviewAt(i + 1) : leaveReview()}}, 'Leave for now'),
    el('span', {class: 'qpos', text: (done + i + 1) + ' of ' + run.size}), step(-1), step(1),
    el('button', {class: 'btn ghost icon sm', type: 'button', title: 'Stop reviewing (Esc)', 'aria-label': 'Stop reviewing', on: {click: leaveReview}}, ic('x')));
  const hint = el('div', {class: 'qhint'}, keyHints([['Y', n ? 'still applies' : 'all still apply'], ['U', n ? 'update' : 'go through them'],
    ['J K', 'next, previous'], ['Esc', shown.from === 'home' ? 'back to Home' : 'back to the list']]));
  if (!n) return [bar, head(null, causeSaid(at.cause), [chip('warn', 'Needs review')]), el('div', {class: 'ibody'}, causeCard(at.cause, true)), hint];
  return [bar, ...itemPage(n), act.panel ? null : hint];
}
addEventListener('keydown', ev => {
  if (shown.kind !== 'review' || typing() || ev.metaKey || ev.ctrlKey || ev.altKey || act.panel || !cmd.box.classList.contains('hide')) return;
  if (!helpEl.classList.contains('hide') || pop || linking) return;
  const asked = inspBody.querySelector('.ask');
  if (ev.key === 'j' || ev.key === 'ArrowDown') { ev.preventDefault(); reviewAt(shown.i + 1); }
  else if (ev.key === 'k' || ev.key === 'ArrowUp') { ev.preventDefault(); reviewAt(shown.i - 1); }
  else if ((ev.key === 'y' || ev.key === 'u') && asked) { ev.preventDefault(); asked[ev.key === 'y' ? 'keep' : 'update'](); }
  else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); leaveReview(); }
}, true);
// ── gestures ─────────────────────────────────────────────────────────────────
// On the whole hive: an item dropped on another topic's hub or area offers to move it there; a
// shift-drag from one item to another links them; "Link from here" picks the other end on either map.
const hiveBox = $('hive');
const hitBox = sv('svg', {width: 0, height: 0, style: 'position:absolute;visibility:hidden', 'aria-hidden': 'true'});
document.body.append(hitBox);
let grab = null, linking = null, wire = null;
// Each topic's area as a path to test a point against, in the graph's own coordinates
function areaPaths() {
  hitBox.replaceChildren();
  return [...areaOf].map(([topic, svg]) => {
    const d = svg.getAttribute('d') || (svg.querySelector('path') || {getAttribute: () => ''}).getAttribute('d');
    if (!d) return null;
    const path = sv('path', {d}); hitBox.append(path);
    return [topic, path];
  }).filter(Boolean);
}
// The topics whose area holds a point, innermost first
function areasAt(p, paths = areaPaths()) {
  return paths.filter(([, path]) => { try { return path.isPointInFill(new DOMPoint(p.x, p.y)); } catch (e) { return false; } })
    .map(([topic]) => topic).sort((a, b) => b.length - a.length);
}
function grabbed(x) {
  const n = byId.get(x.id());
  grab = n && !isTopic(n) && !n.external && WRITES ? {id: n.id, from: {...x.position()}, areas: areaPaths()} : null;
}
function topicAt(p, n) {
  const hub = cy.nodes('.topic').filter(h => { const q = h.position(); return Math.hypot(q.x - p.x, q.y - p.y) < 26; })[0];
  if (hub) return byId.get(hub.id()).path;
  return areasAt(p, grab.areas).find(at => at !== n.topic && !within(n.topic, at)) || null;
}
// Pointing at a topic's area, off any item: it stands out, with its name; a click opens it
let overArea = null, areaT = 0;
function pointArea(ev) {
  if (grab || wire || Date.now() - areaT < 50) return;
  areaT = Date.now();
  const at = areasAt(ev.position)[0] || null;
  if (at === overArea) { if (at) topicTip(at, ev.originalEvent); return; }
  overArea = at;
  popArea(at);
  if (at) topicTip(at, ev.originalEvent); else hideTip();
}
function topicTip(at, ev) {
  const p = topicNodes.find(x => x.path === at);
  if (!p) return;
  const inside = items().filter(n => within(n.topic, at)), open = inside.filter(n => n.open).length;
  const pending = toReview(at).length;
  tipEl.replaceChildren(...[el('div', {class: 't', text: at + '/'}),
    el('div', {class: 'k', text: [plural(inside.length, 'note'), open ? open + ' to do' : '', pending ? plural(pending, 'note') + ' to review' : ''].filter(Boolean).join(' · ')}),
    p.description && p.description !== p.title ? el('div', {class: 'd', text: cut(p.description, 140)}) : null].filter(Boolean));
  tipEl.style.display = 'block';
  const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  tipEl.style.left = Math.min(innerWidth - w - 8, ev.clientX + 14) + 'px';
  tipEl.style.top = Math.min(innerHeight - h - 8, ev.clientY + 14) + 'px';
}
let dragT = 0;
function dragging(x) {
  if (!grab || grab.id !== x.id() || Date.now() - dragT < 60) return;
  dragT = Date.now();
  hideTip();
  const n = byId.get(grab.id), to = topicAt(x.position(), n);
  cy.nodes('.drop').removeClass('drop');
  if (to && to !== n.topic) cy.nodes('.topic').filter(h => byId.get(h.id()).path === to).addClass('drop');
}
function dropped(x) {
  cy.nodes('.drop').removeClass('drop');
  if (!grab || grab.id !== x.id()) return false;
  const n = byId.get(grab.id), from = grab.from, to = topicAt(x.position(), n);
  grab = null;
  if (!to || to === n.topic) return false;
  const back = () => { x.animate({position: from}, {duration: 250, complete: () => drawAreas()}); };
  popover(x.renderedPosition(), [el('span', {}, 'Move ', el('b', {text: '“' + short(n.title, 40) + '”'}), ' to ', el('b', {text: to + '/'}), '?')],
    'Move', async () => {
      const {ok, status, said} = await post('move', {item: n.id, to: to + '/'});
      if (!ok) { back(); toast(said.error || 'It did not move: HTTP ' + status, 'err'); return; }
      try { await fetchGraph([said.id]); } catch (e) { /* the live feed brings it */ }
      if (byId.has(said.id)) { selectHive(said.id); inspect({kind: 'node', id: said.id}); }
      told(said, 'ok', undoOf(said));
    }, back);
  return true;
}
const short = (t, k) => (t.length > k ? t.slice(0, k - 1) + '…' : t);
let pop = null;
function popover(at, body, label, yes, no) {
  closePopover();
  const done = run => { closePopover(); run && run(); };
  const go = el('button', {class: 'btn primary sm', type: 'button', text: label, on: {click: () => done(yes)}});
  pop = el('div', {class: 'popover', role: 'dialog'}, el('div', {class: 'ptext'}, ...body),
    el('div', {class: 'arow'}, go, el('button', {class: 'btn ghost sm', type: 'button', text: 'Cancel', on: {click: () => done(no)}})));
  pop._no = no;
  hiveBox.append(pop);
  const w = hiveBox.clientWidth, h = hiveBox.clientHeight;
  pop.style.left = Math.max(8, Math.min(at.x + 14, w - pop.offsetWidth - 8)) + 'px';
  pop.style.top = Math.max(8, Math.min(at.y + 14, h - pop.offsetHeight - 8)) + 'px';
  go.focus();
}
function closePopover(cancel = false) { if (!pop) return; const no = pop._no; pop.remove(); pop = null; if (cancel && no) no(); }
// Shift held: items stop moving, a drag draws a link instead
const wireSvg = sv('svg', {class: 'wire hide', 'aria-hidden': 'true'}), wireLine = sv('line', {});
wireSvg.append(wireLine); hiveBox.append(wireSvg);
let shiftHeld = false;
function shiftMode(on) {
  if (!cy) return;
  if (!on && wire) return;
  cy.autoungrabify(on); cy.userPanningEnabled(!on);
  hiveBox.classList.toggle('linking', on || !!linking);
}
addEventListener('keydown', ev => { if (ev.key === 'Shift' && mode === 'hive' && !typing()) { shiftHeld = true; shiftMode(true); } });
addEventListener('keyup', ev => { if (ev.key === 'Shift') { shiftHeld = false; shiftMode(false); } });
addEventListener('blur', () => { shiftHeld = false; wire = null; wireSvg.classList.add('hide'); shiftMode(false); });
function wireFrom(x) {
  const n = byId.get(x.id());
  if (!n || n.external || !PANELS.link.when(n)) return;
  wire = {id: n.id};
  const p = x.renderedPosition();
  for (const [k, v] of [['x1', p.x], ['y1', p.y], ['x2', p.x], ['y2', p.y]]) wireLine.setAttribute(k, v);
  wireSvg.classList.remove('hide');
}
function wireTo(p) { if (wire) { wireLine.setAttribute('x2', p.x); wireLine.setAttribute('y2', p.y); } }
function wireEnd(p) {
  if (!wire) return;
  const from = wire.id; wire = null;
  wireSvg.classList.add('hide');
  shiftMode(shiftHeld);
  const hit = cy.nodes().filter(x => { const b = x.boundingBox(); return p.x >= b.x1 && p.x <= b.x2 && p.y >= b.y1 && p.y <= b.y2; })[0];
  if (hit && hit.id() !== from && byId.has(hit.id())) openLink(from, hit.id());
}
// Link from here: the next item picked, on either map, is the other end
function linkFrom(id) {
  const n = byId.get(id);
  if (!n) return;
  linking = {from: id};
  closePanel();
  banner('Pick what “' + short(n.title, 48) + '” links to', 'Esc to cancel');
  hiveBox.classList.add('linking'); $('brainwrap').classList.add('linking');
}
function stopLinking() {
  linking = null; banner(null);
  hiveBox.classList.remove('linking'); $('brainwrap').classList.remove('linking');
}
function pickLink(id) {
  const from = linking && linking.from;
  stopLinking();
  if (from && id && id !== from && byId.has(id)) openLink(from, id);
}
function openLink(from, to) {
  const n = byId.get(from);
  if (listing) inspect({kind: 'node', id: from}); else if (mode === 'hive') { selectHive(from); inspect({kind: 'node', id: from}); } else go(from);
  act.preset = to;
  openPanel(n, 'link');
}
const bannerEl = el('div', {class: 'banner hide', role: 'status'});
$('canvas').append(bannerEl);
function banner(text, hint) {
  bannerEl.classList.toggle('hide', !text);
  if (text) bannerEl.replaceChildren(...[ic('link'), el('span', {text}), hint ? el('span', {class: 'muted', text: hint}) : null,
    el('button', {class: 'btn ghost sm', type: 'button', text: 'Cancel', on: {click: stopLinking}})].filter(Boolean));
}

// ── keys ─────────────────────────────────────────────────────────────────────
// a add · d close it · e edit · m move · t tags · l link · r review · / go to · Esc back · ? all of them
const KEYS = [['A', 'Add a note, a to-do or a link'], ['⌘K', 'Search notes and topics; / first: another of your hives'], ['/', 'Search, as ⌘K'],
  ['D', 'Done: close it, decided or ruled out'], ['E', 'Edit its text'], ['F', 'Read it full page'], ['P', 'See it as it will look'], ['M', 'Move it'], ['T', 'Tag it'], ['L', 'Link it: pick the other end'],
  ['R', 'Review what changed, one by one'], ['Y', 'Still applies, while reviewing'], ['U', 'Update it, while reviewing'],
  ['J K', 'Next and previous, while reviewing (or ↓ ↑)'],
  ['⌘↵', 'Save what you are writing'], ['Esc', 'One step back: close what is open, then the list, then the note before in Focus'], ['?', 'This list']];
const GESTURES = [['Drag a note onto a topic', 'Move it there (on the Map)'], ['Shift-drag from one note to another', 'Link them (on the Map)'],
  ['Double-click a note', 'Open it in Focus'], ['Double-click the background', 'Fit everything in view']];
const helpEl = el('div', {class: 'cmdk hide', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Keys and gestures',
  on: {pointerdown: ev => { if (ev.target === helpEl) helpEl.classList.add('hide'); }}},
  el('div', {class: 'cmdbox helpbox'}, el('div', {class: 'hhead'}, el('b', {text: 'Keys and gestures'}),
    el('button', {class: 'btn ghost icon sm', type: 'button', 'aria-label': 'Close', on: {click: () => helpEl.classList.add('hide')}}, ic('x'))),
  el('div', {class: 'hcols'},
    el('dl', {}, ...KEYS.flatMap(([k, d]) => [el('dt', {}, ...k.split(' ').map(x => el('span', {class: 'kbd', text: x}))), el('dd', {text: d})])),
    el('dl', {}, ...GESTURES.flatMap(([k, d]) => [el('dt', {class: 'g', text: k}), el('dd', {text: d})])))));
document.body.append(helpEl);
$('keys').addEventListener('click', () => helpEl.classList.remove('hide'));
function shownItem() {
  const id = ['node', 'review'].includes(shown.kind) ? shown.id : null;
  const n = id ? byId.get(id) : null;
  return canAct(n) ? n : null;
}
addEventListener('keydown', ev => {
  if (ev.key === 'Escape') {
    if (!helpEl.classList.contains('hide')) { helpEl.classList.add('hide'); ev.stopImmediatePropagation(); return; }
    if (reading() && !writing()) { closeReader(); ev.stopImmediatePropagation(); return; }
    if (pop) { closePopover(true); ev.stopImmediatePropagation(); return; }
    if (linking) { stopLinking(); ev.stopImmediatePropagation(); return; }
    if (floated && !ev.target.closest('input,textarea,select,form,[contenteditable]')) { closeInspector(); ev.stopImmediatePropagation(); return; }
    return;
  }
  if (typing() || ev.metaKey || ev.ctrlKey || ev.altKey || !cmd.box.classList.contains('hide') || pop || reading()) return;
  const n = shownItem(), k = ev.key;
  const open = key => { if (n && PANELS[key] && PANELS[key].when(n)) { ev.preventDefault(); openPanel(n, key); } };
  if (k === '?') { ev.preventDefault(); helpEl.classList.toggle('hide'); }
  else if (!helpEl.classList.contains('hide')) return;
  else if (k === '/') { ev.preventDefault(); openGoto(); }
  else if (k === 'r') { ev.preventDefault(); if (listing !== 'review') scope = ''; reviewAt(0); }
  else if (k === 'd') open(n && n.unread ? 'said' : 'done');
  else if (k === 'e' && n) { ev.preventDefault(); openPanel(n, 'edit'); }
  else if (k === 'f' && ['node', 'review'].includes(shown.kind) && readable(byId.get(shown.id))) { ev.preventDefault(); readIt(shown.id); }
  else if (k === 'm') open('move');
  else if (k === 't') open('tag');
  else if (k === 'l' && n && PANELS.link.when(n)) { ev.preventDefault(); linkFrom(n.id); }
}, true);

// ── the map ──────────────────────────────────────────────────────────────────
// The item in the middle; its topic above; what it is based on and its sources to the left; what is based
// on it to the right; what a topic holds below. A click moves there, and the cards travel.
function fillCard(c, n, role, rel) {
  c.dataset.role = role;
  c.className = 'bc ' + role + (n.changed ? ' changed' : '') + (n.external ? ' external' : '');
  const tops = topicNodes.filter(p => !p.topic).length;
  const below = n.id === '' ? tops : (kidsOf.get(n.id) || []).length;
  const parts = [el('div', {class: 't'}, markOf(n), el('span', {text: isTopic(n) ? n.path.split('/').pop() + '/' : cut(n.title, 90)}))];
  if (role === 'center') {
    const count = items().length;
    const desc = n.id === '' ? plural(count, 'note') + ' in ' + plural(topicNodes.length, 'topic')
      : isTopic(n) ? (n.summary ? n.summary.split('\n')[0] : holds(n.path))
      : (n.description && n.description !== n.title ? n.description : '');
    if (desc) parts.push(el('div', {class: 'd', text: desc}));
    if (n.result) parts.push(el('div', {class: 'res', text: '→ ' + n.result}));
    const meta = n.id === '' ? []
      : [KIND_LABEL[n.kind], isTopic(n) ? '' : n.topic ? n.topic + '/' : '', dayOf(n.when), n.agent ? 'by ' + n.by : ''].filter(Boolean);
    if (meta.length) parts.push(metaLine(meta));
    const open = inGroup('To do').length, read = LISTS.read.of().length;
    const chips = n.id === '' ? [
      reviewCount() ? chip('warn', reviewCount() + ' to review') : null, open ? chip('', open + ' to do') : null,
      read ? chip('warn', read + ' to read') : null, cleanupRows().length ? chip('warn', cleanupRows().length + ' to clean up') : null,
    ].filter(Boolean) : [...stateChips(n, false), ...n.tags.map(t => tagChip(t))];
    if (chips.length) parts.push(el('div', {class: 'chips'}, chips));
  } else {
    const meta = n.id === '' ? [plural(tops, 'topic')]
      : isTopic(n) ? holds(n.path).split(' · ')
      : [KIND_LABEL[n.kind], n.external ? '' : dayOf(n.when), below ? below + ' in it' : ''].filter(Boolean);
    parts.push(metaLine(meta));
    const chips = [];
    const dep = rel && rel.rel !== 'tree' && ['left', 'right', 'src'].includes(role);
    if (dep) chips.push(role === 'right' && rel.state === 'changed' ? chip('warn', 'Needs review', 'It is based on this, which changed') : depChip(rel));
    const said = dep && rel.state === 'changed' ? ['Changed', 'Needs review'] : [];  // the link says it already
    chips.push(...stateChips(n, true).filter(x => !said.includes(x.textContent)));
    if (chips.filter(Boolean).length) parts.push(el('div', {class: 'chips'}, chips.filter(Boolean)));
  }
  c.replaceChildren(...parts);
  c.setAttribute('aria-label', (role === 'center' ? 'You are on: ' : 'Go to: ') + n.title);
  c._go = role === 'center' ? null : () => go(n.id, c);
  c._id = n.id;
}
// A card's facts, each kept whole on a line: a date never breaks
const metaLine = parts => el('div', {class: 'm mono'}, parts.flatMap((p, i) => [i ? ' · ' : '', el('span', {class: 'nb', text: p})]));
const brain = $('brain'), wireLayer = $('wirelayer');
const live = new Map(), heads = new Map(), wires = new Map(), trail = [];
const KID_CAP = 12;
let current = null, expanded = false, plan = [], mode = 'brain';
function newCard(key) {
  const c = el('div', {class: 'bc', tabindex: '0', role: 'button'});
  c.addEventListener('click', () => { if (linking && c._id !== undefined) pickLink(c._id); else if (c._go) c._go(); });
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
const SIDES = ['left', 'right', 'src', 'anti', 'lto', 'lfrom'], INTO = ['right', 'lfrom'];
function render(origin, animate = true) {
  if (listing) return;
  showMain();
  if (current === '') return;
  const a = around(current), W = brain.clientWidth || 800, S = sizes(W), P = 14, GY = 46, HEAD = 22, GAP = 10;
  const want = [], seen = new Set();
  const add = (n, role, rel) => { if (n && !seen.has(n.id)) { seen.add(n.id); want.push({key: n.id, n, role, rel}); } };
  add(a.n, 'center');
  a.parents.forEach(p => add(p, 'parent'));
  a.basedOn.forEach(x => add(x.node, 'left', x.edge));
  a.sources.forEach(x => add(x.node, 'src', x.edge));
  a.usedBy.forEach(x => add(x.node, 'right', x.edge));
  a.against.forEach(x => add(x.node, 'anti', x.edge));
  a.linksTo.forEach(x => add(x.node, 'lto', x.edge));
  a.linkedFrom.forEach(x => add(x.node, 'lfrom', x.edge));
  const kids = a.kids.filter(k => !seen.has(k.id));
  const cut = !expanded && kids.length > KID_CAP;
  (cut ? kids.slice(0, KID_CAP - 1) : kids).forEach(k => add(k, 'kid'));
  if (cut) want.push({key: '\u0000more', role: 'kid', more: kids.length - KID_CAP + 1});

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
    heading('up', 'In', x, y, rowW); y += HEAD;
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
  const leftGroups = [['basedOn', 'Based on', group('left')], ['sources', 'Source', group('src')], ['against', 'Contradicts', group('anti')], ['linksTo', 'Links to', group('lto')]];
  const rightGroups = [['usedBy', 'Used by', group('right')], ['linkedFrom', 'Linked from', group('lfrom')]];
  if (S.wide) bottom = Math.max(bottom, column(leftGroups, P, y), column(rightGroups, W - P - S.side, y));
  else if (want.some(w => SIDES.includes(w.role))) bottom = column([...leftGroups, ...rightGroups], P, bottom + GY);
  const shownKids = group('kid');
  if (shownKids.length) {
    y = bottom + GY;
    const cols = Math.max(1, Math.floor((W - 2 * P + GAP) / (S.kid + GAP)));
    const gridW = Math.min(cols, shownKids.length) * (S.kid + GAP) - GAP, x0 = (W - gridW) / 2;
    heading('down', (current === '' ? 'Topics' : 'In it') + ' · ' + kids.length, x0, y, gridW); y += HEAD;
    for (let i = 0; i < shownKids.length; i += cols) {
      const row = shownKids.slice(i, i + cols);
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
      c.offsetWidth;
      c.style.transition = '';
    }
    c.style.transform = `translate(${w.x}px,${w.y}px)`;
    c.style.opacity = 1;
    c._box = {x: w.x, y: w.y, w: w.w, h: w.h};
  }
  plan = want;
  traceWires(animate ? 560 : 0);
}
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
    const B = boxOf(w.c), said = ['anti', 'lto', 'lfrom'].includes(w.role), dep = !said && w.rel && w.rel.rel !== 'tree';
    const bad = dep && w.rel.state && w.rel.state !== 'same';
    let d;
    if (w.role === 'parent') d = curve(cx, C.y, B.x + B.w / 2, B.y + B.h, true);
    else if (w.role === 'kid') d = curve(cx, C.y + C.h, B.x + B.w / 2, B.y, true);
    else if (B.x + B.w <= C.x) d = curve(C.x, cy, B.x + B.w, B.y + B.h / 2, false);
    else if (B.x >= C.x + C.w) d = INTO.includes(w.role)
      ? curve(B.x, B.y + B.h / 2, C.x + C.w, cy, false)
      : curve(C.x + C.w, cy, B.x, B.y + B.h / 2, false);
    else d = INTO.includes(w.role) ? curve(B.x + B.w / 2, B.y, cx, C.y + C.h, true) : curve(cx, C.y + C.h, B.x + B.w / 2, B.y, true);
    let path = wires.get(w.key);
    if (!path) { path = sv('path', {}); wires.set(w.key, path); wireLayer.append(path); }
    path.setAttribute('class', 'wire' + (said ? ' said' : '') + (dep ? ' dep' : '') + (dep && w.rel.rel === 'source' ? ' other' : '') + (bad ? ' changed' : ''));
    if (dep) path.setAttribute('marker-end', bad ? 'url(#mk-changed)' : 'url(#mk)'); else path.removeAttribute('marker-end');
    path.setAttribute('d', d);
    if (said !== !!path.firstChild) path.replaceChildren(...(said ? [Object.assign(sv('title'), {textContent: w.role === 'anti' ? 'they can’t both be true' : 'mentioned in the text'})] : []));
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
function crumbs() { crumbTrail($('crumbs'), ancestry(current), id => go(id)); }
function go(id, from, remember = true) {
  if (nodeOf(id) === undefined) return;
  if (mode !== 'brain') setMode('brain', false);
  if (remember && current !== null && current !== id) trail.push(current);
  const origin = from && from._box ? from._box : null, first = current === null;
  current = id; expanded = false;
  render(origin, !first);
  crumbs();
  $('back').disabled = !trail.length;
  inspect({kind: 'node', id});
  try { history.replaceState(null, '', id ? '#node=' + encodeURIComponent(id) : location.pathname); } catch (e) { /* a file: page may refuse */ }
}
function back() { if (trail.length) go(trail.pop(), null, false); }
$('back').addEventListener('click', back);

// ── the whole hive ───────────────────────────────────────────────────────────
// Every item at once, drawn with Cytoscape.js. Free lays it out with forces (fcose), Trees as a
// tree per top topic (dagre). A topic's area is a bubble set around its items only.
const cyBox = $('graph');
const hv = {q: ''};
let cy = null, bubbles = null, cyRun = null;
const cssOf = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const svgUri = body => 'data:image/svg+xml;utf8,' +
  encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="-16 -16 32 32">${body}</svg>`);
function iconOf(n, look) {
  const parts = [], font = 'font-family="system-ui,-apple-system,sans-serif" text-anchor="middle" dominant-baseline="central"';
  const mark = {unread: ['•', cssOf('--k-link')], external: ['⇱', cssOf('--ink-2')]}[look];
  if (mark) parts.push(`<text ${font} font-size="11" font-weight="700" fill="${mark[1]}">${mark[0]}</text>`);
  if (look === 'done') parts.push(`<path d="M-8 0.5L-2.5 6L8 -6" fill="none" stroke="${cssOf('--k-done')}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>`);
  if (look === 'dead') parts.push(`<path d="M-6.5 -6.5L6.5 6.5M6.5 -6.5L-6.5 6.5" fill="none" stroke="${cssOf('--k-dead')}" stroke-width="3.2" stroke-linecap="round"/>`);
  const colour = {changed: '--warning', cause: '--cause', old: '--warning', nosrc: '--s-nosrc', pin: '--s-pin'};
  badgesOf(n).forEach(([cls, txt], i) => {
    const [sx, sy] = [[1, -1], [1, 1], [-1, -1], [-1, 1]][i], x = sx * 10.5, y = sy * 10.5;
    parts.push(`<circle cx="${x}" cy="${y}" r="5" fill="${cssOf(colour[cls])}" stroke="${cssOf('--surface')}" stroke-width="1.2"/>`,
               `<text x="${x}" y="${y}" ${font} font-size="7" font-weight="800" fill="#fff">${txt}</text>`);
  });
  return parts.length ? svgUri(parts.join('')) : 'none';
}
const TOPIC = ['#2563eb', '#d97706', '#0d9488', '#65a30d', '#7c3aed', '#0891b2', '#ca8a04', '#4f46e5', '#059669', '#ea580c', '#0284c7', '#57534e'];
// A colour per line of work, and its sub-topics in shades of it, so a family reads together and its parts apart
const hex = (h, s, l) => { const f = n => { const k = (n + h / 30) % 12, a = s * Math.min(l, 1 - l);
  return Math.round(255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, '0'); }; return '#' + f(0) + f(8) + f(4); };
function hsl(code) {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(code.slice(i, i + 2), 16) / 255), hi = Math.max(r, g, b), lo = Math.min(r, g, b), d = hi - lo;
  const l = (hi + lo) / 2, s = d ? d / (1 - Math.abs(2 * l - 1)) : 0;
  const h = !d ? 0 : hi === r ? 60 * (((g - b) / d) % 6) : hi === g ? 60 * ((b - r) / d + 2) : 60 * ((r - g) / d + 4);
  return [(h + 360) % 360, s, l];
}
function colourOf(path) {
  if (!colours.size) {
    const tops = [...new Set(topicNodes.map(p => p.path.split('/')[0]))];
    tops.forEach((top, i) => {
      const [h, s, l] = i < TOPIC.length ? hsl(TOPIC[i]) : [(i * 137.508) % 360, 0.62, 0.44];
      colours.set(top, hex(h, s, l));
      const kids = [...new Set(topicNodes.filter(p => p.path.startsWith(top + '/')).map(p => p.path.split('/')[1]))].sort();
      const spread = Math.min(110, 14 * kids.length);
      kids.forEach((kid, j) => colours.set(top + '/' + kid, hex(h + (kids.length > 1 ? (j / (kids.length - 1) - 0.5) * spread : 0) + 360,
        s, [l, l - 0.09, l + 0.09][j % 3])));
    });
  }
  return colours.get((path || '').split('/').slice(0, 2).join('/')) || colours.get((path || '').split('/')[0]) || cssOf('--muted');
}
const tagColour = t => TOPIC[[...t].reduce((h, c) => (h * 31 + c.codePointAt(0)) >>> 0, 7) % TOPIC.length];  // its name's: one tag more repaints none
const tint = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, '0');
function elementsOf() {
  const visible = DATA.nodes.filter(shownInHive), ids = new Set(visible.map(n => n.id));
  const nodes = visible.map(n => {
    const look = looks(n);
    return {group: 'nodes', data: {id: n.id, label: isTopic(n) ? n.title : cut(n.title, 30), icon: iconOf(n, look), topic: colourOf(isTopic(n) ? n.path : n.topic)},
            classes: look + (isTopic(n) && n.topic ? ' nested' : '') + STATE(n) + (n.external ? ' external' : '')};
  });
  const lines = edges.filter(e => e.s !== e.t && ids.has(e.s) && ids.has(e.t)).map(e => ({group: 'edges',
    data: {id: e.s + '\u0000' + e.t + '\u0000' + e.rel, source: e.s, target: e.t, rel: e.rel},
    classes: {tree: 'tree', 'based-on': 'dep', source: 'evidence'}[e.rel] + (e.rel !== 'tree' && e.state && e.state !== 'same' ? ' changed' : '')}));
  return [...nodes, ...lines];
}
function cyStyle() {
  const c = cssOf, ink = c('--ink'), muted = c('--muted');
  const ring = (colour, w = 3) => ({'outline-width': w, 'outline-color': colour, 'outline-offset': 2, 'outline-opacity': 1});
  return [
    {selector: 'node', style: {width: 16, height: 16, 'background-color': c('--surface'), 'border-width': 0, label: 'data(label)',
      'font-size': 11, 'font-family': 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif', color: c('--ink-2'),
      'text-valign': 'bottom', 'text-margin-y': 4, 'text-background-color': c('--plane'), 'text-background-opacity': 0.85,
      'text-background-padding': 1, 'text-background-shape': 'roundrectangle', 'min-zoomed-font-size': 9,
      'background-image': 'data(icon)', 'background-width': 32, 'background-height': 32, 'background-clip': 'none',
      'background-image-containment': 'over', 'bounds-expansion': 10, 'overlay-opacity': 0}},
    {selector: 'node[icon = "none"]', style: {'background-image': 'none'}},
    {selector: 'node.topic', style: {width: 26, height: 26, 'background-color': 'data(topic)', 'font-size': 15, 'font-weight': 700,
      color: 'data(topic)', 'text-valign': 'top', 'text-margin-y': -6, 'min-zoomed-font-size': 3, 'text-background-opacity': 0.85}},
    {selector: 'node.topic.nested', style: {width: 18, height: 18, 'font-size': 12, 'text-margin-y': -4, 'background-opacity': 0.75}},
    {selector: 'node.note', style: {shape: 'rectangle', 'background-color': c('--k-note')}},
    {selector: 'node.todo', style: {'border-width': 3, 'border-color': c('--k-todo')}},
    {selector: 'node.done, node.dead', style: {'background-opacity': 0, color: muted}},
    {selector: 'node.unread', style: {'border-width': 2.5, 'border-color': c('--k-link')}},
    {selector: 'node.decision', style: {shape: 'diamond', width: 19, height: 19, 'background-color': c('--k-project')}},
    {selector: 'node.file', style: {shape: 'round-rectangle'}},
    {selector: 'node.external', style: {'background-opacity': 0.35, 'border-width': 1.5, 'border-style': 'dashed', 'border-color': muted}},
    {selector: 'node.after, node.old', style: ring(c('--warning'))},
    {selector: 'node.cause', style: {...ring(c('--cause')), color: c('--cause'), 'font-weight': 600}},
    {selector: 'node.changed', style: {...ring(c('--warning'), 3.5), color: c('--warning'), 'font-weight': 600}},
    {selector: 'edge', style: {width: 1.2, 'line-color': c('--axis'), 'curve-style': 'straight', opacity: 0.9}},
    {selector: 'edge.dep', style: {'line-color': c('--dep'), opacity: 0.12, 'target-arrow-shape': 'triangle',
      'target-arrow-color': c('--dep'), 'arrow-scale': 0.8}},
    {selector: 'edge.evidence', style: {'line-color': c('--k-link'), 'line-style': 'dashed', 'line-dash-pattern': [4, 4], opacity: 0.12,
      'target-arrow-shape': 'triangle', 'target-arrow-color': c('--k-link'), 'arrow-scale': 0.7}},
    {selector: 'edge.changed', style: {'line-color': c('--warning'), 'target-arrow-color': c('--warning'), width: 2.4, opacity: 1}},
    {selector: '.faded', style: {opacity: 0.14}},
    {selector: '.replay', style: {'transition-property': 'opacity', 'transition-duration': '0.45s'}},
    {selector: '.later', style: {opacity: 0, events: 'no'}},
    {selector: 'edge.hot', style: {'line-color': ink, 'target-arrow-color': ink, width: 2.2, opacity: 1}},
    {selector: 'node.drop', style: {'underlay-color': c('--accent'), 'underlay-opacity': 0.35, 'underlay-padding': 16, 'underlay-shape': 'ellipse'}},
    {selector: 'node.sel', style: {'underlay-color': c('--accent'), 'underlay-opacity': 0.22, 'underlay-padding': 9, 'underlay-shape': 'ellipse'}},
  ];
}
const AREA = {includeLabels: false, nodeR0: 14, nodeR1: 40, edgeR0: 10, edgeR1: 22, morphBuffer: 8, pixelGroup: 6,
              interactive: false};
// An area around some notes, kept off the notes near it, worked out on a grid of at most about 40,000 cells: kept off
// every other note, joined by lines of its own when it is large, or as fine on the whole Map as on one topic, each
// area costs as much as the whole Map
function outline(mine, lines, look) {
  const box = mine.boundingBox(), pad = 100;
  const near = cy.nodes().filter(x => { const p = x.position(); return p.x > box.x1 - pad && p.x < box.x2 + pad && p.y > box.y1 - pad && p.y < box.y2 + pad; });
  const cell = Math.max(AREA.pixelGroup, Math.ceil(Math.sqrt((box.w + 2 * pad) * (box.h + 2 * pad) / 40000)));
  return bubbles.addPath(mine, lines, near.not(mine), {...AREA, virtualEdges: mine.length <= 40, pixelGroup: cell, ...look});
}
const areaOf = new Map();
let popped = null;
function clearAreas() { areaOf.clear(); spotArea = null; if (bubbles) for (const path of bubbles.getPaths()) bubbles.removePath(path); }
function popArea(at) {
  popped = at;
  for (const [topic, svg] of areaOf) {
    svg.classList.toggle('pop', topic === at);
    svg.classList.toggle('back', !!at && !within(at, topic));
  }
}
function drawAreas(all = false) {
  if (!cy) return;
  const started = performance.now();
  if (!bubbles) bubbles = cy.bubbleSets({throttle: 120});
  clearAreas();
  const pathOf = hub => (byId.get(hub.id()) || {}).path;  // a topic page from an older hive may have none
  const deepest = levelsWithin(60);  // a hive of many topics: the areas of its first levels, not hundreds
  const hubs = cy.nodes('.topic').filter(hub => pathOf(hub) && depthOf(pathOf(hub)) <= deepest).sort((a, b) => pathOf(a).length - pathOf(b).length);
  for (const hub of hubs) {
    const at = byId.get(hub.id()).path, colour = hub.data('topic');
    const mine = (all ? cy.nodes() : cy.nodes().not('.later')).filter(x => { const n = byId.get(x.id()); return !!n && !n.external && within(isTopic(n) ? n.path : n.topic, at); });
    if (!mine.length) continue;
    const top = !at.includes('/');  // a project: a wider halo around its sub-topics, so it shows as their whole
    const area = outline(mine, mine.edgesWith(mine).filter('.tree'), {
      ...(top ? {nodeR0: 34, nodeR1: 80, edgeR0: 24, edgeR1: 40, morphBuffer: 16} : {}),
      style: top ? {fill: tint(colour, 0.05), stroke: tint(colour, 0.7), strokeWidth: '2'}
                 : {fill: tint(colour, 0.08), stroke: tint(colour, 0.55), strokeWidth: '1', strokeDasharray: '3 3'}});
    area.node.style.color = colour;
    areaOf.set(at, area.node);
  }
  for (const t of all ? [] : outlinedTags) {  // played fast, the tags wait for it to rest
    const mine = cy.nodes().not('.later').filter(x => ((byId.get(x.id()) || {}).tags || []).includes(t));
    if (mine.length && !hiddenTags.has(t))
      outline(mine, cy.collection(), {style: {fill: 'none', stroke: tagColour(t), strokeWidth: '1.6', strokeDasharray: '5 4'}});
  }
  popArea(popped);
  feed.areaCost = performance.now() - started;
}
let pointed = null;
// Some notes pointed at, a tag's or a change's: outlined on the Map in a colour, the rest faded
let spot = null, spotArea = null;
function spotlight(ids, colour, area = true) {
  if (mode !== 'hive' || !cy || !bubbles) return;
  if (spotArea) { bubbles.removePath(spotArea); spotArea = null; }
  const mine = cy.collection((ids || []).map(id => cy.getElementById(id)).filter(x => x.nonempty()));
  spot = mine.nonempty() ? mine : null;
  if (spot && area) spotArea = outline(spot, cy.collection(),
    {style: {fill: tint(colour, 0.14), stroke: colour, strokeWidth: '2'}});
  lightHive();
}
const taggedWith = t => cy.nodes().filter(x => ((byId.get(x.id()) || {}).tags || []).includes(t));
function pointTag(t) { if (cy) spotlight(t ? taggedWith(t).map(x => x.id()) : null, tagColour(t)); }
function lightHive() {
  if (!cy) return;
  const at = pointed || state.hiveSel;
  const sel = at ? cy.getElementById(at) : cy.collection();
  cy.batch(() => {
    cy.elements().removeClass('faded hot sel');
    if (spot && !pointed) {
      if (!replaying()) cy.elements().not(spot).addClass('faded');
      spot.addClass('sel');
    } else if (sel.nonempty()) {
      sel.addClass('sel');
      cy.elements().not(sel.closedNeighborhood()).addClass('faded');
      sel.connectedEdges().addClass('hot');
    } else if (hv.q) {
      const match = cy.nodes().filter(x => {
        const n = byId.get(x.id());
        return !!n && [n.title, n.description, n.ref, n.topic, n.path, ...n.tags].join(' ').toLowerCase().includes(hv.q);
      });
      cy.elements().not(match).addClass('faded');
    }
  });
}
const SPOTS = 'hive-spots:' + DATA.path;
let spots = store.get(SPOTS, {});
function keepSpots() {
  if (!cy || layout !== 'live') return;
  cy.nodes().forEach(x => { const p = x.position(); spots[x.id()] = [Math.round(p.x), Math.round(p.y)]; });
  store.set(SPOTS, spots);
}
function seeded(run) {
  const real = Math.random;
  let seed = 20261204;
  Math.random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  try { return run(); } finally { Math.random = real; }
}
const FORCES = {
  nodeDimensionsIncludeLabels: true, nodeSeparation: 75, gravity: 0.25,
  nodeRepulsion: x => (x.hasClass('topic') ? 30000 : 8000),
  idealEdgeLength: e => (e.hasClass('tree') ? (e.source().hasClass('topic') ? 110 : 60) : 160),
  edgeElasticity: e => (e.hasClass('tree') ? 0.45 : 0.05),
};
let fitNext = false;
// A layout that has nothing to move may never say it stopped: settle it anyway, a little after it should have
function watch(run, ms) {
  setTimeout(() => { if (run && cyRun === run) { run.stop(); if (cyRun === run) settled(); } }, ms);
}
function settled() { cyRun = null; keepSpots(); drawAreas(); lightHive(); fitLabels(); if (fitNext) { fitNext = false; fitAll(); } }
// Zoomed out on a big hive, the topics' names keep a size you can read; the items' names wait until you zoom in
let labelZoom = 0;
function fitLabels() {
  if (!cy || isMini() || Math.abs(cy.zoom() - labelZoom) < 0.02) return;
  labelZoom = cy.zoom();
  const size = (min, screen, max) => Math.round(Math.min(max, Math.max(min, screen / labelZoom)));
  cy.batch(() => {
    cy.nodes('.topic').not('.nested').style({'font-size': size(15, 14, 56), 'text-margin-y': -size(6, 6, 20)});
    cy.nodes('.topic.nested').style({'font-size': size(12, 11.5, 40), 'text-margin-y': -size(4, 4, 14)});
  });
}
const shape = () => cy.nodes().union(cy.edges('.tree'));
function runLayout(fresh) {
  if (!cy) return;
  if (cyRun) cyRun.stop();
  clearAreas();
  if (layout === 'mindmap') {
    cyRun = cy.nodes().union(cy.edges('.tree')).layout({name: 'dagre', rankDir: 'RL', rankSep: 60, nodeSep: 6, edgeSep: 4,
      ranker: 'tight-tree', nodeDimensionsIncludeLabels: true, animate: !fresh, animationDuration: 400, fit: true, padding: 40});
    cyRun.one('layoutstop', settled); cyRun.run();
    return;
  }
  let known = cy.nodes().filter(x => spots[x.id()]);
  if (known.length < cy.nodes().length / 2) { spots = {}; known = cy.collection(); }
  const newcomers = cy.nodes().not(known);
  if (!newcomers.length) {
    cyRun = cy.layout({name: 'preset', positions: x => ({x: spots[x.id()][0], y: spots[x.id()][1]}),
                       animate: !fresh, animationDuration: 350, fit: fresh, padding: 40});
    cyRun.one('layoutstop', settled); cyRun.run(); watch(cyRun, 1200);
    return;
  }
  if (!known.length) {
    cyRun = shape().layout({name: 'fcose', quality: 'default', randomize: true, animate: false, fit: true, padding: 40,
                       packComponents: true, numIter: 2500, ...FORCES});
    cyRun.one('layoutstop', settled);
    seeded(() => cyRun.run());
    return;
  }
  known.forEach(x => x.position({x: spots[x.id()][0], y: spots[x.id()][1]}));
  newcomers.forEach(x => {
    const up = x.outgoers('edge.tree').targets().filter(p => spots[p.id()])[0];
    const at = up ? spots[up.id()] : [0, 0];
    x.position({x: at[0] + (Math.random() - 0.5) * 80, y: at[1] + (Math.random() - 0.5) * 80});
  });
  cyRun = shape().layout({name: 'fcose', quality: 'default', randomize: false, animate: !fresh, animationDuration: 450,
                     fit: fresh, padding: 40, packComponents: false, numIter: 1500, ...FORCES,
                     fixedNodeConstraint: known.map(x => ({nodeId: x.id(), position: {x: spots[x.id()][0], y: spots[x.id()][1]}}))});
  cyRun.one('layoutstop', settled); cyRun.run(); watch(cyRun, 4000);
}
function buildCy(relayout = false) {
  const els = elementsOf();
  if (!cy) {
    if (cytoscape.use && window.cytoscapeFcose) cytoscape.use(window.cytoscapeFcose);
    if (window.cytoscapeDagre) cytoscape.use(window.cytoscapeDagre);
    if (window.CytoscapeBubbleSets && typeof cytoscape('core', 'bubbleSets') !== 'function') cytoscape.use(CytoscapeBubbleSets.default || CytoscapeBubbleSets);
    cy = cytoscape({container: cyBox, elements: els, style: cyStyle(), minZoom: 0.05, maxZoom: 4,
                    boxSelectionEnabled: false, selectionType: 'single'});
    cy.on('tap', 'node', ev => { if (isMini()) { hideTip(); go(ev.target.id()); return; } if (linking) { pickLink(ev.target.id()); return; } selectHive(ev.target.id()); inspect({kind: 'node', id: ev.target.id()}); sheet(true); });
    cy.on('tap', ev => {
      if (ev.target !== cy) return;
      if (isMini()) { setMode('hive'); return; }
      const at = areasAt(ev.position)[0], p = at && topicNodes.find(x => x.path === at);
      if (p) { selectHive(p.id); inspect({kind: 'node', id: p.id}); sheet(true); } else { selectHive(null); inspect({kind: 'node', id: ''}); }
    });
    cy.on('mousemove', ev => { if (ev.target === cy) pointArea(ev); });
    cy.on('mouseover', 'node', () => { overArea = null; });
    cy.on('dbltap', 'node', ev => go(ev.target.id()));
    cy.on('dbltap', ev => { if (ev.target === cy && !isMini()) fitAll(); });
    cy.on('mouseover', 'node', ev => {
      const n = byId.get(ev.target.id());
      if (n) { pointed = n.id; lightHive(); tip(n, ev.originalEvent); popArea(n.external ? null : topicOf(n)); }
    });
    cy.on('mousemove', 'node', ev => { const n = byId.get(ev.target.id()); if (n) tip(n, ev.originalEvent); });
    cy.on('mouseout', 'node', () => { pointed = null; lightHive(); hideTip(); popArea(null); });
    cyBox.addEventListener('mouseleave', () => { if (pointed) { pointed = null; lightHive(); } hideTip(); popArea(null); overArea = null; });
    cy.on('grab', 'node', ev => { grabbed(ev.target); clearAreas(); hideTip(); });
    cy.on('drag', 'node', ev => dragging(ev.target));
    cy.on('free', 'node', ev => { if (dropped(ev.target)) return; if (layout === 'live') settleAround(ev.target); else drawAreas(); });
    cy.on('tapstart', 'node', ev => { if (ev.originalEvent && ev.originalEvent.shiftKey && WRITES) wireFrom(ev.target); });
    cy.on('tapdrag', ev => wireTo(ev.renderedPosition));
    cy.on('tapend', ev => wireEnd(ev.position));
    cy.on('pan zoom', () => hideTip());
    cy.on('zoom', () => requestAnimationFrame(fitLabels));
    runLayout(true);
    return;
  }
  keepSpots();
  const was = new Map(cy.nodes().map(x => [x.id(), {...x.position()}]));
  clearAreas();
  cy.batch(() => { cy.elements().remove(); cy.add(els); });
  labelZoom = 0;
  cy.nodes().forEach(x => { const at = was.get(x.id()); if (at) x.position(at); });
  const changed = relayout || cy.nodes().some(x => !was.has(x.id())) || was.size !== cy.nodes().length;
  if (layout === 'live' || changed) runLayout(false); else { drawAreas(); lightHive(); }
}
function settleAround(x) {
  if (!cy) return;
  if (cyRun) cyRun.stop();
  const p = x.position();
  clearAreas();
  cyRun = shape().layout({name: 'fcose', quality: 'default', randomize: false, animate: true, animationDuration: 450, fit: false,
                     packComponents: false, numIter: 600, ...FORCES, fixedNodeConstraint: [{nodeId: x.id(), position: {x: p.x, y: p.y}}]});
  cyRun.one('layoutstop', settled); cyRun.run();
}
function flash(x, ms = 1100, rings = 2) {  // a note pulsed again starts over rather than waiting its turn
  const colour = cssOf('--cause');
  let n = 0;
  x.stop(true, false);
  const ring = () => {
    if (n++ >= rings) { x.removeStyle('underlay-color underlay-shape underlay-opacity underlay-padding'); return; }
    x.style({'underlay-color': colour, 'underlay-shape': 'ellipse', 'underlay-opacity': 0.55, 'underlay-padding': 2});
    x.animate({style: {'underlay-opacity': 0, 'underlay-padding': 22}}, {duration: ms, easing: 'ease-out', complete: ring});
  };
  ring();
}
function fitAll() { if (cy) cy.animate({fit: {eles: cy.elements(), padding: 40}}, {duration: 300}); }
function restyleCy() {
  if (!cy) return;
  cy.style(cyStyle());
  cy.nodes().forEach(x => { const n = byId.get(x.id()); if (n) x.data('icon', iconOf(n, looks(n))); });
  drawAreas();
}
let layout = store.get('hive-layout', 'live') === 'mindmap' ? 'mindmap' : 'live';
function setLayout(l) {
  const before = layout;
  layout = l;
  store.set('hive-layout', l);
  for (const name of ['live', 'mindmap']) {
    const b = $('layout-' + name);
    b.classList.toggle('on', name === l); b.setAttribute('aria-selected', name === l);
  }
  if (mode === 'hive' && cy && before !== l) { fitNext = true; runLayout(false); }
  else if (mode === 'hive') showLayout();
}
function showLayout() {
  if (!cy) buildCy(); else { cy.resize(); drawAreas(); }
  selectHive(state.hiveSel);
}
function selectHive(id) {
  state.hiveSel = id && byId.has(id) ? id : null;
  hideTip();
  lightHive();
}
function centerOn(id) {
  if (!cy) return;
  const x = cy.getElementById(id);
  if (x.nonempty()) cy.animate({center: {eles: x}, zoom: Math.max(cy.zoom(), 1)}, {duration: 300});
}
$('layout-live').addEventListener('click', () => setLayout('live'));
$('layout-mindmap').addEventListener('click', () => setLayout('mindmap'));
const zoomBy = f => {
  if (!cy) return;
  const box = cyBox.getBoundingClientRect();
  cy.animate({zoom: {level: Math.max(0.05, Math.min(4, cy.zoom() * f)), renderedPosition: {x: box.width / 2, y: box.height / 2}}}, {duration: 200});
};
$('zoom-in').addEventListener('click', () => zoomBy(1.5));
$('zoom-out').addEventListener('click', () => zoomBy(1 / 1.5));
$('zoom-fit').addEventListener('click', fitAll);
$('relayout').addEventListener('click', () => { spots = {}; store.set(SPOTS, {}); runLayout(true); });

function setMode(m, refresh = true) {
  const fromList = !!listing;
  listing = null;
  mode = m;
  for (const [name, on] of [['brain', m === 'brain'], ['hive', m === 'hive']]) {
    $('mode-' + name).classList.toggle('on', on); $('mode-' + name).setAttribute('aria-selected', on);
  }
  showMain();
  const at = shown.kind === 'node' ? shown.id : fromList ? null : current;
  if (m === 'hive') {
    if (at && byId.has(at)) state.hiveSel = at;
    showLayout();
    if (fromList && shown.kind !== 'node') inspect({kind: 'node', id: state.hiveSel || ''});
    try { history.replaceState(null, '', '#view=hive'); } catch (e) { /* a file: page may refuse */ }
  } else if (refresh) {
    if (at !== null && at !== current && nodeOf(at) !== undefined) go(at);
    else if (current !== null) { render(null, false); if (fromList) inspect({kind: 'node', id: current}); }
  }
}
$('mode-brain').addEventListener('click', () => setMode('brain'));
$('mode-hive').addEventListener('click', () => setMode('hive'));
new ResizeObserver(() => { if (mode === 'brain' && current !== null) render(null, false); if (mode === 'hive' && cy) cy.resize(); placeMini(); }).observe($('canvas'));

// ── tooltip, legend, theme ───────────────────────────────────────────────────
const tipEl = $('tip');
function tip(n, ev) {
  tipEl.replaceChildren(...[el('div', {class: 't', text: isTopic(n) ? n.path + '/' : n.title}),
    el('div', {class: 'k mono', text: KIND_LABEL[n.kind] + (n.when && !isTopic(n) ? ' · ' + dayOf(n.when) : '')}),
    n.description && n.description !== n.title ? el('div', {class: 'd', text: cut(n.description, 160)}) : null,
    stateChips(n, true)[0]].filter(Boolean));
  tipEl.style.display = 'block';
  const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  tipEl.style.left = Math.min(innerWidth - w - 8, ev.clientX + 14) + 'px';
  tipEl.style.top = Math.min(innerHeight - h - 8, ev.clientY + 14) + 'px';
}
function hideTip() { tipEl.style.display = 'none'; }
// What says more on hover (`data-tip`), at once and under it; a tap shows it on a phone, the next one hides it
document.addEventListener('mouseover', ev => {
  const t = ev.target instanceof Element && ev.target.closest('[data-tip]');
  if (!t) return;
  tipEl.replaceChildren(el('div', {text: t.dataset.tip}));
  tipEl.style.display = 'block';
  const r = t.getBoundingClientRect(), h = tipEl.offsetHeight;
  tipEl.style.left = bound(8, innerWidth - tipEl.offsetWidth - 8, r.left) + 'px';
  tipEl.style.top = (r.bottom + 6 + h > innerHeight ? r.top - h - 6 : r.bottom + 6) + 'px';
  t.addEventListener('mouseleave', hideTip, {once: true});
});
addEventListener('pointerdown', hideTip, true);
const LOOKS = [['topic', 'A topic'], ['note', 'Note or finding'], ['decision', 'Decision'], ['todo', 'To do'], ['done', 'Done'],
  ['dead', 'Ruled out'], ['unread', 'To read'], ['external', 'In another hive'], ['file', 'Cited file']];
function renderLegend() {
  const have = new Set(DATA.nodes.map(looks));
  const legend = $('legend');
  legend.replaceChildren(...LOOKS.filter(([k]) => have.has(k)).map(([k, label]) => el('span', {}, shapeSvg(k, 'k-' + k), el('span', {text: label}))));
  const states = [[n => n.changed, {changed: true}, 'Needs review'], [n => n.after, {after: true}, 'Based on one to review'],
    [n => n.cause, {cause: true}, 'Changed'], [n => n.old, {old: true}, 'Getting old'],
    [n => n.unknown_source, {unknown_source: 'x'}, 'Source unknown'], [n => n.pinned, {pinned: true}, 'Pinned: every assistant sees it']];
  for (const [has, n, label] of states) if (DATA.nodes.some(has)) legend.append(el('span', {}, shapeSvg('note', 'k-note' + STATE(n), n), el('span', {text: label})));
}
$('legendbtn').addEventListener('click', () => {
  const open = $('legend').classList.toggle('hide') === false;
  $('legendbtn').setAttribute('aria-expanded', String(open)); store.set('hive-legend', open);
});
if (store.get('hive-legend', false)) { $('legend').classList.remove('hide'); $('legendbtn').setAttribute('aria-expanded', 'true'); }
const themeBtn = $('theme'), THEMES = ['auto', 'light', 'dark'];
function setTheme(t) {
  if (t === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.setAttribute('data-theme', t);
  themeBtn.replaceChildren(ic({auto: 'auto', light: 'sun', dark: 'moon'}[t]));
  themeBtn.title = 'Theme: ' + t; themeBtn.dataset.t = t;
  store.set('hive-theme', t);
  restyleCy();
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => restyleCy());
themeBtn.addEventListener('click', () => setTheme(THEMES[(THEMES.indexOf(themeBtn.dataset.t || 'auto') + 1) % 3]));
addEventListener('keydown', ev => {
  if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') { ev.preventDefault(); if (goto.box.classList.contains('hide')) openGoto(); else closeGoto(); return; }
  if (typing() || ev.metaKey || ev.ctrlKey || ev.altKey) return;
  if (ev.key === 'a' && cmd.box.classList.contains('hide')) { ev.preventDefault(); openAdd(); return; }
  if (ev.key !== 'Escape' || floated) return;  // over the page, Esc in a field only leaves the field
  // one step back, both panes together: what is picked in a list, then the list, then the map's trail
  if (listing) { if (shown.kind === 'list') goHome(); else inspect({kind: 'list', key: listing}); }
  else if (mode === 'brain') back(); else if (state.hiveSel) { selectHive(null); inspect({kind: 'node', id: ''}); }
});

// Markdown's soft line breaks read as spaces; blank lines, lists and quotes keep theirs
const soft = text => text.replace(/([^\n])\n(?![\n\s>#|]|[-*+] |\d+\. )/g, '$1 ');

// A note's text as Markdown (markdown.js): its links to notes open them here
const followed = (id, ev) => (ev && (ev.metaKey || ev.ctrlKey) ? readIt(id) : select(id));
const md = (text, here = '', open = followed) => window.noteText ? noteText(text, here, {find: noteOf, open, handle: ref => DATA.nodes.find(x => x.ref === ref)})
  : el('div', {class: 'prose', text: soft(text)});

function renderChrome() { renderNav(); renderTree(); renderLegend(); renderWelcome(); }

// ── what changed lately, on the Map, and its replay ──────────────────────────
// The newest changes, live: three, or all of them in a list that loads more as it scrolls. Pointing at one
// outlines what it touched. Replay plays the hive's history on the Map, oldest first: at each change the hive is
// drawn as it was then (notes written later faint, the topics' areas around what existed), the notes it touched
// pulse as they did live, and the inspector says what it did to each. A timeline under it scrubs.
const feed = {rows: [], open: false, done: false, loading: false, all: false, at: -1, timer: 0, seen: null,
              speed: 1, before: null, ghosts: 0, redraw: 0, stale: false, dragging: false, tl: null, follow: true, areaCost: 0};
const FEED = 3, PAGE = 30, ALL = 1000, STEP = 1400, SPEEDS = [1, 4, 16];
const noteOf = id => byId.get(id) || topicNodes.find(t => t.path === id.replace(/\/README$/, ''));
const touchedBy = r => [...new Set((r.items || []).map(noteOf).filter(Boolean).map(n => n.id))];
const replaying = () => feed.at >= 0;
const moments = new Map();  // a date as a moment: a note's is in UTC, a commit's in its writer's offset
const momentOf = at => moments.get(at) ?? moments.set(at, Date.parse(at)).get(at);
const DID_KIND = {Added: 'add', 'Seen again': 'add', Deleted: 'del', Kept: 'kept', Done: 'kept', 'Ruled out': 'kept'};
const didChip = r => r.did ? el('span', {class: 'did ' + (DID_KIND[r.did] || 'chg'), text: r.did}) : null;
const sameDay = (a, b) => a.toDateString() === b.toDateString();
function shortWhen(at) {  // 14:05 today, Sat 14:05 this week, 29 Nov 14:05 before
  const d = new Date(at), now = new Date(), time = d.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
  if (sameDay(d, now)) return time;
  if (now - d < 6 * 864e5) return d.toLocaleDateString([], {weekday: 'short'}) + ' ' + time;
  return d.toLocaleDateString([], {day: 'numeric', month: 'short', ...(d.getFullYear() !== now.getFullYear() ? {year: 'numeric'} : {})}) + ' ' + time;
}
const longWhen = at => new Date(at).toLocaleString([], {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit'});
async function loadFeed() {
  if (!DATA.live) return;
  const at = replaying() ? feed.rows[feed.at].change : null;
  try { feed.rows = await getJSON(BASE + '/api/history?limit=' + (feed.all ? ALL : Math.max(PAGE, feed.rows.length))); } catch (e) { return; }
  feed.done = feed.all;
  fillLatest();
  if (at === null) return drawFeed();
  const i = feed.rows.findIndex(r => r.change === at);
  if (i < 0) stopReplay(); else replayAt(i, false);
}
async function moreFeed() {
  if (feed.loading || feed.done) return;
  feed.loading = true;
  try {
    const more = await getJSON(BASE + '/api/history?limit=' + PAGE + '&skip=' + feed.rows.length);
    feed.done = !more.length;
    feed.rows.push(...more.filter(r => !feed.rows.some(x => x.change === r.change)));
  } catch (e) { feed.done = true; }
  feed.loading = false;
  drawFeed();
}
async function loadAll() {
  if (feed.all) return;
  feed.loading = true; drawFeed();
  try { feed.rows = await getJSON(BASE + '/api/history?limit=' + ALL); feed.all = feed.done = true; } catch (e) { toast('Could not load the history: ' + e.message, 'err'); }
  feed.loading = false;
}
// Replay from a change (its commit), or from the start at a pace that plays it all in about half a minute
async function replay(change, play = false) {
  await loadAll();
  const i = change ? feed.rows.findIndex(r => r.change === change) : feed.rows.length - 1;
  if (i < 0) return;
  if (!replaying()) {
    feed.before = shown.kind === 'change' ? {kind: 'node', id: ''} : shown;
    if (!change) feed.speed = SPEEDS.find(x => feed.rows.length * STEP / x <= 30000) || SPEEDS[SPEEDS.length - 1];
    $('hive').classList.add('replaying');
    feed.follow = true; feed.ghosts = -1;
    feed.view = cy ? {zoom: cy.zoom(), pan: {...cy.pan()}} : null;
  }
  replayAt(i);
  if (play) playFeed();
}
function replayAt(i, pulse = true) {
  if (!cy || i < 0 || i >= feed.rows.length) return;
  feed.at = i;
  if (cy.elements().first().hasClass('replay') === false) { cy.elements().addClass('replay'); feed.fade = 0; paceAnimations(); }  // a Map drawn again keeps the look
  watchView();
  const r = feed.rows[i], ids = touchedBy(r);
  let ghosts = 0;
  const then = momentOf(r.at);
  cy.batch(() => cy.nodes().forEach(x => {
    const n = byId.get(x.id()), later = !!n && !!n.written && momentOf(n.written) > then;
    x.toggleClass('later', later); ghosts += later;
  }));
  cy.edges().forEach(e => e.toggleClass('later', e.source().hasClass('later') || e.target().hasClass('later')));
  if (ghosts !== feed.ghosts) { feed.ghosts = ghosts; feed.stale = true; frame(); }
  const quick = feed.areaCost < pace() * 0.4;  // a small hive redraws its areas at every step, a large one when it rests
  if (feed.stale && (feed.timer ? quick : !feed.dragging || quick)) { feed.stale = false; clearTimeout(feed.redraw); drawAreas(); }
  else if (feed.timer) showAreas(); else if (feed.stale) restAreas();
  spotStep();
  if (pulse) light(ids, Math.min(1100, Math.max(260, pace() * 2.5)), feed.timer && feed.speed > 1 ? 1 : 2);
  shown = {kind: 'change', id: r.change};
  renderInspector();
  app.classList.remove('insp-off');
  if (feed.dragging) moveHead(); else drawFeed();
}
// Drawing the areas takes a moment: while it plays, every topic's whole area shows once it has a note;
// at rest they are drawn again around what existed then
function showAreas() {
  const live = cy.nodes().not('.later').map(x => byId.get(x.id())).filter(Boolean).map(n => isTopic(n) ? n.path : n.topic);
  for (const [topic, svg] of areaOf) svg.style.display = live.some(p => p && within(p, topic)) ? '' : 'none';
}
function restAreas() { clearTimeout(feed.redraw); feed.redraw = setTimeout(() => { feed.stale = false; drawAreas(); spotStep(); }, 120); }
const spotStep = () => { if (replaying()) spotlight(touchedBy(feed.rows[feed.at]), cssOf('--accent'), !(feed.timer && feed.speed > 1)); };
// The camera follows the changes until the view is moved by hand (a zoom, a drag, Fit); then it stays put
const watched = new WeakSet();
function watchView() {
  if (watched.has(cy)) return;
  watched.add(cy);
  const byHand = () => { if (replaying() && feed.follow) { feed.follow = false; cy.stop(true, false); drawFeed(); } };
  let grabbed = false;  // the background held: what moves the view now is the hand
  cy.on('tapstart', ev => { grabbed = ev.target === cy; });
  cy.on('tapend', () => { grabbed = false; });
  cy.on('viewport', () => { if (grabbed) byHand(); });
  cy.container().addEventListener('wheel', byHand, {passive: true});
}
['zoom-in', 'zoom-out', 'zoom-fit'].forEach(id => $(id).addEventListener('click', () => { if (replaying() && feed.follow) followChanges(false); }));
// Following, the camera frames what exists, as it grows: room left for the date above and the player below
function frame() {
  if (!feed.follow || !cy) return;
  const eles = cy.nodes().not('.later');
  if (!eles.length) return;
  const b = eles.boundingBox(), w = cy.width(), h = cy.height(), top = 120, bottom = 190, side = 120;  // the areas reach past their notes
  const zoom = Math.min(1.3, (w - 2 * side) / Math.max(b.w, 1), (h - top - bottom) / Math.max(b.h, 1));
  const pan = {x: w / 2 - zoom * (b.x1 + b.w / 2), y: top + (h - top - bottom) / 2 - zoom * (b.y1 + b.h / 2)};
  const ms = Math.min(600, pace() * 0.9);
  cy.stop(true, false);
  cy.animate({zoom, pan}, {duration: ms, easing: 'ease-in-out-cubic'});
}
function followChanges(on) {
  feed.follow = on;
  if (on && replaying()) frame();
  drawFeed();
}
// How long a step lasts: every animation of a step ends within it, so none lags behind
const pace = () => feed.timer ? STEP / feed.speed : STEP;
function paceAnimations() {
  const ms = Math.round(Math.min(450, pace() * 0.7));
  if (!cy || feed.fade === ms) return;
  feed.fade = ms;
  cy.style().selector('.replay').style('transition-duration', ms + 'ms').update();
}
function playFeed() {
  clearInterval(feed.timer); clearTimeout(feed.redraw);
  if (feed.at <= 0) replayAt(feed.rows.length - 1);
  feed.timer = setInterval(() => { if (feed.at > 0) replayAt(feed.at - 1); else pauseFeed(); }, STEP / feed.speed);
  paceAnimations();
  if (feed.areaCost >= pace() * 0.4) { drawAreas(true); showAreas(); }
  spotStep();
  drawFeed();
}
function pauseFeed() {
  if (!feed.timer) return;
  clearInterval(feed.timer); feed.timer = 0;
  if (replaying()) { paceAnimations(); restAreas(); renderInspector(); drawFeed(); }
}
function stepFeed(by) { pauseFeed(); replayAt(Math.max(0, Math.min(feed.rows.length - 1, feed.at - by))); }
function setSpeed() { feed.speed = SPEEDS[(SPEEDS.indexOf(feed.speed) + 1) % SPEEDS.length]; if (feed.timer) playFeed(); else drawFeed(); }
function stopReplay() {
  clearInterval(feed.timer); feed.timer = 0;
  if (!replaying()) return;
  feed.at = -1; feed.ghosts = 0; feed.stale = false; clearTimeout(feed.redraw);
  $('hive').classList.remove('replaying');
  if (cy) {
    cy.elements().removeClass('later replay'); drawAreas();
    if (feed.view) { cy.stop(true, false); cy.animate(feed.view, {duration: 450, easing: 'ease-in-out-cubic'}); }
  }
  spotlight(null);
  if (shown.kind === 'change') { shown = feed.before || {kind: 'node', id: ''}; renderInspector(); }
  drawFeed();
}
// What one change did, in the inspector: when, who, and each note it touched, what it said and says now
const changeOf = new Map();
function changePage(id) {
  const i = feed.rows.findIndex(r => r.change === id), r = feed.rows[i];
  if (!r) return homePage();
  const body = el('div', {class: 'cnotes'}, el('div', {class: 'hint', text: 'Reading what it changed…'}));
  const fill = c => body.replaceChildren(...c.notes.map(n => {
    const note = noteOf(n.id);
    return el('div', {class: 'cnote'}, note ? irow(note, el('span', {class: 'sub', text: n.did})) : el('div', {class: 'irow static'},
      el('span', {class: 't', text: n.id.split('/').pop().replace(/-/g, ' ')}), el('span', {class: 'sub', text: n.did + ', no longer here'})),
      n.diff ? diffBlock(n.diff, {title: {added: 'Its text', deleted: 'What it said before', moved: 'What changed as it moved'}[n.did] || 'What changed'})
        : el('div', {class: 'hint', text: n.did === 'moved' ? 'Moved, its text the same.' : 'Its text the same: only its tags, links or dates changed.'}));
  }), ...[c.more ? el('div', {class: 'hint', text: 'And ' + plural(c.more, 'other note') + '.'}) : null,
    !c.notes.length ? el('div', {class: 'hint', text: 'It touched no note: only the hive’s own files.'}) : null].filter(Boolean));
  if (changeOf.has(r.change)) fill(changeOf.get(r.change));
  else if (feed.timer) body.replaceChildren(el('div', {class: 'hint', text: plural(r.items.length, 'note') + (r.items.length > 1 ? '. Pause to read what changed in each.' : '. Pause to read what changed.')}));
  else getJSON(BASE + '/api/change?commit=' + r.change).then(c => { changeOf.set(r.change, c); if (body.isConnected) fill(c); })
    .catch(e => body.replaceChildren(el('div', {class: 'hint', text: 'Could not read it: ' + e.message})));
  return [head(null, r.text, [didChip(r), r.by ? chip('kind', r.by) : null].filter(Boolean)), el('div', {class: 'ibody'},
    el('div', {class: 'cwhen'}, ic('clock'), el('div', {}, el('div', {text: longWhen(r.at)}), el('div', {class: 'sub', text: 'Change ' + (feed.rows.length - i) + ' of ' + feed.rows.length}))),
    section('What it changed', body))];
}
// The strip is built when its shape changes (replaying or not, the list open, more rows); a step of the replay
// only updates it in place, so a button pressed while it plays is the one released
function drawFeed() {
  const box = $('feed'), on = DATA.live && mode === 'hive' && !listing && feed.rows.length;
  box.classList.toggle('hide', !on);
  drawStamp();
  if (!on) return stopReplay();
  const shape = [replaying(), feed.open, feed.rows.length, feed.rows[0].change, feed.loading, feed.done].join();
  if (shape !== feed.shape || !box.firstChild) { feed.shape = shape; buildFeed(box); }
  updateFeed();
}
function buildFeed(box) {
  const btn = (icon, title, click, {text, cls} = {}) => el('button', {class: 'btn ghost xs ' + (cls || ''), type: 'button', title, 'aria-label': title,
    on: {click}}, icon ? ic(icon) : null, text ? el('span', {text}) : null);
  const listBtn = btn(null, feed.open ? 'Only the latest three' : 'Every change, older ones as you scroll', () => { feed.open = !feed.open; drawFeed(); },
    {text: feed.open ? 'Less' : 'All'});
  const ui = feed.ui = {};
  const head = replaying()
    ? el('div', {class: 'fhead player'},
        ui.first = btn('first', 'The first change', () => stepFeed(-feed.rows.length)),
        ui.prev = btn('prev', 'Older change (←)', () => stepFeed(-1)),
        ui.play = btn('play', 'Play on (space)', () => feed.timer ? pauseFeed() : playFeed(), {cls: 'big'}),
        ui.next = btn('next', 'Newer change (→)', () => stepFeed(1)),
        ui.now = el('div', {class: 'fnow'}),
        ui.follow = btn('target', '', () => followChanges(!feed.follow), {cls: 'follow'}),
        ui.speed = btn(null, 'Play faster or slower', setSpeed, {text: feed.speed + '×', cls: 'speed'}), listBtn)
    : el('div', {class: 'fhead'}, el('span', {class: 'dot'}), el('span', {class: 'ftitle', text: 'Latest changes'}), el('span', {class: 'spacer'}),
        btn('play', 'Watch the hive grow, change by change', () => replay(null, true), {text: feed.loading && !feed.open ? 'Loading…' : 'Replay', cls: 'go'}), listBtn);
  ui.rows = (feed.open ? feed.rows : replaying() ? [] : feed.rows.slice(0, FEED)).map(r => {
    const ids = touchedBy(r);
    const point = on => () => { if (!replaying()) spotlight(on ? ids : null, cssOf('--accent')); };
    return el('button', {class: 'frow', type: 'button',
      title: r.text + '\n' + longWhen(r.at) + (ids.length ? ' · ' + plural(ids.length, 'note') : '') + '\nClick: the hive as it was then',
      on: {mouseenter: point(true), mouseleave: point(false), focus: point(true), blur: point(false), click: () => { pauseFeed(); replay(r.change); }}},
      el('span', {class: 'when', text: shortWhen(r.at)}), didChip(r) || el('span'), el('span', {class: 'what', text: r.text}), el('span', {class: 'by', text: r.by || ''}));
  });
  const end = feed.open && !feed.done ? el('div', {class: 'fmore', text: feed.loading ? 'Loading…' : ''}) : null;
  const list = ui.rows.length ? el('div', {class: 'flist' + (feed.open ? ' open' : '')}, ...ui.rows, end) : null;
  const top = box.querySelector('.flist') ? box.querySelector('.flist').scrollTop : 0;
  box.replaceChildren(...[head, replaying() ? timeline().box : null, list].filter(Boolean));
  if (list) list.scrollTop = top;
  if (feed.seen) feed.seen.disconnect();
  if (end) (feed.seen = new IntersectionObserver(seen => { if (seen.some(x => x.isIntersecting)) moreFeed(); }, {root: list})).observe(end);
}
function updateFeed() {
  const ui = feed.ui, now = replaying() ? feed.rows[feed.at] : null;
  if (!ui) return;
  ui.rows.forEach((row, i) => row.classList.toggle('at', i === feed.at));
  const at = ui.rows[feed.at];
  if (at) at.scrollIntoView({block: 'nearest'});
  if (!now) return;
  const oldest = feed.at >= feed.rows.length - 1;
  ui.first.disabled = ui.prev.disabled = oldest;
  ui.next.disabled = feed.at === 0;
  const playing = !!feed.timer, label = playing ? 'Pause (space)' : 'Play on (space)';
  if (ui.play.title !== label) { ui.play.title = label; ui.play.setAttribute('aria-label', label); ui.play.replaceChildren(ic(playing ? 'pause' : 'play')); }
  if (ui.now.dataset.change !== now.change) {
    ui.now.dataset.change = now.change;
    ui.now.replaceChildren(...[didChip(now), el('span', {class: 'what', text: now.text, title: now.text}), now.by ? el('span', {class: 'by', text: now.by}) : null].filter(Boolean));
  }
  ui.follow.classList.toggle('on', feed.follow);
  ui.follow.title = feed.follow ? 'Following the changes: move the view to keep it still' : 'The view stays still: follow the changes again';
  ui.follow.setAttribute('aria-pressed', feed.follow);
  ui.speed.firstChild.textContent = feed.speed + '×';
  moveHead();
}
// The whole history as a strip of bars, oldest on the left: each change one bar, as tall as the notes it touched,
// in the colour of their topic; what is still to come faint. Drag or click to go there. Built once per history.
function timeline() {
  const n = feed.rows.length, key = n + ':' + feed.rows[0].change, H = 26;
  if (feed.tl && feed.tl.key === key) return feed.tl;
  const svg = sv('svg', {class: 'tl', viewBox: `0 0 ${n} ${H}`, preserveAspectRatio: 'none', role: 'slider', tabindex: '0', 'aria-label': 'When'});
  let day = '';
  const bars = feed.rows.slice().reverse().map((r, x) => {
    const d = new Date(r.at).toDateString();
    if (day && d !== day) svg.append(sv('rect', {x, y: 0, width: Math.max(0.15, n / 900), height: H, class: 'day'}));
    day = d;
    const ids = touchedBy(r), first = ids.length ? noteOf(ids[0]) : null;
    const tall = Math.min(H - 4, 5 + Math.log2(1 + (r.items || []).length) * 3.4);
    const bar = sv('rect', {x: x + 0.12, y: H - tall, width: 0.76, height: tall, class: 'bar',
      fill: first ? colourOf(isTopic(first) ? first.path : first.topic) : cssOf('--muted')});
    svg.append(bar);
    return bar;
  });
  const head = sv('rect', {y: 0, width: Math.max(1, n / 260), height: H, class: 'head'});
  svg.append(head);
  const tip = el('div', {class: 'ftip hide'}), pos = el('span', {class: 'pos'});
  const indexAt = ev => { const b = svg.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((ev.clientX - b.left) / b.width * n))); };
  let raf = 0;
  const go = (ev, pulse) => { const i = n - 1 - indexAt(ev); cancelAnimationFrame(raf); raf = requestAnimationFrame(() => replayAt(i, pulse)); };
  svg.addEventListener('pointerdown', ev => {
    svg.setPointerCapture(ev.pointerId); feed.dragging = true;
    if (feed.timer) { clearInterval(feed.timer); feed.timer = 0; }
    go(ev, false);
  });
  svg.addEventListener('pointermove', ev => {
    const r = feed.rows[n - 1 - indexAt(ev)], b = svg.getBoundingClientRect();
    tip.textContent = shortWhen(r.at) + ' · ' + (r.did ? r.did + ' ' : '') + r.text;
    tip.style.left = Math.min(Math.max(ev.clientX - b.left, 90), b.width - 90) + 'px';
    tip.classList.remove('hide');
    if (feed.dragging) go(ev, false);
  });
  const done = ev => { if (!feed.dragging) return; feed.dragging = false; const i = n - 1 - indexAt(ev); cancelAnimationFrame(raf); replayAt(i); };
  svg.addEventListener('pointerup', done);
  svg.addEventListener('pointercancel', done);
  svg.addEventListener('pointerleave', () => tip.classList.add('hide'));
  svg.addEventListener('keydown', ev => {
    const step = {ArrowLeft: -1, ArrowRight: 1, Home: -n, End: n}[ev.key];
    if (step) { ev.preventDefault(); ev.stopPropagation(); stepFeed(step); }
  });
  const box = el('div', {class: 'ftl'}, svg, tip, el('div', {class: 'tlends'}, el('span', {text: shortWhen(feed.rows[n - 1].at)}), pos,
    el('span', {text: 'now · ' + shortWhen(feed.rows[0].at)})));
  return feed.tl = {key, box, svg, bars, head, pos};
}
// The playhead and what is still to come, moved without drawing the strip again
function moveHead() {
  const tl = timeline(), n = feed.rows.length, at = n - 1 - feed.at;
  tl.bars.forEach((bar, x) => bar.classList.toggle('after', x > at));
  tl.head.setAttribute('x', at);
  tl.pos.textContent = (at + 1) + ' of ' + n;
  tl.svg.setAttribute('aria-valuenow', at + 1);
  tl.svg.setAttribute('aria-valuetext', longWhen(feed.rows[feed.at].at));
  drawStamp();
}

// Over the Map while it replays: when it is, and the way back
function drawStamp() {
  const box = $('stamp'), now = replaying() && mode === 'hive' ? feed.rows[feed.at] : null;
  box.classList.toggle('hide', !now);
  $('replayempty').classList.toggle('hide', !now || !cy || cy.nodes().not('.later').length > 0);
  if (!now) return;
  box.replaceChildren(ic('clock'), el('div', {class: 'sw'}, el('b', {text: longWhen(now.at)}),
    el('span', {text: 'The hive as it was then · ' + plural(feed.rows.length - 1 - feed.at, 'change') + ' in, ' + feed.at + ' to come'})),
    el('button', {class: 'btn xs', type: 'button', text: 'Back to now', title: 'Esc', on: {click: stopReplay}}));
}
addEventListener('keydown', ev => {
  if (!replaying() || typing() || ev.metaKey || ev.ctrlKey || ev.altKey) return;
  const keys = {Escape: stopReplay, ArrowLeft: () => stepFeed(-1), ArrowRight: () => stepFeed(1), ' ': () => feed.timer ? pauseFeed() : playFeed()};
  if (keys[ev.key]) { ev.preventDefault(); ev.stopImmediatePropagation(); keys[ev.key](); }
}, true);

// ── start ────────────────────────────────────────────────────────────────────
// The address can say what to open on: #/p/<topic>[!map|!history], #node=<address>, #view=hive,
// #read=<address> (a note, full page), #layout=live|mindmap, #theme=dark, #tab=review|cleanup|open|read|pinned|files (that list)
const atTopic = location.hash.match(/^#\/p\/([^!]+)(?:!(map|history))?$/);
const hash = new URLSearchParams(atTopic ? '' : location.hash.slice(1));
setTheme(THEMES.includes(hash.get('theme')) ? hash.get('theme') : store.get('hive-theme', 'auto'));
renderChrome();
const scoped = atTopic && topicNodes.find(n => n.path === decodeURIComponent(atTopic[1]).replace(/\/$/, ''));
const startAt = byId.has(hash.get('node')) ? hash.get('node') : scoped ? scoped.id : '';
setMode('brain', false);
setLayout(['live', 'mindmap'].includes(hash.get('layout')) ? hash.get('layout') : layout);
go(startAt, null, false);
if (hash.get('view') === 'hive' || (atTopic && atTopic[2] === 'map')) setMode('hive');
const tab = hash.get('tab');
if (LISTS[tab]) showList(tab);
if (hash.get('read')) readIt(hash.get('read'));
if (phone.matches) sheet(false);
loadFeed();

// ── live ─────────────────────────────────────────────────────────────────────
// Served by `hive serve`, the page follows the hive: each commit, whoever made it, fetches the graph
// again and every view is drawn again from it, each where it was; what the change touched lights up.
function refresh(data, touched) {
  const before = current === null ? [] : ancestry(current);
  DATA = {...data, ...SAID}; derive(); searched.clear();
  renderChrome();
  loadFeed();
  for (let i = trail.length - 1; i >= 0; i--) if (nodeOf(trail[i]) === undefined) trail.splice(i, 1);
  if (current !== null) {
    if (nodeOf(current) === undefined) current = before.reverse().find(id => nodeOf(id) !== undefined) ?? '';
    if (mode === 'brain') render(null, true);
    crumbs();
    $('back').disabled = !trail.length;
  }
  if (cy) buildCy();
  selectHive(state.hiveSel);
  histories.clear();
  renderInspector();
  if (reading() && !writing()) readIt(reader.dataset.id);
  if (listing && !$('listview').contains(document.activeElement)) drawList();
  light(touched || []);
}
function light(ids, ms, rings) {
  for (const id of ids) {
    const x = cy && cy.getElementById(id);
    if (x && x.nonempty()) flash(x, ms, rings);
    const e = live.get(id);
    if (!e) continue;
    e.classList.remove('pulse'); e.getBoundingClientRect();
    e.classList.add('pulse');
    clearTimeout(e._pulse); e._pulse = setTimeout(() => e.classList.remove('pulse'), 2600);
  }
}
async function fetchGraph(touched = []) {
  const res = await fetch(BASE + '/api/graph', {credentials: 'same-origin', cache: 'no-store'});
  if (!res.ok) throw Object.assign(new Error('HTTP ' + res.status), {status: res.status});
  const data = await res.json();
  refresh({...data, live: true}, touched);
  return data;
}
const LIVE = {on: 'This page shows each change as it is made', wait: 'Reaching hive serve again', off: 'Sign in again to follow the changes'};
function follow() {
  if (!DATA.live || !window.EventSource || new URLSearchParams(location.search).has('still')) return;
  const pill = $('livestate');
  const say = (cls, text) => { pill.className = 'livestate ' + cls; pill.textContent = text; pill.title = LIVE[cls]; };
  let head = DATA.head || '', timer = 0, fetching = false, waiting = new Set();
  say('wait', 'Connecting');
  const source = new EventSource(BASE + '/api/events');
  const pull = async () => {
    if (fetching) { timer = setTimeout(pull, 300); return; }
    fetching = true;
    const touched = [...waiting]; waiting = new Set();
    try {
      const data = await fetchGraph(touched);
      head = data.head || head;
    } catch (e) {
      if (e.status === 401) { source.close(); say('off', 'Not signed in'); return; }
      touched.forEach(id => waiting.add(id)); timer = setTimeout(pull, 2000);
    } finally { fetching = false; }
  };
  const soon = ids => { ids.forEach(id => waiting.add(id)); clearTimeout(timer); timer = setTimeout(pull, 250); };
  source.addEventListener('open', () => say('on', 'Live'));
  source.addEventListener('error', () => { say('wait', 'Reconnecting'); if (DATA.demo) demoAlive(); });
  source.addEventListener('hello', ev => { say('on', 'Live'); checkCode(); const d = JSON.parse(ev.data); newPage(d.page); if (d.head && d.head !== head) soon([]); });
  source.addEventListener('commit', ev => soon(JSON.parse(ev.data).touched || []));
  source.addEventListener('reset', () => soon([]));
  source.addEventListener('sync', ev => showSync(JSON.parse(ev.data)));
}
follow();

// ── Sync ─────────────────────────────────────────────────────────────────────
// hive sync from the page: now, or every few minutes (hive serve keeps it, for this clone); what the
// last one did; the page then reads the hive again, so Sync is the one refresh
const EVERY = {0: 'Off', 60: 'Every 1 min', 300: 'Every 5 min', 600: 'Every 10 min', 3600: 'Every 1 hour', 7200: 'Every 2 hours'};
function since(stamp) {
  const s = (Date.now() - new Date(stamp)) / 1000;
  return s < 60 ? 'just now' : s < 3600 ? Math.floor(s / 60) + ' min ago' : s < 86400 ? Math.floor(s / 3600) + ' h ago' : agoOf(stamp);
}
function syncSaid(last) {
  if (last.state === 'pushed' && !last.sent) return 'Shared';
  if (last.state === 'refused') return 'Not shared: ' + (last.problems[0] || last.said || 'the merge does not check');
  const {got, sent} = last;
  return got && sent ? `Got ${got}, shared ${sent}` : got ? 'Got ' + plural(got, 'change') : sent ? 'Shared ' + plural(sent, 'change') : 'Up to date';
}
function syncBar() {
  const said = el('span', {class: 'syncsaid'}), when = el('span', {class: 'syncwhen'});
  const kept = el('button', {class: 'btn sm warnbtn hide', type: 'button', on: {click: () => reviewIn('')}});
  const now = el('button', {class: 'btn sm syncnow', type: 'button', title: 'Get the changes others shared, and share yours',
    on: {click: syncNow}}, ic('sync'), el('span', {class: 'lbl', text: 'Sync'}));
  const list = el('div', {class: 'menu every hide', role: 'menu'}, el('div', {class: 'msep first'}, el('span', {text: 'Sync'})),
    ...Object.entries(EVERY).map(([every, label]) => el('button', {type: 'button', role: 'menuitemradio', 'data-every': every,
      on: {click: () => { list.classList.add('hide'); syncEvery(+every); }}}, ic('check'), el('span', {class: 'ml', text: label}))));
  const pick = el('button', {class: 'btn sm icon syncpick', type: 'button', title: 'How often to sync', 'aria-label': 'How often to sync',
    'aria-haspopup': 'true', on: {click: ev => { ev.stopPropagation(); document.querySelectorAll('.menu').forEach(m => m !== list && m.classList.add('hide'));
      list.classList.toggle('hide'); }}}, el('span', {class: 'everyon'}), ic('down'));
  const group = el('div', {class: 'menuwrap syncgrp'}, now, pick, list);
  const away = shareForm();
  $('syncbar').append(kept, group, away, el('span', {class: 'syncstate'}, said, when));
  return {said, when, kept, now, list, group, away, pick};
}
// No remote yet: one to add, there and then, and the hive pushed to it
function shareForm() {
  const input = el('input', {class: 'field', type: 'text', placeholder: 'git@github.com:you/hive.git', autocomplete: 'off', spellcheck: 'false',
    'aria-label': 'The address of a git remote'});
  const said = el('div', {class: 'hint'}, 'It pushes this hive there, and from then on gets what others push.');
  const go = el('button', {class: 'btn sm primary', type: 'submit', text: 'Share'});
  const picks = el('div', {class: 'picks hide'}), typed = el('div', {class: 'dlabel hide', text: 'Or type an address'});
  const form = el('form', {class: 'menu shareform hide', on: {click: ev => ev.stopPropagation(), submit: async ev => {
    ev.preventDefault();
    if (!input.value.trim()) { input.focus(); return; }
    go.disabled = true; go.textContent = 'Sharing…';
    const done = await postTo(BASE + '/api/sync', {remote: input.value.trim()});
    go.disabled = false; go.textContent = 'Share';
    if (!done.ok) { said.textContent = done.said.error; said.classList.add('bad'); return; }
    form.classList.add('hide'); input.value = '';
    showSync(done.said);
    toast('Shared: ' + syncSaid(done.said.last));
  }}}, el('label', {class: 'shead', text: 'Share this hive through a git remote'}), picks, typed, input, said, el('div', {class: 'row'}, go));
  const open = el('button', {class: 'btn sm', type: 'button', 'aria-haspopup': 'true', on: {click: ev => {
    ev.stopPropagation(); document.querySelectorAll('.menu').forEach(m => m !== form && m.classList.add('hide'));
    form.classList.toggle('hide'); if (form.classList.contains('hide')) return;
    input.focus(); if (sync.state && sync.state.github) repoPicks(picks, typed, input); }}, title: 'Add a git remote to share it'},
    ic('sync'), el('span', {class: 'lbl', text: 'Add a git remote to share it'}));
  return el('div', {class: 'menuwrap sharewrap'}, open, form);
}
// With a GitHub App: its empty repositories, one click to fill the address
async function repoPicks(picks, typed, input) {
  picks.classList.remove('hide'); typed.classList.remove('hide');
  picks.replaceChildren(el('div', {class: 'dlabel', text: 'Your empty GitHub repositories'}), el('div', {class: 'hint', text: 'Looking…'}));
  let repos;
  try { repos = (await getJSON(BASE + '/api/sync?repos=1')).repos; } catch (e) { picks.lastChild.textContent = e.message; return; }
  picks.lastChild.replaceWith(repos.length ? el('div', {class: 'picklist'}, repos.map(r => el('button', {class: 'pick', type: 'button',
    on: {click: () => { input.value = `https://github.com/${r.name}.git`; picks.querySelectorAll('.pick').forEach(b => b.classList.toggle('on', b.dataset.name === r.name)); }},
    'data-name': r.name}, el('span', {text: r.name}), r.private ? chip('kind', 'private') : null)))
    : el('div', {class: 'hint', text: "No empty repository yet: make one on GitHub and add it to the App's Repository access."}));
}
function showSync(state) {
  sync.state = state;
  const b = sync.bar ||= syncBar(), last = state.last, n = last ? last.kept.length : 0;
  $('syncbar').classList.remove('hide');
  b.group.classList.toggle('hide', !state.shared);
  b.away.classList.toggle('hide', state.shared);
  b.said.classList.toggle('bad', !!last && last.state === 'refused' && !state.running);
  b.said.textContent = !state.shared ? '' : state.running ? 'Syncing…' : last ? syncSaid(last) : '';
  b.said.title = last && last.said ? last.said : '';
  b.when.textContent = state.shared && last && !state.running ? since(last.at) : '';
  b.when.title = b.when.textContent ? 'Last synced ' + new Date(last.at).toLocaleString() : '';
  b.kept.classList.toggle('hide', !n || state.running);
  b.kept.textContent = `${n} ${n === 1 ? 'note has' : 'notes have'} two versions: review them`;
  b.now.classList.toggle('busy', state.running);
  b.now.disabled = state.running;
  b.pick.querySelector('.everyon').textContent = state.every ? EVERY[state.every].replace('Every ', '') : '';
  b.pick.classList.toggle('on', !!state.every);
  for (const item of b.list.querySelectorAll('[data-every]')) item.setAttribute('aria-checked', String(+item.dataset.every === state.every));
  $('dsync')?.replaceChildren(...[dashSync()].filter(Boolean));
}
async function syncNow() {
  showSync({...sync.state, running: true});
  const done = await postTo(BASE + '/api/sync', {now: true});
  if (!done.ok) { toast(done.said.error || 'It could not sync.', 'err'); showSync({...sync.state, running: false}); return; }
  showSync(done.said);
  if (done.said.last && done.said.last.state === 'refused') toast(syncSaid(done.said.last), 'err');
  fetchGraph([]).catch(e => toast('The hive could not be read again: ' + e.message, 'err'));
}
async function syncEvery(every) {
  const done = await postTo(BASE + '/api/sync', {every});
  if (!done.ok) { toast(done.said.error || 'It could not be changed.', 'err'); return; }
  showSync(done.said);
}
if (DATA.live && (!DATA.public || DATA.manage) && !DATA.demo) {  // from outside, an admin's
  getJSON(BASE + '/api/sync').then(showSync).catch(() => {});
  setInterval(() => sync.state && showSync(sync.state), 30000);
}

// A server runs the code it started with: once Hive's code changed, the page says so, and the
// service can be restarted from here (it stops; launchd or systemd starts it on the new code).
// A tab runs the page it loaded: once the page's own files changed, it offers to reload.
let codeNotice = '';  // the one shown: 'server' or 'page'
function notice(kind, text, button) {
  codeNotice = kind;
  const box = $('notice');
  box.replaceChildren(ic(kind === 'page' ? 'reload' : 'alert'), el('span', {text}),
    ...(button ? [el('button', {class: 'btn sm', type: 'button', text: button[0], on: {click: button[1]}})] : []));
  box.classList.remove('hide');
  document.documentElement.style.setProperty('--notice-h', box.offsetHeight + 'px');
}
function newPage(page) {
  if (page && DATA.page && page !== DATA.page && !codeNotice) notice('page', 'A new version of this page is ready.', ['Reload', () => location.reload()]);
}
async function checkCode() {
  if (!DATA.live || DATA.public || codeNotice === 'server') return;
  let said;
  try { said = await getJSON(ROOT + '/api/server'); } catch { return; }
  if (!said.outdated) { newPage(said.page); return; }
  notice('server', said.service ? 'This hive serve runs older code than the Hive now installed.'
    : 'This hive serve runs older code than the Hive now installed: restart hive serve to use it.', said.service ? ['Restart', restartServer] : null);
}
async function restartServer() {
  const res = await fetch(ROOT + '/api/server/restart', {method: 'POST', credentials: 'same-origin'}).catch(() => null);
  if (!res || !res.ok) { toast('It could not be restarted from here: restart hive serve where it runs.', 'err'); return; }
  $('livestate').textContent = 'Restarting';
  for (let tries = 0; tries < 40; tries++) {
    await new Promise(done => setTimeout(done, 1000));
    try { if (!(await getJSON(ROOT + '/api/server')).outdated) { location.reload(); return; } } catch { /* not back yet */ }
  }
  toast('It has not come back: see ~/Library/Logs/hive.log, or journalctl --user -u hive', 'err', null, true);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) checkCode(); });
