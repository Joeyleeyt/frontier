// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/brands.js (P3)
// Brand profiles: a channel's defaults (style, voice, presenter, product, how the script talks, what goes in),
// stored by studio_api.py as brands/<id>.json. The engine never reads them — the composer applies one
// (draft.applyBrand) and everything maps onto fields /api/run and /api/voice/pick already take.
//   GET /api/studio/brands · POST /api/studio/brands · GET|PUT|DELETE /api/studio/brands/<id>
// Exports: default page {id, title, icon, render, update}, openBrandEditor({id, onSaved}), brandExtra(brand).
// Pickers come from the other pages by dynamic import (styles.js openStylePicker, voices.js openVoicePicker,
// products.js openProductPicker, avatars.js openAvatarPicker/openCharacterPicker); each has a small fallback here,
// so no control is ever dead while a page is still being built.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, bus, router, ui, fmt, icon, clamp, debounce, copyText, platform, kbd } from '../core.js';
import { getChannels, getBrands, channelsCached } from '../data.js';
import {
  studiosOf, offeredOf, presenterStudio, presenterStyles, characterStyles, styleThumb, shortLabel, subLabel,
  stylePopover, wireThumbFallback, hue, withDraft, afterHome, avatarName, presenterCost, presenterPlan, loadPresenters,
  loadCharacters, openAvatarPicker, openCharacterPicker, avatarThumb, wireAvatarFallback,
} from './avatars.js';

// ── constants ──────────────────────────────────────────────────────────────────────────────────
const AV_MAX_S = 30;                 // /api/run clamps avatar_s at 30 s (avatar.MAX_SECONDS)
const AV_PER_S = 0.0068;             // HeyGen Avatar III, until the price table or /api/avatars answers
const TABS = [
  { id: 'overview', label: 'Overview', icon: 'brand', intro: 'Who the channel is. The name, colour and emoji only show here and in the Brand pill; the channel, niche, audience and language note tell the script writer who it is writing for.' },
  { id: 'voice', label: 'Voice & style', icon: 'voice', intro: 'How every video looks and sounds, and how long it runs.' },
  { id: 'presenter', label: 'Presenter & product', icon: 'avatar', intro: 'The AI presenter who opens the video, and the product the video sells. Both belong to the AI Avatar studio.' },
  { id: 'persona', label: 'Script persona', icon: 'edit', intro: 'How the script talks. Everything here becomes the video’s extra instructions — the script writer reads it before it writes a word.' },
  { id: 'character', label: 'Character', icon: 'user', intro: 'The recurring person drawn into every picture, for styles built on one.' },
  { id: 'features', label: 'What goes in', icon: 'layers', intro: 'The switches in Options — what the video is built from — and what comes out with it.' },
];
const COLORS = ['#FFB224', '#FF7A45', '#F25F8B', '#A57CFF', '#5B8CFF', '#2EC4B6', '#3DD68C', '#A3A3AD'];
const EMOJI = ['🎬', '📚', '🍳', '💰', '🧠', '🌍', '⚽', '🔬', '🎮', '🕵️', '🏛️', '🚀'];
const LENS = [5, 10, 20, 30];
const EXTRA_MAX = 4000;
const STR_MAX = 4000;
const EMPTY_TEXT = 'A brand profile is your channel’s defaults — style, voice, presenter, product and how the script talks. Pick it in the composer and everything is set.';

// ── the model ──────────────────────────────────────────────────────────────────────────────────
const OUT_DEFAULT = { subs: true, thumb: false, thumbn: 2, desc: true, chapters: 8, sources: false, sourcesn: 5 };  // the classic Options defaults
function blank(name = '') {
  return {
    id: '', name, color: COLORS[0], emoji: '', channel_name: '', niche: '', audience: '', language_note: '',
    style: '', auto_style: null, voice: null, minutes: null, avatar: null, offer: null,
    persona: { tone: '', rules_always: '', rules_never: '', notes: '' }, character: null, features: {},
    outputs: { ...OUT_DEFAULT }, created: null, updated: null,
  };
}
const str = (v, cap = STR_MAX) => String(v ?? '').slice(0, cap);
function normalize(b) {
  const m = blank();
  if (!b || typeof b !== 'object') return m;
  for (const k of ['id', 'name', 'color', 'emoji', 'channel_name', 'niche', 'audience', 'language_note', 'style']) if (b[k] != null) m[k] = String(b[k]);
  if (!/^#[0-9A-Fa-f]{6}$/.test(m.color)) m.color = COLORS[0];
  m.auto_style = b.auto_style === true ? true : b.auto_style === false ? false : null;
  const v = b.voice;
  m.voice = v && (v.voice_id || v.provider) ? { provider: str(v.provider, 40), voice_id: str(v.voice_id, 200), voice_name: str(v.voice_name, 200), gender: v.gender === 'male' || v.gender === 'female' ? v.gender : '' } : null;
  m.minutes = b.minutes != null && isFinite(+b.minutes) && +b.minutes > 0 ? clamp(Math.round(+b.minutes), 1, 60) : null;
  const a = b.avatar;
  m.avatar = a && a.id ? { id: String(a.id), seconds: clamp(Math.round(+a.seconds || 8), 1, AV_MAX_S), count: clamp(Math.round(+a.count || 1), 1, 6) } : null;
  const o = b.offer;
  m.offer = o && o.slug ? { slug: String(o.slug), plugs: clamp(Math.round(+o.plugs || 1), 1, 2) } : null;
  const p = b.persona || {};
  m.persona = { tone: str(p.tone), rules_always: str(p.rules_always), rules_never: str(p.rules_never), notes: str(p.notes) };
  const c = b.character;
  m.character = c && (c.text || c.image) ? { text: str(c.text), image: str(c.image, 300) } : null;
  m.features = {};
  if (b.features && typeof b.features === 'object') for (const [k, val] of Object.entries(b.features)) m.features[k] = !!val;
  const out = b.outputs || {};
  m.outputs = {
    subs: out.subs !== undefined ? !!out.subs : OUT_DEFAULT.subs,
    thumb: out.thumb !== undefined ? !!out.thumb : OUT_DEFAULT.thumb,
    thumbn: clamp(Math.round(+out.thumbn || OUT_DEFAULT.thumbn), 1, 4),
    desc: out.desc !== undefined ? !!out.desc : OUT_DEFAULT.desc,
    chapters: clamp(Math.round(out.chapters != null && isFinite(+out.chapters) ? +out.chapters : OUT_DEFAULT.chapters), 0, 20),
    sources: out.sources !== undefined ? !!out.sources : OUT_DEFAULT.sources,
    sourcesn: clamp(Math.round(+out.sourcesn || OUT_DEFAULT.sourcesn), 3, 10),
  };
  m.created = b.created ?? null;
  m.updated = b.updated ?? null;
  return m;
}
/** the JSON the server stores (studio_api._brand_clean) */
function toPayload(m) {
  return {
    name: m.name.trim(), color: m.color, emoji: m.emoji.trim(), channel_name: m.channel_name.trim(), niche: m.niche.trim(),
    audience: m.audience.trim(), language_note: m.language_note.trim(), style: m.style, auto_style: m.auto_style,
    voice: m.voice, minutes: m.minutes, avatar: m.avatar, offer: m.offer,
    persona: { tone: m.persona.tone.trim(), rules_always: m.persona.rules_always.trim(), rules_never: m.persona.rules_never.trim(), notes: m.persona.notes.trim() },
    character: m.character && (m.character.text.trim() || m.character.image) ? { text: m.character.text.trim(), image: m.character.image } : null,
    features: { ...m.features }, outputs: { ...m.outputs },
  };
}
const sig = m => JSON.stringify(toPayload(m));
const clone = m => normalize(JSON.parse(JSON.stringify({ ...toPayload(m), id: m.id, created: m.created, updated: m.updated })));

/**
 * The text a brand puts into the video's extra instructions (/api/run `extra`, ≤ 4000 chars) — what the preview on
 * the Script persona tab shows. It is draft.personaExtra (P1) whenever draft.js is loaded, so the preview is exactly
 * what applyBrand sends; until then an identical copy of it.
 */
let _personaExtra = null;
import('../draft.js').then(m => { if (typeof m.personaExtra === 'function') _personaExtra = m.personaExtra; }).catch(() => {});
function sentence(label, text) {
  const t = String(text || '').trim();
  if (!t) return '';
  return `${label}: ${t}${/[.!?…:]$/.test(t) ? '' : '.'}`;
}
function localExtra(b) {
  if (!b) return '';
  const p = b.persona || {};
  return [
    sentence('Channel', b.channel_name), sentence('Niche', b.niche), sentence('Audience', b.audience),
    sentence('Tone', p.tone), sentence('Always', p.rules_always), sentence('Never', p.rules_never),
    sentence('Language', b.language_note), String(p.notes || '').trim(),
  ].filter(Boolean).join('\n').slice(0, EXTRA_MAX);
}
export function brandExtra(b) {
  if (!b) return '';
  if (_personaExtra) { try { return String(_personaExtra(b) || '').slice(0, EXTRA_MAX); } catch { /* fall through */ } }
  return localExtra(b);
}

// ── data helpers ───────────────────────────────────────────────────────────────────────────────
let _products = null;
function loadProducts(force = false) {
  if (!force && _products) return _products;
  const p = api('/api/products').then(d => (Array.isArray(d.products) ? d.products : []));
  _products = p;
  p.catch(() => { if (_products === p) _products = null; });
  return p;
}
const _voiceNow = new Map();
function styleVoice(style) {
  if (!style) return Promise.resolve(null);
  if (_voiceNow.has(style)) return _voiceNow.get(style);
  const p = api('/api/voice?style=' + encodeURIComponent(style));
  _voiceNow.set(style, p);
  p.catch(() => { if (_voiceNow.get(style) === p) _voiceNow.delete(style); });
  return p;
}
function studioOf(c) { return c ? presenterStudio(c) : 'production'; }
const usesPresenter = c => !!c && studiosOf(c).some(t => (t === 'avatar' || t === '3d') && offeredOf(c, (channelsCached() || {}).features, t).includes('avatar'));
const usesProduct = c => !!c && studiosOf(c).includes('avatar');
const charSrc = rel => rel ? '/charimg/' + encodeURIComponent(String(rel).split('/').pop()) : '';
function normVoice(v) {
  if (!v) return null;
  if (typeof v === 'object' && ('pick' in v || 'default' in v) && !('voice_id' in v) && !('id' in v)) v = v.pick;   // a /api/voice payload
  if (!v) return null;
  const id = v.voice_id || v.id;
  if (!id) return null;
  return { provider: String(v.provider || ''), voice_id: String(id), voice_name: String(v.voice_name || v.name || id).slice(0, 200), gender: v.gender === 'male' || v.gender === 'female' ? v.gender : '' };
}
function voiceDot(name) { return `<span class="br-vdot" style="--h:${hue(name || '')}" aria-hidden="true"></span>`; }
function brandDot(b) { return `<span class="br-dot" style="--c:${esc(b.color || COLORS[0])}" aria-hidden="true">${b.emoji ? esc(b.emoji) : ''}</span>`; }
const labelOfStyle = (ch, s) => { const c = ch && ch.byName[s]; return c ? shortLabel(c) : s; };

// ── pickers (other pages' exports, with fallbacks) ─────────────────────────────────────────────
async function pickStyle({ current, auto, onPick }) {
  const ch = channelsCached();
  const c = ch && ch.byName[current];
  try {
    const m = await import('./styles.js');
    if (typeof m.openStylePicker === 'function') {
      return m.openStylePicker({ tab: c ? studioOf(c) : 'production', current: { style: current || '', auto: auto ?? undefined }, onPick });
    }
  } catch (e) { console.warn('[brands] styles.js', e); }
  return fallbackStylePicker({ current, onPick });
}
function fallbackStylePicker({ current, onPick }) {
  const ch = channelsCached();
  if (!ch) return;
  const order = { avatar: 1, production: 0, '3d': 2 };
  const rows = [...ch.channels].sort((a, b) => (order[studioOf(a)] ?? 3) - (order[studioOf(b)] ?? 3) || (a.order ?? 999) - (b.order ?? 999));
  const body = h(`<div class="br-fsp">
    <label class="search">${icon('search', 16)}<input type="search" placeholder="Search styles…" aria-label="Search styles" spellcheck="false"></label>
    <div class="br-fsp-list sty-pop" role="listbox" aria-label="Styles"></div></div>`);
  const list = $('.br-fsp-list', body), q = $('input', body);
  const groupName = c => ({ production: 'Frontier Production', avatar: 'AI Avatar', '3d': 'Frontier 3D' })[studioOf(c)] || 'Other';
  function draw() {
    const t = q.value.trim().toLowerCase();
    let last = null, html = '';
    for (const c of rows) {
      if (t && ![c.name, c.label, c.tagline, c.language].join(' ').toLowerCase().includes(t)) continue;
      const g = groupName(c);
      if (g !== last) { html += `<div class="sty-pop-group overline">${esc(g)}</div>`; last = g; }
      const sel = c.name === current;
      html += `<button type="button" class="sty-opt" role="option" aria-selected="${sel}" data-name="${esc(c.name)}">${styleThumb(c)}<span class="sty-opt-text"><b>${esc(shortLabel(c))}</b><small>${esc(subLabel(c) || c.language || '')}</small></span>${sel ? `<span class="sty-opt-check">${icon('check', 16)}</span>` : ''}</button>`;
    }
    list.innerHTML = html || '<p class="subtle br-fsp-none">No style matches.</p>';
  }
  wireThumbFallback(body);
  draw();
  q.addEventListener('input', debounce(draw, 120));
  const m = ui.modal({ title: 'Pick a style', subtitle: 'The look of every video of this brand.', size: 'md', body, initialFocus: () => q });
  list.addEventListener('click', e => {
    const b = e.target.closest('.sty-opt');
    if (!b) return;
    m.close();
    onPick({ style: b.dataset.name });
  });
  list.addEventListener('keydown', e => {
    const all = $$('.sty-opt', list), i = all.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); all[Math.min(all.length - 1, i + 1)]?.focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); if (i <= 0) q.focus(); else all[i - 1].focus(); }
  });
  q.addEventListener('keydown', e => { if (e.key === 'ArrowDown') { e.preventDefault(); $('.sty-opt', list)?.focus(); } });
  return m;
}

async function pickVoice({ style, current, onPicked }) {
  try {
    const m = await import('./voices.js');
    if (typeof m.openVoicePicker === 'function') {
      // save:false / purpose:'brand' — nothing is saved now: the brand keeps the voice, and draft.applyBrandVoice
      // makes it the style's pick only when a video is sent with this brand (no Reset, no own voiceover here)
      return m.openVoicePicker({ style, mode: 'ai', current, save: false, purpose: 'brand', onPicked });
    }
  } catch (e) { console.warn('[brands] voices.js', e); }
  return fallbackVoicePicker({ style, current, onPicked });
}
async function fallbackVoicePicker({ style, current, onPicked }) {
  const body = h(`<div class="br-fvp">${ui.skeleton('line', 3).outerHTML}</div>`);
  const m = ui.modal({ title: 'Voice for this brand', subtitle: `Picked for ${labelOfStyle(channelsCached(), style)} when you press send.`, size: 'md', body });
  let v;
  try { v = await styleVoice(style); }
  catch (e) { body.innerHTML = `<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t load the voices</b><p>${esc(e.message)}</p></div></div>`; return m; }
  const row = v.pick || v.default;
  const provs = (v.providers || []).filter(p => p.ok);
  body.innerHTML = `
    <div class="br-fvp-now">${voiceDot(row ? row.name : '')}<div><b>${esc(row ? row.name : 'The style’s own voice')}</b><small class="subtle">${v.pick ? 'this style’s current pick' : 'this style’s own voice'}${row && row.provider ? ' · ' + esc(row.provider) : ''}</small></div>
      <button type="button" class="btn sm" data-a="style">Use the style’s voice</button></div>
    <div class="br-fvp-form">
      <p class="field-label">Or paste a voice id</p>
      <div class="br-fvp-grid">
        <label class="field"><span class="field-label">Service</span><select data-f="provider">${provs.map(p => `<option value="${esc(p.key)}" ${current && current.provider === p.key ? 'selected' : ''}>${esc(p.label)}</option>`).join('')}</select></label>
        <label class="field"><span class="field-label">Voice id</span><input data-f="id" spellcheck="false" placeholder="a voice id" value="${esc(current ? current.voice_id : '')}"></label>
        <label class="field"><span class="field-label">Name <span class="opt">optional</span></span><input data-f="name" spellcheck="false" value="${esc(current ? current.voice_name : '')}"></label>
        <label class="field"><span class="field-label">Voice</span><select data-f="gender"><option value="">—</option><option value="female" ${current && current.gender === 'female' ? 'selected' : ''}>Woman</option><option value="male" ${current && current.gender === 'male' ? 'selected' : ''}>Man</option></select></label>
      </div>
      <div class="br-fvp-foot"><a class="link-quiet" href="#/voices?style=${encodeURIComponent(style)}">Browse the whole voice library</a><button type="button" class="btn" data-a="id">Use this id</button></div>
    </div>`;
  body.addEventListener('click', e => {
    const a = e.target.closest('[data-a]');
    if (!a) return;
    if (a.dataset.a === 'style') { m.close(); onPicked(null); return; }
    const id = $('[data-f=id]', body).value.trim();
    if (!/^[\w.\- ]{1,100}$/.test(id)) { ui.toast('That does not look like a voice id.', { kind: 'warn' }); $('[data-f=id]', body).focus(); return; }
    m.close();
    onPicked({ provider: $('[data-f=provider]', body).value, voice_id: id, voice_name: $('[data-f=name]', body).value.trim() || id, gender: $('[data-f=gender]', body).value });
  });
  return m;
}

async function pickProduct({ current, onPick }) {
  try {
    const m = await import('./products.js');
    if (typeof m.openProductPicker === 'function') return m.openProductPicker({ current, onPick });
  } catch (e) { console.warn('[brands] products.js', e); }
  return fallbackProductPicker({ current: current && current.slug, onPick });
}
async function fallbackProductPicker({ current, onPick }) {
  const body = h(`<div class="br-fpp">${ui.skeleton('row', 3).outerHTML}</div>`);
  const m = ui.modal({ title: 'Product to sell', subtitle: 'The host mentions it in the video, with the cover, price and a QR code on screen.', size: 'md', body });
  let rows;
  try { rows = await loadProducts(true); }
  catch (e) { body.innerHTML = `<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t load the products</b><p>${esc(e.message)}</p></div></div>`; return m; }
  body.innerHTML = `<div class="row-list br-fpp-list">
    <button type="button" class="row" data-slug="" aria-pressed="${!current}"><span class="br-cover none">—</span><span class="row-main"><span class="row-title">No product</span><span class="row-meta">The video sells nothing.</span></span></button>
    ${rows.map(p => `<button type="button" class="row" data-slug="${esc(p.slug)}" aria-pressed="${current === p.slug}" ${p.ready ? '' : 'aria-disabled="true"'}>
      ${p.cover ? `<img class="br-cover" src="/api/products/${encodeURIComponent(p.slug)}/cover.jpg" alt="" loading="lazy">` : `<span class="br-cover none">${icon('book', 16)}</span>`}
      <span class="row-main"><span class="row-title">${esc(p.title || p.slug)}</span><span class="row-meta">${[p.size, p.price].filter(Boolean).map(esc).join(' · ')}</span></span>
      <span class="row-side"><span class="badge ${p.ready ? 'ok' : 'warn'}">${esc(p.ready ? 'ready' : p.state || 'not ready')}</span></span></button>`).join('')}
  </div>
  ${rows.length ? '' : '<p class="subtle br-fpp-empty">No products on this computer yet — make one with the Offer generator on Products.</p>'}
  <p class="br-fpp-foot"><a class="link-quiet" href="#/products">Open Products</a></p>`;
  body.addEventListener('click', e => {
    const b = e.target.closest('.row[data-slug]');
    if (!b) return;
    if (b.getAttribute('aria-disabled') === 'true') { ui.toast('That product is not ready yet — finish it on Products first.', { kind: 'warn' }); return; }
    m.close();
    const p = rows.find(x => x.slug === b.dataset.slug);
    onPick(p || null);
  });
  return m;
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// THE EDITOR (page and sheet share it)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function brandEditor({ model, ch, compact = false, tab = 'overview', onChange }) {
  const st = { m: model, tab, ch, rendered: new Set() };
  const uid = 'br' + Math.random().toString(36).slice(2, 7);
  const el = h(`<div class="br-editor${compact ? ' compact' : ''}">
    <div class="tabs br-tabs" role="tablist" aria-label="Brand profile">${TABS.map(t =>
      `<button type="button" class="tab" role="tab" id="${uid}-t-${t.id}" aria-controls="${uid}-p-${t.id}" data-t="${t.id}">${icon(t.icon, 16)}${esc(t.label)}</button>`).join('')}</div>
    <div class="br-panes">${TABS.map(t => `<section class="br-pane" id="${uid}-p-${t.id}" role="tabpanel" aria-labelledby="${uid}-t-${t.id}" data-p="${t.id}" hidden></section>`).join('')}</div>
  </div>`);
  wireThumbFallback(el);
  wireAvatarFallback(el);
  const pane = id => el.querySelector(`.br-pane[data-p="${id}"]`);
  const M = () => st.m;
  const c = () => (st.ch && st.ch.byName[M().style]) || null;
  const emit = (what) => { onChange && onChange(what); };

  function row(label, help, control, { id, cls = '' } = {}) {
    return `<div class="br-row ${cls}"><div class="br-row-text">${id ? `<label class="br-label" for="${id}">${label}</label>` : `<span class="br-label">${label}</span>`}${help ? `<p class="br-help">${help}</p>` : ''}</div><div class="br-row-ctl">${control}</div></div>`;
  }
  const fid = k => `${uid}-${k.replace(/\./g, '-')}`;
  const text = (k, v, { ph = '', max = 200, area = 0 } = {}) => area
    ? `<textarea class="textarea" id="${fid(k)}" data-k="${k}" rows="${area}" maxlength="${max}" placeholder="${esc(ph)}" spellcheck="true">${esc(v)}</textarea>`
    : `<input class="input" id="${fid(k)}" data-k="${k}" maxlength="${max}" placeholder="${esc(ph)}" value="${esc(v)}" spellcheck="false" autocomplete="off">`;

  // ── Overview ──
  function drawOverview() {
    const m = M();
    pane('overview').innerHTML = intro('overview') +
      row('Name <span class="br-req" aria-hidden="true">*</span>', 'Shows in the Brand pill, the palette and here. Only you see it.', text('name', m.name, { ph: 'e.g. Grandma’s Kitchen', max: 120 }), { id: fid('name') }) +
      row('Colour', 'The dot on the Brand pill, so you can tell profiles apart. Not used inside the video.', `
        <div class="br-swatches" role="radiogroup" aria-label="Colour">${COLORS.map(col => `<button type="button" class="br-swatch" role="radio" aria-checked="${m.color.toUpperCase() === col}" data-color="${col}" style="--c:${col}" aria-label="${col}"></button>`).join('')}
          <label class="br-swatch br-custom" style="--c:${esc(m.color)}" data-tip="Any colour"><input type="color" data-k="color" value="${esc(m.color)}" aria-label="Any colour">${icon('plus', 14)}</label>
        </div>`) +
      row('Emoji', 'Optional, shown beside the name.', `<div class="br-emoji">${text('emoji', m.emoji, { ph: '🎬', max: 16 })}<div class="br-emoji-picks">${EMOJI.map(e => `<button type="button" class="br-emo" data-emoji="${e}" aria-label="Use ${e}">${e}</button>`).join('')}</div></div>`, { id: fid('emoji') }) +
      row('Channel name', 'Your YouTube channel. The script writer knows whose channel it writes for — it goes into the extra instructions.', text('channel_name', m.channel_name, { ph: 'e.g. Grandma’s Kitchen', max: 200 }), { id: fid('channel_name') }) +
      row('Niche', 'What the channel covers. Goes into the extra instructions.', text('niche', m.niche, { ph: 'e.g. frugal home cooking from scratch', max: 300 }), { id: fid('niche') }) +
      row('Audience', 'Who watches. The script pitches its words and examples at them.', text('audience', m.audience, { ph: 'e.g. Busy parents in the US, 30–55, who cook on a budget', max: 1000, area: 3 }), { id: fid('audience') }) +
      row('Language note', 'Spelling, terms, units, names to keep. The language itself comes from the style — a brand can’t change it.', text('language_note', m.language_note, { ph: 'e.g. American spelling; cups and °F; say “stove”, not “hob”', max: 1000, area: 2 }), { id: fid('language_note') });
  }

  // ── Voice & style ──
  function drawVoice() {
    const m = M(), cc = c();
    const auto = cc && cc.auto_style;
    const wpm = (cc && +cc.wpm) || 140;
    pane('voice').innerHTML = intro('voice') +
      row('Style', 'The look of every video: footage, graphics, captions and music. Empty keeps whatever style the composer has.', `
        <div class="br-pick">${cc ? `${styleThumb(cc, 'sty-thumb br-sthumb')}<div class="br-pick-text"><b>${esc(shortLabel(cc))}</b><small>${esc([subLabel(cc), cc.language && cc.language !== 'English' ? cc.language : ''].filter(Boolean).join(' · '))}</small></div>`
          : m.style ? `<span class="sty-thumb br-sthumb" style="--h:0"></span><div class="br-pick-text"><b>${esc(m.style)}</b><small class="err-text">This style is not installed on this computer.</small></div>`
          : `<div class="br-pick-text"><b class="subtle">No style</b><small>The composer keeps its own.</small></div>`}
          <div class="br-pick-actions"><button type="button" class="btn sm" data-act="style">${m.style ? 'Change' : 'Pick a style'}</button>${m.style ? '<button type="button" class="btn ghost sm" data-act="style-clear">Clear</button>' : ''}</div></div>`) +
      (auto ? row('✨ AI Style', 'AI Style designs a new look for every title. A fixed look keeps every video on brand.', `
        <div class="seg" role="group" aria-label="AI Style">
          <button type="button" data-auto="" aria-pressed="${m.auto_style === null}">Leave as is</button>
          <button type="button" data-auto="1" aria-pressed="${m.auto_style === true}">${icon('sparkles', 14)}AI Style per title</button>
          <button type="button" data-auto="0" aria-pressed="${m.auto_style === false}">Fixed look</button>
        </div>`) : '') +
      row('Voice', m.style ? `Who reads the script. Picked for ${esc(labelOfStyle(st.ch, m.style))} when you press send — voice picks are kept per style.` : 'Who reads the script. Pick a style first — voice picks are kept per style.', `
        <div class="br-pick br-voice">${m.voice ? `${voiceDot(m.voice.voice_name)}<div class="br-pick-text"><b>${esc(m.voice.voice_name || m.voice.voice_id)}</b><small>${esc([m.voice.provider, m.voice.gender === 'female' ? 'woman' : m.voice.gender === 'male' ? 'man' : ''].filter(Boolean).join(' · '))}</small></div>`
          : `${voiceDot('')}<div class="br-pick-text"><b>The style’s voice</b><small class="br-voice-now">${m.style ? '<span class="skeleton sk-line" style="width:120px;display:inline-block;height:10px"></span>' : 'Whatever the style speaks with'}</small></div>`}
          <div class="br-pick-actions"><button type="button" class="btn sm" data-act="voice" ${m.style ? '' : 'disabled data-tip="Pick a style first"'}>${m.voice ? 'Change' : 'Pick a voice'}</button>${m.voice ? '<button type="button" class="btn ghost sm" data-act="voice-clear">Use the style’s</button>' : ''}</div></div>`) +
      row('Length', `How long each video runs${m.minutes ? ` — ≈ ${fmt.num(m.minutes * wpm)} words at ${fmt.num(wpm)} wpm` : ''}. A pasted script or your own voiceover sets the length instead.`, `
        <div class="chips br-lens" role="group" aria-label="Length">
          <button type="button" class="chip" data-min="" aria-pressed="${m.minutes == null}">Not set</button>
          ${LENS.map(n => `<button type="button" class="chip" data-min="${n}" aria-pressed="${m.minutes === n}">${n} min</button>`).join('')}
          <label class="chip br-other${m.minutes != null && !LENS.includes(m.minutes) ? ' on' : ''}">other <input type="number" class="br-num" min="1" max="60" step="1" data-k="minutes" value="${m.minutes != null && !LENS.includes(m.minutes) ? m.minutes : 15}" aria-label="Minutes (1–60)"> min</label>
        </div>`);
    if (!m.voice && m.style) {
      styleVoice(m.style).then(v => {
        const n = $('.br-voice-now', pane('voice'));
        if (!n || M().voice || M().style !== m.style) return;
        const r = v && (v.pick || v.default);
        n.textContent = r ? `${v.pick ? 'Now: ' : ''}${r.name}${r.provider ? ' · ' + r.provider : ''}` : 'The style’s own voice';
      }).catch(() => { const n = $('.br-voice-now', pane('voice')); if (n) n.textContent = 'The style’s own voice'; });
    }
  }

  // ── Presenter & product ──
  // the style's presenter as /api/avatars sees it (who draws it, its price, a presenter-led style's pace), per style
  const presLib = {};
  function presenterOf(style) {
    if (!style) return null;
    if (presLib[style] !== undefined) return presLib[style];
    presLib[style] = null;
    loadPresenters(style).then(lib => {
      presLib[style] = lib;
      if (M().style === style && st.rendered.has('presenter')) redraw('presenter');
      if (M().style === style && st.rendered.has('features')) redraw('features');
    }).catch(() => { delete presLib[style]; });
    return null;
  }
  const perSecondOf = lib => (lib && +lib.perSecond) || +(((st.ch.prices || {}).flat || {}).avatar || {}).per_second || AV_PER_S;
  const brandMinutes = () => (M().minutes != null ? M().minutes : undefined);
  const pacedVideo = pl => { const n = Math.max(1, Math.round(pl.minutes)); return `${[8, 11, 18].includes(n) ? 'an' : 'a'} ${n}-min video`; };
  function drawPresenter() {
    const m = M(), cc = c(), ch = st.ch;
    const lib = presenterOf(m.style), perS = perSecondOf(lib);
    const pace = lib ? lib.pace : null, paced = !!(pace && pace.perMin > 0);
    const a = m.avatar;
    const plan = a ? presenterPlan(a.seconds, a.count, pace, brandMinutes()) : null;
    const pres = cc && !usesPresenter(cc) && a ? `<div class="callout warn br-call">${icon('alert', 16)}<div class="callout-body"><p>${esc(shortLabel(cc))} doesn’t open with a presenter, so this is ignored for it. Presenters work in the AI Avatar and 3D styles.</p></div></div>` : '';
    const prod = cc && !usesProduct(cc) && m.offer ? `<div class="callout warn br-call">${icon('alert', 16)}<div class="callout-body"><p>${esc(shortLabel(cc))} is not an AI Avatar style, so it won’t sell the product.</p></div></div>` : '';
    pane('presenter').innerHTML = intro('presenter') +
      row('Presenter', paced ? 'A real-looking person leads the video, speaking to camera for a share of every minute — always from the start of a sentence to its end.' : 'A real-looking person speaks your first lines to camera, then it cuts to the pictures — the cut lands on a pause in the read, never mid-word.', `
        <div class="br-pick">${a ? `${avatarThumb(a.id, { cls: 'br-avthumb' })}<div class="br-pick-text"><b>${esc(avatarName(a.id))}</b><small class="mono">${a.seconds} s · ${paced ? `about ${plan.appearances} appearances` : a.count === 1 ? 'intro only' : a.count + '×'}</small></div>`
          : `<div class="br-pick-text"><b class="subtle">No presenter</b><small>The composer keeps its own pick.</small></div>`}
          <div class="br-pick-actions"><button type="button" class="btn sm" data-act="avatar">${a ? 'Change' : 'Choose a presenter'}</button>${a ? '<button type="button" class="btn ghost sm" data-act="avatar-clear">Remove</button>' : ''}</div></div>${pres}`) +
      (a ? row(paced ? 'Intro seconds' : 'Seconds of presenter', paced ? 'How long the presenter speaks at the start; after that the style brings him back at its own pace.' : `How long the presenter speaks at the start. Frontier sends at most ${AV_MAX_S} s.`, `
        <div class="br-range"><input type="range" class="range" min="1" max="${AV_MAX_S}" step="1" data-k="avatar.seconds" value="${a.seconds}" style="--p:${((a.seconds - 1) / (AV_MAX_S - 1) * 100).toFixed(1)}%" aria-label="${paced ? 'Intro seconds' : 'Seconds of presenter'}" aria-valuetext="${a.seconds} seconds"><output class="mono br-rangeval">${a.seconds} s</output></div>`) +
        row('Appearances', paced ? 'Set by the style: the presenter comes back on a pause in the read, a share of every minute.' : 'Beyond the intro the presenter comes back during the video, on a pause in the read; while the presenter is on screen nothing else is shown.', `
        ${paced ? `<p class="br-help" data-paced>about <b class="mono">${plan.appearances}</b> in ${pacedVideo(plan)}</p>`
        : `<div class="seg br-count" role="group" aria-label="Appearances">${[1, 2, 3, 4, 5, 6].map(n => `<button type="button" data-count="${n}" aria-pressed="${a.count === n}">${n === 1 ? 'Intro only' : n + '×'}</button>`).join('')}</div>`}
        <p class="br-cost">${presenterCost(a.seconds, a.count, perS, pace, brandMinutes()).html}</p>
        ${lib ? `<p class="br-help">${esc(lib.providerLine)}</p>` : ''}`) : '') +
      row('Product', 'The book or guide the video sells. The host mentions it in the video, with the cover, price and a QR code on screen.', `
        <div class="br-pick br-prod">${m.offer ? `<span class="br-cover none" aria-hidden="true">${icon('book', 16)}</span><div class="br-pick-text"><b>${esc(m.offer.slug)}</b><small>Loading…</small></div>`
          : `<div class="br-pick-text"><b class="subtle">No product</b><small>The video sells nothing.</small></div>`}
          <div class="br-pick-actions"><button type="button" class="btn sm" data-act="product">${m.offer ? 'Change' : 'Choose a product'}</button>${m.offer ? '<button type="button" class="btn ghost sm" data-act="product-clear">Remove</button>' : ''}</div></div>${prod}`) +
      row('Mentions', 'How often the host brings the product up.', `
        <div class="seg br-plugs" role="group" aria-label="Mentions">
          <button type="button" data-plugs="1" aria-pressed="${!m.offer || m.offer.plugs === 1}" ${m.offer ? '' : 'disabled'}>Once, halfway</button>
          <button type="button" data-plugs="2" aria-pressed="${!!m.offer && m.offer.plugs === 2}" ${m.offer ? '' : 'disabled'}>Twice</button>
        </div>`, { cls: m.offer ? '' : 'off' });
    if (m.offer) {
      const slug = m.offer.slug;
      loadProducts().then(rows => {
        const box = $('.br-prod', pane('presenter'));
        if (!box || !M().offer || M().offer.slug !== slug) return;
        const p = rows.find(x => x.slug === slug);
        const cov = $('.br-cover', box), t = $('.br-pick-text', box);
        if (!p) { t.innerHTML = `<b>${esc(slug)}</b><small class="warn-text">Not on this computer any more.</small>`; return; }
        if (p.cover) cov.outerHTML = `<img class="br-cover" src="/api/products/${encodeURIComponent(p.slug)}/cover.jpg" alt="" loading="lazy">`;
        t.innerHTML = `<b>${esc(p.title || p.slug)}</b><small>${esc([p.price, p.size].filter(Boolean).join(' · '))}${p.ready ? '' : ` · <span class="warn-text">${esc(p.state || 'not ready')}</span>`}</small>`;
      }).catch(() => { const t = $('.br-prod .br-pick-text small', pane('presenter')); if (t) t.textContent = 'Couldn’t load the product list.'; });
    }
  }

  // ── Script persona ──
  function drawPersona() {
    const m = M();
    pane('persona').innerHTML = intro('persona') +
      row('Tone', 'How the narrator sounds.', text('persona.tone', m.persona.tone, { ph: 'e.g. Warm and plain-spoken, a little funny. Short sentences.', max: STR_MAX, area: 2 }), { id: fid('persona.tone') }) +
      row('Always', 'Rules every script follows.', text('persona.rules_always', m.persona.rules_always, { ph: 'e.g. Open with a question. Give prices in dollars. End with one thing to try today.', max: STR_MAX, area: 3 }), { id: fid('persona.rules_always') }) +
      row('Never', 'Things the script never does.', text('persona.rules_never', m.persona.rules_never, { ph: 'e.g. No clickbait words like “shocking”. No medical claims.', max: STR_MAX, area: 3 }), { id: fid('persona.rules_never') }) +
      row('Notes', 'Anything else the writer should know — recurring jokes, a sign-off, names to use.', text('persona.notes', m.persona.notes, { ph: 'e.g. Sign off with “See you in the kitchen.”', max: STR_MAX, area: 3 }), { id: fid('persona.notes') }) +
      `<div class="br-preview">
        <div class="br-preview-head"><span class="br-label">What the script writer reads</span><span class="mono subtle br-preview-n"></span><button type="button" class="btn ghost xs" data-act="copy-extra">${icon('copy', 14)}<span>Copy</span></button></div>
        <pre class="br-preview-text"></pre>
        <p class="br-help">Built from the Overview and this tab. Picking the brand puts it in the composer’s Extra instructions, where you can still edit it for one video.</p>
      </div>`;
    updatePreview();
  }
  function updatePreview() {
    const p = pane('persona');
    const pre = $('.br-preview-text', p);
    if (!pre) return;
    const x = brandExtra(toPayload(M()));
    pre.textContent = x || 'Nothing yet — fill in the fields above, or the Overview.';
    pre.classList.toggle('empty', !x);
    $('.br-preview-n', p).textContent = `${fmt.num(x.length)} / ${fmt.num(EXTRA_MAX)}`;
  }

  // ── Character ──
  function drawCharacter() {
    const m = M(), cc = c(), ch = st.ch;
    const users = characterStyles(ch).map(shortLabel);
    const k = m.character;
    const note = cc ? (cc.character
      ? `<div class="callout info br-call">${icon('info', 16)}<div class="callout-body"><p>${esc(shortLabel(cc))} is built on a recurring character. Without one here, it uses the style’s own.</p></div></div>`
      : (k ? `<div class="callout warn br-call">${icon('alert', 16)}<div class="callout-body"><p>${esc(shortLabel(cc))} has no recurring character, so this is ignored for it${users.length ? ` — styles that use one: ${esc(users.join(', '))}` : ''}.</p></div></div>` : ''))
      : '';
    pane('character').innerHTML = intro('character') +
      row('Character', 'The picture goes to the image model as the reference for every still; a full-body drawing on a plain background works best.', `
        <div class="br-pick">${k && k.image ? `<img class="br-charthumb" src="${esc(charSrc(k.image))}" alt="" loading="lazy"><div class="br-pick-text"><b class="br-charname">${esc(String(k.image).split('/').pop())}</b><small class="mono">assets/${esc(k.image)}</small></div>`
          : `<div class="br-pick-text"><b class="subtle">No character</b><small>${users.length ? 'Used by ' + esc(users.join(', ')) : 'Only styles built on a recurring character use one'}</small></div>`}
          <div class="br-pick-actions"><button type="button" class="btn sm" data-act="character">${k ? 'Change' : 'Choose a character'}</button>${k ? '<button type="button" class="btn ghost sm" data-act="character-clear">Remove</button>' : ''}</div></div>${note}`) +
      (k ? row('The same person in words', 'Repeated in every picture prompt. Keep it true to the picture.', text('character.text', k.text, { ph: 'THE MAIN CHARACTER is the woman from the reference image, and she is in EVERY frame: …', max: STR_MAX, area: 6 }), { id: fid('character.text') }) : '');
    if (k && k.image) {
      loadCharacters().then(list => {
        const x = list.find(r => r.rel === k.image);
        const n = $('.br-charname', pane('character'));
        if (n && x) n.textContent = x.channel ? `${labelOfStyle(st.ch, x.channel)}’s character` : (x.label || n.textContent);
      }).catch(() => {});
    }
  }

  // ── What goes in ──
  /** what the style offers and has on by default (classic offeredOf / c.features.on) */
  function featBase() {
    const cc = c(), FEATURES = st.ch.features || [];
    const offered = cc ? offeredOf(cc, FEATURES, null) : FEATURES.filter(f => !f.explicit).map(f => f.key);
    const def = cc && cc.features && Array.isArray(cc.features.on) ? cc.features.on : offered;
    return { offered, def };
  }
  function featRows() {
    const m = M(), cc = c(), ch = st.ch;
    const FEATURES = ch.features || [];
    const { offered, def } = featBase();
    const caps = (ch.caps && ch.caps.features) || {};
    const prices = ch.prices || {};
    const secs = m.avatar ? m.avatar.seconds : 8;
    const plib = presenterOf(m.style);
    const avPlan = presenterPlan(secs, m.avatar ? m.avatar.count : 1, plib ? plib.pace : null, brandMinutes());
    const val = k => {
      const cap = caps[k] || { ok: true };
      if (cap.ok === false) return false;
      return m.features[k] !== undefined ? m.features[k] : def.includes(k);
    };
    const rows = [];
    for (const f of FEATURES) {
      if (!offered.includes(f.key)) continue;
      const cap = caps[f.key] || { ok: true };
      let on = val(f.key), disabled = cap.ok === false, forced = '';
      if (f.key === 'depth' && offered.includes('ai_images') && !val('ai_images')) { on = false; disabled = true; forced = 'Needs AI images on.'; }
      const flat = (prices.flat || {})[f.key];
      let tag;
      if (f.key === 'avatar' && flat && +flat.per_second > 0) {
        tag = `≈ $${(perSecondOf(plib) * avPlan.seconds).toFixed(2)} ${avPlan.paced || avPlan.appearances > 1 ? 'a video' : 'once'}`;
      } else if (flat && +flat.per_second > 0) tag = `≈ $${(+flat.per_second * secs).toFixed(2)} once`;
      else {
        const per = f.key === 'ai_images' ? ((cc && +cc.pictures_per_min) || 2.5) * (+prices.picture || 0.01) : +(((prices.features || {})[f.key] || {}).per_min) || 0;
        tag = per > 0.0005 ? `≈ $${per < 0.1 ? per.toFixed(3) : per.toFixed(2)}/min` : 'free';
      }
      const note = (((prices.features || {})[f.key] || {}).note) || (flat && flat.note) || '';
      const changedFlag = m.features[f.key] !== undefined && m.features[f.key] !== def.includes(f.key) && cap.ok !== false;
      rows.push({ f, on, disabled, forced, cap, tag, note, child: !!(f.parent && offered.includes(f.parent)), changed: changedFlag });
    }
    return rows;
  }
  function drawFeatures() {
    const m = M(), cc = c();
    const rows = featRows();
    const nChanged = rows.filter(r => r.changed).length;
    const o = m.outputs;
    pane('features').innerHTML = intro('features') +
      (cc ? '' : `<div class="callout info br-call">${icon('info', 16)}<div class="callout-body"><p>No style picked — these are every switch Frontier has. Pick a style on <button type="button" class="link" data-goto="voice">Voice &amp; style</button> to see the ones it offers.</p></div></div>`) +
      `<div class="br-feat-head"><h3>What goes into the video</h3><span class="subtle br-feat-sub">${nChanged ? `${nChanged} changed from ${esc(cc ? shortLabel(cc) : 'the defaults')}` : `${esc(cc ? shortLabel(cc) + '’s' : 'The')} defaults`}</span>
        ${nChanged ? '<button type="button" class="btn ghost xs" data-act="feat-reset">' + icon('undo', 14) + '<span>Reset to the style’s</span></button>' : ''}</div>
      <div class="br-feats">${rows.map(r => `
        <label class="br-feat${r.child ? ' child' : ''}${r.cap.ok === false ? ' missing' : ''}${r.on ? ' on' : ''}">
          <span class="switch"><input type="checkbox" data-feat="${esc(r.f.key)}" ${r.on ? 'checked' : ''} ${r.disabled ? 'disabled' : ''}><span class="sw-track"></span></span>
          <span class="br-feat-text"><b>${esc(r.f.label)}${r.changed ? '<span class="br-changed" title="Changed from the style’s default">changed</span>' : ''}<em class="mono" ${r.note ? `data-tip="${esc(r.note)}"` : ''}>${esc(r.tag)}</em></b>
          <span>${esc(r.f.hint || '')}</span>
          ${r.cap.ok === false ? `<span class="br-miss">${icon('key', 12)}${esc(r.cap.why || 'An API key is missing.')}</span>` : r.forced ? `<span class="br-forced">${esc(r.forced)}</span>` : ''}
          ${r.f.key === 'avatar' ? '<span class="br-forced">Never used in the Frontier Production studio.</span>' : ''}</span>
        </label>`).join('') || '<p class="subtle">This style has no switches — it is made one fixed way.</p>'}</div>
      ${cc && cc.options_note ? `<p class="br-help br-optnote">${esc(cc.options_note)}</p>` : ''}
      <div class="br-feat-head"><h3>Output</h3></div>
      <div class="br-outs">
        ${outRow('subs', 'Burn in subtitles', '— in your channel colour', o.subs)}
        ${outRow('thumb', 'Thumbnails', '', o.thumb, { k: 'thumbn', v: o.thumbn, min: 1, max: 4, label: 'how many' })}
        ${outRow('desc', 'YouTube description', '— description, chapters and tags, ready to paste', o.desc, { k: 'chapters', v: o.chapters, min: 0, max: 20, label: 'chapters' })}
        ${outRow('sources', 'Look for sources', '— real references; a link that does not answer is dropped', o.sources, { k: 'sourcesn', v: o.sourcesn, min: 3, max: 10, label: 'sources' })}
      </div>`;
  }
  function outRow(k, label, small, on, num) {
    return `<div class="br-out${on ? ' on' : ''}">
      <label class="switch"><input type="checkbox" data-k="outputs.${k}" ${on ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">${esc(label)} ${small ? `<small>${esc(small)}</small>` : ''}</span></label>
      ${num ? `<label class="br-out-num"><input type="number" class="input br-num" data-k="outputs.${num.k}" min="${num.min}" max="${num.max}" step="1" value="${num.v}" ${on ? '' : 'disabled'} aria-label="${esc(label)}: ${esc(num.label)}"><span class="subtle">${esc(num.label)}</span></label>` : ''}
    </div>`;
  }

  function intro(id) { const t = TABS.find(x => x.id === id); return `<p class="br-intro">${esc(t.intro)}</p>`; }
  const DRAW = { overview: drawOverview, voice: drawVoice, presenter: drawPresenter, persona: drawPersona, character: drawCharacter, features: drawFeatures };
  // a redraw keeps keyboard focus on the same control (found again by its data-* key)
  const FOCUS_KEYS = ['k', 'feat', 'act', 'count', 'plugs', 'min', 'auto', 'color', 'emoji'];
  function redraw(id = st.tab) {
    const p = pane(id), a = document.activeElement;
    let sel = null;
    if (a && p.contains(a)) {
      const k = FOCUS_KEYS.find(x => a.dataset && a.dataset[x] !== undefined);
      if (k) sel = `[data-${k}="${CSS.escape(a.dataset[k])}"]`;
    }
    DRAW[id]();
    st.rendered.add(id);
    if (sel) { const f = p.querySelector(sel); f && f.focus({ preventScroll: true }); }
  }
  function setTab(id, { focus = false } = {}) {
    if (!DRAW[id]) id = 'overview';
    st.tab = id;
    for (const b of $$('.br-tabs .tab', el)) {
      const on = b.dataset.t === id;
      b.setAttribute('aria-selected', String(on));
      b.tabIndex = on ? 0 : -1;
      if (on && focus) b.focus({ preventScroll: true });
      if (on) {
        const strip = b.parentElement, l = b.offsetLeft, r = l + b.offsetWidth;
        if (l < strip.scrollLeft) strip.scrollLeft = l - 8;
        else if (r > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = r - strip.clientWidth + 8;
      }
    }
    for (const p of $$('.br-pane', el)) p.hidden = p.dataset.p !== id;
    redraw(id);
    emit('tab');
  }
  $('.br-tabs', el).addEventListener('click', e => { const b = e.target.closest('.tab'); if (b) setTab(b.dataset.t); });
  $('.br-tabs', el).addEventListener('keydown', e => {
    const ids = TABS.map(t => t.id), i = ids.indexOf(st.tab);
    let n = -1;
    if (e.key === 'ArrowRight') n = (i + 1) % ids.length;
    else if (e.key === 'ArrowLeft') n = (i - 1 + ids.length) % ids.length;
    else if (e.key === 'Home') n = 0;
    else if (e.key === 'End') n = ids.length - 1;
    if (n >= 0) { e.preventDefault(); setTab(ids[n], { focus: true }); }
  });

  // ── input binding ──
  function markLen(other) {
    $$('.br-lens button.chip', el).forEach(b => b.setAttribute('aria-pressed', String(!other && (b.dataset.min === '' ? M().minutes == null : +b.dataset.min === M().minutes))));
    const o = $('.br-lens .br-other', el); if (o) o.classList.toggle('on', !!other);
  }
  function setPath(path, v) {
    const m = M();
    const parts = path.split('.');
    if (parts.length === 1) m[path] = v;
    else if (parts[0] === 'persona') m.persona[parts[1]] = v;
    else if (parts[0] === 'outputs') m.outputs[parts[1]] = v;
    else if (parts[0] === 'avatar' && m.avatar) m.avatar[parts[1]] = v;
    else if (parts[0] === 'character') { m.character = m.character || { text: '', image: '' }; m.character[parts[1]] = v; }
  }
  el.addEventListener('input', e => {
    const t = e.target, k = t.dataset && t.dataset.k;
    if (!k) return;
    if (k === 'color') { setPath('color', t.value.toUpperCase()); const sw = t.closest('.br-custom'); if (sw) sw.style.setProperty('--c', t.value); $$('.br-swatch[role=radio]', el).forEach(b => b.setAttribute('aria-checked', String(b.dataset.color === t.value.toUpperCase()))); emit('color'); return; }
    if (k === 'minutes') {
      const n = clamp(Math.round(+t.value || 0), 0, 60);
      if (n >= 1) { M().minutes = n; markLen(true); emit('minutes'); }
      return;
    }
    if (k === 'avatar.seconds') {
      const v = clamp(Math.round(+t.value || 8), 1, AV_MAX_S);
      setPath(k, v);
      t.style.setProperty('--p', `${((v - 1) / (AV_MAX_S - 1) * 100).toFixed(1)}%`);
      t.setAttribute('aria-valuetext', `${v} seconds`);
      const o = $('.br-rangeval', el); if (o) o.textContent = `${v} s`;
      const lib = presenterOf(M().style), pace = lib ? lib.pace : null;
      const cost = $('.br-cost', pane('presenter'));
      if (cost) cost.innerHTML = presenterCost(v, M().avatar.count, perSecondOf(lib), pace, brandMinutes()).html;
      const pl = presenterPlan(v, M().avatar.count, pace, brandMinutes());
      const pa = $('[data-paced]', pane('presenter')); if (pa && pl.paced) pa.innerHTML = `about <b class="mono">${pl.appearances}</b> in ${pacedVideo(pl)}`;
      const sm = $('.br-pick .br-pick-text small.mono', pane('presenter')); if (sm) sm.textContent = `${v} s · ${pl.paced ? `about ${pl.appearances} appearances` : M().avatar.count === 1 ? 'intro only' : M().avatar.count + '×'}`;
      emit('avatar');
      return;
    }
    if (t.type === 'checkbox') return;          // handled on change
    if (t.type === 'number') return;            // handled on change (clamped)
    setPath(k, t.value);
    if (k.startsWith('persona.') || ['channel_name', 'niche', 'audience', 'language_note'].includes(k)) updatePreview();
    emit(k);
  });
  el.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset && t.dataset.feat) {
      // only a choice that differs from the style's default is stored (the default applies otherwise)
      const k = t.dataset.feat, { def } = featBase();
      if (t.checked === def.includes(k)) delete M().features[k]; else M().features[k] = t.checked;
      redraw('features');
      emit('features');
      return;
    }
    const k = t.dataset && t.dataset.k;
    if (!k) return;
    if (t.type === 'checkbox') {
      setPath(k, t.checked);
      const row = t.closest('.br-out');
      if (row) { row.classList.toggle('on', t.checked); const n = $('.br-num', row); if (n) n.disabled = !t.checked; }
      emit(k);
      return;
    }
    if (t.type === 'number') {
      const lo = +t.min, hi = +t.max;
      const v = clamp(Math.round(+t.value || lo), lo, hi);
      t.value = v;
      if (k === 'minutes') { M().minutes = v; if (LENS.includes(v)) redraw('voice'); else markLen(true); }
      else setPath(k, v);
      emit(k);
    }
  });
  el.addEventListener('click', e => {
    const t = e.target;
    const sw = t.closest('.br-swatch[data-color]');
    if (sw) { M().color = sw.dataset.color; $$('.br-swatch[role=radio]', el).forEach(b => b.setAttribute('aria-checked', String(b === sw))); const cu = $('.br-custom', el); if (cu) { cu.style.setProperty('--c', sw.dataset.color); $('input', cu).value = sw.dataset.color.toLowerCase(); } emit('color'); return; }
    const emo = t.closest('.br-emo');
    if (emo) { M().emoji = emo.dataset.emoji; const i = el.querySelector('[data-k="emoji"]'); if (i) i.value = emo.dataset.emoji; emit('emoji'); return; }
    const auto = t.closest('[data-auto]');
    if (auto) { M().auto_style = auto.dataset.auto === '' ? null : auto.dataset.auto === '1'; $$('[data-auto]', el).forEach(b => b.setAttribute('aria-pressed', String(b === auto))); emit('auto_style'); return; }
    const min = t.closest('.br-lens .chip[data-min]');
    if (min) { M().minutes = min.dataset.min === '' ? null : +min.dataset.min; redraw('voice'); emit('minutes'); return; }
    const other = t.closest('.br-other');
    if (other && t.tagName !== 'INPUT') { const i = $('input', other); i.focus(); i.select(); M().minutes = clamp(Math.round(+i.value || 15), 1, 60); markLen(true); emit('minutes'); return; }
    const cnt = t.closest('[data-count]');
    if (cnt && M().avatar) { M().avatar.count = +cnt.dataset.count; redraw('presenter'); emit('avatar'); return; }
    const pl = t.closest('[data-plugs]');
    if (pl && M().offer) { M().offer.plugs = +pl.dataset.plugs; $$('[data-plugs]', el).forEach(b => b.setAttribute('aria-pressed', String(b === pl))); emit('offer'); return; }
    const go = t.closest('[data-goto]');
    if (go) { setTab(go.dataset.goto, { focus: true }); return; }
    const act = t.closest('[data-act]');
    if (!act) return;
    ACT[act.dataset.act] && ACT[act.dataset.act](act);
  });

  const ACT = {
    style: () => pickStyle({
      current: M().style, auto: M().auto_style,
      onPick: (p) => {
        const r = typeof p === 'string' ? { style: p } : (p || {});
        if (!r.style) return;
        const m = M(), cc = st.ch.byName[r.style];
        if (m.style !== r.style && m.voice) ui.toast('The voice stays with this brand', { kind: 'info', description: 'It is picked for the new style when you press send.' });
        m.style = r.style;
        if (cc && cc.auto_style) { if (typeof r.auto === 'boolean') m.auto_style = r.auto; }
        else m.auto_style = null;
        redraw('voice'); emit('style');
      },
    }),
    'style-clear': () => { M().style = ''; M().auto_style = null; redraw('voice'); emit('style'); },
    voice: () => {
      if (!M().style) return;
      pickVoice({
        style: M().style, current: M().voice,
        // voices.js calls onPicked(voice, /api/voice payload); a reset (pick: null) means the style's own voice
        onPicked: (v, data) => { M().voice = data && typeof data === 'object' && 'pick' in data && !data.pick ? null : normVoice(v); redraw('voice'); emit('voice'); },
      });
    },
    'voice-clear': () => { M().voice = null; redraw('voice'); emit('voice'); },
    avatar: () => {
      const m = M(), cc = c();
      const style = cc && usesPresenter(cc) ? cc.name : '';
      openAvatarPicker({
        style, studio: cc ? studioOf(cc) : 'avatar', persist: false,
        current: m.avatar ? { id: m.avatar.id, seconds: m.avatar.seconds, count: m.avatar.count } : null,
        onPick: v => { M().avatar = { id: v.id, seconds: clamp(Math.round(+v.seconds || 8), 1, AV_MAX_S), count: clamp(Math.round(+v.count || 1), 1, 6) }; redraw('presenter'); emit('avatar'); },
      });
    },
    'avatar-clear': () => { M().avatar = null; redraw('presenter'); emit('avatar'); },
    product: () => pickProduct({
      current: { slug: M().offer ? M().offer.slug : '', plugs: M().offer ? M().offer.plugs : 1 },
      onPick: p => {
        const slug = !p ? '' : typeof p === 'string' ? p : (p.slug || p.offer || '');
        const plugs = p && typeof p === 'object' && +(p.plugs || p.offer_plugs) ? clamp(+(p.plugs || p.offer_plugs), 1, 2) : (M().offer ? M().offer.plugs : 1);
        M().offer = slug ? { slug: String(slug).toLowerCase().replace(/[^a-z0-9-]/g, '').slice(0, 60), plugs } : null;
        if (M().offer && !M().offer.slug) M().offer = null;
        redraw('presenter'); emit('offer');
      },
    }),
    'product-clear': () => { M().offer = null; redraw('presenter'); emit('offer'); },
    character: () => {
      const m = M(), cc = c();
      openCharacterPicker({
        style: cc ? cc.name : '', persist: false,
        current: m.character && m.character.image ? { image: m.character.image, text: m.character.text, touched: true } : null,
        onPick: v => { M().character = { image: v.image, text: v.text || '' }; redraw('character'); emit('character'); },
      });
    },
    'character-clear': () => { M().character = null; redraw('character'); emit('character'); },
    'feat-reset': () => { M().features = {}; redraw('features'); emit('features'); },
    'copy-extra': () => copyText(brandExtra(toPayload(M()))),
  };

  setTab(tab);
  return {
    el,
    model: () => st.m,
    setModel(m, { tab: t } = {}) { st.m = m; st.rendered.clear(); setTab(t || st.tab); },
    setTab,
    tab: () => st.tab,
    redraw,
    focusFirst() { const f = el.querySelector(`.br-pane[data-p="${st.tab}"] input, .br-pane[data-p="${st.tab}"] textarea, .br-pane[data-p="${st.tab}"] button`); f && f.focus({ preventScroll: false }); },
  };
}

function validate(m) {
  if (!m.name.trim()) return { tab: 'overview', key: 'name', text: 'Give the brand a name.' };
  if (m.minutes != null && (m.minutes < 1 || m.minutes > 60)) return { tab: 'voice', key: 'minutes', text: 'The length is 1–60 minutes.' };
  return null;
}
async function saveBrand(m) {
  const body = toPayload(m);
  const r = m.id
    ? await api(`/api/studio/brands/${encodeURIComponent(m.id)}`, { method: 'PUT', body })
    : await api('/api/studio/brands', { method: 'POST', body });
  const b = normalize(r.brand);
  try { await getBrands(true); } catch { /* the save stands; the list refreshes later */ }
  return b;
}
async function deleteBrand(id) {
  await api(`/api/studio/brands/${encodeURIComponent(id)}`, { method: 'DELETE' });
  try { await getBrands(true); } catch { /* ignore */ }
}

/** apply a brand to the composer: draft.applyBrand when it exists, else the classic keys the composer reads on load */
async function useBrand(b) {
  const ch = channelsCached();
  // the composer's catalogue must be in first: opened straight at #/brands/<id>, Home has not loaded it, and
  // applyBrand would skip the style (and with it the switches and the character) yet still report success.
  // A catalogue that will not load throws here → the classic keys below, which Home reads when it loads.
  const did = await withDraft(async m => {
    if (typeof m.applyBrand !== 'function') return null;
    if (typeof m.ready === 'function') await m.ready();
    const r = m.applyBrand(b);
    return Array.isArray(r) ? r : [];
  });
  const ok = Array.isArray(did);
  if (!ok) {
    const c = ch && ch.byName[b.style];
    if (c) {
      const tab = studioOf(c);
      ls.setRaw('fr.tab', tab); ls.setRaw('fr.ch', c.name); ls.setRaw('fr.ch.' + tab, c.name);
      if (c.auto_style && b.auto_style !== null) ls.setRaw('fr.auto', b.auto_style ? '1' : '0');
      if (b.avatar) { ls.setRaw('fr.avpick.' + c.name, b.avatar.id); ls.setRaw('fr.avcount.' + c.name, String(b.avatar.count)); ls.setRaw('fs.avsec.' + c.name, String(b.avatar.seconds)); }
      if (b.character && b.character.image) ls.setRaw('fr.char.' + c.name, b.character.image);
      if (Object.keys(b.features || {}).length) { const cur = ls.get('fr.feat2.' + c.name, {}) || {}; ls.set('fr.feat2.' + c.name, { ...cur, ...b.features }); }
    }
    if (b.minutes) ls.setRaw('fr.min', String(b.minutes));
    if (b.offer) { ls.setRaw('fr.product', b.offer.slug); ls.setRaw('fr.plugs', String(b.offer.plugs || 1)); }
    const x = brandExtra(b);
    if (x) ls.setRaw('fr.extra', x);
    ls.setRaw('fs.brand', b.id);                 // what draft.js reads as the applied brand on its next load
  }
  afterHome(() => { bus.emit('apply-brand', b); bus.emit('focus-composer'); });
  ui.toast(`Brand: ${b.name}`, { kind: 'ok', description: ok && did.length ? `Set ${did.join(' · ')}.` : b.style ? `${labelOfStyle(ch, b.style)} and the rest of the profile are set.` : 'Its settings are in the composer.' });
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// openBrandEditor — the composer's "Manage brand profiles" (a right sheet)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
/**
 * openBrandEditor({id, onSaved, tab}) → {close}. Without id it starts a new profile. On save: PUT/POST,
 * getBrands(true) (bus 'brands'), then onSaved(brand). Closing with unsaved changes offers to reopen them.
 */
export async function openBrandEditor({ id = '', onSaved, tab = 'overview', model: preset = null } = {}) {
  let ch;
  try { ch = await getChannels(); } catch (e) { ui.toast(e.message || 'Frontier is not answering.', { kind: 'err' }); return { close() {} }; }
  let model, saved;
  if (preset) { model = preset; saved = typeof preset.__saved === 'string' ? preset.__saved : ''; }
  else if (id) {
    try { model = normalize((await api(`/api/studio/brands/${encodeURIComponent(id)}`)).brand); }
    catch (e) { ui.toast(e.message || 'That brand profile is gone.', { kind: 'err' }); return { close() {} }; }
    saved = sig(model);
  } else { model = blank(''); saved = sig(model); }
  const dirty = () => sig(model) !== saved;
  const foot = h(`<div style="display:contents">
    ${model.id ? `<button type="button" class="btn ghost sm left br-del">${icon('trash', 16)}<span>Delete</span></button>` : '<span class="left"></span>'}
    <a class="btn ghost sm" href="#/brands${model.id ? '/' + encodeURIComponent(model.id) : ''}">Open the page</a>
    <button type="button" class="btn" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="save" disabled>${model.id ? 'Save changes' : 'Create profile'}</button></div>`);
  const saveBtn = foot.querySelector('[data-a=save]');
  const editor = brandEditor({ model, ch, compact: true, tab, onChange: () => { saveBtn.disabled = !dirty(); } });
  let closingSaved = false;
  const s = ui.sheet({
    title: model.id ? (model.name || 'Brand profile') : 'New brand profile',
    subtitle: 'Your channel’s defaults. Pick it in the composer and everything is set.',
    body: editor.el, footer: foot, width: 720, className: 'br-sheet',
    initialFocus: () => model.id ? editor.el.querySelector('.br-tabs .tab[aria-selected=true]') : editor.el.querySelector('[data-k="name"]'),
    onClose: () => {
      if (closingSaved || !dirty()) return;
      const pending = clone(model);
      pending.__saved = saved;
      ui.toast(`Changes to ${model.name || 'the new profile'} were not saved`, { kind: 'warn', action: { label: 'Reopen', fn: () => openBrandEditor({ id: pending.id, onSaved, tab: editor.tab(), model: pending }) } });
    },
  });
  saveBtn.disabled = !dirty();
  async function doSave() {
    const v = validate(model);
    if (v) { ui.toast(v.text, { kind: 'warn' }); editor.setTab(v.tab); setTimeout(() => editor.el.querySelector(`[data-k="${v.key}"]`)?.focus(), 30); return; }
    saveBtn.classList.add('loading');
    try {
      const b = await saveBrand(model);
      closingSaved = true;
      s.close();
      ui.toast(`Saved · ${b.name}`, { kind: 'ok' });
      try { onSaved && onSaved(b); } catch (e) { console.error(e); }
    } catch (e) {
      ui.toast(e.message || 'Could not save the brand.', { kind: 'err' });
    } finally { saveBtn.classList.remove('loading'); }
  }
  saveBtn.addEventListener('click', doSave);
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => s.close());
  s.el.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 's') { e.preventDefault(); if (!saveBtn.disabled) doSave(); } });
  const del = foot.querySelector('.br-del');
  if (del) del.addEventListener('click', async () => {
    if (!await ui.confirm({ title: `Delete ${model.name}?`, text: 'The profile is removed from this computer. Videos made with it are not touched.', ok: 'Delete', danger: true })) return;
    try { await deleteBrand(model.id); closingSaved = true; s.close(); ui.toast(`Deleted · ${model.name}`, { kind: 'ok' }); try { onSaved && onSaved(null); } catch { /* ignore */ } }
    catch (e) { ui.toast(e.message || 'Could not delete it.', { kind: 'err' }); }
  });
  return { close: s.close };
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// THE PAGE
// ═══════════════════════════════════════════════════════════════════════════════════════════════
let _pending = null;          // unsaved edits kept when you leave the page: {model, saved}
let _view = null;             // the mounted page (for update())

function summaryRows(m, ch) {
  const c = ch.byName[m.style];
  const x = brandExtra(toPayload(m));
  const nFeat = Object.keys(m.features || {}).length;
  const o = m.outputs;
  const outs = [o.subs && 'subtitles', o.thumb && fmt.plural(o.thumbn, 'thumbnail'), o.desc && `description (${o.chapters} chapters)`, o.sources && `${o.sourcesn} sources`].filter(Boolean);
  return [
    { tab: 'voice', icon: 'styles', label: 'Style', value: c ? shortLabel(c) + (m.auto_style === true ? ' · ✨ AI Style' : m.auto_style === false ? ' · fixed look' : '') : m.style || '', none: 'Composer keeps its own' },
    { tab: 'voice', icon: 'voice', label: 'Voice', value: m.voice ? m.voice.voice_name || m.voice.voice_id : '', none: 'The style’s voice' },
    { tab: 'voice', icon: 'clock', label: 'Length', value: m.minutes ? fmt.mins(m.minutes) : '', none: 'Composer keeps its own' },
    { tab: 'presenter', icon: 'avatar', label: 'Presenter', value: m.avatar ? `${avatarName(m.avatar.id)} · ${m.avatar.seconds} s${m.avatar.count > 1 ? ' · ' + m.avatar.count + '×' : ''}` : '', none: 'None' },
    { tab: 'presenter', icon: 'book', label: 'Product', value: m.offer ? `${m.offer.slug}${m.offer.plugs === 2 ? ' · twice' : ''}` : '', none: 'None' },
    { tab: 'persona', icon: 'edit', label: 'Persona', value: x ? `${fmt.plural(x.split('\n').length, 'line')} → extra instructions` : '', none: 'Empty' },
    { tab: 'character', icon: 'user', label: 'Character', value: m.character && m.character.image ? String(m.character.image).split('/').pop() : '', none: 'None' },
    { tab: 'features', icon: 'layers', label: 'Switches', value: nFeat ? `${fmt.plural(nFeat, 'switch', 'switches')} changed` : '', none: 'The style’s defaults' },
    { tab: 'features', icon: 'film', label: 'Output', value: outs.join(' · '), none: 'Nothing extra' },
  ];
}

function emptyState(onNew) {
  const el = h(`<div class="br-empty"></div>`);
  el.append(ui.empty({ icon: 'brand', title: 'No brand profiles yet', text: EMPTY_TEXT, action: { label: 'New profile', icon: 'plus', primary: true, fn: onNew } }));
  el.append(h(`<div class="br-empty-grid">${[
    ['styles', 'Style & look', 'The style, or ✨ AI Style per title'],
    ['voice', 'Voice & length', 'Who reads it, and for how long'],
    ['avatar', 'Presenter', 'The face that opens the video'],
    ['book', 'Product', 'What the video sells, once or twice'],
    ['edit', 'Script persona', 'Tone, audience, always / never'],
    ['layers', 'What goes in', 'Footage, maps, graphics, outputs'],
  ].map(([ic, t, s]) => `<div class="br-empty-card"><span class="icon-tile">${icon(ic, 18)}</span><div><b>${esc(t)}</b><small>${esc(s)}</small></div></div>`).join('')}</div>`));
  return el;
}

export default {
  id: 'brands',
  title: 'Brand Profiles',
  icon: 'brand',
  async render(root, route) {
    root.innerHTML = `<div class="page br-page">
      <header class="page-head">
        <div class="ph-icon">${icon('brand', 20)}</div>
        <div class="ph-text"><h1>Brand Profiles</h1><p>Your channel’s defaults — style, voice, presenter, product and how the script talks. Pick one in the composer and everything is set.</p></div>
      </header>
      <div class="br-mount"></div>
    </div>`;
    const pageEl = root.firstElementChild, mount = $('.br-mount', pageEl);
    const S = { model: null, saved: '', editor: null, isNew: false };
    const dirty = () => !!S.model && sig(S.model) !== S.saved;
    const offs = [];
    let ch = null, brands = [], bar = null, body = null, curRoute = route, alive = true;
    _view = { update(r) { curRoute = r; } };            // until the data is in

    async function boot() {
      mount.replaceChildren(h(`<div class="br-loading">${ui.skeleton('line', 1).outerHTML}${ui.skeleton('row', 4).outerHTML}</div>`));
      try { [ch, { brands }] = await Promise.all([getChannels(), getBrands(true)]); }
      catch (e) {
        if (!alive) return;
        mount.replaceChildren(h(`<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t load the brand profiles</b><p>${esc(e.message)}</p><p class="fix"><button type="button" class="btn sm">${icon('refresh', 14)}<span>Try again</span></button></p></div></div>`));
        $('.callout button', mount).addEventListener('click', boot);
        return;
      }
      if (!alive) return;
      brands = brands.map(normalize);
      wire();
      show(chooseInitial(curRoute, { initial: true }));
      _view = {
        update(r) {
          curRoute = r;
          const sel = chooseInitial(r);
          const same = sel.isNew ? S.isNew : (S.model && !S.isNew && sel.id === S.model.id) || (sel.none && !S.model);
          if (!same) guard(() => show(sel, { keepPending: false }), () => history.replaceState(null, '', currentPath()));
        },
      };
    }

    function chooseInitial(r, { initial = false } = {}) {
      const want = (r && r.params && r.params[0]) || '';
      if (r && r.query && r.query.new) return { isNew: true };
      if (want && brands.some(b => b.id === want)) return { id: want };
      if (want) ui.toast('No brand profile with that id.', { kind: 'warn' });
      // coming back to the page: a new profile you left unsaved comes back first (show() restores it from _pending)
      else if (initial && _pending && !_pending.model.id) return { isNew: true };
      // the profile you looked at last here, else the one the composer has applied (fs.brand belongs to draft.js)
      for (const last of [ls.raw('fs.brandView', ''), ls.raw('fs.brand', '')]) if (last && brands.some(b => b.id === last)) return { id: last };
      return brands[0] ? { id: brands[0].id } : { none: true };
    }
    const currentPath = () => !S.model ? '#/brands' : S.isNew ? '#/brands?new=1' : `#/brands/${encodeURIComponent(S.model.id)}`;

    function show(sel, { tab, keepPending = true } = {}) {
      if (sel.none) {
        S.model = null; S.saved = ''; S.isNew = false; S.editor = null; bar = body = null;
        mount.replaceChildren(emptyState(() => show({ isNew: true })));
        if (location.hash !== '#/brands') history.replaceState(null, '', '#/brands');
        return;
      }
      if (sel.isNew) {
        S.model = sel.model || blank('');
        S.isNew = true;
        S.saved = sel.saved !== undefined ? sel.saved : sig(S.model);    // an untouched new profile is not "unsaved"
      } else {
        const b = brands.find(x => x.id === sel.id);
        S.model = clone(b); S.isNew = false; S.saved = sig(b);
        ls.setRaw('fs.brandView', b.id);
      }
      if (keepPending && _pending && ((S.isNew && !_pending.model.id) || (!S.isNew && _pending.model.id === S.model.id))) {
        S.model = _pending.model; S.saved = _pending.saved; S.isNew = !S.model.id;
        tab = tab || _pending.tab;
        _pending = null;
        ui.toast('Your unsaved changes are back', { kind: 'info', timeout: 2400 });
      } else if (!keepPending) _pending = null;     // kept edits of another profile wait until you open that one
      if (!bar) build(tab);
      else S.editor.setModel(S.model, { tab: tab || (S.isNew ? 'overview' : S.editor.tab()) });
      drawBar(); renderSummary();
      const path = currentPath();
      if (location.hash !== path) history.replaceState(null, '', path);
      if (S.isNew) setTimeout(() => pageEl.querySelector('[data-k="name"]')?.focus(), 40);
    }

    function build(tab) {
      bar = h(`<div class="br-bar" role="toolbar" aria-label="Brand profile">
        <button type="button" class="pill br-switch" aria-haspopup="listbox" aria-expanded="false"></button>
        <span class="br-state subtle" aria-live="polite"></span>
        <span class="spacer"></span>
        <button type="button" class="btn sm br-new">${icon('plus', 16)}<span>New profile</span></button>
        <button type="button" class="btn ghost sm br-delete">${icon('trash', 16)}<span>Delete</span></button>
        <button type="button" class="btn primary sm br-save" data-tip="Save · ${esc(platform.combo('mod+S'))}">Save changes</button>
      </div>`);
      body = h(`<div class="br-body"><div class="card br-card"></div><aside class="br-aside" aria-label="What this profile sets"></aside></div>`);
      const q = (curRoute && curRoute.query) || {};
      S.editor = brandEditor({ model: S.model, ch, tab: tab || (TABS.some(t => t.id === q.tab) ? q.tab : 'overview'), onChange: () => { drawBar(); drawSummary(); } });
      $('.br-card', body).append(S.editor.el);
      mount.replaceChildren(bar, body);
      $('.br-switch', bar).addEventListener('click', openSwitcher);
      $('.br-new', bar).addEventListener('click', () => guard(() => show({ isNew: true }, { keepPending: false })));
      $('.br-delete', bar).addEventListener('click', onDelete);
      $('.br-save', bar).addEventListener('click', onSave);
      $('.br-aside', body).addEventListener('click', e => {
        const r = e.target.closest('[data-tab]');
        if (r) { S.editor.setTab(r.dataset.tab, { focus: true }); return; }
        if (e.target.closest('.br-use')) onUse();
        if (e.target.closest('.br-discard')) onDiscard();
      });
    }

    function drawBar() {
      if (!bar || !S.model) return;
      const m = S.model, d = dirty();
      $('.br-switch', bar).innerHTML = `${brandDot(m)}<span class="label">${esc(m.name.trim() || (S.isNew ? 'New profile' : 'Untitled'))}</span>${icon('chevrons-up-down', 16).replace('class="i', 'class="chev i')}`;
      $('.br-state', bar).innerHTML = S.isNew ? '<span class="badge warn">New · not saved</span>'
        : d ? '<span class="br-unsaved"><i aria-hidden="true"></i>Unsaved changes</span>'
        : m.updated ? `Saved ${esc(fmt.ago(m.updated))}` : 'Saved';
      const save = $('.br-save', bar);
      save.disabled = !S.isNew && !d;
      save.textContent = S.isNew ? 'Create profile' : 'Save changes';
      $('span', $('.br-delete', bar)).textContent = S.isNew ? 'Discard' : 'Delete';
    }
    function renderSummary() {
      if (!body || !S.model) return;
      const m = S.model, d = dirty();
      $('.br-aside', body).innerHTML = `
        <div class="br-sum-head">${brandDot(m)}<div><b>${esc(m.name.trim() || 'New profile')}</b><small class="subtle">${esc([m.channel_name, m.niche].filter(Boolean).join(' · ') || 'Picking it sets:')}</small></div></div>
        <ul class="br-sum">${summaryRows(m, ch).map(r => `<li><button type="button" class="br-sum-row" data-tab="${r.tab}">${icon(r.icon, 16)}<span class="br-sum-l">${esc(r.label)}</span><span class="br-sum-v${r.value ? '' : ' none'}">${esc(r.value || r.none)}</span></button></li>`).join('')}</ul>
        <div class="br-sum-foot">
          <button type="button" class="btn block br-use" ${m.name.trim() ? '' : 'disabled'}>${icon('video', 16)}<span>${d || S.isNew ? 'Save and use in a video' : 'Use in a video'}</span></button>
          ${d && !S.isNew ? '<button type="button" class="btn ghost sm block br-discard">Discard changes</button>' : ''}
          <p class="br-help">The Brand pill in the composer applies it too. ${kbd('mod+S')} saves.</p>
        </div>`;
    }
    const drawSummary = debounce(renderSummary, 60);

    function guard(fn, onCancel) {
      if (!dirty()) return fn();
      ui.confirm({ title: 'Discard your changes?', text: `${S.model.name.trim() || 'The new profile'} has changes that are not saved.`, ok: 'Discard', danger: true })
        .then(ok => { if (ok) { S.saved = sig(S.model); fn(); } else if (onCancel) onCancel(); });
    }
    async function onSave() {
      if (!S.model || !bar) return null;
      const v = validate(S.model);
      if (v) { ui.toast(v.text, { kind: 'warn' }); S.editor.setTab(v.tab); setTimeout(() => pageEl.querySelector(`[data-k="${v.key}"]`)?.focus(), 30); return null; }
      const btn = $('.br-save', bar);
      if (btn.classList.contains('loading')) return null;
      btn.classList.add('loading');
      try {
        const b = await saveBrand(S.model);
        const i = brands.findIndex(x => x.id === b.id);
        if (i >= 0) brands[i] = b; else brands.push(b);
        brands.sort((a, c) => a.name.toLowerCase().localeCompare(c.name.toLowerCase()) || a.id.localeCompare(c.id));
        if (!alive) return b;
        show({ id: b.id }, { tab: S.editor.tab(), keepPending: false });
        ui.toast(`Saved · ${b.name}`, { kind: 'ok' });
        return b;
      } catch (e) {
        ui.toast(e.message || 'Could not save the brand.', { kind: 'err' });
        return null;
      } finally { if (bar) $('.br-save', bar)?.classList.remove('loading'); }
    }
    async function onDelete() {
      if (S.isNew) { guard(() => show(brands[0] ? { id: brands[0].id } : { none: true }, { keepPending: false })); return; }
      const m = S.model;
      if (!await ui.confirm({ title: `Delete ${m.name}?`, text: 'The profile is removed from this computer. Videos made with it are not touched.', ok: 'Delete', danger: true })) return;
      try {
        S.saved = sig(S.model);
        await deleteBrand(m.id);
        brands = brands.filter(b => b.id !== m.id);
        if (ls.raw('fs.brandView') === m.id) ls.del('fs.brandView');
        if (alive) show(brands[0] ? { id: brands[0].id } : { none: true }, { keepPending: false });
        ui.toast(`Deleted · ${m.name}`, { kind: 'ok' });
      } catch (e) { ui.toast(e.message || 'Could not delete it.', { kind: 'err' }); }
    }
    function onDiscard() {
      if (S.isNew || !dirty()) return;
      const b = brands.find(x => x.id === S.model.id);
      if (!b) return;
      S.model = clone(b); S.saved = sig(b);
      S.editor.setModel(S.model);
      drawBar(); renderSummary();
      ui.toast('Changes discarded', { kind: 'info', timeout: 1600 });
    }
    async function onUse() {
      let b;
      if (dirty() || S.isNew) { b = await onSave(); if (!b) return; }
      else b = brands.find(x => x.id === S.model.id) || S.model;
      useBrand({ id: b.id, ...toPayload(b), updated: b.updated });
    }

    function openSwitcher() {
      const anchor = $('.br-switch', bar);
      const cur = !S.isNew && S.model ? S.model.id : '';
      const list = h(`<div class="br-swlist" role="listbox" aria-label="Brand profiles"></div>`);
      list.innerHTML = brands.map(b => `<button type="button" class="br-swopt" role="option" data-id="${esc(b.id)}" aria-selected="${b.id === cur}">
          ${brandDot(b)}<span class="br-swopt-text"><b>${esc(b.name)}</b><small>${esc(b.style ? labelOfStyle(ch, b.style) : 'No style')}${b.updated ? ' · ' + esc(fmt.ago(b.updated)) : ''}</small></span>
          ${b.id === cur ? `<span class="sty-opt-check">${icon('check', 16)}</span>` : ''}</button>`).join('')
        + `${brands.length ? '<div class="menu-sep" role="separator"></div>' : ''}
          <button type="button" class="br-swopt act" data-act="new">${icon('plus', 16)}<span class="br-swopt-text"><b>New profile</b></span></button>
          ${cur ? `<button type="button" class="br-swopt act" data-act="dup">${icon('copy', 16)}<span class="br-swopt-text"><b>Duplicate this profile</b></span></button>` : ''}`;
      const pop = ui.popover(anchor, list, { align: 'start', width: 320, focus: 'none', className: 'br-swpop' });
      if (pop.toggledOff) return;
      const opts = () => $$('.br-swopt', list);
      setTimeout(() => (list.querySelector('[aria-selected=true]') || opts()[0])?.focus(), 20);
      list.addEventListener('keydown', e => {
        const all = opts(), i = all.indexOf(document.activeElement);
        let n = -1;
        if (e.key === 'ArrowDown') n = (i + 1) % all.length;
        else if (e.key === 'ArrowUp') n = (i - 1 + all.length) % all.length;
        else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = all.length - 1;
        if (n >= 0) { e.preventDefault(); all[n].focus(); }
      });
      list.addEventListener('click', e => {
        const b = e.target.closest('.br-swopt');
        if (!b) return;
        pop.close();
        if (b.dataset.act === 'new') return guard(() => show({ isNew: true }, { keepPending: false }));
        if (b.dataset.act === 'dup') {
          const src = S.model;
          return guard(() => {
            const copy = clone(src); copy.id = ''; copy.name = `${src.name} copy`.slice(0, 120); copy.created = copy.updated = null;
            show({ isNew: true, model: copy, saved: '' }, { keepPending: false });
          });
        }
        if (b.dataset.id === cur) return;
        guard(() => show({ id: b.dataset.id }, { keepPending: false }));
      });
    }

    function wire() {
      // ⌘/Ctrl+S saves (a sheet or modal on top handles its own keys)
      const onKey = e => {
        if (!(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== 's') return;
        if (ui.depth() > 0) return;
        e.preventDefault();
        if (S.model && (dirty() || S.isNew)) onSave();
      };
      const onBeforeUnload = e => { if (dirty()) { e.preventDefault(); e.returnValue = ''; } };
      document.addEventListener('keydown', onKey);
      window.addEventListener('beforeunload', onBeforeUnload);
      offs.push(() => document.removeEventListener('keydown', onKey), () => window.removeEventListener('beforeunload', onBeforeUnload));
      // the composer's sheet (or another tab) changed the list: refresh the switcher, never the open edits
      offs.push(bus.on('brands', d => {
        if (!alive) return;
        brands = (d && Array.isArray(d.brands) ? d.brands : []).map(normalize);
        if (S.model && !S.isNew && !brands.some(b => b.id === S.model.id) && !dirty()) show(brands[0] ? { id: brands[0].id } : { none: true }, { keepPending: false });
        else if (!S.model && brands.length) show({ id: brands[0].id }, { keepPending: false });
        else if (bar && S.model && !S.isNew && !dirty()) {
          const fresh = brands.find(b => b.id === S.model.id);
          if (fresh && sig(fresh) !== S.saved) { S.model = clone(fresh); S.saved = sig(fresh); S.editor.setModel(S.model); drawBar(); renderSummary(); }
        }
      }));
    }

    await boot();
    return () => {
      alive = false;
      offs.forEach(f => { try { f(); } catch { /* ignore */ } });
      _view = null;
      if (dirty()) {
        _pending = { model: clone(S.model), saved: S.saved, tab: S.editor ? S.editor.tab() : 'overview' };
        if (S.isNew) _pending.model.id = '';
        const back = S.isNew ? '/brands?new=1' : `/brands/${encodeURIComponent(S.model.id)}`;
        ui.toast(`Unsaved changes to ${S.model.name.trim() || 'the new profile'}`, { kind: 'warn', description: 'They are kept until you reload the page.', action: { label: 'Go back', fn: () => router.go(back) } });
      }
    };
  },
  /** /brands → /brands/<id> while on the page: switch profile in place (asks before dropping edits) */
  update(route) { if (_view) _view.update(route); },
};
