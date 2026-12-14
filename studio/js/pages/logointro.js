// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/logointro.js — Logo intro (#/logointro)
// Your logo (or just the channel's name) → intros in your brand kit, several creative variants at once; pick one and
// it opens every video of a style. The engine is logointro/ (WebGL in its own process); the routes logointro_api.py:
//   GET /api/logointro/variants · GET /api/logointro/brand?style= · GET|POST /api/logointro/sets
//   GET|DELETE /api/logointro/sets/<id> · GET|POST /api/logointro/use · GET /api/logointro/file/<id>/<name>
// Polls only while a set is rendering. Classes are prefixed li- (all page CSS loads globally).
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, ui, icon, hoverPreview } from '../core.js';
import { getChannels, getJobs } from '../data.js';

const OK_TYPES = /\.(png|jpe?g|webp|svg)$/i;
const MAX_LOGO = 15 * 1024 * 1024;
const POLL_MS = 3000;
let S = null;

function swatches(b) {
  if (!b) return '';
  return ['ground', 'accent', 'accent2', 'glow', 'ink'].map(k => b[k]
    ? `<span class="li-sw" style="background:${esc(b[k])}" title="${esc(k)} ${esc(b[k])}"></span>` : '').join('');
}

function variantChips() {
  const order = S.vibe ? S.vibe.ranked : S.variants.map(v => v.id);
  const top = new Set(S.vibe ? S.vibe.ranked.slice(0, 3) : []);
  return order.map(id => S.variants.find(v => v.id === id)).filter(Boolean).map(v => `<button type="button" class="chip li-chip" aria-pressed="${S.picked.has(v.id)}" data-v="${esc(v.id)}"
    title="${esc(v.what)} — ${esc(v.suits)}">${top.has(v.id) ? `<span class="li-star" aria-label="fits this channel">★</span>` : ''}${esc(v.name)}</button>`).join('');
}
function vibeLine() {
  return S.vibe ? `Fits this channel: <b>${esc(S.vibe.why)}</b> — the starred ones first.` : 'Pick the variants, or describe the channel and the best-fitting ones come first.';
}

function composerHtml() {
  const styles = (S.channels || []).map(c => `<option value="${esc(c.name)}"${c.name === S.style ? ' selected' : ''}>${esc(c.label || c.name)}</option>`).join('');
  return `<section class="li-card li-make">
    <div class="li-drop" tabindex="0" role="button" aria-label="Add your logo">
      ${S.logoUrl ? `<img class="li-logo" src="${esc(S.logoUrl)}" alt="Your logo">` : `${icon('upload', 22)}<b>Drop your logo</b><span class="muted">PNG, JPG, WebP or SVG — or skip it and type the name</span>`}
      <input type="file" accept=".png,.jpg,.jpeg,.webp,.svg,image/png,image/jpeg,image/webp,image/svg+xml" hidden>
    </div>
    <div class="li-fields">
      <label class="li-f"><span class="overline">Channel name</span>
        <input class="input li-name" maxlength="80" placeholder="Shown under a logo without words, or made into a wordmark" value="${esc(S.name)}"></label>
      <label class="li-f"><span class="overline">Brand kit (the style's colours and fonts)</span>
        <span class="li-row"><select class="input li-style">${styles}</select><span class="li-sws">${swatches(S.brand)}</span></span></label>
      <label class="li-f"><span class="overline">What the channel is about <span class="muted">(optional)</span></span>
        <input class="input li-niche" maxlength="400" placeholder="e.g. documentaries about closed countries: North Korea, Turkmenistan…" value="${esc(S.niche)}"></label>
      <div class="li-f"><span class="overline">Variants</span><div class="li-chips">${variantChips()}</div>
        <span class="muted li-why">${vibeLine()}</span></div>
      <div class="li-go"><button class="btn primary lg li-start" type="button">${icon('sparkles', 18)}<span>Make intros</span></button>
        <span class="muted li-est">${S.picked.size} intro${S.picked.size === 1 ? '' : 's'} · about ${Math.max(1, Math.round(S.picked.size * 0.4))} min</span></div>
    </div>
  </section>`;
}

function resultTile(set, r) {
  const v = S.variants.find(x => x.id === r.variant) || { name: r.variant };
  const used = r.used_for ? r.used_for.replace(/^style:/, '').replace(/^channel:/, 'channel ') : '';
  return `<figure class="li-tile${used ? ' is-used' : ''}" data-set="${esc(set.id)}" data-v="${esc(r.variant)}">
    <div class="li-media" data-src="${esc(r.url)}" data-poster="${esc(r.poster || '')}">${r.poster ? `<img src="${esc(r.poster)}" alt="" loading="lazy">` : ''}
      <button class="li-play" type="button" aria-label="Play ${esc(v.name)}">${icon('play', 22)}</button></div>
    <figcaption><b>${esc(v.name)}</b><span class="muted">${(+r.dur || 0).toFixed(1)} s</span>
      ${used ? `<span class="li-used">${icon('check', 12)} opens ${esc(used)}</span>` : ''}</figcaption>
    <div class="li-actions">
      <button class="btn sm li-use" type="button">${used ? 'Stop using' : `Use for ${esc(set.style || 'this style')}`}</button>
      <a class="btn sm ghost" href="${esc(r.url)}" download>${icon('download', 14)}</a>
    </div>
  </figure>`;
}

function setHtml(set) {
  const busy = set.status === 'queued' || set.status === 'running';
  const waiting = (set.log || []).some(l => /gpulock\].*waiting/.test(l)) && !set.done;
  const state = busy ? (waiting ? 'Waiting for another render to finish…' : `Rendering ${set.done}/${set.variants.length}…`)
    : set.status === 'error' ? `Stopped: ${esc(set.error || 'see the log')}` : set.status === 'stopped' ? 'Stopped' : '';
  return `<section class="li-card li-set" data-id="${esc(set.id)}">
    <header class="li-set-head"><div><h3>${esc(set.name || 'Your logo')}</h3>
      <span class="muted">${esc(set.style)}${set.niche ? ' · ' + esc(set.niche.slice(0, 80)) : ''}</span></div>
      <span class="li-state${busy ? ' busy' : ''}">${state}</span>
      ${busy ? '' : `<button class="btn sm ghost li-aside" type="button" title="Put this set aside">${icon('x', 14)}</button>`}</header>
    <div class="li-grid">${set.results.map(r => resultTile(set, r)).join('')}${busy ? Array.from({ length: Math.max(0, set.variants.length - set.done) }, () => '<div class="li-tile li-ghost"><div class="li-media"></div></div>').join('') : ''}</div>
  </section>`;
}

function paint() {
  const root = S.root;
  root.replaceChildren(h(`<div class="page wide li-page">
    <div class="page-head"><div><h1>Logo intro</h1>
      <p class="muted">Your logo or the channel's name → intros in your brand, several styles at once. Pick one and it opens every video.</p></div></div>
    ${composerHtml()}
    <div class="li-sets">${S.sets.map(setHtml).join('') || ''}</div>
  </div>`));
  wire();
}

function repaintSets() {
  const box = $('.li-sets', S.root);
  if (!box) return;
  box.innerHTML = S.sets.map(setHtml).join('');
  wireSets();
}

function wire() {
  const r = S.root;
  const drop = $('.li-drop', r), file = $('input[type=file]', drop);
  drop.addEventListener('click', () => file.click());
  drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); file.click(); } });
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); takeFile(e.dataTransfer.files[0]); });
  file.addEventListener('change', () => takeFile(file.files[0]));
  $('.li-name', r).addEventListener('input', e => { S.name = e.target.value; askVibe(); });
  $('.li-niche', r).addEventListener('input', e => { S.niche = e.target.value; askVibe(); });
  $('.li-style', r).addEventListener('change', e => { S.style = e.target.value; ls.raw('fs.liStyle', S.style); loadBrand(); askVibe(0); });
  wireChips();
  $('.li-start', r).addEventListener('click', start);
  wireSets();
}

function estText() { return `${S.picked.size} intro${S.picked.size === 1 ? '' : 's'} · about ${Math.max(1, Math.round(S.picked.size * 0.4))} min`; }
function wireChips() {
  for (const c of $$('.li-chip', S.root)) c.addEventListener('click', () => {
    const v = c.dataset.v;
    S.touched = true;
    if (S.picked.has(v)) { if (S.picked.size > 1) S.picked.delete(v); } else S.picked.add(v);
    c.setAttribute('aria-pressed', S.picked.has(v));
    $('.li-est', S.root).textContent = estText();
  });
}
function titlesOf(style) {
  return ((S.jobs && S.jobs.jobs) || []).filter(j => j.style === style && j.title).map(j => j.title).slice(0, 12);
}
function askVibe(wait = 450) {
  clearTimeout(S.vibeT);
  S.vibeT = setTimeout(async () => {
    const q = new URLSearchParams({ style: S.style, niche: S.niche, name: S.name, titles: titlesOf(S.style).join('|') });
    try {
      const d = await api(`/api/logointro/vibe?${q}`);
      if (!S) return;
      S.vibe = d.vibe || null;
      if (S.vibe && !S.touched) S.picked = new Set(S.vibe.ranked.slice(0, 4));
      const box = $('.li-chips', S.root);
      if (box) { box.innerHTML = variantChips(); wireChips(); }
      const why = $('.li-why', S.root);
      if (why) why.innerHTML = vibeLine();
      const est = $('.li-est', S.root);
      if (est) est.textContent = estText();
    } catch { /* the chips stay as they are */ }
  }, wait);
}

function wireSets() {
  for (const m of $$('.li-media[data-src]', S.root)) {
    if (m.dataset.wired) continue;
    m.dataset.wired = '1';
    hoverPreview(m, { src: m.dataset.src, poster: m.dataset.poster || undefined });
    const play = $('.li-play', m);
    if (play) play.addEventListener('click', () => openPlayer(m.dataset.src));
  }
  for (const b of $$('.li-use', S.root)) b.addEventListener('click', () => toggleUse(b.closest('.li-tile')));
  for (const b of $$('.li-aside', S.root)) b.addEventListener('click', () => putAside(b.closest('.li-set').dataset.id));
}

function openPlayer(src) {
  ui.modal({ title: 'Logo intro', size: 'lg', body: `<video class="li-player" src="${esc(src)}" controls autoplay playsinline></video>` });
}

function takeFile(f) {
  if (!f) return;
  if (!OK_TYPES.test(f.name)) { ui.toast('The logo must be a PNG, JPG, WebP or SVG file.', { kind: 'err' }); return; }
  if (f.size > MAX_LOGO) { ui.toast('The logo file is larger than 15 MB.', { kind: 'err' }); return; }
  S.logo = f;
  if (S.logoUrl) URL.revokeObjectURL(S.logoUrl);
  S.logoUrl = URL.createObjectURL(f);
  const drop = $('.li-drop', S.root);
  drop.querySelectorAll(':scope > :not(input)').forEach(n => n.remove());
  drop.prepend(h(`<img class="li-logo" src="${esc(S.logoUrl)}" alt="Your logo">`));
}

async function loadBrand() {
  try {
    const d = await api(`/api/logointro/brand?style=${encodeURIComponent(S.style)}`);
    S.brand = d.brand || null;
    const sw = $('.li-sws', S.root);
    if (sw) sw.innerHTML = swatches(S.brand);
  } catch { /* the swatch is only a hint */ }
}

async function start() {
  const btn = $('.li-start', S.root);
  if (!S.logo && !S.name.trim()) { ui.toast('Add your logo, or type the channel\'s name.', { kind: 'err' }); return; }
  const fd = new FormData();
  if (S.logo) fd.append('logo', S.logo, S.logo.name);
  fd.append('name', S.name.trim());
  fd.append('style', S.style);
  fd.append('niche', S.niche.trim());
  fd.append('variants', [...S.picked].join(','));
  fd.append('titles', titlesOf(S.style).join('|'));
  btn.classList.add('loading');
  try {
    const d = await api('/api/logointro/sets', { method: 'POST', body: fd });
    S.sets.unshift(d.set);
    repaintSets();
    schedule();
    ui.toast('Making your intros — they appear here one by one.');
  } finally { btn.classList.remove('loading'); }
}

async function toggleUse(tile) {
  const set = S.sets.find(s => s.id === tile.dataset.set);
  const r = set && set.results.find(x => x.variant === tile.dataset.v);
  if (!set || !r) return;
  const on = !r.used_for;
  await api('/api/logointro/use', { method: 'POST', body: { set: set.id, variant: r.variant, style: set.style, on } });
  await refresh();
  ui.toast(on ? `Every new video in ${set.style} opens with this intro.` : 'The intro is off for that style.');
}

async function putAside(id) {
  await api(`/api/logointro/sets/${encodeURIComponent(id)}`, { method: 'DELETE' });
  S.sets = S.sets.filter(s => s.id !== id);
  repaintSets();
}

async function refresh() {
  const d = await api('/api/logointro/sets');
  if (!S) return;
  S.sets = d.sets || [];
  repaintSets();
  schedule();
}

function schedule() {
  clearTimeout(S.timer);
  if (S.sets.some(s => s.status === 'queued' || s.status === 'running')) S.timer = setTimeout(() => refresh().catch(() => schedule()), POLL_MS);
}

export default {
  id: 'logointro',
  title: 'Logo intro',
  icon: 'sparkles',
  async render(root) {
    S = { root, variants: [], picked: new Set(), channels: [], style: ls.raw('fs.liStyle', 'documentary') || 'documentary',
      brand: null, name: '', niche: '', logo: null, logoUrl: '', sets: [], timer: 0, vibe: null, vibeT: 0, touched: false, jobs: null };
    root.replaceChildren(h('<div class="page wide li-page"><div class="page-head"><h1>Logo intro</h1></div><p class="muted">Loading…</p></div>'));
    const [v, sets, ch, jobs] = await Promise.all([api('/api/logointro/variants'), api('/api/logointro/sets'),
      getChannels().catch(() => null), getJobs().catch(() => null)]);
    S.jobs = jobs;
    S.variants = v.variants || [];
    S.picked = new Set(S.variants.map(x => x.id));
    S.sets = sets.sets || [];
    S.channels = (ch && ch.channels || []).filter(c => !c.hidden);
    if (!S.channels.some(c => c.name === S.style) && S.channels[0]) S.style = S.channels[0].name;
    paint();
    loadBrand();
    askVibe(0);
    schedule();
    return () => { clearTimeout(S && S.timer); clearTimeout(S && S.vibeT); if (S && S.logoUrl) URL.revokeObjectURL(S.logoUrl); S = null; };
  },
};
