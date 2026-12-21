// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/models.js (P6) — Models & Keys
// Velvet's "Model" page, made real:
//   · health strip    caps.base + the feature capabilities from GET /api/channels
//   · Studios         the three studios with a sample loop, a one-liner and "from ≈ $X/min" (min over the studio's
//                     channels; the classic updateEstimate formula with each style's default switches)
//   · Under the hood  GET /api/studio/settings groups → selects / text; POST /api/studio/settings {values:{ENV:v}}
//                     → "Saved · restart Frontier to apply" → POST /api/studio/restart (409 = busy, said as is)
//   · API keys        one row per key: set/missing, what it unlocks, get-a-key link, live balance, write-only input,
//                     remove = POST {remove:[ENV]}
// Routes: #/models, #/models?tab=studios|settings|keys, ?key=ENV (open that key), ?field=ENV (open that setting)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, ApiError, bus, router, ui, fmt, icon, hoverPreview, lightbox, sleep, reducedMotion } from '../core.js';
import { getChannels, getBalances, balancesCached, channelsCached, sampleUrl, posterUrl } from '../data.js';

const TABS = [
  { id: 'studios', label: 'Studios', icon: 'layers' },
  { id: 'settings', label: 'Under the hood', icon: 'sliders' },
  { id: 'keys', label: 'API keys', icon: 'key' },
];
// the classic studio tabs and their one-liners (ui.html #mainTabs)
const STUDIOS = [
  { id: 'production', label: 'Frontier Production', icon: 'film', hue: 30,
    line: 'Documentaries and edited videos: real footage, maps, headlines, graphics.' },
  { id: 'avatar', label: 'AI Avatar', icon: 'avatar', hue: 330,
    line: 'A real-looking presenter speaks to camera, on screen between the pictures.' },
  { id: '3d', label: 'Frontier 3D', icon: 'cube', hue: 210,
    line: 'Whole videos in real-time 3D on your graphics card: a 3D documentary, or a 3D video game.' },
];
const GROUP_ICON = { claude: 'wand', tokens: 'zap', voice: 'voice', images: 'image', presenter: 'avatar', stock: 'film', watcher: 'eye', youtube: 'shield', look: 'palette', threed: 'cube', farm: 'cloud' };

// which keys each capability check accepts (features.py capabilities(): any one of them). The presenter is HeyGen when
// it is connected (the HeyGen row below, no key) — these two keys are its fallbacks: Pruna on WaveSpeed, Kling on kie.ai
const NEEDS_ANY = {
  pexels: ['PIXABAY_API_KEY', 'PEXELS_API_KEY'],    // 6.1: Pexels gives out no new keys — Pixabay's free one stocks it
  images: ['ALGROW_API_KEY', 'WAVESPEED_API_KEY', 'KIE_API_KEY'],
  wavespeed: ['WAVESPEED_API_KEY', 'KIE_API_KEY'],
  avatar: ['WAVESPEED_API_KEY', 'KIE_API_KEY'],
  youtube: ['GEMINI_API_KEY', 'OPENLUX_API_KEY', 'ALGROW_API_KEY', 'WAVESPEED_API_KEY', 'KIE_API_KEY'],
};
const BASE_NEEDS = { claude: ['ANTHROPIC_API_KEY', 'KIE_API_KEY'], voice: ['ALGROW_API_KEY', 'WAVESPEED_API_KEY', 'AI33_API_KEY', 'AI84_API_KEY', 'OPENROUTER_API_KEY'] };
const BASE_LABEL = { claude: 'Scripts (Claude)', voice: 'Narration' };
// README.md "Before you start: your API keys" — what its table calls each key
const KEY_TAG = {
  EPIDEMIC_API_KEY: 'Recommended', ELEVENLABS_API_KEY: 'Recommended', ALGROW_API_KEY: 'Recommended', GEMINI_API_KEY: 'Recommended',
  WAVESPEED_API_KEY: 'Presenter fallback', KIE_API_KEY: 'Presenter fallback',
};
const KEY_GROUPS = [
  { id: 'core', label: 'Make the video', keys: ['ALGROW_API_KEY', 'ELEVENLABS_API_KEY', 'OPENROUTER_API_KEY', 'EPIDEMIC_API_KEY', 'GEMINI_API_KEY', 'WAGAMI_API_KEY', 'PIXABAY_API_KEY'] },
  { id: 'presenter', label: 'Presenter fallback & photo effects', keys: ['WAVESPEED_API_KEY', 'KIE_API_KEY'] },
  // NexLev's MCP: the alternative to Algrow for YouTube data (Robin 10-22) — the Connect row, then its API key
  { id: 'ytdata', label: 'YouTube data', keys: ['NEXLEV_API_KEY'] },
  { id: 'more', label: 'More services', keys: ['OPENLUX_API_KEY', 'AI84_API_KEY', 'AI33_API_KEY', 'PEXELS_API_KEY', 'OPENVERSE_CLIENT_ID', 'OPENVERSE_CLIENT_SECRET', 'BRAVE_API_KEY', 'SIRAY_API_KEY', 'ANTHROPIC_API_KEY'] },
  { id: 'farm', label: 'Cloud render', keys: ['RUNPOD_API_KEY', 'FARM_BUCKET_KEY_ID', 'FARM_BUCKET_SECRET'] },
];

const splitLabel = l => { l = String(l || ''); const i = l.indexOf(' — '); return i > 0 ? [l.slice(0, i), l.slice(i + 3)] : [l, '']; };
const inStudio = (c, t) => ((c.tabs && c.tabs.length) ? c.tabs : [c.tab || 'production']).includes(t);
const perMinText = v => (v > 0 && v < 0.0005) ? '≈ <$0.001/min' : `${fmt.usd(v, v < 0.1 ? 3 : 2, { approx: true })}/min`;
const isKeyName = env => /(_API_KEY|_SECRET|_TOKEN|_KEY_ID)$/.test(env);
const smooth = () => (reducedMotion() ? 'auto' : 'smooth');
let _u = 0;
const uidFor = s => `x${++_u}-${String(s || '').replace(/[^a-z0-9]/gi, '').slice(0, 12)}`;

// ── page state (one instance at a time) ──────────────────────────────────────────────────────────
let S = null;
let restarting = false;          // module level: the toast's "Restart now" keeps working after leaving the page
let savedToast = null;

// ── estimate: the classic updateEstimate formula, with a channel's default switches ────────────────
function channelPerMin(c, studio, ch) {
  const P = ch.prices || {}, caps = (ch.caps && ch.caps.features) || {};
  const f = c.features || {};
  let offered = Array.isArray(f.offered) ? f.offered : ch.features.filter(x => !x.explicit).map(x => x.key);
  if (studio === 'production') offered = offered.filter(k => k !== 'avatar');      // offeredOf: no presenter here
  const onList = Array.isArray(f.on) ? f.on : offered;
  const on = k => offered.includes(k) && (caps[k] || { ok: true }).ok !== false && onList.includes(k);
  const picture = P.picture || 0.01, ppm = c.pictures_per_min || 2.5;
  let per = (P.voice && P.voice.per_min) || 0;
  for (const x of ch.features) {
    if (!on(x.key)) continue;
    if (x.key === 'depth' && !on('ai_images') && offered.includes('ai_images')) continue;
    per += x.key === 'ai_images' ? ppm * picture : (((P.features || {})[x.key] || {}).per_min || 0);
  }
  if (!offered.includes('ai_images') && c.pictures_per_min > 3) per += c.pictures_per_min * picture;   // story channels draw anyway
  return per;
}
function studioInfo(ch, st) {
  const list = ch.channels.filter(c => inStudio(c, st.id));
  let best = null, most = null;
  for (const c of list) {
    const v = channelPerMin(c, st.id, ch);
    if (!best || v < best.v) best = { v, c };
    if (!most || v > most.v) most = { v, c };
  }
  const rx = list.map(c => +c.render_x).filter(x => isFinite(x) && x > 0);
  const rep = (st.id === 'production' && list.find(c => c.auto_style && c.sample && c.reference))
    || list.find(c => c.sample && c.reference) || list.find(c => c.sample) || list[0] || null;
  return { list, best, most, rep, rxMin: rx.length ? Math.min(...rx) : null, rxMax: rx.length ? Math.max(...rx) : null };
}

// ── health strip ────────────────────────────────────────────────────────────────────────────────
function healthItems(ch) {
  const base = (ch && ch.caps && ch.caps.base) || {}, feats = (ch && ch.caps && ch.caps.features) || {};
  const needsOf = k => { const f = (ch.features || []).find(x => x.key === k); return f ? NEEDS_ANY[f.needs] || null : null; };
  const out = [];
  if (base.claude) out.push({ k: 'claude', label: 'Claude', ok: base.claude.ok !== false, why: base.claude.why, keys: BASE_NEEDS.claude });
  if (base.voice) out.push({ k: 'voice', label: 'Voice', ok: base.voice.ok !== false, why: base.voice.why, keys: BASE_NEEDS.voice });
  const f = (key, label) => { if (feats[key]) out.push({ k: key, label, ok: feats[key].ok !== false, why: feats[key].why, keys: needsOf(key) }); };
  f('ai_images', 'Pictures'); f('youtube', 'YouTube'); f('stock', 'Stock'); f('avatar', 'Presenter'); f('threed', '3D');
  return out;
}
function renderHealth() {
  const box = $('.mk-health', S.root);
  if (!box) return;
  if (!S.ch) { box.innerHTML = `<div class="mk-health-sk" aria-hidden="true">${'<span class="skeleton"></span>'.repeat(7)}</div><span class="sr-only">Checking what is connected…</span>`; return; }
  const items = healthItems(S.ch);
  const miss = items.filter(i => !i.ok);
  box.innerHTML = `<ul class="mk-health-list" aria-label="What Frontier can do right now">${items.map(i => `
      <li><button type="button" class="mk-hp ${i.ok ? 'ok' : 'miss'}" data-cap="${esc(i.k)}" data-tip="${esc(i.ok ? `${i.label} is ready` : (i.why || `${i.label} is not set up`))}">
        <span class="mk-hp-ic">${icon(i.ok ? 'check' : 'x', 12)}</span><span>${esc(i.label)}</span><span class="sr-only">${i.ok ? ' — ready' : ' — not ready'}</span>
      </button></li>`).join('')}</ul>
    <div class="mk-health-sum ${miss.length ? 'miss' : 'ok'}">${miss.length
      ? `${icon('alert-circle', 16)}<span>${miss.length} not ready</span><button type="button" class="btn xs" data-act="fix">Fix</button>`
      : `${icon('check-circle', 16)}<span>Everything is connected</span>`}</div>`;
}
async function fixCap(item) {
  if (!item) return;
  // the presenter is fixed by connecting HeyGen first — the keys are only its fallbacks
  if (!item.ok && item.k === 'avatar') { gotoKey('heygen', { filter: 'missing' }); return; }
  const keys = item.keys || [];
  const known = new Set(((S.settings && S.settings.keys) || []).map(k => k.env));
  const target = keys.find(k => known.has(k));
  if (!item.ok && target) {
    // a key solves it: show the keys that are not set, the first one that would fix it opened
    const setKeys = new Set(((S.settings && S.settings.keys) || []).filter(k => k.set).map(k => k.env));
    gotoKey(keys.find(k => known.has(k) && !setKeys.has(k)) || target, { filter: 'missing' });
    return;
  }
  if (!item.ok) {
    // nothing to paste (yt-dlp, Playwright, the Claude Code app): say exactly what is missing
    ui.toast(`${item.label} is not ready`, {
      kind: 'warn', description: (item.why || '').replace(/^API missing — /, ''), timeout: 10000,
      action: { label: 'Ask Claude Code', fn: async () => { try { (await import('../shell.js')).openAskClaude({ context: `${item.label} is not ready — ${item.why || ''}` }); } catch { /* shell missing */ } } },
    });
    return;
  }
  setTab('keys');
}

// ── header, tabs ────────────────────────────────────────────────────────────────────────────────
function tabsHtml() {
  return `<div class="tabs mk-tabs" role="tablist" aria-label="Models & Keys">${TABS.map(t => `
    <button type="button" class="tab" role="tab" id="mk-tab-${t.id}" aria-controls="mk-panel-${t.id}" aria-selected="false" tabindex="-1" data-tab="${t.id}">
      ${icon(t.icon, 16)}<span>${esc(t.label)}</span>${t.id === 'keys' ? '<span class="count" hidden></span>' : ''}
    </button>`).join('')}</div>
    ${TABS.map(t => `<section class="mk-panel" role="tabpanel" id="mk-panel-${t.id}" aria-labelledby="mk-tab-${t.id}" hidden></section>`).join('')}`;
}
function setTab(id, { focusTab = false, push = true } = {}) {
  if (!S) return;
  if (!TABS.some(t => t.id === id)) id = 'studios';
  S.tab = id;
  ls.setRaw('fs.modelsTab', id);
  for (const b of $$('.mk-tabs .tab', S.root)) {
    const on = b.dataset.tab === id;
    b.setAttribute('aria-selected', on ? 'true' : 'false');
    b.tabIndex = on ? 0 : -1;
    if (on && focusTab) b.focus();
  }
  for (const p of $$('.mk-panel', S.root)) p.hidden = p.id !== `mk-panel-${id}`;
  if (push) {
    const target = `#/models?tab=${id}`;
    if (location.hash !== target) { try { history.replaceState(null, '', target); } catch { /* sandboxed */ } }
  }
  if (id === 'settings') watchToc();
}
function updateTabCounts() {
  const c = $('.mk-tabs [data-tab=keys] .count', S.root);
  if (!c || !S.settings) return;
  const keys = S.settings.keys || [];
  const set = keys.filter(k => k.set).length;
  c.hidden = false;
  c.textContent = `${set}/${keys.length}`;
  c.setAttribute('aria-label', `${set} of ${keys.length} set`);
}

// ── Studios ─────────────────────────────────────────────────────────────────────────────────────
function renderStudios() {
  const panel = $('#mk-panel-studios', S.root);
  if (!panel) return;
  S.previews.forEach(f => { try { f(); } catch { /* ignore */ } });
  S.previews = [];
  if (!S.ch) {
    panel.innerHTML = `<div class="mk-studios" aria-busy="true">${STUDIOS.map(() => `<div class="card mk-studio"><div class="skeleton sk-media"></div><div class="mk-st-body"><div class="skeleton sk-line title" style="width:55%"></div><div class="skeleton sk-line" style="width:90%"></div><div class="skeleton sk-line" style="width:70%"></div></div></div>`).join('')}</div>`;
    return;
  }
  const cur = ls.raw('fr.tab', 'production') || 'production';
  const P = S.ch.prices || {};
  const av = (P.flat || {}).avatar || {};
  const threedNote = (((P.features || {}).threed) || {}).note || '';
  const infos = {};
  const cards = STUDIOS.map(st => {
    const inf = infos[st.id] = studioInfo(S.ch, st);
    const n = inf.list.length, rep = inf.rep, best = inf.best;
    const poster = rep && rep.reference ? posterUrl(rep.name) : '';
    const [repName] = rep ? splitLabel(rep.label || rep.name) : [''];
    const names = inf.list.slice(0, 4).map(c => splitLabel(c.label || c.name)[0]);
    const bestName = best ? splitLabel(best.c.label || best.c.name)[0] : '';
    const most = inf.most && inf.most.c !== (best && best.c) ? inf.most : null;
    const priceTip = best ? `Cheapest style here: ${bestName} — ${perMinText(best.v)}.${most ? `\nMost: ${splitLabel(most.c.label || most.c.name)[0]} — ${perMinText(most.v)}.` : ''}\nThe voice + each style's default ingredients, priced with the services in your .env. An estimate — your providers' dashboards have the exact bill.` : '';
    const rx = inf.rxMin ? (inf.rxMin === inf.rxMax ? `≈ ${fmt.num(inf.rxMin)}×` : `≈ ${fmt.num(inf.rxMin)}–${fmt.num(inf.rxMax)}×`) : '';
    const avWho = av.provider === 'heygen' ? 'HeyGen' : av.provider ? `${String(av.label || av.provider).split(' ')[0]}${av.fallback ? ' — HeyGen not connected' : ''}` : 'connect HeyGen';
    const extra = st.id === 'avatar' && av.per_second
      ? `<li data-tip="${esc(av.note || '')}">${icon('avatar', 14)}<span>+ presenter <b class="mono">${esc(fmt.usd(av.per_second, 4, { approx: true }))}</b> a second · ${esc(avWho)}</span></li>`
      : st.id === '3d' && threedNote ? `<li data-tip="${esc(threedNote)}">${icon('cpu', 14)}<span>Rendered on your graphics card</span></li>` : '';
    return `<article class="card mk-studio media-card ${cur === st.id ? 'current' : ''}" data-studio="${st.id}" aria-labelledby="mk-st-${st.id}">
      <div class="media16x9 mk-st-media">
        ${poster ? `<img src="${esc(poster)}" alt="" loading="lazy" decoding="async">` : `<div class="media-ph" style="--h:${st.hue}"><b>${esc(st.label)}</b><small>${esc(repName)}</small></div>`}
        ${cur === st.id ? '<div class="media-tr"><span class="badge accent">Your studio</span></div>' : ''}
        ${rep && rep.sample ? `<button type="button" class="media-play" data-act="play" aria-label="Play the ${esc(repName)} sample with sound">${icon('play-fill', 18)}</button><span class="media-badge">${esc(repName)} sample</span>` : ''}
      </div>
      <div class="mk-st-body">
        <div class="mk-st-head"><span class="icon-tile ${cur === st.id ? 'accent' : ''}">${icon(st.icon, 18)}</span><h2 class="mk-st-title" id="mk-st-${st.id}">${esc(st.label)}</h2></div>
        <p class="mk-st-line">${esc(st.line)}</p>
        <ul class="mk-st-facts">
          ${best ? `<li data-tip="${esc(priceTip)}">${icon('dollar', 14)}<span>from <b class="mono">${esc(perMinText(best.v))}</b></span></li>` : ''}
          ${rx ? `<li data-tip="How long a render takes compared with the video's length, on this computer">${icon('timer', 14)}<span>renders in <b class="mono">${esc(rx)}</b> its length</span></li>` : ''}
          ${extra}
        </ul>
        <p class="mk-st-styles"><b class="mono">${n}</b> ${n === 1 ? 'style' : 'styles'}${names.length ? ` · ${esc(names.join(', '))}${n > names.length ? ` +${n - names.length}` : ''}` : ''}</p>
        <div class="mk-st-actions">
          <button type="button" class="btn" data-act="make" ${n ? '' : 'disabled'}>${icon('plus', 16)}<span>Make one</span></button>
          <a class="btn ghost" href="#/styles">${icon('styles', 16)}<span>Browse styles</span></a>
        </div>
      </div>
    </article>`;
  }).join('');
  panel.innerHTML = `<div class="mk-studios">${cards}</div>
    <p class="mk-foot-note">${icon('info', 14)}<span><b>≈</b> is Frontier's own estimate: the voice plus each style's default ingredients, priced with the services in your <code class="code">.env</code>. Your providers' dashboards have the exact bill — <a class="link" href="#/spending">Spending</a> adds up what your videos cost.</span></p>`;
  for (const card of $$('.mk-studio', panel)) {
    const st = STUDIOS.find(s => s.id === card.dataset.studio);
    if (!st) continue;
    const rep = infos[st.id].rep;
    const media = $('.mk-st-media', card);
    const img = $('img', media);
    if (img) img.addEventListener('error', () => { img.replaceWith(h(`<div class="media-ph" style="--h:${st.hue}"><b>${esc(st.label)}</b></div>`)); }, { once: true });
    if (rep && rep.sample) {
      const plain = st.id === 'production' && !!rep.plain_sample;
      const poster = rep.reference ? posterUrl(rep.name) : '';
      S.previews.push(hoverPreview(media, { src: sampleUrl(rep.name, plain), poster }));
      $('[data-act=play]', card).addEventListener('click', e => {
        e.stopPropagation();
        lightbox({ title: `${splitLabel(rep.label || rep.name)[0]} — ${st.label}`, subtitle: rep.tagline || '', src: sampleUrl(rep.name, plain), poster });
      });
    }
    $('[data-act=make]', card).addEventListener('click', () => makeOne(st));
  }
}
async function makeOne(st) {
  let ok = false;
  try {
    const m = await import('../draft.js');
    if (typeof m.setStudio === 'function') { m.setStudio(st.id); ok = true; }
  } catch { /* no composer module yet: the classic key below is what it reads at start */ }
  if (!ok) ls.setRaw('fr.tab', st.id);
  let done = false;
  const off = bus.on('route', r => {
    if (r.name !== 'home' || done) return;
    done = true; off();
    setTimeout(() => bus.emit('focus-composer'), 30);
  });
  setTimeout(() => { if (!done) off(); }, 8000);
  router.go('/');
}

// ── Under the hood (settings) ───────────────────────────────────────────────────────────────────
function optLabel(o) {
  const l = o.label || (o.value === '' ? '(empty)' : o.value);
  if (o.ok !== false || !o.needs) return l;
  return `${l} — needs ${o.needs === 'claude' ? 'Claude Code' : o.needs}`;
}
// token diet: an Opus / 5.5 model for Utility / Outline / Script / CC_MODEL uses much more of a Claude plan. The server
// marks each option ("heavy": opus | 5.5 | fable) and sends the warning per kind (f.tokens.warn, with the plan's
// recommendation); a custom model id is judged by the same rule here
const heavyGuess = v => {
  const s = String(v || '').toLowerCase();
  if (!s || s.includes('haiku')) return '';
  if (s.includes('opus')) return 'opus';
  if (s.includes('fable')) return 'fable';
  return s.includes('5.5') || /(^|[-_])5[-_]5($|[-_])/.test(s) ? '5.5' : '';
};
function tokenWarn(f) {
  if (!f.tokens || !f.tokens.warn) return '';
  const o = (f.options || []).find(x => x.value === f.value);
  const heavy = o && typeof o.heavy === 'string' ? o.heavy : heavyGuess(f.value);
  const text = heavy ? f.tokens.warn[heavy] : '';
  return text ? `<p class="mk-f-msg warn mk-tok-warn">${icon('alert', 14)}<span>${esc(text)}</span></p>` : '';
}
function fieldMsg(f) {
  if (f.kind !== 'select') return '';
  const tw = tokenWarn(f);
  const o = (f.options || []).find(x => x.value === f.value);
  if (!o || o.ok !== false || !o.needs) return tw;
  if (o.needs === 'claude') return `<p class="mk-f-msg warn">${icon('alert', 14)}<span>Needs the Claude Code app, installed and signed in on this computer.</span></p>${tw}`;
  return `<p class="mk-f-msg warn">${icon('alert', 14)}<span>Needs <code class="code">${esc(o.needs)}</code> — <button type="button" class="link" data-goto-key="${esc(o.needs)}">add it under API keys</button>.</span></p>${tw}`;
}
function secretFormHtml(env, set, id, label) {
  const noun = isKeyName(env) ? 'key' : /PROXY/.test(env) ? 'address' : 'value';
  return `<form class="mk-secret-form" data-env="${esc(env)}" novalidate autocomplete="off">
    <div class="mk-secret">
      <input class="input mono" type="password" id="${esc(id)}" name="fs-${esc(env.toLowerCase())}" autocomplete="new-password" spellcheck="false" autocapitalize="off" data-1p-ignore data-lpignore="true" data-form-type="other"
        placeholder="${set ? `Paste a new ${noun} to replace it` : `Paste the ${noun}`}" aria-label="${esc(`New ${noun} for ${env}${label ? ` (${label})` : ''}`)}">
      <button type="button" class="mk-eye" data-act="eye" aria-label="Show what you typed" data-tip="Show what you typed">${icon('eye', 16)}</button>
    </div>
    <button type="submit" class="btn sm" disabled>Save</button>
  </form>`;
}
function fieldHtml(f) {
  if (f.kind === 'info' || f.readonly) {
    return `<div class="mk-field ro">
      <div class="mk-f-text"><span class="mk-f-label">${esc(f.label)}</span>${f.help ? `<p class="mk-f-help">${esc(f.help)}</p>` : ''}</div>
      <div class="mk-f-ctl"><span class="mk-ro-val mono">${esc(f.value ?? '—')}</span></div>
    </div>`;
  }
  const id = `mkf-${f.env || uidFor(f.label)}`;
  const showDef = f.kind !== 'secret' && f.default !== undefined && f.default !== '' && f.value !== f.default;
  const state = f.kind === 'secret'
    ? (f.set ? `<span class="badge ok">${icon('check', 12)}Set</span>` : `<span class="badge">${icon('minus', 12)}Not set</span>`)
    : (f.set ? '' : '<span class="badge outline mk-def-badge">Default</span>');
  const meta = `<div class="mk-f-meta"><code class="mk-env">${esc(f.env)}</code>${state}${showDef ? `<span class="mk-def">default <span class="mono">${esc(f.default)}</span></span>` : ''}</div>`;
  let ctl;
  if (f.kind === 'select') {
    const opts = (f.options || []).map(o => `<option value="${esc(o.value)}" ${o.value === f.value ? 'selected' : ''}>${esc(optLabel(o))}</option>`).join('');
    ctl = `<select class="select mk-sel" id="${esc(id)}" data-env="${esc(f.env)}">${opts}${f.custom ? '<option value="__custom__">Custom…</option>' : ''}</select>`;
  } else if (f.kind === 'secret') {
    ctl = secretFormHtml(f.env, f.set, id, f.label);
  } else {
    ctl = `<form class="mk-text" data-env="${esc(f.env)}" novalidate>
      <input class="input mono" id="${esc(id)}" value="${esc(f.value ?? '')}" spellcheck="false" autocomplete="off" autocapitalize="off" ${f.pattern ? `data-pattern="${esc(f.pattern)}"` : ''} placeholder="${esc(f.default || '')}">
      <button type="submit" class="btn sm" hidden>Save</button>
      <button type="button" class="btn sm ghost" data-act="revert" hidden>Undo</button>
    </form>`;
  }
  const when = f.when && f.when.env ? ` data-when-env="${esc(f.when.env)}" data-when-in="${esc((f.when.in || []).join(','))}"` : '';
  return `<div class="mk-field" data-env="${esc(f.env)}"${when}>
    <div class="mk-f-text">
      ${f.kind === 'secret' ? `<span class="mk-f-label">${esc(f.label)}</span>` : `<label class="mk-f-label" for="${esc(id)}">${esc(f.label)}</label>`}
      ${f.help ? `<p class="mk-f-help">${esc(f.help)}</p>` : ''}
      ${meta}
    </div>
    <div class="mk-f-ctl">${ctl}<span class="mk-f-state" aria-live="polite"></span></div>
    <div class="mk-f-msgs">${fieldMsg(f)}</div>
  </div>`;
}

function renderSettings() {
  const panel = $('#mk-panel-settings', S.root);
  if (!panel) return;
  if (S.settingsErr && !S.settings) { panel.replaceChildren(errorBox(S.settingsErr)); return; }
  if (!S.settings) {
    panel.innerHTML = `<div class="mk-hood"><div class="mk-groups" aria-busy="true">${[5, 4, 3].map(n => `<div class="card mk-group"><div class="mk-group-head"><div class="skeleton mk-sk-tile"></div><div class="sk-col"><div class="skeleton sk-line title" style="width:30%"></div><div class="skeleton sk-line" style="width:60%"></div></div></div><div class="mk-fields">${'<div class="mk-field"><div class="sk-col"><div class="skeleton sk-line" style="width:40%"></div><div class="skeleton sk-line" style="width:72%"></div></div><div class="skeleton mk-sk-ctl"></div></div>'.repeat(n)}</div></div>`).join('')}</div></div>`;
    return;
  }
  const groups = S.settings.groups || [];
  const toc = groups.map(g => `<button type="button" class="mk-toc-item" data-g="${esc(g.key)}" aria-controls="mk-g-${esc(g.key)}">${icon(GROUP_ICON[g.key] || 'settings', 16)}<span>${esc(g.label)}</span></button>`).join('');
  panel.innerHTML = `<div class="mk-hood">
    <nav class="mk-toc" aria-label="Setting groups">${toc}
      <p class="mk-toc-note">${icon('info', 14)}<span>Frontier reads these when it starts — a change applies after a restart.</span></p>
    </nav>
    <div class="mk-groups">
      ${S.settings.exists === false ? `<div class="callout info">${icon('info', 18)}<div class="callout-body"><b>There is no .env yet</b><p>The first setting or key you save creates it in the Frontier folder.</p></div></div>` : ''}
      ${groups.map(g => `<section class="card mk-group" id="mk-g-${esc(g.key)}" aria-labelledby="mk-gh-${esc(g.key)}" data-g="${esc(g.key)}" tabindex="-1">
        <header class="mk-group-head">
          <div class="icon-tile">${icon(GROUP_ICON[g.key] || 'settings', 18)}</div>
          <div class="mk-gh-text"><h3 id="mk-gh-${esc(g.key)}">${esc(g.label)}${g.readonly ? ' <span class="badge outline">per style · read-only</span>' : ''}</h3>${g.help ? `<p>${esc(g.help)}</p>` : ''}</div>
        </header>
        <div class="mk-fields">${(g.fields || []).map(fieldHtml).join('')}</div>
      </section>`).join('')}
    </div>
  </div>`;
  for (const sel of $$('select.mk-sel', panel)) {
    sel.dataset.prev = sel.value;
    sel.addEventListener('change', async () => {
      const row = sel.closest('.mk-field'), f = findField(sel.dataset.env);
      if (sel.value === '__custom__') { openCustom(sel, f); return; }
      sel.disabled = true;
      const ok = await saveField(row, f, sel.value);
      sel.disabled = false;
      if (ok) sel.dataset.prev = sel.value; else sel.value = sel.dataset.prev;
      applyWhen(panel);
    });
  }
  applyWhen(panel);
  for (const form of $$('form.mk-text', panel)) wireTextForm(form);
  for (const form of $$('form.mk-secret-form', panel)) wireSecretForm(form);
  wireProxy(panel);
  wireOwnLlm(panel);
  wireCustomTest(panel, 'voice', 'VOICE_PROVIDER', 'CUSTOM_TTS_', 'CUSTOM_TTS_API_KEY',
    'Speaks one short sentence with your voice API (a few characters of your plan).', false);
  wireCustomTest(panel, 'images', 'IMAGE_PROVIDER', 'CUSTOM_IMAGE_', '',
    'Draws one small test picture with your picture API — a paid call (about one picture).', true);
  wireCustomTest(panel, 'presenter', 'PRESENTER_PROVIDER', 'CUSTOM_AVATAR_', '',
    'Makes one 3-second talking clip with your presenter model — a paid call (a few seconds of video).', true);
  wireCustomTest(panel, 'watcher', 'YT_ANALYST', 'CUSTOM_WATCH_', 'CUSTOM_WATCH_API_KEY',
    'Asks your watcher one short text question (no video) to check the address, the key and the model.', false);
  wireLocalVoice(panel);
  applyWhen(panel);
  if (S.tab === 'settings') watchToc();
}

// ── YouTube proxy: Test + what the route does now (ytproxy.py; the address itself is a write-only field above) ──
function proxyTestHtml() {
  const f = findField('YTDLP_PROXY_FALLBACK'), mode = findField('YTDLP_PROXY_FIRST');
  const p = (S.settings && S.settings.proxy) || {};
  const at = t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const line = !(f && f.set) ? 'No proxy yet — YouTube is asked from this computer’s own address.'
    : (mode && mode.value === '1') ? 'Every YouTube download goes through your proxy.'
    : p.on ? `In use now — YouTube refused this computer at ${at(p.since)}; its own address again at ${at(p.until)}.`
    : 'Saved — Frontier switches to it the moment YouTube refuses this computer.';
  return `<div class="mk-field mk-proxy">
    <div class="mk-f-text"><span class="mk-f-label">Check it</span>
      <p class="mk-f-help">Asks YouTube for one short public video through the proxy — the address pasted above (before you save it) or the saved one.</p>
      <p class="mk-proxy-state${p.on ? ' on' : ''}">${icon(p.on ? 'zap' : 'info', 14)}<span>${esc(line)}</span></p></div>
    <div class="mk-f-ctl"><button type="button" class="btn sm" data-act="proxy-test">${icon('shield', 15)}<span>Test the proxy</span></button>
      ${f && f.set ? '<button type="button" class="btn sm ghost" data-act="proxy-remove">Remove</button>' : ''}</div>
    <div class="mk-f-msgs mk-proxy-out" aria-live="polite"></div>
  </div>`;
}
function wireProxy(panel) {
  const box = $('#mk-g-youtube .mk-fields', panel);
  if (!box) return;
  box.insertAdjacentHTML('beforeend', proxyTestHtml());
  const row = $('.mk-proxy', box), out = $('.mk-proxy-out', row), btn = $('[data-act=proxy-test]', row);
  const msg = (ok, text, ms) => `<p class="mk-f-msg ${ok ? 'ok' : 'err'}">${icon(ok ? 'check' : 'alert-circle', 14)}<span>${esc(text)}${ms ? ` <span class="mono">· ${(ms / 1000).toFixed(1)} s</span>` : ''}</span></p>`;
  btn.addEventListener('click', async () => {
    const typed = ($('.mk-field[data-env="YTDLP_PROXY_FALLBACK"] input', box)?.value || '').trim();
    btn.classList.add('loading'); btn.disabled = true;
    out.innerHTML = `<p class="mk-f-msg"><span class="spinner" aria-hidden="true"></span><span>${typed ? 'Testing the address you pasted' : 'Testing your saved proxy'} — up to a minute…</span></p>`;
    try {
      const d = await api('/api/studio/proxy/test', { body: { url: typed } });
      out.innerHTML = (d.steps || []).map(s => msg(s.ok, s.note, s.ok ? s.ms : 0)).join('') || msg(d.ok, d.note || '');
    } catch (e) {
      out.innerHTML = msg(false, e.message || 'The test failed');
    } finally { btn.classList.remove('loading'); btn.disabled = false; }
  });
  $('[data-act=proxy-remove]', row)?.addEventListener('click', async () => {
    const yes = await ui.confirm({
      title: 'Remove your YouTube proxy?',
      text: 'It is taken out of .env. After Frontier restarts, YouTube is asked from this computer’s own address only.',
      ok: 'Remove', danger: true,
    });
    if (!yes) return;
    try {
      const d = await api('/api/studio/settings', { body: { values: {}, remove: ['YTDLP_PROXY_FALLBACK'] } });
      afterSave(d, 'YouTube proxy removed from .env');
      await loadSettings({ keepScroll: true });
    } catch (e) { ui.toast(e.message || 'Could not remove it', { kind: 'err' }); }
  });
}

// ── Your own provider (llm_custom.py, 10-18): one short call with the values on the page ─────────────────────────────
function wireOwnLlm(panel) {
  const box = $('#mk-g-own_llm .mk-fields', panel);
  if (!box) return;
  const key = findKey('CUSTOM_LLM_API_KEY');
  box.insertAdjacentHTML('beforeend', `<div class="mk-field mk-ownllm">
    <div class="mk-f-text"><span class="mk-f-label">Check it</span>
      <p class="mk-f-help">Asks the model for one word with the address and model on this page (typed or saved) and the
      key saved under API keys${key && key.set ? '' : ' — add it there first'}. Nothing else is sent.</p></div>
    <div class="mk-f-ctl"><button type="button" class="btn sm" data-act="ownllm-test">${icon('zap', 15)}<span>Test</span></button></div>
    <div class="mk-f-msgs mk-ownllm-out" aria-live="polite"></div>
  </div>`);
  const row = $('.mk-ownllm', box), out = $('.mk-ownllm-out', row), btn = $('[data-act=ownllm-test]', row);
  const val = env => {
    const el = $(`.mk-field[data-env="${env}"] input, .mk-field[data-env="${env}"] select`, box);
    const v = el ? String(el.value || '').trim() : '';
    return v === '__custom__' ? '' : v;
  };
  btn.addEventListener('click', async () => {
    btn.classList.add('loading'); btn.disabled = true;
    out.innerHTML = `<p class="mk-f-msg"><span class="spinner" aria-hidden="true"></span><span>Asking your provider…</span></p>`;
    const body = {};
    for (const env of ['CUSTOM_LLM_FORMAT', 'CUSTOM_LLM_URL', 'CUSTOM_LLM_MODEL', 'CUSTOM_LLM_FAST_MODEL', 'CUSTOM_LLM_VISION']) {
      const v = val(env);
      if (v) body[env] = v;
    }
    try {
      const d = await api('/api/studio/llm/test', { body });
      const ok = !!d.ok;
      const text = ok ? `It answers — ${d.model} replied “${d.reply}”. Now pick “Your own provider” for the Script writer and/or Everything else.`
        : (d.error || 'It did not answer.');
      out.innerHTML = `<p class="mk-f-msg ${ok ? 'ok' : 'err'}">${icon(ok ? 'check' : 'alert-circle', 14)}<span>${esc(text)}${d.ms ? ` <span class="mono">· ${(d.ms / 1000).toFixed(1)} s</span>` : ''}</span></p>`;
    } catch (e) {
      out.innerHTML = `<p class="mk-f-msg err">${icon('alert-circle', 14)}<span>${esc(e.message || 'The test failed')}</span></p>`;
    } finally { btn.classList.remove('loading'); btn.disabled = false; }
  });
}

// ── Your own voice / pictures / presenter (custom_api.py, 10-18): one real call with the values on the page ─────────
function wireCustomTest(panel, group, ctlEnv, prefix, keyEnv, help, paid) {
  const box = $(`#mk-g-${group} .mk-fields`, panel);
  if (!box) return;
  const kind = { voice: 'voice', images: 'image', presenter: 'avatar', watcher: 'watch' }[group];
  const key = keyEnv ? findKey(keyEnv) : null;
  box.insertAdjacentHTML('beforeend', `<div class="mk-field mk-ctest" data-when-env="${esc(ctlEnv)}" data-when-in="custom">
    <div class="mk-f-text"><span class="mk-f-label">Check it</span>
      <p class="mk-f-help">${esc(help)}${key && !key.set ? ' Add its key under API keys first.' : ''}</p></div>
    <div class="mk-f-ctl"><button type="button" class="btn sm" data-act="ctest">${icon('zap', 15)}<span>Test</span></button></div>
    <div class="mk-f-msgs mk-ctest-out" aria-live="polite"></div>
  </div>`);
  const row = $('.mk-ctest', box), out = $('.mk-ctest-out', row), btn = $('[data-act=ctest]', row);
  btn.addEventListener('click', async () => {
    if (paid && !(await ui.confirm({ title: 'Make a paid test call?', text: help, ok: 'Test it' }))) return;
    btn.classList.add('loading'); btn.disabled = true;
    out.innerHTML = `<p class="mk-f-msg"><span class="spinner" aria-hidden="true"></span><span>Asking your provider — up to ${kind === 'avatar' ? 'a few minutes' : 'a minute'}…</span></p>`;
    const body = { kind };
    for (const el of $$(`.mk-field[data-env^="${prefix}"] input, .mk-field[data-env^="${prefix}"] select`, box)) {
      const env = el.closest('.mk-field').dataset.env, v = String(el.value || '').trim();
      if (v && v !== '__custom__') body[env] = v;
    }
    try {
      const d = await api('/api/studio/custom/test', { body });
      const ok = !!d.ok;
      const what = kind === 'voice' ? `It speaks${d.timings ? ' — with word timings' : ' — Frontier will time the words itself'}`
        : kind === 'image' ? 'It drew a picture' : kind === 'watch' ? `It answers (“${d.reply || ''}”)` : 'It made a talking clip';
      const text = ok ? `${what} (${Math.round((d.bytes || 0) / 1024)} KB). Your own provider is ready.` : (d.error || 'It did not answer.');
      out.innerHTML = `<p class="mk-f-msg ${ok ? 'ok' : 'err'}">${icon(ok ? 'check' : 'alert-circle', 14)}<span>${esc(text)}${d.ms ? ` <span class="mono">· ${(d.ms / 1000).toFixed(1)} s</span>` : ''}</span></p>`;
    } catch (e) {
      out.innerHTML = `<p class="mk-f-msg err">${icon('alert-circle', 14)}<span>${esc(e.message || 'The test failed')}</span></p>`;
    } finally { btn.classList.remove('loading'); btn.disabled = false; }
  });
}

// ── the free local voice (local_voice.py, 10-24): Install & test — installs once (~500 MB), then speaks a sentence ──
function wireLocalVoice(panel) {
  const box = $('#mk-g-voice .mk-fields', panel);
  if (!box) return;
  box.insertAdjacentHTML('beforeend', `<div class="mk-field mk-ltest" data-when-env="VOICE_PROVIDER" data-when-in="local">
    <div class="mk-f-text"><span class="mk-f-label">Install &amp; test</span>
      <p class="mk-f-help">Installs the local voice on this computer once (about 500 MB, 1–3 minutes), then reads one sentence. Free — nothing is sent anywhere.</p></div>
    <div class="mk-f-ctl"><button type="button" class="btn sm" data-act="ltest">${icon('zap', 15)}<span>Install &amp; test</span></button></div>
    <div class="mk-f-msgs mk-ltest-out" aria-live="polite"></div>
  </div>`);
  const row = $('.mk-ltest', box), out = $('.mk-ltest-out', row), btn = $('[data-act=ltest]', row);
  const say = (cls, text, spin) => {
    out.innerHTML = `<p class="mk-f-msg ${cls}">${spin ? '<span class="spinner" aria-hidden="true"></span>' : icon(cls === 'ok' ? 'check' : 'alert-circle', 14)}<span>${esc(text)}</span></p>`;
  };
  btn.addEventListener('click', async () => {
    btn.classList.add('loading'); btn.disabled = true;
    try {
      let st = await api('/api/studio/local-voice', { body: { action: 'install' } });
      for (let i = 0; !st.installed && st.state === 'installing' && i < 900; i++) {   // at most 30 minutes
        say('', st.text || 'Installing the local voice…', true);
        await new Promise(r => setTimeout(r, 2000));
        st = await api('/api/studio/local-voice');
      }
      if (!st.installed) { say('err', st.text || 'The install did not finish.'); return; }
      say('', 'Installed — reading one sentence…', true);
      const sel = $('select.mk-sel[data-env="LOCAL_VOICE"]', panel);
      const d = await api('/api/studio/local-voice', { body: { action: 'test', voice: sel ? sel.value : '' } });
      if (d.ok) say('ok', `It speaks (${Math.round((d.bytes || 0) / 1024)} KB in ${(d.ms / 1000).toFixed(1)} s). The local voice is ready.`);
      else say('err', d.error || 'It did not speak.');
    } catch (e) {
      say('err', e.message || 'The install failed');
    } finally { btn.classList.remove('loading'); btn.disabled = false; }
  });
}

/** fields (and test rows) that belong to one choice of another setting — "Your own …" — show only while it is picked */
function applyWhen(panel) {
  for (const row of $$('[data-when-env]', panel)) {
    const env = row.dataset.whenEnv, allowed = (row.dataset.whenIn || '').split(',').filter(Boolean);
    const sel = $(`select.mk-sel[data-env="${CSS.escape(env)}"]`, panel);
    const v = sel ? sel.value : ((findField(env) || {}).value || '');
    row.hidden = !allowed.includes(v);
  }
}

function findField(env) {
  for (const g of (S && S.settings && S.settings.groups) || []) for (const f of g.fields || []) if (f.env === env) return f;
  return null;
}
function findKey(env) {
  return ((S && S.settings && S.settings.keys) || []).find(k => k.env === env) || null;
}
function setFieldState(row, kind, text = '') {
  const st = row && $('.mk-f-state', row);
  if (!st) return;
  clearTimeout(st._t);
  delete st.dataset.tip;
  if (kind === 'busy') st.innerHTML = '<span class="spinner" aria-hidden="true"></span><span class="sr-only">Saving…</span>';
  else if (kind === 'ok') {
    st.innerHTML = `<span class="mk-saved">${icon('check', 16)}</span><span class="sr-only">${esc(text || 'Saved')}</span>`;
    st.dataset.tip = text || 'Saved';
    st._t = setTimeout(() => { st.innerHTML = ''; delete st.dataset.tip; }, 2600);
  } else st.innerHTML = '';
}
function setFieldError(row, msg) {
  if (!row) return;
  let box = $('.mk-f-msgs', row);
  if (!box) { box = h('<div class="mk-f-msgs"></div>'); row.append(box); }
  $$('.mk-f-msg.err', box).forEach(x => x.remove());
  row.classList.toggle('has-err', !!msg);
  if (msg) box.insertAdjacentHTML('afterbegin', `<p class="mk-f-msg err" role="alert">${icon('alert-circle', 14)}<span>${esc(msg)}</span></p>`);
}

function wireTextForm(form, { onCancel, onSaved } = {}) {
  const env = form.dataset.env, inp = $('input', form), save = $('[type=submit]', form), undo = $('[data-act=revert]', form);
  const row = form.closest('.mk-field');
  let orig = inp.value.trim();
  const sync = () => { const dirty = inp.value.trim() !== orig; save.hidden = !dirty && !onCancel; undo.hidden = !dirty && !onCancel; };
  const cancel = () => { inp.value = orig; sync(); setFieldError(row, ''); if (onCancel) onCancel(); else inp.focus(); };
  inp.addEventListener('input', () => { setFieldError(row, ''); sync(); });
  inp.addEventListener('keydown', e => {
    if (e.key === 'Escape' && (inp.value.trim() !== orig || onCancel)) { e.preventDefault(); e.stopPropagation(); cancel(); }
  });
  undo.addEventListener('click', cancel);
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const v = inp.value.trim();
    if (onCancel && !v) { setFieldError(row, 'Type a value first.'); inp.focus(); return; }
    if (v === orig && !onCancel) return;
    const pat = inp.dataset.pattern;
    if (v && pat) {
      let ok = true;
      try { ok = new RegExp(`^(?:${pat})$`).test(v); } catch { ok = true; }
      if (!ok) { setFieldError(row, 'That does not look right — check it and try again.'); inp.focus(); return; }
    }
    save.classList.add('loading');
    const res = await saveField(row, findField(env), v);
    save.classList.remove('loading');
    if (res) { orig = v; sync(); if (onSaved && form.isConnected) onSaved(v); }
  });
  sync();
}
function openCustom(sel, f) {
  const row = sel.closest('.mk-field');
  sel.value = sel.dataset.prev;
  sel.hidden = true;
  const form = h(`<form class="mk-text custom" data-env="${esc(f.env)}" novalidate>
    <input class="input mono" value="" spellcheck="false" autocomplete="off" autocapitalize="off" placeholder="a model id, e.g. ${esc(f.default || 'model-name')}" aria-label="Your own value for ${esc(f.env)}">
    <button type="submit" class="btn sm">Save</button>
    <button type="button" class="btn sm ghost" data-act="revert">Cancel</button>
  </form>`);
  $('.mk-f-ctl', row).prepend(form);
  const close = () => { form.remove(); sel.hidden = false; setFieldError(row, ''); sel.focus(); };
  wireTextForm(form, {
    onCancel: close,
    // a value that is already one of the choices: no re-render happens, so pick it in the select and close
    onSaved: v => { if ([...sel.options].some(o => o.value === v)) { sel.value = v; sel.dataset.prev = v; } close(); },
  });
  $('input', form).focus();
}

async function saveField(row, f, value) {
  if (!f) return false;
  setFieldError(row, '');
  setFieldState(row, 'busy');
  try {
    const d = await api('/api/studio/settings', { body: { values: { [f.env]: value } } });
    const changed = (d.changed || []).length > 0;
    f.value = f.kind === 'secret' ? null : value;
    f.set = true;
    setFieldState(row, 'ok', changed ? 'Saved' : 'No change');
    const opt = (f.options || []).find(o => o.value === value);
    afterSave(d, f.kind === 'secret' ? `${f.label}: saved` : `${f.label}: ${opt ? opt.label : (value || '(empty)')}`);
    if (f.kind === 'select') {
      const msgs = $('.mk-f-msgs', row);
      if (msgs) msgs.innerHTML = fieldMsg(f);
      $('.mk-def-badge', row)?.remove();
      if (f.custom && !(f.options || []).some(o => o.value === value)) await loadSettings({ keepScroll: true, focusEnv: f.env });
    } else $('.mk-def-badge', row)?.remove();
    return true;
  } catch (e) {
    setFieldState(row, '');
    setFieldError(row, e.message || 'Could not save it');
    return false;
  }
}

function afterSave(d, what) {
  if (S) { S.restartPending = !!(d && d.restart_pending); renderRestart(); }
  if (!(d && Array.isArray(d.changed) && d.changed.length)) return;
  if (savedToast) { try { savedToast.close(); } catch { /* ignore */ } }
  savedToast = ui.toast('Saved · restart Frontier to apply', {
    kind: 'ok', description: what, timeout: 9000,
    action: { label: 'Restart now', fn: () => restartFlow() },
  });
  // capabilities and prices read .env fresh: the sidebar dot, the health strip and the estimates follow at once
  getChannels(true).catch(() => {});
}

// the table of contents follows the scroll
function watchToc() {
  if (S.io) { S.io.disconnect(); S.io = null; }
  const secs = $$('#mk-panel-settings .mk-group[data-g]', S.root);
  if (!secs.length || typeof IntersectionObserver === 'undefined') return;
  const vis = new Map();
  S.io = new IntersectionObserver(entries => {
    for (const en of entries) vis.set(en.target.dataset.g, en.isIntersecting ? en.intersectionRatio : 0);
    let best = null, br = 0;
    for (const s of secs) { const r = vis.get(s.dataset.g) || 0; if (r > br) { br = r; best = s.dataset.g; } }
    if (!best) return;
    for (const a of $$('.mk-toc-item', S.root)) {
      if (a.dataset.g === best) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
    }
  }, { root: document.getElementById('main') || null, threshold: [0, 0.1, 0.25, 0.5, 0.75, 1], rootMargin: '-8% 0px -50% 0px' });
  secs.forEach(s => S.io.observe(s));
}

// ── API keys ───────────────────────────────────────────────────────────────────────────────────
function balFor(key) {
  const rows = (S && S.bal && S.bal.rows) || [];
  return key ? rows.find(r => r.key === key) || null : null;
}
function balHtml(row, loading) {
  if (!row) return loading ? '<span class="skeleton mk-bal-sk" aria-hidden="true"></span>' : '';
  if (row.state === 'nokey') return '';
  const low = row.state === 'low' || row.state === 'empty';
  const cls = low ? 'low' : row.state === 'error' ? 'error' : row.state === 'info' ? 'info' : 'ok';
  const what = row.measure === 'used' ? 'used' : row.measure === 'stored' ? 'stored' : row.measure === 'left' ? 'left' : '';
  let val = row.text || '';
  if (row.measure === 'used' && typeof row.amount === 'number') val = fmt.usd(row.amount);
  const tip = [row.sub, row.why].filter(Boolean).join('\n');
  return `<a class="mk-bal ${cls}" href="#/spending" ${tip ? `data-tip="${esc(tip)}"` : ''}>
    <span class="mk-bal-val mono">${low ? icon('alert', 12) : row.state === 'error' ? icon('alert-circle', 12) : ''}<span>${esc(val || '—')}</span></span>
    <span class="mk-bal-what">${row.state === 'error' ? 'couldn’t check' : what ? `${esc(what)}${row.state === 'empty' ? ' · empty' : low ? ' · low' : ''}` : 'no balance'}</span>
  </a>`;
}
function powersOf(env) {
  if (!S.ch) return [];
  const out = [];
  for (const [b, keys] of Object.entries(BASE_NEEDS)) {
    if (!keys.includes(env)) continue;
    const c = (S.ch.caps.base || {})[b];
    out.push({ label: BASE_LABEL[b], ok: !c || c.ok !== false, why: c && c.why });
  }
  for (const f of S.ch.features || []) {
    const keys = NEEDS_ANY[f.needs];
    if (!keys || !keys.includes(env)) continue;
    const c = (S.ch.caps.features || {})[f.key];
    out.push({ label: f.label, ok: !c || c.ok !== false, why: c && c.why });
  }
  return out;
}
function keyRowHtml(k) {
  const tag = KEY_TAG[k.env];
  const powers = powersOf(k.env);
  return `<div class="mk-key ${k.set ? 'is-set' : 'is-missing'}" data-env="${esc(k.env)}">
    <div class="mk-key-ic" aria-hidden="true">${icon(k.set ? 'check' : 'key', 16)}</div>
    <div class="mk-key-main">
      <div class="mk-key-title">
        <h4>${esc(k.label)}</h4>
        ${k.set ? `<span class="badge ok">${icon('check', 12)}Set</span>` : `<span class="badge">${icon('minus', 12)}Not set</span>`}
        ${tag ? `<span class="badge ${tag === 'Recommended' ? 'accent' : 'outline'}">${esc(tag)}</span>` : ''}
      </div>
      <p class="mk-key-unlocks">${esc(k.unlocks || '')}</p>
      <div class="mk-key-meta">
        <code class="mk-env">${esc(k.env)}</code>
        ${k.get_url ? `<a class="mk-get" href="${esc(k.get_url)}" target="_blank" rel="noopener">${k.set ? 'Your account' : 'Get a key'}${icon('arrow-up-right', 12)}</a>` : ''}
        ${k.set && k.in_env_file === false ? '<span class="mk-note" data-tip="Set in the environment Frontier was started from, not in .env — a key pasted here goes into .env and wins.">from the environment</span>' : ''}
      </div>
      ${powers.length ? `<ul class="mk-powers" aria-label="What it can power">${powers.map(p => `<li class="${p.ok ? '' : 'off'}" ${!p.ok && p.why ? `data-tip="${esc(p.why)}"` : ''}>${p.ok ? '' : icon('alert', 11)}<span>${esc(p.label)}</span>${p.ok ? '' : '<span class="sr-only"> (off right now)</span>'}</li>`).join('')}</ul>` : ''}
    </div>
    <div class="mk-key-bal" data-bal="${esc(k.balance || '')}">${k.set && k.balance ? balHtml(balFor(k.balance), !S.bal) : ''}</div>
    <div class="mk-key-ctl">
      ${secretFormHtml(k.env, k.set, `mkk-${k.env}`, k.label)}
      ${k.set && k.in_env_file !== false ? `<button type="button" class="btn icon ghost sm" data-act="key-more" aria-label="More for ${esc(k.label)}">${icon('more', 16)}</button>` : '<span class="mk-more-ph" aria-hidden="true"></span>'}
    </div>
  </div>`;
}
function claudeRowHtml() {
  const c = S.ch && S.ch.caps && S.ch.caps.base && S.ch.caps.base.claude;
  const known = !!c, ok = known && c.ok !== false;
  const badge = !known ? '<span class="badge">Checking…</span>'
    : ok ? `<span class="badge ok">${icon('check', 12)}Ready</span>` : `<span class="badge err">${icon('x', 12)}Not found</span>`;
  return `<div class="mk-key mk-key-cc ${ok || !known ? 'is-set' : 'is-missing'}" data-env="claude">
    <div class="mk-key-ic" aria-hidden="true">${icon('terminal', 16)}</div>
    <div class="mk-key-main">
      <div class="mk-key-title"><h4>Claude Code</h4>${badge}<span class="badge accent">Required</span></div>
      <p class="mk-key-unlocks">Writes the scripts, directs every edit, the 3D shots and the checks — with the Claude Code you already have. No key.</p>
      <div class="mk-key-meta"><code class="mk-env">CLAUDE_PROVIDER=claudecode</code><a class="mk-get" href="https://claude.com/claude-code" target="_blank" rel="noopener">claude.com/claude-code${icon('arrow-up-right', 12)}</a></div>
      ${known && !ok && c.why ? `<p class="mk-f-msg err">${icon('alert-circle', 14)}<span>${esc(c.why)}</span></p>` : ''}
      ${known && c.note ? `<p class="mk-f-msg ${c.note_level === 'err' ? 'err' : c.note_level === 'warn' ? 'warn' : 'ok'}">${icon(c.note_level === 'ok' ? 'check-circle' : 'alert-circle', 14)}<span>${esc(c.note)}</span></p>` : ''}
    </div>
    <div class="mk-key-bal" data-bal="claude">${balHtml(balFor('claude'), !S.bal)}</div>
    <div class="mk-key-ctl mk-cc-note"><span>${known && c.note ? 'On this server: sudo frontier claude-token puts a new token in.' : 'Signed in through the Claude Code app. Signed out often? Paste a 1-year token under “Claude Code token”.'}</span></div>
  </div>`;
}

// ── HeyGen: the presenter through HeyGen's MCP server, on the user's own HeyGen plan (heygen.py) ───
let HG = null;                                     // GET /api/studio/heygen
async function loadHeygen() {
  try { HG = await api('/api/studio/heygen'); } catch (e) { HG = { connected: false, error: e.message || String(e) }; }
  if (S) rerenderKeys();
}
function heygenRowHtml() {
  const on = !!(HG && HG.connected);
  const badge = !HG ? '<span class="badge">Checking…</span>'
    : on ? `<span class="badge ok">${icon('check', 12)}Connected</span>` : '<span class="badge">Not connected</span>';
  const users = ((HG && HG.styles) || []).map(x => esc(String(x.label || x.name).split(' — ')[0])).join(', ');
  const rate = HG && HG.rate ? `${HG.engine_label || 'HeyGen'}: ${HG.rate.toFixed(2)} credits a second ≈ $${(HG.rate * (HG.usd_per_credit || 0.048)).toFixed(3)}/s — ${HG.measured === false ? (HG.rate_note || 'estimate') : 'measured here'}` : '';
  const acct = on ? [HG.email, HG.plan && `${HG.plan} plan`, Number.isFinite(HG.credits) ? `${fmt.num(Math.round(HG.credits))} credits left` : '']
    .filter(Boolean).join(' · ') : '';
  return `<div class="mk-key ${on ? 'is-set' : 'is-missing'}" data-env="heygen">
    <div class="mk-key-ic" aria-hidden="true">${icon('avatar', 16)}</div>
    <div class="mk-key-main">
      <div class="mk-key-title"><h4>HeyGen</h4>${badge}</div>
      <p class="mk-key-unlocks">The default presenter for every style: ${esc((HG && HG.engine_label) || 'HeyGen Avatar III')} draws it from the same photograph and voice (the engine: Presenter → HeyGen engine), on your own HeyGen plan, through HeyGen’s MCP server. No API key — you let Frontier in once on heygen.com. Without HeyGen the presenter falls back to Pruna (WaveSpeed), then Kling (kie.ai).${users ? ` Styles with a presenter: <b>${users}</b>.` : ''}</p>
      <div class="mk-key-meta"><code class="mk-env">mcp.heygen.com/mcp/v1</code>${rate ? `<span class="mono mk-cc-note">${esc(rate)}</span>` : ''}</div>
      ${acct ? `<p class="mk-f-msg">${icon('check-circle', 14)}<span>${esc(acct)}</span></p>` : ''}
      ${HG && HG.error ? `<p class="mk-f-msg err">${icon('alert-circle', 14)}<span>${esc(HG.error)}</span></p>` : ''}
    </div>
    <div class="mk-key-bal" data-bal="heygen">${on ? balHtml(balFor('heygen'), !S.bal) : ''}</div>
    <div class="mk-key-ctl">${on
      ? `<button type="button" class="btn sm ghost" data-act="hg-off">${icon('x', 14)}<span>Disconnect</span></button>`
      : `<button type="button" class="btn sm primary" data-act="hg-on">${icon('link', 14)}<span>Connect HeyGen</span></button>`}</div>
  </div>`;
}
async function connectHeygen(btn) {
  btn.disabled = true;
  // the window opens inside the click so no popup blocker stops it; heygen.com is loaded into it a moment later
  const w = window.open('about:blank', 'frontier-heygen', 'width=540,height=780');
  let url;
  try {
    url = (await api('/api/studio/heygen/connect', { method: 'POST', body: {} })).url;
  } catch (e) {
    if (w) w.close();
    ui.toast(e.message || 'HeyGen could not be reached', { kind: 'err' });
    btn.disabled = false;
    return;
  }
  if (w && !w.closed) w.location.href = url; else { location.href = url; return; }
  ui.toast('Approve Frontier in the HeyGen window', { kind: 'info', timeout: 6000 });
  const t0 = Date.now();
  let iv = 0, over = false;
  const finish = async () => {
    if (over) return;
    over = true;
    window.removeEventListener('message', onMsg);
    clearInterval(iv);
    await loadHeygen();
    getBalances(true).catch(() => {});
    // the presenter's capability, price and provider follow the sign-in: the composer must not keep the old answer
    getChannels(true).catch(() => {});
    if (HG && HG.connected) ui.toast(`HeyGen is connected${Number.isFinite(HG.credits) ? ` · ${fmt.num(Math.round(HG.credits))} credits` : ''}`, { kind: 'ok' });
  };
  const onMsg = e => { if (e.origin === location.origin && e.data && e.data.source === 'frontier-heygen') finish(); };
  window.addEventListener('message', onMsg);
  // no message (the window was closed, or the browser keeps them apart): read the status instead
  iv = setInterval(() => { if (w.closed || Date.now() - t0 > 10 * 60e3) finish(); }, 1500);
}
async function disconnectHeygen() {
  const ok = await ui.confirm({ title: 'Disconnect HeyGen?', text: 'Frontier forgets the HeyGen sign-in on this computer. Every presenter is then drawn by Pruna (WaveSpeed) or Kling (kie.ai) until you connect again.', ok: 'Disconnect', danger: true });
  if (!ok) return;
  try { await api('/api/studio/heygen/disconnect', { method: 'POST', body: {} }); } catch (e) { ui.toast(e.message, { kind: 'err' }); }
  await loadHeygen();
  getBalances(true).catch(() => {});
  getChannels(true).catch(() => {});
}

// NexLev's MCP (nexlev.py): YouTube data instead of Algrow — the NexLev sign-in (every plan) or its API key (Pro)
let NX = null;                                     // GET /api/studio/nexlev
async function loadNexlev() {
  try { NX = await api('/api/studio/nexlev'); } catch (e) { NX = { connected: false, error: e.message || String(e) }; }
  if (S) rerenderKeys();
}
function nexlevRowHtml() {
  const how = NX && NX.how;
  const signed = !!(NX && NX.signed_in);
  const badge = !NX ? '<span class="badge">Checking…</span>'
    : how === 'key' ? `<span class="badge ok">${icon('check', 12)}API key</span>`
    : signed ? `<span class="badge ok">${icon('check', 12)}Connected</span>` : '<span class="badge">Not connected</span>';
  const today = NX && NX.today ? Object.values(NX.today).reduce((a, b) => a + (Number(b) || 0), 0) : 0;
  const resting = NX && NX.resting ? Object.keys(NX.resting) : [];
  const acct = signed && NX.account ? NX.account.email || NX.account.name || '' : '';
  const t = NX && NX.test;
  return `<div class="mk-key ${how ? 'is-set' : 'is-missing'}" data-env="nexlev">
    <div class="mk-key-ic" aria-hidden="true">${icon('chart', 16)}</div>
    <div class="mk-key-main">
      <div class="mk-key-title"><h4>NexLev MCP</h4>${badge}</div>
      <p class="mk-key-unlocks">YouTube data instead of Algrow: Translate a channel, Ideation’s outliers, Channels and the Style Copier read channels, videos, transcripts and outliers through NexLev’s MCP server, on your NexLev plan’s daily allowances. Connect NexLev signs in on nexlev.io — every plan, Free too. The API key below (Pro plan) works as well and wins when both are there.</p>
      <div class="mk-key-meta"><code class="mk-env">prod.dashboard.nexlev.io/api/claude-mcp</code>${today ? `<span class="mono mk-cc-note">${fmt.num(today)} MCP call${today === 1 ? '' : 's'} today</span>` : ''}</div>
      ${acct ? `<p class="mk-f-msg">${icon('check-circle', 14)}<span>${esc(acct)}</span></p>` : ''}
      ${resting.length ? `<p class="mk-f-msg warn">${icon('alert', 14)}<span>Daily allowance used up: ${esc(resting.join(', '))} — Algrow and the other sources take over for now.</span></p>` : ''}
      ${t ? `<p class="mk-f-msg${t.ok ? '' : ' err'}">${icon(t.ok ? 'check-circle' : 'alert-circle', 14)}<span>${t.ok ? `NexLev answers — ${fmt.num(t.tools || 0)} tools on this account.` : esc(t.why || 'NexLev did not answer.')}</span></p>` : ''}
      ${NX && NX.error ? `<p class="mk-f-msg err">${icon('alert-circle', 14)}<span>${esc(NX.error)}</span></p>` : ''}
    </div>
    <div class="mk-key-ctl">${how ? `<button type="button" class="btn sm ghost" data-act="nx-test" data-tip="A session and the tool list — no daily allowance is used">${icon('refresh', 14)}<span>Test</span></button>` : ''}${signed
      ? `<button type="button" class="btn sm ghost" data-act="nx-off">${icon('x', 14)}<span>Disconnect</span></button>`
      : `<button type="button" class="btn sm primary" data-act="nx-on">${icon('link', 14)}<span>Connect NexLev</span></button>`}</div>
  </div>`;
}
async function connectNexlev(btn) {
  btn.disabled = true;
  // the window opens inside the click so no popup blocker stops it; nexlev.io is loaded into it a moment later
  const w = window.open('about:blank', 'frontier-nexlev', 'width=540,height=780');
  let url;
  try {
    url = (await api('/api/studio/nexlev/connect', { method: 'POST', body: {} })).url;
  } catch (e) {
    if (w) w.close();
    ui.toast(e.message || 'NexLev could not be reached', { kind: 'err' });
    btn.disabled = false;
    return;
  }
  if (w && !w.closed) w.location.href = url; else { location.href = url; return; }
  ui.toast('Sign in to NexLev and let Frontier in', { kind: 'info', timeout: 6000 });
  const t0 = Date.now();
  let iv = 0, over = false;
  const finish = async () => {
    if (over) return;
    over = true;
    window.removeEventListener('message', onMsg);
    clearInterval(iv);
    await loadNexlev();
    getBalances(true).catch(() => {});
    if (NX && NX.signed_in) ui.toast('NexLev is connected', { kind: 'ok', description: 'Translate, Ideation, Channels and the Style Copier can read YouTube through NexLev now.' });
  };
  const onMsg = e => { if (e.origin === location.origin && e.data && e.data.source === 'frontier-nexlev') finish(); };
  window.addEventListener('message', onMsg);
  // no message (the window was closed, or the browser keeps them apart): read the status instead
  iv = setInterval(() => { if (w.closed || Date.now() - t0 > 10 * 60e3) finish(); }, 1500);
}
async function disconnectNexlev() {
  const ok = await ui.confirm({ title: 'Disconnect NexLev?', text: 'Frontier forgets the NexLev sign-in on this computer. YouTube data then comes from Algrow, NexLev’s API key (if saved), Wagami or YouTube directly.', ok: 'Disconnect', danger: true });
  if (!ok) return;
  try { await api('/api/studio/nexlev/disconnect', { method: 'POST', body: {} }); } catch (e) { ui.toast(e.message, { kind: 'err' }); }
  await loadNexlev();
  getBalances(true).catch(() => {});
}
async function testNexlev(btn) {
  btn.disabled = true;
  let res;
  try { res = await api('/api/studio/nexlev/test', { method: 'POST', body: {} }); } catch (e) { res = { ok: false, why: e.message || String(e) }; }
  NX = { ...(NX || {}), test: res };
  rerenderKeys();
  ui.toast(res.ok ? 'NexLev answers' : 'NexLev did not answer', { kind: res.ok ? 'ok' : 'err', description: res.ok ? `${fmt.num(res.tools || 0)} tools on this account` : (res.why || '') });
}

function renderKeys() {
  const panel = $('#mk-panel-keys', S.root);
  if (!panel) return;
  if (S.settingsErr && !S.settings) { panel.replaceChildren(errorBox(S.settingsErr)); return; }
  if (!S.settings) { panel.replaceChildren(ui.skeleton('row', 7)); return; }
  const keys = S.settings.keys || [];
  const used = new Set();
  const groups = KEY_GROUPS.map(g => ({ ...g, rows: g.keys.map(findKey).filter(Boolean) }));
  groups.forEach(g => g.rows.forEach(k => used.add(k.env)));
  const other = keys.filter(k => !used.has(k.env));
  if (other.length) groups.push({ id: 'other', label: 'Other keys', rows: other });
  const nMiss = keys.filter(k => !k.set).length, nSet = keys.length - nMiss;
  const flt = S.keyFilter;
  const show = k => flt === 'all' || (flt === 'missing' ? !k.set : k.set);
  const cc = S.ch && S.ch.caps.base && S.ch.caps.base.claude;
  const showCC = flt === 'all' || (flt === 'missing' ? (cc && cc.ok === false) : !(cc && cc.ok === false));
  const showNx = flt === 'all' || (flt === 'missing') === !(NX && NX.connected);
  const any = showCC || showNx || groups.some(g => g.rows.some(show));
  panel.innerHTML = `
    <div class="mk-keys-top">
      <div class="mk-keys-note">${icon('lock', 16)}<p><b>Write-only.</b> A key you save goes straight into <code class="code">.env</code> on this computer. This page never shows a saved key again — paste a new one to replace it.</p></div>
      <div class="seg" role="group" aria-label="Show keys">
        <button type="button" data-f="all" aria-pressed="${flt === 'all'}">All <span class="mono mk-seg-n">${keys.length}</span></button>
        <button type="button" data-f="missing" aria-pressed="${flt === 'missing'}">Not set <span class="mono mk-seg-n">${nMiss}</span></button>
        <button type="button" data-f="set" aria-pressed="${flt === 'set'}">Set <span class="mono mk-seg-n">${nSet}</span></button>
      </div>
    </div>
    ${showCC ? `<section class="mk-keygroup"><h3 class="mk-kg-h">Claude</h3><div class="card mk-keylist">${claudeRowHtml()}</div></section>` : ''}
    ${(flt === 'all' || (flt === 'missing') === !(HG && HG.connected)) ? `<section class="mk-keygroup" data-kg="heygen"><h3 class="mk-kg-h">Presenter</h3><div class="card mk-keylist">${heygenRowHtml()}</div></section>` : ''}
    ${groups.map(g => { const rows = g.rows.filter(show); const extra = g.id === 'ytdata' && showNx ? nexlevRowHtml() : ''; return (rows.length || extra) ? `<section class="mk-keygroup" data-kg="${esc(g.id)}"><h3 class="mk-kg-h">${esc(g.label)}</h3><div class="card mk-keylist">${extra}${rows.map(keyRowHtml).join('')}</div></section>` : ''; }).join('')}
    <div class="mk-keys-empty"></div>
    <p class="mk-foot-note">${icon('help', 14)}<span>Not sure which keys you need? <b>README.md</b> → <i>Before you start: your API keys</i> has every key, what it costs and three setups that work well — or ask Claude Code to fill in <code class="code">.env</code> with you.</span></p>`;
  if (!any) {
    $('.mk-keys-empty', panel).append(ui.empty({
      icon: flt === 'missing' ? 'check-circle' : 'key',
      title: flt === 'missing' ? 'Every key is set' : 'No keys set yet',
      text: flt === 'missing' ? 'Nothing is missing — Frontier can use every service it knows.' : 'Paste your first key under “All”.',
      action: { label: 'Show all keys', fn: () => { setKeyFilter('all'); } },
    }));
  }
  for (const b of $$('.seg [data-f]', panel)) b.addEventListener('click', () => { setKeyFilter(b.dataset.f); $(`#mk-panel-keys .seg [data-f=${b.dataset.f}]`, S.root)?.focus(); });
  for (const form of $$('form.mk-secret-form', panel)) wireSecretForm(form);
  $('[data-act=hg-on]', panel)?.addEventListener('click', e => connectHeygen(e.currentTarget));
  $('[data-act=hg-off]', panel)?.addEventListener('click', disconnectHeygen);
  $('[data-act=nx-on]', panel)?.addEventListener('click', e => connectNexlev(e.currentTarget));
  $('[data-act=nx-off]', panel)?.addEventListener('click', disconnectNexlev);
  $('[data-act=nx-test]', panel)?.addEventListener('click', e => testNexlev(e.currentTarget));
  for (const b of $$('[data-act=key-more]', panel)) {
    b.addEventListener('click', () => {
      const k = findKey(b.closest('.mk-key').dataset.env);
      if (!k) return;
      ui.menu(b, [
        { label: `Open ${k.label}`, icon: 'external', disabled: !k.get_url, onClick: () => window.open(k.get_url, '_blank', 'noopener') },
        '-',
        { label: `Remove ${k.env}`, icon: 'trash', danger: true, onClick: () => removeKey(k) },
      ], { align: 'end' });
    });
  }
  updateTabCounts();
}
/** re-render the keys and put the keyboard focus back where it was (same key row, same kind of control) */
function rerenderKeys() {
  const ae = document.activeElement;
  const row = ae && ae.closest ? ae.closest('#mk-panel-keys .mk-key[data-env]') : null;
  const env = row && row.dataset.env;
  const sel = ae && ae.tagName === 'INPUT' ? 'input' : ae && ae.matches && ae.matches('[type=submit]') ? '[type=submit]' : ae && ae.matches && ae.matches('[data-act=key-more]') ? '[data-act=key-more]' : null;
  renderKeys();
  if (env && sel) {
    const again = $(`#mk-panel-keys .mk-key[data-env="${CSS.escape(env)}"] ${sel}`, S.root);
    if (again && !again.disabled) again.focus({ preventScroll: true });
    else $(`#mk-panel-keys .mk-key[data-env="${CSS.escape(env)}"] input`, S.root)?.focus({ preventScroll: true });
  }
}
function setKeyFilter(f) {
  S.keyFilter = f;
  ls.setRaw('fs.keyFilter', f);
  renderKeys();
}

function wireSecretForm(form) {
  const inp = $('input', form), btn = $('[type=submit]', form), eye = $('[data-act=eye]', form);
  const env = form.dataset.env;
  const row = () => form.closest('.mk-field, .mk-key');
  const sync = () => { btn.disabled = !inp.value.trim(); };
  inp.addEventListener('input', () => { sync(); setFieldError(row(), ''); });
  inp.addEventListener('keydown', e => { if (e.key === 'Escape' && inp.value) { e.preventDefault(); e.stopPropagation(); inp.value = ''; sync(); } });
  eye.addEventListener('click', () => {
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    eye.innerHTML = icon(show ? 'eye-off' : 'eye', 16);
    eye.setAttribute('aria-label', show ? 'Hide what you typed' : 'Show what you typed');
    eye.dataset.tip = show ? 'Hide what you typed' : 'Show what you typed';
    inp.focus();
  });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const v = inp.value.trim();
    if (!v) return;
    if (/\s/.test(v)) { setFieldError(row(), 'A key has no spaces — paste it again.'); inp.focus(); return; }
    btn.classList.add('loading');
    try {
      const d = await api('/api/studio/settings', { body: { values: { [env]: v } } });
      inp.value = '';
      const k = findKey(env), f = findField(env);
      afterSave(d, `${(k && k.label) || (f && f.label) || env} saved to .env`);
      await loadSettings({ keepScroll: true, focusEnv: env, flash: true });
      getBalances().catch(() => {});
    } catch (err) {
      setFieldError(row(), err.message || 'Could not save it');
    } finally { btn.classList.remove('loading'); sync(); }
  });
  sync();
}

async function removeKey(k) {
  const yes = await ui.confirm({
    title: `Remove ${k.env}?`,
    text: `It is taken out of .env. Whatever needs ${k.label} turns off after Frontier restarts — you can paste a key again any time.`,
    ok: 'Remove', danger: true,
  });
  if (!yes) return;
  try {
    const d = await api('/api/studio/settings', { body: { values: {}, remove: [k.env] } });
    afterSave(d, `${k.env} removed from .env`);
    await loadSettings({ keepScroll: true });
    getBalances().catch(() => {});
  } catch (e) {
    ui.toast('Couldn’t remove the key', { kind: 'err', description: e.message || String(e) });
  }
}

function flashRow(row) {
  if (!row) return;
  row.classList.remove('flash');
  void row.offsetWidth;
  row.classList.add('flash');
  setTimeout(() => row.classList.remove('flash'), 1400);
}
function gotoKey(env, { filter } = {}) {
  if (!S) return;
  const k = findKey(env);
  if (filter && filter !== S.keyFilter) setKeyFilter(filter);
  if (k && ((S.keyFilter === 'missing' && k.set) || (S.keyFilter === 'set' && !k.set))) setKeyFilter('all');
  setTab('keys');
  requestAnimationFrame(() => {
    const row = $(`#mk-panel-keys .mk-key[data-env="${CSS.escape(env)}"]`, S.root) || $(`.mk-field[data-env="${CSS.escape(env)}"]`, S.root);
    if (!row) return;
    if (row.closest('#mk-panel-settings')) setTab('settings');
    row.scrollIntoView({ behavior: smooth(), block: 'center' });
    flashRow(row);
    $('input', row)?.focus({ preventScroll: true });
  });
}
function gotoField(env) {
  if (!S) return;
  setTab('settings');
  requestAnimationFrame(() => {
    const row = $(`#mk-panel-settings .mk-field[data-env="${CSS.escape(env)}"]`, S.root);
    if (!row) return;
    row.scrollIntoView({ behavior: smooth(), block: 'center' });
    flashRow(row);
    $('select, input', row)?.focus({ preventScroll: true });
  });
}

// balances arrive later than the page: fill the slots in place
function paintBalances() {
  if (!S) return;
  for (const slot of $$('.mk-key-bal[data-bal]', S.root)) {
    const key = slot.dataset.bal;
    if (!key) continue;
    const row = slot.closest('.mk-key');
    if (row && row.classList.contains('is-missing') && key !== 'claude') { slot.innerHTML = ''; continue; }
    slot.innerHTML = balHtml(balFor(key), !S.bal);
  }
}

// ── restart ────────────────────────────────────────────────────────────────────────────────────
function renderRestart() {
  if (!S) return;
  const slot = $('.mk-restart', S.root);
  if (!slot) return;
  if (!S.restartPending) { slot.innerHTML = ''; slot.hidden = true; return; }
  if (!slot.hidden && $('.mk-restart-call', slot)) return;
  slot.hidden = false;
  slot.innerHTML = `<div class="callout warn mk-restart-call" role="status">${icon('refresh', 18)}<div class="callout-body"><b>Restart Frontier to apply your changes</b><p>Frontier reads its settings and keys when it starts. A restart takes a few seconds and this page reconnects by itself — it waits while a video renders.</p></div><button type="button" class="btn primary sm" data-act="restart-now">${icon('refresh', 16)}<span>Restart now</span></button></div>`;
  $('[data-act=restart-now]', slot).addEventListener('click', () => restartFlow());
}

async function restartFlow() {
  if (restarting) return;
  restarting = true;
  const btns = () => (S ? $$('[data-act=restart-now]', S.root) : []);
  btns().forEach(b => b.classList.add('loading'));
  try {
    await api('/api/studio/restart', { body: {} });
  } catch (e) {
    restarting = false;
    btns().forEach(b => b.classList.remove('loading'));
    if (e instanceof ApiError && e.status === 409) ui.toast('Not restarting yet', { kind: 'warn', description: e.message, timeout: 10000 });
    else ui.toast('Couldn’t restart Frontier', { kind: 'err', description: e.message || String(e) });
    return;
  }
  if (savedToast) { try { savedToast.close(); } catch { /* ignore */ } savedToast = null; }
  const body = h(`<div class="mk-rs"><span class="spinner lg" aria-hidden="true"></span><div><p class="mk-rs-t">Restarting Frontier…</p><p class="mk-rs-s">It reads <code class="code">.env</code> again as it starts. This page reconnects by itself.</p></div></div>`);
  const foot = h('<div style="display:contents"><button type="button" class="btn" hidden>Close</button></div>');
  const m = ui.modal({ title: 'Applying your changes', body, footer: foot, size: 'sm', closable: false });
  const closeBtn = $('button', foot);
  closeBtn.addEventListener('click', () => m.close());
  const back = await waitForServer();
  restarting = false;
  btns().forEach(b => b.classList.remove('loading'));
  if (back) {
    m.close();
    ui.toast('Frontier restarted — the new settings are live', { kind: 'ok' });
    await Promise.allSettled([getChannels(true), getBalances(true), S ? loadSettings({ keepScroll: true }) : null]);
  } else {
    $('.spinner', body)?.remove();
    $('.mk-rs-t', body).textContent = 'Frontier hasn’t come back yet';
    $('.mk-rs-s', body).textContent = 'Look at the window Frontier runs in. If it closed, start Frontier again the way you usually do, then reload this page.';
    closeBtn.hidden = false;
    closeBtn.focus();
  }
}
async function waitForServer() {
  const t0 = Date.now();
  let sawDown = false;
  await sleep(1200);
  while (Date.now() - t0 < 90000) {
    try {
      const d = await api('/api/studio/settings');
      // the new process has read .env, so nothing is pending any more (or it went away and came back)
      if (sawDown || !d.restart_pending || Date.now() - t0 > 20000) return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) sawDown = true;
    }
    await sleep(1000);
  }
  return false;
}

// ── loading ────────────────────────────────────────────────────────────────────────────────────
function errorBox(err) {
  const box = h(`<div class="callout err mk-err">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t load the settings</b><p class="mk-err-msg"></p><p class="fix">This page needs Frontier 6’s studio routes. <button type="button" class="link">Try again</button></p></div></div>`);
  $('.mk-err-msg', box).textContent = (err && err.message) || String(err);
  $('button', box).addEventListener('click', () => { S.settingsErr = null; renderSettings(); renderKeys(); loadSettings(); });
  return box;
}
async function loadSettings({ keepScroll = false, focusEnv = '', flash = false } = {}) {
  if (!S) return;
  const my = S;
  try {
    const d = await api('/api/studio/settings');
    if (my !== S) return;
    S.settings = d;
    S.settingsErr = null;
    S.restartPending = !!d.restart_pending;
  } catch (e) {
    if (my !== S) return;
    S.settingsErr = e;
  }
  const main = document.getElementById('main');
  const top = main ? main.scrollTop : 0;
  renderSettings();
  renderKeys();
  renderRestart();
  if (keepScroll && main) main.scrollTop = top;
  if (focusEnv) {
    const panel = S.tab === 'settings' ? '#mk-panel-settings' : '#mk-panel-keys';
    const row = $(`${panel} [data-env="${CSS.escape(focusEnv)}"]`, S.root);
    if (row) {
      if (flash) flashRow(row.closest('.mk-key, .mk-field') || row);
      const f = $('input:not([hidden]), select', row);
      if (f) f.focus({ preventScroll: true });
    }
  }
}
function applyRoute(route) {
  if (!S) return;
  const q = (route && route.query) || {};
  if (q.key) { gotoKey(q.key); return; }
  if (q.field) { gotoField(q.field); return; }
  if (q.tab && q.tab !== S.tab) setTab(q.tab, { push: false });
}

// ── page ───────────────────────────────────────────────────────────────────────────────────────
export default {
  id: 'models',
  title: 'Models & Keys',
  icon: 'model',
  render(root, route) {
    const my = S = {
      root, tab: 'studios', ch: channelsCached(), settings: null, settingsErr: null, bal: balancesCached(),
      offs: [], previews: [], restartPending: false, io: null,
      keyFilter: ['all', 'missing', 'set'].includes(ls.raw('fs.keyFilter')) ? ls.raw('fs.keyFilter') : 'all',
    };
    root.innerHTML = `<div class="page mk-page">
      <header class="page-head">
        <div class="ph-icon">${icon('model', 20)}</div>
        <div class="ph-text"><h1>Models &amp; Keys</h1><p>What runs under the hood, and the keys that unlock it — all kept in <code class="code">.env</code> on this computer.</p></div>
        <div class="ph-actions"><button type="button" class="btn ghost sm" data-act="refresh" data-tip="Read the settings, keys and balances again">${icon('refresh', 16)}<span>Refresh</span></button></div>
      </header>
      <div class="card mk-health"></div>
      <div class="mk-restart" hidden></div>
      ${tabsHtml()}
    </div>`;

    const tl = $('.mk-tabs', root);
    tl.addEventListener('click', e => { const b = e.target.closest('.tab'); if (b) setTab(b.dataset.tab); });
    tl.addEventListener('keydown', e => {
      const list = $$('.tab', tl), i = list.findIndex(b => b.dataset.tab === S.tab);
      let j = -1;
      if (e.key === 'ArrowRight') j = (i + 1) % list.length;
      else if (e.key === 'ArrowLeft') j = (i - 1 + list.length) % list.length;
      else if (e.key === 'Home') j = 0;
      else if (e.key === 'End') j = list.length - 1;
      if (j >= 0) { e.preventDefault(); setTab(list[j].dataset.tab, { focusTab: true }); }
    });
    $('.mk-health', root).addEventListener('click', e => {
      if (!S.ch) return;
      const items = healthItems(S.ch);
      if (e.target.closest('[data-act=fix]')) { fixCap(items.find(i => !i.ok && (i.keys || []).length) || items.find(i => !i.ok)); return; }
      const b = e.target.closest('.mk-hp');
      if (b) fixCap(items.find(i => i.k === b.dataset.cap));
    });
    // settings panel: delegated once (the panel's content is re-rendered)
    $('#mk-panel-settings', root).addEventListener('click', e => {
      const a = e.target.closest('.mk-toc-item');
      if (a) {
        e.preventDefault();
        const sec = $(`#mk-g-${CSS.escape(a.dataset.g)}`, root);
        if (sec) { sec.scrollIntoView({ behavior: smooth(), block: 'start' }); sec.focus({ preventScroll: true }); }
        return;
      }
      const gk = e.target.closest('[data-goto-key]');
      if (gk) { e.preventDefault(); gotoKey(gk.dataset.gotoKey); }
    });
    $('.page-head [data-act=refresh]', root).addEventListener('click', async e => {
      const b = e.currentTarget;
      b.classList.add('loading');
      await Promise.allSettled([loadSettings({ keepScroll: true }), getChannels(true), getBalances(true)]);
      b.classList.remove('loading');
    });

    // first tab: the URL's, else the keys when a base key is missing, else the last one used
    const q = (route && route.query) || {};
    const ch0 = channelsCached();
    const baseMiss = ch0 && Object.values(ch0.caps.base || {}).some(v => v && v.ok === false);
    const first = q.tab || (q.key ? 'keys' : q.field ? 'settings' : null)
      || (baseMiss ? 'keys' : (ls.raw('fs.modelsTab', 'studios') || 'studios'));
    setTab(first, { push: false });

    renderHealth();
    renderStudios();
    renderSettings();
    renderKeys();

    my.offs.push(bus.on('channels', ch => {
      if (my !== S) return;
      S.ch = ch;
      renderHealth();
      renderStudios();
      // the "can power" badges follow the capabilities — but never wipe a half-typed key
      if (S.settings && !$$('#mk-panel-keys .mk-secret input', root).some(i => i.value)) rerenderKeys();
    }));
    my.offs.push(bus.on('balances', b => { if (my !== S) return; S.bal = b; paintBalances(); }));

    getChannels().then(ch => {
      if (my !== S) return;
      S.ch = ch;
      renderHealth(); renderStudios();
      if (S.settings && !$$('#mk-panel-keys .mk-secret input', root).some(i => i.value)) rerenderKeys();
      if (!q.tab && !q.key && !q.field && Object.values(ch.caps.base || {}).some(v => v && v.ok === false) && S.tab === 'studios') setTab('keys', { push: false });
    }).catch(e => {
      if (my !== S) return;
      $('.mk-health', root).innerHTML = `<p class="mk-health-err">${icon('alert-circle', 16)}<span>Couldn’t read what is connected: ${esc(e.message || String(e))}</span></p>`;
      $('#mk-panel-studios', root).replaceChildren(ui.empty({ icon: 'alert', title: 'The studios didn’t load', text: e.message || String(e), action: { label: 'Try again', icon: 'refresh', fn: () => router.go('/models', { force: true }) } }));
    });
    loadSettings().then(() => applyRoute(route));
    loadHeygen();
    loadNexlev();
    if (!S.bal) {
      getBalances().then(b => { if (my === S) { S.bal = b; paintBalances(); } })
        .catch(() => { if (my === S) { S.bal = { rows: [], at: null }; paintBalances(); } });
    }

    return () => {
      my.offs.forEach(off => { try { off(); } catch { /* ignore */ } });
      my.previews.forEach(f => { try { f(); } catch { /* ignore */ } });
      if (my.io) my.io.disconnect();
      if (S === my) S = null;
    };
  },
  /** same page, new query (#/models?tab=keys from the palette or a "Fix" link) */
  update(route) { applyRoute(route); },
};
