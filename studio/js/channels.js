// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · channels.js — AI Avatars → Channels and Library: the AI-avatar channel launcher.
// A channel that already works, rebuilt in another language (or a new one built from the channels that work):
// host → photo → style → voice → writing → first videos → product → launch, one step at a time.
// Backend: channels_api.py (/api/avatar-channels…, /api/avatar-library…) → channels.py.
//   mountChannels(pane)            the "Channels" tab: start a channel, your channels
//   mountLibrary(pane)             the "Library" tab: avatarchannels.com's channels, filters, details
//   renderWorkspace(root, cid, q)  #/avatars/c/<id>?s=<step>: one channel, step by step
//   openNewChannel({mode, slug, url, refs, card, refCards})
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, api, ApiError, router, ui, fmt, icon, debounce, copyText } from './core.js';

const API = '/api/avatar-channels';
const LIB = '/api/avatar-library';
const enc = encodeURIComponent;
const A = (cid, p = '') => `${API}/${enc(cid)}${p}`;
const fileUrl = (cid, rel, v) => `${A(cid, '/file/' + rel)}${v ? `?v=${enc(String(v))}` : ''}`;
const CODE = { German: 'DE', Spanish: 'ES', Portuguese: 'PT', French: 'FR', Italian: 'IT', Polish: 'PL', Czech: 'CS',
  Dutch: 'NL', Swedish: 'SV', Romanian: 'RO', Hungarian: 'HU', Turkish: 'TR', Greek: 'EL', Japanese: 'JA', Korean: 'KO',
  Hindi: 'HI', Indonesian: 'ID', Vietnamese: 'VI', Arabic: 'AR', English: 'EN' };
const LANG_NAME = { en: 'English', es: 'Spanish', de: 'German', pt: 'Portuguese', fr: 'French', it: 'Italian', pl: 'Polish',
  cs: 'Czech', nl: 'Dutch', ja: 'Japanese', ko: 'Korean', hi: 'Hindi', tl: 'Tagalog', vi: 'Vietnamese', ar: 'Arabic',
  zh: 'Chinese', tr: 'Turkish', id: 'Indonesian', ru: 'Russian' };
const TOP_LANGS = ['English', 'German', 'Spanish', 'Portuguese', 'French', 'Italian', 'Polish', 'Japanese', 'Czech'];
const STEPS = [
  { id: 'research', label: 'Source', icon: 'search', hint: 'What works on the original' },
  { id: 'personas', label: 'Host', icon: 'user', hint: 'The new face of the channel' },
  { id: 'avatar', label: 'Photo', icon: 'image', hint: 'Two photos, a profile picture' },
  { id: 'style', label: 'Style', icon: 'palette', hint: 'How the videos look' },
  { id: 'voice', label: 'Voice', icon: 'voice', hint: 'How the host sounds' },
  { id: 'craft', label: 'Writing', icon: 'edit', hint: 'How the scripts are written' },
  { id: 'plan', label: 'First videos', icon: 'film', hint: 'Five videos to start with' },
  { id: 'offer', label: 'Product', icon: 'box', hint: 'What the channel sells' },
  { id: 'launch', label: 'Launch', icon: 'rocket', hint: 'Set it up, go daily' },
];
const APPROACH = { translate: '1:1 hit', adapt: 'adapted', transfer: 'format carried over', viral: 'viral format', own: 'your title' };
// "Everything at once" (channels.build): which step page shows each part of the build
const BUILD_PAGE = { research: 'research', personas: 'personas', avatar: 'avatar', style: 'style', voice: 'voice',
  craft: 'craft', offer: 'offer', plan: 'plan', thumbs: 'plan', video: 'plan' };
const RECIPE = { T1: 'host + the thing', T2: 'headline band', T3: 'label sticker', T4: 'portrait + words', T5: 'grid', T6: 'map / news' };
/** a video's thumbnails, in either shape (the 10-12 translated thumbnail had one "file") */
const thumbVariants = th => (th && th.variants) ? th.variants : (th && th.file ? [{ file: th.file, words: th.text || '', ok: th.ok, read: th.read || '', at: th.at }] : []);
const ago = s => { const m = Math.max(0, Math.round(s / 60)); return m < 1 ? 'under a minute' : m === 1 ? '1 min' : `${m} min`; };
const views = n => (typeof n === 'number' && isFinite(n) ? (n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M' : n >= 1e3 ? Math.round(n / 1e3) + 'K' : String(n)) : '—');
const badgeLang = l => `<span class="badge mono chx-lang" title="${esc(l || '')}">${esc(CODE[l] || (l || '?').slice(0, 2).toUpperCase())}</span>`;
const ytThumb = id => `https://i.ytimg.com/vi/${enc(id)}/mqdefault.jpg`;
const taskOf = (ch, name) => ((ch && ch.tasks) || {})[name] || null;
const running = (ch, name) => { const t = taskOf(ch, name); return !!t && t.state === 'running'; };
const anyRunning = ch => Object.values((ch && ch.tasks) || {}).some(t => t && t.state === 'running');
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

let _caps = null;
async function caps(force = false) {
  if (_caps && !force) return _caps;
  const d = await api(API);
  _caps = d.caps || {};
  return _caps;
}

/** a source video's thumbnail: the copy saved on this computer when there is one, else YouTube's */
function srcThumb(ch, vid) {
  const src = (ch && ch.source) || {};
  if ((src.thumbs || []).includes(vid)) return fileUrl(ch.id, `source/thumbs/${vid}.jpg`);
  for (const r of src.refs || []) if ((r.thumbs || []).includes(vid)) return fileUrl(ch.id, `source/${r.dir}/thumbs/${vid}.jpg`);
  if (((ch && ch.topic) || {}).thumbs?.includes(vid)) return fileUrl(ch.id, `source/viral/thumbs/${vid}.jpg`);
  return ytThumb(vid);
}

function errBox(e, retry) {
  const box = h(`<div class="callout err">${icon('alert', 18)}<div class="callout-body"><b>That didn’t work</b><p>${esc((e && e.message) || String(e))}</p>${retry ? '<p class="fix"><button type="button" class="btn sm">Try again</button></p>' : ''}</div></div>`);
  if (retry) $('button', box).addEventListener('click', retry);
  return box;
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// CHANNELS TAB
// ═══════════════════════════════════════════════════════════════════════════════════════════════
export function mountChannels(pane) {
  pane.innerHTML = `<div class="chn">
    <div class="chn-start">
      <button type="button" class="chn-big" data-mode="translate">
        <span class="chn-big-ic">${icon('globe', 22)}</span>
        <span class="chn-big-t"><b>Translate a channel that works</b><small>Paste a channel — or pick one in the Library. Frontier rebuilds it in another language: a new host, the style, the first five videos, the product.</small></span>
        ${icon('arrow-right', 18)}
      </button>
      <button type="button" class="chn-big" data-mode="new">
        <span class="chn-big-ic">${icon('sparkles', 22)}</span>
        <span class="chn-big-t"><b>Start a new channel</b><small>Describe your idea. Frontier finds the AI-avatar channels that already win in that space and builds yours from them.</small></span>
        ${icon('arrow-right', 18)}
      </button>
    </div>
    <p class="subtle chn-trx">${icon('globe', 14)} Not presented by a person? <a class="link" href="#/translate">Translate any channel</a> — documentaries, explainers, history, maps — on Frontier’s own looks.</p>
    <div class="section-head chn-head"><h2>Your channels</h2><span class="spacer"></span></div>
    <div class="chn-list"></div>
  </div>`;
  const list = $('.chn-list', pane);
  $$('.chn-big', pane).forEach(b => b.addEventListener('click', () => openNewChannel({ mode: b.dataset.mode })));
  async function load() {
    list.replaceChildren(ui.skeleton('card', 3));
    try {
      const d = await api(API);
      _caps = d.caps || _caps;
      const rows = d.channels || [];
      if (!rows.length) {
        list.replaceChildren(ui.empty({ icon: 'avatar', title: 'No channels yet', text: 'Start one above — it takes about 20 minutes from a link to a channel that is ready to post.' }));
        return;
      }
      list.innerHTML = rows.map(c => `<a class="card interactive chn-card" href="#/avatars/c/${enc(c.id)}">
        <span class="chn-ph">${c.photo ? `<img src="${esc(c.photo)}" alt="" loading="lazy">` : c.source_avatar ? `<img src="${esc(c.source_avatar)}" alt="" loading="lazy" class="dim" referrerpolicy="no-referrer">` : icon('avatar', 22)}</span>
        <span class="chn-txt"><b class="truncate">${esc(c.name)}</b>
          <small class="truncate">${c.mode === 'new' ? 'New channel' : `From ${esc(c.source_title || 'a channel')}`} · ${badgeLang(c.language)}</small>
          <span class="chn-prog"><span class="progress" style="--p:${(c.steps_done / c.steps).toFixed(2)}"><i></i></span><span class="mono">${c.steps_done}/${c.steps}</span>
          ${c.running && c.running.length ? `<span class="status run"><i class="dot"></i>working</span>` : ''}</span>
        </span>
        <span class="subtle chn-when">${esc(fmt.ago(c.updated))}</span>
      </a>`).join('');
    } catch (e) { list.replaceChildren(errBox(e, load)); }
  }
  load();
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// NEW CHANNEL
// ═══════════════════════════════════════════════════════════════════════════════════════════════
// The reference cards show each channel's subscribers and newest videos (Robin 2026-10-14: "stats, latest videos /
// subs"), any channel can be searched or pasted, and a reference may come from another niche — Frontier carries its
// format over to the idea (channels.py _idea_block).
const STATS = new Map();          // key → promise of /api/avatar-library/stats, for this page's life (the server keeps 12 h)
const looksLikeChannel = q => /youtube\.com\/|youtu\.be\/|^@[\w.\-]{2,}$|^UC[\w-]{22}$/i.test(String(q || '').trim());

/** YouTube's own rough words — "3 days ago", "2 weeks ago" — its upload times are rough too */
function roughAgo(ts) {
  if (!ts) return '';
  const d = Math.max(0, Date.now() / 1000 - ts) / 86400;
  if (d < 1) return 'today';
  if (d < 2) return 'yesterday';
  if (d < 7) return `${Math.floor(d)} days ago`;
  if (d < 31) return `${plural(Math.floor(d / 7), 'week')} ago`;
  if (d < 365) return `${plural(Math.max(1, Math.floor(d / 30)), 'month')} ago`;
  return `${plural(Math.floor(d / 365), 'year')} ago`;
}

/** a channel's subscribers and newest videos, by library slug, link or @handle — a failure comes back as {error} */
function channelStats(key) {
  let p = STATS.get(key);
  if (!p) {
    p = api(`${LIB}/stats?key=${enc(key)}`).catch(e => ({ error: (e && e.message) || 'not available' }));
    STATS.set(key, p);
    p.then(s => { if (s.error) setTimeout(() => { if (STATS.get(key) === p) STATS.delete(key); }, 60000); });
  }
  return p;
}

function statsLine(s) {
  if (!s) return '<span class="chw-st"><span class="skeleton chw-sk"></span></span>';
  if (s.error) return '<span class="chw-st subtle">No numbers right now</span>';
  const last = (s.latest || [])[0];
  return `<span class="chw-st">${typeof s.subs === 'number' ? `<b>${views(s.subs)}</b> subscribers` : 'Subscribers hidden'}${last && last.ts ? ` · newest ${esc(roughAgo(last.ts))}` : ''}</span>`;
}

function statsVids(s) {
  if (!s) return `<span class="chw-vids">${'<span class="chw-v skeleton"></span>'.repeat(3)}</span>`;
  const vs = (s.latest || []).slice(0, 3);
  if (s.error || !vs.length) return '';
  return `<span class="chw-vids">${vs.map(v => `<span class="chw-v" title="${esc(v.title)}${v.ts ? ' · ' + esc(roughAgo(v.ts)) : ''}"><img src="${esc(ytThumb(v.id))}" alt="" loading="lazy"><i class="mono">${views(v.views)}</i></span>`).join('')}</span>`;
}

export async function openNewChannel({ mode = 'translate', slug = '', url = '', refs = [], card = null, refCards = [] } = {}) {
  // auto: every step at once (Robin 2026-10-21: "ať to všechno udělá najednou" — the default); first: then make video 1
  const st = { mode, slug, url, refs: [...refs], card, language: '', idea: '', q: '', sims: [], found: [], manual: [],
    cards: new Map(), touched: refs.length > 0, searching: false, busy: false, adding: false, token: 0, auto: true, first: false };
  let cp = {};
  try { cp = await caps(); } catch { /* the create call will say what's wrong */ }
  let languages = Object.keys(CODE);
  try { const d = await api(API); languages = d.languages || languages; } catch { /* keep the static list */ }
  /** library rows → their slugs, with what the cards show kept in st.cards */
  const remember = rows => rows.map(r => {
    st.cards.set(r.slug, { ...(st.cards.get(r.slug) || {}), slug: r.slug, title: r.title, handle: r.handle, avatar: r.avatar, niche: r.niche });
    return r.slug;
  });
  remember(refCards.filter(c => c && c.slug));
  const body = h('<div class="chw"></div>');
  const foot = h(`<div style="display:contents"><span class="left subtle chw-note"></span><button type="button" class="btn" data-a="cancel">Cancel</button><button type="button" class="btn primary" data-a="go">${icon('rocket', 16)}<span class="chw-go-t">Build it</span></button></div>`);
  const m = ui.modal({ title: 'New AI-avatar channel', subtitle: 'Pick what to start from and the language — Frontier does the rest, in one go or step by step.', size: 'lg', className: 'chw-modal', body, footer: foot });
  const draw = () => {
    const more = languages.filter(l => !TOP_LANGS.includes(l));
    body.innerHTML = `
      <div class="seg chw-mode" role="group" aria-label="Start from">
        <button type="button" data-m="translate" aria-pressed="${st.mode === 'translate'}">${icon('globe', 15)}Translate a channel</button>
        <button type="button" data-m="new" aria-pressed="${st.mode === 'new'}">${icon('sparkles', 15)}New channel from an idea</button>
      </div>
      ${st.mode === 'translate' ? `
        <div class="field">
          <label class="field-label" for="chw-url">The channel to translate</label>
          ${st.card ? `<div class="chw-picked">${libMini(st.card)}<button type="button" class="btn ghost xs" data-a="unpick">Change</button></div>`
            : `<input id="chw-url" class="input" type="url" placeholder="youtube.com/@channel — or one of its videos" value="${esc(st.url)}" spellcheck="false" autocomplete="off">
               <div class="field-hint">Any AI-avatar channel. Tip: the <a href="#/avatars?tab=library" class="link" data-a="lib">Library</a> shows hundreds of them with what they sell.</div>`}
        </div>` : `
        <div class="field">
          <label class="field-label" for="chw-idea">Your channel in a sentence or two</label>
          <textarea id="chw-idea" class="textarea" rows="3" maxlength="2000" placeholder="An old Bavarian golf pro teaches senior golfers simple fixes — swing, short game, course tactics.">${esc(st.idea)}</textarea>
        </div>
        <div class="field">
          <label class="field-label" for="chw-q">Channels to learn from <span class="subtle">· up to 3 · any niche</span></label>
          <div class="chw-add">
            <label class="search">${icon('search', 16)}<input id="chw-q" type="search" placeholder="Search the library — or paste any YouTube channel" value="${esc(st.q)}" spellcheck="false" autocomplete="off"></label>
            <button type="button" class="btn" data-a="add">${icon('plus', 15)}<span>Add</span></button>
          </div>
          <div class="field-hint">Another niche works too: Frontier learns their format — the host, hooks, titles, thumbnails, pace — and writes every video about your idea.</div>
          <div class="chw-sims" aria-live="polite"></div>
        </div>`}
      <div class="field">
        <span class="field-label">Language of the new channel</span>
        <div class="chw-langs" role="group" aria-label="Language">
          ${TOP_LANGS.filter(l => languages.includes(l)).map(l => `<button type="button" class="chip" data-l="${esc(l)}" aria-pressed="${st.language === l}">${badgeLang(l)}${esc(l)}</button>`).join('')}
          ${more.length ? `<select class="select chw-more" aria-label="Other languages"><option value="">Other…</option>${more.map(l => `<option value="${esc(l)}"${st.language === l ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>` : ''}
        </div>
      </div>
      <div class="chw-auto">
        <label class="switch"><input type="checkbox" class="chw-auto-in" ${st.auto ? 'checked' : ''}><span class="sw-track"></span>
          <span class="sw-label"><b>Do everything at once</b><small>Host, photo, style, voice, writing, the first five videos, the product and the first video’s thumbnails — in one go, about 15 minutes. You can change any of it afterwards.</small></span></label>
        <label class="switch chw-first" ${st.auto ? '' : 'hidden'}><input type="checkbox" class="chw-first-in" ${st.first ? 'checked' : ''}><span class="sw-track"></span>
          <span class="sw-label"><b>Then make the first video</b><small>It goes into the queue as soon as everything is ready — about $0.70 a minute plus HeyGen credits.</small></span></label>
      </div>
      ${cp && cp.ytdlp === false ? `<div class="callout err">${icon('alert', 18)}<div class="callout-body"><b>yt-dlp is missing</b><p>Frontier reads YouTube with it. Ask Claude Code to install it.</p></div></div>` : ''}
      ${cp && cp.images === false ? `<div class="callout warn">${icon('key', 18)}<div class="callout-body"><b>No image service yet</b><p>The host’s photos need kie.ai or WaveSpeed. <a class="link" href="#/models">Add a key in Models &amp; Keys</a> — you can start anyway.</p></div></div>` : ''}`;
    if (st.mode === 'new') drawSims();
    else if (st.card) pickedStats();
    note();
  };
  function libMini(c) {
    return `<span class="chw-mini"><img src="${esc(c.avatar || '')}" alt="" loading="lazy" referrerpolicy="no-referrer"><span><b>${esc(c.title)}</b><small>${esc(c.niche || '')}</small><span class="chw-mini-st">${statsLine(null)}</span></span></span>`;
  }
  function pickedStats() {
    const c = st.card;
    channelStats(c.slug).then(s => {
      const el = $('.chw-mini-st', body);
      if (el && st.card === c) el.innerHTML = statsLine(s);
    });
  }
  function simInner(k) {
    const c = st.cards.get(k) || {}, s = c.stats, ok = !!s && !s.error;
    const title = c.title || (ok && s.title) || k.replace(/^https?:\/\/(www\.)?youtube\.com\/(channel\/)?/, '');
    const inLib = !!(c.slug || (ok && s.slug));
    const sub = c.niche || (ok && s.niche) || [(ok && s.handle) || c.handle || '', inLib ? '' : 'not in the library'].filter(Boolean).join(' · ');
    const av = c.avatar || (ok && s.avatar) || '';
    return `<span class="chw-sim-top">${av ? `<img src="${esc(av)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="chw-sim-ph">${icon('avatar', 18)}</span>`}
        <span class="chw-sim-name"><b class="truncate">${esc(title)}</b><small class="truncate">${esc(sub)}</small></span></span>
      ${statsLine(s)}${statsVids(s)}
      <span class="chw-tick">${icon('check', 14)}</span>`;
  }
  /** the picked references first, then what was added by hand, then the search results — or the idea's nearest */
  function drawSims() {
    const box = $('.chw-sims', body);
    if (!box) return;
    const q = st.q.trim(), searching = !!q && !looksLikeChannel(q);
    const pool = searching ? st.found : st.sims;
    const others = [...st.manual, ...pool].filter((k, i, a) => !st.refs.includes(k) && a.indexOf(k) === i).slice(0, Math.max(3, 9 - st.refs.length));
    const keys = [...st.refs, ...others];
    const hint = !q ? 'Write your idea — the closest channels that already work show up here. Or search the library, or paste any YouTube channel above.'
      : looksLikeChannel(q) ? `Press <b>Add</b> to read “${esc(q)}” from YouTube.`
      : st.searching || st.found.length ? ''
      : `Nothing in the library matches “${esc(q)}”${/\s/.test(q) ? ' — paste a YouTube link to add any channel.' : ` — press <b>Add</b> to read “${esc(q)}” from YouTube.`}`;
    box.innerHTML = keys.map(k => `<button type="button" class="chw-sim" data-s="${esc(k)}" aria-pressed="${st.refs.includes(k)}">${simInner(k)}</button>`).join('')
      + (hint && (!keys.length || q) ? `<p class="subtle chw-empty">${hint}</p>` : '');
    keys.forEach(fillStats);
  }
  function fillStats(k) {
    const c = st.cards.get(k);
    if (c && c.stats) return;
    channelStats(k).then(s => {
      st.cards.set(k, { ...(st.cards.get(k) || {}), stats: s });
      const el = $$('.chw-sim', body).find(b => b.dataset.s === k);
      if (el) el.innerHTML = simInner(k);
    });
  }
  const findSims = debounce(async () => {
    if (st.idea.trim().length < 8) return;
    try {
      const d = await api(`${LIB}/similar?idea=${enc(st.idea)}`);
      st.sims = remember(d.rows || []);
      if (!st.touched) st.refs = st.sims.slice(0, 3);
      drawSims(); note();
    } catch { /* the step still picks its own */ }
  }, 500);
  const findLib = debounce(async () => {
    const q = st.q.trim(), my = ++st.token;
    if (q.length < 2 || looksLikeChannel(q)) { st.found = []; st.searching = false; drawSims(); return; }
    let rows = [];
    try { rows = (await api(`${LIB}?${new URLSearchParams({ q, limit: '9' })}`)).rows || []; } catch { /* nothing found */ }
    if (my !== st.token) return;
    st.found = remember(rows);
    st.searching = false;
    drawSims();
  }, 250);
  /** a channel typed or pasted by hand: read on YouTube, added to the cards and picked */
  async function addManual() {
    const q = st.q.trim();
    if (!q) { $('#chw-q', body)?.focus(); return; }
    if (!looksLikeChannel(q) && /\s/.test(q)) { ui.toast('Paste the channel’s YouTube link or @handle', { kind: 'warn', description: 'Or pick one of the library channels below.' }); return; }
    if (st.adding) return;
    st.adding = true;
    const btn = $('[data-a=add]', body);
    btn.classList.add('loading'); btn.disabled = true;
    try {
      const s = await api(`${LIB}/stats?key=${enc(q)}`);
      const k = s.ref;
      STATS.set(k, Promise.resolve(s));
      st.cards.set(k, { ...(st.cards.get(k) || {}), slug: s.slug, title: s.title, handle: s.handle, avatar: s.avatar, niche: s.niche, stats: s });
      st.manual = [k, ...st.manual.filter(x => x !== k)];
      const auto = !st.touched;
      st.touched = true;
      if (!st.refs.includes(k)) {
        if (st.refs.length >= 3 && auto) st.refs.pop();          // the window's own pick makes room for yours
        if (st.refs.length < 3) st.refs.push(k);
        else ui.toast('Added — untick one of the three to learn from it', { kind: 'info' });
      }
      st.q = ''; st.found = [];
      const inp = $('#chw-q', body);
      if (inp) inp.value = '';
      drawSims(); note();
    } catch (e) {
      ui.toast((e && e.message) || 'That channel could not be read', { kind: 'err' });
    } finally {
      st.adding = false;
      btn.classList.remove('loading'); btn.disabled = false;
    }
  }
  function note() {
    const n = $('.chw-note', foot);
    n.textContent = !st.language ? 'Pick a language.' : st.mode === 'new' ? `${st.refs.length ? plural(st.refs.length, 'reference channel') : 'Frontier picks the references'} · ${st.language}` : `→ ${st.language}`;
    const t = $('.chw-go-t', foot);
    if (t) t.textContent = st.auto ? (st.first ? 'Build it + first video' : 'Build it') : 'Start step by step';
  }
  body.addEventListener('click', e => {
    const mb = e.target.closest('.chw-mode button');
    if (mb) { st.mode = mb.dataset.m; draw(); return; }
    const lb = e.target.closest('.chw-langs .chip');
    if (lb) { st.language = lb.dataset.l; draw(); return; }
    if (e.target.closest('[data-a=unpick]')) { st.card = null; st.slug = ''; draw(); setTimeout(() => $('#chw-url', body)?.focus(), 30); return; }
    if (e.target.closest('[data-a=lib]')) { m.close(); return; }
    if (e.target.closest('[data-a=add]')) { addManual(); return; }
    const sb = e.target.closest('.chw-sim');
    if (sb) {
      const s = sb.dataset.s;
      if (st.refs.includes(s)) st.refs = st.refs.filter(x => x !== s);
      else if (st.refs.length < 3) st.refs.push(s);
      else { ui.toast('Three at most — untick one first', { kind: 'info', timeout: 1800 }); return; }
      st.touched = true;
      sb.setAttribute('aria-pressed', String(st.refs.includes(s)));
      note();
    }
  });
  body.addEventListener('change', e => {
    if (e.target.closest('.chw-more') && e.target.value) { st.language = e.target.value; draw(); }
    if (e.target.classList.contains('chw-auto-in')) {          // no redraw: the list of channels keeps its scroll
      st.auto = e.target.checked;
      const f = $('.chw-first', body), fi = $('.chw-first-in', body);
      if (!st.auto) { st.first = false; if (fi) fi.checked = false; }
      if (f) f.hidden = !st.auto;
      note();
    }
    if (e.target.classList.contains('chw-first-in')) { st.first = e.target.checked; note(); }
  });
  body.addEventListener('input', e => {
    if (e.target.id === 'chw-url') st.url = e.target.value;
    if (e.target.id === 'chw-idea') { st.idea = e.target.value; findSims(); }
    if (e.target.id === 'chw-q') { st.q = e.target.value; st.searching = true; findLib(); }
  });
  body.addEventListener('keydown', e => {
    if (e.target.id !== 'chw-q' || e.key !== 'Enter') return;
    e.preventDefault();
    const q = st.q.trim();
    if (looksLikeChannel(q) || (q && !/\s/.test(q) && !st.found.length)) addManual();
  });
  $('[data-a=cancel]', foot).addEventListener('click', () => m.close());
  $('[data-a=go]', foot).addEventListener('click', async () => {
    if (st.busy) return;
    if (!st.language) { ui.toast('Pick the language of the new channel', { kind: 'warn' }); return; }
    if (st.mode === 'translate' && !st.slug && !st.url.trim()) { ui.toast('Paste the channel’s link', { kind: 'warn' }); $('#chw-url', body)?.focus(); return; }
    if (st.mode === 'new' && st.idea.trim().length < 8) { ui.toast('Describe the channel first', { kind: 'warn' }); return; }
    st.busy = true;
    const go = $('[data-a=go]', foot);
    go.classList.add('loading'); go.disabled = true;
    try {
      const d = await api(API, { body: { mode: st.mode, language: st.language, url: st.url.trim(), slug: st.slug, idea: st.idea.trim(), refs: st.mode === 'new' ? st.refs : [], auto: st.auto, make_first: st.auto && st.first } });
      m.close();
      router.go(`/avatars/c/${enc(d.channel.id)}`);
    } catch (e) {
      ui.toast(e.message || 'Could not start it', { kind: 'err' });
      st.busy = false; go.classList.remove('loading'); go.disabled = false;
    }
  });
  draw();
  setTimeout(() => (st.mode === 'translate' ? $('#chw-url', body) : $('#chw-idea', body))?.focus(), 60);
  return m;
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// LIBRARY TAB — avatarchannels.com
// ═══════════════════════════════════════════════════════════════════════════════════════════════
export function mountLibrary(pane) {
  const st = { q: '', lang: '', gender: '', age: '', sells: '', sort: 'new', offset: 0, rows: [], total: 0, token: 0 };
  pane.innerHTML = `<div class="chl">
    <div class="chl-bar">
      <label class="search chl-search">${icon('search', 16)}<input type="search" placeholder="Search a niche, a host, a product…" aria-label="Search the library" spellcheck="false"></label>
      <select class="select" data-f="lang" aria-label="Language"><option value="">All languages</option></select>
      <select class="select" data-f="gender" aria-label="Host"><option value="">Any host</option><option value="female">Women</option><option value="male">Men</option></select>
      <select class="select" data-f="age" aria-label="Age"><option value="">Any age</option><option value="senior">Seniors</option><option value="middle_aged">Middle-aged</option><option value="adult">Adults</option><option value="young_adult">Young</option></select>
      <button type="button" class="chip" data-f="sells" aria-pressed="false">${icon('box', 14)}Sells a product</button>
      <select class="select" data-f="sort" aria-label="Sort"><option value="new">Newest channels</option><option value="uploads">Most uploads</option><option value="price">Highest price</option><option value="name">A–Z</option></select>
    </div>
    <p class="chl-count subtle"></p>
    <div class="chl-grid"></div>
    <div class="chl-more"></div>
  </div>`;
  const grid = $('.chl-grid', pane), count = $('.chl-count', pane), more = $('.chl-more', pane);
  const langSel = $('[data-f=lang]', pane);
  async function load(append = false) {
    const my = ++st.token;
    if (!append) { st.offset = 0; grid.replaceChildren(ui.skeleton('card', 8)); }
    const q = new URLSearchParams({ q: st.q, lang: st.lang, gender: st.gender, age: st.age, sells: st.sells, sort: st.sort, offset: String(st.offset), limit: '48' });
    try {
      const d = await api(`${LIB}?${q}`);
      if (my !== st.token) return;
      st.total = d.total;
      st.rows = append ? st.rows.concat(d.rows) : d.rows;
      if (!append && langSel.options.length < 3) {
        const langs = Object.entries((d.facets || {}).lang || {}).sort((a, b) => b[1] - a[1]);
        langSel.insertAdjacentHTML('beforeend', langs.map(([k, n]) => `<option value="${esc(k)}">${esc(LANG_NAME[k] || k)} (${n})</option>`).join(''));
      }
      count.textContent = `${d.total} channel${d.total === 1 ? '' : 's'} · analysis and offers by avatarchannels.com${d.as_of ? ' · ' + fmt.ago(Date.parse(d.as_of) / 1000) : ''}`;
      if (!st.rows.length) {
        grid.replaceChildren(ui.empty({ icon: 'search', title: 'Nothing matches', text: 'Try fewer words or another filter.' }));
        more.replaceChildren();
        return;
      }
      grid.innerHTML = st.rows.map(libCard).join('');
      more.innerHTML = st.rows.length < st.total ? `<button type="button" class="btn">Show more (${st.total - st.rows.length})</button>` : '';
    } catch (e) {
      if (my === st.token) grid.replaceChildren(errBox(e, () => load()));
    }
  }
  $('.chl-search input', pane).addEventListener('input', debounce(e => { st.q = e.target.value.trim(); load(); }, 250));
  pane.addEventListener('change', e => {
    const f = e.target.closest('select[data-f]');
    if (f) { st[f.dataset.f] = f.value; load(); }
  });
  $('[data-f=sells]', pane).addEventListener('click', e => {
    st.sells = st.sells ? '' : 'yes';
    e.currentTarget.setAttribute('aria-pressed', String(!!st.sells));
    load();
  });
  more.addEventListener('click', e => { if (e.target.closest('button')) { st.offset = st.rows.length; load(true); } });
  grid.addEventListener('click', e => {
    const c = e.target.closest('.chl-card');
    if (!c || e.target.closest('a')) return;
    const row = st.rows.find(r => r.slug === c.dataset.slug);
    if (row) openLibDetail(row);
  });
  grid.addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const c = e.target.closest('.chl-card');
    if (!c) return;
    e.preventDefault();
    const row = st.rows.find(r => r.slug === c.dataset.slug);
    if (row) openLibDetail(row);
  });
  load();
}

function offerLine(o) {
  if (!o || !o.name) return '';
  return `${esc(o.type || 'product')}${o.price ? ` · ${o.currency === 'USD' || !o.currency ? '$' : esc(o.currency) + ' '}${esc(String(o.price))}` : ''}`;
}

function libCard(c) {
  const who = [c.age === 'senior' ? 'Senior' : c.age === 'middle_aged' ? 'Middle-aged' : c.age === 'young_adult' ? 'Young' : '', c.gender === 'female' ? 'woman' : c.gender === 'male' ? 'man' : ''].filter(Boolean).join(' ');
  return `<div class="card interactive chl-card" data-slug="${esc(c.slug)}" tabindex="0" role="button" aria-label="${esc(c.title)}">
    <div class="chl-top"><img class="chl-av" src="${esc(c.avatar)}" alt="" loading="lazy" referrerpolicy="no-referrer">
      <div class="chl-name"><b class="truncate">${esc(c.title)}</b><small class="truncate subtle">${esc(c.handle || '')}</small></div>
      <span class="badge mono">${esc((c.language || '?').toUpperCase())}</span></div>
    <p class="chl-niche clamp-2">${esc(c.niche || '—')}</p>
    <div class="chl-meta">${who ? `<span>${esc(who)}${c.archetype ? ' · ' + esc(String(c.archetype).replace(/_/g, ' ')) : ''}</span>` : ''}${c.rate ? `<span>${esc(c.rate)}</span>` : ''}</div>
    ${c.offer && c.offer.name ? `<div class="chl-offer">${icon('box', 13)}<span class="truncate">Sells ${offerLine(c.offer)}</span></div>` : '<div class="chl-offer none">No product found</div>'}
  </div>`;
}

async function openLibDetail(card) {
  const body = h('<div class="chd"><div class="sk-lines">' + '<div class="skeleton sk-line"></div>'.repeat(6) + '</div></div>');
  const foot = h(`<div style="display:contents"><button type="button" class="btn" data-a="ref">${icon('sparkles', 15)}<span>Use as inspiration</span></button><button type="button" class="btn primary" data-a="tr">${icon('globe', 15)}<span>Translate this channel</span></button></div>`);
  const s = ui.sheet({ title: card.title, subtitle: card.niche || '', width: 560, body, footer: foot });
  $('[data-a=tr]', foot).addEventListener('click', () => { s.close(); openNewChannel({ mode: 'translate', slug: card.slug, card }); });
  $('[data-a=ref]', foot).addEventListener('click', () => { s.close(); openNewChannel({ mode: 'new', refs: [card.slug], refCards: [card] }); });
  try {
    const d = await api(`${LIB}/${enc(card.slug)}`);
    const an = d.analysis || {}, pe = an.persona || {}, av = an.avatar || {};
    const offers = (d.offers || []).slice(0, 3);
    body.innerHTML = `
      <div class="chd-head"><img src="${esc(card.avatar)}" alt="" referrerpolicy="no-referrer">
        <div><b>${esc(card.title)}</b><small class="subtle">${esc(card.handle || '')} · ${esc((d.schedule || {}).rate_label || '')} · ${esc((d.schedule || {}).length_label || '')}</small>
        <div class="hstack" style="gap:12px;margin-top:6px">${card.youtube ? `<a class="link" href="${esc(card.youtube)}" target="_blank" rel="noopener">YouTube ${icon('arrow-up-right', 12)}</a>` : ''}${card.library ? `<a class="link" href="${esc(card.library)}" target="_blank" rel="noopener">avatarchannels.com ${icon('arrow-up-right', 12)}</a>` : ''}</div></div></div>
      ${an.why_it_works && an.why_it_works.length ? `<h3 class="overline">Why it works</h3><ul class="chd-list">${an.why_it_works.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      <h3 class="overline">The host</h3><p>${esc([pe.name, pe.gender, String(pe.age_band || '').replace(/_/g, ' '), String(pe.archetype || '').replace(/_/g, ' ')].filter(Boolean).join(' · '))}</p>
      ${av.style_note ? `<p class="subtle">${esc(av.style_note)}</p>` : ''}
      ${an.video_format ? `<h3 class="overline">The format</h3><p>${esc(an.video_format)}</p>` : ''}
      ${an.title_patterns && an.title_patterns.length ? `<h3 class="overline">Title patterns</h3><ul class="chd-list mono-ish">${an.title_patterns.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      ${an.thumbnail_style ? `<h3 class="overline">Thumbnails</h3><p>${esc(an.thumbnail_style)}</p>` : ''}
      <h3 class="overline">What it sells</h3>
      ${offers.length ? offers.map(o => { const pr = o.price || {}; return `<div class="chd-offer"><b>${esc(o.product_name || '')}</b><span class="subtle">${esc(o.offer_type || '')}${pr.amount_cents ? ` · ${esc(pr.currency || 'USD')} ${(pr.amount_cents / 100).toFixed(2)}` : ''}${o.page_count ? ` · ${o.page_count} pages` : ''}${o.guarantee_days ? ` · ${o.guarantee_days}-day guarantee` : ''}${o.platform ? ` · ${esc(String(o.platform).replace(/_/g, ' '))}` : ''}</span>${o.store_url ? `<a class="link" href="${esc(o.store_url)}" target="_blank" rel="noopener">${esc(o.domain || 'store')} ${icon('arrow-up-right', 12)}</a>` : ''}</div>`; }).join('') : '<p class="subtle">No product found.</p>'}
      ${(d.funnel || {}).narrative ? `<p class="subtle">${esc(d.funnel.narrative)}</p>` : ''}
      <p class="subtle chd-src">Analysis and offers: avatarchannels.com · channel statistics: YouTube</p>`;
  } catch (e) { body.replaceChildren(errBox(e)); }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// THE WORKSPACE
// ═══════════════════════════════════════════════════════════════════════════════════════════════
/** step 3: which HeyGen engine the host speaks with — Avatar III (cheaper) or IV (more expressive); none picked =
 * Models & Keys → Presenter → HeyGen engine. Prices are the credits a second measured on this computer (caps). */
function engineRow(av, caps) {
  const E = (caps || {}).heygen_engines || {};
  if (!E.iii || !E.iv) return '';
  const own = av.heygen_engine || '', on = own || E.default || 'iii';
  const name = e => String(E[e].label || e).replace('HeyGen ', '');
  const perMin = e => Math.round((+E[e].credits_per_s || 0) * 60);
  const btn = e => `<button type="button" class="btn sm${on === e ? ' primary' : ''}" data-engine="${e}" aria-pressed="${on === e}">${on === e ? icon('check', 13) : ''}<span>${esc(name(e))}</span></button>`;
  return `<div class="chx-engine">
    <span class="overline">HeyGen engine</span>
    <div class="chx-row" role="group" aria-label="HeyGen engine">${btn('iii')}${btn('iv')}
      ${own ? `<button type="button" class="btn ghost xs" data-engine="">Use Models &amp; Keys (${esc(name(E.default || 'iii'))})</button>` : ''}</div>
    <p class="subtle">${esc(name('iii'))}: about ${perMin('iii')} HeyGen credits a minute of host${E.iii.measured ? '' : ' (estimate)'}, plus 1 credit once per new photo of the host. ${esc(name('iv'))}: about ${perMin('iv')} a minute${E.iv.measured ? '' : ' (estimate)'}, more expressive — hands and motion follow the script. ${own ? 'This channel’s own choice.' : 'Set for every channel in Models &amp; Keys → Presenter.'}</p>
  </div>`;
}

export async function renderWorkspace(root, cid, query = {}) {
  // follow: while the channel builds itself, the panel shows the step it is on — until the creator picks a step
  const W = { cid, ch: null, step: '', timer: 0, destroyed: false, sig: '', lineSig: '', caps: {}, prod: null, autoRan: {}, follow: !query.s };
  root.innerHTML = `<div class="page wide chx"><div class="chx-loading">${ui.skeleton('line', 4).outerHTML || ''}</div></div>`;
  const page = root.firstElementChild;
  try { W.caps = await caps(); } catch { W.caps = {}; }
  async function fetchCh() {
    const d = await api(A(cid));
    return d.channel;
  }
  try { W.ch = await fetchCh(); } catch (e) {
    page.replaceChildren(ui.empty({ icon: 'alert', title: 'This channel isn’t here', text: e.message, action: { label: 'Back to channels', fn: () => router.go('/avatars') } }));
    return () => {};
  }
  if (W.destroyed) return () => {};
  W.step = STEPS.some(s => s.id === query.s) ? query.s : (buildPage(W.ch) || firstOpen(W.ch));
  page.innerHTML = `
    <header class="chx-head"></header>
    <div class="chx-bbar" aria-live="polite"></div>
    <div class="chx-body">
      <nav class="chx-steps" aria-label="Steps"></nav>
      <section class="chx-panel" aria-live="polite"></section>
    </div>`;
  const head = $('.chx-head', page), nav = $('.chx-steps', page), panel = $('.chx-panel', page), bar = $('.chx-bbar', page);

  /** the step page of what the build is doing now ('' when it isn't building) */
  function buildPage(ch) {
    const b = (ch && ch.build) || {};
    if (b.state !== 'running') return '';
    const on = (b.order || []).find(k => ((b.steps || {})[k] || {}).state === 'running');
    return on ? BUILD_PAGE[on] || '' : '';
  }

  function firstOpen(ch) {
    const p = ch.progress || {};
    const s = STEPS.find(x => !p[x.id]);
    return s ? s.id : 'launch';
  }
  function setStep(id, push = true) {
    W.step = id;
    W.follow = false;
    if (push) history.replaceState(null, '', `#/avatars/c/${enc(cid)}?s=${enc(id)}`);
    drawNav(); drawPanel();
    panel.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }

  // ── everything at once: the bar over the steps ──
  /** what the steps running now are doing, from their own tasks' last lines */
  function liveLine(ch, b) {
    const tasks = ch.tasks || {};
    const of = k => k === 'thumbs' ? Object.keys(tasks).find(n => n.startsWith('thumbs:') && tasks[n].state === 'running')
      : k === 'avatar' && (tasks.banner || {}).state === 'running' ? 'banner' : k;
    return (b.order || []).filter(k => ((b.steps || {})[k] || {}).state === 'running')
      .map(k => { const t = tasks[of(k)]; return t && t.state === 'running' && t.line ? `${(b.labels || {})[k] || k}: ${t.line}` : ''; })
      .filter(Boolean).join(' · ');
  }
  function drawBuild() {
    const ch = W.ch, b = ch.build || {}, p = ch.progress || {};
    const t = taskOf(ch, 'build');
    const left = STEPS.filter(s => !p[s.id] && s.id !== 'launch').length;
    if (!b.state) {
      // a channel started step by step can still finish the rest in one go
      bar.innerHTML = left > 1 && !anyRunning(ch) ? `<div class="chx-bmini"><span class="subtle">${left} steps to go.</span>
        <button type="button" class="btn sm" data-a="build">${icon('sparkles', 15)}<span>Do the rest at once</span></button></div>` : '';
      return;
    }
    const order = b.order || [], steps = b.steps || {};
    const done = order.filter(k => ['done', 'skipped', 'error'].includes((steps[k] || {}).state)).length;
    const runningNow = b.state === 'running';
    const hideKey = `chx-build-hide-${cid}-${b.runs || 1}`;
    let hidden = false;
    try { hidden = localStorage.getItem(hideKey) === '1'; } catch { /* storage off: shown */ }
    if (!runningNow && hidden) { bar.innerHTML = ''; return; }
    const secs = ((b.ended || Date.now() / 1000) - (b.started || Date.now() / 1000));
    const cost = runningNow ? Math.max(0, (ch.spent || 0) - (b.spent_before || 0)) : (b.cost ?? Math.max(0, (ch.spent || 0) - (b.spent_before || 0)));
    const need = order.filter(k => ['skipped', 'error'].includes((steps[k] || {}).state));
    const chip = k => {
      const s = steps[k] || {}, st = s.state || 'waiting';
      const ic = st === 'running' ? '<span class="spinner" aria-hidden="true"></span>' : st === 'done' ? icon('check', 13) : st === 'error' ? icon('alert', 13) : st === 'skipped' ? icon('minus', 13) : '<i class="dot"></i>';
      return `<button type="button" class="chx-bchip ${st}" data-bgo="${esc(BUILD_PAGE[k] || 'research')}" title="${esc((b.labels || {})[k] || k)}${s.note ? ' — ' + esc(s.note) : ''}">${ic}<span>${esc((b.labels || {})[k] || k)}</span></button>`;
    };
    const head = runningNow ? `<span class="spinner"></span><b>Building your channel</b><span class="subtle mono">${done}/${order.length}</span>`
      : b.state === 'done' ? `${icon('check', 18)}<b>Your channel is ready</b>`
      : b.state === 'attention' ? `${icon('alert', 18)}<b>Built — ${need.length === 1 ? 'one step needs' : `${need.length} steps need`} you</b>`
      : `${icon('alert', 18)}<b>${b.state === 'error' ? 'The build stopped' : 'Stopped'}</b>`;
    const line = runningNow ? (liveLine(ch, b) || (t && t.line) || '') : b.state === 'done' || b.state === 'attention'
      ? `Built in ${ago(secs)} for ${fmt.usd(cost)}. Everything below is editable — a host, photo, voice or style change reaches the videos at once.`
      : (b.note || (t && t.error) || ((steps[need[0]] || {}).note) || 'Every finished step is kept. Continue to do only what is missing.');
    // the first video's thumbnails, once there are some
    const vids = ((ch.plan || {}).videos || []);
    const v1 = vids.find(v => v.state === 'planned') || vids[0];
    const tv = v1 ? thumbVariants((ch.thumbs || {})[v1.key]) : [];
    const pk = v1 ? (((ch.thumbs || {})[v1.key] || {}).pick || 0) : 0;
    bar.innerHTML = `<div class="card chx-bcard ${esc(b.state)}">
      <div class="chx-bhead">${head}<span class="spacer"></span>
        ${runningNow ? `<span class="subtle">${esc(ago(secs))} · ${fmt.usd(cost)}</span><button type="button" class="btn ghost sm" data-a="bstop" ${b.stop ? 'disabled' : ''}>${icon('stop', 14)}<span>${b.stop ? 'Stopping…' : 'Stop'}</span></button>`
          : `${b.state === 'stopped' || b.state === 'error' || need.length ? `<button type="button" class="btn sm${b.state === 'stopped' || b.state === 'error' ? ' primary' : ''}" data-a="build">${icon('refresh', 14)}<span>${b.state === 'stopped' || b.state === 'error' ? 'Continue' : 'Try the missing steps again'}</span></button>` : ''}
             <button type="button" class="btn ghost icon sm" data-a="bhide" aria-label="Hide">${icon('x', 15)}</button>`}
      </div>
      ${runningNow ? `<span class="progress chx-bprog" style="--p:${(done / Math.max(1, order.length)).toFixed(2)}"><i></i></span>` : ''}
      <div class="chx-bchips">${order.map(chip).join('')}</div>
      <p class="chx-bline subtle">${esc(line)}</p>
      ${!runningNow && tv.length ? `<div class="chx-bthumbs"><span class="overline">Video 1 · ${esc(v1.title)}</span>
        <div class="chx-bthumbs-row">${tv.map((x, i) => `<button type="button" class="chx-bthumb${i === pk ? ' on' : ''}" data-bgo="plan" title="${esc(x.words || '')}"><img src="${esc(fileUrl(cid, x.file, x.at))}" alt="Thumbnail ${i + 1}" loading="lazy"></button>`).join('')}</div></div>` : ''}
      ${need.length && !runningNow ? `<ul class="chx-bneed">${need.map(k => `<li>${icon('alert', 13)}<b>${esc((b.labels || {})[k] || k)}</b><span class="subtle">${esc((steps[k] || {}).note || '')}</span><button type="button" class="btn ghost xs" data-bgo="${esc(BUILD_PAGE[k] || 'research')}">Go there</button></li>`).join('')}</ul>` : ''}
    </div>`;
  }
  bar.addEventListener('click', async e => {
    const g = e.target.closest('[data-bgo]');
    if (g) { setStep(g.dataset.bgo); return; }
    if (e.target.closest('[data-a=build]')) { W.follow = true; run('build', { make_first: !!((W.ch.build || {}).make_first) }); return; }
    if (e.target.closest('[data-a=bstop]')) { try { await save('/build/stop', {}); ui.toast('Stopping after the steps now running', { kind: 'info' }); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
    if (e.target.closest('[data-a=bhide]')) { try { localStorage.setItem(`chx-build-hide-${cid}-${(W.ch.build || {}).runs || 1}`, '1'); } catch { /* not kept */ } bar.innerHTML = ''; }
  });
  function drawHead() {
    const ch = W.ch, av = ch.avatar || {};
    const src = ch.source || {};
    head.innerHTML = `
      <a class="btn ghost sm chx-back" href="#/avatars">${icon('arrow-left', 16)}<span>Channels</span></a>
      <span class="chx-ph">${av.profile ? `<img src="${esc(fileUrl(cid, av.profile, av.pick + '-' + (ch.updated || '')))}" alt="">` : src.avatar ? `<img src="${esc(src.avatar)}" alt="" class="dim" referrerpolicy="no-referrer">` : icon('avatar', 22)}</span>
      <div class="chx-title"><h1 class="truncate">${esc(ch.name)}</h1>
        <p class="subtle truncate">${badgeLang(ch.language)} ${ch.mode === 'new' ? 'A new channel' : `From <b>${esc(src.title || src.input || 'a channel')}</b>`}${ch.spent ? ` · spent ${fmt.usd(ch.spent)}` : ''}</p></div>
      <span class="spacer"></span>
      <button type="button" class="btn ghost icon sm chx-menu" aria-label="More">${icon('more', 18)}</button>`;
    $('.chx-menu', head).addEventListener('click', e => ui.menu(e.currentTarget, [
      { label: 'Copy the folder’s path', icon: 'folder', onClick: () => copyText(`~/.frontier/channels/${cid}`) },
      { label: 'Put this channel aside', icon: 'trash', danger: true, onClick: async () => {
        if (!(await ui.confirm({ title: 'Put this channel aside?', text: 'It leaves your list (kept in ~/.frontier/channels/_deleted). Its style and presenter stay.', ok: 'Put aside', danger: true }))) return;
        try { await api(A(cid), { method: 'DELETE' }); router.go('/avatars'); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
      } },
    ]));
  }
  function drawNav() {
    const p = W.ch.progress || {};
    const b = W.ch.build || {}, bsteps = b.state === 'running' ? (b.steps || {}) : {};
    nav.innerHTML = STEPS.map((s, i) => {
      const t = s.id === 'avatar' ? taskOf(W.ch, 'avatar') : taskOf(W.ch, s.id);
      const run = (t && t.state === 'running') || Object.entries(bsteps).some(([k, v]) => BUILD_PAGE[k] === s.id && v.state === 'running');
      const err = t && t.state === 'error';
      return `<button type="button" class="chx-step${s.id === W.step ? ' on' : ''}${p[s.id] ? ' done' : ''}" data-s="${s.id}" aria-current="${s.id === W.step ? 'step' : 'false'}">
        <span class="chx-num">${run ? '<span class="spinner" aria-hidden="true"></span>' : p[s.id] ? icon('check', 14) : err ? icon('alert', 14) : i + 1}</span>
        <span class="chx-step-t"><b>${esc(s.label)}</b><small>${esc(run ? 'working…' : err ? 'needs another try' : s.hint)}</small></span></button>`;
    }).join('');
  }
  nav.addEventListener('click', e => { const b = e.target.closest('.chx-step'); if (b) setStep(b.dataset.s); });

  // ── tasks: start one, show it, follow it ──
  async function run(task, body = {}, { quiet = false } = {}) {
    try {
      const d = await api(A(cid, `/run/${task}`), { body });
      W.ch = d.channel;
      redraw(true);
      schedule(800);
    } catch (e) { if (!quiet) ui.toast(e.message, { kind: 'err' }); }
  }
  function taskBox(name, { title = 'Working…', estimate = '' } = {}) {
    const t = taskOf(W.ch, name);
    if (!t) return '';
    if (t.state === 'running') {
      return `<div class="chx-task run" data-task="${esc(name)}"><span class="spinner"></span><div><b>${esc(title)}</b><p class="chx-task-line">${esc(t.line || '')}</p>${estimate ? `<p class="subtle">${esc(estimate)}</p>` : ''}</div></div>`;
    }
    if (t.state === 'error') {
      return `<div class="callout err chx-task" data-task="${esc(name)}">${icon('alert', 18)}<div class="callout-body"><b>That didn’t work</b><p>${esc(t.error || 'Unknown error')}</p></div></div>`;
    }
    return '';
  }
  function schedule(ms = 2500) {
    clearTimeout(W.timer);
    if (W.destroyed) return;
    W.timer = setTimeout(refresh, ms);
  }
  async function refresh() {
    if (W.destroyed || !root.isConnected) return;
    let ch;
    try { ch = await fetchCh(); } catch { schedule(6000); return; }
    W.ch = ch;
    redraw(false);
    if (anyRunning(ch) || W.prod) schedule(anyRunning(ch) ? 2500 : 5000);
  }
  function sigs(ch) {
    const t = Object.entries(ch.tasks || {}).map(([k, v]) => `${k}:${v.state}`).sort().join('|');
    const b = ch.build || {};
    const bs = `${b.state || ''}:${b.stop ? 1 : 0}:` + Object.entries(b.steps || {}).map(([k, v]) => `${k}=${v.state}`).join(',');
    return { big: `${t}#${JSON.stringify(ch.progress)}#${ch.updated_by_page || ''}#${bs}`, line: Object.entries(ch.tasks || {}).map(([k, v]) => `${k}:${v.line}`).join('|') };
  }
  function editing() {
    const a = document.activeElement;
    return !!(a && panel.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && a.type !== 'checkbox' && a.type !== 'radio');
  }
  function redraw(force) {
    const s = sigs(W.ch);
    if (force || s.big !== W.sig) {
      W.sig = s.big; W.lineSig = s.line;
      const on = W.follow ? buildPage(W.ch) : '';
      if (on && on !== W.step && !editing()) {
        W.step = on;
        history.replaceState(null, '', `#/avatars/c/${enc(cid)}`);
      }
      drawHead(); drawBuild(); drawNav();
      if (force || !editing()) drawPanel();
      return;
    }
    if (s.line !== W.lineSig) {
      W.lineSig = s.line;
      for (const el of $$('.chx-task.run', panel)) {
        const t = taskOf(W.ch, el.dataset.task);
        const ln = $('.chx-task-line', el);
        if (t && ln) ln.textContent = t.line || '';
      }
      const bl = $('.chx-bcard.running .chx-bline', bar), bt = taskOf(W.ch, 'build');
      if (bl) bl.textContent = liveLine(W.ch, W.ch.build || {}) || (bt && bt.line) || '';
    }
  }
  async function save(path, body, method = 'POST') {
    const d = await api(A(cid, path), { method, body });
    W.ch = d.channel;
    redraw(true);
    return d;
  }

  // ── the panels ──
  function drawPanel() {
    const s = STEPS.find(x => x.id === W.step) || STEPS[0];
    const i = STEPS.indexOf(s);
    const el = h(`<div class="chx-pane" data-step="${s.id}">
      <div class="chx-pane-head"><span class="chx-pane-n mono">${i + 1}/${STEPS.length}</span><h2>${esc(s.label)}</h2></div>
      <div class="chx-pane-body"></div>
      <div class="chx-pane-foot">${i > 0 ? `<button type="button" class="btn ghost" data-go="${STEPS[i - 1].id}">${icon('arrow-left', 16)}<span>${esc(STEPS[i - 1].label)}</span></button>` : '<span></span>'}
        ${i < STEPS.length - 1 ? `<button type="button" class="btn${(W.ch.progress || {})[s.id] ? ' primary' : ''}" data-go="${STEPS[i + 1].id}"><span>Next: ${esc(STEPS[i + 1].label)}</span>${icon('arrow-right', 16)}</button>` : ''}</div>
    </div>`);
    const b = $('.chx-pane-body', el);
    try { PANELS[s.id](b); } catch (e) { console.error(e); b.replaceChildren(errBox(e)); }
    el.addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g) setStep(g.dataset.go); });
    panel.replaceChildren(el);
  }
  const need = (ok, text, go) => ok ? '' : `<div class="callout info">${icon('info', 18)}<div class="callout-body"><p>${esc(text)}</p>${go ? `<p class="fix"><button type="button" class="btn sm" data-go="${go}">Go there</button></p>` : ''}</div></div>`;

  const PANELS = {
    // 1 ─ SOURCE
    research(b) {
      const ch = W.ch, src = ch.source || {};
      const box = taskBox('research', { title: ch.mode === 'new' ? 'Reading the reference channels…' : 'Reading the channel…', estimate: 'About a minute: every video and its views, the best thumbnails, what is said in the top videos.' });
      const done = (ch.progress || {}).research;
      if (!done) {
        b.innerHTML = box || `<p>Frontier reads the channel on YouTube: every video with its views, the most popular and the newest, thumbnails, what is said in the top three, and avatarchannels.com’s analysis of what it sells.</p>
          <button type="button" class="btn primary" data-a="go">${icon('search', 16)}<span>Read it</span></button>`;
        if (box && taskOf(ch, 'research').state === 'error') b.insertAdjacentHTML('beforeend', `<button type="button" class="btn" data-a="go">${icon('refresh', 16)}<span>Try again</span></button>`);
        b.querySelector('[data-a=go]')?.addEventListener('click', () => run('research'));
        return;
      }
      const srcs = ch.mode === 'new' ? (src.refs || []) : [src];
      b.innerHTML = (box || '') + (ch.mode === 'new' ? `<div class="chx-idea"><span class="overline">Your idea</span><p>${esc(ch.idea || '')}</p></div>` : '')
        + srcs.map((s, k) => sourceCard(s, ch.mode === 'new' ? `source/${s.dir}` : 'source', k)).join('')
        + `<div class="chx-actions"><button type="button" class="btn ghost sm" data-a="again">${icon('refresh', 15)}<span>Read again</span></button></div>`;
      $('[data-a=again]', b).addEventListener('click', () => run('research'));
    },
    // 2 ─ HOST
    personas(b) {
      const ch = W.ch, P = ch.persona || {};
      const box = taskBox('personas', { title: 'Creating three hosts…', estimate: 'About a minute.' });
      const done = (ch.progress || {}).research;
      if (!done) { b.innerHTML = need(false, 'First read the source channel.', 'research'); return; }
      const props = P.proposals || [], data = P.data || null;
      b.innerHTML = `${box}
        ${props.length ? `<div class="chx-hosts">${props.map((p, k) => hostCard(p, k, data)).join('')}</div>` : (box ? '' : `<p>Three new hosts native to the ${esc(ch.language)}-speaking market — the same kind of person that makes the original work, with a name, a channel name, a story and an About text.</p>`)}
        <div class="chx-row">
          <input class="input chx-note" placeholder="${props.length ? 'Something to change? e.g. “a woman”, “younger”, “from Vienna”' : 'Anything they must be? (optional)'}" maxlength="600">
          <button type="button" class="btn${props.length ? '' : ' primary'}" data-a="make" ${running(ch, 'personas') ? 'disabled' : ''}>${icon('sparkles', 15)}<span>${props.length ? 'Three new hosts' : 'Create three hosts'}</span></button>
        </div>
        ${data ? hostForm(data, ch) : ''}`;
      $('[data-a=make]', b).addEventListener('click', () => run('personas', { note: $('.chx-note', b).value }));
      b.addEventListener('click', async e => {
        const u = e.target.closest('[data-use]');
        if (u) {
          const p = props[+u.dataset.use];
          try { await save('/persona', { data: p }); ui.toast(`${p.host_name} is the host`, { kind: 'ok', description: p.channel_name }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        }
      });
      const f = $('.chx-hostform', b);
      if (f) {
        f.addEventListener('submit', async e => {
          e.preventDefault();
          const fd = new FormData(f), d = {};
          for (const [k, v] of fd.entries()) d[k] = v;
          d.catchphrases = String(d.catchphrases || '').split('\n');
          d.keywords = String(d.keywords || '').split(',').map(x => x.trim()).filter(Boolean);
          d.one_line = data.one_line; d.why = data.why;
          try { await save('/persona', { data: d }); ui.toast('Saved', { kind: 'ok', timeout: 1500 }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        });
        const ab = $('textarea[name=about]', f), ac = $('.chx-count', f);
        if (ab && ac) { const upd = () => { ac.textContent = `${ab.value.length} characters`; }; ab.addEventListener('input', upd); upd(); }
      }
    },
    // 3 ─ PHOTO
    avatar(b) {
      const ch = W.ch, av = ch.avatar || {}, p = (ch.persona || {}).data;
      if (!p) { b.innerHTML = need(false, 'First pick the host.', 'personas'); return; }
      const vs = av.variants || [];
      const box = taskBox('avatar', { title: `Drawing ${p.host_name}…`, estimate: 'A few minutes · about $0.01–0.05 a photo.' });
      b.innerHTML = `${box}
        ${av.stale ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><p>The host’s look changed since these photos — draw new ones, or keep one if it still fits.</p></div></div>` : ''}
        ${W.caps.images === false ? `<div class="callout warn">${icon('key', 18)}<div class="callout-body"><b>No image service</b><p><a class="link" href="#/models">Add a kie.ai or WaveSpeed key in Models &amp; Keys</a>.</p></div></div>` : ''}
        ${vs.length ? `<div class="chx-photos">${vs.map((v, k) => `<figure class="chx-photo${av.pick === k && av.library_id ? ' on' : ''}">
          <img src="${esc(fileUrl(cid, v.file, v.at))}" alt="Photo ${k + 1}" loading="lazy">
          <figcaption><button type="button" class="btn ${av.pick === k && av.library_id ? 'primary' : ''} sm" data-pick="${k}">${av.pick === k && av.library_id ? `${icon('check', 14)}<span>The host</span>` : 'Use this photo'}</button>
          <a class="btn ghost sm icon" href="${esc(fileUrl(cid, v.file))}" target="_blank" rel="noopener" aria-label="Full size">${icon('maximize', 15)}</a></figcaption></figure>`).join('')}</div>`
          : (box ? '' : `<p>Two photographs of ${esc(p.host_name)} in ${esc((p.setting || 'their place').split(',')[0])}, wide (16:9) like the channel’s videos. The one you pick becomes the presenter of every video, the profile picture and the banner.</p>`)}
        <div class="chx-row">
          <input class="input chx-change" placeholder="${vs.length ? 'Change something? e.g. “glasses”, “a bit older”, “brighter kitchen”' : 'Anything to add? (optional)'}" maxlength="400">
          <button type="button" class="btn${vs.length ? '' : ' primary'}" data-a="draw" ${running(ch, 'avatar') ? 'disabled' : ''}>${icon('image', 15)}<span>${vs.length ? 'Draw two more' : 'Draw two photos'}</span></button>
        </div>
        ${av.library_id ? `<div class="chx-assets">
          <figure class="chx-asset"><img class="round" src="${esc(fileUrl(cid, av.profile, av.pick + '' + ch.updated))}" alt="Profile picture"><figcaption><b>Profile picture</b><a class="link" href="${esc(fileUrl(cid, av.profile))}" download="profile.jpg">Download</a></figcaption></figure>
          ${av.banner ? `<figure class="chx-asset wide"><img src="${esc(fileUrl(cid, av.banner, (av.banner_at || av.pick) + '' + ch.updated))}" alt="Banner">
            ${av.banner_phone ? `<span class="chx-phone" title="What a phone shows"><img src="${esc(fileUrl(cid, av.banner_phone, (av.banner_at || '') + '' + ch.updated))}" alt="Banner on a phone"><small class="subtle">on a phone</small></span>` : ''}
            <figcaption><b>Channel banner</b> <span class="subtle">2560 × 1440</span><a class="link" href="${esc(fileUrl(cid, av.banner))}" download="banner.jpg">Download</a>
            <button type="button" class="btn ghost xs" data-a="banner" ${running(ch, 'banner') ? 'disabled' : ''}>${icon('refresh', 13)}<span>Redraw</span></button></figcaption></figure>` : ''}
          ${taskBox('banner', { title: 'Drawing the banner…', estimate: 'About a minute: the host in their world, wide; the words set exactly where a phone shows them.' })}
          <p class="subtle chx-assets-note">${icon('check', 14)} ${esc(p.host_name)} is in your <a class="link" href="#/avatars?tab=presenters">presenters</a> — every video of this channel speaks with this face.</p>
          ${engineRow(av, W.caps)}
        </div>` : ''}`;
      $('[data-a=draw]', b).addEventListener('click', () => run('avatar', { n: 2, change: $('.chx-change', b).value }));
      $('[data-a=banner]', b)?.addEventListener('click', () => run('banner'));
      b.addEventListener('click', async e => {
        const en = e.target.closest('[data-engine]');
        if (en) {
          en.classList.add('loading'); en.disabled = true;
          try {
            await save('/avatar/engine', { engine: en.dataset.engine });
            const E = W.caps.heygen_engines || {}, pick = en.dataset.engine || E.default || 'iii';
            ui.toast(`${p.host_name} speaks with ${String((E[pick] || {}).label || 'HeyGen').replace('HeyGen ', '')}`, { kind: 'ok', timeout: 2000 });
          } catch (er) { ui.toast(er.message, { kind: 'err' }); en.classList.remove('loading'); en.disabled = false; }
          return;
        }
        const pk = e.target.closest('[data-pick]');
        if (!pk) return;
        pk.classList.add('loading'); pk.disabled = true;
        try { await save('/avatar/pick', { k: +pk.dataset.pick }); ui.toast(`${p.host_name} is set`, { kind: 'ok', description: 'Profile picture and banner made' }); }
        catch (er) { ui.toast(er.message, { kind: 'err' }); pk.classList.remove('loading'); pk.disabled = false; }
      });
    },
    // 4 ─ STYLE
    style(b) {
      const ch = W.ch, S = ch.style || {}, prop = S.proposal, theirs = S.their_look || {};
      if (!(ch.progress || {}).research) { b.innerHTML = need(false, 'First read the source channel.', 'research'); return; }
      const box = taskBox('style', { title: 'Studying their videos and designing yours…', estimate: W.caps.watch ? 'About two minutes — a video model watches their top video.' : 'About a minute.' });
      if (!prop) {
        b.innerHTML = `${box}${box ? '' : `<p>Frontier looks at their thumbnails${W.caps.watch ? ' and watches their most popular video' : ''}, works out how their videos are made, and designs your channel’s look — you approve it before anything is made.</p>`}
          ${need((ch.progress || {}).personas, 'Tip: pick the host first — the style is designed around them.', 'personas')}
          <div class="chx-row"><input class="input chx-note" placeholder="Anything it must have? e.g. “3D animations of the swing”" maxlength="600">
          <button type="button" class="btn primary" data-a="go" ${running(ch, 'style') ? 'disabled' : ''}>${icon('palette', 15)}<span>Study their style</span></button></div>`;
        $('[data-a=go]', b).addEventListener('click', () => run('style', { note: $('.chx-note', b).value }));
        return;
      }
      const approved = !!(S.name && S.approved && ch.style_exists);
      const pal = (prop.palette || []).map(c => `<span class="chx-sw" style="background:${esc(c)}" title="${esc(c)}"></span>`).join('');
      b.innerHTML = `${box}
        <div class="chx-cols">
          <div class="card chx-col"><span class="overline">Their videos</span><p>${esc(theirs.summary || '')}</p>
            <dl class="chx-dl">${[['Host on screen', theirs.presenter], ['Pictures', theirs.broll], ['Graphics', theirs.graphics], ['3D / animation', theirs.animation_3d], ['Thumbnails', theirs.thumbnails], ['Pace', theirs.pace]].filter(x => x[1]).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
            ${S.watched ? '<p class="subtle">A video model watched their top video for this.</p>' : ''}</div>
          <div class="card chx-col ours"><span class="overline">Your style · ${esc(prop.name || '')}</span><p class="chx-pitch">${esc(prop.pitch || '')}</p>
            <ul class="chd-list">${(prop.points || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
            <div class="chx-styleline">${pal}<span class="subtle">${esc(prop.title_font || '')} · host ${esc(String(prop.presenter_per_min || 18))} s of every minute${prop.music ? ' · ' + esc(prop.music) : ''}</span></div>
            ${prop.threed ? `<div class="callout ${ch.gpu ? 'info' : 'warn'}">${icon('cube', 18)}<div class="callout-body"><b>3D scenes</b><p>${esc(prop.threed_why || '')}${(prop.threed_ideas || []).length ? ' — ' + esc(prop.threed_ideas.join(' · ')) : ''}</p>${ch.gpu ? '' : '<p>This computer has no graphics card Frontier can use for 3D — the style is made without the 3D scenes.</p>'}</div></div>` : ''}
            ${prop.thumbnail ? `<p class="subtle"><b>Thumbnails:</b> ${esc(prop.thumbnail)}</p>` : ''}
          </div>
        </div>
        ${approved ? `<div class="callout ok-ish">${icon('check', 18)}<div class="callout-body"><b>Style created — ${esc(ch.name)}</b><p>It is in your <a class="link" href="#/styles">Styles</a> library and every video of this channel uses it. Changes to the host, voice or writing reach it automatically.</p></div></div>` : ''}
        <div class="chx-row">
          <input class="input chx-note" placeholder="Change it? e.g. “more real footage”, “add 3D animations”, “warmer colours”" maxlength="600">
          <button type="button" class="btn" data-a="again" ${running(ch, 'style') ? 'disabled' : ''}>${icon('refresh', 15)}<span>Design again</span></button>
          ${approved ? '' : `<button type="button" class="btn primary" data-a="ok" ${(ch.progress || {}).personas ? '' : 'disabled title="Pick the host first"'}>${icon('check', 15)}<span>Use this style</span></button>`}
        </div>`;
      $('[data-a=again]', b).addEventListener('click', () => run('style', { note: $('.chx-note', b).value }));
      $('[data-a=ok]', b)?.addEventListener('click', async e => {
        e.currentTarget.classList.add('loading');
        try { await save('/style/approve', {}); ui.toast('Style created', { kind: 'ok', description: `${W.ch.name} — in your Styles library` }); } catch (er) { ui.toast(er.message, { kind: 'err' }); e.target.closest('button')?.classList.remove('loading'); }
      });
    },
    // 5 ─ VOICE
    voice(b) {
      const ch = W.ch, p = (ch.persona || {}).data, av = ch.avatar || {};
      if (!p) { b.innerHTML = need(false, 'First pick the host.', 'personas'); return; }
      const picked = ch.voice || {};
      // Robin 2026-10-14: the host's photo beside the voices, so you can picture them speaking with each one
      const photo = av.photo || ((av.variants || [])[0] || {}).file || '';
      const idle = picked.voice_id ? `Speaks with ${picked.name || picked.voice_id}` : 'Press play to hear a voice';
      b.innerHTML = `<p>Voices in ${esc(ch.language)} that fit ${esc(p.host_name)} <span class="subtle">(${esc(p.voice || '')})</span>. Play a few, keep one.</p>
        <div class="chx-vwrap">
          <figure class="chx-vhost">${photo ? `<img src="${esc(fileUrl(cid, photo, (av.pick ?? '') + '' + ch.updated))}" alt="${esc(p.host_name)}">`
            : `<span class="chx-vhost-ph">${icon('avatar', 36)}<small>Draw ${esc(p.host_name)}’s photo in step 3 to see them here.</small></span>`}
            <figcaption><span class="chx-vwho"><b class="truncate">${esc(p.host_name)}</b><span class="chx-vnow subtle truncate">${esc(idle)}</span></span>
              <span class="chx-eq" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span></figcaption>
          </figure>
          <div class="chx-vlist">
            ${picked.voice_id ? `<div class="chx-picked">${icon('voice', 16)}<b>${esc(picked.name || picked.voice_id)}</b><span class="subtle">· ${esc(picked.provider)}</span></div>` : ''}
            <div class="chx-voices"><div class="sk-lines">${'<div class="skeleton sk-line"></div>'.repeat(4)}</div></div>
          </div>
        </div>`;
      const list = $('.chx-voices', b), host = $('.chx-vhost', b), now = $('.chx-vnow', b);
      api(A(cid, '/voices')).then(d => {
        if (!d.voices || !d.voices.length) {
          list.innerHTML = `<div class="callout warn">${icon('key', 18)}<div class="callout-body"><b>No ${esc(ch.language)} voices found</b><p>${d.errors && d.errors.length ? esc(d.errors.join(' · ')) : 'Add an ElevenLabs or ai33 key in Models & Keys.'}</p><p class="fix"><a class="btn sm" href="#/models">Models &amp; Keys</a></p></div></div>`;
          return;
        }
        list.innerHTML = d.voices.map((v, k) => `<div class="row chx-voice${picked.voice_id === v.id ? ' on' : ''}">
          <button type="button" class="btn icon round sm chx-play" data-k="${k}" aria-label="Play ${esc(v.name)}">${icon('play', 14)}</button>
          <div class="row-main"><div class="row-title">${esc(v.name)} <span class="subtle">· ${esc(v.provider_label || v.provider)}</span></div>
            <div class="row-meta">${esc([v.gender, v.age, v.accent].filter(Boolean).join(' · '))}${v.description ? ' — ' + esc(v.description) : ''}</div></div>
          <div class="row-side"><button type="button" class="btn sm${picked.voice_id === v.id ? ' primary' : ''}" data-use="${k}">${picked.voice_id === v.id ? 'Picked' : 'Use'}</button></div></div>`).join('');
        let audio = null, cur = null;
        const speaking = (v, btn, on) => {
          host.classList.toggle('speaking', on);
          now.textContent = on ? `${v.name} speaking…` : idle;
          btn.innerHTML = icon(on ? 'pause' : 'play', 14);
          btn.setAttribute('aria-label', `${on ? 'Stop' : 'Play'} ${v.name}`);
        };
        const stop = () => {
          if (audio) { const a = audio; audio = null; a.pause(); }
          if (cur) { speaking(cur.v, cur.btn, false); cur = null; }
        };
        list.addEventListener('click', async e => {
          const pl = e.target.closest('.chx-play');
          if (pl) {
            const v = d.voices[+pl.dataset.k], was = audio && audio._k;
            stop();
            if (was === pl.dataset.k) return;
            const a = new Audio(v.preview); a._k = pl.dataset.k;
            a.addEventListener('ended', () => { if (audio === a) stop(); });
            audio = a; cur = { v, btn: pl };
            speaking(v, pl, true);
            a.play().catch(() => { if (audio === a) stop(); ui.toast('That sample would not play', { kind: 'warn' }); });
            return;
          }
          const u = e.target.closest('[data-use]');
          if (u) {
            const v = d.voices[+u.dataset.use];
            try { await save('/voice', { provider: v.provider, voice_id: v.id, name: v.name, gender: v.gender, preview: v.preview }); ui.toast(`${v.name} speaks for ${p.host_name}`, { kind: 'ok' }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
          }
        });
      }).catch(e => list.replaceChildren(errBox(e)));
    },
    // 6 ─ WRITING
    craft(b) {
      const ch = W.ch, c = ch.craft || {};
      if (!(ch.progress || {}).research) { b.innerHTML = need(false, 'First read the source channel.', 'research'); return; }
      // Robin 2026-10-14: opening Writing starts it, no button to press — once, and never again after a failure
      if (!c.text && !taskOf(ch, 'craft') && !W.autoRan.craft) { W.autoRan.craft = true; run('craft', {}, { quiet: true }); }
      const box = taskBox('craft', { title: 'Reading how they write…', estimate: 'About a minute.' });
      b.innerHTML = `${box}
        ${c.text ? '' : (box ? '' : `<p>Frontier reads what is said in their most-watched videos and writes down HOW they are written — the hook, the shape, the voice, where the product comes in. Every script of your channel follows it.</p>`)}
        ${c.text ? `${c.summary ? `<p class="chx-pitch">${esc(c.summary)}</p>` : ''}
          <textarea class="textarea chx-craft" rows="18" spellcheck="false" maxlength="12000">${esc(c.text)}</textarea>
          <div class="chx-row"><button type="button" class="btn primary" data-a="save">${icon('check', 15)}<span>Save</span></button>
          <button type="button" class="btn ghost" data-a="go" ${running(ch, 'craft') ? 'disabled' : ''}>${icon('refresh', 15)}<span>Read again</span></button></div>`
        : running(ch, 'craft') ? '' : `<button type="button" class="btn primary" data-a="go">${icon('edit', 15)}<span>${taskOf(ch, 'craft') ? 'Try again' : 'Learn how they write'}</span></button>
          ${taskOf(ch, 'craft') ? `<label class="field"><span class="field-label">Or write the notes yourself</span>
            <textarea class="textarea chx-craft" rows="10" spellcheck="false" maxlength="12000" placeholder="How a video of this channel is written: the hook in the first 30 seconds, the shape, the host’s voice, where the product comes in, how it ends."></textarea></label>
            <div class="chx-row"><button type="button" class="btn" data-a="save">${icon('check', 15)}<span>Save</span></button></div>` : ''}`}`;
      $('[data-a=go]', b)?.addEventListener('click', () => run('craft'));
      $('[data-a=save]', b)?.addEventListener('click', async () => {
        try { await save('/craft', { text: $('.chx-craft', b).value }, 'PUT'); ui.toast('Saved — the next script follows it', { kind: 'ok', timeout: 1800 }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
      });
    },
    // 7 ─ FIRST VIDEOS
    plan(b) {
      const wireOwn = () => {
        const inp = $('.chx-own-t', b), btn = $('[data-a=own]', b);
        const add = () => {
          const t = inp.value.trim();
          if (t.length < 4) { ui.toast('Write the title first', { kind: 'warn' }); inp.focus(); return; }
          run('one', { title: t });
        };
        btn?.addEventListener('click', add);
        inp?.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
        $$('[data-viral]', b).forEach(x => x.addEventListener('click', () => run('one', { based_on: x.dataset.viral })));
      };
      const ch = W.ch, vids = (ch.plan || {}).videos || [];
      if (!(ch.progress || {}).research) { b.innerHTML = need(false, 'First read the source channel.', 'research'); return; }
      const box = taskBox('plan', { title: 'Planning the videos…', estimate: ch.mode === 'new' ? 'One or two minutes: what went viral in your topic first, then the plan.' : 'About a minute.' })
        + taskBox('one', { title: 'Planning the video…', estimate: 'Under a minute.' });
      const ready = (ch.progress || {}).style && (ch.avatar || {}).library_id;
      const viral = ((ch.topic || {}).viral || []).slice(0, 12);
      const usedIds = new Set(vids.map(v => v.based_on).filter(Boolean));
      // Robin 2026-10-14: "give the option to pick your own title"
      const own = `<div class="chx-row chx-own"><input class="input chx-own-t" placeholder="Your own title — e.g. “The Last Gift You Can Give an Old Dog”" maxlength="160" aria-label="Your own title">
        <button type="button" class="btn" data-a="own" ${running(ch, 'one') ? 'disabled' : ''}>${icon('plus', 15)}<span>Add to the plan</span></button></div>`;
      const viralList = viral.length ? `<details class="card chx-viral"${vids.length ? '' : ' open'}><summary>${icon('chevron-right', 14)}<span class="overline">What went viral in your topic · ${viral.length}</span><span class="subtle chx-viral-topic">${esc((ch.topic || {}).topic || '')}</span></summary>
        <ul>${viral.map(r => `<li><img src="${esc(srcThumb(ch, r.id))}" alt="" loading="lazy"><span class="chx-viral-t"><a class="link" href="https://www.youtube.com/watch?v=${enc(r.id)}" target="_blank" rel="noopener">${esc(r.title)}</a>
          <small class="subtle">${views(r.views)} views${r.outlier ? ` · ${esc(String(r.outlier))}× their usual` : ''}${r.channel ? ' · ' + esc(r.channel) : ''}</small></span>
          ${usedIds.has(r.id) ? `<span class="badge">in the plan</span>` : `<button type="button" class="btn ghost xs" data-viral="${esc(r.id)}" ${running(ch, 'one') ? 'disabled' : ''}>${icon('plus', 13)}<span>Plan</span></button>`}</li>`).join('')}</ul></details>` : '';
      const why = !(ch.avatar || {}).library_id ? 'Pick the host’s photo first (step 3).' : !(ch.progress || {}).style ? 'Approve the style first (step 4).' : '';
      if (!vids.length) {
        b.innerHTML = `${box}${box ? '' : `<p>${ch.mode === 'new' ? 'The first five videos: Frontier finds what went viral in your topic on YouTube and builds your videos on it — your example title first, the reference channels’ format for all of them' : 'The first five videos: their most popular videos made for your audience — the biggest hits one to one, the rest adapted'} — each with its hook, beats and the product line.</p>`}
          <button type="button" class="btn primary" data-a="plan" ${running(ch, 'plan') ? 'disabled' : ''}>${icon('film', 15)}<span>Plan the first five videos</span></button>
          ${own}${viralList}`;
        $('[data-a=plan]', b).addEventListener('click', () => run('plan', { n: 5 }));
        wireOwn();
        return;
      }
      const planned = vids.filter(v => v.state === 'planned');
      b.innerHTML = `${box}
        ${ready ? '' : `<div class="callout info">${icon('info', 18)}<div class="callout-body"><p>${esc(why)} Then each video can be made.</p></div></div>`}
        ${own}
        <div class="chx-vids">${vids.map((v, k) => videoCard(v, k, ch, ready)).join('')}</div>
        ${viralList}
        <div class="chx-row">
          <button type="button" class="btn" data-a="more" ${running(ch, 'plan') ? 'disabled' : ''}>${icon('plus', 15)}<span>Plan five more</span></button>
          <span class="spacer"></span>
          ${planned.length > 1 ? `<button type="button" class="btn primary" data-a="all" ${ready ? '' : 'disabled'}>${icon('video', 15)}<span>Make all ${planned.length}</span></button>` : ''}
        </div>`;
      $('[data-a=more]', b).addEventListener('click', () => run('plan', { n: 5, more: true }));
      wireOwn();
      $('[data-a=all]', b)?.addEventListener('click', async () => {
        if (!(await ui.confirm({ title: `Make ${planned.length} videos?`, text: `They go into the queue one after another, each at about its planned length. In the AI-avatar style that is roughly $0.70 a minute plus HeyGen credits.`, ok: `Make ${planned.length}` }))) return;
        for (const v of planned) { const ok = await makeVideo(v, null, true); if (!ok) break; }
      });
      b.addEventListener('click', async e => {
        const card = e.target.closest('.chx-vid');
        if (!card) return;
        const v = vids.find(x => x.key === card.dataset.key);
        if (!v) return;
        const tp = e.target.closest('[data-tpick]'), tv = e.target.closest('[data-tview]');
        if (e.target.closest('[data-a=make]')) { const sel = $('.chx-min', card); makeVideo(v, sel ? +sel.value : null); }
        else if (e.target.closest('[data-a=thumbs]')) run('thumbs', { key: v.key, words: ($('.chx-tw', card)?.value || '').trim() });
        else if (tp) { try { await save(`/thumbs/${enc(v.key)}/pick`, { k: +tp.dataset.tpick }); } catch (er) { ui.toast(er.message, { kind: 'err' }); } }
        else if (tv) openThumb(v, +tv.dataset.tview);
        else if (e.target.closest('[data-a=edit]')) editVideo(v);
        else if (e.target.closest('[data-a=back]')) { try { await save(`/plan/${enc(v.key)}/made`, { state: 'planned' }); } catch (er) { ui.toast(er.message, { kind: 'err' }); } }
        else if (e.target.closest('[data-a=drop]')) {
          if (!(await ui.confirm({ title: 'Take this video out of the plan?', text: v.title, ok: 'Take it out', danger: true }))) return;
          try { await save(`/plan/${enc(v.key)}`, {}, 'DELETE'); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        }
      });
    },
    // 8 ─ PRODUCT
    offer(b) {
      const ch = W.ch, O = ch.offer || {}, pr = O.proposal;
      if (!(ch.progress || {}).research) { b.innerHTML = need(false, 'First read the source channel.', 'research'); return; }
      const box = taskBox('offer', { title: 'Making your offer…', estimate: 'About a minute, then the domains are checked.' });
      const srcs = ch.mode === 'new' ? ((ch.source || {}).refs || []) : [ch.source || {}];
      const theirs = srcs.flatMap(s => ((s.library || {}).offers || []).map(o => ({ ...o, ch: s.title })));
      b.innerHTML = `${box}
        <div class="card chx-theirs"><span class="overline">What ${ch.mode === 'new' ? 'the references sell' : 'they sell'}</span>
          ${theirs.length ? theirs.map(o => `<p><b>${esc(o.name)}</b> <span class="subtle">· ${esc(o.type || '')}${o.price ? ` · ${esc(o.currency || 'USD')} ${esc(String(o.price))}` : ''}${o.pages ? ` · ${o.pages} pages` : ''}${o.platform ? ` · ${esc(String(o.platform).replace(/_/g, ' '))}` : ''}</span>${o.domain ? ` <a class="link" href="https://${esc(o.domain)}" target="_blank" rel="noopener">${esc(o.domain)} ${icon('arrow-up-right', 12)}</a>` : ''}</p>`).join('')
            : '<p class="subtle">Not known — the channel isn’t in the avatarchannels.com library or sells nothing found. Frontier proposes what channels like it sell.</p>'}
        </div>
        ${pr ? offerView(pr, O, ch) : (box ? '' : `<p>Your version of the product, for the ${esc(ch.language)} market: the same kind of book, priced for your viewers, with the lines the host says, the pinned comment, the landing-page copy and free domains.</p>`)}
        <div class="chx-row">
          <input class="input chx-note" placeholder="${pr ? 'Change it? e.g. “cheaper”, “a smaller book”' : 'Anything it must be? (optional)'}" maxlength="600">
          <button type="button" class="btn${pr ? '' : ' primary'}" data-a="go" ${running(ch, 'offer') ? 'disabled' : ''}>${icon(pr ? 'refresh' : 'box', 15)}<span>${pr ? 'Make it again' : 'Make our offer'}</span></button>
        </div>`;
      $('[data-a=go]', b).addEventListener('click', () => run('offer', { note: $('.chx-note', b).value }));
      wireOffer(b, pr, O);
    },
    // 9 ─ LAUNCH
    launch(b) {
      const ch = W.ch;
      b.innerHTML = `<div class="sk-lines">${'<div class="skeleton sk-line"></div>'.repeat(5)}</div>`;
      api(A(cid, '/launch')).then(d => {
        const k = d.kit || {}, p = ch.progress || {}, av = ch.avatar || {}, ap = ch.autopilot || {};
        const made = ((ch.plan || {}).videos || []).filter(v => v.state !== 'planned').length;
        const checked = (ch.launch || {}).checked || {};
        const item = (id, ok, title, bodyHtml) => `<li class="chx-li${ok || checked[id] ? ' ok' : ''}"><label class="chx-check"><input type="checkbox" data-c="${id}" ${ok || checked[id] ? 'checked' : ''}${ok ? ' disabled' : ''}><span>${icon('check', 12)}</span></label><div><b>${title}</b>${bodyHtml || ''}</div></li>`;
        b.innerHTML = `<ol class="chx-launch">
          ${item('yt', false, 'Create the channel on YouTube', `<div class="chx-copyrow"><span>Name</span><code>${esc(k.channel_name)}</code><button type="button" class="btn ghost xs" data-copy="${esc(k.channel_name)}">${icon('copy', 13)}</button></div><div class="chx-copyrow"><span>Handle</span><code>${esc(k.handle)}</code><button type="button" class="btn ghost xs" data-copy="${esc(k.handle)}">${icon('copy', 13)}</button></div>`)}
          ${item('pics', false, 'Profile picture and banner', av.profile ? `<div class="chx-launch-pics"><img class="round" src="${esc(fileUrl(cid, av.profile, ch.updated))}" alt=""><a class="link" href="${esc(fileUrl(cid, av.profile))}" download="profile.jpg">profile.jpg</a>${av.banner ? `<a class="link" href="${esc(fileUrl(cid, av.banner))}" download="banner.jpg">banner.jpg</a>` : ''}</div>` : '<p class="subtle">Pick the host’s photo first (step 3).</p>')}
          ${item('about', false, 'About text and keywords', k.about ? `<div class="chx-copybox"><pre>${esc(k.about)}</pre><button type="button" class="btn ghost xs" data-copy="${esc(k.about)}">${icon('copy', 13)}<span>Copy</span></button></div>${(k.keywords || []).length ? `<div class="chx-copyrow"><span>Keywords</span><code class="truncate">${esc(k.keywords.join(', '))}</code><button type="button" class="btn ghost xs" data-copy="${esc(k.keywords.join(', '))}">${icon('copy', 13)}</button></div>` : ''}` : '<p class="subtle">Pick the host first (step 2).</p>')}
          ${item('product', !!(ch.offer || {}).product, 'The product and its page', `<p class="subtle">${(ch.offer || {}).product ? 'Built.' : p.offer ? 'Offer made — build it in step 8.' : 'Make the offer in step 8.'}${k.domain ? ` Domain: <b>${esc(k.domain)}</b>.` : ''}</p>${k.description_first_line ? `<div class="chx-copyrow"><span>Description, line 1</span><code class="truncate">${esc(k.description_first_line)}</code><button type="button" class="btn ghost xs" data-copy="${esc(k.description_first_line)}">${icon('copy', 13)}</button></div>` : ''}${k.pinned_comment ? `<div class="chx-copyrow"><span>Pinned comment</span><code class="truncate">${esc(k.pinned_comment)}</code><button type="button" class="btn ghost xs" data-copy="${esc(k.pinned_comment)}">${icon('copy', 13)}</button></div>` : ''}`)}
          ${item('videos', made > 0, 'The first videos', `<p class="subtle">${made ? `${made} made or in the queue.` : 'Make them in step 7.'}</p>`)}
        </ol>
        <div class="card chx-auto">
          <div class="chx-auto-head">${icon('workflow', 18)}<b>One new video every day</b><span class="spacer"></span>
            <label class="switch"><input type="checkbox" class="chx-ap" ${ap.on && ap.enabled !== false ? 'checked' : ''} ${W.caps.workflows ? '' : 'disabled'}><span class="sw-track"></span><span class="sw-label sr-only">Daily video</span></label></div>
          <p class="subtle">${W.caps.workflows ? `Every day at the time below the next planned video is made — when the plan runs out, Frontier plans five more. It runs while Frontier is open (or as soon as it opens).` : 'Needs the Workflows update of Frontier.'}</p>
          <div class="chx-row"><label class="field-label" for="chx-ap-t">At</label><input id="chx-ap-t" class="input chx-ap-time" type="time" value="${esc(ap.time || '08:00')}" style="width:120px">
            <select class="select chx-ap-where" aria-label="Where"><option value="">Where the workflow decides</option><option value="local"${ap.where === 'local' ? ' selected' : ''}>On this computer</option><option value="cloud"${ap.where === 'cloud' ? ' selected' : ''}>In the cloud</option></select>
            ${ap.workflow ? `<a class="link" href="#/workflows">Open in Workflows ${icon('arrow-right', 12)}</a>` : ''}</div>
        </div>
        <div class="card chx-cc"><div class="chx-auto-head">${icon('terminal', 18)}<b>Finish with Claude Code</b></div>
          <p class="subtle">Paste this into Claude Code opened in your Frontier folder — it checks the channel against the library, and builds and deploys the landing page with you.</p>
          <textarea class="textarea" rows="7" readonly>${esc(d.claude || '')}</textarea>
          <div class="chx-row"><button type="button" class="btn" data-copy-ta="1">${icon('copy', 15)}<span>Copy the prompt</span></button></div></div>
        <div class="chx-row"><span class="spacer"></span><button type="button" class="btn${(ch.launch || {}).done ? '' : ' primary'}" data-a="done">${icon('rocket', 15)}<span>${(ch.launch || {}).done ? 'Launched ✓' : 'Mark as launched'}</span></button></div>`;
        b.addEventListener('click', async e => {
          const cp = e.target.closest('[data-copy]');
          if (cp) { copyText(cp.dataset.copy); return; }
          if (e.target.closest('[data-copy-ta]')) { copyText($('.chx-cc textarea', b).value); return; }
          if (e.target.closest('[data-a=done]')) { try { await save('/launch', { done: !(W.ch.launch || {}).done }, 'PUT'); } catch (er) { ui.toast(er.message, { kind: 'err' }); } }
        });
        b.addEventListener('change', async e => {
          const c = e.target.closest('[data-c]');
          if (c) { const all = { ...((W.ch.launch || {}).checked || {}), [c.dataset.c]: c.checked }; try { await api(A(cid, '/launch'), { method: 'PUT', body: { checked: all } }); W.ch.launch = { ...(W.ch.launch || {}), checked: all }; c.closest('.chx-li').classList.toggle('ok', c.checked); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
          if (e.target.closest('.chx-ap, .chx-ap-time, .chx-ap-where')) {
            const on = $('.chx-ap', b).checked;
            try {
              await save('/autopilot', { on, time: $('.chx-ap-time', b).value || '08:00', where: $('.chx-ap-where', b).value });
              ui.toast(on ? `Every day at ${$('.chx-ap-time', b).value || '08:00'}` : 'Daily video off', { kind: 'ok', description: on ? 'The next planned video is made each day' : '' });
            } catch (er) { ui.toast(er.message, { kind: 'err' }); $('.chx-ap', b).checked = !on; }
          }
        });
      }).catch(e => b.replaceChildren(errBox(e)));
    },
  };

  // ── pieces ──
  function sourceCard(s, base, k) {
    const lib = s.library || {};
    const pop = (s.popular_rows || []).slice(0, 8), late = (s.latest_rows || []).slice(0, 6);
    return `<div class="card chx-src">
      <div class="chx-src-head"><img src="${esc(s.avatar || '')}" alt="" referrerpolicy="no-referrer">
        <div><b>${esc(s.title || '')}</b><small class="subtle">${esc(s.handle || '')} · ${views(s.subs)} subscribers · ${s.video_count || 0} long videos${lib.schedule ? ' · ' + esc(lib.schedule) : ''}</small>
        <div class="hstack" style="gap:12px">${s.url ? `<a class="link" href="${esc(s.url)}" target="_blank" rel="noopener">YouTube ${icon('arrow-up-right', 12)}</a>` : ''}${lib.slug ? `<a class="link" href="https://avatarchannels.com/c/${esc(lib.slug)}" target="_blank" rel="noopener">avatarchannels.com ${icon('arrow-up-right', 12)}</a>` : '<span class="subtle">not in the library</span>'}</div></div></div>
      ${s.description ? `<details class="chx-about"><summary>About text</summary><p>${esc(s.description)}</p></details>` : ''}
      <span class="overline">Most popular</span>
      <div class="chx-vgrid">${pop.map(v => `<a class="chx-v" href="https://www.youtube.com/watch?v=${enc(v.id)}" target="_blank" rel="noopener">
        <span class="media16x9"><img src="${(s.thumbs || []).includes(v.id) ? esc(fileUrl(cid, `${base}/thumbs/${v.id}.jpg`)) : esc(ytThumb(v.id))}" alt="" loading="lazy"><span class="media-badge mono">${views(v.views)}</span></span>
        <span class="clamp-2">${esc(v.title)}</span></a>`).join('') || '<p class="subtle">No view counts could be read.</p>'}</div>
      ${late.length ? `<span class="overline">Newest</span><ul class="chx-latest">${late.map(v => `<li><span class="mono">${views(v.views)}</span><span class="truncate">${esc(v.title)}</span><span class="subtle">${esc(v.date || '')}</span></li>`).join('')}</ul>` : ''}
      ${(lib.why_it_works || []).length ? `<span class="overline">Why it works</span><ul class="chd-list">${lib.why_it_works.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      ${(lib.title_patterns || []).length ? `<span class="overline">Title patterns</span><ul class="chd-list">${lib.title_patterns.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      <p class="subtle">${Object.keys(s.transcripts || {}).length} transcripts read${k === 0 && lib.slug ? ' · analysis by avatarchannels.com' : ''}</p>
    </div>`;
  }
  function hostCard(p, k, data) {
    const on = data && data.host_name === p.host_name && data.channel_name === p.channel_name;
    return `<div class="card chx-host${on ? ' on' : ''}">
      <span class="overline">${esc(p.gender === 'woman' ? 'Woman' : 'Man')} · ${esc(String(p.age || ''))}</span>
      <b class="chx-host-ch">${esc(p.channel_name)}</b>
      <span class="subtle">${esc(p.handle)}</span>
      <p><b>${esc(p.host_name)}</b> — ${esc(p.origin || '')}</p>
      <p class="subtle clamp-3">${esc(p.one_line || '')}</p>
      ${p.tagline ? `<p class="chx-tag">“${esc(p.tagline)}”</p>` : ''}
      <p class="subtle clamp-3"><i>${esc(p.why || '')}</i></p>
      <button type="button" class="btn ${on ? 'primary' : ''} sm" data-use="${k}">${on ? `${icon('check', 14)}<span>The host</span>` : 'Use this host'}</button>
    </div>`;
  }
  function hostForm(d) {
    const f = (name, label, val, attrs = '') => `<div class="field"><label class="field-label">${label}</label><input class="input" name="${name}" value="${esc(val ?? '')}" ${attrs}></div>`;
    const t = (name, label, val, rows = 3, hint = '') => `<div class="field"><label class="field-label">${label}</label><textarea class="textarea" name="${name}" rows="${rows}">${esc(val ?? '')}</textarea>${hint}</div>`;
    return `<form class="card chx-hostform"><div class="chx-form-head"><b>The host</b><span class="subtle">Edit anything, then save.</span></div>
      <div class="chx-grid2">${f('channel_name', 'Channel name', d.channel_name, 'maxlength="80" required')}${f('handle', 'Handle', d.handle, 'maxlength="31"')}
      ${f('host_name', 'Host’s name', d.host_name, 'maxlength="80" required')}
      <div class="field"><label class="field-label">Woman or man</label><select class="select" name="gender"><option value="woman"${d.gender === 'woman' ? ' selected' : ''}>Woman</option><option value="man"${d.gender !== 'woman' ? ' selected' : ''}>Man</option></select></div>
      ${f('age', 'Age', d.age, 'type="number" min="18" max="100"')}${f('origin', 'From', d.origin, 'maxlength="200"')}</div>
      ${f('tagline', 'Banner line', d.tagline, 'maxlength="80"')}
      ${t('backstory', 'Story', d.backstory, 3)}
      ${t('about', 'YouTube About text', d.about, 6, '<div class="field-hint chx-count"></div>')}
      ${t('catchphrases', 'Catchphrases (one per line)', (d.catchphrases || []).join('\n'), 3)}
      ${f('keywords', 'Channel keywords (comma-separated)', (d.keywords || []).join(', '))}
      ${t('look', 'Looks — for the photos (English)', d.look, 3)}
      ${t('setting', 'Where they film — for the photos (English)', d.setting, 2)}
      ${f('voice', 'Voice (English)', d.voice, 'maxlength="300"')}
      <input type="hidden" name="tone" value="${esc(d.tone || '')}">
      <div class="chx-row"><button type="submit" class="btn primary">${icon('check', 15)}<span>Save the host</span></button></div></form>`;
  }
  /** a video's thumbnails: the variants to pick from, the drawing task, words of your own (Robin 2026-10-21) */
  function thumbsBlock(v, ch) {
    const th = (ch.thumbs || {})[v.key] || {}, vs = thumbVariants(th), pk = th.pick || 0;
    const t = taskOf(ch, 'thumbs:' + v.key), tRun = !!t && t.state === 'running', tErr = !!t && t.state === 'error';
    const photo = !!(ch.avatar || {}).photo;
    const engines = W.caps.thumbs || ch.thumb_engines || [];
    return `<div class="chx-thumbs">
      ${vs.length ? `<div class="chx-tgrid">${vs.map((x, i) => `<figure class="chx-tv${i === pk ? ' on' : ''}">
          <button type="button" class="chx-tv-img" data-tview="${i}" aria-label="Thumbnail ${i + 1}, larger"><img src="${esc(fileUrl(cid, x.file, x.at))}" alt="" loading="lazy"></button>
          <figcaption>${i === pk ? `<span class="chx-tv-on">${icon('check', 13)}Thumbnail</span>` : `<button type="button" class="btn ghost xs" data-tpick="${i}">Use this</button>`}
            ${x.ok === false ? `<span class="chx-warn" title="${esc((x.problems || []).join(' · '))}">${icon('alert', 12)}check it</span>` : ''}</figcaption></figure>`).join('')}</div>` : ''}
      ${tRun ? `<div class="chx-task run" data-task="${esc('thumbs:' + v.key)}"><span class="spinner"></span><div><b>Drawing the thumbnails…</b><p class="chx-task-line">${esc(t.line || '')}</p><p class="subtle">Two to five minutes: three ideas, each drawn with ${esc(((ch.persona || {}).data || {}).host_name || 'your host')} and checked — the face, the spelling.</p></div></div>` : ''}
      ${tErr ? `<p class="chx-warn">${icon('alert', 13)} ${esc(t.error || 'The thumbnails could not be made.')}</p>` : ''}
      ${!photo ? `<p class="subtle">${icon('image', 13)} Thumbnails show the host’s face — pick the photo in step 3 first.</p>`
        : !engines.length ? `<p class="subtle">${icon('key', 13)} No picture service for thumbnails — <a class="link" href="#/models">add a kie.ai, Algrow, Siray or WaveSpeed key</a>.</p>`
        : `<div class="chx-row chx-trow"><input class="input chx-tw" placeholder="Words on it — optional${v.thumb_text ? `, e.g. “${esc(v.thumb_text)}”` : ''}" maxlength="60" aria-label="Thumbnail words">
            <button type="button" class="btn sm" data-a="thumbs" ${tRun ? 'disabled' : ''}>${icon('image', 14)}<span>${vs.length ? 'Three new ones' : 'Make thumbnails'}</span></button></div>`}
      ${th.delivered && th.delivered.job ? `<p class="subtle chx-tdeliv">${icon('check', 12)} In the video’s folder as thumbnail.png${vs.length > 1 ? ` + ${vs.length} for YouTube’s Test &amp; compare` : ''}.</p>` : ''}
    </div>`;
  }
  function openThumb(v, i) {
    const th = (W.ch.thumbs || {})[v.key] || {}, vs = thumbVariants(th), x = vs[i];
    if (!x) return;
    const src = fileUrl(cid, x.file, x.at), c = x.concept || {};
    const body = h(`<div class="chx-tview">
      <img class="chx-tview-big" src="${esc(src)}" alt="Thumbnail ${i + 1}">
      <div class="chx-tview-side">
        <div class="chx-tview-phones"><span class="overline">On a phone</span>
          <div class="chx-tview-feed"><img src="${esc(src)}" alt=""><span class="subtle">home feed</span></div>
          <div class="chx-tview-list"><img src="${esc(src)}" alt=""><span><b class="clamp-2">${esc(v.title)}</b><small class="subtle">${esc(W.ch.name || '')}</small></span></div></div>
        <dl class="chx-dl">
          ${x.words ? `<dt>Words</dt><dd>${esc(x.words)}${c.words_en && c.words_en !== x.words ? ` <span class="subtle">· ${esc(c.words_en)}</span>` : ''}</dd>` : ''}
          ${x.recipe ? `<dt>Recipe</dt><dd>${esc(x.recipe)} · ${esc(RECIPE[x.recipe] || '')}</dd>` : ''}
          ${c.expression ? `<dt>The host</dt><dd>${esc(c.expression)}${c.gesture ? ', ' + esc(c.gesture) : ''}</dd>` : ''}
          ${c.why ? `<dt>Why</dt><dd>${esc(c.why)}</dd>` : ''}
          ${typeof x.face === 'number' ? `<dt>Face</dt><dd>${Math.round(x.face * 100)}% like the host’s photo</dd>` : ''}
          ${(x.problems || []).length ? `<dt>Checks</dt><dd>${esc(x.problems.join(' · '))}</dd>` : ''}
        </dl>
      </div></div>`);
    const foot = h(`<div style="display:contents"><a class="btn" href="${esc(fileUrl(cid, x.file))}" download="thumbnail-${i + 1}.jpg">${icon('download', 15)}<span>Download</span></a>
      ${i === (th.pick || 0) ? '' : `<button type="button" class="btn primary" data-a="use">${icon('check', 15)}<span>Use this one</span></button>`}</div>`);
    const m = ui.modal({ title: `Thumbnail ${i + 1} of ${vs.length}`, subtitle: v.title, body, footer: foot, size: 'lg', className: 'chx-tmodal' });
    $('[data-a=use]', foot)?.addEventListener('click', async () => {
      try { await save(`/thumbs/${enc(v.key)}/pick`, { k: i }); m.close(); ui.toast('That one is the thumbnail', { kind: 'ok', timeout: 1600 }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
    });
  }
  function videoCard(v, k, ch, ready) {
    const made = v.state !== 'planned';
    return `<div class="card chx-vid${made ? ' made' : ''}" data-key="${esc(v.key)}">
      <div class="chx-vid-top"><span class="chx-vn mono">${k + 1}</span>
        <div class="chx-vid-t"><b>${esc(v.title)}</b>${v.title_en ? `<small class="subtle">${esc(v.title_en)}</small>` : ''}</div>
        <span class="badge${['translate', 'viral', 'own'].includes(v.approach) ? ' accent' : ''}">${APPROACH[v.approach] || 'adapted'}</span></div>
      ${v.based_title ? `<p class="chx-based">${v.based_on ? `<img src="${esc(srcThumb(ch, v.based_on))}" alt="" loading="lazy">` : ''}<span>${v.approach === 'transfer' || v.approach === 'viral' ? 'The format of' : 'Based on'} <b>${esc(v.based_title)}</b>${v.based_views ? ` · ${views(v.based_views)} views` : ''}${v.based_outlier ? ` · ${esc(String(v.based_outlier))}× their usual` : ''}</span></p>` : ''}
      ${v.why ? `<p class="subtle">${esc(v.why)}</p>` : ''}
      <details class="chx-vid-more"><summary>Hook, beats and product line</summary>
        ${v.hook ? `<p><span class="overline">Opens with</span><br>${esc(v.hook)}</p>` : ''}
        ${(v.outline || []).length ? `<ol>${v.outline.map(o => `<li>${esc(o)}</li>`).join('')}</ol>` : ''}
        ${v.cta ? `<p><span class="overline">Product line</span><br>${esc(v.cta)}</p>` : ''}
      </details>
      ${thumbsBlock(v, ch)}
      <div class="chx-vid-act">
        ${made ? `<span class="status ok"><i class="dot"></i>${v.how === 'workflow' ? 'Sent by the daily workflow' : 'In the queue / made'}</span>${v.slug ? `<a class="link" href="#/progress/${enc(v.slug)}">Open</a>` : ''}<button type="button" class="btn ghost xs" data-a="back">Put back in the plan</button>`
          : `<select class="select chx-min" aria-label="Length">${[5, 8, 10, 12, 15, 20, 25, 30].concat([v.minutes]).filter((x, i, a) => x && a.indexOf(x) === i).sort((a, b) => a - b).map(m => `<option value="${m}"${m === v.minutes ? ' selected' : ''}>${m} min</option>`).join('')}</select>
            <button type="button" class="btn primary sm" data-a="make" ${ready ? '' : 'disabled'}>${icon('video', 14)}<span>Make this video</span></button>`}
        <span class="spacer"></span>
        <button type="button" class="btn ghost xs" data-a="edit">${icon('edit', 13)}<span>Edit</span></button>
        <button type="button" class="btn ghost xs icon" data-a="drop" aria-label="Take it out">${icon('trash', 13)}</button>
      </div>
    </div>`;
  }
  function editVideo(v) {
    const body = h(`<form class="vstack" style="gap:14px">
      <div class="field"><label class="field-label">Title</label><input class="input" name="title" maxlength="140" value="${esc(v.title)}" required></div>
      <div class="field"><label class="field-label">Opens with</label><textarea class="textarea" name="hook" rows="3">${esc(v.hook || '')}</textarea></div>
      <div class="field"><label class="field-label">Beats (one per line)</label><textarea class="textarea" name="outline" rows="6">${esc((v.outline || []).join('\n'))}</textarea></div>
      <div class="field"><label class="field-label">Product line</label><textarea class="textarea" name="cta" rows="2">${esc(v.cta || '')}</textarea></div>
      <div class="field"><label class="field-label">Thumbnail words</label><input class="input" name="thumb_text" maxlength="60" value="${esc(v.thumb_text || '')}"></div>
    </form>`);
    const foot = h(`<div style="display:contents"><button type="button" class="btn" data-a="c">Cancel</button><button type="button" class="btn primary" data-a="s">Save</button></div>`);
    const m = ui.modal({ title: 'Edit the video', body, footer: foot, size: 'md' });
    $('[data-a=c]', foot).addEventListener('click', () => m.close());
    $('[data-a=s]', foot).addEventListener('click', async () => {
      const fd = new FormData(body);
      try {
        await save(`/plan/${enc(v.key)}`, { title: fd.get('title'), hook: fd.get('hook'), cta: fd.get('cta'), thumb_text: fd.get('thumb_text'), outline: String(fd.get('outline') || '').split('\n') }, 'PUT');
        m.close();
      } catch (er) { ui.toast(er.message, { kind: 'err' }); }
    });
  }
  async function makeVideo(v, minutes, quiet = false) {
    try {
      const d = await api(A(cid, `/plan/${enc(v.key)}/run${minutes ? `?minutes=${minutes}` : ''}`));
      const r = await api('/api/run', { body: d.body });
      const q = (r.queued || [])[0] || {};
      await save(`/plan/${enc(v.key)}/made`, { slug: q.slug || '', how: 'local' });
      if (!quiet) ui.toast('In the queue', { kind: 'ok', description: v.title, action: q.slug ? { label: 'Follow it', fn: () => router.go(`/progress/${enc(q.slug)}`) } : null });
      return true;
    } catch (e) { ui.toast(e.message || 'Could not start it', { kind: 'err' }); return false; }
  }
  function offerView(pr, O, ch) {
    const o = pr.offer || {}, f = pr.funnel || {}, l = pr.landing || {};
    const doms = O.domains || [];
    const copyRow = (label, val) => val ? `<div class="chx-copyrow"><span>${esc(label)}</span><code>${esc(val)}</code><button type="button" class="btn ghost xs" data-copy="${esc(val)}">${icon('copy', 13)}</button></div>` : '';
    return `<div class="card chx-offer">
        <span class="overline">Your product</span>
        <h3>${esc(o.title || '')}</h3>${o.subtitle ? `<p class="subtle">${esc(o.subtitle)}</p>` : ''}
        <p>${esc(o.promise || '')}</p>
        <div class="chx-offer-facts"><span><b>${esc(String(o.price ?? ''))} ${esc(o.currency || '')}</b>${o.anchor ? ` <s class="subtle">${esc(String(o.anchor))}</s>` : ''}</span><span>${esc(String(o.size || ''))} ${esc(o.units || '')}</span><span>${esc(o.format || 'PDF')}</span>${o.guarantee_days ? `<span>${o.guarantee_days}-day guarantee</span>` : ''}</div>
        ${(o.chapters || []).length ? `<p class="subtle">${o.chapters.map(esc).join(' · ')}</p>` : ''}
        ${pr.why ? `<p class="subtle"><i>${esc(pr.why)}</i></p>` : ''}
        ${pr.theirs ? `<p class="subtle">Theirs: ${esc(pr.theirs)}</p>` : ''}
      </div>
      <div class="card"><span class="overline">The lines that sell it</span>
        ${copyRow('Description, line 1', (f.description_first_line || '').replace('DOMAIN', O.domain || 'your-domain'))}
        ${copyRow('Pinned comment', (f.pinned_comment || '').replace('DOMAIN', O.domain || 'your-domain'))}
        ${(f.mention_lines || []).map((x, i) => copyRow(`The host says (${i + 1})`, x)).join('')}
        ${copyRow('About link', f.about_link)}${copyRow('Free gift', f.lead_magnet)}
      </div>
      ${l.headline ? `<details class="card chx-landing"><summary><b>Landing page copy</b> <span class="subtle">· ${esc(l.headline)}</span></summary>
        <h3>${esc(l.headline)}</h3><p>${esc(l.subheadline || '')}</p><ul class="chd-list">${(l.bullets || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        ${(l.faq || []).map(q => `<p><b>${esc(q.q || '')}</b><br>${esc(q.a || '')}</p>`).join('')}
        <p class="subtle">${esc(l.guarantee || '')} · ${esc(l.ai_line || '')}</p></details>` : ''}
      <div class="card"><span class="overline">Domain</span>
        <p class="subtle">${esc(O.domain_note || '')}</p>
        <div class="chx-doms">${doms.map(d => `<div class="chx-dom${O.domain === d.domain ? ' on' : ''}"><span class="mono">${esc(d.domain)}</span>
          <span class="status ${d.free === true ? 'ok' : d.free === false ? 'err' : 'queued'}"><i class="dot"></i>${d.free === true ? 'available' : d.free === false ? 'taken' : 'check it'}</span>
          ${d.free !== false ? `<a class="link" href="${esc(d.buy)}" target="_blank" rel="noopener">Buy ${icon('arrow-up-right', 12)}</a><button type="button" class="btn ghost xs" data-dom="${esc(d.domain)}">${O.domain === d.domain ? 'Picked' : 'Use'}</button>` : ''}</div>`).join('')}</div>
        <div class="chx-row"><input class="input chx-owndom" placeholder="Or your own domain" value="${esc(O.domain && !doms.some(d => d.domain === O.domain) ? O.domain : '')}"><button type="button" class="btn sm" data-a="owndom">Use</button></div>
      </div>
      <div class="card chx-build"><span class="overline">The book and its landing page</span>
        ${O.product ? `<p>${icon('check', 14)} Built: <b>${esc(O.product)}</b></p><div class="chx-row"><a class="btn sm" href="/preview/${enc(O.product)}/" target="_blank" rel="noopener">${icon('eye', 14)}<span>Open the landing page</span></a><button type="button" class="btn sm" data-a="lp">${icon('terminal', 14)}<span>Landing-page prompt for Claude Code</span></button></div>
             <div class="chx-vsl"><label class="switch"><input type="checkbox" class="chx-vsl-on"><span class="sw-track"></span><span class="sw-label">Sales video (VSL) on top of the landing page</span></label><p class="subtle chx-vsl-line"></p></div><div class="chx-buildlog"></div>`
          : `<p class="subtle">Frontier writes the whole book (researched, fact-checked, illustrated), the PDF and a landing page with Stripe checkout — about an hour, a few dollars. It is written in ${esc(ch.language)}.</p>
             <label class="switch chx-vsl-pick"><input type="checkbox" class="chx-vsl-in"><span class="sw-track"></span><span class="sw-label">Sales video (VSL) on top of the landing page <span class="subtle">— ~2 min, ${esc(((ch.persona || {}).data || {}).host_name || 'the host')} sells the book in ${esc(ch.language)} · +10–15 min, ~$0.50</span></span></label>
             <button type="button" class="btn primary" data-a="build">${icon('box', 15)}<span>Build the book + landing page</span></button><div class="chx-buildlog"></div>`}
      </div>`;
  }
  function wireOffer(b, pr, O) {
    if (!pr) return;
    b.addEventListener('click', async e => {
      const cp = e.target.closest('[data-copy]');
      if (cp) { copyText(cp.dataset.copy); return; }
      const dm = e.target.closest('[data-dom]');
      if (dm) { try { await save('/offer', { domain: dm.dataset.dom }, 'PUT'); ui.toast(`Domain: ${dm.dataset.dom}`, { kind: 'ok', timeout: 1600 }); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
      if (e.target.closest('[data-a=owndom]')) { try { await save('/offer', { domain: $('.chx-owndom', b).value }, 'PUT'); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
      if (e.target.closest('[data-a=lp]')) {
        try { const d = await api(`/api/products/${enc(O.product)}/landing-prompt`); copyText(d.prompt); ui.toast('Prompt copied', { kind: 'ok', description: 'Paste it into Claude Code' }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        return;
      }
      const bb = e.target.closest('[data-a=build]');
      if (bb) {
        if (!O.domain && !(await ui.confirm({ title: 'Build without a domain?', text: 'The videos’ links and QR codes point to the domain. You can add it later in Products.', ok: 'Build anyway' }))) return;
        bb.classList.add('loading'); bb.disabled = true;
        try {
          const d = await api(A(cid, '/offer/build'));
          d.body.vsl = !!(($('.chx-vsl-in', b) || {}).checked);       // the sales video, made at the end of the build
          const r = await api('/api/products/build', { body: d.body });
          await save('/offer', { product: r.slug }, 'PUT');
          if (r.note) ui.toast(r.note, { kind: 'info' });
          ui.toast('Building the book', { kind: 'ok', description: 'About an hour — you can leave this page.' });
          W.prod = r.slug; schedule(3000);
        } catch (er) { ui.toast(er.message, { kind: 'err' }); bb.classList.remove('loading'); bb.disabled = false; }
      }
    });
    if (O.product) { followBuild(O.product, $('.chx-buildlog', b)); vslState(O.product, b); }
  }
  // the built product's sales video: the switch puts it on (making it when there is none yet) or takes it off the page
  async function vslState(slug, b) {
    const box = $('.chx-vsl', b);
    if (!box) return;
    const inp = $('.chx-vsl-on', box), line = $('.chx-vsl-line', box);
    const secs = s => s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '';
    const paint = v => {
      inp.checked = !!v.on; inp.disabled = !!v.running;
      line.innerHTML = v.running ? `Making it… ${esc((v.step || (v.lines || []).slice(-1)[0] || '').slice(0, 110))}`
        : v.made ? `${v.on ? 'On the landing page' : 'Made, not on the page'} · ${secs(v.seconds)} · <a class="link" href="/api/products/${enc(slug)}/vsl.mp4" target="_blank" rel="noopener">Watch</a>`
        : v.on ? 'On — it is made at the end of the book build' : '~2 min, the host sells the book with its real pages on screen';
      if (v.running) setTimeout(() => { if (!W.destroyed && box.isConnected) api(`/api/products/${enc(slug)}/vsl`).then(paint).catch(() => {}); }, 5000);
    };
    try { paint(await api(`/api/products/${enc(slug)}/vsl`)); } catch { box.hidden = true; return; }
    inp.addEventListener('change', async () => {
      inp.disabled = true;
      try { const r = await api(`/api/products/${enc(slug)}/vsl`, { body: { on: inp.checked } }); paint(Object.assign({}, r, { running: !!r.running })); if (r.started && !r.made) ui.toast('Making the sales video', { kind: 'ok', description: '10–15 minutes — you can leave this page.' }); }
      catch (er) { ui.toast(er.message, { kind: 'err' }); inp.checked = !inp.checked; inp.disabled = false; }
    });
  }
  async function followBuild(slug, box) {
    if (!box) return;
    try {
      const d = await api(`/api/products/build/${enc(slug)}`);
      box.innerHTML = d.running ? `<div class="chx-task run"><span class="spinner"></span><div><b>Building…</b><p class="chx-task-line">${esc((d.lines || []).slice(-1)[0] || '')}</p></div></div>`
        : d.code === 0 ? '' : d.code != null ? `<p class="chx-warn">${icon('alert', 13)} The build stopped: ${esc((d.lines || []).slice(-1)[0] || '')}</p>` : '';
      if (d.running) { W.prod = slug; setTimeout(() => { if (!W.destroyed && box.isConnected) followBuild(slug, box); }, 8000); }
      else W.prod = null;
    } catch { /* the build log is optional */ }
  }

  drawHead(); drawBuild(); drawNav(); drawPanel();
  W.sig = sigs(W.ch).big; W.lineSig = sigs(W.ch).line;
  if (anyRunning(W.ch)) schedule(1500);
  const onFocus = () => { if (!W.destroyed) refresh(); };
  window.addEventListener('focus', onFocus);
  return () => { W.destroyed = true; clearTimeout(W.timer); window.removeEventListener('focus', onFocus); };
}
