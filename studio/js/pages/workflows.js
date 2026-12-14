// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/workflows.js — Workflows
// A canvas where blocks are connected into an automation that runs by itself:
//   "every day at 08:00 → scan my channel for new video ideas → pick the best title → make the video".
//   GET    /api/workflows                      {workflows[], types[], templates[], channels[], languages[]}
//   GET    /api/workflows/<id>                 {workflow, runs[]}                      (newest run first, ≤ 20)
//   POST   /api/workflows                      {name?, template?} → {workflow}
//   PUT    /api/workflows/<id>                 {name?, enabled?, nodes?, edges?} → {workflow}   (400 {error} when invalid)
//   DELETE /api/workflows/<id>
//   POST   /api/workflows/<id>/run             → {run}                                 (409 {error} while one is still going)
//   GET    /api/workflows/runs/<runId>         → {run}
//   POST   /api/workflows/runs/<runId>/stop    → {run}
// Routes: #/workflows (the list) · #/workflows/<id> (the editor).
// Block types, their fields, groups and icons come from the server (`types`) — nothing about a type is hard-coded
// except the one-line summaries on the canvas, which fall back to a generic one for a type this file does not know.
// The editor is one absolutely positioned frame: top bar · palette | canvas | inspector. Node positions are canvas
// coordinates; a single pan offset is applied to the nodes layer, the edges <g> and the dotted background.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, bus, ui, fmt, icon, api, router, debounce, clamp } from '../core.js';
import { getChannels, channelsCached } from '../data.js';

const enc = encodeURIComponent;
const JSON_H = { 'Content-Type': 'application/json' };

const NODE_W = 240;                 // a block's width on the canvas
const GRID = 8;                     // positions snap to this
const DEF_H = 92;                   // a block's height until it has been measured
const PORT_GAP = 15;                // an edge stops this far before the input port (its arrowhead fills the gap)
const SAVE_MS = 700;                // debounce before the PUT
const LIST_FAST = 5000, LIST_SLOW = 30000;
const RUN_FAST = 3000, RUN_SLOW = 20000;
const NARROW_W = 1080;              // editor narrower than this: the palette becomes a drawer
const COMPACT_W = 760;              // editor narrower than this: the inspector becomes a bottom sheet
const AI_STYLE = 'documentary';     // "✨ AI Style" = documentary with auto_style, value "documentary|auto"
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const TONES = ['accent', 'run', 'ok', 'warn'];   // icon-tile colours, by the order the block groups first appear

// Module state outlives the page: coming back shows the last answer at once, then refreshes.
const S = { list: null, listErr: '', listP: null, typeBy: {}, groups: [] };
let V = null;     // the mounted view  {root, kind:'list'|'editor', ...}
let E = null;     // the open editor
let G = null;     // the pointer gesture in progress (pan | node | connect | pal)

// ── small helpers ─────────────────────────────────────────────────────────────────────────────
const arr = x => (Array.isArray(x) ? x : []);
const clone = x => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));
const finite = (v, d = 0) => (v !== null && v !== '' && v !== undefined && Number.isFinite(+v) ? +v : d);
const snap = v => Math.round(v / GRID) * GRID;
const edgeKey = e => `${e.from}>${e.to}`;
const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

function isTyping(t) {
  if (!t || !(t instanceof Element)) return false;
  if (t.isContentEditable) return true;
  const tag = t.tagName;
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag === 'INPUT') return !/^(checkbox|radio|button|submit|reset|range|color|file)$/i.test(t.type);
  return false;
}

/** "45 s", "2 min 10 s", "12 min", "1 h 20 min" */
function durText(sec) {
  const s = Math.max(0, Math.round(+sec || 0));
  if (s < 60) return `${s} s`;
  if (s < 600) return s % 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s / 60} min`;
  return fmt.mins(s / 60);
}

/** [1,2,3,4,5] → "Mon–Fri" · [1,3] → "Mon, Wed" · all seven → "Every day" */
function daysText(days) {
  const d = [...new Set(arr(days).map(Number).filter(n => n >= 1 && n <= 7))].sort((a, b) => a - b);
  if (!d.length || d.length === 7) return 'Every day';
  const parts = [];
  let i = 0;
  while (i < d.length) {
    let j = i;
    while (j + 1 < d.length && d[j + 1] === d[j] + 1) j++;
    if (j - i + 1 >= 3) parts.push(`${DAYS[d[i] - 1]}–${DAYS[d[j] - 1]}`);
    else for (let k = i; k <= j; k++) parts.push(DAYS[d[k] - 1]);
    i = j + 1;
  }
  return parts.join(', ');
}

// ── graph logic (pure) ────────────────────────────────────────────────────────────────────────
/** would from→to close a loop? (is `from` reachable from `to`) */
function wouldCycle(edges, from, to) {
  if (from === to) return true;
  const adj = new Map();
  for (const e of edges) {
    if (!adj.has(e.from)) adj.set(e.from, []);
    adj.get(e.from).push(e.to);
  }
  const seen = new Set([to]);
  const stack = [to];
  while (stack.length) {
    const cur = stack.pop();
    if (cur === from) return true;
    for (const nx of adj.get(cur) || []) if (!seen.has(nx)) { seen.add(nx); stack.push(nx); }
  }
  return false;
}

/** a cubic bezier with horizontal tangents (control points ± max(60, dx/2)) */
function bez(ax, ay, bx, by) {
  const c = Math.max(60, Math.abs(bx - ax) / 2);
  return `M${ax} ${ay}C${ax + c} ${ay} ${bx - c} ${by} ${bx} ${by}`;
}

/** next free "n<k>" id; `used` are ids to stay clear of too (blocks deleted earlier in the session, blocks old runs mention) */
function nextNodeId(nodes, used) {
  const taken = new Set(nodes.map(n => n.id));
  for (const u of used || []) taken.add(u);
  let k = 0;
  for (const id of taken) { const m = /^n(\d+)$/.exec(String(id)); if (m) k = Math.max(k, +m[1]); }
  let id = `n${k + 1}`;
  while (taken.has(id)) id = `n${++k + 1}`;
  return id;
}

const byPos = (a, b) => (a.x - b.x) || (a.y - b.y);

/** nodes in the order the automation runs (start blocks first, then what they lead to) */
function flowOrder(w) {
  const nodes = arr(w.nodes), edges = arr(w.edges);
  const ids = new Set(nodes.map(n => n.id));
  const indeg = new Map(nodes.map(n => [n.id, 0]));
  for (const e of edges) if (ids.has(e.from) && ids.has(e.to)) indeg.set(e.to, indeg.get(e.to) + 1);
  const q = nodes.filter(n => indeg.get(n.id) === 0).sort(byPos);
  const out = [], seen = new Set();
  while (q.length) {
    const n = q.shift();
    if (seen.has(n.id)) continue;
    seen.add(n.id);
    out.push(n);
    for (const e of edges) {
      if (e.from !== n.id || !ids.has(e.to)) continue;
      indeg.set(e.to, indeg.get(e.to) - 1);
      if (indeg.get(e.to) === 0) { q.push(nodes.find(x => x.id === e.to)); q.sort(byPos); }
    }
  }
  for (const n of nodes.slice().sort(byPos)) if (!seen.has(n.id)) out.push(n);
  return out;
}

// ── block types, fields, summaries ────────────────────────────────────────────────────────────
function setList(d) {
  const types = arr(d.types);
  S.list = { workflows: arr(d.workflows), types, templates: arr(d.templates), channels: arr(d.channels), languages: arr(d.languages) };
  S.typeBy = {};
  S.groups = [];
  for (const t of types) {
    S.typeBy[t.type] = t;
    if (!S.groups.includes(t.group)) S.groups.push(t.group);
  }
}

const UNKNOWN_TYPES = {};
function typeOf(n) {
  const key = n && n.type;
  if (S.typeBy[key]) return S.typeBy[key];
  return UNKNOWN_TYPES[key] || (UNKNOWN_TYPES[key] = {
    type: key || '?', label: key || 'Unknown block', group: 'Other', icon: 'layers',
    description: 'This kind of block is not part of this version of Frontier.', inputs: 1, outputs: 1, fields: [], unknown: true,
  });
}

function toneOf(group) {
  const i = S.groups.indexOf(group);
  return i < 0 ? 'neutral' : TONES[i % TONES.length];
}

function channelById(id) {
  return arr(S.list && S.list.channels).find(c => c.id === id) || null;
}
const channelLabel = c => (c.lang ? `${c.title} · ${c.lang}` : String(c.title || c.id));

/** "✨ AI Style" / the style's label from the catalog / the raw name while the catalog is still loading */
function styleLabel(value) {
  if (!value) return '';
  const [name, tag] = String(value).split('|');
  if (name === AI_STYLE && tag === 'auto') return '✨ AI Style';
  const cat = channelsCached();
  const c = cat && cat.byName && cat.byName[name];
  return c ? styleText(c, cat.channels) : name;
}
/** a style's name for a menu: the short label, or the whole label when another style shares the short one
 *  (NORTH KOREA — PL / — DE / Czech NORTH KOREA all read "NORTH KOREA" otherwise) */
function styleText(c, all) {
  const short = x => String(x.label || x.name).split(' — ')[0];
  const s = short(c);
  return (all || []).filter(x => short(x) === s).length > 1 ? String(c.label || c.name) : s;
}


function fieldOf(type, key) { return arr(type.fields).find(f => f.key === key) || null; }
function optionLabel(f, v) {
  const o = arr(f && f.options).find(x => String(x.value) === String(v));
  return o ? o.label : String(v ?? '');
}
function defaultOf(f) {
  if (f.default !== undefined && f.default !== null) return clone(f.default);
  switch (f.kind) {
    case 'bool': return false;
    case 'days': return [1, 2, 3, 4, 5, 6, 7];
    case 'number': return f.min != null ? +f.min : 0;
    case 'select': return f.options && f.options.length ? f.options[0].value : '';
    default: return '';
  }
}
function defaultConfig(type) {
  const c = {};
  for (const f of arr(type.fields)) c[f.key] = defaultOf(f);
  return c;
}
function normalizeNode(n) {
  const t = typeOf(n);
  const cfg = n.config && typeof n.config === 'object' && !Array.isArray(n.config) ? n.config : {};
  return { ...n, x: finite(n.x), y: finite(n.y), config: { ...defaultConfig(t), ...cfg } };
}

/** what a block says about itself on the canvas → {text, extra?, warn?} (plain text, escaped by the caller) */
function summarize(n) {
  const t = typeOf(n), c = n.config || {};
  switch (n.type) {
    case 'trigger.schedule':
      return { text: `${daysText(c.days)} at ${c.time || '08:00'}` };
    case 'ideation.scan': {
      const ch = channelById(c.channel);
      return {
        text: ch ? ch.title : (c.channel ? 'Unknown channel' : 'Choose a channel'),
        warn: !ch,
        extra: c.fresh ? '+ always new ideas' : '',
      };
    }
    case 'ideation.pick': {
      const f = fieldOf(t, 'strategy');
      return { text: f ? optionLabel(f, c.strategy) : String(c.strategy || '') };
    }
    case 'video.make': {
      const st = styleLabel(c.style);
      const parts = [st || 'Choose a style'];
      const m = finite(c.minutes, 0);
      if (m) parts.push(`${m} min`);
      const wf = fieldOf(t, 'where');
      if (c.where) parts.push(({ cloud: 'Cloud', local: 'Local' })[c.where] || (wf ? optionLabel(wf, c.where) : String(c.where)));
      return { text: parts.join(' · '), warn: !st };
    }
    default: return genericSummary(t, c);
  }
}

function genericSummary(t, c) {
  const parts = [];
  for (const f of arr(t.fields)) {
    const v = c[f.key];
    let s = '';
    switch (f.kind) {
      case 'bool': s = v ? f.label : ''; break;
      case 'days': s = daysText(v); break;
      case 'select': s = optionLabel(f, v); break;
      case 'channel': { const ch = channelById(v); s = ch ? ch.title : ''; break; }
      case 'style': s = styleLabel(v); break;
      case 'language': s = v || ''; break;
      case 'textarea': s = ''; break;
      default: s = v === undefined || v === null ? '' : String(v);
    }
    if (s) parts.push(s);
    if (parts.length >= 3) break;
  }
  return { text: parts.join(' · ') || t.description || '' };
}

/** the problems a person can fix before the first run → [{text, node?}] */
function computeChecks(wf) {
  const msgs = [];
  const nodes = arr(wf.nodes);
  if (!nodes.length) return msgs;
  const label = n => typeOf(n).label;
  if (!nodes.some(n => !typeOf(n).inputs)) {
    const start = arr(S.list && S.list.types).find(t => !t.inputs);          // the block that starts a workflow, by the server's own name
    msgs.push({ text: `No start block. Add an “${start ? start.label : 'Every day at…'}” block, or run it by hand with Run now.` });
  }
  const incoming = new Set(arr(wf.edges).map(e => e.to));
  for (const n of nodes) {
    const t = typeOf(n);
    if (t.inputs && !incoming.has(n.id)) msgs.push({ text: `Nothing leads to “${label(n)}” — connect a block to its left dot.`, node: n.id });
    for (const f of arr(t.fields)) {
      const v = (n.config || {})[f.key];
      if (f.kind === 'channel' && !channelById(v)) msgs.push({ text: `“${label(n)}” needs a channel.`, node: n.id });
      if (f.kind === 'style' && !v) msgs.push({ text: `“${label(n)}” needs a style.`, node: n.id });
    }
  }
  return msgs;
}

const STATE_TEXT = { waiting: 'Waiting', running: 'Running', done: 'Done', error: 'Failed', skipped: 'Skipped', stopped: 'Stopped' };
function pill(state, label) {
  const cls = state === 'running' ? 'run' : state === 'done' ? 'ok' : state === 'error' ? 'err' : state === 'stopped' ? 'warn' : 'queued';
  return `<span class="status ${cls}"><i class="dot"></i>${esc(label || STATE_TEXT[state] || state)}</span>`;
}

// ── data ──────────────────────────────────────────────────────────────────────────────────────
/** GET /api/workflows once at a time → true when S.list holds a fresh answer */
function loadList() {
  if (S.listP) return S.listP;
  const p = (async () => {
    try {
      setList(await api('/api/workflows'));
      S.listErr = '';
      return true;
    } catch (e) {
      if (e && e.name === 'AbortError') return false;
      S.listErr = (e && e.message) || String(e);
      return false;
    } finally {
      S.listP = null;
    }
  })();
  S.listP = p;
  return p;
}

const findWf = id => arr(S.list && S.list.workflows).find(w => w.id === id) || null;
const sortedWorkflows = () => arr(S.list && S.list.workflows).slice()
  .sort((a, b) => (finite(a.created) - finite(b.created)) || String(a.name).localeCompare(String(b.name)));

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// LIST  (#/workflows)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function mountList(root) {
  V = { root, kind: 'list', view: '', t: 0, cards: new Map(), busy: new Set(), creating: false };
  root.innerHTML = `<div class="page wf-page">
    <header class="page-head">
      <div class="ph-icon">${icon('workflow', 20)}</div>
      <div class="ph-text"><h1>Workflows</h1><p>Chain steps that run by themselves — scan a channel every morning, pick the best title, make the video.</p></div>
      <div class="ph-actions">
        <span class="wf-head-status" aria-live="polite"></span>
        <button type="button" class="btn primary" data-act="new" aria-haspopup="menu">${icon('plus', 16)}<span>New workflow</span></button>
      </div>
    </header>
    <div class="wf-list-body"></div>
  </div>`;
  const my = V;
  const click = e => onListClick(e);
  const change = e => onListChange(e);
  const vis = () => { if (!document.hidden && V === my) { refreshList(); scheduleList(); } };
  root.addEventListener('click', click);
  root.addEventListener('change', change);
  document.addEventListener('visibilitychange', vis);
  my.off = () => {
    root.removeEventListener('click', click);
    root.removeEventListener('change', change);
    document.removeEventListener('visibilitychange', vis);
    clearTimeout(my.t);
  };
  paintList();
  refreshList();
  scheduleList();
}

async function refreshList() {
  const my = V;
  await loadList();
  if (V === my && V && V.kind === 'list') paintList();
}

function scheduleList() {
  const my = V;
  if (!my || my.kind !== 'list') return;
  clearTimeout(my.t);
  const running = arr(S.list && S.list.workflows).some(w => w.last_run && w.last_run.state === 'running');
  my.t = setTimeout(async () => {
    if (V !== my) return;
    if (!document.hidden) await refreshList();
    if (V === my) scheduleList();
  }, running ? LIST_FAST : LIST_SLOW);
}

function paintList() {
  if (!V || V.kind !== 'list') return;
  const body = $('.wf-list-body', V.root);
  const st = $('.wf-head-status', V.root);
  const off = S.listErr && S.list ? `<span class="badge warn" data-tip="${esc(S.listErr)}">${icon('alert', 12)}Not answering — last known state</span>` : '';
  if (st.innerHTML !== off) st.innerHTML = off;

  if (!S.list) {
    const key = S.listErr ? `err:${S.listErr}` : 'sk';
    if (V.view !== key) {
      V.view = key;
      V.cards.clear();
      body.replaceChildren(S.listErr
        ? ui.empty({ icon: 'alert', title: 'Workflows didn’t load', text: S.listErr, action: { label: 'Try again', icon: 'refresh', fn: () => { S.listErr = ''; paintList(); refreshList(); } } })
        : ui.skeleton('row', 3));
    }
    return;
  }
  const ws = sortedWorkflows();
  if (!ws.length) {
    if (V.view !== 'empty') { V.view = 'empty'; V.cards.clear(); body.replaceChildren(emptyState()); }
    return;
  }
  if (V.view !== 'grid') {
    V.view = 'grid';
    V.cards.clear();
    body.innerHTML = '<div class="wf-grid"></div>';
  }
  const grid = $('.wf-grid', body);
  const want = new Set(ws.map(w => w.id));
  for (const [id, c] of V.cards) if (!want.has(id)) { c.el.remove(); V.cards.delete(id); }
  let prev = null;
  for (const w of ws) {
    const html = cardHtml(w);
    let c = V.cards.get(w.id);
    if (!c) {
      const el = document.createElement('article');
      el.className = 'card wf-card';
      el.dataset.id = w.id;
      el.innerHTML = html;
      c = { el, html };
      V.cards.set(w.id, c);
    } else if (c.html !== html) {
      const focus = c.el.contains(document.activeElement) ? document.activeElement.dataset.act : '';
      c.el.innerHTML = html;
      c.html = html;
      if (focus) {
        const b = $(`[data-act="${focus}"]`, c.el);
        if (b && !b.disabled) b.focus({ preventScroll: true });
      }
    }
    const at = prev ? prev.nextElementSibling : grid.firstElementChild;
    if (at !== c.el) grid.insertBefore(c.el, at);
    prev = c.el;
  }
}

function emptyState() {
  const tpl = arr(S.list.templates)[0];
  const el = ui.empty({
    icon: 'workflow',
    title: 'No workflows yet',
    text: 'A workflow chains steps that run by themselves — every morning: read your channel for new ideas, pick the best title and make the video. Start from the ready-made one and change what you like.',
    action: { label: tpl ? tpl.name : 'Every morning: a new video', icon: 'rocket', primary: true, fn: e => createWorkflow(tpl ? tpl.id : null, e.currentTarget) },
  });
  const blank = h(`<button type="button" class="btn ghost">${icon('plus', 16)}<span>Start with a blank canvas</span></button>`);
  blank.addEventListener('click', () => createWorkflow(null, blank));
  el.append(blank);
  return el;
}

function cardHtml(w) {
  const lr = w.last_run || null;
  const running = !!(lr && lr.state === 'running');
  const busyRun = !!(V && V.busy.has(`run:${w.id}`));
  const flow = flowOrder(w);
  const shown = flow.slice(0, 4).map(n => {
    const t = typeOf(n);
    return `<span class="wf-chip" data-tone="${toneOf(t.group)}">${icon(t.icon || 'layers', 12)}<span class="truncate">${esc(t.label)}</span></span>`;
  });
  if (flow.length > 4) shown.push(`<span class="wf-chip wf-plain">+${flow.length - 4} more</span>`);
  const flowHtml = flow.length
    ? `<div class="wf-flow" aria-label="Steps">${shown.join('<span class="wf-flow-sep" aria-hidden="true">›</span>')}</div>`
    : (Array.isArray(w.nodes) ? '<p class="wf-flow-empty subtle">An empty canvas — open it to add the first block.</p>' : '');

  const sched = [];
  if (w.schedule) {
    sched.push(`<span>${esc(w.schedule)}</span>`);
    if (w.enabled && w.next) sched.push(`<span>Next: ${esc(w.next)}</span>`);
  } else {
    sched.push('<span>No schedule — runs when you press Run now</span>');
  }
  if (!w.enabled) sched.push('<span class="warn-text">Paused</span>');

  let runLine;
  if (!lr) {
    runLine = pill('waiting', 'Never run');
  } else {
    const when = running ? `started ${fmt.ago(lr.started)}` : fmt.ago(lr.finished || lr.started);
    runLine = `${pill(lr.state)}<span class="subtle">${esc(when)}</span>${lr.state === 'error' && lr.error ? `<span class="wf-card-err truncate" data-tip="${esc(lr.error)}">${esc(lr.error)}</span>` : ''}`;
  }

  return `
    <div class="wf-card-top">
      <span class="wf-ic" data-tone="accent">${icon('workflow', 18)}</span>
      <div class="wf-card-title">
        <h2><a class="wf-card-name truncate" href="#/workflows/${enc(w.id)}" title="${esc(w.name)}">${esc(w.name)}</a></h2>
        <p class="wf-card-sched">${icon('clock', 13)}${sched.join('<span class="wf-sep" aria-hidden="true">·</span>')}</p>
      </div>
      <button type="button" class="btn icon ghost sm" data-act="more" aria-label="More for ${esc(w.name)}" aria-haspopup="menu">${icon('more', 16)}</button>
    </div>
    ${flowHtml}
    <div class="wf-card-run">${runLine}</div>
    <div class="wf-card-foot">
      <label class="switch"><input type="checkbox" role="switch" data-act="toggle" ${w.enabled ? 'checked' : ''} aria-label="Run “${esc(w.name)}” on its schedule"><span class="sw-track"></span><span class="sw-label">${w.enabled ? 'On' : 'Off'}</span></label>
      <span class="spacer"></span>
      <button type="button" class="btn sm${busyRun ? ' loading' : ''}" data-act="run" ${running || busyRun ? 'disabled' : ''}>${running ? '<span class="spinner" aria-hidden="true"></span><span>Running…</span>' : `${icon('play', 14)}<span>Run now</span>`}</button>
      <button type="button" class="btn sm primary" data-act="open"><span>Open</span>${icon('arrow-right', 14)}</button>
    </div>`;
}

// ── list actions ──────────────────────────────────────────────────────────────────────────────
function onListClick(e) {
  const t = e.target.closest('[data-act]');
  if (!t || !V || V.kind !== 'list' || !V.root.contains(t)) return;
  const act = t.dataset.act;
  if (act === 'new') { newMenu(t); return; }
  const card = t.closest('.wf-card');
  const id = card && card.dataset.id;
  if (!id) return;
  switch (act) {
    case 'open': router.go(`/workflows/${enc(id)}`); break;
    case 'run': runFromList(id); break;
    case 'more':
      ui.menu(t, [
        { label: 'Open', icon: 'arrow-right', onClick: () => router.go(`/workflows/${enc(id)}`) },
        { label: 'Rename', icon: 'edit', onClick: () => renameDialog(id) },
        '-',
        { label: 'Delete', icon: 'trash', danger: true, onClick: () => deleteWorkflow(id) },
      ], { align: 'end' });
      break;
    default: break;
  }
}

function onListChange(e) {
  const t = e.target.closest('[data-act=toggle]');
  if (!t || !V || V.kind !== 'list') return;
  const card = t.closest('.wf-card');
  if (card) setEnabled(card.dataset.id, !!t.checked);
}

function newMenu(anchor) {
  const tpls = arr(S.list && S.list.templates);
  const items = [{ label: 'Blank canvas', icon: 'plus', hint: 'Start empty and add the blocks yourself', onClick: () => createWorkflow(null, anchor) }];
  if (tpls.length) {
    items.push('-', { heading: 'Templates' });
    for (const t of tpls) items.push({ label: t.name, icon: 'rocket', hint: t.description, onClick: () => createWorkflow(t.id, anchor) });
  }
  ui.menu(anchor, items, { align: 'end', width: 340 });
}

async function createWorkflow(template, btn) {
  const my = V;
  if (my && my.creating) return;
  if (my) my.creating = true;
  if (btn && btn.classList) { btn.classList.add('loading'); btn.disabled = true; }
  try {
    const r = await api('/api/workflows', { body: template ? { template } : {} });
    const w = r.workflow;
    if (S.list && w) S.list.workflows.push(w);          // so the list is right when you come back
    router.go(`/workflows/${enc(w.id)}`);
  } catch (e) {
    ui.toast(e.message || 'Couldn’t create the workflow', { kind: 'err' });
  } finally {
    if (my) my.creating = false;
    if (btn && btn.isConnected) { btn.classList.remove('loading'); btn.disabled = false; }
  }
}

async function setEnabled(id, on) {
  const w = findWf(id);
  if (!w) return;
  const was = w.enabled;
  w.enabled = on;
  paintList();                                           // at once; the server's answer follows
  try {
    await api(`/api/workflows/${enc(id)}`, { method: 'PUT', body: JSON.stringify({ enabled: on }), headers: JSON_H });
    refreshList();                                       // "Next: …" changes with it
  } catch (e) {
    const cur = findWf(id);
    if (cur) cur.enabled = was;
    paintList();
    ui.toast(e.message || 'Couldn’t change that', { kind: 'err' });
  }
}

async function runFromList(id) {
  const my = V;
  const w = findWf(id);
  if (!w || !my || my.busy.has(`run:${id}`)) return;
  my.busy.add(`run:${id}`);
  paintList();
  try {
    const r = await api(`/api/workflows/${enc(id)}/run`, { body: {} });
    const cur = findWf(id);
    if (cur && r.run) cur.last_run = r.run;
    ui.toast('Started', {
      kind: 'ok', description: `“${w.name}” is running now.`,
      action: { label: 'Watch', fn: () => router.go(`/workflows/${enc(id)}`) },
    });
  } catch (e) {
    ui.toast(e.message || 'Couldn’t start it', { kind: e.status === 409 ? 'warn' : 'err' });
  } finally {
    my.busy.delete(`run:${id}`);
    if (V === my) { paintList(); refreshList(); scheduleList(); }
  }
}

function renameDialog(id) {
  const w = findWf(id);
  if (!w) return;
  const body = h(`<form novalidate><div class="field"><label class="field-label" for="wfRenameIn">Name</label><input class="input" id="wfRenameIn" name="name" value="${esc(w.name)}" maxlength="80" autocomplete="off" spellcheck="false" required></div></form>`);
  const foot = h('<div style="display:contents"><button type="button" class="btn" data-a="cancel">Cancel</button><button type="button" class="btn primary" data-a="save">Save</button></div>');
  const m = ui.modal({ title: 'Rename workflow', body, footer: foot, size: 'sm', initialFocus: () => $('input', body) });
  const input = $('input', body);
  const save = $('[data-a=save]', foot);
  const go = async () => {
    const name = input.value.replace(/\s+/g, ' ').trim();
    if (!name) { input.focus(); return; }
    if (name === w.name) { m.close(); return; }
    save.classList.add('loading'); save.disabled = true;
    try {
      const r = await api(`/api/workflows/${enc(id)}`, { method: 'PUT', body: JSON.stringify({ name }), headers: JSON_H });
      const cur = findWf(id) || w;                       // the list may have been refreshed meanwhile: write to the row that is on show
      cur.name = (r.workflow && r.workflow.name) || name;
      m.close();
      if (V && V.kind === 'list') paintList();
    } catch (e) {
      ui.toast(e.message || 'Couldn’t rename it', { kind: 'err' });
      save.classList.remove('loading'); save.disabled = false;
    }
  };
  body.addEventListener('submit', e => { e.preventDefault(); go(); });
  save.addEventListener('click', go);
  $('[data-a=cancel]', foot).addEventListener('click', () => m.close());
  setTimeout(() => { if (input.isConnected) input.select(); }, 45);
}

async function deleteWorkflow(id) {
  const w = findWf(id);
  if (!w) return;
  const ok = await ui.confirm({
    title: `Delete “${w.name}”?`,
    text: 'The workflow and its run history are removed. Videos it already made stay where they are.',
    ok: 'Delete workflow', danger: true,
  });
  if (!ok) return;
  try {
    await api(`/api/workflows/${enc(id)}`, { method: 'DELETE' });
    if (S.list) S.list.workflows = S.list.workflows.filter(x => x.id !== id);
    ui.toast('Workflow deleted', { kind: 'ok' });
    if (V && V.kind === 'list') paintList();
  } catch (e) {
    ui.toast(e.message || 'Couldn’t delete it', { kind: 'err' });
  }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// EDITOR  (#/workflows/<id>)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const nodeById = id => (E ? E.wf.nodes.find(n => n.id === id) || null : null);
const edgeByKey = k => (E ? E.wf.edges.find(e => edgeKey(e) === k) || null : null);
const selNode = () => (E && E.sel && E.sel.kind === 'node' ? nodeById(E.sel.id) : null);
const dimH = id => (E && E.dims[id]) || DEF_H;
const outPos = n => ({ x: n.x + NODE_W, y: n.y + dimH(n.id) / 2 });
const inPos = n => ({ x: n.x, y: n.y + dimH(n.id) / 2 });

/** the block's name in lists; "Scan a channel (2)" when two blocks share a label */
function nodeName(n) {
  const label = typeOf(n).label;
  const same = E.wf.nodes.filter(x => x.type === n.type).sort(byPos);
  return same.length > 1 ? `${label} (${same.indexOf(n) + 1})` : label;
}

/** can from→to be drawn? → {ok:true} | {ok:false, reason} */
function checkConnect(from, to) {
  const a = nodeById(from), b = nodeById(to);
  if (!a || !b) return { ok: false, reason: 'That block is gone.' };
  if (from === to) return { ok: false, reason: 'A block can’t lead to itself.' };
  if (!typeOf(a).outputs) return { ok: false, reason: `“${typeOf(a).label}” has no output to connect from.` };
  if (!typeOf(b).inputs) return { ok: false, reason: `“${typeOf(b).label}” is a start block — nothing can lead into it.` };
  if (E.wf.edges.some(e => e.from === from && e.to === to)) return { ok: false, reason: 'Those two blocks are already connected.' };
  if (E.wf.edges.some(e => e.to === to)) return { ok: false, reason: `“${typeOf(b).label}” already has a block leading into it — remove that connection first.` };
  if (wouldCycle(E.wf.edges, from, to)) return { ok: false, reason: 'That would make a loop — a block can’t lead back to where it started.' };
  return { ok: true };
}

function mountEditor(root, id) {
  const my = V = { root, kind: 'editor', id };
  root.innerHTML = `<div class="wf-editor wf-booting">
    <header class="wf-bar"><a class="btn icon ghost" href="#/workflows" aria-label="All workflows">${icon('arrow-left', 18)}</a><span class="skeleton wf-bar-sk"></span></header>
    <div class="wf-boot" aria-busy="true"></div>
  </div>`;
  $('.wf-boot', root).append(ui.skeleton('line', 4));
  const hadList = !!S.list;
  Promise.all([hadList ? true : loadList(), api(`/api/workflows/${enc(id)}`)])
    .then(([, d]) => {
      if (V !== my) return;
      if (!S.list) throw new Error(S.listErr || 'Workflows didn’t load');
      buildEditor(my, d);
      if (hadList) loadList().then(() => { if (E && E.id === id) afterListRefresh(); });   // channels may have changed
    })
    .catch(err => {
      if (V !== my) return;
      bootError(my, err);
    });
}

function bootError(my, err) {
  const box = $('.wf-boot', my.root);
  if (!box) return;
  const gone = !!(err && err.status === 404);
  box.setAttribute('aria-busy', 'false');
  box.replaceChildren(ui.empty({
    icon: gone ? 'workflow' : 'alert',
    title: gone ? 'This workflow doesn’t exist' : 'The workflow didn’t load',
    text: gone ? 'It may have been deleted. Your other workflows are still there.' : ((err && err.message) || 'Something went wrong.'),
    action: gone
      ? { label: 'All workflows', icon: 'arrow-left', href: '#/workflows' }
      : { label: 'Try again', icon: 'refresh', fn: () => router.go(`/workflows/${enc(my.id)}`, { force: true }) },
  }));
}

function editorHtml(me) {
  const groups = [];
  const by = new Map();
  for (const t of arr(S.list.types)) {
    if (!by.has(t.group)) { by.set(t.group, []); groups.push(t.group); }
    by.get(t.group).push(t);
  }
  const pal = groups.map(g => `<section class="wf-pal-group" aria-label="${esc(g)}">
      <h3 class="overline">${esc(g)}</h3>
      ${by.get(g).map(t => `<button type="button" class="wf-pal-item" data-type="${esc(t.type)}">
        <span class="wf-ic" data-tone="${toneOf(g)}">${icon(t.icon || 'layers', 16)}</span>
        <span class="wf-pal-text"><b>${esc(t.label)}</b><small>${esc(t.description)}</small></span>
      </button>`).join('')}
    </section>`).join('');
  return `<div class="wf-editor">
    <header class="wf-bar">
      <a class="btn icon ghost" href="#/workflows" aria-label="All workflows" data-tip="All workflows" data-tip-side="bottom">${icon('arrow-left', 18)}</a>
      <input class="wf-name" type="text" value="${esc(me.wf.name)}" maxlength="80" aria-label="Workflow name" autocomplete="off" spellcheck="false">
      <label class="switch wf-enabled"><input type="checkbox" role="switch" data-ctl="enabled" aria-label="Enabled" ${me.wf.enabled ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">Enabled</span></label>
      <span class="wf-save subtle" role="status" aria-live="polite"></span>
      <span class="spacer"></span>
      <button type="button" class="btn" data-act="runs" aria-label="Runs" data-tip="Run history" data-tip-side="bottom">${icon('clock', 16)}<span class="wf-lbl">Runs</span></button>
      <button type="button" class="btn primary" data-act="run"></button>
    </header>
    <div class="wf-body">
      <aside class="wf-palette" aria-label="Blocks">
        <div class="wf-pal-top"><h2>Blocks</h2><button type="button" class="btn icon ghost sm" data-act="pal-close" aria-label="Close the block list">${icon('x', 16)}</button></div>
        <p class="wf-pal-hint subtle">Click a block to add it, or drag it onto the canvas.</p>
        ${pal}
      </aside>
      <div class="wf-stage">
        <div class="wf-viewport" tabindex="-1" role="group" aria-label="Workflow canvas. Drag empty space to move around.">
          <svg class="wf-edges" aria-hidden="true" focusable="false">
            <defs>
              <marker id="wf-arr" class="wf-arr" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto"><path d="M1 1.5L9 5L1 8.5Z"/></marker>
              <marker id="wf-arr-sel" class="wf-arr wf-arr-on" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto"><path d="M1 1.5L9 5L1 8.5Z"/></marker>
            </defs>
            <g class="wf-pan"><g class="wf-edge-layer"></g><path class="wf-edge-live" d=""/></g>
          </svg>
          <div class="wf-world" role="group" aria-label="Blocks on the canvas"></div>
        </div>
        <button type="button" class="btn sm wf-pal-toggle" data-act="pal-toggle" aria-expanded="false">${icon('plus', 16)}<span>Add a block</span></button>
        <div class="wf-checks"></div>
        <div class="wf-tools">
          <button type="button" class="btn sm wf-insp-open" data-act="open-insp">${icon('sliders', 16)}<span>Settings</span></button>
          <span class="wf-zoom" role="group" aria-label="Zoom">
            <button type="button" class="btn sm icon" data-act="zoom-out" aria-label="Zoom out" data-tip="Zoom out (or pinch)">${icon('minus', 16)}</button>
            <span class="wf-zoom-val mono" aria-live="polite">100%</span>
            <button type="button" class="btn sm icon" data-act="zoom-in" aria-label="Zoom in" data-tip="Zoom in">${icon('plus', 16)}</button>
          </span>
          <button type="button" class="btn sm" data-act="fit" data-tip="Show every block" data-tip-side="left">${icon('maximize', 16)}<span>Fit</span></button>
        </div>
        <div class="wf-hint" hidden>
          <span class="wf-ic wf-lg" data-tone="accent">${icon('workflow', 20)}</span>
          <b>An empty canvas</b>
          <p>Add a block from the list — start with “${esc((arr(S.list.types).find(t => !t.inputs) || {}).label || 'Every day at…')}”. Then connect the right dot of each block to the left dot of the next.</p>
        </div>
      </div>
      <aside class="wf-inspector" aria-label="Block settings"><div class="wf-insp-body"></div></aside>
    </div>
  </div>`;
}

function buildEditor(my, d) {
  const wf = d.workflow || {};
  const nodes = arr(wf.nodes).map(normalizeNode);
  const ids = new Set(nodes.map(n => n.id));
  const edges = [];
  const seen = new Set();
  for (const e of arr(wf.edges)) {                      // drop what the server could not have meant (the PUT would be refused)
    if (!e || !ids.has(e.from) || !ids.has(e.to) || e.from === e.to) continue;
    const k = edgeKey(e);
    if (seen.has(k)) continue;
    seen.add(k);
    edges.push({ from: e.from, to: e.to });
  }
  const me = E = {
    id: my.id,
    wf: { id: my.id, name: wf.name || 'Untitled workflow', enabled: !!wf.enabled, nodes, edges, created: wf.created, updated: wf.updated },
    runs: arr(d.runs),
    sel: null, pan: { x: 0, y: 0 }, z: 1, w: 0, narrow: false, compact: false, palOpen: false, fitted: false,
    els: new Map(), edgeEls: new Map(), dims: {}, nodeState: new Map(), raf: {}, offs: [],
    checksSig: '', runSig: '', runOpen: new Map(), runBtnHtml: '',
    dirty: false, saving: null, again: false, lastErr: '', lastToast: '', errToast: null, saveState: 'saved', saveHtml: '',
    runBusy: false, polling: false, pollT: 0, suppressClick: false, panAnim: 0, nameAtFocus: '',
    sheet: null, runsSheet: null, dead: false, usedIds: new Set(),
  };
  for (const n of nodes) me.usedIds.add(n.id);
  for (const r of me.runs) for (const st of arr(r.steps)) if (st && st.node) me.usedIds.add(st.node);
  me.queueSave = debounce(() => saveNow(me), SAVE_MS);

  my.root.innerHTML = editorHtml(me);
  const ed = me.ed = $('.wf-editor', my.root);
  me.palette = $('.wf-palette', ed);
  me.stage = $('.wf-stage', ed);
  me.vp = $('.wf-viewport', ed);
  me.world = $('.wf-world', ed);
  me.panG = $('.wf-pan', ed);
  me.edgeLayer = $('.wf-edge-layer', ed);
  me.live = $('.wf-edge-live', ed);
  me.checksEl = $('.wf-checks', ed);
  me.hint = $('.wf-hint', ed);
  me.insp = $('.wf-insp-body', ed);
  me.saveEl = $('.wf-save', ed);
  me.runBtn = $('[data-act=run]', ed);
  me.nameEl = $('.wf-name', ed);

  // top bar
  me.nameEl.addEventListener('focus', () => { me.nameAtFocus = me.wf.name; });
  me.nameEl.addEventListener('input', () => {
    const v = me.nameEl.value.replace(/\s+/g, ' ');
    if (!v.trim()) return;                              // an empty name is never sent
    me.wf.name = v.trim();
    markDirty();
  });
  me.nameEl.addEventListener('change', () => {
    const v = me.nameEl.value.replace(/\s+/g, ' ').trim();
    if (!v) { me.nameEl.value = me.wf.name; return; }
    me.nameEl.value = v;
    if (v !== me.wf.name) { me.wf.name = v; markDirty(); }
  });
  me.nameEl.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); me.nameEl.blur(); }
    else if (e.key === 'Escape') {
      e.preventDefault();
      if (me.wf.name !== me.nameAtFocus) { me.wf.name = me.nameAtFocus; markDirty(); }
      me.nameEl.value = me.nameAtFocus;
      me.nameEl.blur();
    }
  });
  $('[data-ctl=enabled]', ed).addEventListener('change', e => { me.wf.enabled = !!e.target.checked; markDirty(); });

  // clicks everywhere in the editor (buttons carry data-act), the canvas gestures, the palette
  ed.addEventListener('click', onEdClick);
  me.vp.addEventListener('pointerdown', onVpDown);
  me.vp.addEventListener('wheel', onWheel, { passive: false });
  me.palette.addEventListener('pointerdown', onPalDown);
  me.world.addEventListener('focusin', e => {            // Tab onto a block selects it (a click selects on pointer-down)
    const el = e.target;
    if (E === me && el && el.classList && el.classList.contains('wf-node') && el.matches(':focus-visible')) select({ kind: 'node', id: el.dataset.id });
  });
  bindInspector(me.insp, false);

  const onKeyDown = e => onKey(e);
  const onVis = () => { if (!document.hidden && E === me) { refreshDetail(); scheduleDetail(); } };
  const onHide = () => {
    if (!me.dirty || me.dead) return;                   // the tab is closing: send what is pending even if the page dies
    try {
      fetch(`/api/workflows/${enc(me.id)}`, { method: 'PUT', body: JSON.stringify(payloadOf(me)), headers: JSON_H, keepalive: true });
    } catch { /* nothing more to do */ }
  };
  document.addEventListener('keydown', onKeyDown);
  document.addEventListener('visibilitychange', onVis);
  window.addEventListener('pagehide', onHide);
  me.offs.push(() => {
    document.removeEventListener('keydown', onKeyDown);
    document.removeEventListener('visibilitychange', onVis);
    window.removeEventListener('pagehide', onHide);
  });
  me.offs.push(bus.on('channels', () => { if (E === me) afterCatalog(); }));
  if (!channelsCached()) getChannels().catch(() => {});

  // the canvas
  createAllNodes();
  drawEdges();
  applyPan();
  paintRunStates();
  paintRunBtn();
  paintSave();
  refreshChecks();
  paintInspector();
  updateEmptyHint();

  me.ro = new ResizeObserver(entries => { if (E === me && entries[0]) applyLayout(entries[0].contentRect.width); });
  me.ro.observe(ed);
  applyLayout(ed.clientWidth);                          // before the first paint: no flash of the wrong layout
  scheduleDetail();
}

function unmountEditor() {
  const me = E;
  if (!me) return;
  if (me.dirty) { me.queueSave.cancel(); saveNow(me); }   // the PUT outlives the page (it chains after one already in flight)
  me.dead = true;
  clearTimeout(me.pollT);
  me.queueSave.cancel();
  for (const k of Object.keys(me.raf)) cancelAnimationFrame(me.raf[k]);
  if (me.panAnim) cancelAnimationFrame(me.panAnim);
  endGesture();
  if (me.ro) me.ro.disconnect();
  me.offs.forEach(off => { try { off(); } catch { /* ignore */ } });
  if (me.sheet) me.sheet.close();
  if (me.runsSheet) me.runsSheet.close();
  if (me.errToast) me.errToast.close();
  E = null;
}

/** the editor's width decides the layout: ≥1080 everything inline · <1080 the palette is a drawer · <760 the inspector is a sheet */
function applyLayout(w) {
  const me = E;
  if (!me) return;
  w = Math.round(w);
  const narrow = w < NARROW_W, compact = w < COMPACT_W;
  me.ed.classList.toggle('wf-narrow', narrow);
  me.ed.classList.toggle('wf-compact', compact);
  const was = me.compact;
  me.narrow = narrow;
  me.compact = compact;
  me.w = w;
  if (!narrow && me.palOpen) closePalette();
  if (was && !compact && me.sheet) me.sheet.close();
  if (!me.fitted && me.vp.clientWidth > 0) { me.fitted = true; fit(false); }
}

/** the catalog of styles arrived: labels on the canvas and the style list in the inspector */
function afterCatalog() {
  const me = E;
  if (!me) return;
  for (const n of me.wf.nodes) updateNodeEl(n);
  if (!me.insp.contains(document.activeElement)) paintInspector();
}
function afterListRefresh() {
  const me = E;
  if (!me) return;
  // the channels may have changed in Ideation meanwhile; the block types stay as they were when the page opened
  for (const n of me.wf.nodes) updateNodeEl(n);
  refreshChecks();
  if (!me.insp.contains(document.activeElement)) paintInspector();
}

// ── nodes and edges on the canvas ─────────────────────────────────────────────────────────────
function createNodeEl(n) {
  const t = typeOf(n);
  return h(`<div class="wf-node" role="button" tabindex="0" aria-pressed="false" data-id="${esc(n.id)}" data-type="${esc(n.type)}">
    <div class="wf-node-head">
      <span class="wf-ic" data-tone="${toneOf(t.group)}">${icon(t.icon || 'layers', 16)}</span>
      <span class="wf-node-title truncate">${esc(t.label)}</span>
      <span class="wf-node-state"></span>
    </div>
    <div class="wf-node-body"><span class="wf-node-sum subtle truncate"></span><span class="wf-node-extra truncate" hidden></span></div>
    ${t.inputs ? '<span class="wf-port wf-in" aria-hidden="true"></span>' : ''}
    ${t.outputs ? '<span class="wf-port wf-out" aria-hidden="true"></span>' : ''}
  </div>`);
}

function createAllNodes() {
  const me = E;
  const frag = document.createDocumentFragment();
  for (const n of me.wf.nodes) {
    const el = createNodeEl(n);
    me.els.set(n.id, el);
    frag.append(el);
  }
  me.world.append(frag);
  for (const n of me.wf.nodes) { updateNodeEl(n, false); placeNode(n); }
  for (const n of me.wf.nodes) measure(n.id);
}

function placeNode(n) {
  const el = E && E.els.get(n.id);
  if (el) el.style.transform = `translate(${n.x}px, ${n.y}px)`;
}

function measure(id) {
  const el = E && E.els.get(id);
  const hh = el ? el.offsetHeight : 0;
  if (hh) E.dims[id] = hh;
}

/** summary, label and warning look of one block; remeasures it (its height decides where the ports sit) */
function updateNodeEl(n, remeasure = true) {
  const me = E;
  const el = me && me.els.get(n.id);
  if (!el) return;
  const s = summarize(n);
  const sum = $('.wf-node-sum', el), extra = $('.wf-node-extra', el);
  if (sum.textContent !== s.text) sum.textContent = s.text;
  sum.classList.toggle('wf-warn', !!s.warn);
  extra.hidden = !s.extra;
  if (extra.textContent !== (s.extra || '')) extra.textContent = s.extra || '';
  el.setAttribute('aria-label', `${typeOf(n).label}${s.text ? ` — ${s.text}` : ''}${s.extra ? `, ${s.extra}` : ''}`);
  if (remeasure) {
    const before = me.dims[n.id];
    measure(n.id);
    if (before !== me.dims[n.id]) raf('edges', updateEdgePaths);
  }
  // a tooltip with the whole line, only when the line is cut off
  if (s.text && sum.scrollWidth > sum.clientWidth + 1) sum.setAttribute('data-tip', s.text); else sum.removeAttribute('data-tip');
}

function edgeD(e) {
  const a = nodeById(e.from), b = nodeById(e.to);
  if (!a || !b) return '';
  const p = outPos(a), q = inPos(b);
  return bez(p.x, p.y, q.x - PORT_GAP, q.y);
}

function updateEdgePaths() {
  const me = E;
  if (!me) return;
  for (const ref of me.edgeEls.values()) {
    const d = edgeD(ref.edge);
    ref.hit.setAttribute('d', d);
    ref.line.setAttribute('d', d);
  }
}

function drawEdges() {
  const me = E;
  if (!me) return;
  me.edgeLayer.innerHTML = me.wf.edges.map(e => {
    const sel = me.sel && me.sel.kind === 'edge' && me.sel.key === edgeKey(e);
    return `<g class="wf-edge${sel ? ' wf-selected' : ''}" data-key="${esc(edgeKey(e))}"><path class="wf-edge-hit"></path><path class="wf-edge-line" marker-end="url(#${sel ? 'wf-arr-sel' : 'wf-arr'})"></path></g>`;
  }).join('');
  me.edgeEls.clear();
  me.wf.edges.forEach((e, i) => {
    const g = me.edgeLayer.children[i];
    if (g) me.edgeEls.set(edgeKey(e), { g, hit: g.firstElementChild, line: g.lastElementChild, edge: e });
  });
  updateEdgePaths();
}

function updateEmptyHint() {
  if (!E) return;
  E.hint.hidden = E.wf.nodes.length > 0;
  E.ed.classList.toggle('wf-fresh', E.wf.nodes.length < 2);   // the "How it works" panel stays while it is all new
}

/** run fn on the next animation frame, once per key (pointer events arrive faster than frames) */
function raf(key, fn) {
  const me = E;
  if (!me || me.raf[key]) return;
  me.raf[key] = requestAnimationFrame(() => {
    me.raf[key] = 0;
    if (E === me) fn();
  });
}

function applyPan() {
  const me = E;
  if (!me) return;
  const { x, y } = me.pan, z = me.z || 1;
  me.world.style.transform = `translate(${x}px, ${y}px) scale(${z})`;
  me.panG.setAttribute('transform', `translate(${x} ${y}) scale(${z})`);
  me.vp.style.backgroundSize = `${24 * z}px ${24 * z}px`;
  me.vp.style.backgroundPosition = `${x - 12 * z}px ${y - 12 * z}px`;   // the dots sit at multiples of 24 in canvas space
  const lab = me.ed && me.ed.querySelector('.wf-zoom-val');
  if (lab) lab.textContent = `${Math.round(z * 100)}%`;
}
function setPan(x, y) {
  if (!E) return;
  E.pan.x = Math.round(x);
  E.pan.y = Math.round(y);
  applyPan();
}
function cancelPanAnim() {
  if (E && E.panAnim) { cancelAnimationFrame(E.panAnim); E.panAnim = 0; }
}
function animatePan(tx, ty, ms = 240) {
  const me = E;
  if (!me) return;
  cancelPanAnim();
  if (reduced() || ms <= 0) { setPan(tx, ty); return; }
  const x0 = me.pan.x, y0 = me.pan.y, t0 = performance.now();
  const step = now => {
    if (E !== me) return;
    const k = clamp((now - t0) / ms, 0, 1), ease = 1 - Math.pow(1 - k, 3);
    setPan(x0 + (tx - x0) * ease, y0 + (ty - y0) * ease);
    me.panAnim = k < 1 ? requestAnimationFrame(step) : 0;
  };
  me.panAnim = requestAnimationFrame(step);
}

/** zoom by a factor around a point of the viewport (default: its middle), between 35 % and 160 % */
function zoomAt(factor, vx, vy) {
  const me = E;
  if (!me) return;
  cancelPanAnim();
  const z0 = me.z || 1, z1 = clamp(z0 * factor, 0.35, 1.6);
  if (vx == null) { vx = me.vp.clientWidth / 2; vy = me.vp.clientHeight / 2; }
  me.pan.x = Math.round(vx - (vx - me.pan.x) * z1 / z0);
  me.pan.y = Math.round(vy - (vy - me.pan.y) * z1 / z0);
  me.z = z1;
  raf('pan', applyPan);
}

/** frame every block: zoomed out (down to 35 %) when they do not all fit, never zoomed in past 100 % */
function fit(animate = true) {
  const me = E;
  if (!me) return;
  const vw = me.vp.clientWidth, vh = me.vp.clientHeight;
  if (!vw || !vh || !me.wf.nodes.length) return;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const n of me.wf.nodes) {
    x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y);
    x1 = Math.max(x1, n.x + NODE_W); y1 = Math.max(y1, n.y + dimH(n.id));
  }
  const pad = 56, bw = x1 - x0, bh = y1 - y0;
  const z = clamp(Math.min(1, (vw - 2 * pad) / Math.max(bw, 1), (vh - 2 * pad) / Math.max(bh, 1)), 0.6, 1);
  me.z = z;
  let px = (vw - bw * z) / 2 - x0 * z, py = (vh - bh * z) / 2 - y0 * z;
  if (bw * z + 2 * pad > vw) px = pad - x0 * z;
  if (bh * z + 2 * pad > vh) py = pad - y0 * z;
  applyPan();
  animatePan(px, py, animate ? 260 : 0);
}

function revealNode(id) {
  const me = E, n = nodeById(id);
  if (!me || !n) return;
  const vw = me.vp.clientWidth, vh = me.vp.clientHeight;
  select({ kind: 'node', id });
  const z = me.z || 1;
  animatePan(vw / 2 - (n.x + NODE_W / 2) * z, vh / 2 - (n.y + dimH(id) / 2) * z, 260);
}

// ── selection ─────────────────────────────────────────────────────────────────────────────────
function select(sel) {
  const me = E;
  if (!me) return;
  const same = (!sel && !me.sel) || !!(sel && me.sel && sel.kind === me.sel.kind && sel.id === me.sel.id && sel.key === me.sel.key);
  me.sel = sel;
  for (const [id, el] of me.els) {
    const on = !!(sel && sel.kind === 'node' && sel.id === id);
    el.classList.toggle('wf-selected', on);
    el.setAttribute('aria-pressed', String(on));
  }
  for (const [k, ref] of me.edgeEls) {
    const on = !!(sel && sel.kind === 'edge' && sel.key === k);
    ref.g.classList.toggle('wf-selected', on);
    ref.line.setAttribute('marker-end', `url(#${on ? 'wf-arr-sel' : 'wf-arr'})`);
    if (on) me.edgeLayer.append(ref.g);                 // drawn above the other edges
  }
  me.ed.classList.toggle('wf-has-sel', !!sel);
  if (!same) paintInspector();
}

// ── adding, removing, connecting ──────────────────────────────────────────────────────────────
/** at = {x, y} in canvas space (top-left of the block) or null for the middle of what is visible */
function addNode(type, at) {
  const me = E, t = S.typeBy[type];
  if (!me || !t) return null;
  const nodes = me.wf.nodes;
  let x, y;
  if (at) {
    x = snap(at.x); y = snap(at.y);
  } else {
    x = snap((me.vp.clientWidth / 2 - me.pan.x) / (me.z || 1) - NODE_W / 2);
    y = snap((me.vp.clientHeight / 2 - me.pan.y) / (me.z || 1) - DEF_H / 2);
    for (let k = 0; k < 40 && nodes.some(n => Math.abs(n.x - x) < 24 && Math.abs(n.y - y) < 24); k++) { x += 32; y += 32; }   // do not stack
  }
  const node = { id: nextNodeId(nodes, me.usedIds), type, x, y, config: defaultConfig(t) };
  me.usedIds.add(node.id);
  nodes.push(node);
  const el = createNodeEl(node);
  el.classList.add('wf-new');
  el.addEventListener('animationend', () => el.classList.remove('wf-new'), { once: true });
  me.els.set(node.id, el);
  me.world.append(el);
  updateNodeEl(node);
  placeNode(node);
  select({ kind: 'node', id: node.id });
  refreshChecks();
  updateEmptyHint();
  markDirty();
  return node;
}

function removeNode(id, withUndo) {
  const me = E;
  const i = me ? me.wf.nodes.findIndex(n => n.id === id) : -1;
  if (i < 0) return;
  const node = me.wf.nodes[i];
  const label = nodeName(node);
  const gone = me.wf.edges.filter(e => e.from === id || e.to === id);
  me.wf.nodes.splice(i, 1);
  me.wf.edges = me.wf.edges.filter(e => !gone.includes(e));
  const el = me.els.get(id);
  if (el) el.remove();
  me.els.delete(id);
  delete me.dims[id];
  me.nodeState.delete(id);
  if (me.sel && me.sel.kind === 'node' && me.sel.id === id) select(null);
  else if (me.sel && me.sel.kind === 'edge' && !edgeByKey(me.sel.key)) select(null);
  drawEdges();
  refreshChecks();
  updateEmptyHint();
  paintInspector();
  markDirty();
  if (withUndo) {
    ui.toast(`“${label}” deleted`, {
      kind: 'info', timeout: 7000,
      action: { label: 'Undo', fn: () => { if (E === me) restoreNode(node, gone); } },
    });
  }
}

function restoreNode(node, gone) {
  const me = E;
  if (!me || me.wf.nodes.some(n => n.id === node.id)) return;
  me.wf.nodes.push(node);
  const el = createNodeEl(node);
  me.els.set(node.id, el);
  me.world.append(el);
  updateNodeEl(node, false);
  placeNode(node);
  measure(node.id);
  for (const e of gone) {
    if (nodeById(e.from) && nodeById(e.to) && !me.wf.edges.some(x => edgeKey(x) === edgeKey(e)) && checkConnect(e.from, e.to).ok) me.wf.edges.push(e);
  }
  drawEdges();
  select({ kind: 'node', id: node.id });
  paintRunStates();
  refreshChecks();
  updateEmptyHint();
  paintInspector();
  markDirty();
}

function removeEdge(from, to, withUndo) {
  const me = E;
  if (!me) return;
  const e = me.wf.edges.find(x => x.from === from && x.to === to);
  if (!e) return;
  me.wf.edges = me.wf.edges.filter(x => x !== e);
  if (me.sel && me.sel.kind === 'edge' && me.sel.key === edgeKey(e)) me.sel = null;
  drawEdges();
  select(me.sel);
  refreshChecks();
  paintInspector();
  markDirty();
  if (withUndo) {
    ui.toast('Connection removed', {
      kind: 'info', timeout: 6000,
      action: { label: 'Undo', fn: () => { if (E === me) connect(e.from, e.to, true); } },
    });
  }
}

/** draw from→to (refuses with a toast that says why) */
function connect(from, to, quiet) {
  const me = E;
  if (!me) return false;
  const r = checkConnect(from, to);
  if (!r.ok) { if (!quiet) ui.toast(r.reason, { kind: 'warn', timeout: 5000 }); return false; }
  me.wf.edges.push({ from, to });
  drawEdges();
  refreshChecks();
  paintInspector();
  markDirty();
  return true;
}

function deleteSelected() {
  const me = E, s = me && me.sel;
  if (!s) return;
  if (s.kind === 'node') removeNode(s.id, true);
  else {
    const e = edgeByKey(s.key);
    if (e) removeEdge(e.from, e.to, true);
  }
}

// ── the add-a-block drawer (narrow layouts) ───────────────────────────────────────────────────
function togglePalette(open) {
  const me = E;
  if (!me) return;
  me.palOpen = open === undefined ? !me.palOpen : !!open;
  me.palette.classList.toggle('wf-open', me.palOpen);
  const b = $('[data-act=pal-toggle]', me.ed);
  if (b) b.setAttribute('aria-expanded', String(me.palOpen));
}
const closePalette = () => togglePalette(false);

// ── the checks over the canvas ────────────────────────────────────────────────────────────────
function refreshChecks() {
  const me = E;
  if (!me) return;
  const msgs = computeChecks(me.wf);
  const sig = JSON.stringify(msgs);
  if (sig === me.checksSig) return;
  me.checksSig = sig;
  if (!msgs.length) { me.checksEl.innerHTML = ''; return; }
  const shown = msgs.slice(0, 4);
  me.checksEl.innerHTML = `<div class="callout warn" role="status">${icon('alert', 16)}<div class="callout-body">
      <b>${msgs.length === 1 ? 'One thing to fix' : `${msgs.length} things to fix`}</b>
      <ul class="wf-check-list">${shown.map(m => `<li>${m.node
        ? `<button type="button" class="wf-check-link" data-act="reveal" data-node="${esc(m.node)}">${esc(m.text)}</button>`
        : esc(m.text)}</li>`).join('')}${msgs.length > shown.length ? `<li class="subtle">+${msgs.length - shown.length} more</li>` : ''}</ul>
    </div></div>`;
}

// ── pointer gestures: pan · move a block · draw a connection · drag a block in from the palette ──
// One gesture at a time (G). pointermove / pointerup are listened to on window while it lasts, and the pointer is
// captured on the element that was pressed, so the drag keeps working outside the canvas and on touch screens.
function beginGesture(e) {
  G.touch = e.pointerType === 'touch';                   // fingers wobble: a tap may move a few pixels without being a drag
  try { G.el.setPointerCapture(e.pointerId); } catch { /* the element may already be gone */ }
  window.addEventListener('pointermove', onGMove);
  window.addEventListener('pointerup', onGEnd);
  window.addEventListener('pointercancel', onGEnd);
  window.addEventListener('blur', onGBlur);
}

/** the window lost the focus in the middle of a drag (Alt-Tab, a dialog): no pointerup will come — finish it here */
function onGBlur() {
  const g = G;
  if (!g) return;
  endGesture();
  if (E && g.kind === 'node' && g.moved) markDirty();
}

function endGesture() {
  window.removeEventListener('pointermove', onGMove);
  window.removeEventListener('pointerup', onGEnd);
  window.removeEventListener('pointercancel', onGEnd);
  window.removeEventListener('blur', onGBlur);
  const g = G;
  G = null;
  if (!g) return;
  try { if (g.el && g.el.hasPointerCapture && g.el.hasPointerCapture(g.pid)) g.el.releasePointerCapture(g.pid); } catch { /* ignore */ }
  if (g.ghost) g.ghost.remove();
  if (E) {
    E.vp.classList.remove('wf-panning', 'wf-connecting', 'wf-reverse', 'wf-dropping');
    E.live.classList.remove('wf-on');
  }
  if (g.kind === 'node' && g.el) g.el.classList.remove('wf-dragging');
  if (g.kind === 'connect') clearDrop(g);
}

function onVpDown(e) {
  const me = E;
  if (G && me && e.pointerId === G.pid) endGesture();    // the same pointer pressing again: the old gesture never got its pointerup
  if (!me || G) return;
  if (e.pointerType === 'mouse' && e.button !== 0) return;
  if (e.isPrimary === false) return;
  const tgt = e.target;
  if (!tgt || !tgt.closest) return;
  const port = tgt.closest('.wf-port');
  const nodeEl = tgt.closest('.wf-node');
  const edgeEl = tgt.closest('.wf-edge');
  cancelPanAnim();
  if (me.palOpen && me.narrow) closePalette();
  if (nodeEl) {
    const id = nodeEl.dataset.id, n = nodeById(id);
    if (!n) return;
    select({ kind: 'node', id });
    if (port) {                                           // pressing a dot draws a connection: from an output forwards, from an input backwards
      e.preventDefault();
      G = { kind: 'connect', dir: port.classList.contains('wf-in') ? 'in' : 'out', pid: e.pointerId, sx: e.clientX, sy: e.clientY, cx: e.clientX, cy: e.clientY, anchor: id, over: null, ok: null, moved: false, el: port };
    } else {
      G = { kind: 'node', pid: e.pointerId, sx: e.clientX, sy: e.clientY, id, nx: n.x, ny: n.y, moved: false, el: nodeEl };
    }
  } else {
    G = { kind: 'pan', pid: e.pointerId, sx: e.clientX, sy: e.clientY, px: me.pan.x, py: me.pan.y, moved: false, edge: edgeEl ? edgeEl.dataset.key : null, el: me.vp };
  }
  beginGesture(e);
}

function onPalDown(e) {
  const me = E;
  if (G && me && e.pointerId === G.pid) endGesture();
  if (!me || G || me.narrow) return;                    // a drawer is for tapping; dragging is for the inline palette
  if (e.pointerType === 'touch' || (e.pointerType === 'mouse' && e.button !== 0)) return;
  const item = e.target.closest && e.target.closest('.wf-pal-item');
  if (!item) return;
  G = { kind: 'pal', pid: e.pointerId, sx: e.clientX, sy: e.clientY, type: item.dataset.type, moved: false, ghost: null, over: false, el: item };
  beginGesture(e);
}

function onGMove(e) {
  const g = G, me = E;
  if (!g || !me || e.pointerId !== g.pid) return;
  const dx = e.clientX - g.sx, dy = e.clientY - g.sy;
  if (!g.moved) {
    if (Math.hypot(dx, dy) < (g.touch ? 9 : g.kind === 'pal' ? 6 : 4)) return;     // a click is not a drag
    g.moved = true;
    if (g.kind === 'pan') me.vp.classList.add('wf-panning');
    else if (g.kind === 'node') g.el.classList.add('wf-dragging');
    else if (g.kind === 'connect') { me.vp.classList.add('wf-connecting'); me.vp.classList.toggle('wf-reverse', g.dir === 'in'); }
  }
  switch (g.kind) {
    case 'pan':
      me.pan.x = Math.round(g.px + dx);
      me.pan.y = Math.round(g.py + dy);
      raf('pan', applyPan);
      break;
    case 'node': {
      const n = nodeById(g.id);
      if (!n) break;
      const nx = snap(g.nx + dx / (me.z || 1)), ny = snap(g.ny + dy / (me.z || 1));
      if (nx !== n.x || ny !== n.y) {
        n.x = nx; n.y = ny;
        placeNode(n);
        raf('edges', updateEdgePaths);
      }
      break;
    }
    case 'connect':
      g.cx = e.clientX; g.cy = e.clientY;
      raf('conn', updateConnect);
      break;
    case 'pal':
      movePalGhost(g, e);
      break;
    default: break;
  }
}

function onGEnd(e) {
  const g = G, me = E;
  if (!g || e.pointerId !== g.pid) return;
  const cancelled = e.type === 'pointercancel';
  endGesture();
  if (!me || E !== me) return;
  switch (g.kind) {
    case 'pan':
      if (!g.moved && !cancelled) {
        if (g.edge) select({ kind: 'edge', key: g.edge });
        else select(null);
        if (g.edge && me.compact) setTimeout(() => { if (E === me) openInspectorSheet(); }, 80);
      }
      break;
    case 'node':
      if (g.moved) markDirty();
      else if (!cancelled && me.compact) setTimeout(() => { if (E === me) openInspectorSheet(); }, 80);   // after the tap's own click
      break;
    case 'connect': {
      if (cancelled || !g.moved) break;
      const tid = nodeAtPoint(e.clientX, e.clientY);
      if (tid === g.anchor && !g.left) break;           // a press that wobbled on its own dot is not an attempt at a self link
      if (tid) { if (g.dir === 'in') connect(tid, g.anchor); else connect(g.anchor, tid); }
      break;
    }
    case 'pal': {
      if (!g.moved) break;                              // a plain click: the click handler adds the block
      me.suppressClick = true;
      setTimeout(() => { if (E === me) me.suppressClick = false; }, 80);
      if (cancelled) break;
      const r = me.vp.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) break;
      addNode(g.type, { x: (e.clientX - r.left - me.pan.x) / (me.z || 1) - NODE_W / 2,
                        y: (e.clientY - r.top - me.pan.y) / (me.z || 1) - 36 });
      break;
    }
    default: break;
  }
}

/** the block under a screen point (the live line has pointer-events:none, so it never hides one) */
function nodeAtPoint(cx, cy) {
  const el = document.elementFromPoint(cx, cy);
  const nodeEl = el && el.closest ? el.closest('.wf-node') : null;
  return nodeEl && E && E.world.contains(nodeEl) ? nodeEl.dataset.id : null;
}

function clearDrop(g) {
  if (!g || !g.over || !E) return;
  const el = E.els.get(g.over);
  if (el) el.classList.remove('wf-drop-ok', 'wf-drop-bad');
  g.over = null;
  g.ok = null;
}

/** every frame while a connection is being drawn: the live line, and which block would take it */
function updateConnect() {
  const g = G, me = E;
  if (!g || g.kind !== 'connect' || !me) return;
  const anchor = nodeById(g.anchor);
  if (!anchor) return;
  const vr = me.vp.getBoundingClientRect();
  const px = (g.cx - vr.left - me.pan.x) / (me.z || 1), py = (g.cy - vr.top - me.pan.y) / (me.z || 1);   // canvas space
  const hit = nodeAtPoint(g.cx, g.cy);
  if (hit !== g.anchor) g.left = true;                                         // the pointer has been away from the block it started on
  const tid = hit && hit !== g.anchor ? hit : null;                            // ...which is not a target itself
  if (tid !== g.over) {
    clearDrop(g);
    if (tid) {
      g.over = tid;
      g.ok = g.dir === 'in' ? checkConnect(tid, g.anchor) : checkConnect(g.anchor, tid);
      const el = me.els.get(tid);
      if (el) el.classList.add(g.ok.ok ? 'wf-drop-ok' : 'wf-drop-bad');
    }
  }
  const snapTo = g.over && g.ok && g.ok.ok ? nodeById(g.over) : null;          // snap to the dot that would take it
  let d;
  if (g.dir === 'in') {                                                        // from the other block's output to this block's input
    const end = inPos(anchor), from = snapTo ? outPos(snapTo) : null;
    d = bez(from ? from.x + 8 : px, from ? from.y : py, end.x - 8, end.y);
  } else {
    const start = outPos(anchor), to = snapTo ? inPos(snapTo) : null;
    d = bez(start.x, start.y, to ? to.x - 8 : px, to ? to.y : py);
  }
  me.live.setAttribute('d', d);
  me.live.classList.add('wf-on');
}

function movePalGhost(g, e) {
  const me = E;
  if (!me) return;
  if (!g.ghost) {
    const t = S.typeBy[g.type];
    if (!t) return;
    g.ghost = h(`<div class="wf-ghost"><span class="wf-ic" data-tone="${toneOf(t.group)}">${icon(t.icon || 'layers', 16)}</span><b>${esc(t.label)}</b></div>`);
    document.body.append(g.ghost);
  }
  g.ghost.style.transform = `translate(${Math.round(e.clientX + 14)}px, ${Math.round(e.clientY + 14)}px)`;
  const r = me.vp.getBoundingClientRect();
  g.over = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  g.ghost.classList.toggle('wf-over', g.over);
  me.vp.classList.toggle('wf-dropping', g.over);
}

/** the wheel / trackpad scrolls the canvas; a pinch, or Ctrl / ⌘ + wheel, zooms around the pointer */
function onWheel(e) {
  const me = E;
  if (!me) return;
  e.preventDefault();
  if (e.ctrlKey || e.metaKey) {
    const r = me.vp.getBoundingClientRect();
    zoomAt(Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0025)), e.clientX - r.left, e.clientY - r.top);
    return;
  }
  let dx = e.deltaX, dy = e.deltaY;
  if (e.deltaMode === 1) { dx *= 16; dy *= 16; }
  else if (e.deltaMode === 2) { dx *= me.vp.clientWidth; dy *= me.vp.clientHeight; }
  if (e.shiftKey && !dx) { dx = dy; dy = 0; }
  cancelPanAnim();
  me.pan.x = Math.round(me.pan.x - dx);
  me.pan.y = Math.round(me.pan.y - dy);
  raf('pan', applyPan);
}

// ── keyboard ──────────────────────────────────────────────────────────────────────────────────
function onKey(e) {
  const me = E;
  if (!me || e.defaultPrevented || ui.depth() > 0) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const t = e.target;
  if (isTyping(t)) return;
  if (e.key === 'Escape') {
    if (me.palOpen && me.narrow) { e.preventDefault(); closePalette(); }       // the drawer is the top layer while it is open
    else if (me.sel) { e.preventDefault(); select(null); }
    return;
  }
  const onCanvas = t === document.body || me.vp.contains(t);
  if (e.key === 'Delete' || e.key === 'Backspace') {
    // the canvas, the block list and the buttons over the canvas — not a switch in the bar or a chip in the inspector
    if ((onCanvas || me.stage.contains(t) || me.palette.contains(t)) && me.sel) { e.preventDefault(); deleteSelected(); }
    return;
  }
  if (!onCanvas) return;                                          // Enter, Space and the arrows only when the canvas has the focus
  switch (e.key) {
    case 'Enter':
    case ' ': {
      const nodeEl = t.closest ? t.closest('.wf-node') : null;
      if (nodeEl && t === nodeEl) {
        e.preventDefault();
        select({ kind: 'node', id: nodeEl.dataset.id });
        if (me.compact) openInspectorSheet();
      }
      break;
    }
    case 'ArrowLeft':
    case 'ArrowRight':
    case 'ArrowUp':
    case 'ArrowDown': {
      const k = e.shiftKey ? 5 : 1;
      const d = e.key === 'ArrowLeft' ? [-1, 0] : e.key === 'ArrowRight' ? [1, 0] : e.key === 'ArrowUp' ? [0, -1] : [0, 1];
      if (me.sel && me.sel.kind === 'node') {            // nudge the selected block by one grid step (Shift: five)
        const n = selNode();
        if (!n) break;
        e.preventDefault();
        n.x += d[0] * GRID * k; n.y += d[1] * GRID * k;
        placeNode(n);
        raf('edges', updateEdgePaths);
        markDirty();
      } else if (me.vp.contains(t)) {
        e.preventDefault();
        cancelPanAnim();
        setPan(me.pan.x - d[0] * 40 * k, me.pan.y - d[1] * 40 * k);
      }
      break;
    }
    default: break;
  }
}

// ── clicks on anything with data-act, and on the palette ──────────────────────────────────────
function onEdClick(e) {
  const me = E;
  if (!me) return;
  const item = e.target.closest ? e.target.closest('.wf-pal-item') : null;
  if (item && me.palette.contains(item)) {
    if (me.suppressClick) { me.suppressClick = false; return; }
    addNode(item.dataset.type, null);
    if (me.narrow) closePalette();
    return;
  }
  const t = e.target.closest ? e.target.closest('[data-act]') : null;
  if (!t) return;
  switch (t.dataset.act) {
    case 'runs': openRuns(); break;
    case 'run': runNow(); break;
    case 'fit': fit(true); break;
    case 'zoom-in': zoomAt(1.2); break;
    case 'zoom-out': zoomAt(1 / 1.2); break;
    case 'pal-toggle': togglePalette(); break;
    case 'pal-close': closePalette(); break;
    case 'open-insp': openInspectorSheet(); break;
    case 'retry-save': saveNow(me); break;
    case 'reveal': revealNode(t.dataset.node); break;
    case 'del-node': deleteSelected(); if (me.sheet) me.sheet.close(); break;
    case 'del-edge': removeEdge(t.dataset.from, t.dataset.to, true); if (me.sheet) me.sheet.close(); break;
    case 'unlink': removeEdge(t.dataset.from, t.dataset.to, true); break;
    case 'day': toggleDay(+t.dataset.day); break;
    case 'days-preset': setDays(t.dataset.preset === 'weekdays' ? [1, 2, 3, 4, 5] : [1, 2, 3, 4, 5, 6, 7]); break;
    default: break;
  }
}

// ── inspector (the right panel; a bottom sheet on narrow screens) ─────────────────────────────
function bindInspector(box, withClick) {
  box.addEventListener('input', onFieldEvent);
  box.addEventListener('change', onFieldEvent);
  if (withClick) box.addEventListener('click', onEdClick);
}

function paintInspector() {
  const me = E;
  if (!me) return;
  renderInspector(me.insp, 'i');
  if (me.sheet) renderInspector(me.sheet.body, 's');
}

function renderInspector(box, pfx) {
  const me = E, s = me.sel;
  const n = s && s.kind === 'node' ? nodeById(s.id) : null;
  const e = s && s.kind === 'edge' ? edgeByKey(s.key) : null;
  box.innerHTML = n ? nodeInspectorHtml(n, pfx) : e ? edgeInspectorHtml(e) : howHtml();
}

/** compact layouts: the settings of the selected block (or connection) in a bottom sheet */
function openInspectorSheet() {
  const me = E;
  if (!me || !me.compact || me.sheet || !me.sel) return;
  let sh = null;
  sh = ui.sheet({
    title: me.sel.kind === 'edge' ? 'Connection' : 'Block settings',
    side: 'bottom',
    body: '',
    onClose: () => { if (me.sheet === sh) me.sheet = null; },
    initialFocus: () => sh && sh.el,                    // no keyboard popping up on a phone
  });
  me.sheet = sh;
  bindInspector(sh.body, true);
  renderInspector(sh.body, 's');
}

function howHtml() {
  const me = E;
  return `<div class="wf-insp wf-how">
    <header class="wf-insp-head">
      <span class="wf-ic wf-lg" data-tone="accent">${icon('workflow', 18)}</span>
      <div><h2>How it works</h2><p>Blocks run one after another, from the start block.</p></div>
    </header>
    <ol class="wf-how-steps">
      <li><span class="wf-how-n">1</span><div><b>Pick a block</b><p>${me.narrow ? 'Press “Add a block” above the canvas' : 'Choose one from the list on the left'} — click it, or drag it onto the canvas.</p></div></li>
      <li><span class="wf-how-n">2</span><div><b>Connect them</b><p>Drag from the right dot of a block to the left dot of the next one.</p></div></li>
      <li><span class="wf-how-n">3</span><div><b>Let it run</b><p>It starts from the start block on its schedule — or when you press Run now.</p></div></li>
    </ol>
    <p class="wf-how-foot subtle">Click a block to change its settings. Delete or Backspace removes the selected block or connection, Esc lets go of it.</p>
  </div>`;
}

function edgeInspectorHtml(e) {
  const a = nodeById(e.from), b = nodeById(e.to);
  return `<div class="wf-insp">
    <header class="wf-insp-head">
      <span class="wf-ic wf-lg">${icon('link', 18)}</span>
      <div><h2>Connection</h2><p>${esc(nodeName(a))} leads to ${esc(nodeName(b))}.</p></div>
    </header>
    <div class="wf-insp-foot">
      <button type="button" class="btn danger block" data-act="del-edge" data-from="${esc(e.from)}" data-to="${esc(e.to)}">${icon('trash', 16)}<span>Remove connection</span></button>
    </div>
  </div>`;
}

function nodeInspectorHtml(n, pfx) {
  const t = typeOf(n);
  return `<div class="wf-insp">
    <header class="wf-insp-head">
      <span class="wf-ic wf-lg" data-tone="${toneOf(t.group)}">${icon(t.icon || 'layers', 18)}</span>
      <div><h2>${esc(t.label)}</h2><p>${esc(t.description)}</p></div>
    </header>
    ${t.unknown ? `<div class="callout warn">${icon('alert', 16)}<div class="callout-body"><p>Frontier doesn’t know this kind of block, so it can’t be changed here. It stays as it is when you save.</p></div></div>` : ''}
    <div class="wf-fields">${arr(t.fields).map(f => fieldHtml(n, f, pfx)).join('')}</div>
    ${connectionsHtml(n)}
    <div class="wf-insp-foot">
      <button type="button" class="btn danger block" data-act="del-node">${icon('trash', 16)}<span>Delete block</span></button>
    </div>
  </div>`;
}

/** "Comes from" / "Leads to" with the same rules as dragging — for touch screens and the keyboard */
function connectionsHtml(n) {
  const t = typeOf(n), wf = E.wf;
  if (!t.inputs && !t.outputs) return '';
  const chip = (other, from, to) => `<span class="chip wf-conn-chip"><span class="truncate">${esc(nodeName(other))}</span><button type="button" class="x" data-act="unlink" data-from="${esc(from)}" data-to="${esc(to)}" aria-label="Remove the connection between ${esc(nodeName(from === n.id ? n : other))} and ${esc(nodeName(to === n.id ? n : other))}">${icon('x', 12)}</button></span>`;
  const rows = [];
  if (t.inputs) {
    const src = wf.edges.filter(e => e.to === n.id).map(e => nodeById(e.from)).filter(Boolean);
    const opts = wf.nodes.filter(x => x.id !== n.id && checkConnect(x.id, n.id).ok).map(x => `<option value="${esc(x.id)}">${esc(nodeName(x))}</option>`).join('');
    rows.push(`<div class="wf-conn-row"><span class="wf-conn-k">Comes from</span><div class="wf-conn-v">
      ${src.map(o => chip(o, o.id, n.id)).join('') || '<span class="subtle">Nothing yet</span>'}
      ${opts ? `<select class="select" data-act="connect-from" aria-label="Connect a block into this one"><option value="">Connect from…</option>${opts}</select>` : ''}
    </div></div>`);
  }
  if (t.outputs) {
    const dst = wf.edges.filter(e => e.from === n.id).map(e => nodeById(e.to)).filter(Boolean);
    const opts = wf.nodes.filter(x => x.id !== n.id && checkConnect(n.id, x.id).ok).map(x => `<option value="${esc(x.id)}">${esc(nodeName(x))}</option>`).join('');
    rows.push(`<div class="wf-conn-row"><span class="wf-conn-k">Leads to</span><div class="wf-conn-v">
      ${dst.map(o => chip(o, n.id, o.id)).join('') || '<span class="subtle">Nothing yet</span>'}
      ${opts ? `<select class="select" data-act="connect-to" aria-label="Connect this block to another"><option value="">Connect to…</option>${opts}</select>` : ''}
    </div></div>`);
  }
  return `<section class="wf-conn" aria-label="Connections"><h3 class="overline">Connections</h3>${rows.join('')}</section>`;
}

function styleOptionsHtml(cur) {
  const cat = channelsCached();
  const chs = cat ? arr(cat.channels).filter(c => !c.hidden) : [];
  const groups = { production: [], avatar: [], '3d': [] };
  for (const c of chs) {
    const tabs = (c.tabs && c.tabs.length) ? c.tabs : [c.tab || 'production'];
    (groups[tabs.includes('production') ? 'production' : tabs[0]] || groups.production).push(c);
  }
  const lab = c => styleText(c, chs);
  const opt = (value, text) => `<option value="${esc(value)}"${String(value) === cur ? ' selected' : ''}>${esc(text)}</option>`;
  let html = '';
  if (!cur) html += '<option value="" selected disabled hidden>Choose a style…</option>';
  html += opt(`${AI_STYLE}|auto`, '✨ AI Style');
  html += [['production', 'Production'], ['avatar', 'AI Avatar'], ['3d', '3D']]
    .map(([k, label]) => (groups[k].length ? `<optgroup label="${label}">${groups[k].map(c => opt(c.name, lab(c))).join('')}</optgroup>` : '')).join('');
  if (cur && cur !== `${AI_STYLE}|auto` && !html.includes(`value="${esc(cur)}"`)) html += opt(cur, styleLabel(cur) || cur);   // not in the catalog (yet)
  return html;
}

function fieldHtml(n, f, pfx) {
  const id = esc(`wf-${pfx}-${n.id}-${f.key}`), key = esc(f.key);
  const v = (n.config || {})[f.key];
  const hint = f.hint ? `<span class="field-hint">${esc(f.hint)}</span>` : '';
  const label = `<label class="field-label" for="${id}">${esc(f.label)}</label>`;
  const select = html => `<div class="field">${label}<select class="select" id="${id}" data-fk="${key}">${html}</select>${hint}</div>`;
  switch (f.kind) {
    case 'bool':
      return `<div class="field"><label class="switch"><input type="checkbox" role="switch" id="${id}" data-fk="${key}" ${v ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">${esc(f.label)}${f.hint ? `<small>${esc(f.hint)}</small>` : ''}</span></label></div>`;
    case 'textarea':
      return `<div class="field">${label}<textarea class="textarea" id="${id}" data-fk="${key}" rows="5" maxlength="4000">\n${esc(v)}</textarea>${hint}</div>`;
    case 'number':
      return `<div class="field">${label}<input class="input" type="number" inputmode="decimal" id="${id}" data-fk="${key}" value="${esc(v)}"${f.min != null ? ` min="${esc(f.min)}"` : ''}${f.max != null ? ` max="${esc(f.max)}"` : ''} step="${esc(f.step != null ? f.step : 1)}">${hint}</div>`;
    case 'time':
      return `<div class="field">${label}<input class="input" type="time" id="${id}" data-fk="${key}" value="${esc(v)}">${hint}</div>`;
    case 'days': {
      const on = new Set(arr(v).map(Number));
      return `<div class="field" role="group" aria-labelledby="${id}-l"><span class="field-label" id="${id}-l">${esc(f.label)}</span>
        <div class="chips wf-days">${DAYS.map((nm, i) => `<button type="button" class="chip" data-act="day" data-day="${i + 1}" aria-pressed="${on.has(i + 1)}">${nm}</button>`).join('')}</div>
        <div class="wf-days-presets"><button type="button" class="btn xs ghost" data-act="days-preset" data-preset="all">Every day</button><button type="button" class="btn xs ghost" data-act="days-preset" data-preset="weekdays">Mon–Fri</button></div>${hint}</div>`;
    }
    case 'select': {
      const cur = String(v ?? '');
      let opts = arr(f.options).map(o => `<option value="${esc(o.value)}"${String(o.value) === cur ? ' selected' : ''}>${esc(o.label)}</option>`).join('');
      if (cur !== '' && !arr(f.options).some(o => String(o.value) === cur)) opts = `<option value="${esc(cur)}" selected>${esc(cur)}</option>${opts}`;
      return select(opts);
    }
    case 'channel': {
      const chans = arr(S.list && S.list.channels);
      const known = chans.some(c => c.id === v);
      if (!chans.length) {
        return `<div class="field">${label}<select class="select" id="${id}" data-fk="${key}" disabled><option>No channels yet</option></select><span class="field-hint">Add your channel in <a class="link" href="#/ideation">Ideation</a> first — then it shows up here.</span></div>`;
      }
      let opts = '';
      if (!v) opts += '<option value="" selected disabled hidden>Choose a channel…</option>';
      else if (!known) opts += `<option value="${esc(v)}" selected>Unknown channel</option>`;
      opts += chans.map(c => `<option value="${esc(c.id)}"${c.id === v ? ' selected' : ''}>${esc(channelLabel(c))}</option>`).join('');
      return select(opts);
    }
    case 'style':
      return select(styleOptionsHtml(String(v || '')));
    case 'language': {
      const langs = arr(S.list && S.list.languages);
      let opts = `<option value=""${!v ? ' selected' : ''}>The channel’s language</option>`;
      opts += langs.map(l => `<option value="${esc(l)}"${l === v ? ' selected' : ''}>${esc(l)}</option>`).join('');
      if (v && !langs.includes(v)) opts += `<option value="${esc(v)}" selected>${esc(v)}</option>`;
      return select(opts);
    }
    default:   // text, and any kind this file has not met yet
      return `<div class="field">${label}<input class="input" type="text" id="${id}" data-fk="${key}" value="${esc(v)}" maxlength="400" autocomplete="off">${hint}</div>`;
  }
}

/** every edit in the inspector lands here (input and change events from the panel or the sheet) */
function onFieldEvent(e) {
  const me = E;
  if (!me) return;
  const el = e.target;
  if (!el || !el.closest) return;
  const act = el.closest('[data-act]');
  if (act && e.type === 'change' && (act.dataset.act === 'connect-to' || act.dataset.act === 'connect-from')) {
    const n = selNode();
    if (n && act.value) { if (act.dataset.act === 'connect-to') connect(n.id, act.value); else connect(act.value, n.id); }
    return;
  }
  const ctl = el.closest('[data-fk]');
  const n = selNode();
  if (!ctl || !n) return;
  const f = fieldOf(typeOf(n), ctl.dataset.fk);
  if (!f) return;
  let v;
  switch (f.kind) {
    case 'bool':
      if (e.type !== 'change') return;
      v = !!ctl.checked;
      break;
    case 'number': {
      const x = parseFloat(ctl.value);
      if (e.type === 'input') {                         // while typing: only values that are valid as they stand
        if (!Number.isFinite(x) || (f.min != null && x < +f.min) || (f.max != null && x > +f.max)) return;
        v = x;
      } else {                                          // on leaving the field: clamp it and show what was kept
        let y = Number.isFinite(x) ? x : finite(n.config[f.key], finite(defaultOf(f)));
        if (f.min != null) y = Math.max(+f.min, y);
        if (f.max != null) y = Math.min(+f.max, y);
        v = y;
        ctl.value = String(y);
      }
      break;
    }
    case 'time':
      if (!/^\d{2}:\d{2}$/.test(ctl.value)) return;
      v = ctl.value;
      break;
    case 'select':
    case 'channel':
    case 'style':
    case 'language': {
      if (e.type !== 'change') return;
      v = ctl.value;
      if (f.kind === 'select') { const o = arr(f.options).find(x => String(x.value) === v); if (o) v = o.value; }
      break;
    }
    case 'days':
      return;
    default:                                            // text, textarea
      if (e.type !== 'input') return;
      v = ctl.value;
  }
  if (JSON.stringify(n.config[f.key]) === JSON.stringify(v)) return;
  n.config[f.key] = v;
  afterConfig(n);
}

function afterConfig(n) {
  updateNodeEl(n);
  refreshChecks();
  markDirty();
}

const daysFieldOf = n => arr(typeOf(n).fields).find(f => f.kind === 'days') || null;

function paintDays(n) {
  const f = daysFieldOf(n);
  if (!f || !E) return;
  const on = new Set(arr(n.config[f.key]).map(Number));
  for (const box of [E.insp, E.sheet && E.sheet.body]) {
    if (!box) continue;
    for (const b of $$('[data-act=day]', box)) b.setAttribute('aria-pressed', String(on.has(+b.dataset.day)));
  }
}

function toggleDay(day) {
  const n = selNode(), f = n && daysFieldOf(n);
  if (!f) return;
  const cur = new Set(arr(n.config[f.key]).map(Number));
  if (cur.has(day)) {
    if (cur.size <= 1) { ui.toast('Pick at least one day.', { kind: 'info', timeout: 2500 }); return; }
    cur.delete(day);
  } else {
    cur.add(day);
  }
  n.config[f.key] = [...cur].sort((a, b) => a - b);
  paintDays(n);
  afterConfig(n);
}

function setDays(list) {
  const n = selNode(), f = n && daysFieldOf(n);
  if (!f) return;
  n.config[f.key] = list.slice();
  paintDays(n);
  afterConfig(n);
}

// ── saving ────────────────────────────────────────────────────────────────────────────────────
const payloadOf = me => ({ name: me.wf.name, enabled: !!me.wf.enabled, nodes: clone(me.wf.nodes), edges: clone(me.wf.edges) });

function setSave(state) {
  const me = E;
  if (!me) return;
  me.saveState = state;
  paintSave();
}

function paintSave() {
  const me = E;
  if (!me) return;
  const st = me.saveState;
  const html = st === 'saved' ? `${icon('check', 12)}<span>Saved</span>`
    : st === 'saving' ? '<span class="spinner" aria-hidden="true"></span><span>Saving…</span>'
      : `<button type="button" class="wf-save-retry" data-act="retry-save" aria-label="Couldn’t save — retry">${icon('alert', 12)}<span>Couldn’t save — retry</span></button>${me.lastErr ? `<span class="wf-save-msg truncate" data-tip="${esc(me.lastErr)}">${esc(me.lastErr)}</span>` : ''}`;
  if (me.saveHtml !== html) { me.saveHtml = html; me.saveEl.innerHTML = html; }
  me.saveEl.dataset.state = st;
}

/** something changed: show "Saving…" now, send it 700 ms after the last change */
function markDirty() {
  const me = E;
  if (!me) return;
  me.dirty = true;
  if (me.saveState !== 'saving') setSave('saving');
  me.queueSave();
}

/** PUT the whole workflow. Never rejects → true when it was saved. Takes the editor so it also works after leaving the page. */
function saveNow(me = E) {
  if (!me) return Promise.resolve(false);
  if (me.saving) { me.again = true; return me.saving; }
  if (!me.dirty) return Promise.resolve(!me.lastErr);
  me.dirty = false;
  const payload = payloadOf(me);
  if (E === me) setSave('saving');
  const p = (async () => {
    let ok = false;
    try {
      const r = await api(`/api/workflows/${enc(me.id)}`, { method: 'PUT', body: JSON.stringify(payload), headers: JSON_H });
      if (r && r.workflow && r.workflow.updated != null) me.wf.updated = r.workflow.updated;
      me.lastErr = '';
      ok = true;
    } catch (e) {
      me.dirty = true;                                   // the local state stays; the next change (or Retry) sends it again
      me.lastErr = (e && e.message) || 'Couldn’t save';
    }
    me.saving = null;
    if (ok && me.again && me.dirty) { me.again = false; return saveNow(me); }
    me.again = false;
    if (!ok && me.dead) {                                // the page is already gone: nobody sees the indicator, so say it here
      ui.toast(`Your last changes to “${me.wf.name}” weren’t saved`, { kind: 'err', description: me.lastErr });
    } else if (E === me && !me.dead) {
      if (ok) {
        if (me.errToast) { me.errToast.close(); me.errToast = null; }
        me.lastToast = '';
        if (!me.dirty) setSave('saved');
      } else {
        setSave('error');
        if (me.lastErr !== me.lastToast) {
          me.lastToast = me.lastErr;
          if (me.errToast) me.errToast.close();
          me.errToast = ui.toast(me.lastErr, {
            kind: 'err', description: 'Your changes are still here — fix it, or try again.',
            action: { label: 'Retry', fn: () => saveNow(me) },
          });
        }
      }
    }
    return ok;
  })();
  me.saving = p;
  return p;
}

/** wait until everything is on the server → true when it is */
async function flushSave(me = E) {
  if (!me) return true;
  me.queueSave.cancel();
  for (let i = 0; i < 4; i++) {
    if (me.saving) await me.saving;
    if (!me.dirty) return !me.lastErr;
    if (!(await saveNow(me))) return false;
  }
  return !me.dirty;
}

// ── running and the run history ───────────────────────────────────────────────────────────────
const STATE_ICON = {
  running: '<span class="spinner" aria-hidden="true"></span>',
  done: icon('check', 14),
  error: icon('x', 14),
  waiting: icon('hourglass', 14),
  skipped: icon('minus', 14),
};

/** each block shows what the latest run did with it: a badge, and a pulsing outline while it runs */
function paintRunStates() {
  const me = E;
  if (!me) return;
  const latest = me.runs[0];
  const steps = new Map(arr(latest && latest.steps).map(s => [s.node, s]));
  for (const [id, el] of me.els) {
    const s = steps.get(id);
    const sig = s ? `${s.state}|${s.error || s.note || ''}` : '';
    if (me.nodeState.get(id) === sig) continue;
    me.nodeState.set(id, sig);
    const st = s ? s.state : '';
    el.dataset.state = st;
    el.classList.toggle('wf-running', st === 'running');
    const box = $('.wf-node-state', el);
    if (!st) { box.innerHTML = ''; continue; }
    const tip = `${STATE_TEXT[st] || st}${s.error ? ` — ${s.error}` : s.note ? ` — ${s.note}` : ''}`;
    box.innerHTML = `<span class="wf-badge" data-state="${esc(st)}" data-tip="${esc(tip)}">${STATE_ICON[st] || ''}</span>`;
  }
}

function paintRunBtn() {
  const me = E;
  if (!me) return;
  const running = !!(me.runs[0] && me.runs[0].state === 'running');
  const html = running || me.runBusy
    ? '<span class="spinner" aria-hidden="true"></span><span class="wf-lbl">Running…</span>'
    : `${icon('play', 16)}<span class="wf-lbl">Run now</span>`;
  if (me.runBtnHtml !== html) { me.runBtnHtml = html; me.runBtn.innerHTML = html; }
  me.runBtn.disabled = running || me.runBusy;
  me.runBtn.setAttribute('aria-label', running ? 'Running — open the run history to follow or stop it' : 'Run now');
  if (running) me.runBtn.setAttribute('data-tip', 'A run is going — open Runs to follow or stop it');
  else me.runBtn.removeAttribute('data-tip');
}

async function runNow() {
  const me = E;
  if (!me || me.runBusy) return;
  if (me.runs[0] && me.runs[0].state === 'running') { openRuns(); return; }
  me.runBusy = true;
  paintRunBtn();
  try {
    if (!(await flushSave(me))) {                        // a run uses what is on the server
      if (E === me) ui.toast('Not started — the changes couldn’t be saved first.', { kind: 'warn' });
      return;
    }
    const r = await api(`/api/workflows/${enc(me.id)}/run`, { body: {} });
    if (E !== me) return;
    if (r.run) applyRuns([r.run, ...me.runs.filter(x => x.id !== r.run.id)]);
    ui.toast('Running', { kind: 'ok', description: 'Follow it on the canvas, or open the run history.', action: { label: 'Open Runs', fn: () => openRuns() } });
  } catch (err) {
    ui.toast(err.message || 'Couldn’t start it', { kind: err.status === 409 ? 'warn' : 'err' });
    if (err.status === 409 && E === me) refreshDetail();
  } finally {
    me.runBusy = false;
    if (E === me) paintRunBtn();
  }
}

/** a fresh list of runs (newest first) arrived */
function applyRuns(runs) {
  const me = E;
  if (!me) return;
  const prev = me.runs[0];
  me.runs = runs;
  const cur = runs[0];
  if (prev && cur && prev.id === cur.id && prev.state === 'running' && cur.state !== 'running') {
    if (cur.state === 'done') ui.toast('The workflow finished', { kind: 'ok', description: me.wf.name });
    else if (cur.state === 'error') ui.toast('The workflow stopped on an error', { kind: 'err', description: cur.error || me.wf.name, action: { label: 'See why', fn: () => openRuns() } });
    else ui.toast('The run was stopped', { kind: 'info' });
  }
  paintRunStates();
  paintRunBtn();
  paintRuns();
  scheduleDetail();
}

async function refreshDetail() {
  const me = E;
  if (!me || me.polling) return;
  me.polling = true;
  try {
    const d = await api(`/api/workflows/${enc(me.id)}`);
    if (E === me) applyRuns(arr(d.runs));
  } catch { /* keep what is shown; the next poll tries again */ } finally {
    me.polling = false;
  }
}

function scheduleDetail() {
  const me = E;
  if (!me) return;
  clearTimeout(me.pollT);
  const running = !!(me.runs[0] && me.runs[0].state === 'running');
  me.pollT = setTimeout(async () => {
    if (E !== me) return;
    if (!document.hidden) await refreshDetail();
    if (E === me) scheduleDetail();
  }, running ? RUN_FAST : RUN_SLOW);
}

async function stopRun(runId, btn) {
  const me = E;
  if (!me) return;
  if (btn) { btn.disabled = true; btn.classList.add('loading'); }
  try {
    const r = await api(`/api/workflows/runs/${enc(runId)}/stop`, { body: {} });
    if (E !== me) return;
    if (r.run) applyRuns(me.runs.map(x => (x.id === r.run.id ? r.run : x)));
    else refreshDetail();
  } catch (err) {
    ui.toast(err.message || 'Couldn’t stop it', { kind: 'err' });
    if (btn && btn.isConnected) { btn.disabled = false; btn.classList.remove('loading'); }
  }
}

// ── the run history sheet ─────────────────────────────────────────────────────────────────────
function openRuns() {
  const me = E;
  if (!me || me.runsSheet) return;
  let sh = null;
  sh = ui.sheet({
    title: 'Runs', subtitle: me.wf.name, side: 'right', width: 540, body: '',
    onClose: () => { if (me.runsSheet === sh) me.runsSheet = null; },
  });
  me.runsSheet = sh;
  me.runSig = '';
  sh.body.addEventListener('click', onRunsClick);
  paintRuns();
  refreshDetail();                                       // the newest state right away
}

function onRunsClick(e) {
  const me = E;
  const t = e.target.closest ? e.target.closest('[data-act]') : null;
  if (!me || !t) return;
  if (t.dataset.act === 'toggle-run') {
    const id = t.dataset.run, i = me.runs.findIndex(r => r.id === id);
    const open = me.runOpen.has(id) ? me.runOpen.get(id) : i === 0;
    me.runOpen.set(id, !open);
    me.runSig = '';
    paintRuns();
  } else if (t.dataset.act === 'stop-run') {
    stopRun(t.dataset.run, t);
  }
}

function paintRuns() {
  const me = E, sh = me && me.runsSheet;
  if (!sh) return;
  const tick = Math.floor(Date.now() / (me.runs.some(r => r.state === 'running') ? 3000 : 20000));   // the "3 min ago" and the running time move on
  const sig = JSON.stringify([me.runs, [...me.runOpen], tick]);
  if (sig === me.runSig) return;
  me.runSig = sig;
  const body = sh.body, top = body.scrollTop;
  if (!me.runs.length) {
    body.replaceChildren(ui.empty({ icon: 'clock', title: 'No runs yet', text: 'Press Run now to try it, or wait for the schedule — every run shows up here.' }));
    return;
  }
  body.innerHTML = `<div class="wf-runs">${me.runs.map((r, i) => runHtml(r, i)).join('')}</div>`;
  body.scrollTop = top;
}

const triggerText = t => (t === 'schedule' ? 'On schedule' : t === 'manual' || !t ? 'By hand' : String(t).charAt(0).toUpperCase() + String(t).slice(1).replace(/_/g, ' '));

function runHtml(r, i) {
  const me = E;
  const open = me.runOpen.has(r.id) ? me.runOpen.get(r.id) : i === 0;
  const running = r.state === 'running';
  const end = r.finished || (running ? Date.now() / 1000 : 0);
  const dur = r.started && end ? durText(end - r.started) : '';
  const steps = arr(r.steps);
  return `<section class="wf-run${open ? ' wf-open' : ''}">
    <div class="wf-run-head">
      <button type="button" class="wf-run-toggle" data-act="toggle-run" data-run="${esc(r.id)}" aria-expanded="${open}">
        <span class="wf-run-main"><b>${esc(triggerText(r.trigger))}</b><span class="subtle">${esc(fmt.ago(r.started))}${dur ? ` · ${esc(dur)}` : ''}</span></span>
        ${pill(r.state)}
        ${icon('chevron-down', 16)}
      </button>
      ${running ? `<button type="button" class="btn xs danger" data-act="stop-run" data-run="${esc(r.id)}">${icon('stop', 12)}<span>Stop</span></button>` : ''}
    </div>
    ${open ? `<div class="wf-run-body">
      ${r.error ? `<div class="callout err" role="alert">${icon('alert-circle', 16)}<div class="callout-body"><p>${esc(r.error)}</p></div></div>` : ''}
      <ol class="wf-steps">${steps.map(stepHtml).join('') || '<li class="wf-step-none subtle">No steps yet.</li>'}</ol>
    </div>` : ''}
  </section>`;
}

function stepHtml(s) {
  const t = S.typeBy[s.type];
  const dur = s.started && s.finished ? durText(s.finished - s.started) : '';
  return `<li class="wf-step" data-state="${esc(s.state)}">
    <span class="wf-step-ic" aria-hidden="true">${STATE_ICON[s.state] || icon('dot', 14)}</span>
    <div class="wf-step-main">
      <div class="wf-step-top"><b>${esc(t ? t.label : (s.type || 'Step'))}</b>${pill(s.state)}${dur ? `<span class="subtle wf-step-dur">${esc(dur)}</span>` : ''}</div>
      ${s.error ? `<p class="wf-step-err">${esc(s.error)}</p>` : s.note ? `<p class="wf-step-note">${esc(s.note)}</p>` : ''}
      ${outputHtml(s)}
    </div>
  </li>`;
}

/** what a finished step produced — the picked title with its reason, the video's link, … */
function outputHtml(s) {
  const o = s.output;
  if (!o || typeof o !== 'object' || Array.isArray(o)) return '';
  switch (s.type) {
    case 'ideation.scan': {
      const nums = [];
      if (o.ideas != null) nums.push(fmt.plural(o.ideas, 'idea'));
      if (o.added != null) nums.push(`${fmt.num(o.added)} new`);
      return `<p class="wf-out">${o.channel_title ? `<b>${esc(o.channel_title)}</b>` : ''}${nums.length ? ` — ${esc(nums.join(', '))}` : ''}</p>`;
    }
    case 'ideation.pick':
      return `<div class="wf-out wf-out-pick">
        ${o.title ? `<div class="wf-out-title">${esc(o.title)}</div>` : ''}
        ${o.title_en && o.title_en !== o.title ? `<div class="wf-out-en">${esc(o.title_en)}</div>` : ''}
        ${o.why ? `<p class="wf-out-why">${esc(o.why)}</p>` : ''}
      </div>`;
    case 'video.make': {
      const local = o.where === 'local' && o.slug;
      const where = o.where === 'cloud' ? 'Sent to the render farm' : o.where === 'local' ? 'Added to the queue on this computer' : '';
      const link = local
        ? `<a class="link" href="#/progress/${enc(o.slug)}">Watch it render</a>`
        : '<a class="link" href="#/ideation">Open Ideation</a>';
      return `<div class="wf-out">${o.title ? `<div class="wf-out-title">${esc(o.title)}</div>` : ''}<p class="wf-out-meta">${where ? `${esc(where)} · ` : ''}${link}</p></div>`;
    }
    default: {
      const bits = Object.entries(o).filter(([, v]) => ['string', 'number', 'boolean'].includes(typeof v)).slice(0, 4);
      return bits.length ? `<p class="wf-out">${bits.map(([k, v]) => `<span class="wf-out-kv"><span class="subtle">${esc(k)}</span> ${esc(v)}</span>`).join(' ')}</p>` : '';
    }
  }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// PAGE MODULE
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function mount(root, route) {
  const id = route && route.params && route.params[0];
  if (id) mountEditor(root, id);
  else mountList(root);
}

function teardown() {
  const v = V;
  if (!v) return;
  if (v.kind === 'editor') unmountEditor();
  else if (v.off) v.off();
  V = null;
}

export default {
  id: 'workflows',
  title: 'Workflows',
  icon: 'workflow',
  render(root, route) {
    teardown();
    mount(root, route);
    return () => teardown();
  },
  /** same page, new params (list ⇄ editor, or another workflow) */
  update(route) {
    const root = V && V.root;
    if (!root) return;
    teardown();
    mount(root, route);
  },
};
