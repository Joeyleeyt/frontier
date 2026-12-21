// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · shell.js (foundation)
// Floating sidebar (nav, badges, recent projects, balances, links, version, credits),
// mobile top bar + drawer, ⌘K palette, keyboard shortcuts, job-done notifications, tab title.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, bus, router, ui, fmt, icon, ring, platform, notify, VERSION, ApiError, kbd, copyText } from './core.js';
import { getChannels, getJobs, getBalances, poll, baseMissing, posterUrl } from './data.js';

const NAV = [
  { id: 'home', label: 'Home', icon: 'home', path: '/' },
  { id: 'ideation', label: 'Ideation', icon: 'bulb', path: '/ideation' },
  { id: 'workflows', label: 'Workflows', icon: 'workflow', path: '/workflows' },
  { id: 'styles', label: 'Styles', icon: 'styles', path: '/styles' },
  { id: 'makestyle', label: 'Make a style', icon: 'wand', path: '/makestyle' },
  { id: 'translate', label: 'Translate a channel', icon: 'globe', path: '/translate' },
  { id: 'avatars', label: 'AI Avatars', icon: 'avatar', path: '/avatars' },
  { id: 'mystery', label: 'Mystery Engine', icon: 'search', path: '/mystery' },
  { id: 'shorts', label: 'Short-form', icon: 'zap', path: '/shorts' },
  { id: 'voices', label: 'Voices', icon: 'voice', path: '/voices' },
  { id: 'brands', label: 'Brand Profiles', icon: 'brand', path: '/brands' },
  { id: 'logointro', label: 'Logo intro', icon: 'sparkles', path: '/logointro' },
  { id: 'models', label: 'Models & Keys', icon: 'model', path: '/models', dot: true },
  { group: 'Library' },
  { id: 'projects', label: 'All Projects', icon: 'folder', path: '/projects' },
  { id: 'progress', label: 'In Progress', icon: 'clock', path: '/progress', badge: true },
  { id: 'cloud', label: 'Cloud Render', icon: 'cloud', path: '/cloud' },
  { id: 'desk', label: 'Upload desk', icon: 'upload', path: '/desk' },
  { group: 'Business' },
  { id: 'products', label: 'Products', icon: 'box', path: '/products' },
  { id: 'spending', label: 'Spending', icon: 'wallet', path: '/spending' },
];
const LEARN = { id: 'learn', label: 'Learn & help', icon: 'book', path: '/learn' };
const UPDATES_URL = 'https://whop.com/frontierhq/frontier-access/';
const ROBIN_URL = 'https://x.com/primalrobin';
const BAL_EVERY = 5 * 60 * 1000;
const enc = s => encodeURIComponent(s);
const root = document.documentElement;
const mq = {
  mobile: matchMedia('(max-width: 759.98px)'),
  mid: matchMedia('(min-width: 760px) and (max-width: 1099.98px)'),
};

const S = {
  mounted: false, jobs: null, channels: null, queue: null, count: 0,
  doneFlash: null, doneTimer: 0, favicon: '', balUnavailable: false, balError: null,
  offlineToast: null, recentSig: '', gPending: 0, pal: null,
};

// ── small helpers ─────────────────────────────────────────────────────────────────────────────
const cleanTitle = t => String(t || '').replace(/^✂\s*/, '');
function splitLabel(l) {
  l = String(l || '');
  const i = l.indexOf(' — ');
  return i > 0 ? [l.slice(0, i), l.slice(i + 3)] : [l, ''];
}
function mode() { return mq.mobile.matches ? 'mobile' : mq.mid.matches ? 'mid' : 'wide'; }
function logoFallback(img, html) {
  const fail = () => { const s = h(html); img.replaceWith(s); };
  img.addEventListener('error', fail, { once: true });
  if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) fail();
}
async function withDraft(fn) {
  try { const m = await import('./draft.js'); return await fn(m); } catch { return undefined; }
}
/** go home, then run fn once the home page has rendered */
function afterHome(fn) {
  if (router.current().name === 'home' && document.querySelector('.view[data-page="home"]')) { setTimeout(fn, 0); return; }
  let done = false;
  const off = bus.on('route', r => {
    if (r.name !== 'home' || done) return;
    done = true; off(); clearTimeout(t);
    setTimeout(fn, 30);
  });
  const t = setTimeout(() => { if (!done) off(); }, 8000);
  router.go('/');
}

// ── markup ────────────────────────────────────────────────────────────────────────────────────
function navItemHtml(n) {
  return `<a class="nav-item" href="#${n.path}" data-nav="${n.id}" data-tip="${esc(n.label)}" data-tip-side="right" data-tip-when="rail">
    ${icon(n.icon, 18)}<span class="nav-label">${esc(n.label)}</span>
    ${n.dot ? '<span class="nav-dot" hidden></span><span class="sr-only nav-dot-sr" hidden> — a key is missing</span>' : ''}
    ${n.badge ? '<span class="nav-badge" hidden>0</span>' : ''}
  </a>`;
}
function sidebarHtml() {
  const nav = NAV.map(n => n.group ? `<div class="nav-group overline" role="presentation">${esc(n.group)}</div>` : navItemHtml(n)).join('');
  const recentOpen = ls.raw('fs.sbRecent', '1') !== '0';
  return `<div class="sb-inner">
    <div class="sb-top">
      <a class="sb-logo" href="#/" aria-label="Frontier — Home">
        <img class="sb-full" src="/brand/frontier.png" alt="Frontier" width="95" height="24" decoding="async">
        <img class="sb-mark" src="/brand/frontier.png" alt="" aria-hidden="true" width="28" height="28" decoding="async">
      </a>
      <span class="sb-ver" title="Frontier ${esc(VERSION)}">${esc(VERSION)}</span>
      <button type="button" class="btn icon ghost sm sb-collapse" aria-label="Collapse sidebar" aria-controls="sidebar" data-tip-side="right">${icon('sidebar', 18)}</button>
    </div>
    <nav class="sb-nav" aria-label="Main">${nav}</nav>
    <div class="sb-sep" role="presentation"></div>
    <section class="sb-recent" aria-label="Recent projects">
      <button type="button" class="sb-recent-head" aria-expanded="${recentOpen}" aria-controls="sbRecentList"><span>Recent Projects</span>${icon('chevron-right', 16)}</button>
      <div class="sb-recent-list" id="sbRecentList" ${recentOpen ? '' : 'hidden'}>
        <div class="sb-lines" style="padding:6px 10px">${'<div class="skeleton sk-line" style="width:80%;margin:7px 0"></div>'.repeat(3)}</div>
      </div>
    </section>
    <div class="sb-spacer"></div>
    <section class="bal-card" aria-label="Balances">
      <div class="bal-head">
        <a href="#/spending" data-tip="Every provider in detail on Spending">Balances</a>
        <button type="button" class="bal-refresh" aria-label="Refresh balances" data-tip="Refresh">${icon('refresh', 14)}</button>
      </div>
      <dl class="bal-rows"><div class="sk-lines" style="grid-column:1/-1;gap:8px;padding:4px 0">${'<div class="skeleton sk-line" style="height:10px"></div>'.repeat(3)}</div></dl>
    </section>
    <a class="bal-rail" href="#/spending" aria-label="Balances" data-tip="Balances" data-tip-side="right">${icon('dollar', 18)}<span class="nav-dot" hidden></span></a>
    <nav class="sb-links" aria-label="Help">
      <a class="sb-link" href="#/learn" data-nav="learn" data-tip="Learn & help" data-tip-side="right" data-tip-when="rail">${icon('book', 16)}<span>Learn & help</span></a>
      <button type="button" class="sb-link" data-act="ask" data-tip="Ask Claude Code" data-tip-side="right" data-tip-when="rail">${icon('terminal', 16)}<span>Ask Claude Code</span></button>
      <a class="sb-link" href="${UPDATES_URL}" target="_blank" rel="noopener" data-tip="Get updates" data-tip-side="right" data-tip-when="rail">${icon('download', 16)}<span>Get updates</span><span class="ext">${icon('arrow-up-right', 12)}</span></a>
    </nav>
    <div class="sb-version">
      <div class="row1"><b>Frontier</b><span class="sb-ver">${esc(VERSION)}</span><span class="sb-conn ok"><i></i><span>Running</span></span></div>
      <div class="sb-where">On this ${platform.isMac ? 'Mac' : platform.isWindows ? 'PC' : 'computer'} · <span class="mono">${esc(location.host || '127.0.0.1')}</span></div>
    </div>
    <div class="sb-credits">
      <a href="${ROBIN_URL}" target="_blank" rel="noopener">made by Primal Robin</a>
    </div>
  </div>`;
}
function topbarHtml() {
  return `<button type="button" class="btn icon ghost tb-menu" aria-label="Open the menu" aria-controls="sidebar" aria-expanded="false">${icon('menu', 20)}</button>
    <a class="tb-logo" href="#/" aria-label="Frontier — Home"><img src="/brand/frontier.png" alt="Frontier" width="87" height="22"></a>
    <div class="tb-right">
      <a class="tb-progress" href="#/progress" hidden aria-label="In progress"><span class="nav-badge">0</span><span class="tb-pct mono"></span></a>
      <button type="button" class="btn icon ghost" data-act="palette" aria-label="Search and commands">${icon('search', 20)}</button>
    </div>`;
}

// ── sidebar modes: full (≥1100), icon rail (760–1099 or collapsed), drawer (<760) ─────────────
function applyMode() {
  const m = mode();
  root.dataset.sb = m;
  if (m === 'wide') root.classList.remove('sb-open');
  const open = root.classList.contains('sb-open');
  const collapsed = ls.raw('fs.sb') === '1';
  root.classList.toggle('rail', m === 'wide' ? collapsed : m === 'mid' ? !open : false);
  const rail = root.classList.contains('rail');
  const btn = $('#sidebar .sb-collapse');
  if (btn) {
    const label = m === 'mobile' ? 'Close the menu' : rail ? 'Expand sidebar' : (m === 'mid' ? 'Close sidebar' : 'Collapse sidebar');
    btn.setAttribute('aria-label', label);
    btn.setAttribute('aria-expanded', rail || (m === 'mobile' && !open) ? 'false' : 'true');
    btn.dataset.tip = `${label} · ${platform.combo('mod+B')}`;
    btn.innerHTML = icon(m === 'mobile' ? 'x' : 'sidebar', 18);
  }
  const sb = $('#sidebar');
  if (sb) sb.inert = m === 'mobile' && !open;
  const tb = $('#topbar .tb-menu');
  if (tb) tb.setAttribute('aria-expanded', open ? 'true' : 'false');
}
function setDrawer(open) {
  const was = root.classList.contains('sb-open');
  if (mode() === 'wide') return;
  root.classList.toggle('sb-open', !!open);
  applyMode();
  if (open && !was) {
    setTimeout(() => {
      const cur = $('#sidebar .nav-item[aria-current=page]') || $('#sidebar .nav-item');
      if (cur) cur.focus({ preventScroll: true });
    }, 60);
  } else if (!open && was && mode() === 'mobile') {
    const b = $('#topbar .tb-menu');
    if (b) b.focus({ preventScroll: true });
  }
}
/** ⌘/Ctrl+B, [ and the collapse button (extra export) */
export function toggleSidebar() {
  const m = mode();
  if (m === 'wide') {
    ls.setRaw('fs.sb', ls.raw('fs.sb') === '1' ? '0' : '1');
    applyMode();
  } else setDrawer(!root.classList.contains('sb-open'));
}

// ── badges, recent projects, title, favicon ───────────────────────────────────────────────────
function setBadge(count) {
  const prevCount = S.count;
  S.count = count;
  for (const b of $$('#sidebar .nav-badge, #topbar .nav-badge')) {
    b.textContent = String(count);
    b.hidden = count < 1;
    b.setAttribute('aria-label', `${count} in progress`);
    if (count !== prevCount && count > 0) { b.classList.remove('pop'); void b.offsetWidth; b.classList.add('pop'); }
  }
  const tp = $('#topbar .tb-progress');
  if (tp) {
    tp.hidden = count < 1;
    const run = titleJob(S.queue) || (S.queue && S.queue.running);
    const pct = $('.tb-pct', tp);
    if (pct) pct.textContent = run ? fmt.pct(run.progress || 0) : 'queued';
  }
}

function renderRecent() {
  const list = $('#sbRecentList');
  if (!list) return;
  const q = S.queue;
  const allLive = q ? [...q.active.filter(j => !j.external), ...q.active.filter(j => j.external), ...q.queued] : [];
  const live = allLive.slice(0, 3);
  const more = allLive.length - live.length;
  const liveSlugs = new Set(allLive.map(j => j.slug));
  const done = S.jobs ? S.jobs.jobs.filter(j => !liveSlugs.has(j.slug)).slice(0, 5) : null;
  const sig = live.map(j => j.slug + ':' + j.state).join('|') + `+${more}#` + (done ? done.map(j => j.slug).join('|') : 'loading');
  if (sig === S.recentSig) {                                  // same rows → only refresh the rings
    for (const j of live) {
      const row = list.querySelector(`[data-slug="${CSS.escape(j.slug)}"]`);
      if (!row || j.state !== 'running') continue;
      const p = Math.max(0, Math.min(1, j.progress || 0));
      const val = row.querySelector('.ring .val');
      if (val) {
        const c = parseFloat(val.getAttribute('stroke-dasharray')) || 0;
        val.setAttribute('stroke-dashoffset', (c * (1 - p)).toFixed(2));
      }
      const pct = row.querySelector('.pct');
      if (pct) pct.textContent = fmt.pct(p);
    }
    return;
  }
  S.recentSig = sig;
  if (!done && !live.length) return;                           // still loading: keep the skeleton
  const rows = [];
  for (const j of live) {
    const running = j.state === 'running';
    rows.push(`<a class="sb-recent-row" href="#/progress/${enc(j.slug)}" data-slug="${esc(j.slug)}" title="${esc(cleanTitle(j.title))}">
      ${running ? ring(j.progress || 0, 16) : `<span style="color:var(--text-3);display:grid;place-items:center;width:16px">${icon('hourglass', 14)}</span>`}
      <span class="truncate">${esc(j.title || j.slug)}</span>
      ${running ? `<span class="pct">${fmt.pct(j.progress || 0)}</span>` : '<span class="q">Queued</span>'}
    </a>`);
  }
  if (more > 0) {
    rows.push(`<a class="sb-recent-row" href="#/progress"><span style="color:var(--text-3);display:grid;place-items:center;width:16px">${icon('more', 14)}</span><span class="truncate">${more} more in progress</span></a>`);
  }
  for (const j of done || []) {
    rows.push(`<a class="sb-recent-row" href="#/projects/${enc(j.slug)}" data-slug="${esc(j.slug)}" title="${esc(j.title || j.slug)}">
      <img class="sb-thumb" src="${esc(j.poster)}" alt="" loading="lazy" decoding="async">
      <span class="truncate">${esc(j.title || j.slug)}</span>
    </a>`);
  }
  list.innerHTML = rows.length ? rows.join('') : '<div class="sb-recent-empty">Your videos will show up here.</div>';
  for (const img of $$('img.sb-thumb', list)) img.addEventListener('error', () => { img.style.visibility = 'hidden'; }, { once: true });
}

function faviconHref(dot) {
  const d = dot ? `<circle cx="25" cy="25" r="6" fill="${dot}" stroke="#0B0B0D" stroke-width="2.5"/>` : '';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFC94D"/><stop offset="1" stop-color="#FF8A1F"/></linearGradient></defs><path d="M4 5 L23.5 16 L4 27" fill="none" stroke="url(#g)" stroke-width="6.5" stroke-linejoin="miter"/>${d}</svg>`;
  return 'data:image/svg+xml,' + encodeURIComponent(svg);
}
function setFavicon(state) {
  if (S.favicon === state) return;
  S.favicon = state;
  const color = { run: '#6AA8FF', done: '#3DD68C', err: '#FF6369' }[state] || '';
  let link = document.getElementById('favicon');
  if (!link) { link = h('<link rel="icon" id="favicon">'); document.head.append(link); }
  link.href = faviconHref(color);
}
/** the job the tab title follows: this app's render, else an external run that is visibly moving (stale CLI
    runs that sit at 0 % for days must not hold the title) */
function titleJob(q) {
  if (!q) return null;
  return q.active.find(j => !j.external)
    || q.active.find(j => j.external && (j.progress || 0) > 0 && (j.elapsed || 0) < 12 * 3600) || null;
}
function updateTitle() {
  const r = router.current();
  if (r.name === 'progress' && r.params[0]) {                 // the job theatre owns the tab title
    setFavicon(titleJob(S.queue) ? 'run' : 'idle');
    return;
  }
  const run = titleJob(S.queue);
  if (run) {
    document.title = `(${fmt.pct(run.progress || 0)}) ${cleanTitle(run.title)} — Frontier`;
    setFavicon('run');
    return;
  }
  if (S.doneFlash) {
    document.title = S.doneFlash.state === 'error' ? `✕ Failed — ${S.doneFlash.title}` : `✓ Done — ${S.doneFlash.title}`;
    setFavicon(S.doneFlash.state === 'error' ? 'err' : 'done');
    return;
  }
  document.title = `${router.title()} — Frontier`;
  setFavicon('idle');
}
function armDoneClear() {
  clearTimeout(S.doneTimer);
  if (!S.doneFlash || document.hidden) return;
  S.doneTimer = setTimeout(() => { S.doneFlash = null; updateTitle(); }, 20000);
}

// ── models dot (caps.base) ────────────────────────────────────────────────────────────────────
function renderModelsDot() {
  const miss = baseMissing(S.channels);
  const item = $('#sidebar .nav-item[data-nav="models"]');
  if (!item) return;
  const dot = $('.nav-dot', item), sr = $('.nav-dot-sr', item);
  dot.hidden = !miss.length;
  if (sr) sr.hidden = !miss.length;
  if (miss.length) dot.dataset.tip = miss.map(m => m.why || `${m.key}: not set up`).join('\n');
  else delete dot.dataset.tip;
}

// ── balances card ─────────────────────────────────────────────────────────────────────────────
function balValue(r) {
  if (r.text) return String(r.text);
  if (r.state === 'error') return 'error';
  if (typeof r.amount === 'number' && isFinite(r.amount)) {
    if (r.unit === 'usd') return fmt.usd(r.amount);
    if (r.unit === 'credits') return fmt.credits(r.amount);
    if (r.unit === 'chars') return `${fmt.num(r.amount)} chars`;
    if (r.unit === 'bytes') return fmt.bytes(r.amount);
    return fmt.num(r.amount);
  }
  return r.state === 'info' ? 'key set' : '—';
}
function renderBalances(data) {
  const card = $('#sidebar .bal-card'), railBtn = $('#sidebar .bal-rail');
  if (!card) return;
  card.hidden = S.balUnavailable;
  if (railBtn) railBtn.hidden = S.balUnavailable;
  if (S.balUnavailable) return;
  const dl = $('.bal-rows', card);
  if (S.balError && !data) {
    dl.innerHTML = `<div class="bal-note" style="grid-column:1/-1">Couldn’t load balances. ${esc(S.balError)}</div>`;
    return;
  }
  if (!data) return;
  const rows = (data.rows || []).filter(r => r && r.state !== 'nokey'
    && !(r.state === 'info' && (r.amount === null || r.amount === undefined)));
  if (!rows.length) {
    dl.innerHTML = '<div class="bal-note" style="grid-column:1/-1">No provider keys yet. <a class="link" href="#/models">Add your keys</a></div>';
  } else {
    dl.innerHTML = rows.map(r => {
      const low = r.state === 'low' || r.state === 'empty';
      const cls = low ? 'low' : r.state === 'error' ? 'error' : r.state === 'info' ? 'info' : '';
      const tip = low ? (r.why || r.sub || 'Running low — top up soon')
        : r.state === 'error' ? (r.why || 'Could not read this balance')
          : (r.sub || '');
      const flag = low || r.state === 'error' ? icon('alert', 12) : '';
      return `<dt title="${esc(r.label)}">${esc(r.label)}</dt><dd class="${cls}"${tip ? ` data-tip="${esc(tip)}" data-tip-side="right"` : ''}>${flag}<span>${esc(balValue(r))}</span>${low ? '<span class="sr-only"> (low)</span>' : r.state === 'error' ? '<span class="sr-only"> (error)</span>' : ''}</dd>`;
    }).join('');
  }
  // the rail button carries the same numbers as a tooltip
  if (railBtn) {
    const anyLow = rows.some(r => r.state === 'low' || r.state === 'empty');
    const dot = $('.nav-dot', railBtn);
    if (dot) dot.hidden = !anyLow;
    railBtn.dataset.tip = rows.length
      ? 'Balances\n' + rows.map(r => `${r.label}: ${balValue(r)}${r.state === 'low' || r.state === 'empty' ? ' (low)' : ''}`).join('\n')
      : 'Balances — no provider keys yet';
  }
  const ref = $('.bal-refresh', card);
  if (ref && data.at) {
    const at = typeof data.at === 'number' ? data.at : Date.parse(data.at) / 1000;
    if (isFinite(at)) ref.dataset.tip = `Refresh · updated ${fmt.ago(at)}`;
  }
}
/** refresh balances (extra export). fresh=true bypasses the server's 60 s cache */
export async function refreshBalances(fresh = false, announce = false) {
  try {
    await getBalances(fresh);
    S.balError = null;
    if (announce) ui.toast('Balances refreshed', { kind: 'ok', timeout: 1600 });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) S.balUnavailable = true;
    else S.balError = e.message || String(e);
    renderBalances(null);
    if (announce) ui.toast('Couldn’t refresh balances', { kind: 'warn', description: e.message || String(e) });
  }
}

// ── connection ────────────────────────────────────────────────────────────────────────────────
function setConn(ok) {
  const c = $('#sidebar .sb-conn');
  if (c) {
    c.classList.toggle('ok', ok);
    c.classList.toggle('bad', !ok);
    $('span', c).textContent = ok ? 'Running' : 'Not answering';
  }
}

// ── palette (⌘K) ──────────────────────────────────────────────────────────────────────────────
function fuzzy(q, text) {
  const t = String(text || '').toLowerCase();
  if (!q) return { score: 0, hits: [] };
  const idx = t.indexOf(q);
  if (idx >= 0) {
    const wordStart = idx === 0 || /[\s\-—·/_(]/.test(t[idx - 1]);
    return { score: 200 - idx + (wordStart ? 80 : 0) + (idx === 0 ? 40 : 0), hits: Array.from({ length: q.length }, (_, i) => idx + i) };
  }
  let qi = 0, score = 0, last = -2;
  const hits = [];
  for (let i = 0; i < t.length && qi < q.length; i++) {
    if (t[i] === q[qi]) {
      hits.push(i);
      score += (i === last + 1 ? 6 : 1) + (i === 0 || /[\s\-—·/_(]/.test(t[i - 1]) ? 5 : 0);
      last = i; qi++;
    }
  }
  return qi === q.length ? { score, hits } : null;
}
function highlight(text, hits) {
  if (!hits || !hits.length) return esc(text);
  const set = new Set(hits);
  let out = '', open = false;
  String(text).split('').forEach((ch, i) => {              // code units, like the indexOf() that made the hits
    const on = set.has(i);
    if (on && !open) { out += '<mark>'; open = true; }
    if (!on && open) { out += '</mark>'; open = false; }
    out += esc(ch);
  });
  return out + (open ? '</mark>' : '');
}
async function newVideo(tab) {
  const ok = await withDraft(m => { if (typeof m.setStudio === 'function') { m.setStudio(tab); return true; } return false; });
  if (!ok) ls.setRaw('fr.tab', tab);
  afterHome(() => bus.emit('focus-composer'));
}
async function pickStyle(name, auto) {
  const set = () => withDraft(m => { if (typeof m.setStyle === 'function') { m.setStyle(name, auto === undefined ? {} : { auto }); return true; } return false; });
  await set();
  afterHome(async () => { bus.emit('pick-style', name); if (auto !== undefined) await set(); });
}
function toggleMute() {
  const on = !notify.muted();
  notify.setMuted(on);
  ui.toast(on ? 'Chime muted' : 'Chime on', { kind: 'info', timeout: 1600 });
  if (!on) notify.chime();
}
function paletteItems() {
  const items = [];
  const add = (group, it) => items.push({ group, ...it });
  add('Create', { id: 'new-production', label: 'New video', sub: 'Frontier Production', icon: 'plus', keywords: 'create make production documentary title', run: () => newVideo('production') });
  add('Create', { id: 'new-avatar', label: 'New AI avatar video', sub: 'AI Avatar', icon: 'avatar', keywords: 'presenter avatar create', run: () => newVideo('avatar') });
  add('Create', { id: 'new-3d', label: 'New 3D video', sub: 'Frontier 3D', icon: 'cube', keywords: '3d game create', run: () => newVideo('3d') });
  add('Create', { id: 'new-translate', label: 'Translate a channel', sub: 'Any channel, rebuilt in another language', icon: 'globe', keywords: 'translate channel clone copy language localize dub foreign another country', run: () => router.go('/translate') });
  add('Create', { id: 'new-shorts', label: 'Make short-form videos', sub: 'Short-form', icon: 'zap', keywords: 'shorts tiktok reels ad ads ugc sell product vertical 9:16 create new niche topic avatar character value tips', run: () => router.go('/shorts') });
  for (const n of [...NAV.filter(x => x.id), LEARN]) {
    add('Go to', { id: 'go-' + n.id, label: n.label, icon: n.icon, keywords: 'go page open ' + n.id, run: () => router.go(n.path) });
  }
  const chs = (S.channels && S.channels.channels) || [];
  const ai = chs.find(c => c.auto_style);
  if (ai) add('Styles', { id: 'style-ai', label: '✨ AI Style', sub: 'A new look for every title', icon: 'sparkles', keywords: `ai style auto look ${ai.name}`, run: () => pickStyle(ai.name, true) });
  for (const c of chs) {
    const [name, sub] = splitLabel(c.label || c.name);
    add('Styles', {
      id: 'style-' + c.name, label: name, sub: sub || c.tagline || '', icon: 'styles',
      thumb: c.reference ? posterUrl(c.name) : null,
      keywords: `${c.name} ${c.tagline || ''} ${c.language || ''} style look`,
      run: () => pickStyle(c.name, c.auto_style ? false : undefined),
    });
  }
  if (!S.channels) add('Styles', { id: 'style-loading', label: 'Loading styles…', icon: 'styles', disabled: true, run() {} });
  const q = S.queue;
  for (const j of (q && q.active) || []) {
    add('Recent projects', { id: 'run-' + j.slug, label: j.title || j.slug, sub: `Rendering · ${fmt.pct(j.progress || 0)}`, icon: 'clock', keywords: 'running progress', run: () => router.go('/progress/' + enc(j.slug)) });
  }
  for (const j of (q && q.queued) || []) {
    add('Recent projects', { id: 'q-' + j.slug, label: j.title || j.slug, sub: 'Queued', icon: 'hourglass', keywords: 'queued waiting', run: () => router.go('/progress/' + enc(j.slug)) });
  }
  for (const j of ((S.jobs && S.jobs.jobs) || []).slice(0, 12)) {
    add('Recent projects', {
      id: 'job-' + j.slug, label: j.title || j.slug, icon: 'film', thumb: j.poster,
      sub: [j.style_label || j.style, fmt.ago(j.mtime)].filter(Boolean).join(' · '),
      keywords: `${j.style || ''} project video`, run: () => router.go('/projects/' + enc(j.slug)),
    });
  }
  add('Actions', { id: 'act-balances', label: 'Refresh balances', icon: 'refresh', keywords: 'money credits wallet balance', run: () => refreshBalances(true, true) });
  add('Actions', { id: 'act-sidebar', label: 'Toggle sidebar', icon: 'sidebar', kbd: 'mod+B', keywords: 'collapse expand menu', run: toggleSidebar });
  add('Actions', { id: 'act-mute', label: notify.muted() ? 'Turn the chime on' : 'Mute chime', icon: notify.muted() ? 'volume' : 'mute', keywords: 'sound chime mute unmute audio', run: toggleMute });
  if ('Notification' in window && Notification.permission === 'default') {
    add('Actions', { id: 'act-notif', label: 'Allow desktop notifications', sub: 'Get told when a video is ready', icon: 'bell', keywords: 'notify alert notification', run: () => notify.ask({ force: true }).then(p => ui.toast(p === 'granted' ? 'Notifications on' : 'Notifications stay off', { kind: p === 'granted' ? 'ok' : 'info', timeout: 2000 })) });
  }
  add('Actions', { id: 'act-keys', label: 'Keyboard shortcuts', icon: 'keyboard', kbd: '?', keywords: 'keys hotkeys help', run: openShortcuts });
  add('Actions', { id: 'act-ask', label: 'Ask Claude Code', icon: 'terminal', keywords: 'help stuck error fix broken problem', run: openAskClaude });
  add('Actions', { id: 'act-desk', label: 'Send a video to the upload desk', sub: 'For the person who uploads your videos', icon: 'upload', keywords: 'upload youtube va assistant uploader desk publish send studio', run: () => import('./pages/desk.js').then(m => m.openSendModal()) });
  return items;
}
const PAL_GROUPS = ['Recent', 'Create', 'Go to', 'Styles', 'Recent projects', 'Actions'];

/** open the ⌘K palette (extra export) */
export function openPalette(initial = '') {
  if (S.pal) { S.pal.input.focus(); S.pal.input.select(); return; }
  if (!S.channels) getChannels().then(() => S.pal && S.pal.refresh()).catch(() => {});
  if (!S.jobs) getJobs().then(() => S.pal && S.pal.refresh()).catch(() => {});
  const panel = h(`<div class="palette" role="dialog" aria-modal="true" aria-label="Search and commands">
    <div class="pal-input-wrap">${icon('search', 18)}<input class="pal-input" type="text" role="combobox" aria-expanded="true" aria-controls="palList" aria-autocomplete="list" placeholder="Search styles, projects, pages and actions…" autocomplete="off" spellcheck="false"><kbd class="kbd">esc</kbd></div>
    <div class="pal-list" id="palList" role="listbox" aria-label="Results"></div>
    <div class="pal-foot"><span><kbd class="kbd">↑</kbd><kbd class="kbd">↓</kbd>move</span><span><kbd class="kbd">↵</kbd>open</span><span><kbd class="kbd">esc</kbd>close</span><span style="margin-left:auto">${kbd('mod+K')} anywhere</span></div>
  </div>`);
  const input = $('.pal-input', panel), list = $('.pal-list', panel);
  input.value = initial;
  let flat = [], sel = 0;
  const recentIds = () => { const r = ls.get('fs.palRecent', []); return Array.isArray(r) ? r : []; };

  function compute() {
    const q = input.value.trim().toLowerCase();
    const all = paletteItems();
    let groups = [];
    if (!q) {
      const byId = new Map(all.map(i => [i.id, i]));
      const rec = recentIds().map(id => byId.get(id)).filter(Boolean).slice(0, 4).map(i => ({ ...i, group: 'Recent' }));
      const recSet = new Set(rec.map(i => i.id));
      const take = { Create: 3, 'Go to': 13, Styles: 7, 'Recent projects': 5, Actions: 8 };
      groups = PAL_GROUPS.map(g => {
        if (g === 'Recent') return [g, rec];
        let its = all.filter(i => i.group === g && !recSet.has(i.id));
        const lim = take[g] || 8;
        if (g === 'Styles' && its.length > lim) {
          its = its.slice(0, lim);
          its.push({ id: 'style-all', group: 'Styles', label: 'Browse all styles…', icon: 'grid', run: () => router.go('/styles') });
        } else its = its.slice(0, lim);
        return [g, its];
      });
    } else {
      const scored = [];
      for (const it of all) {
        if (it.disabled) continue;
        const m1 = fuzzy(q, it.label);
        let score = -1, hits = [];
        if (m1) { score = m1.score + 50; hits = m1.hits; }
        else {
          const words = q.split(/\s+/).filter(Boolean);
          const hay = `${it.label} ${it.sub || ''} ${it.keywords || ''} ${it.group}`.toLowerCase();
          if (words.every(w => hay.includes(w))) score = 20;
          else { const m2 = fuzzy(q, hay); if (m2) score = Math.min(15, m2.score / 4); }
        }
        if (score >= 0) scored.push({ ...it, score, hits });
      }
      groups = PAL_GROUPS.map(g => [g, scored.filter(i => i.group === g).sort((a, b) => b.score - a.score).slice(0, g === 'Styles' || g === 'Recent projects' ? 12 : 10)]);
      // the best match leads: its group goes first
      const best = scored.sort((a, b) => b.score - a.score)[0];
      if (best) groups.sort((a, b) => (a[0] === best.group ? -1 : b[0] === best.group ? 1 : 0));
    }
    return groups.filter(([, its]) => its.length);
  }
  function render() {
    const groups = compute();
    flat = [];
    if (!groups.length) {
      list.innerHTML = `<div class="pal-empty">Nothing matches “${esc(input.value.trim())}”.<br><span class="subtle">Try a style name, a video title or a page.</span></div>`;
      input.removeAttribute('aria-activedescendant');
      return;
    }
    let html = '';
    for (const [g, its] of groups) {
      html += `<div class="pal-group overline" role="presentation">${esc(g)}</div>`;
      for (const it of its) {
        const i = flat.length;
        flat.push(it);
        const lead = it.thumb ? `<img class="pal-thumb" src="${esc(it.thumb)}" alt="" loading="lazy">` : icon(it.icon || 'circle', 18);
        html += `<div class="pal-item" role="option" id="pal-opt-${i}" data-i="${i}" aria-selected="false"${it.disabled ? ' aria-disabled="true"' : ''}>
          ${lead}<span class="pal-label">${highlight(it.label, it.hits)}</span>${it.sub ? `<span class="pal-sub">${esc(it.sub)}</span>` : '<span class="pal-sub"></span>'}
          ${it.kbd ? `<span class="pal-right">${kbd(it.kbd)}</span>` : ''}
        </div>`;
      }
    }
    list.innerHTML = html;
    for (const img of $$('img.pal-thumb', list)) {
      img.addEventListener('error', () => { img.replaceWith(h(icon('styles', 18))); }, { once: true });
    }
    sel = Math.min(sel, flat.length - 1);
    if (sel < 0) sel = 0;
    select(sel, false);
  }
  function select(i, scroll = true) {
    if (!flat.length) return;
    sel = (i + flat.length) % flat.length;
    for (const el of $$('.pal-item', list)) el.setAttribute('aria-selected', String(+el.dataset.i === sel));
    const el = list.querySelector(`#pal-opt-${sel}`);
    if (el) {
      input.setAttribute('aria-activedescendant', el.id);
      if (scroll) el.scrollIntoView({ block: 'nearest' });
    }
  }
  function run(i) {
    const it = flat[i];
    if (!it || it.disabled) return;
    if (!String(it.id).startsWith('style-all')) {
      const r = recentIds().filter(x => x !== it.id);
      r.unshift(it.id);
      ls.set('fs.palRecent', r.slice(0, 6));
    }
    o.close('run');
    setTimeout(() => { try { it.run(); } catch (e) { console.error(e); } }, 0);
  }
  input.addEventListener('input', () => { sel = 0; render(); list.scrollTop = 0; });
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || (e.ctrlKey && e.key === 'n')) { e.preventDefault(); select(sel + 1); }
    else if (e.key === 'ArrowUp' || (e.ctrlKey && e.key === 'p')) { e.preventDefault(); select(sel - 1); }
    else if (e.key === 'PageDown') { e.preventDefault(); select(Math.min(flat.length - 1, sel + 6)); }
    else if (e.key === 'PageUp') { e.preventDefault(); select(Math.max(0, sel - 6)); }
    else if (e.key === 'Enter') { e.preventDefault(); run(sel); }
    else if (e.key === 'Tab') { e.preventDefault(); select(sel + (e.shiftKey ? -1 : 1)); }
  });
  list.addEventListener('pointermove', e => {
    const el = e.target.closest('.pal-item');
    if (el && +el.dataset.i !== sel) select(+el.dataset.i, false);
  });
  list.addEventListener('click', e => {
    const el = e.target.closest('.pal-item');
    if (el) run(+el.dataset.i);
  });
  const o = ui.overlay({ panel, kind: 'palette', ovClass: 'ov-palette', onClose: () => { S.pal = null; }, initialFocus: () => input });
  S.pal = { input, refresh: render, close: o.close };
  render();
}

// ── shortcuts sheet, "Ask Claude Code" ────────────────────────────────────────────────────────
/** the "?" sheet (extra export) */
export function openShortcuts() {
  const k = s => s.split(' ').map(x => x === 'then' ? '<span class="subtle" style="font-size:12px">then</span>' : `<kbd class="kbd">${esc(x.startsWith('mod') ? platform.combo(x) : x)}</kbd>`).join(' ');
  const rows = [
    ['mod+K', 'Search styles, projects, pages and actions'],
    ['/', 'Type a new title — jumps to the composer'],
    ['mod+enter', 'Make the video (on Home)'],
    ['mod+B', 'Show or hide the sidebar (also [ )'],
    ['G then H', 'Home'], ['G then P', 'All Projects'], ['G then I', 'In Progress'], ['G then S', 'Styles'],
    ['G then V', 'Voices'], ['G then A', 'AI Avatars'], ['G then F', 'Short-form'], ['G then B', 'Brand Profiles'], ['G then M', 'Models & Keys'],
    ['?', 'This list'], ['Esc', 'Close a window, menu or the drawer'],
  ];
  return ui.sheet({
    title: 'Keyboard shortcuts', subtitle: 'Frontier works from the keyboard too.', width: 440,
    body: `<div class="row-list divided">${rows.map(([key, what]) => `<div class="row" style="min-height:40px;padding:6px 2px"><span class="row-main" style="color:var(--text-2)">${esc(what)}</span><span class="row-side">${k(key)}</span></div>`).join('')}</div>`,
  });
}
/** the "Ask Claude Code" help (extra export — pages may call it, e.g. on a failed render) */
export function openAskClaude({ context = '' } = {}) {
  const starter = context
    ? `Something went wrong in Frontier: ${context}. Read the log of that job and fix it.`
    : 'Something went wrong in Frontier: <describe what you clicked and what you saw>. Read the log of the latest job and fix it.';
  const body = h(`<div class="vstack" style="gap:16px">
    <p style="color:var(--text-1)"><b>Stuck on anything?</b> Ask Claude Code first — just describe what happened. It knows the whole tool, reads the log, and fixes technical problems for you.</p>
    <ol class="vstack" style="gap:10px;padding-left:20px;color:var(--text-2)">
      <li>Open this Frontier folder in Claude Code.</li>
      <li>Say what you did and what you saw — the video title helps.</li>
      <li>It reads Frontier’s log, finds the cause and fixes it.</li>
    </ol>
    <div class="field">
      <span class="field-label">A message to start with</span>
      <textarea class="textarea" rows="3" readonly style="min-height:72px;font-size:13px"></textarea>
    </div>
  </div>`);
  $('textarea', body).value = starter;
  const foot = h(`<div style="display:contents"><a class="btn ghost left" href="#/learn">${icon('book', 16)}<span>Learn & help</span></a><button type="button" class="btn" data-a="copy">${icon('copy', 16)}<span>Copy the message</span></button></div>`);
  const m = ui.modal({ title: 'Ask Claude Code', subtitle: 'The fastest fix for anything technical.', body, footer: foot, size: 'md' });
  $('[data-a=copy]', foot).addEventListener('click', () => copyText($('textarea', body).value));
  $('a', foot).addEventListener('click', () => m.close());
  return m;
}

// ── keyboard ──────────────────────────────────────────────────────────────────────────────────
function isTyping(t) {
  if (!t || !(t instanceof Element)) return false;
  if (t.isContentEditable) return true;
  const tag = t.tagName;
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag === 'INPUT') return !/^(checkbox|radio|button|submit|reset|range|color|file)$/i.test(t.type);
  return false;
}
function focusComposer() {
  if (router.current().name === 'home') bus.emit('focus-composer');
  else afterHome(() => bus.emit('focus-composer'));
}
const G_MAP = { h: '/', p: '/projects', i: '/progress', s: '/styles', v: '/voices', a: '/avatars', f: '/shorts', b: '/brands', m: '/models', c: '/cloud', l: '/learn' };
function onKey(e) {
  const mod = e.metaKey || e.ctrlKey;
  const key = (e.key || '').toLowerCase();
  if (mod && !e.shiftKey && !e.altKey && key === 'k') {
    e.preventDefault();
    if (S.pal) S.pal.close('toggle'); else openPalette();
    return;
  }
  if (mod && !e.shiftKey && !e.altKey && key === 'b') { e.preventDefault(); toggleSidebar(); return; }
  if (e.key === 'Escape' && root.classList.contains('sb-open') && ui.depth() === 0) { e.preventDefault(); setDrawer(false); return; }
  if (mod || e.altKey || e.defaultPrevented || isTyping(e.target) || ui.depth() > 0) return;
  if (S.gPending && Date.now() - S.gPending < 1200) {
    S.gPending = 0;
    const to = G_MAP[key];
    if (to) { e.preventDefault(); router.go(to); }
    return;
  }
  if (e.key === '/') { e.preventDefault(); focusComposer(); }
  else if (e.key === '?') { e.preventDefault(); openShortcuts(); }
  else if (e.key === '[') { e.preventDefault(); toggleSidebar(); }
  else if (key === 'g' && !e.shiftKey) { S.gPending = Date.now(); }
}

// ── job done → notification + library refresh ────────────────────────────────────────────────
function onJobDone({ slug, title, state, error, external }) {
  getJobs(true).catch(() => {});
  const t = cleanTitle(title);
  const timeline = /^✂/.test(String(title || ''));
  S.doneFlash = { title: t, state };
  updateTitle();
  armDoneClear();
  if (state === 'done') {
    notify.done({
      title: timeline ? 'Timeline render finished' : 'Your video is ready', body: t, actionLabel: 'Watch',
      onClick: () => router.go(external ? `/progress/${enc(slug)}` : `/projects/${enc(slug)}`),
    });
  } else {
    notify.done({
      title: timeline ? 'The timeline render failed' : 'A render failed',
      body: error ? `${t} — ${error}` : t, kind: 'err', actionLabel: 'See why',
      onClick: () => router.go(`/progress/${enc(slug)}`),
    });
  }
}

// ── mount ─────────────────────────────────────────────────────────────────────────────────────
export function mount() {
  if (S.mounted) return;
  S.mounted = true;
  const sb = $('#sidebar'), tb = $('#topbar');
  sb.innerHTML = sidebarHtml();
  tb.innerHTML = topbarHtml();
  for (const img of $$('#sidebar .sb-logo img.sb-full, #topbar .tb-logo img')) logoFallback(img, '<span class="sb-wordmark"><b>›</b>Frontier</span>');
  const mark = $('#sidebar .sb-logo img.sb-mark');
  if (mark) logoFallback(mark, '<span class="sb-mark" style="color:var(--accent);font-weight:700;font-size:22px;line-height:28px;text-align:center">›</span>');
  for (const img of $$('#sidebar .sb-credits img')) img.addEventListener('error', () => img.remove(), { once: true });
  setFavicon('idle');

  // wiring
  const skip = $('.skip-link');                     // '#main' would be read as a route — focus it instead
  if (skip) skip.addEventListener('click', e => { e.preventDefault(); const m = $('#main'); if (m) m.focus(); });
  $('.sb-collapse', sb).addEventListener('click', toggleSidebar);
  $('.tb-menu', tb).addEventListener('click', () => setDrawer(!root.classList.contains('sb-open')));
  $('[data-act=palette]', tb).addEventListener('click', () => openPalette());
  const scrim = $('#drawerScrim');
  if (scrim) scrim.addEventListener('click', () => setDrawer(false));
  $('[data-act=ask]', sb).addEventListener('click', () => { setDrawer(false); openAskClaude(); });
  const rh = $('.sb-recent-head', sb);
  rh.addEventListener('click', () => {
    const open = rh.getAttribute('aria-expanded') !== 'true';
    rh.setAttribute('aria-expanded', String(open));
    $('#sbRecentList').hidden = !open;
    ls.setRaw('fs.sbRecent', open ? '1' : '0');
  });
  // the drawer closes on any in-app link or the balances card — also when it points at the page already open
  // (no hashchange → no 'route' event). Deferred, so the link navigates before the sidebar turns inert.
  const closeDrawerSoon = () => setTimeout(() => { if (mode() !== 'wide' && root.classList.contains('sb-open')) setDrawer(false); }, 0);
  sb.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#"]');
    if (a && !e.defaultPrevented && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey && e.button === 0) closeDrawerSoon();
  });
  const card = $('.bal-card', sb);
  card.addEventListener('click', e => {
    if (e.target.closest('.bal-refresh, a')) return;
    closeDrawerSoon();
    router.go('/spending');
  });
  $('.bal-refresh', card).addEventListener('click', e => { e.stopPropagation(); refreshBalances(true, false); });
  for (const m of Object.values(mq)) m.addEventListener('change', applyMode);
  applyMode();
  document.addEventListener('keydown', onKey);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) armDoneClear(); });

  // bus
  bus.on('route', () => {
    if (mode() !== 'wide' && root.classList.contains('sb-open')) setDrawer(false);
    S.doneFlash = null;
    clearTimeout(S.doneTimer);
    updateTitle();
  });
  bus.on('queue', q => {
    S.queue = q;
    setBadge(q.count);
    renderRecent();
    updateTitle();
  });
  bus.on('jobs', d => { S.jobs = d; renderRecent(); });
  bus.on('channels', d => { S.channels = d; renderModelsDot(); });
  bus.on('balances', d => { S.balError = null; S.balUnavailable = false; renderBalances(d); });
  bus.on('balances-loading', on => { const r = $('#sidebar .bal-refresh'); if (r) r.classList.toggle('spinning', !!on); });
  bus.on('job-done', onJobDone);
  bus.on('platform', () => {
    const w = $('#sidebar .sb-where');
    if (w) w.innerHTML = `On this ${platform.isMac ? 'Mac' : platform.isWindows ? 'PC' : 'computer'} · <span class="mono">${esc(location.host || '127.0.0.1')}</span>`;
    applyMode();
  });
  bus.on('connection', ({ ok }) => {
    setConn(ok);
    if (!ok && !S.offlineToast) {
      S.offlineToast = ui.toast('Frontier isn’t answering', { kind: 'warn', timeout: 0, description: 'Is it still running? Retrying every few seconds…' });
    } else if (ok && S.offlineToast) {
      S.offlineToast.close();
      S.offlineToast = null;
      ui.toast('Back online', { kind: 'ok', timeout: 2000 });
      getJobs(true).catch(() => {});
    }
  });

  // first loads
  getChannels().catch(e => console.warn('[shell] channels', e));
  getJobs().catch(e => {
    console.warn('[shell] library', e);
    const list = $('#sbRecentList');
    if (list) list.innerHTML = '<div class="sb-recent-empty">Couldn’t load your videos.</div>';
  });
  refreshBalances(false);
  setInterval(() => { if (!document.hidden) refreshBalances(false); }, BAL_EVERY);
}
