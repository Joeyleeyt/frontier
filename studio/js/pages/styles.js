// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/styles.js (P2)
// The style library — the classic #styleLib, promoted to a page (#/styles) and a picker modal
// (openStylePicker). Ported 1:1 from ui.html: CAT_BY_NAME categories, PIN_3D order, the featured
// ✨ AI Style entry (auto_style), the search "hay", libNav arrow navigation, reference stills →
// stills grabbed from the sample (one hidden video at a time) → the name set in type, the
// plain_sample rule (?plain=1 under PRODUCTION) and the sample lightbox.
// A card opens a detail sheet (deep link #/styles?s=<name>, #/styles?s=ai for ✨ AI Style).
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, bus, router, ui, icon, hoverPreview, lightbox, stopPreviews, copyText, canHover } from '../core.js';
import { getChannels, sampleUrl, posterUrl } from '../data.js';
import * as V6 from '../v6/estimates.js';                      // engine v6: measured render time per card
import * as SC from './stylecopy.js';                           // "Copy a style": its tile, job tiles, modal, sheet

// ── constants (classic, verbatim) ─────────────────────────────────────────────────────────────
export const AI_LINE = 'Designs every video’s own look from its title: it learns the look from a viral video in your niche, '
  + 'follows your extra instructions like a prompt, picks light leaks, old TVs or maps where they fit — '
  + 'with real footage matched to every sentence.';
export const AI_SHORT = 'A new look for every title, learned from a viral video in your niche.';
export const LIB_CATS = [['yours', 'Your styles'], ['documentary', 'Documentary'], ['story', 'Story & character'], ['presenter', 'Presenter / avatar'],
  ['explainer', 'Explainer & data'], ['regional', 'Regional / language'], ['3d', '3D']];
const CAT_LABEL = Object.fromEntries(LIB_CATS);
// the one table by name: /api/channels has no field that tells a story or an explainer channel from a documentary
export const CAT_BY_NAME = {
  jung: 'story', stories: 'story', legend: 'story',
  kinetic: 'explainer', atlas: 'explainer', horizon: 'explainer', folio: 'explainer',
  hustle: 'explainer', tape: 'explainer',
};
// inside 3D: 3D first, NOCTURNE right after it, then QUEST, then any other 3D style in the catalogue's order
export const PIN_3D = { '3d': 0, nocturne: 1, quest: 2 };
export const STUDIO_LABEL = { production: 'Frontier Production', avatar: 'AI Avatar', '3d': 'Frontier 3D' };
const STUDIO_KEYS = ['production', 'avatar', '3d'];
const STUDIO_SEG = [['production', 'Production'], ['avatar', 'AI Avatar'], ['3d', '3D'], ['all', 'All']];
const AI_HAY = 'ai style auto automatic designs its own look viral niche';
const TAGS = { '3d': ['3D', 'cube'], footage: ['Real footage', 'film'], maps: ['Maps', 'map'], avatar: ['Avatar', 'avatar'] };
const POSTER_T = [1.5, 6, 12];

// ── small helpers (classic) ───────────────────────────────────────────────────────────────────
/** "DOSSIER — true crime & internet mysteries" → ["DOSSIER", "true crime & internet mysteries"] */
export function splitLabel(l) {
  l = String(l || '');
  const i = l.indexOf(' — ');
  return i > 0 ? [l.slice(0, i), l.slice(i + 3)] : [l, ''];
}
/** a tile's price line: the first clause ("about $0.08 a minute…"); the whole text goes in the detail */
export function shortCost(s) {
  s = String(s || '');
  const m = s.search(/[;(]| with | plus /);
  return m > 12 ? s.slice(0, m).trim().replace(/[,—-]$/, '').trim() + '…' : s;
}
export const hueOf = s => [...String(s)].reduce((hh, ch) => (hh * 31 + ch.charCodeAt(0)) % 360, 7);
const libNorm = s => String(s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
/** the studios a style lives in (classic tabChannels rule) */
export function studiosOf(c) {
  return (c && c.tabs && c.tabs.length) ? c.tabs : [(c && c.tab) || 'production'];
}
const inStudio = (c, tab) => tab === 'all' || studiosOf(c).includes(tab);
/** classic catOf — "Presenter / avatar" only for a style that lives in the AI Avatar studio: a style whose `tabs` keep it
 *  in Production (Modern Homes) is not a presenter style, whatever its default switches say */
export function catOf(c) {
  if (SC.isCopied(c)) return 'yours';                          // a style made by "Copy a style"
  const on = ((c.features || {}).on) || [], tabs = studiosOf(c);
  if (on.includes('threed') || tabs.includes('3d')) return '3d';
  if (c.language && c.language !== 'English') return 'regional';
  if (CAT_BY_NAME[c.name]) return CAT_BY_NAME[c.name];
  if (tabs.includes('avatar')) return 'presenter';
  return 'documentary';
}
/** the card tags, from what the style switches on by default (features.on) and its studios */
export function styleTags(c) {
  const on = ((c && c.features) || {}).on || [], tabs = studiosOf(c), out = [];
  if (on.includes('threed') || tabs.includes('3d')) out.push('3d');
  if (on.includes('youtube')) out.push('footage');
  if (on.includes('maps')) out.push('maps');
  // the presenter is never offered under Production (draft.js offeredOf), so a Production-only style gets no Avatar tag
  if (tabs.includes('avatar') || (on.includes('avatar') && tabs.some(t => t !== 'production'))) out.push('avatar');
  return out;
}
/** the sample a style plays: under PRODUCTION a style that also has a presenter plays it without the intro */
export function styleSample(c, tab) {
  return c && c.sample ? sampleUrl(c.name, tab === 'production' && !!c.plain_sample) : '';
}
const POSTER = {};          // sample url → a still taken from it (data: URL); '' = none. Per page load, like classic.
/** the best still for a style right now: its reference picture, else a still already grabbed from its sample, else '' */
export function stylePoster(c, tab = 'production') {
  if (!c) return '';
  if (c.reference) return posterUrl(c.name);
  return POSTER[styleSample(c, tab)] || '';
}
const nameOf = (c, ai) => ai ? '✨ AI Style' : splitLabel((c && (c.label || c.name)) || '')[0];

function entriesFor(chs, tab) {
  const list = chs.filter(c => inStudio(c, tab)), out = [];
  const ai = list.find(c => c.auto_style);
  if (ai) out.push({ k: 'ai:' + ai.name, c: ai, ai: true, cat: catOf(ai), i: -1 });
  list.forEach((c, i) => out.push({ k: c.name, c, ai: false, cat: catOf(c), i }));
  const ci = k => LIB_CATS.findIndex(x => x[0] === k);
  return out.sort((a, b) => (b.ai ? 1 : 0) - (a.ai ? 1 : 0) || ci(a.cat) - ci(b.cat)
    || ((PIN_3D[a.c.name] ?? 99) - (PIN_3D[b.c.name] ?? 99)) || a.i - b.i);
}
function hayOf(e) {
  const c = e.c;
  return libNorm([e.ai ? AI_HAY : '', c.label, c.name, c.tagline, c.description, (c.points || []).join(' '), c.language,
    CAT_LABEL[e.cat], e.cat === '3d' ? '3d gpu' : ''].join(' '));
}
/** the library in classic order for a studio ('production'|'avatar'|'3d'|'all'): [{k, c, ai, cat, i}] (extra export) */
export const styleEntries = (chs, tab) => entriesFor(chs || [], tab);
/** classic library search: every word must appear in the entry's hay (diacritics ignored) (extra export) */
export function styleSearch(entries, query) {
  const toks = libNorm(query).split(/\s+/).filter(Boolean);
  return (entries || []).filter(e => { const hy = hayOf(e); return toks.every(t => hy.includes(t)); });
}
/** 'ai', 'ai:<name>' or '<name>' → an entry ({k, c, ai, cat, i}) or null */
function entryOf(key, data) {
  if (!key || !data) return null;
  const chs = data.channels;
  if (key === 'ai' || key.startsWith('ai:')) {
    const n = key.slice(3), c = n && data.byName[n] && data.byName[n].auto_style ? data.byName[n] : chs.find(x => x.auto_style);
    return c ? { k: 'ai:' + c.name, c, ai: true, cat: catOf(c), i: -1 } : null;
  }
  const c = data.byName[key];
  return c ? { k: c.name, c, ai: false, cat: catOf(c), i: chs.indexOf(c) } : null;
}
const keyFor = (cur, data) => {
  const c = cur && cur.style && data && data.byName[cur.style];
  if (!c) return '';
  return c.auto_style && cur.auto ? 'ai:' + c.name : c.name;
};

// ── stills: reference → grabbed from the sample → the name set in type ──────────────────────────
function phHTML(c, grab) {
  const [nm] = splitLabel(c.label || c.name);
  return `<div class="media-ph st-ph" style="--h:${hueOf(c.name)}"${grab ? ` data-grab="${esc(grab)}" data-n="${esc(c.name)}"` : ''}>`
    + `<b>${esc(nm)}</b>${c.language && c.language !== 'English' ? `<small>${esc(c.language)}</small>` : ''}</div>`;
}
function posterHTML(c, tab) {
  if (c.reference) return `<img class="st-pst" data-n="${esc(c.name)}" data-tab="${esc(tab)}" src="${esc(posterUrl(c.name))}" alt="" loading="lazy" decoding="async">`;
  if (!c.sample) return phHTML(c);
  const u = styleSample(c, tab);
  return POSTER[u] ? `<img class="st-pst" data-n="${esc(c.name)}" src="${esc(POSTER[u])}" alt="" decoding="async">` : phHTML(c, POSTER[u] === '' ? '' : u);
}
let _byName = {};           // the last channels seen, for posterFail
function posterFail(img) {
  const c = _byName[img.dataset.n] || { name: img.dataset.n || '' };
  const u = styleSample(c, img.dataset.tab || 'production');
  const ph = h(c.sample && POSTER[u] !== '' ? phHTML(c, u) : phHTML(c));
  img.replaceWith(ph);
  grabPosters();
}
/* A sample without a still: one hidden video at a time seeks in, the frame becomes a small JPEG and the video is
   let go. Video elements left on a page hold the browser's few connections to Frontier and starve every picture
   behind them, so no tile keeps one. A sample that opens on black is looked at 1.5 s in, else 6 s, else 12 s. */
let GRABBING = false;
function grabPosters() {
  if (GRABBING) return;
  const ph = document.querySelector('.st-ph[data-grab]:not([data-grab=""])');
  if (!ph) return;
  const u = ph.dataset.grab, sel = `.st-ph[data-grab="${CSS.escape(u)}"]`;
  GRABBING = true;
  const v = document.createElement('video');
  v.muted = true; v.playsInline = true; v.preload = 'auto';
  let k = 0, over = false, to = 0;
  const finish = url => {
    if (over) return;
    over = true; clearTimeout(to);
    v.removeAttribute('src'); try { v.load(); } catch { /* ignore */ }
    POSTER[u] = url || '';
    $$(sel).forEach(x => {
      if (url) x.replaceWith(h(`<img class="st-pst" data-n="${esc(x.dataset.n || '')}" src="${url}" alt="" decoding="async">`));
      else x.removeAttribute('data-grab');
    });
    bus.emit('style-poster', { sample: u, url: url || '' });
    GRABBING = false;
    setTimeout(grabPosters, 0);
  };
  to = setTimeout(() => finish(''), 10000);
  v.onerror = () => finish('');
  v.onloadedmetadata = () => { v.currentTime = Math.min(POSTER_T[0], (v.duration || 3) / 2); };
  v.onseeked = () => {
    try {
      const cv = document.createElement('canvas'); cv.width = 384; cv.height = 216;
      const g = cv.getContext('2d'); g.drawImage(v, 0, 0, 384, 216);
      const d = g.getImageData(0, 0, 384, 216).data; let s = 0, m = 0;
      for (let i = 0; i < d.length; i += 4 * 61) { s += d[i] * 0.3 + d[i + 1] * 0.59 + d[i + 2] * 0.11; m++; }
      if (s / m < 28 && k + 1 < POSTER_T.length && POSTER_T[k + 1] < (v.duration || 0)) { v.currentTime = POSTER_T[++k]; return; }
      finish(cv.toDataURL('image/jpeg', 0.82));
    } catch { finish(''); }
  };
  v.src = u;
}
if (typeof document !== 'undefined') {
  document.addEventListener('error', e => {
    const t = e.target;
    if (t && t.tagName === 'IMG' && t.classList.contains('st-pst') && t.isConnected) posterFail(t);
  }, true);
}

// ── the draft (owned by P1's draft.js; the classic keys are the fallback while it is missing) ────
async function draftMod() {
  try { return await import('../draft.js'); } catch { return null; }
}
let _draft = null;
draftMod().then(m => { _draft = m; });
/** {style, auto, studio} the composer is on now */
function readCurrent(data) {
  let style = '', auto = null, studio = '';
  const d = _draft;
  if (d) {
    try { const c = typeof d.channel === 'function' ? d.channel() : null; style = (c && c.name) || ''; } catch { /* not ready */ }
    try { if (typeof d.isAI === 'function' && style) auto = !!d.isAI(); } catch { /* not ready */ }
    try { if (typeof d.studio === 'function') studio = d.studio() || ''; } catch { /* not ready */ }
  }
  if (!STUDIO_KEYS.includes(studio)) studio = ls.raw('fr.tab', 'production') || 'production';
  if (!STUDIO_KEYS.includes(studio)) studio = 'production';
  if (!style) style = ls.raw('fr.ch.' + studio, '') || ls.raw('fr.ch', '') || '';
  if (auto === null) auto = ls.raw('fr.auto', '') !== '0';
  if (data) {
    const list = data.channels.filter(c => inStudio(c, studio));
    if (!list.some(c => c.name === style)) {           // someone new starts on ✨ AI Style, else the studio's first style
      const first = list.find(c => c.auto_style) || list[0];
      style = first ? first.name : '';
    }
  }
  return { style, auto, studio };
}
/** go home, then run fn once the home page has rendered (same as the shell's palette) */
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
/** Use this style (the page): set the draft — studio first when the style lives elsewhere — then go home */
async function useStyle(ent, studio) {
  const c = ent.c, name = c.name;
  const auto = c.auto_style ? !!ent.ai : undefined;          // ✨ AI Style on, its plain tile off; others leave fr.auto alone
  const d = _draft || await draftMod();
  const set = () => {
    if (!d || typeof d.setStyle !== 'function') return false;
    try { d.setStyle(name, auto === undefined ? {} : { auto }); return true; } catch (e) { console.error(e); return false; }
  };
  let ok = false;
  if (d && typeof d.setStyle === 'function') {
    try {
      if (studio && typeof d.setStudio === 'function' && typeof d.studio === 'function' && d.studio() !== studio) d.setStudio(studio);
    } catch (e) { console.error(e); }
    ok = set();
  }
  if (!ok) {                                                  // the classic keys: the composer reads them when it loads
    const t = studio || ls.raw('fr.tab', 'production') || 'production';
    if (studio) ls.setRaw('fr.tab', studio);
    ls.setRaw('fr.ch', name);
    ls.setRaw('fr.ch.' + t, name);
    if (auto !== undefined) ls.setRaw('fr.auto', auto ? '1' : '0');
  }
  ui.toast(`Style: ${nameOf(c, ent.ai)}`, { kind: 'ok', timeout: 2600 });
  afterHome(() => { bus.emit('pick-style', name); if (auto !== undefined) set(); });
}

// ── what goes into a video of this style (classic offeredOf / featOn, read-only here) ─────────────
function offeredOf(c, tab, features) {
  const f = (c || {}).features || {};
  const o = f.offered || features.filter(x => !x.explicit).map(x => x.key);
  return tab === 'production' ? o.filter(k => k !== 'avatar') : o;
}
function featOnFor(c, tab, key, data, st) {
  const f = c.features || {}, offered = offeredOf(c, tab, data.features);
  if (!offered.includes(key)) return false;
  if (!((data.caps.features || {})[key] || { ok: true }).ok) return false;
  return key in st ? !!st[key] : (key === 'threed' ? false : (f.on || offered).includes(key));   // v6: 3D is never a default
}
function featureRows(c, tab, data) {
  const offered = offeredOf(c, tab, data.features);
  const list = data.features.filter(x => offered.includes(x.key));
  const st = ls.get('fr.feat2.' + c.name, {}) || {};
  const prices = data.prices || {};
  return list.map(x => {
    const cap = (data.caps.features || {})[x.key] || { ok: true };
    let on = featOnFor(c, tab, x.key, data, st);
    const blocked = x.key === 'depth' && offered.includes('ai_images') && !featOnFor(c, tab, 'ai_images', data, st);
    if (blocked) on = false;
    const pr = (prices.features || {})[x.key] || {};
    const perMin = x.key === 'ai_images' ? (c.pictures_per_min || 2.5) * (prices.picture || 0.01) : (pr.per_min || 0);
    const flat = ((prices.flat || {})[x.key] || {}).per_second || 0;
    const price = flat > 0 ? `≈ $${flat.toFixed(3)} a second`
      : perMin > 0.0005 ? `≈ $${perMin < 0.1 ? perMin.toFixed(3) : perMin.toFixed(2)}/min` : 'free';
    return { key: x.key, label: x.label || x.key, hint: x.hint || '', on, ok: cap.ok !== false, why: cap.why || '',
      blocked, child: !!(x.parent && offered.includes(x.parent)), price, note: pr.note || ((prices.flat || {})[x.key] || {}).note || '',
      mine: x.key in st };
  });
}

// ── card markup ───────────────────────────────────────────────────────────────────────────────
const curBadge = () => `<span class="badge st-cur">${icon('check', 12)}Current</span>`;
function cardHTML(e, ctx) {
  const c = e.c, [nm, sub] = splitLabel(c.label || c.name), cur = ctx.curKey === e.k;
  const line = c.auto_style ? 'One fixed look' + (c.tagline ? ' · ' + c.tagline : '') : (sub || c.tagline || c.description || '');
  const lang = c.language && c.language !== 'English' ? c.language : '';
  const sample = styleSample(c, ctx.sampleTab);
  const tags = styleTags(c);
  const page = ctx.mode === 'page';
  return `<div class="media-card st-card st-pick" role="button" tabindex="0" data-k="${esc(e.k)}" aria-pressed="${cur}"
      aria-label="${esc(nm + (line ? ' — ' + line : ''))}" aria-keyshortcuts="${sample ? 'P ' : ''}${page ? 'U' : 'I'}">
    <div class="media16x9 st-media"${sample ? ` data-sample="${esc(sample)}"` : ''}>
      ${posterHTML(c, ctx.sampleTab)}
      <div class="media-tl st-flags">${cur ? curBadge() : ''}${SC.cardBadge(c)}${lang ? `<span class="badge st-lang">${icon('globe', 12)}${esc(lang)}</span>` : ''}</div>
      <div class="media-tr st-acts">${page
        ? `<button type="button" class="btn xs st-glass" data-act="use" tabindex="-1" aria-label="Use ${esc(nm)}">Use</button>`
        : `<button type="button" class="btn xs icon st-glass" data-act="info" tabindex="-1" aria-label="Details of ${esc(nm)}" data-tip="Details">${icon('info', 14)}</button>`}</div>
      ${tags.length ? `<div class="media-bl st-tags">${tags.map(t => `<span class="st-tag">${icon(TAGS[t][1], 12)}${TAGS[t][0]}</span>`).join('')}</div>` : ''}
      ${sample ? `<button type="button" class="media-play" data-act="play" tabindex="-1" aria-label="Watch the ${esc(nm)} sample with sound">${icon('play-fill', 18)}</button>` : ''}
    </div>
    <div class="mc-body st-text">
      <div class="st-name">${esc(nm)}</div>
      ${line ? `<div class="st-line clamp-2">${esc(line)}</div>` : ''}
      ${c.cost ? `<div class="st-cost" title="${esc(c.cost)}">${esc(shortCost(c.cost))}</div>` : ''}
      ${V6.cardHTML(c)}
    </div>
  </div>`;
}
function aiHTML(e, ctx) {
  const c = e.c, cur = ctx.curKey === e.k, sample = styleSample(c, ctx.sampleTab);
  const [plain] = splitLabel(c.label || c.name);
  return `<div class="media-card st-ai st-pick" role="button" tabindex="0" data-k="${esc(e.k)}" aria-pressed="${cur}"
      aria-label="✨ AI Style — ${esc(AI_SHORT)}" aria-keyshortcuts="${sample ? 'P ' : ''}${ctx.mode === 'page' ? 'U' : 'I'}">
    <div class="st-ai-in">
      <div class="media16x9 st-media"${sample ? ` data-sample="${esc(sample)}"` : ''}>
        ${posterHTML(c, ctx.sampleTab)}
        <div class="media-tl st-flags"><span class="badge st-ai-badge">${icon('sparkles', 12)}AI Style</span>${cur ? curBadge() : ''}</div>
        ${sample ? `<button type="button" class="media-play" data-act="play" tabindex="-1" aria-label="Watch a sample with sound">${icon('play-fill', 18)}</button>` : ''}
      </div>
      <div class="st-ai-body">
        <span class="st-ai-kicker">${icon('star-fill', 12)}Recommended · the default</span>
        <h3 class="st-ai-title">✨ AI <span class="serif">Style</span></h3>
        <p class="st-ai-line">${esc(AI_LINE)}</p>
        ${c.cost ? `<p class="st-cost">${esc(c.cost)}</p>` : ''}
        ${V6.cardHTML(c)}
        <div class="st-ai-acts">
          <button type="button" class="btn primary sm st-ai-use" data-act="use" tabindex="-1">${cur ? `${icon('check', 14)}<span>Your style</span>` : `${icon('sparkles', 14)}<span>Use AI Style</span>`}</button>
          <span class="st-ai-alt">Want one fixed look instead? Pick <button type="button" class="st-ai-plain" data-act="plain" tabindex="-1">${esc(plain)}</button> or any style below.</span>
        </div>
      </div>
    </div>
  </div>`;
}

// ── the wall: toolbar + grid, shared by the page and the picker ────────────────────────────────
/**
 * createWall({mode:'page'|'picker', tab, current:{style, auto}, homeTab, scroller, onPrimary(ent), onUse(ent),
 *             onDetails(ent), onSubtitle(text)}) → {el, input, ready, setCurrent, data, entry, studioFor, destroy}
 */
function createWall(o) {
  const W = {
    mode: o.mode, tab: STUDIO_KEYS.includes(o.tab) || o.tab === 'all' ? o.tab : 'production',
    homeTab: STUDIO_KEYS.includes(o.homeTab) ? o.homeTab : (STUDIO_KEYS.includes(o.tab) ? o.tab : 'production'),
    cat: 'all', cur: { ...(o.current || {}) }, data: null, entries: new Map(), hp: [], io: null, destroyed: false,
  };
  const page = W.mode === 'page';
  const el = h(`<div class="st-wall" data-mode="${W.mode}">
    <div class="st-sentinel" aria-hidden="true"></div>
    <div class="st-toolbar">
      <div class="st-tb-row">
        <div class="search st-search" role="search">
          ${icon('search', 16)}
          <input type="search" spellcheck="false" autocomplete="off" placeholder="Search — true crime, 3D, maps, sports, Polish…" aria-label="Search styles">
          <button type="button" class="btn icon ghost xs search-clear" aria-label="Clear the search" hidden>${icon('x', 14)}</button>
        </div>
        <div class="seg st-studios" role="group" aria-label="Studio">
          ${STUDIO_SEG.map(([k, l]) => `<button type="button" data-tab="${k}" aria-pressed="${W.tab === k}">${esc(l)}<span class="st-n"></span></button>`).join('')}
        </div>
      </div>
      <div class="chips scroll st-cats" role="toolbar" aria-label="Categories" hidden></div>
    </div>
    <div class="st-body" aria-busy="true"></div>
    <p class="st-legend" aria-hidden="true">
      <span><kbd class="kbd">↑</kbd><kbd class="kbd">↓</kbd><kbd class="kbd">←</kbd><kbd class="kbd">→</kbd> move</span>
      <span><kbd class="kbd">↵</kbd> ${page ? 'details' : 'pick'}</span>
      <span><kbd class="kbd">P</kbd> sample with sound</span>
      <span><kbd class="kbd">${page ? 'U' : 'I'}</kbd> ${page ? 'use it' : 'details'}</span>
    </p>
  </div>`);
  const input = $('input', el), clear = $('.search-clear', el), body = $('.st-body', el), chips = $('.st-cats', el);
  const toolbar = $('.st-toolbar', el), seg = $('.st-studios', el);
  W.el = el; W.input = input; W.body = body;
  body.append(ui.skeleton('card', 8));

  const sampleTab = () => (W.tab === 'all' ? W.homeTab : W.tab);
  const ctx = () => ({ mode: W.mode, sampleTab: sampleTab(), curKey: keyFor(W.cur, W.data) });
  // the studio a pick belongs to: the filtered studio, else the composer's, else the style's first
  const studioFor = c => (W.tab !== 'all' && inStudio(c, W.tab) ? W.tab : inStudio(c, W.homeTab) ? W.homeTab : studiosOf(c)[0]);
  const takeCurrent = cur => {
    W.cur = { ...(cur || {}) };
    if (STUDIO_KEYS.includes(W.cur.studio)) W.homeTab = W.cur.studio;
  };

  function releaseMedia() {
    W.hp.forEach(f => { try { f(); } catch { /* ignore */ } });
    W.hp = [];
  }
  function wireMedia() {
    for (const m of $$('.st-media[data-sample]', body)) W.hp.push(hoverPreview(m, { src: m.dataset.sample, delay: 220 }));
    grabPosters();
  }
  function subtitle(n) {
    if (o.onSubtitle) o.onSubtitle(`${W.tab === 'all' ? 'Every studio' : STUDIO_LABEL[W.tab]} · ${n} ${n === 1 ? 'style' : 'styles'}`);
  }
  function renderSeg() {
    const chs = W.data ? W.data.channels : [];
    for (const b of $$('button', seg)) {
      const k = b.dataset.tab;
      b.setAttribute('aria-pressed', String(k === W.tab));
      const n = W.data ? entriesFor(chs, k).length : 0;
      $('.st-n', b).textContent = W.data ? String(n) : '';
    }
  }
  function render() {
    if (!W.data || W.destroyed) return;
    if (W.scOff) { W.scOff(); W.scOff = null; }
    W.scKey = SC.hasJobs() + '|' + SC.state().names;
    const all = entriesFor(W.data.channels, W.tab);
    W.entries = new Map(all.map(e => [e.k, e]));
    const raw = input.value.trim();
    const toks = libNorm(raw).split(/\s+/).filter(Boolean);
    const found = all.filter(e => { const hy = hayOf(e); return toks.every(t => hy.includes(t)); });
    const cats = LIB_CATS.filter(([k]) => all.some(e => e.cat === k) || (k === 'yours' && SC.hasJobs()));
    if (W.cat !== 'all' && !cats.some(([k]) => k === W.cat)) W.cat = 'all';
    const count = k => found.filter(e => k === 'all' || e.cat === k).length;
    subtitle(all.length);
    renderSeg();
    chips.hidden = cats.length < 2;
    chips.innerHTML = [['all', 'All'], ...cats].map(([k, l]) =>
      `<button type="button" class="chip" data-cat="${k}" aria-pressed="${W.cat === k}">${esc(l)}<span class="count">${count(k)}</span></button>`).join('');
    clear.hidden = !raw;
    const shown = found.filter(e => W.cat === 'all' || e.cat === W.cat);
    const cx = ctx();
    const item = e => (e.ai ? aiHTML(e, cx) : cardHTML(e, cx));
    releaseMedia();
    body.removeAttribute('aria-busy');
    if (!all.length) {
      body.replaceChildren(ui.empty({ icon: 'styles', title: 'No channels here yet',
        text: 'Open this folder in Claude Code and describe the channel you want — it writes the style file for you.' }));
      return;
    }
    if (!shown.length && !(W.cat === 'yours' && !toks.length)) {
      body.replaceChildren(ui.empty({ icon: 'search', title: `No style matches “${raw}”.`,
        text: 'Try another word — or open this folder in Claude Code and describe the style you want; it writes it for you.',
        action: raw ? { label: 'Clear the search', fn: () => { input.value = ''; render(); input.focus(); } } : null }));
      return;
    }
    let html = '';
    if (W.cat === 'all' && !toks.length && cats.length > 1) {
      // grouped by category; ✨ AI Style leads the first group (classic: it comes before everything)
      const aiE = shown.find(e => e.ai), rest = shown.filter(e => !e.ai);
      let first = true;
      const mine = rest.filter(e => e.cat === 'yours');            // always first: "Copy a style", copies running, yours
      html += `<section class="st-sec" aria-label="Your styles"><div class="st-sec-head"><h2>Your styles</h2><span class="st-sec-n">${mine.length}</span><i></i></div>
          <div class="st-grid">${SC.slotHTML()}${mine.map(item).join('')}</div></section>`;
      for (const [k, l] of cats) {
        if (k === 'yours') continue;
        const g = rest.filter(e => e.cat === k);
        if (first && aiE) g.unshift(aiE);
        if (!g.length) continue;
        first = false;
        html += `<section class="st-sec" aria-label="${esc(l)}"><div class="st-sec-head"><h2>${esc(l)}</h2><span class="st-sec-n">${g.length}</span><i></i></div>
          <div class="st-grid">${g.map(item).join('')}</div></section>`;
      }
    } else {
      html = `<div class="st-grid st-flat">${!toks.length && (W.cat === 'all' || W.cat === 'yours') ? SC.slotHTML() : ''}${shown.map(item).join('')}</div>`;
    }
    body.innerHTML = html;
    wireMedia();
    W.scOff = SC.mountSlots(body, { compact: !page });           // the picker folds copies in progress into one line
  }
  function markCurrent() {
    if (!W.data) return;
    const k = keyFor(W.cur, W.data);
    for (const card of $$('.st-pick', body)) {
      const on = card.dataset.k === k;
      if ((card.getAttribute('aria-pressed') === 'true') === on) continue;
      card.setAttribute('aria-pressed', String(on));
      const flags = $('.st-flags', card), b = $('.st-cur', card);
      if (on && !b && flags) flags.insertAdjacentHTML(card.classList.contains('st-ai') ? 'beforeend' : 'afterbegin', curBadge());
      if (!on && b) b.remove();
      const use = $('.st-ai-use', card);
      if (use) use.innerHTML = on ? `${icon('check', 14)}<span>Your style</span>` : `${icon('sparkles', 14)}<span>Use AI Style</span>`;
    }
  }
  function scrollUp() {
    const sc = o.scroller;
    if (!sc) return;
    const top = el.getBoundingClientRect().top - sc.getBoundingClientRect().top + sc.scrollTop;
    if (sc.scrollTop > top) sc.scrollTop = top;
  }
  function act(name, ent) {
    if (!ent) return;
    const c = ent.c;
    if (name === 'play') {
      const src = styleSample(c, sampleTab());
      if (src) lightbox({ title: ent.ai ? '✨ AI Style' : (c.label || c.name), subtitle: 'Sample video', src, poster: stylePoster(c, sampleTab()) || undefined });
    } else if (name === 'use') o.onUse && o.onUse(ent);
    else if (name === 'info') o.onDetails && o.onDetails(ent);
    else if (name === 'plain') {
      const plain = $(`.st-pick[data-k="${CSS.escape(c.name)}"]`, body);
      if (plain) { plain.focus({ preventScroll: true }); plain.scrollIntoView({ block: 'center', behavior: 'smooth' }); plain.classList.add('st-flash'); setTimeout(() => plain.classList.remove('st-flash'), 1200); }
      else o.onDetails && o.onDetails(entryOf(c.name, W.data));
    }
  }
  function nav(from, key) {                                   // classic libNav: spatial grid navigation
    const els = $$('.st-pick', body), i = els.indexOf(from);
    let to = null;
    if (key === 'ArrowRight') to = els[i + 1] || null;
    else if (key === 'ArrowLeft') to = i > 0 ? els[i - 1] : input;
    else {
      const r = from.getBoundingClientRect(), cx = r.left + r.width / 2, down = key === 'ArrowDown';
      const top = x => x.getBoundingClientRect().top;
      const rows = els.filter(x => (down ? top(x) > r.top + 4 : top(x) < r.top - 4));
      if (rows.length) {
        const edge = down ? Math.min(...rows.map(top)) : Math.max(...rows.map(top));
        to = rows.filter(x => Math.abs(top(x) - edge) < 4).reduce((a, x) => {
          const q = x.getBoundingClientRect(), d = Math.abs(q.left + q.width / 2 - cx);
          return !a || d < a.d ? { el: x, d } : a;
        }, null).el;
      } else if (!down) to = input;
    }
    if (!to) return;
    to.focus({ preventScroll: true });
    if (to === input) scrollUp(); else to.scrollIntoView({ block: 'nearest' });
  }

  // events
  input.addEventListener('input', () => { render(); scrollUp(); });
  input.addEventListener('keydown', e => {
    const first = $('.st-pick', body);
    if (e.key === 'Enter' && first) { e.preventDefault(); o.onPrimary && o.onPrimary(W.entries.get(first.dataset.k)); }
    else if (e.key === 'ArrowDown' && first) { e.preventDefault(); first.focus({ preventScroll: true }); first.scrollIntoView({ block: 'nearest' }); }
  });
  clear.addEventListener('click', () => { input.value = ''; render(); input.focus(); });
  seg.addEventListener('click', e => {
    const b = e.target.closest('[data-tab]');
    if (!b || b.dataset.tab === W.tab) return;
    W.tab = b.dataset.tab;
    render(); scrollUp();
  });
  chips.addEventListener('click', e => {
    const b = e.target.closest('[data-cat]');
    if (!b) return;
    W.cat = b.dataset.cat;
    render(); scrollUp();
  });
  body.addEventListener('click', e => {
    const card = e.target.closest('.st-pick');
    if (!card) return;
    const ent = W.entries.get(card.dataset.k);
    const a = e.target.closest('[data-act]');
    if (a) { e.stopPropagation(); act(a.dataset.act, ent); return; }
    o.onPrimary && o.onPrimary(ent);
  });
  body.addEventListener('keydown', e => {
    const card = e.target.closest && e.target.closest('.st-pick');
    if (!card || e.target !== card) return;
    const ent = W.entries.get(card.dataset.k);
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); o.onPrimary && o.onPrimary(ent); return; }
    if (/^Arrow(Up|Down|Left|Right)$/.test(e.key)) { e.preventDefault(); nav(card, e.key); return; }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = (e.key || '').toLowerCase();
    if (k === 'p' && ent && ent.c.sample) { e.preventDefault(); act('play', ent); }
    else if (k === 'u' && page) { e.preventDefault(); act('use', ent); }
    else if (k === 'i') { e.preventDefault(); o.onDetails && o.onDetails(ent); }
  });
  // a hairline under the toolbar once it sticks
  if (typeof IntersectionObserver !== 'undefined' && o.scroller) {
    W.io = new IntersectionObserver(([en]) => toolbar.classList.toggle('stuck', !en.isIntersecting), { root: o.scroller, threshold: 0 });
    W.io.observe($('.st-sentinel', el));
  }
  const offCh = bus.on('channels', d => { if (W.data && d && d !== W.data) { W.data = d; _byName = d.byName; render(); } });
  // a copy that starts, ends or becomes a style changes the "Your styles" group (the job tiles update themselves)
  const offSC = SC.subscribe(() => { if (W.data && W.scKey !== SC.hasJobs() + '|' + SC.state().names) render(); });

  W.ready = Promise.all([getChannels(), SC.ready()]).then(([d]) => {
    if (W.destroyed) return d;
    W.data = d; _byName = d.byName;
    if (o.resolveCurrent) takeCurrent(o.resolveCurrent(d));
    render();
    return d;
  }).catch(err => {
    if (W.destroyed) return null;
    body.removeAttribute('aria-busy');
    const box = ui.empty({ icon: 'alert', title: 'The styles did not load', text: `${err && err.message ? err.message : err} — reload the page; if it stays like this, ask Claude Code.`,
      action: { label: 'Try again', icon: 'refresh', fn: () => { body.replaceChildren(ui.skeleton('card', 8)); getChannels(true).then(d => { W.data = d; _byName = d.byName; if (o.resolveCurrent) takeCurrent(o.resolveCurrent(d)); render(); }).catch(e2 => ui.toast(e2.message || String(e2), { kind: 'err' })); } } });
    body.replaceChildren(box);
    if (o.onError) o.onError(err);
    return null;
  });

  return {
    el, input, ready: W.ready,
    get data() { return W.data; },
    get tab() { return W.tab; },
    entry: k => W.entries.get(k) || entryOf(k, W.data),
    studioFor,
    sampleTab,
    curKey: () => keyFor(W.cur, W.data),
    setCurrent(cur) { takeCurrent(cur); markCurrent(); },
    focusCurrent() {
      const k = keyFor(W.cur, W.data), card = k && $(`.st-pick[data-k="${CSS.escape(k)}"]`, body);
      return card || null;
    },
    destroy() {
      W.destroyed = true;
      releaseMedia();
      offCh();
      offSC();
      if (W.scOff) { W.scOff(); W.scOff = null; }
      if (W.io) W.io.disconnect();
    },
  };
}

// ── the detail sheet ──────────────────────────────────────────────────────────────────────────
/**
 * openStyleSheet(ent, {data, tab (sample + offered rules), curKey, useLabel, onUse(ent), onSwitch(ent), syncUrl})
 * → {close, key}
 */
function openStyleSheet(ent, o) {
  stopPreviews();
  const data = o.data, c = ent.c, ai = ent.ai, tab = o.tab || 'production';
  const [nm, sub] = splitLabel(c.label || c.name);
  const cur = o.curKey === ent.k;
  const sample = styleSample(c, tab);
  const studios = studiosOf(c).filter(t => STUDIO_LABEL[t]);
  const tags = styleTags(c);
  const lang = c.language || 'English';
  const rx = +c.render_x || 1.6, wpm = +c.wpm || 140;
  const feats = featureRows(c, tab, data);
  const points = c.points || [];
  const desc = ai ? AI_LINE : (c.description || c.tagline || '');
  const body = h(`<div class="sd">
    <div class="media16x9 sd-media${cur ? ' is-current' : ''}">
      ${posterHTML(c, tab)}
      <div class="media-tl st-flags">${ai ? `<span class="badge st-ai-badge">${icon('sparkles', 12)}AI Style</span>` : ''}${cur ? curBadge() : ''}</div>
      ${sample
        ? `<button type="button" class="sd-play" data-a="play-inline" aria-label="Play the sample with sound">${icon('play-fill', 22)}<span>Play the sample</span></button>`
        : '<div class="media-bl"><span class="badge st-glass-badge">No sample video yet</span></div>'}
    </div>
    <div class="sd-intro">
      ${ai ? '<p class="sd-kicker">Recommended · the default</p>' : ''}
      ${!ai && c.tagline && c.tagline !== sub ? `<p class="sd-tagline">${esc(c.tagline)}</p>` : ''}
      ${desc ? `<p class="sd-desc">${esc(desc)}</p>` : ''}
      <div class="sd-badges">
        ${studios.map(t => `<span class="badge outline">${esc(STUDIO_LABEL[t])}</span>`).join('')}
        <span class="badge outline">${icon('globe', 12)}${esc(lang)}</span>
        ${tags.map(t => `<span class="badge">${icon(TAGS[t][1], 12)}${TAGS[t][0]}</span>`).join('')}
      </div>
    </div>
    <div class="sc-sheet-slot" style="display:contents"></div>
    ${points.length ? `<section class="sd-sec"><h3>What every video gets</h3><ul class="sd-points">${points.map(p => `<li>${icon('check', 14)}<span>${esc(p)}</span></li>`).join('')}</ul></section>` : ''}
    <section class="sd-sec"><h3>At a glance</h3>
      <dl class="sd-facts">
        <div><dt>Language</dt><dd>${esc(lang)}</dd></div>
        <div><dt>Studio</dt><dd>${esc(studios.map(t => STUDIO_LABEL[t]).join(' · ') || '—')}</dd></div>
        <div><dt>Narration</dt><dd><span class="mono">${wpm}</span> words a minute</dd></div>
        ${V6.factHTML(c, 10)}
        ${c.cost ? `<div class="wide"><dt>API cost</dt><dd>${esc(c.cost)}</dd></div>` : ''}
      </dl>
    </section>
    ${feats.length ? `<section class="sd-sec"><h3>What goes in</h3>
      <ul class="sd-feats">${feats.map(f => `<li class="${f.child ? 'child' : ''}${!f.ok ? ' missing' : ''}">
        <span class="sd-f-state ${f.on ? 'on' : f.ok ? 'off' : 'err'}" aria-hidden="true">${icon(f.on ? 'check' : f.ok ? 'minus' : 'alert', 13)}</span>
        <div class="sd-f-main"><div class="sd-f-top"><b>${esc(f.label)}</b><span class="sd-f-tag">${f.on ? 'On' : !f.ok ? 'Needs a key' : f.blocked ? 'Needs AI images' : 'Optional'}${f.mine ? ' · your setting' : ''}</span>
          <span class="sd-f-price mono"${f.note ? ` data-tip="${esc(f.note)}"` : ''}>${esc(f.price)}</span></div>
          <span class="sd-f-hint">${esc(f.hint)}</span>
          ${!f.ok && f.why ? `<span class="sd-f-why">${esc(f.why)}</span>` : ''}</div>
      </li>`).join('')}</ul>
      <p class="sd-small">Switch any of them on or off in Options when you make a video — Frontier remembers your choice for this style.</p>
    </section>` : ''}
    ${c.options_note ? `<div class="callout info">${icon('info', 18)}<div class="callout-body"><p>${esc(c.options_note)}</p></div></div>` : ''}
    ${c.character ? `<section class="sd-sec"><h3>Recurring character</h3><div class="sd-char">
        ${c.character_image ? `<img src="/char/${encodeURIComponent(c.name)}" alt="" loading="lazy">` : ''}
        <p class="clamp-3">${esc(c.character)}</p></div></section>` : ''}
    <section class="sd-sec"><h3>Voice</h3><div class="sd-voice">${ui.skeleton('row', 1).outerHTML}</div></section>
    ${ai ? `<div class="sd-alt">${icon('layers', 16)}<span>Want one fixed look instead?</span><button type="button" class="link" data-a="plain">See ${esc(nm)}</button></div>` : ''}
  </div>`);
  $$('.sd-char img', body).forEach(img => img.addEventListener('error', () => img.remove(), { once: true }));
  const foot = h(`<div style="display:contents">
    <button type="button" class="btn ghost left" data-a="link">${icon('link', 16)}<span>Copy link</span></button>
    ${sample ? `<button type="button" class="btn" data-a="watch">${icon('maximize', 16)}<span>Big screen</span></button>` : ''}
    <button type="button" class="btn primary" data-a="use">${icon(ai ? 'sparkles' : 'check', 16)}<span>${esc(o.useLabel || 'Use this style')}</span></button>
  </div>`);
  let video = null;
  const sheet = ui.sheet({
    title: ai ? '✨ AI Style' : nm,
    subtitle: ai ? AI_SHORT : (sub || c.tagline || ''),
    body, footer: foot, width: 560, className: 'sd-sheet',
    onClose: () => {
      if (video) { try { video.pause(); } catch { /* ignore */ } video.removeAttribute('src'); try { video.load(); } catch { /* ignore */ } }
      import('./voices.js').then(m => m.stopVoiceSample && m.stopVoiceSample()).catch(() => {});
      if (o.onClose) o.onClose();
    },
  });
  grabPosters();                                              // a style without a picture gets a still from its sample
  SC.mountSheet($('.sc-sheet-slot', body), c, { close: () => sheet.close() });   // a copied style: Copied from, Refine
  const playInline = () => {
    const media = $('.sd-media', body);
    if (!sample || video) return;
    stopPreviews();
    video = document.createElement('video');
    video.controls = true; video.playsInline = true; video.preload = 'auto'; video.autoplay = true;
    const poster = stylePoster(c, tab);
    if (poster) video.poster = poster;
    video.src = sample;
    video.className = 'sd-video';
    media.classList.add('playing');
    media.append(video);
    const p = video.play(); if (p && p.catch) p.catch(() => {});
    video.focus({ preventScroll: true });
  };
  body.addEventListener('click', e => {
    const a = e.target.closest('[data-a]');
    if (!a) return;
    if (a.dataset.a === 'play-inline') playInline();
    else if (a.dataset.a === 'plain') { sheet.close(); setTimeout(() => o.onSwitch && o.onSwitch(entryOf(c.name, data)), 60); }
  });
  foot.addEventListener('click', e => {
    const a = e.target.closest('[data-a]');
    if (!a) return;
    if (a.dataset.a === 'link') copyText(`${location.origin}${location.pathname}#/styles?s=${encodeURIComponent(ai ? 'ai' : c.name)}`);
    else if (a.dataset.a === 'watch') {
      if (video) try { video.pause(); } catch { /* ignore */ }
      lightbox({ title: ai ? '✨ AI Style' : (c.label || c.name), subtitle: 'Sample video', src: sample, poster: stylePoster(c, tab) || undefined });
    } else if (a.dataset.a === 'use') { sheet.close(); o.onUse && o.onUse(ent); }
  });
  // the channel's voice (GET /api/voice?style=) with a way to change it
  const vbox = $('.sd-voice', body);
  import('./voices.js')
    .then(m => m.mountVoiceLine(vbox, c.name))
    .catch(err => { vbox.innerHTML = `<p class="sd-small">${esc(err && err.message ? err.message : 'The voice did not load.')}</p>`; });
  return { close: sheet.close, key: ent.k, el: sheet.el };
}

// ── openStylePicker: the library as a modal for the composer (and other pages) ─────────────────
/**
 * openStylePicker({tab, current:{style, auto}, onPick({style, auto, studio, label}), title, subtitle}) → {close}
 * auto is true/false only for a style that offers ✨ AI Style (auto_style), else undefined.
 * studio is the studio the pick belongs to (= tab unless the person switched the studio filter).
 */
export function openStylePicker({ tab = 'production', current = {}, onPick, title = 'Style library', subtitle } = {}) {
  let wall = null, done = false, detail = null;
  const host = h('<div class="st-picker-host"></div>');
  const m = ui.modal({
    title, subtitle: subtitle || ' ', body: host, size: 'full', className: 'st-picker',
    initialFocus: () => (canHover() ? wall && wall.input : null) || m.el.querySelector('.ov-close'),
    onClose: () => { if (wall) wall.destroy(); },
  });
  const sub = m.el.querySelector('.modal-head p');
  const pick = ent => {
    if (!ent || done) return;
    done = true;
    const c = ent.c;
    const payload = { style: c.name, auto: c.auto_style ? !!ent.ai : undefined, studio: wall.studioFor(c), label: nameOf(c, ent.ai) };
    if (detail) { try { detail.close(); } catch { /* ignore */ } }
    m.close();
    try { onPick && onPick(payload); } catch (e) { console.error(e); }
  };
  const details = ent => {
    if (!ent || !wall.data) return;
    detail = openStyleSheet(ent, {
      data: wall.data, tab: wall.sampleTab(), curKey: wall.curKey(), useLabel: 'Use this style',
      onUse: pick, onSwitch: details, onClose: () => { detail = null; },
    });
  };
  wall = createWall({
    mode: 'picker', tab, homeTab: tab, current, scroller: m.body,
    onPrimary: pick, onUse: pick, onDetails: details,
    onSubtitle: t => { if (!subtitle && sub) sub.textContent = t; },
  });
  host.append(wall.el);
  wall.ready.then(() => {                                     // the current style in the middle (not the AI card)
    const card = wall.focusCurrent();
    if (card && !card.classList.contains('st-ai')) {
      const sc = m.body;
      sc.scrollTop += card.getBoundingClientRect().top - sc.getBoundingClientRect().top - sc.clientHeight / 2 + card.offsetHeight / 2;
    }
  });
  return { close: m.close, el: m.el };
}

// ── "Make your own style" ─────────────────────────────────────────────────────────────────────
function openMakeYourOwn() {
  if (!/^#\/makestyle/.test(location.hash || '')) { router.go('/makestyle'); return; }   // v6: the guided page
  const starter = 'Make me a new Frontier style: <the niche, the look, a channel I like>. Write the style file, then tell me when it shows in the Style library.';
  const body = h(`<div class="vstack" style="gap:16px">
    <p style="color:var(--text-1)">Open this folder in Claude Code and describe the style you want — it writes the style file for you. Reload this page and it is in the library.</p>
    <ol class="vstack" style="gap:8px;padding-left:20px;color:var(--text-2)">
      <li>Open the Frontier folder in Claude Code.</li>
      <li>Describe the look: the niche, the mood, a channel or a video you like.</li>
      <li>Reload this page — the new style is here, with its own voice, switches and cost.</li>
    </ol>
    <div class="field"><span class="field-label">A message to start with</span>
      <textarea class="textarea" rows="3" readonly style="min-height:72px;font-size:13px"></textarea></div>
  </div>`);
  $('textarea', body).value = starter;
  const foot = h(`<div style="display:contents"><button type="button" class="btn" data-a="copy">${icon('copy', 16)}<span>Copy the message</span></button></div>`);
  ui.modal({ title: 'Make your own style', subtitle: 'Claude Code writes it from a description.', body, footer: foot, size: 'md' });
  $('[data-a=copy]', foot).addEventListener('click', () => copyText(starter));
}

// ── the page ──────────────────────────────────────────────────────────────────────────────────
let PAGE = null;

function syncUrl(key) {
  // only while the Styles page is still the page on screen (closing on a route change must not rewrite the new hash)
  if (!/^#\/styles(\?|$)/.test(location.hash || '')) return;
  const target = key ? `#/styles?s=${encodeURIComponent(key)}` : '#/styles';
  if (location.hash !== target) history.replaceState(null, '', target);
}

export default {
  id: 'styles',
  title: 'Styles',
  icon: 'styles',
  render(root, route) {
    const view = h(`<div class="page wide st-page">
      <header class="page-head">
        <div class="ph-icon">${icon('styles', 20)}</div>
        <div class="ph-text"><h1>Styles</h1><p>Every look Frontier makes. Hover a card to watch it, ▶ for sound — then use it for your next video.</p></div>
        <div class="ph-actions"><button type="button" class="btn ghost sm" data-a="own">${icon('wand', 16)}<span>Make your own style</span></button>
          <button type="button" class="btn primary sm" data-a="copy">${icon('copy', 16)}<span>Copy a style</span></button></div>
      </header>
      <div class="st-host"></div>
    </div>`);
    root.append(view);
    $('[data-a=own]', view).addEventListener('click', openMakeYourOwn);
    $('[data-a=copy]', view).addEventListener('click', () => SC.openCopyModal());
    if (route && route.query && route.query.copy) setTimeout(() => SC.openCopyModal({ url: route.query.copy === '1' ? '' : route.query.copy }), 0);
    if (route && route.query && route.query.job) setTimeout(() => SC.openJobSheet(route.query.job), 0);

    const P = { sheet: null, sheetKey: '', wall: null };
    PAGE = P;
    const home0 = readCurrent(null);
    const use = ent => {
      if (!ent) return;
      const studio = P.wall.studioFor(ent.c);
      if (P.sheet) { try { P.sheet.close(); } catch { /* ignore */ } }
      useStyle(ent, studio);
    };
    const openKey = key => {
      const ent = P.wall && P.wall.entry(key);
      if (!ent) {
        if (P.wall && P.wall.data) ui.toast(`No style called “${key}” here.`, { kind: 'warn' });
        syncUrl('');
        return;
      }
      if (P.sheet && P.sheetKey === ent.k) return;
      if (P.sheet) { const s = P.sheet; P.sheet = null; s.close(); }
      const urlKey = ent.ai ? 'ai' : ent.c.name;
      P.sheetKey = ent.k;
      P.sheet = openStyleSheet(ent, {
        data: P.wall.data, tab: P.wall.sampleTab(), curKey: P.wall.curKey(), useLabel: 'Use this style',
        onUse: use,
        onSwitch: e2 => e2 && openKey(e2.ai ? 'ai' : e2.c.name),
        onClose: () => { if (P.sheetKey === ent.k) { P.sheet = null; P.sheetKey = ''; syncUrl(''); } },
      });
      syncUrl(urlKey);
    };
    P.openKey = openKey;
    P.closeSheet = () => { if (P.sheet) P.sheet.close(); };

    P.wall = createWall({
      mode: 'page', tab: home0.studio, homeTab: home0.studio, current: home0,
      scroller: document.getElementById('main'),
      resolveCurrent: d => readCurrent(d),
      onPrimary: ent => ent && openKey(ent.ai ? 'ai' : ent.c.name),
      onDetails: ent => ent && openKey(ent.ai ? 'ai' : ent.c.name),
      onUse: use,
      onSubtitle: () => {},
      onError: err => {
        const row = h(`<p class="st-help">Still stuck? <button type="button" class="link">Ask Claude Code</button></p>`);
        $('button', row).addEventListener('click', () => import('../shell.js').then(s => s.openAskClaude({ context: `the Styles page failed: ${err && err.message ? err.message : err}` })));
        $('.st-host', view).append(row);
      },
    });
    $('.st-host', view).append(P.wall.el);
    if (route && route.query && route.query.s) P.wall.ready.then(d => { if (d && PAGE === P) openKey(route.query.s); });

    const refresh = () => { if (P.wall.data) P.wall.setCurrent(readCurrent(P.wall.data)); };
    const offs = [bus.on('draft', refresh), bus.on('pick-style', () => setTimeout(refresh, 50))];
    if (!_draft) draftMod().then(m => { _draft = m; refresh(); });
    return () => {
      offs.forEach(f => f());
      P.wall.destroy();
      if (PAGE === P) PAGE = null;
    };
  },
  /** same page, new query: #/styles?s=<name> opens that style's sheet; no ?s closes it */
  update(route) {
    const P = PAGE;
    if (!P) return;
    const s = route && route.query && route.query.s;
    if (s) P.wall.ready.then(() => { if (PAGE === P) P.openKey(s); });
    else P.closeSheet();
    if (route && route.query && route.query.job) SC.openJobSheet(route.query.job);   // a copy's page, from this page too
    if (route && route.query && route.query.copy) SC.openCopyModal({ url: route.query.copy === '1' ? '' : route.query.copy });
  },
};
