// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · v6/estimates.js (engine v6, UI row)
// Render time measured on THIS computer: GET /api/v6/estimates (rendertime.py reads the job folders'
// _timings.jsonl and the run logs). minutes = fixed + per_min × video minutes; 3D is never part of the base:
// it is its own option (threed.per_min × the style's 3D share × minutes), shown beside it and never ticked for you.
//   load()                      fetch once (60 s cache), then bus 'v6-estimates' + a 'draft' {keys:['estimates']} redraw
//   renderMin(style, min, 3d)   {mid, lo, hi, basis, n, threed:{offered, mid, lo, hi}} | null before the table loads
//   cardHTML(c) / hydrate(root) the line on a style card (placeholder filled once the table is there)
//   factHTML(c)                 the "Render time" fact in a style's detail sheet
//   threedTag(style, min)       "+ ≈ 4 h 40 min render" for the 3D switch
//   breakdown(style, min, 3d)   the tooltip lines for the composer estimate
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { api, esc, icon, fmt, bus } from '../core.js';

const CARD_MIN = 10;                       // a card quotes a 10-minute video, like the detail sheet always did
let _t = null, _p = null, _at = 0;

export const table = () => _t;

/** GET /api/v6/estimates once; again after 60 s or with force. Never throws: no table = the old render_x guess. */
export function load(force = false) {
  if (!force && _t && Date.now() - _at < 60000) return Promise.resolve(_t);
  if (_p) return _p;
  _p = api('/api/v6/estimates' + (force ? '?refresh=1' : ''))
    .then(d => {
      if (d && d.styles) { _t = d; _at = Date.now(); bus.emit('v6-estimates', d); bus.emit('draft', { keys: ['estimates'] }); hydrate(document); }
      return _t;
    })
    .catch(() => _t)
    .finally(() => { _p = null; });
  return _p;
}

function rowOf(style) {
  if (!_t) return null;
  return (_t.styles || {})[style] || null;
}

/** {mid, lo, hi, basis, n, family, threed:{offered, share, mid, lo, hi}} for a `minutes`-long video, or null */
export function renderMin(style, minutes, threedOn = false) {
  const s = rowOf(style);
  if (!s) return null;
  const m = Math.max(0.3, +minutes || 0);
  const th = _t.threed || {}, sh = +((s.threed || {}).share || 0);
  const x = (k, tk) => (+s.fixed || 0) + (+s[k] || 0) * m + (threedOn ? (+th[tk] || 0) * sh * m : 0);
  const t3 = k => (+th[k] || 0) * sh * m;
  return {
    mid: Math.max(1, Math.round(x('per_min', 'per_min'))), lo: Math.max(1, Math.round(x('lo', 'lo'))),
    hi: Math.max(1, Math.round(x('hi', 'hi'))), basis: s.basis, n: s.n || 0, family: s.family,
    threed: { offered: !!(s.threed || {}).offered && sh > 0, share: sh, on: !!threedOn,
      mid: Math.round(t3('per_min')), lo: Math.round(t3('lo')), hi: Math.round(t3('hi')), basis: th.basis || 'typical' },
  };
}

/** "≈ 1 h 50 min" — rounded the way a person says it (5 min above 15 min, 15 min above 2 h) */
export function approx(min) {
  let m = Math.max(1, Math.round(+min || 0));
  if (m > 120) m = Math.round(m / 15) * 15; else if (m > 15) m = Math.round(m / 5) * 5;
  return fmt.mins(m);
}
const range = e => `${approx(e.lo)} – ${approx(e.hi)}`;

/** where the number comes from, in words */
export function basisText(e) {
  if (!e) return 'An estimate.';
  if (e.basis === 'measured') return `Measured on ${e.n} of your renders in this style (they took ${range(e)} at this length).`;
  if (e.basis === 'family') return `From the renders of similar styles on this computer (usually ${range(e)}).`;
  return `Typical on the reference Mac (usually ${range(e)}); it learns from your own renders.`;
}

// ── style cards and the detail sheet ──────────────────────────────────────────────────────────
function cardParts(name) {
  const e = renderMin(name, CARD_MIN);
  if (!e) return null;
  const tip = `Render time for a ${CARD_MIN}-minute video on this computer: ≈ ${approx(e.mid)} (${range(e)}). ${basisText(e)}`
    + (e.threed.offered ? ` 3D is an option, off until you switch it on: it adds ≈ ${approx(e.threed.mid)}.` : '');
  const html = `${icon('timer', 12)}<span class="v6-est-v">≈ ${esc(approx(e.mid))}</span><span class="v6-est-sub">/ ${CARD_MIN}-min video</span>`
    + (e.threed.offered ? `<span class="v6-est-3d">${icon('cube', 11)}3D +${esc(approx(e.threed.mid))}</span>` : '');
  return { html, tip, basis: e.basis };
}
/** the render-time line on a style card; filled at once when the table is loaded, else by hydrate() */
export function cardHTML(c) {
  const name = c && c.name;
  if (!name) return '';
  const p = cardParts(name);
  return p
    ? `<div class="v6-est" data-v6-style="${esc(name)}" data-basis="${esc(p.basis)}" data-tip="${esc(p.tip)}" aria-label="${esc(p.tip)}">${p.html}</div>`
    : `<div class="v6-est loading" data-v6-style="${esc(name)}"></div>`;
}
/** fill every placeholder under root (cards drawn before the table arrived) */
export function hydrate(root = document) {
  if (!_t || !root || !root.querySelectorAll) return;
  for (const el of root.querySelectorAll('.v6-est.loading[data-v6-style]')) {
    const p = cardParts(el.dataset.v6Style);
    if (!p) { el.remove(); continue; }
    el.classList.remove('loading');
    el.dataset.basis = p.basis;
    el.dataset.tip = p.tip;
    el.setAttribute('aria-label', p.tip);
    el.innerHTML = p.html;
  }
}
/** the "Render time" fact of a style's detail sheet (replaces the render_x guess) */
export function factHTML(c, minutes = CARD_MIN) {
  const e = c && renderMin(c.name, minutes);
  if (!e) {
    const rx = +(c && c.render_x) || 1.6;
    return `<div><dt>Render time</dt><dd><span class="mono">≈ ${Math.max(4, Math.round(minutes * rx))} min</span> for a ${minutes}-minute video</dd></div>`;
  }
  return `<div class="v6-fact"><dt>Render time</dt><dd><span class="mono">≈ ${esc(approx(e.mid))}</span> for a ${minutes}-minute video</dd></div>`
    + `<div class="wide v6-fact v6-fact-note"><dt>On this computer</dt><dd>${esc(basisText(e))}`
    + (e.threed.offered ? `<small class="v6-fact-3d">${icon('cube', 12)}<span>3D is optional and off until you switch it on: + ≈ ${esc(approx(e.threed.mid))} `
      + `(${esc(Math.round(e.threed.share * 100))} % of the picture in 3D, rendered on this computer’s graphics card).</span></small>` : '')
    + '</dd></div>';
}

// ── the 3D option ─────────────────────────────────────────────────────────────────────────────
/** "+ ≈ 4 h 40 min render" for the 3D switch (Options) — '' when unknown */
export function threedTag(style, minutes) {
  const e = renderMin(style, minutes, false);
  return e && e.threed.offered ? `+ ≈ ${approx(e.threed.mid)} render` : '';
}
/** the composer's 3D chip: off by default, its own time beside it; a click toggles the switch (see wire()) */
export function threedChip(style, minutes, on) {
  const e = renderMin(style, minutes, false);
  if (!e || !e.threed.offered) return '';
  const t = approx(e.threed.mid);
  return `<button type="button" class="v6-3d${on ? ' on' : ''}" data-v6-3d aria-pressed="${on ? 'true' : 'false'}" `
    + `data-tip="${esc(on ? `3D is on: + ≈ ${t} of rendering on this computer’s graphics card. Click to switch it off.`
      : `3D is an option, off by default. On, it adds ≈ ${t} of rendering (${range(e.threed)}) on this computer’s graphics card.`)}">`
    + `${icon('cube', 13)}<span>${on ? '3D on' : 'Add 3D'}</span><span class="v6-3d-t mono">+${esc(t)}</span></button>`;
}
/** the composer tooltip lines about the render time */
export function breakdown(style, minutes, threedOn) {
  const e = renderMin(style, minutes, threedOn);
  if (!e) return [];
  const out = [`Render ≈ ${approx(e.mid)} (${range(e)}) on this computer.`, basisText(e)];
  if (e.threed.offered) out.push(threedOn ? `3D on: + ≈ ${approx(e.threed.mid)} of it.` : `3D is off — on, it adds ≈ ${approx(e.threed.mid)}.`);
  return out;
}

/** one delegated click for every 3D chip, and the first load. setFeat comes from draft.js (passed in, no cycle). */
let _wired = false;
export function wire({ featOn, setFeat } = {}) {
  if (_wired) return;
  _wired = true;
  document.addEventListener('click', ev => {
    const b = ev.target.closest && ev.target.closest('[data-v6-3d]');
    if (!b || !featOn || !setFeat) return;
    ev.preventDefault();
    setFeat('threed', !featOn('threed'));
  });
  load();
}
