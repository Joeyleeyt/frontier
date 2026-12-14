// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/avatars.js (P3)
// The AI presenter library (assets/avatars) and the character library (assets/characters), as a page
// and as two pickers for the composer:
//   openAvatarPicker({style, studio, current, onPick({id, name, seconds, count})})
//   openCharacterPicker({style, current:{image, text, touched}, onPick({image, text, src, label, touched})})
// Behaviour is ported from the classic page (ui.html: loadAvatars/drawAvatars/avCost/avZoom and
// loadChars/drawChars/pickChar/charFile). Endpoints: GET /api/avatars?style=, GET /api/avatars/<id>.png (zoom, inspector),
// GET /api/studio/avatar/<id>.jpg?w=480 (grid thumbnails; the PNG when it is missing),
// GET /api/characters, GET /charimg/<file>, POST /api/characters (multipart 'file'), GET /api/voice?style=.
// Storage (classic keys): fr.avfav (JSON ids), fr.avpick.<style>, fr.avcount.<style>, fr.char.<style>;
// new: fs.avsec.<style> (seconds), fs.avStyle / fs.charStyle (which style the page shows).
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, ApiError, bus, router, ui, fmt, icon, clamp, debounce, copyText } from '../core.js';
import { getChannels, channelsCached, posterUrl } from '../data.js';

// ── classic constants and copy ─────────────────────────────────────────────────────────────────
const AV_PER_S_DEFAULT = 0.0068;   // HeyGen Avatar III (0.14 credits a second × $0.048), used until /api/avatars answers
const AV_SEC_DEFAULT = 8;          // the classic slider's value
const RUN_MAX_S = 30;              // /api/run clamps avatar_s at 30 s (avatar.MAX_SECONDS)
const AV_COUNT_MAX = 6;            // the classic offers Intro only … 6×
// avatar.py's planner (TAIL_S, MIN_GAP_S, MAX_COUNT): presenterPlan() below is avatar.presenter_plan() in JS
const AV_TAIL_S = 20, AV_GAP_S = 10, AV_PLAN_MAX = 60;
const COPY_CUT = 'The presenter speaks your first lines to camera, then it cuts to the pictures — the cut lands on a pause in the read, never mid-word.';
const COPY_BEYOND = 'Beyond the intro the presenter comes back during the video, on a pause in the read; while the presenter is on screen nothing else is shown.';
const KEYS_FALLBACK = 'Connect HeyGen in Models & Keys (or add WAVESPEED_API_KEY for Pruna).';
const PROV_LABEL = { heygen: 'HeyGen', pruna: 'Pruna Avatar 720p', 'kling-standard': 'Kling Avatar Standard', 'kling-pro': 'Kling Avatar Pro' };
/** the copy under a presenter-led style (look.avatar.per_min) */
const copyPaced = (perMin, windowS) => `On screen about ${Math.round(perMin)} s of every minute: the intro, then back about every ${Math.round(60 * windowS / perMin)} s — always from the start of a sentence to its end.`;
const CHAR_NOTE = 'The picture you pick goes to the image model as the reference for every single still, through a public catbox.moe link — the image model only takes references as links. A full-body drawing on a plain background works best.';
const CHAR_WORDS_HINT = 'Repeated in every picture prompt. Keep it true to the picture; an uploaded character is described for you, and you can edit it.';
const CHAR_PLACEHOLDER = 'THE MAIN CHARACTER is the woman from the reference image, and she is in EVERY frame: …';
export const CHAR_GENERIC = 'THE MAIN CHARACTER is the person from the reference image, and they are in EVERY frame — '
  + 'the same face, hair, skin, build and clothes, drawn exactly this way.\n'
  + 'In a close-up they are still there — their hand and sleeve holding the phone, their shoulder in the foreground.\n'
  + 'Anyone else who returns in the story keeps the same face, hair and clothes every time.';
const CHAR_MAX_BYTES = 20 * 1024 * 1024;
const CHAR_ACCEPT = 'image/png,image/jpeg,image/webp';

// ── small helpers ──────────────────────────────────────────────────────────────────────────────
export const avatarUrl = id => `/api/avatars/${encodeURIComponent(id)}.png`;
/** the small JPEG of a portrait (studio_api), for grids and lists; the full PNG stays for the zoom and the inspector */
export const avatarThumbUrl = (id, w = 480) => `/api/studio/avatar/${encodeURIComponent(id)}.jpg?w=${w}`;
/** <img> of a portrait thumbnail that falls back to the full PNG (needs wireAvatarFallback on an ancestor) */
export function avatarThumb(id, { cls = '', alt = '', w = 480, lazy = true } = {}) {
  return `<img${cls ? ` class="${esc(cls)}"` : ''} src="${esc(avatarThumbUrl(id, w))}" data-av-full="${esc(avatarUrl(id))}" alt="${esc(alt)}"${lazy ? ' loading="lazy"' : ''} decoding="async">`;
}
/** one capturing listener per root: a thumbnail that does not load is swapped for the full PNG, once */
export function wireAvatarFallback(root) {
  root.addEventListener('error', e => {
    const t = e.target;
    if (!t || t.tagName !== 'IMG' || !t.dataset.avFull) return;
    const full = t.dataset.avFull;
    delete t.dataset.avFull;
    t.src = full;
  }, true);
}
/** 'maria' → 'Maria' (the id stays the payload) */
export const avatarName = id => String(id || '').replace(/[-_]+/g, ' ').replace(/(^|\s)\S/g, c => c.toUpperCase());
const genderWord = g => g === 'female' ? 'Woman' : g === 'male' ? 'Man' : '';
const shortLabel = c => String((c && (c.label || c.name)) || '').split(' — ')[0];
const subLabel = c => { const l = String((c && c.label) || ''); const i = l.indexOf(' — '); return i > 0 ? l.slice(i + 3) : (c && c.tagline) || ''; };
const hue = s => { let x = 0; for (const ch of String(s || '')) x = (x * 31 + ch.codePointAt(0)) % 360; return x; };
const money = n => `$${(+n || 0).toFixed(2)}`;
/** the composer's Length (fr.min), which the presenter page prices a presenter-led style for */
const composerMinutes = () => { const m = Math.round(+ls.raw('fr.min', '10')); return Number.isFinite(m) && m > 0 ? Math.min(m, 60) : 10; };
/** "a 10-min video" / "an 8-min video" */
const minVideo = m => { const n = Math.max(1, Math.round(+m || 0)); return `${[8, 11, 18].includes(n) ? 'an' : 'a'} ${n}-min video`; };
// Python's round(): halves go to the even neighbour, so the count matches avatar.windows_for_pace exactly
const roundHalfEven = x => { const f = Math.floor(x), d = x - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : (f % 2 ? f + 1 : f); };

function studiosOf(c) {
  if (!c) return [];
  return Array.isArray(c.tabs) && c.tabs.length ? c.tabs : [c.tab || 'production'];
}
/** classic offeredOf(c): the channel's list (an explicit [] = none), else every non-explicit feature; 'avatar' is never offered under PRODUCTION */
function offeredOf(c, features, studio) {
  const f = c && c.features;
  let out = f && Array.isArray(f.offered) ? f.offered.slice() : (features || []).filter(x => !x.explicit).map(x => x.key);
  if (studio === 'production') out = out.filter(k => k !== 'avatar');
  return out;
}
/** the studio a presenter video of this style is made in */
function presenterStudio(c) {
  const s = studiosOf(c);
  return s.includes('avatar') ? 'avatar' : s.includes('3d') ? '3d' : s[0] || 'production';
}
/** styles that can open with a presenter: 'avatar' offered in the AI Avatar or 3D studio */
function presenterStyles(ch) {
  return ch.channels.filter(c => {
    const s = studiosOf(c).filter(t => t === 'avatar' || t === '3d');
    return s.some(t => offeredOf(c, ch.features, t).includes('avatar'));
  }).sort((a, b) => (presenterStudio(a) === 'avatar' ? 0 : 1) - (presenterStudio(b) === 'avatar' ? 0 : 1) || (a.order ?? 999) - (b.order ?? 999));
}
/** styles built on a recurring character (look.character) */
function characterStyles(ch) { return ch.channels.filter(c => c.character); }

/** a style's still (look.reference via /ref) over a typeset placeholder in the style's own hue */
function styleThumb(c, cls = 'sty-thumb') {
  const name = c ? c.name : '';
  const mono = (shortLabel(c).replace(/^[^\p{L}\p{N}]+/u, '')[0] || '·').toUpperCase();
  const img = c && c.reference ? `<img src="${esc(posterUrl(name))}" alt="" loading="lazy" decoding="async">` : '';
  return `<span class="${cls}" style="--h:${hue(name)}" aria-hidden="true"><span class="sty-mono">${esc(mono)}</span>${img}</span>`;
}
/** <img> inside .sty-thumb that 404s just disappears (the gradient stays) */
function wireThumbFallback(root) {
  root.addEventListener('error', e => {
    const t = e.target;
    if (t && t.tagName === 'IMG' && t.closest('.sty-thumb, .sty-thumb-lg')) t.remove();
  }, true);
}

// draft.js (P1) is optional: a failed import is retried at most every 10 s, so a slider drag never floods 404s
let _draftP = null, _draftFailedAt = 0;
function draftModule() {
  if (_draftP) return _draftP;
  if (Date.now() - _draftFailedAt < 10000) return Promise.resolve(null);
  _draftP = import('../draft.js').catch(() => { _draftP = null; _draftFailedAt = Date.now(); return null; });
  return _draftP;
}
async function withDraft(fn) {
  const m = await draftModule();
  if (!m) return undefined;
  try { return await fn(m); } catch (e) { console.error('[avatars] draft', e); return undefined; }
}
/** go home, then run fn once the home page has rendered (same as the shell's helper) */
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
async function openVoicePickerSafe(opts, fallbackStyle) {
  try {
    const m = await import('./voices.js');
    if (typeof m.openVoicePicker === 'function') return m.openVoicePicker(opts);
  } catch (e) { console.warn('[avatars] voices.js', e); }
  router.go('/voices' + (fallbackStyle ? '?style=' + encodeURIComponent(fallbackStyle) : ''));
  return null;
}

// ── a style chooser popover (pages only; the composer uses styles.js) ─────────────────────────────
function stylePopover(anchor, rows, current, onPick, { label = 'Styles', groupOf } = {}) {
  const list = h(`<div class="sty-pop" role="listbox" aria-label="${esc(label)}"></div>`);
  let lastGroup = null;
  for (const c of rows) {
    const g = groupOf ? groupOf(c) : '';
    if (g && g !== lastGroup) { list.append(h(`<div class="sty-pop-group overline">${esc(g)}</div>`)); lastGroup = g; }
    const sel = c.name === current;
    list.append(h(`<button type="button" class="sty-opt" role="option" aria-selected="${sel}" data-name="${esc(c.name)}">
      ${styleThumb(c)}<span class="sty-opt-text"><b>${esc(shortLabel(c))}</b><small>${esc(subLabel(c) || c.language || '')}</small></span>
      ${sel ? `<span class="sty-opt-check">${icon('check', 16)}</span>` : ''}</button>`));
  }
  wireThumbFallback(list);
  const pop = ui.popover(anchor, list, { align: 'start', width: 340, focus: 'none', className: 'sty-popover' });
  if (pop.toggledOff) return;
  const opts = () => $$('.sty-opt', list);
  list.addEventListener('click', e => {
    const b = e.target.closest('.sty-opt');
    if (!b) return;
    pop.close();
    onPick(b.dataset.name);
  });
  list.addEventListener('keydown', e => {
    const all = opts(), i = all.indexOf(document.activeElement);
    let n = -1;
    if (e.key === 'ArrowDown') n = (i + 1) % all.length;
    else if (e.key === 'ArrowUp') n = (i - 1 + all.length) % all.length;
    else if (e.key === 'Home') n = 0;
    else if (e.key === 'End') n = all.length - 1;
    if (n >= 0) { e.preventDefault(); all[n].focus(); }
  });
  setTimeout(() => (list.querySelector('[aria-selected=true]') || opts()[0])?.focus({ preventScroll: false }), 20);
}

// shared with brands.js (P3) — small helpers, not part of the SPEC contract
export { studiosOf, offeredOf, presenterStudio, presenterStyles, characterStyles, styleThumb, shortLabel, subLabel,
  stylePopover, wireThumbFallback, hue, withDraft, afterHome, savePresenter };

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// PRESENTERS
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const _lib = new Map();
// who draws the presenter follows the HeyGen sign-in and the keys (Models & Keys refreshes /api/channels when they
// change): the next picker or page asks /api/avatars again instead of showing the old provider and price
bus.on('channels', () => _lib.clear());
/**
 * GET /api/avatars?style= (cached per style) →
 * {avatars:[{id, gender, niches, persona}], gender, perSecond, secMin, secMax (≤ 30), secDefault, countMax (≤ 6), serverMax,
 *  provider, providerLabel, providerLine, connected, fallback, why, pace:{perMin, windowS, layouts}}
 * The library is the same for every style; `gender` is that style's narrator (voice.gender); the provider is who draws
 * this style's presenter on this computer (HeyGen when connected, else Pruna, else Kling) and pace its rhythm.
 */
export function loadPresenters(style = '', force = false) {
  const key = style || '';
  if (!force && _lib.has(key)) return _lib.get(key);
  const p = api('/api/avatars?style=' + encodeURIComponent(key)).then(d => {
    const sec = d.seconds || {}, cnt = d.count || {};
    const serverMax = +sec.max || RUN_MAX_S;
    const secMin = Math.max(1, +sec.min || 1);
    const secMax = Math.max(secMin, Math.min(serverMax, RUN_MAX_S));
    return {
      avatars: (Array.isArray(d.avatars) ? d.avatars : []).filter(a => a && a.id).map(a => ({
        id: String(a.id), gender: a.gender === 'male' || a.gender === 'female' ? a.gender : '',
        niches: Array.isArray(a.niches) ? a.niches.map(String) : [], persona: String(a.persona || ''),
      })),
      gender: d.gender === 'male' || d.gender === 'female' ? d.gender : '',
      ...providerOf(d),
      secMin, secMax, serverMax,
      secDefault: clamp(+sec.default || AV_SEC_DEFAULT, secMin, secMax),
      countMax: Math.max(1, Math.min(+cnt.max || AV_COUNT_MAX, AV_COUNT_MAX)),
      pace: { perMin: Math.max(0, +d.per_min || 0), windowS: Math.max(0, +d.window_s || 0),
        layouts: Array.isArray(d.layouts) && d.layouts.length ? d.layouts.map(String) : ['full'] },
    };
  });
  _lib.set(key, p);
  p.catch(() => { if (_lib.get(key) === p) _lib.delete(key); });
  return p;
}

/** who draws the presenter: /api/avatars' resolved fields, else (an older server) the price table's resolved presenter */
function providerOf(d) {
  const flat = ((((channelsCached() || {}).prices) || {}).flat || {}).avatar || {};
  const resolved = d.connected !== undefined;
  const asked = String(d.provider || ''), own = !resolved && !!asked && asked !== 'heygen';
  const provider = resolved ? asked : own ? asked : String(flat.provider ?? 'heygen');
  const label = (resolved && d.provider_label) || (provider === (flat.provider || '') && flat.label) || PROV_LABEL[provider] || provider;
  const fallback = resolved ? !!d.fallback : !own && !!flat.fallback;
  return {
    provider, providerLabel: label, connected: resolved ? !!d.connected : !!flat.connected, fallback, why: (resolved && d.why) || '',
    perSecond: +((resolved || own) && d.per_second) || +flat.per_second || +d.per_second || AV_PER_S_DEFAULT,
    providerLine: !provider ? 'No presenter service yet — connect HeyGen'
      : provider === 'heygen' ? `${label} · your HeyGen plan’s credits`   // Avatar III or IV (Models & Keys)
      : fallback ? `${String(label).split(' ')[0]} fallback · HeyGen not connected` : label,
  };
}

/**
 * {seconds, appearances, paced}: how much presenter a video of `minutes` gets — avatar.presenter_plan() (and
 * draft.js avPlan): a presenter-led style (pace.perMin) is on screen perMin s of every minute, at least the intro and
 * never in the last 20 s, in windows of windowS; any other style speaks the intro `count` times.
 */
export function presenterPlan(seconds, count, pace, minutes = composerMinutes()) {
  const intro = Math.max(1, Math.min(+seconds || AV_SEC_DEFAULT, RUN_MAX_S)), total = Math.max(0, +minutes || 0) * 60;
  const pm = +(pace && pace.perMin) || 0;
  if (pm > 0) {
    const win = Math.max(1, +pace.windowS || intro);
    const secs = Math.min(Math.max(intro, pm * total / 60), Math.max(intro, total - AV_TAIL_S));
    const fit = 1 + Math.max(0, Math.floor((total - AV_TAIL_S - intro) / (win + AV_GAP_S)));
    const paced = Math.max(1, Math.min(AV_PLAN_MAX, roundHalfEven(total / 60 * pm / win)));
    return { seconds: Math.round(secs * 10) / 10, appearances: Math.max(1, Math.min(paced, fit)), paced: true, minutes: total / 60 };
  }
  const n = Math.max(1, Math.min(Math.round(+count || 1), AV_PLAN_MAX));
  return { seconds: intro * n, appearances: n, paced: false, minutes: total / 60 };
}

const _voices = new Map();
function loadVoice(style, force = false) {
  if (!style) return Promise.resolve(null);
  if (!force && _voices.has(style)) return _voices.get(style);
  const p = api('/api/voice?style=' + encodeURIComponent(style));
  _voices.set(style, p);
  p.catch(() => { if (_voices.get(style) === p) _voices.delete(style); });
  return p;
}

function favs() {
  const f = ls.get('fr.avfav', []);
  return Array.isArray(f) ? f.filter(x => typeof x === 'string') : [];
}
function toggleFav(id) {
  const f = favs(), i = f.indexOf(id);
  if (i < 0) f.push(id); else f.splice(i, 1);
  ls.set('fr.avfav', f);
  bus.emit('avatar-favs', f);
  return i < 0;
}

/** what is stored for a style: {id ('' = none yet), seconds (null = not stored, 1–30), count (1–6)} */
export function presenterPick(style) {
  const id = ls.raw('fr.avpick.' + style, '') || '';
  const count = clamp(+(ls.raw('fr.avcount.' + style, '1')) || 1, 1, AV_COUNT_MAX);
  const s = ls.raw('fs.avsec.' + style, null);
  const seconds = s !== null && isFinite(+s) && +s > 0 ? clamp(Math.round(+s), 1, RUN_MAX_S) : null;
  return { id, seconds, count };
}
function savePresenter(style, { id, seconds, count }) {
  if (!style) return;
  if (id) ls.setRaw('fr.avpick.' + style, id);
  if (count) ls.setRaw('fr.avcount.' + style, String(count));
  if (seconds) ls.setRaw('fs.avsec.' + style, String(seconds));
}
/**
 * the cost line: the classic one for an intro-led style; for a presenter-led style (pace.perMin) the price of its
 * pace in a video of `minutes` (default: the composer's Length) — presenter seconds × the resolved service's price
 */
export function presenterCost(seconds, count, perSecond = AV_PER_S_DEFAULT, pace = null, minutes) {
  const s = +seconds || 0, c = Math.max(1, +count || 1), p = +perSecond || AV_PER_S_DEFAULT;
  if (pace && +pace.perMin > 0) {
    const pl = presenterPlan(s, c, pace, minutes == null ? composerMinutes() : minutes), usd = pl.seconds * p;
    const tail = `for about ${pl.appearances} appearance${pl.appearances === 1 ? '' : 's'} (≈ ${Math.round(pl.seconds)} s of presenter) in ${minVideo(pl.minutes)}`;
    return { usd, plan: pl, html: `<b class="mono">≈ ${money(usd)}</b> ${tail}`, text: `≈ ${money(usd)} ${tail}` };
  }
  return c > 1
    ? { usd: s * p * c, html: `up to <b class="mono">≈ ${money(s * p * c)}</b> for ${c} appearances — a short video fits fewer, and only those are paid for`, text: `up to ≈ ${money(s * p * c)} for ${c} appearances — a short video fits fewer, and only those are paid for` }
    : { usd: s * p, html: `<b class="mono">≈ ${money(s * p)}</b> for the intro, once per video`, text: `≈ ${money(s * p)} for the intro, once per video` };
}

/**
 * The presenter browser: tabs + niche chips + search + grid, and the inspector panel.
 * mode 'page' persists every pick; mode 'picker' persists on confirm (the caller does it).
 */
function presenterBrowser({ style, studio, current, mode = 'page', onChange, onUse }) {
  const st = {
    style, studio, lib: null, err: null, tab: '', niche: '', q: '',
    pick: '', secs: AV_SEC_DEFAULT, count: 1, voice: null, voiceErr: null, token: 0,
  };
  const el = h(`<div class="avb" data-mode="${mode}">
    <div class="avb-main">
      <div class="avb-toolbar">
        <div class="seg avb-tabs" role="group" aria-label="Show"></div>
        <label class="search avb-search">${icon('search', 16)}<input type="search" placeholder="Search a name, a niche or a look…" aria-label="Search presenters" spellcheck="false"></label>
      </div>
      <div class="chips scroll avb-niches" role="group" aria-label="Niche"></div>
      <div class="avb-grid" role="group" aria-label="Presenters"></div>
      <p class="avb-keys subtle" aria-hidden="true">←→↑↓ move · Enter picks · F favourite · V full size</p>
    </div>
    <aside class="avb-panel" aria-label="The picked presenter"></aside>
  </div>`);
  const grid = $('.avb-grid', el), panel = $('.avb-panel', el), tabsEl = $('.avb-tabs', el), nichesEl = $('.avb-niches', el);
  const search = $('.avb-search input', el);
  let destroyed = false;
  wireAvatarFallback(el);

  const rowsAll = () => (st.lib ? st.lib.avatars : []);
  const byId = id => rowsAll().find(a => a.id === id) || null;
  function visible({ ignoreExtra = false } = {}) {
    const fav = favs();
    const want = st.tab === 'fit' ? (st.lib && st.lib.gender) : st.tab;
    let rows = rowsAll().filter(a => !want || a.gender === want);
    if (!ignoreExtra) {
      if (st.niche) rows = rows.filter(a => a.niches.includes(st.niche));
      const q = st.q.trim().toLowerCase();
      if (q) rows = rows.filter(a => [a.id, a.persona, genderWord(a.gender), ...a.niches].join(' ').toLowerCase().includes(q));
    }
    // favourites first, original order within each group (Array.sort is stable)
    return rows.slice().sort((a, b) => (fav.includes(b.id) ? 1 : 0) - (fav.includes(a.id) ? 1 : 0));
  }
  function value() {
    const a = byId(st.pick);
    return { id: a ? a.id : '', name: a ? avatarName(a.id) : '', seconds: st.secs, count: st.count, style: st.style,
      perSecond: st.lib ? st.lib.perSecond : AV_PER_S_DEFAULT, pace: st.lib ? st.lib.pace : null };
  }
  function changed(kind) {
    if (mode === 'page') savePresenter(st.style, { id: st.pick, seconds: st.secs, count: st.count });
    onChange && onChange(value(), kind);
  }

  // ── load ──
  async function load(force = false) {
    const my = ++st.token;
    st.err = null;
    grid.replaceChildren(skeletonGrid(mode === 'picker' ? 6 : 9));
    panel.replaceChildren(h('<div class="avb-panel-sk"><div class="skeleton sk-media"></div><div class="skeleton sk-line title" style="width:48%"></div><div class="skeleton sk-line" style="width:86%"></div><div class="skeleton sk-line" style="width:72%"></div></div>'));
    tabsEl.replaceChildren(); nichesEl.replaceChildren();
    try {
      const lib = await loadPresenters(st.style, force);
      if (my !== st.token || destroyed) return;
      st.lib = lib;
    } catch (e) {
      if (my !== st.token || destroyed) return;
      st.lib = null;
      st.err = e;
      grid.replaceChildren(errorBox(e, () => load(true)));
      panel.replaceChildren();
      return;
    }
    // the opening tab: Everyone in the AI Avatar studio, else the voice's half when the style says (classic)
    st.tab = st.studio === 'avatar' ? '' : (st.lib.gender ? 'fit' : '');
    st.niche = ''; st.q = ''; search.value = '';
    const saved = presenterPick(st.style);
    const cur = typeof current === 'string' ? { id: current } : (current || {});
    current = null;                                                     // only the first load takes `current`
    const want = cur.id || saved.id;
    // a stored pick that is no longer in the library falls back to the first face on show (classic)
    st.pick = want && byId(want) ? want : (visible({ ignoreExtra: true })[0] || {}).id || '';
    const secs = cur.seconds != null ? +cur.seconds : saved.seconds;
    st.secs = clamp(Math.round(secs || st.lib.secDefault), st.lib.secMin, st.lib.secMax);
    st.count = clamp(Math.round(+(cur.count || saved.count) || 1), 1, st.lib.countMax);
    drawTabs(); drawNiches(); drawGrid(); drawPanel();
    onChange && onChange(value(), 'load');
    st.voice = null; st.voiceErr = null;
    loadVoice(st.style).then(v => { if (my === st.token && !destroyed) { st.voice = v; drawVoice(); } })
      .catch(e => { if (my === st.token && !destroyed) { st.voiceErr = e; drawVoice(); } });
  }
  function skeletonGrid(n) {
    return h(`<div class="avb-sk" aria-busy="true"><span class="sr-only">Loading presenters…</span>${Array.from({ length: n }, (_, i) =>
      `<div class="sk-card"><div class="skeleton sk-media"></div><div class="skeleton sk-line title" style="width:${[46, 58, 40, 52, 44, 60][i % 6]}%"></div></div>`).join('')}</div>`);
  }

  // ── tabs (classic avTabs) ──
  function drawTabs() {
    const lib = st.lib;
    const tabs = [];
    if (lib.gender) tabs.push(['fit', lib.gender === 'female' ? 'Suits this voice (women)' : 'Suits this voice (men)', lib.gender]);
    tabs.push(['female', 'Women', 'female'], ['male', 'Men', 'male'], ['', 'Everyone', '']);
    tabsEl.innerHTML = tabs.map(([g, l, want]) => {
      const n = lib.avatars.filter(a => !want || a.gender === want).length;
      return `<button type="button" data-g="${g}" aria-pressed="${st.tab === g}">${esc(l)}<span class="avb-n mono">${n}</span></button>`;
    }).join('');
  }
  tabsEl.addEventListener('click', e => {
    const b = e.target.closest('button[data-g]');
    if (!b || b.dataset.g === st.tab) return;
    st.tab = b.dataset.g;
    $$('button', tabsEl).forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    drawNiches(); drawGrid();
  });

  // ── niche chips (from the library's own niches) ──
  function drawNiches() {
    const want = st.tab === 'fit' ? st.lib.gender : st.tab;
    const counts = new Map();
    for (const a of st.lib.avatars) if (!want || a.gender === want) for (const n of a.niches) counts.set(n, (counts.get(n) || 0) + 1);
    const top = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 14);
    if (st.niche && !counts.has(st.niche)) st.niche = '';
    nichesEl.hidden = top.length < 2;
    nichesEl.innerHTML = `<button type="button" class="chip" data-n="" aria-pressed="${!st.niche}">All niches</button>`
      + top.map(([n, k]) => `<button type="button" class="chip" data-n="${esc(n)}" aria-pressed="${st.niche === n}">${esc(n)}<span class="count">${k}</span></button>`).join('');
  }
  nichesEl.addEventListener('click', e => {
    const b = e.target.closest('button[data-n]');
    if (!b) return;
    st.niche = st.niche === b.dataset.n ? '' : b.dataset.n;
    $$('button', nichesEl).forEach(x => x.setAttribute('aria-pressed', String(x.dataset.n === st.niche)));
    drawGrid();
  });
  search.addEventListener('input', debounce(() => { st.q = search.value; drawGrid(); }, 140));
  search.addEventListener('keydown', e => { if (e.key === 'Escape' && search.value) { e.preventDefault(); e.stopPropagation(); search.value = ''; st.q = ''; drawGrid(); } });

  // ── the grid ──
  function drawGrid(focusId) {
    if (!st.lib) return;
    const rows = visible(), fav = favs();
    if (!st.lib.avatars.length) {
      grid.replaceChildren(ui.empty({ icon: 'avatar', title: 'No presenters yet', text: 'No presenters in assets/avatars yet.' }));
      return;
    }
    if (!rows.length) {
      grid.replaceChildren(ui.empty({ icon: 'search', title: 'No presenter matches', text: 'Try another word, niche or tab.', action: { label: 'Show everyone', fn: () => { st.tab = ''; st.niche = ''; st.q = ''; search.value = ''; drawTabs(); drawNiches(); drawGrid(); } } }));
      grid.firstElementChild.classList.add('compact');
      return;
    }
    const tabStop = rows.some(a => a.id === st.pick) ? st.pick : rows[0].id;
    grid.innerHTML = rows.map(a => {
      const on = a.id === st.pick, f = fav.includes(a.id), nm = avatarName(a.id);
      return `<div class="avb-cell" data-id="${esc(a.id)}">
        <button type="button" class="media-card avb-card" data-id="${esc(a.id)}" aria-pressed="${on}" tabindex="${a.id === tabStop ? 0 : -1}"
          aria-label="${esc(nm)}${a.gender ? ', ' + esc(genderWord(a.gender).toLowerCase()) : ''}${a.niches.length ? ' — ' + esc(a.niches.join(', ')) : ''}${f ? ', favourite' : ''}" aria-keyshortcuts="F V">
          <span class="media16x9 no-shade avb-media">${avatarThumb(a.id)}
            ${on ? `<span class="avb-picked">${icon('check', 14)}<span>Picked</span></span>` : ''}</span>
          <span class="avb-name"><b>${esc(nm)}</b><small>${esc(a.niches.slice(0, 3).join(' · ') || genderWord(a.gender))}</small></span>
        </button>
        <span class="avb-tools">
          <button type="button" class="avb-tool avb-fav" data-fav="${esc(a.id)}" aria-pressed="${f}" tabindex="-1" aria-label="${f ? 'Remove from favourites' : 'Add to favourites'}" data-tip="${f ? 'Favourite — shown first' : 'Favourite'}">${icon(f ? 'heart-fill' : 'heart', 15)}</button>
          <button type="button" class="avb-tool avb-zoom" data-zoom="${esc(a.id)}" tabindex="-1" aria-label="View full size" data-tip="View full size">${icon('maximize', 15)}</button>
        </span>
      </div>`;
    }).join('');
    if (focusId) {
      const f = grid.querySelector(`.avb-card[data-id="${CSS.escape(focusId)}"]`);
      if (f) { $$('.avb-card', grid).forEach(c => c.tabIndex = c === f ? 0 : -1); f.focus({ preventScroll: true }); }
    }
  }
  function pick(id, { from } = {}) {
    if (!byId(id)) return;
    const was = st.pick;
    st.pick = id;
    for (const c of $$('.avb-card', grid)) {
      const on = c.dataset.id === id;
      c.setAttribute('aria-pressed', String(on));
      const media = $('.avb-media', c), badge = $('.avb-picked', c);
      if (on && !badge) media.append(h(`<span class="avb-picked">${icon('check', 14)}<span>Picked</span></span>`));
      if (!on && badge) badge.remove();
    }
    if (was !== id) { drawPanel(); changed('pick'); }
    if (from === 'zoom') {
      const c = grid.querySelector(`.avb-card[data-id="${CSS.escape(id)}"]`);
      if (c) c.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }
  grid.addEventListener('click', e => {
    const fb = e.target.closest('.avb-fav');
    if (fb) { e.stopPropagation(); const on = toggleFav(fb.dataset.fav); drawGrid(); if (fb.dataset.fav === st.pick) drawPanel(); const nb = grid.querySelector(`.avb-fav[data-fav="${CSS.escape(fb.dataset.fav)}"]`); nb && nb.focus({ preventScroll: true }); ui.toast(on ? `${avatarName(fb.dataset.fav)} is a favourite — shown first` : `${avatarName(fb.dataset.fav)} removed from favourites`, { kind: 'ok', timeout: 1800 }); return; }
    const zb = e.target.closest('.avb-zoom');
    if (zb) { e.stopPropagation(); openZoom(zb.dataset.zoom); return; }
    const card = e.target.closest('.avb-card');
    if (card) {
      $$('.avb-card', grid).forEach(c => c.tabIndex = c === card ? 0 : -1);
      pick(card.dataset.id);
    }
  });
  grid.addEventListener('dblclick', e => {
    const card = e.target.closest('.avb-card');
    if (card && mode === 'picker' && onUse) onUse(value());
  });
  grid.addEventListener('keydown', e => {
    const card = e.target.closest('.avb-card');
    if (!card) return;
    const cards = $$('.avb-card', grid), i = cards.indexOf(card);
    if (e.key === 'f' || e.key === 'F') {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      e.preventDefault();
      const id = card.dataset.id, on = toggleFav(id);
      drawGrid(id);
      if (id === st.pick) drawPanel();
      ui.toast(on ? `${avatarName(id)} is a favourite — shown first` : `${avatarName(id)} removed from favourites`, { kind: 'ok', timeout: 1800 });
      return;
    }
    if (e.key === 'v' || e.key === 'V') { if (e.metaKey || e.ctrlKey || e.altKey) return; e.preventDefault(); openZoom(card.dataset.id); return; }
    let cols = 1;
    const top0 = cards[0].offsetTop;
    while (cols < cards.length && cards[cols].offsetTop === top0) cols++;
    let n = -1;
    if (e.key === 'ArrowRight') n = Math.min(cards.length - 1, i + 1);
    else if (e.key === 'ArrowLeft') n = Math.max(0, i - 1);
    else if (e.key === 'ArrowDown') n = Math.min(cards.length - 1, i + cols);
    else if (e.key === 'ArrowUp') n = Math.max(0, i - cols);
    else if (e.key === 'Home') n = 0;
    else if (e.key === 'End') n = cards.length - 1;
    if (n < 0 || n === i) { if (n === i) e.preventDefault(); return; }
    e.preventDefault();
    cards.forEach((c, k) => c.tabIndex = k === n ? 0 : -1);
    cards[n].focus();
    cards[n].scrollIntoView({ block: 'nearest' });
  });
  // when the composer changes favourites elsewhere, keep this grid's order honest
  const offFav = bus.on('avatar-favs', () => { if (st.lib && !grid.contains(document.activeElement)) drawGrid(); });

  // ── the inspector panel ──
  function drawPanel() {
    const a = byId(st.pick), lib = st.lib;
    if (!lib) return;
    const cap = ((channelsCached() || {}).caps || {}).features || {};
    const avCap = cap.avatar || { ok: true };
    if (!a) {
      panel.innerHTML = `<div class="avb-none">${icon('avatar', 22)}<p>Pick a presenter on the left.</p></div>`;
      return;
    }
    const nm = avatarName(a.id);
    const pct = lib.secMax > lib.secMin ? ((st.secs - lib.secMin) / (lib.secMax - lib.secMin)) * 100 : 100;
    const counts = Array.from({ length: lib.countMax }, (_, k) => k + 1);
    const paced = lib.pace && lib.pace.perMin > 0;
    const plan = presenterPlan(st.secs, st.count, lib.pace);
    panel.innerHTML = `
      <div class="media16x9 no-shade avb-hero"><img src="${esc(avatarUrl(a.id))}" alt="${esc(nm)}" decoding="async">
        <button type="button" class="avb-hero-zoom" aria-label="View ${esc(nm)} full size" data-tip="View full size">${icon('maximize', 16)}</button></div>
      <div class="avb-who">
        <h2>${esc(nm)}</h2>
        ${a.gender ? `<span class="badge">${esc(genderWord(a.gender))}</span>` : ''}
        ${favs().includes(a.id) ? `<span class="badge accent">${icon('heart-fill', 12)}Favourite</span>` : ''}
      </div>
      ${a.niches.length ? `<div class="avb-niche-line">${a.niches.map(n => `<span>${esc(n)}</span>`).join('')}</div>` : ''}
      ${a.persona ? `<p class="avb-persona">${esc(a.persona)}</p>` : ''}
      <div class="avb-voice" aria-live="polite"></div>
      <div class="avb-ctl">
        <div class="avb-ctl-head"><label for="${esc('avsec-' + mode)}">${paced ? 'Intro seconds' : 'Seconds of presenter'}</label><output class="mono avb-secval" for="${esc('avsec-' + mode)}">${st.secs} s</output></div>
        <input type="range" class="range avb-sec" id="${esc('avsec-' + mode)}" min="${lib.secMin}" max="${lib.secMax}" step="1" value="${st.secs}" style="--p:${pct.toFixed(1)}%" aria-valuetext="${st.secs} seconds">
        <div class="avb-scale mono" aria-hidden="true"><span>${lib.secMin} s</span><span>${lib.secMax} s</span></div>
      </div>
      <div class="avb-ctl">
        <div class="avb-ctl-head"><span id="${esc('avcnt-' + mode)}">Appearances</span>${paced ? `<output class="mono avb-pacedval">about ${plan.appearances}</output>` : ''}</div>
        ${paced ? ''
        : `<div class="seg avb-count" role="group" aria-labelledby="${esc('avcnt-' + mode)}">${counts.map(n =>
          `<button type="button" data-c="${n}" aria-pressed="${n === st.count}">${n === 1 ? 'Intro only' : n + '×'}</button>`).join('')}</div>`}
      </div>
      <p class="avb-cost">${presenterCost(st.secs, st.count, lib.perSecond, lib.pace).html}</p>
      ${avCap.ok === false ? `<div class="callout warn avb-keycall">${icon('key', 18)}<div class="callout-body"><b>No presenter service yet</b><p>${esc(String(avCap.why || '').replace(/^API missing — /, '') || KEYS_FALLBACK)}</p><p class="fix"><a href="#/models">Connect HeyGen in Models &amp; Keys</a> — you can still look through the presenters.</p></div></div>`
        : `<p class="avb-prov" style="font-size:12px;line-height:18px;color:var(--text-3);margin-top:-8px">${esc(lib.providerLine)}</p>`}
      <div class="avb-notes">${paced && lib.pace.windowS > 0 ? `<p>${esc(copyPaced(lib.pace.perMin, lib.pace.windowS))}</p>` : `<p>${esc(COPY_CUT)}</p><p>${esc(COPY_BEYOND)}</p>`}</div>
      ${mode === 'page' ? `<button type="button" class="btn primary block avb-use">${icon('video', 16)}<span>Make a video with ${esc(nm)}</span></button>` : ''}`;
    drawVoice();
  }
  function drawVoice() {
    const box = $('.avb-voice', panel);
    if (!box || !st.lib) return;
    const a = byId(st.pick);
    const v = st.voice, row = v ? (v.pick || v.default) : null;
    const vg = v && v.pick && (v.pick.gender === 'male' || v.pick.gender === 'female') ? v.pick.gender : st.lib.gender;
    let line = '', warn = false;
    if (vg) {
      const who = vg === 'female' ? "woman's" : "man's";
      if (a && a.gender && a.gender !== vg) {
        warn = true;
        line = `This channel speaks with a ${who} voice — pick a ${vg === 'female' ? 'woman' : 'man'} to match it, or pick another voice.`;
      } else line = `This channel speaks with a ${who} voice.`;
    }
    const name = row ? row.name || row.id : '';
    const prov = v ? ((v.providers || []).find(p => p.key === (row && row.provider)) || {}).label || (row && row.provider) || '' : '';
    box.classList.toggle('warn', warn);
    const had = box.contains(document.activeElement);       // a redraw keeps the keyboard on "Change"
    box.innerHTML = `<span class="avb-voice-ic">${icon(warn ? 'alert' : 'voice', 16)}</span>
      <div class="avb-voice-text">
        ${v ? (name ? `<b>${esc(name)}</b>${prov ? ` <span class="subtle">· ${esc(prov)}${v.pick ? ' · your pick' : ''}</span>` : ''}` : '<b>The style’s own voice</b>')
        : st.voiceErr ? '<b>Voice</b> <span class="subtle">· could not load</span>' : '<span class="skeleton sk-line" style="width:140px;display:block"></span>'}
        ${line ? `<p>${esc(line)}</p>` : ''}
      </div>
      <button type="button" class="btn ghost xs avb-voice-chg">Change</button>`;
    if (had) $('.avb-voice-chg', box).focus({ preventScroll: true });
  }
  panel.addEventListener('input', e => {
    const r = e.target.closest('.avb-sec');
    if (!r || !st.lib) return;
    st.secs = clamp(Math.round(+r.value || st.lib.secDefault), st.lib.secMin, st.lib.secMax);
    const pct = st.lib.secMax > st.lib.secMin ? ((st.secs - st.lib.secMin) / (st.lib.secMax - st.lib.secMin)) * 100 : 100;
    r.style.setProperty('--p', pct.toFixed(1) + '%');
    r.setAttribute('aria-valuetext', `${st.secs} seconds`);
    $('.avb-secval', panel).textContent = `${st.secs} s`;
    $('.avb-cost', panel).innerHTML = presenterCost(st.secs, st.count, st.lib.perSecond, st.lib.pace).html;
    const pv = $('.avb-pacedval', panel);
    if (pv) pv.textContent = `about ${presenterPlan(st.secs, st.count, st.lib.pace).appearances}`;
    changed('seconds');
  });
  panel.addEventListener('click', e => {
    const cb = e.target.closest('.avb-count button[data-c]');
    if (cb) {
      st.count = clamp(+cb.dataset.c || 1, 1, st.lib.countMax);
      $$('.avb-count button', panel).forEach(b => b.setAttribute('aria-pressed', String(b === cb)));
      $('.avb-cost', panel).innerHTML = presenterCost(st.secs, st.count, st.lib.perSecond, st.lib.pace).html;
      changed('count');
      return;
    }
    if (e.target.closest('.avb-hero-zoom')) { openZoom(st.pick); return; }
    if (e.target.closest('.avb-use')) { onUse && onUse(value()); return; }
    if (e.target.closest('.avb-voice-chg')) {
      const style = st.style;
      openVoicePickerSafe({
        style, mode: 'ai',
        onPicked: (v, data) => {
          // the composer on this style shows (and estimates) the new voice too, as after a pick on the Voices page
          bus.emit('pick-voice', { style, mode: 'ai', voice: v, byo: null, data });
          _voices.delete(style); _lib.delete(style);
          loadVoice(style, true).then(d => { if (!destroyed && st.style === style) { st.voice = d; drawVoice(); } }).catch(() => {});
        },
        // a Reset redraws this line while the picker is still open, so the button focus would return to is gone
        onClose: () => setTimeout(() => {
          const ae = document.activeElement, b = $('.avb-voice-chg', panel);
          if (b && !destroyed && (!ae || ae === document.body || !ae.isConnected || ae.closest('.ov.closing'))) b.focus({ preventScroll: true });
        }, 0),
      }, style);
    }
  });

  // ── zoom lightbox (classic avZoom): ← → step through the faces on show, Use, Close ──
  function openZoom(id) {
    let cur = id;
    const rows = () => { const r = visible(); return r.some(a => a.id === cur) ? r : rowsAll(); };
    const body = h(`<div class="avz">
      <div class="avz-stage">
        <img alt="" decoding="async">
        <button type="button" class="avz-nav prev" aria-label="Previous presenter" data-tip="Previous  ←">${icon('chevron-left', 22)}</button>
        <button type="button" class="avz-nav next" aria-label="Next presenter" data-tip="Next  →">${icon('chevron-right', 22)}</button>
      </div>
      <div class="avz-info">
        <div class="avz-text"><div class="avz-meta"></div><p class="avz-persona"></p></div>
        <span class="avz-pos mono subtle"></span>
      </div>
    </div>`);
    const foot = h(`<div style="display:contents"><span class="left subtle avz-hint">${icon('arrow-left', 14)}${icon('arrow-right', 14)} to step through</span><button type="button" class="btn" data-a="close">Close</button><button type="button" class="btn primary" data-a="use">Use this presenter</button></div>`);
    const m = ui.modal({ title: avatarName(id), size: 'xl', className: 'avz-modal', body, footer: foot, initialFocus: () => foot.querySelector('[data-a=use]') });
    const img = $('img', body);
    function show() {
      const a = byId(cur); if (!a) return;
      const list = rows(), i = list.findIndex(x => x.id === cur);
      img.src = avatarUrl(a.id);
      img.alt = avatarName(a.id);
      const hEl = m.el.querySelector('.modal-head h2'); if (hEl) hEl.textContent = avatarName(a.id);
      $('.avz-meta', body).innerHTML = [a.gender ? `<span class="badge">${esc(genderWord(a.gender))}</span>` : '', ...a.niches.map(n => `<span class="badge outline">${esc(n)}</span>`), a.id === st.pick ? `<span class="badge accent">${icon('check', 12)}Picked</span>` : ''].join('');
      $('.avz-persona', body).textContent = a.persona || '';
      $('.avz-pos', body).textContent = list.length > 1 ? `${i + 1} / ${list.length}` : '';
      $$('.avz-nav', body).forEach(b => { b.hidden = list.length < 2; });
      const use = foot.querySelector('[data-a=use]');
      use.textContent = a.id === st.pick ? 'Picked — close' : `Use ${avatarName(a.id)}`;
    }
    function step(d) {
      const list = rows(); if (list.length < 2) return;
      const i = list.findIndex(x => x.id === cur);
      cur = list[(i + d + list.length) % list.length].id;
      show();
    }
    $('.prev', body).addEventListener('click', () => step(-1));
    $('.next', body).addEventListener('click', () => step(1));
    m.el.addEventListener('keydown', e => {
      if (e.target.closest('input, textarea, select')) return;
      if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
    });
    foot.querySelector('[data-a=close]').addEventListener('click', () => m.close());
    foot.querySelector('[data-a=use]').addEventListener('click', () => { pick(cur, { from: 'zoom' }); m.close(); });
    show();
    return m;
  }

  panel.addEventListener('dblclick', e => { if (e.target.closest('.avb-hero img')) openZoom(st.pick); });

  load();
  return {
    el, value, load,
    setStyle(style2, studio2) { if (style2 === st.style && studio2 === st.studio) return; st.style = style2; st.studio = studio2; load(); },
    focusGrid() { const c = grid.querySelector('.avb-card[tabindex="0"]') || grid.querySelector('.avb-card'); c && c.focus({ preventScroll: true }); },
    destroy() { destroyed = true; st.token++; offFav(); },
  };
}

/**
 * The composer's presenter picker.
 * openAvatarPicker({style, studio, current: id | {id, seconds, count}, onPick({id, name, seconds, count}), persist = true})
 *   → {close}. On "Use" it saves fr.avpick.<style> / fr.avcount.<style> (as the classic did on every click) and
 *   fs.avsec.<style>; persist:false (the brand editor) leaves the composer's per-style picks alone.
 */
export async function openAvatarPicker({ style = '', studio, current, onPick, persist = true } = {}) {
  let ch = null;
  try { ch = await getChannels(); } catch { /* the browser below shows the error */ }
  const c = ch && ch.byName[style];
  const theStudio = studio || ls.raw('fr.tab', '') || (c ? presenterStudio(c) : 'avatar');
  const foot = h(`<div style="display:contents">
    <span class="left avp-cost subtle"></span>
    <button type="button" class="btn" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="use" disabled>Use this presenter</button></div>`);
  const done = v => {
    if (!v || !v.id) return;
    if (persist) savePresenter(style, v);
    m.close();
    try { onPick && onPick({ id: v.id, name: v.name, seconds: v.seconds, count: v.count }); } catch (e) { console.error(e); }
    if (!onPick) bus.emit('pick-avatar', { style, id: v.id, name: v.name, seconds: v.seconds, count: v.count });
  };
  const browser = presenterBrowser({
    style, studio: theStudio, current, mode: 'picker',
    onChange(v) {
      const use = foot.querySelector('[data-a=use]');
      use.disabled = !v.id;
      use.textContent = v.id ? `Use ${v.name}` : 'Use this presenter';
      const pl = v.id ? presenterPlan(v.seconds, v.count, v.pace) : null;
      foot.querySelector('.avp-cost').innerHTML = !pl ? ''
        : pl.paced ? `<span class="mono">${v.seconds} s</span> intro · about ${pl.appearances} appearances in ${esc(minVideo(pl.minutes))} · <span class="mono">≈ ${money(pl.seconds * v.perSecond)}</span>`
        : `<span class="mono">${v.seconds} s</span> · ${v.count === 1 ? 'intro only' : v.count + ' appearances'} · <span class="mono">≈ ${money(v.seconds * v.perSecond * v.count)}</span>`;
    },
    onUse: done,
  });
  const m = ui.modal({
    title: 'Choose a presenter', subtitle: c ? `For ${shortLabel(c)} — the face that speaks to camera in your video.` : 'The face that speaks to camera in your video.', size: 'xl', className: 'avp-modal',
    body: browser.el, footer: foot,
    initialFocus: () => browser.el.querySelector('.avb-card[tabindex="0"]') || browser.el.querySelector('.avb-search input'),
    onClose: () => browser.destroy(),
  });
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => m.close());
  foot.querySelector('[data-a=use]').addEventListener('click', () => done(browser.value()));
  return { close: m.close };
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// CHARACTERS
// ═══════════════════════════════════════════════════════════════════════════════════════════════
let _chars = null;
/** GET /api/characters → [{rel, file, src, label, channel, mtime, text}] (cached until an upload) */
export function loadCharacters(force = false) {
  if (!force && _chars) return _chars;
  const p = api('/api/characters').then(d => (Array.isArray(d.characters) ? d.characters : []).filter(x => x && x.rel));
  _chars = p;
  p.catch(() => { if (_chars === p) _chars = null; });
  return p;
}
/** POST /api/characters (multipart 'file'): saved as a ≤1600 px PNG and described by Claude → the character row */
export async function uploadCharacter(file) {
  if (!file) throw new ApiError('No picture came with the upload.');
  const okType = /^image\/(png|jpeg|webp)$/.test(file.type || '') || /\.(png|jpe?g|webp)$/i.test(file.name || '');
  if (!okType) throw new ApiError('Frontier cannot read that file as a picture — use PNG, JPG or WebP.');
  if (file.size > CHAR_MAX_BYTES) throw new ApiError('That picture is over 20 MB — export a smaller one.');
  const fd = new FormData();
  fd.append('file', file);
  let r;
  try { r = await api('/api/characters', { method: 'POST', body: fd }); }
  catch (e) {
    if (e instanceof ApiError && e.status === 0) throw new ApiError('The upload did not go through — is Frontier still running?', { status: 0 });
    throw e;
  }
  _chars = null;
  if (!r || !r.character) throw new ApiError('The upload did not go through.');
  return r.character;
}
/** classic pickChar(rel, fillWords): the channel's own picture keeps the channel's words; an upload brings Claude's */
export function characterWords(c, rel, list) {
  const x = (list || []).find(k => k.rel === rel) || {};
  return rel && c && rel === c.character_image ? (c.character || '') : (x.text || CHAR_GENERIC);
}

function characterBrowser({ style, current, mode = 'page', onChange, onUse }) {
  const st = { style, chars: [], pick: '', text: '', touched: false, busy: false, err: null, token: 0, c: null };
  const el = h(`<div class="chb" data-mode="${mode}">
    <div class="chb-main">
      <div class="chb-grid" role="group" aria-label="Characters"></div>
      <input type="file" class="chb-file" accept="${CHAR_ACCEPT}" hidden>
    </div>
    <div class="chb-side">
      <div class="chb-detail"></div>
      <div class="field chb-words">
        <div class="chb-words-head"><label class="field-label" for="chb-ta-${mode}">The same person in words</label>
          <button type="button" class="btn ghost xs chb-reset" hidden>${icon('undo', 14)}<span>Use the picture’s words</span></button></div>
        <textarea id="chb-ta-${mode}" class="textarea chb-ta" rows="7" spellcheck="false" placeholder="${esc(CHAR_PLACEHOLDER)}" maxlength="4000"></textarea>
        <div class="field-hint">${esc(CHAR_WORDS_HINT)}</div>
      </div>
      <p class="chb-note">${icon('info', 14)}<span>${esc(CHAR_NOTE)}</span></p>
      ${mode === 'page' ? '<div class="chb-actions"></div>' : ''}
    </div>
  </div>`);
  const grid = $('.chb-grid', el), file = $('.chb-file', el), ta = $('.chb-ta', el), detail = $('.chb-detail', el), reset = $('.chb-reset', el);
  const syncReset = () => { reset.hidden = !st.pick || ta.value.trim() === characterWords(st.c, st.pick, st.chars).trim(); };
  let destroyed = false;
  const own = () => (st.c && st.c.character_image) || '';
  const sorted = () => [...st.chars].sort((a, b) => (b.rel === own()) - (a.rel === own()) || (b.mtime || 0) - (a.mtime || 0));
  const value = () => {
    const x = st.chars.find(k => k.rel === st.pick) || {};
    return { image: st.pick, text: ta.value.trim(), src: x.src || '', label: x.rel === own() ? 'This channel’s character' : (x.label || ''), touched: st.touched, style: st.style };
  };
  function changed(kind) {
    if (mode === 'page' && st.style && st.pick) ls.setRaw('fr.char.' + st.style, st.pick);
    onChange && onChange(value(), kind);
  }

  async function load(force = false) {
    const my = ++st.token;
    grid.innerHTML = Array.from({ length: mode === 'picker' ? 4 : 6 }, () => '<div class="chb-tile chb-sk skeleton" aria-hidden="true"></div>').join('');
    let ch = null;
    try { ch = await getChannels(); } catch { /* the list still loads */ }
    st.c = (ch && ch.byName[st.style]) || null;
    try {
      st.chars = await loadCharacters(force);
    } catch (e) {
      if (my !== st.token || destroyed) return;
      grid.replaceChildren(errorBox(e, () => load(true)));
      return;
    }
    if (my !== st.token || destroyed) return;
    const cur0 = typeof current === 'string' ? { image: current } : (current || {});
    const cur = { ...cur0, image: cur0.image || cur0.rel || '' };          // the composer passes {rel, text}
    current = null;
    const saved = st.style ? ls.raw('fr.char.' + st.style, '') : '';
    const has = rel => rel && st.chars.some(k => k.rel === rel);
    // classic pickChannel: the stored pick if that file still exists, else the channel's own picture
    st.pick = has(cur.image) ? cur.image : has(saved) ? saved : (own() && has(own()) ? own() : (sorted()[0] || {}).rel || '');
    if (cur.text) { ta.value = cur.text; st.touched = cur.touched !== undefined ? !!cur.touched : true; }
    else { ta.value = characterWords(st.c, st.pick, st.chars); st.touched = st.pick !== own(); }
    draw();
    syncReset();
    onChange && onChange(value(), 'load');
  }
  function draw() {
    const list = sorted();
    grid.innerHTML = list.map(x => {
      const isOwn = x.rel === own();
      return `<button type="button" class="chb-tile" data-rel="${esc(x.rel)}" aria-pressed="${x.rel === st.pick}" title="${esc(x.file || '')}">
        <span class="chb-img"><img src="${esc(x.src)}" alt="" loading="lazy" decoding="async"></span>
        <span class="chb-cap">${isOwn ? 'This channel’s character' : esc(x.label || 'character')}</span>
        ${x.rel === st.pick ? `<span class="chb-check">${icon('check', 14)}</span>` : ''}
      </button>`;
    }).join('') + `<button type="button" class="chb-tile chb-up${st.busy ? ' busy' : ''}" ${st.busy ? 'aria-busy="true" disabled' : ''}>
        <span class="chb-up-ic">${st.busy ? '<span class="spinner"></span>' : icon('upload', 20)}</span>
        <span class="chb-cap">${st.busy ? 'Reading your character…' : 'Upload your own'}</span>
        <small>${st.busy ? 'Claude is describing the picture' : 'PNG, JPG or WebP · or drop it here'}</small>
      </button>`;
    drawDetail();
  }
  function drawDetail() {
    const x = st.chars.find(k => k.rel === st.pick);
    if (!detail) return;
    if (!x) { detail.innerHTML = st.chars.length ? '' : `<p class="subtle">No characters yet — upload a picture of yours.</p>`; return; }
    const isOwn = x.rel === own();
    detail.innerHTML = `<div class="chb-hero"><img src="${esc(x.src)}" alt="" decoding="async"></div>
      <div class="chb-hero-text"><b>${isOwn ? 'This channel’s character' : esc(x.label || 'character')}</b>
      <span class="subtle">${isOwn ? esc(shortLabel(st.c)) : x.channel ? 'from ' + esc(shortLabel(((channelsCached() || {}).byName || {})[x.channel]) || x.channel) : 'uploaded ' + esc(fmt.ago(x.mtime))}</span>
      <span class="mono subtle chb-rel">assets/${esc(x.rel)}</span></div>`;
  }
  function pick(rel) {
    if (!rel || rel === st.pick) return;          // a second click keeps words you typed (the classic re-filled them)
    st.pick = rel;
    // the words must describe the picture, so they follow the pick (classic fillWords = true on a click)
    ta.value = characterWords(st.c, rel, st.chars);
    st.touched = rel !== own();
    for (const b of $$('.chb-tile[data-rel]', grid)) {
      const on = b.dataset.rel === rel;
      b.setAttribute('aria-pressed', String(on));
      const chk = $('.chb-check', b);
      if (on && !chk) b.append(h(`<span class="chb-check">${icon('check', 14)}</span>`));
      if (!on && chk) chk.remove();
    }
    drawDetail();
    syncReset();
    changed('pick');
  }
  async function doUpload(f) {
    if (!f || st.busy) return;
    st.busy = true; draw();
    try {
      const x = await uploadCharacter(f);
      st.chars = await loadCharacters(true).catch(() => [...st.chars, x]);
      if (!st.chars.some(k => k.rel === x.rel)) st.chars.push(x);
      st.busy = false;
      draw();
      pick(x.rel);
      ui.toast('Character added', { kind: 'ok', description: x.text ? 'Claude described it — check the words before you use it.' : 'Describe the person in words below.' });
    } catch (e) {
      st.busy = false; draw();
      ui.toast(e.message || 'The upload did not go through.', { kind: 'err' });
    }
  }
  grid.addEventListener('click', e => {
    const up = e.target.closest('.chb-up');
    if (up) { if (!st.busy) file.click(); return; }
    const b = e.target.closest('.chb-tile[data-rel]');
    if (b) pick(b.dataset.rel);
  });
  grid.addEventListener('dblclick', e => { if (e.target.closest('.chb-tile[data-rel]') && mode === 'picker' && onUse) onUse(value()); });
  grid.addEventListener('keydown', e => {
    const t = e.target.closest('.chb-tile');
    if (!t) return;
    const tiles = $$('.chb-tile', grid), i = tiles.indexOf(t);
    let n = -1;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') n = Math.min(tiles.length - 1, i + 1);
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') n = Math.max(0, i - 1);
    if (n >= 0 && n !== i) { e.preventDefault(); tiles[n].focus(); }
  });
  file.addEventListener('change', () => { const f = file.files && file.files[0]; file.value = ''; doUpload(f); });
  // drop a picture anywhere on the grid
  grid.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); grid.classList.add('drop'); } });
  grid.addEventListener('dragleave', e => { if (!grid.contains(e.relatedTarget)) grid.classList.remove('drop'); });
  grid.addEventListener('drop', e => {
    if (!e.dataTransfer || !e.dataTransfer.files.length) return;
    e.preventDefault(); grid.classList.remove('drop');
    doUpload(e.dataTransfer.files[0]);
  });
  ta.addEventListener('input', () => { st.touched = true; syncReset(); onChange && onChange(value(), 'words'); });
  reset.addEventListener('click', () => {
    ta.value = characterWords(st.c, st.pick, st.chars);
    st.touched = st.pick !== own();
    syncReset();
    ta.focus();
    onChange && onChange(value(), 'words');
  });

  load();
  return {
    el, value, load,
    setStyle(s) { if (s === st.style) return; st.style = s; st.touched = false; load(); },
    actions: $('.chb-actions', el),
    own,
    destroy() { destroyed = true; st.token++; },
  };
}

/**
 * The composer's character picker (Options → Character, + menu → Character).
 * openCharacterPicker({style, current: rel | {image|rel, text, touched}, onPick({image, rel, text, src, label, touched}), persist = true})
 *   → {close}. `image` is the rel path ('characters/<file>') that /api/run takes as character_image; `text` is
 *   `character`. On "Use" it saves fr.char.<style> (classic pickChar); persist:false leaves it alone.
 */
export async function openCharacterPicker({ style = '', current, onPick, persist = true } = {}) {
  let ch = null;
  try { ch = await getChannels(); } catch { /* shown in the browser */ }
  const c = ch && style ? ch.byName[style] : null;
  const foot = h(`<div style="display:contents">
    <button type="button" class="btn" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="use" disabled>Use this character</button></div>`);
  const done = v => {
    if (!v || !v.image) return;
    if (style && persist) ls.setRaw('fr.char.' + style, v.image);
    m.close();
    const out = { image: v.image, rel: v.image, text: v.text, src: v.src, label: v.label, touched: v.touched };
    try { onPick && onPick(out); } catch (e) { console.error(e); }
    if (!onPick) bus.emit('pick-character', { style, ...out });
  };
  const browser = characterBrowser({
    style, current, mode: 'picker',
    onChange(v) { foot.querySelector('[data-a=use]').disabled = !v.image; },
    onUse: done,
  });
  const m = ui.modal({
    title: 'Your character', subtitle: 'The person in every picture. Pick one, or upload your own.' + (c && !c.character ? ` ${shortLabel(c)} has no recurring character, so it only uses one if you send it.` : ''),
    size: 'lg', className: 'chp-modal', body: browser.el, footer: foot,
    initialFocus: () => browser.el.querySelector('.chb-tile[aria-pressed=true]') || browser.el.querySelector('.chb-tile'),
    onClose: () => browser.destroy(),
  });
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => m.close());
  foot.querySelector('[data-a=use]').addEventListener('click', () => done(browser.value()));
  return { close: m.close };
}

// ── shared bits ────────────────────────────────────────────────────────────────────────────────
function errorBox(e, retry) {
  const msg = (e && e.message) || 'Something went wrong.';
  const el = h(`<div class="callout err avb-err">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t load this</b><p>${esc(msg)}</p><p class="fix"><button type="button" class="btn sm">${icon('refresh', 14)}<span>Try again</span></button></p></div></div>`);
  $('button', el).addEventListener('click', retry);
  return el;
}

/**
 * "Add your own presenter": there is no upload route for presenters (each needs its words — gender, niches, persona,
 * room — as well as the picture), so this explains the exact steps with Claude Code and reloads the library after.
 */
function addPresenterHelp({ onReload } = {}) {
  const prompt = 'Add my photo as a Frontier AI presenter. The photo is at <path to your photo>. '
    + 'Save it as a 16:9 landscape PNG, 1672×941 like the others, at assets/avatars/<id>.png (id = a short lowercase name). '
    + 'Then add an entry for it to assets/avatars/avatars.json with "id", "gender" ("male" or "female"), "niches" (a few topics), '
    + '"file" ("<id>.png"), a one-line "persona" (age, look, clothes, pose) and the "room" behind them.';
  const body = h(`<div class="av-help">
    <p>Presenters live in <code class="inline">assets/avatars/</code>: one 16:9 PNG each, listed in <code class="inline">assets/avatars/avatars.json</code>. There is no upload button — besides the picture, every presenter needs a few words (gender, niches, a persona and the room), so Claude Code adds them with you:</p>
    <ol class="av-help-steps">
      <li>Open the Frontier folder in Claude Code.</li>
      <li>Paste this, with the path to your photo filled in:
        <div class="av-help-prompt"><p>${esc(prompt)}</p><button type="button" class="btn sm" data-a="copy">${icon('copy', 14)}<span>Copy</span></button></div></li>
      <li>Come back here and press <b>Reload the presenters</b> — your face is in the grid. ♥ it to keep it first.</li>
    </ol>
    <p class="subtle">A sharp, well-lit photo facing the camera, from the chest up, works best. The face appears in your videos, so use your own or one you have the rights to.</p>
  </div>`);
  const foot = h(`<div style="display:contents">
    <button type="button" class="btn ghost" data-a="close">Close</button>
    <button type="button" class="btn primary" data-a="reload">${icon('refresh', 16)}<span>Reload the presenters</span></button></div>`);
  $('[data-a=copy]', body).addEventListener('click', () => copyText(prompt));
  const m = ui.modal({ title: 'Add your own presenter', size: 'md', body, footer: foot, initialFocus: () => $('[data-a=copy]', body) });
  $('[data-a=close]', foot).addEventListener('click', () => m.close());
  $('[data-a=reload]', foot).addEventListener('click', () => {
    m.close();
    _lib.clear();
    try { onReload && onReload(); } catch (e) { console.error(e); }
    ui.toast('Presenters reloaded', { kind: 'ok', description: 'A presenter you just added shows in the grid — check Everyone if a tab hides it.', timeout: 3200 });
  });
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// THE PAGE
// ═══════════════════════════════════════════════════════════════════════════════════════════════
async function useInVideo({ style, studio, presenter, character }) {
  const ch = channelsCached();
  const c = ch && ch.byName[style];
  const tab = studio || (c ? presenterStudio(c) : 'avatar');
  if (presenter) savePresenter(style, presenter);
  if (character) ls.setRaw('fr.char.' + style, character.image);
  const ok = await withDraft(m => {
    if (typeof m.setStudio === 'function' && (typeof m.studio !== 'function' || m.studio() !== tab)) m.setStudio(tab);
    if (typeof m.setStyle === 'function') m.setStyle(style);
    if (presenter && typeof m.setFeat === 'function') m.setFeat('avatar', true);
    return true;
  });
  if (!ok) { ls.setRaw('fr.tab', tab); ls.setRaw('fr.ch', style); ls.setRaw('fr.ch.' + tab, style); }
  afterHome(() => {
    if (presenter) bus.emit('pick-avatar', { style, id: presenter.id, name: presenter.name, seconds: presenter.seconds, count: presenter.count });
    if (character) bus.emit('pick-character', { style, ...character });
    bus.emit('focus-composer');
  });
  if (presenter) ui.toast(`Presenter: ${presenter.name}`, { kind: 'ok', description: `${shortLabel(c) || style} · ${presenter.seconds} s · ${presenter.count === 1 ? 'intro only' : presenter.count + ' appearances'}` });
  else if (character) ui.toast('Character set', { kind: 'ok', description: shortLabel(c) || style });
}

/**
 * if the composer is on this style right now, keep it in step with picks made here. Only the pick follows:
 * 'pick-avatar' would also switch the presenter ON, and browsing faces must never add a paid intro — that is
 * for "Make a video with …" and the composer's own picker.
 */
const syncDraft = debounce((style, payload) => {
  withDraft(m => {
    const c = typeof m.channel === 'function' ? m.channel() : null;
    if (c && c.name === style && typeof m.setAvatar === 'function') m.setAvatar({ id: payload.id, seconds: payload.seconds, count: payload.count });
  });
}, 300);
/** the same for the Characters tab: the composer on this style takes the picked character and its words */
const syncCharDraft = debounce((style, v) => {
  withDraft(m => {
    const c = typeof m.channel === 'function' ? m.channel() : null;
    if (c && c.name === style && v.image) bus.emit('pick-character', { style, image: v.image, rel: v.image, text: v.text, touched: v.touched });
  });
}, 300);

function pageStyle(list, query, key, fallbacks) {
  const ok = n => n && list.some(c => c.name === n);
  for (const n of [query, ls.raw(key, ''), ...fallbacks.map(k => ls.raw(k, ''))]) if (ok(n)) return n;
  return list[0] ? list[0].name : '';
}

export default {
  id: 'avatars',
  title: 'AI Avatars',
  icon: 'avatar',
  async render(root, route) {
    const q = (route && route.query) || {};
    // one AI-avatar channel, step by step (channels.js): #/avatars/c/<id>?s=<step>
    const params = (route && route.params) || [];
    if (params[0] === 'c' && params[1]) {
      const m = await import('../channels.js');
      return m.renderWorkspace(root, params[1], q);
    }
    const TABS = ['channels', 'library', 'presenters', 'characters'];
    let tab = TABS.includes(q.tab) ? q.tab : (q.style ? 'presenters' : 'channels');
    root.innerHTML = `<div class="page av-page">
      <header class="page-head">
        <div class="ph-icon">${icon('avatar', 20)}</div>
        <div class="ph-text"><h1>AI Avatars</h1><p>Launch AI-avatar channels — translate one that already works, or start a new one from the channels that win. Your presenters and characters live here too.</p></div>
        <div class="ph-actions"><button type="button" class="btn ghost sm av-addhelp">${icon('plus', 16)}<span>Add your own presenter</span></button><button type="button" class="btn primary sm av-newch">${icon('plus', 16)}<span>New channel</span></button></div>
      </header>
      <div class="tabs av-tabs" role="tablist" aria-label="AI Avatars">
        <button type="button" class="tab" role="tab" id="avtab-channels" aria-controls="avpane-channels" data-t="channels">${icon('rocket', 16)}Channels</button>
        <button type="button" class="tab" role="tab" id="avtab-library" aria-controls="avpane-library" data-t="library">${icon('globe', 16)}Library</button>
        <button type="button" class="tab" role="tab" id="avtab-presenters" aria-controls="avpane-presenters" data-t="presenters">${icon('avatar', 16)}Presenters<span class="count av-n-p"></span></button>
        <button type="button" class="tab" role="tab" id="avtab-characters" aria-controls="avpane-characters" data-t="characters">${icon('user', 16)}Characters<span class="count av-n-c"></span></button>
      </div>
      <section class="av-pane" id="avpane-channels" role="tabpanel" aria-labelledby="avtab-channels"></section>
      <section class="av-pane" id="avpane-library" role="tabpanel" aria-labelledby="avtab-library"></section>
      <section class="av-pane" id="avpane-presenters" role="tabpanel" aria-labelledby="avtab-presenters"></section>
      <section class="av-pane" id="avpane-characters" role="tabpanel" aria-labelledby="avtab-characters"></section>
    </div>`;
    const pageEl = root.firstElementChild;
    wireThumbFallback(pageEl);
    let pBrowser = null, cBrowser = null;
    $('.av-addhelp', pageEl).addEventListener('click', () => addPresenterHelp({ onReload: () => { if (pBrowser) pBrowser.load(true); } }));
    $('.av-newch', pageEl).addEventListener('click', () => import('../channels.js').then(m => m.openNewChannel({})));
    const paneP = $('#avpane-presenters', pageEl), paneC = $('#avpane-characters', pageEl);
    const paneCh = $('#avpane-channels', pageEl), paneL = $('#avpane-library', pageEl);
    let chMounted = false, libMounted = false;
    function mountLaunch(t) {
      if (t === 'channels' && !chMounted) { chMounted = true; paneCh.append(ui.skeleton('card', 3)); import('../channels.js').then(m => { paneCh.replaceChildren(); m.mountChannels(paneCh); }).catch(e => paneCh.replaceChildren(errorBox(e, () => location.reload()))); }
      if (t === 'library' && !libMounted) { libMounted = true; paneL.append(ui.skeleton('card', 8)); import('../channels.js').then(m => { paneL.replaceChildren(); m.mountLibrary(paneL); }).catch(e => paneL.replaceChildren(errorBox(e, () => location.reload()))); }
    }
    if (tab === 'channels' || tab === 'library') { setTab(tab); }
    paneP.append(ui.skeleton('card', 6));

    let ch;
    try { ch = await getChannels(); }
    catch (e) {
      paneP.replaceChildren(errorBox(e, () => router.go('/avatars', { force: true })));
      paneC.replaceChildren();
      setTab(tab);
      return () => {};
    }
    if (!root.isConnected) return () => {};

    const pStyles = presenterStyles(ch), cStyles = characterStyles(ch);
    let pStyle = pageStyle(pStyles, q.style, 'fs.avStyle', ['fr.ch.avatar', 'fr.ch']);
    let cStyle = pageStyle(cStyles, q.style, 'fs.charStyle', ['fr.ch']);

    // ── presenters pane ──
    const forP = h(`<div class="av-for">
      <span class="av-for-label">Presenter for</span>
      <button type="button" class="pill av-style" aria-haspopup="listbox" aria-expanded="false"></button>
      <span class="av-for-note subtle">Picks are kept per style.</span>
    </div>`);
    const pillP = $('.av-style', forP);
    function drawPillP() {
      const c = ch.byName[pStyle];
      pillP.innerHTML = c ? `${styleThumb(c, 'thumb sty-thumb')}<span class="label">${esc(shortLabel(c))}</span>${icon('chevron-down', 16).replace('class="i', 'class="chev i')}` : '<span class="label">No style</span>';
    }
    pillP.addEventListener('click', () => stylePopover(pillP, pStyles, pStyle, name => {
      if (name === pStyle) return;
      pStyle = name; ls.setRaw('fs.avStyle', name); drawPillP();
      const c = ch.byName[name];
      pBrowser.setStyle(name, presenterStudio(c));
      history.replaceState(null, '', `#/avatars?tab=presenters&style=${encodeURIComponent(name)}`);
    }, { label: 'Styles with a presenter', groupOf: c => presenterStudio(c) === 'avatar' ? 'AI Avatar studio' : '3D studio' }));
    paneP.replaceChildren(forP);
    if (!pStyles.length) {
      paneP.append(ui.empty({ icon: 'avatar', title: 'No style uses a presenter', text: 'Presenters open videos of the AI Avatar and 3D styles. None is installed on this computer.' }));
    } else {
      drawPillP();
      pBrowser = presenterBrowser({
        style: pStyle, studio: presenterStudio(ch.byName[pStyle]), mode: 'page',
        onChange(v, kind) {
          const n = $('.av-n-p', pageEl);
          if (kind === 'load' && n) loadPresenters(pStyle).then(l => { n.textContent = String(l.avatars.length); }).catch(() => {});
          if (kind !== 'load' && v.id) syncDraft(v.style, { style: v.style, id: v.id, name: v.name, seconds: v.seconds, count: v.count });
        },
        onUse(v) { if (v.id) useInVideo({ style: v.style, studio: presenterStudio(ch.byName[v.style]), presenter: v }); },
      });
      paneP.append(pBrowser.el);
    }

    // ── characters pane ──
    function mountCharacters() {
      if (cBrowser) return;
      const forC = h(`<div class="av-for">
        <span class="av-for-label">Character for</span>
        ${cStyles.length ? '<button type="button" class="pill av-style" aria-haspopup="listbox" aria-expanded="false"></button>' : '<span class="badge">no style uses one</span>'}
        <span class="av-for-note subtle">${cStyles.length ? 'Only styles built on a recurring character use one — ' + esc(cStyles.map(shortLabel).join(', ')) + '.' : 'Styles built on a recurring character (look.character) use these.'}</span>
      </div>`);
      const pillC = $('.av-style', forC);
      const drawPillC = () => { const c = ch.byName[cStyle]; if (pillC && c) pillC.innerHTML = `${styleThumb(c, 'thumb sty-thumb')}<span class="label">${esc(shortLabel(c))}</span>${icon('chevron-down', 16).replace('class="i', 'class="chev i')}`; };
      if (pillC) {
        drawPillC();
        pillC.addEventListener('click', () => stylePopover(pillC, cStyles, cStyle, name => {
          if (name === cStyle) return;
          cStyle = name; ls.setRaw('fs.charStyle', name); drawPillC(); cBrowser.setStyle(name);
          history.replaceState(null, '', `#/avatars?tab=characters&style=${encodeURIComponent(name)}`);
        }, { label: 'Styles with a character' }));
      }
      cBrowser = characterBrowser({
        style: cStyle, mode: 'page',
        onChange(v, kind) {
          const n = $('.av-n-c', pageEl);
          if (kind === 'load' && n) loadCharacters().then(l => { n.textContent = String(l.length); }).catch(() => {});
          if (kind !== 'load' && v.image && v.style) syncCharDraft(v.style, v);
          drawCharActions(v);
        },
      });
      function drawCharActions(v) {
        const box = cBrowser && cBrowser.actions;
        if (!box) return;
        const c = ch.byName[cStyle];
        box.innerHTML = c && c.character
          ? `<button type="button" class="btn primary block chb-use" ${v.image ? '' : 'disabled'}>${icon('video', 16)}<span>Make a ${esc(shortLabel(c))} video with this character</span></button>
             <button type="button" class="btn ghost sm chb-copy">${icon('copy', 14)}<span>Copy the words</span></button>`
          : `<button type="button" class="btn ghost sm chb-copy">${icon('copy', 14)}<span>Copy the words</span></button>`;
      }
      paneC.replaceChildren(forC, cBrowser.el);
      cBrowser.el.addEventListener('click', e => {
        if (e.target.closest('.chb-copy')) {
          copyText(cBrowser.value().text);
        } else if (e.target.closest('.chb-use')) {
          const v = cBrowser.value();
          if (v.image) useInVideo({ style: cStyle, character: { image: v.image, text: v.text, src: v.src, label: v.label, touched: v.touched } });
        }
      });
    }

    // ── tabs ──
    function setTab(t, { focus = false } = {}) {
      tab = t;
      for (const b of $$('.av-tabs .tab', pageEl)) {
        const on = b.dataset.t === t;
        b.setAttribute('aria-selected', String(on));
        b.tabIndex = on ? 0 : -1;
        if (on && focus) b.focus();
      }
      paneCh.hidden = t !== 'channels';
      paneL.hidden = t !== 'library';
      paneP.hidden = t !== 'presenters';
      paneC.hidden = t !== 'characters';
      mountLaunch(t);
      if (t === 'characters' && ch) mountCharacters();
    }
    function tabUrl(t) {
      if (t === 'channels') return '#/avatars';
      if (t === 'library') return '#/avatars?tab=library';
      const s = t === 'characters' ? cStyle : pStyle;
      return `#/avatars?tab=${t}&style=${encodeURIComponent(s || '')}`;
    }
    $('.av-tabs', pageEl).addEventListener('click', e => {
      const b = e.target.closest('.tab');
      if (!b || b.dataset.t === tab) return;
      setTab(b.dataset.t);
      history.replaceState(null, '', tabUrl(b.dataset.t));
    });
    $('.av-tabs', pageEl).addEventListener('keydown', e => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      const i = TABS.indexOf(tab), next = TABS[(i + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length];
      setTab(next, { focus: true });
      history.replaceState(null, '', tabUrl(next));
    });
    setTab(tab);
    // the character count shows before the tab is opened
    loadCharacters().then(l => { const n = $('.av-n-c', pageEl); if (n) n.textContent = String(l.length); }).catch(() => {});

    return () => { pBrowser && pBrowser.destroy(); cBrowser && cBrowser.destroy(); };
  },
};
