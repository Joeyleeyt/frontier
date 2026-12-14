// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/translate.js — Translate a channel (#/translate, one channel: #/translate/<id>?s=<pane>)
// Any YouTube channel that works, rebuilt in another language on Frontier's engine: paste a link, pick a language,
// Start → Frontier reads the channel (NexLev / Algrow / an MCP / YouTube), studies how its videos are made, builds your
// style on the closest Frontier look, names the channel, draws its profile picture and banner, picks a narrator and
// translates their five most popular videos. Then: Make the first video (this computer or the cloud), go daily.
// Backend: chtranslate_api.py (/api/translate…) → chtranslate.py, ytdata.py. The workspace reuses channels.css (chx-*),
// its own bits are translate.css (trx-*).
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, api, router, ui, fmt, icon, copyText } from '../core.js';

const API = '/api/translate';
const enc = encodeURIComponent;
const A = (pid, p = '') => `${API}/${enc(pid)}${p}`;
const fileUrl = (pid, rel, v) => `${A(pid, '/file/' + rel)}${v ? `?v=${enc(String(v))}` : ''}`;
const ytThumb = id => `https://i.ytimg.com/vi/${enc(id)}/mqdefault.jpg`;
const CODE = { German: 'DE', Spanish: 'ES', Portuguese: 'PT', French: 'FR', Italian: 'IT', Polish: 'PL', Czech: 'CS',
  Dutch: 'NL', Swedish: 'SV', Romanian: 'RO', Hungarian: 'HU', Turkish: 'TR', Greek: 'EL', Japanese: 'JA', Korean: 'KO',
  Hindi: 'HI', Indonesian: 'ID', Vietnamese: 'VI', Arabic: 'AR', English: 'EN' };
const TOP_LANGS = ['German', 'Spanish', 'Portuguese', 'French', 'Italian', 'Polish', 'Czech', 'Japanese', 'English'];
const PANES = [
  { id: 'source', label: 'Their channel', icon: 'search', hint: 'What works and why', tasks: ['research', 'analyze'] },
  { id: 'style', label: 'Your style', icon: 'palette', hint: 'Frontier’s look for it', tasks: ['style', 'craft', 'voice'] },
  { id: 'channel', label: 'Name & picture', icon: 'image', hint: 'Name, profile picture, banner', tasks: ['identity', 'picture', 'banner'] },
  { id: 'videos', label: 'First videos', icon: 'film', hint: 'Their top five, in your language', tasks: ['titles', 'one'] },
  { id: 'launch', label: 'Launch', icon: 'rocket', hint: 'Go live, then every day', tasks: [] },
];
const FOOT = { archival: 'Archive footage', news: 'News footage', stock: 'Stock footage', ai_images: 'AI pictures', photos: 'Photos',
  documents: 'Documents', maps: 'Maps', '3d': '3D', motion_graphics: 'Motion graphics', '2d_animation': '2D animation',
  screen: 'Screen recordings', gameplay: 'Gameplay', talking_head: 'Person on camera', own_filming: 'Own filming' };
const SWITCH = { youtube: 'Real footage', stock: 'Stock', ai_images: 'AI pictures', depth: 'Depth pop', motion: 'Motion graphics',
  vox: 'Paper collage', maps: 'Maps', spotlight: 'Photo spotlight', objects: 'Real objects', headlines: 'Real articles',
  sound: 'Sound design', threed: '3D scenes' };
const views = n => (typeof n === 'number' && isFinite(n) ? (n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M' : n >= 1e3 ? Math.round(n / 1e3) + 'K' : String(n)) : '—');
const badgeLang = l => `<span class="badge mono chx-lang" title="${esc(l || '')}">${esc(CODE[l] || (l || '?').slice(0, 2).toUpperCase())}</span>`;
const taskOf = (p, n) => ((p && p.tasks) || {})[n] || null;
const isRun = t => !!t && (t.state === 'running' || t.state === 'queued');
const running = (p, n) => isRun(taskOf(p, n));
const anyRunning = p => Object.values((p && p.tasks) || {}).some(isRun);
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const looksLikeChannel = q => /youtube\.com\/|youtu\.be\/|^@[\w.\-]{2,}$|^UC[\w-]{22}$/i.test(String(q || '').trim());

let _caps = null, _sources = null, _langs = null, _bases = null;
async function overview(force = false) {
  if (_caps && !force) return { caps: _caps, sources: _sources, languages: _langs };
  const d = await api(API);
  _caps = d.caps || {}; _sources = d.sources || {}; _langs = d.languages || Object.keys(CODE);
  return { caps: _caps, sources: _sources, languages: _langs, projects: d.projects || [] };
}
async function basesList() {
  if (_bases) return _bases;
  try { _bases = (await api(`${API}/bases`)).bases || []; } catch { _bases = []; }
  return _bases;
}

function errBox(e, retry) {
  const box = h(`<div class="callout err">${icon('alert', 18)}<div class="callout-body"><b>That didn’t work</b><p>${esc((e && e.message) || String(e))}</p>${retry ? '<p class="fix"><button type="button" class="btn sm">Try again</button></p>' : ''}</div></div>`);
  if (retry) $('button', box).addEventListener('click', retry);
  return box;
}

// ── the sources: NexLev, Algrow, an MCP, YouTube ─────────────────────────────────────────────────
function srcChip(s) {
  if (!s) return '';
  const k = s.best;
  const ok = s.connected;
  return `<button type="button" class="trx-src-chip${ok ? ' ok' : ' warn'}" data-a="sources">
    ${icon(ok ? 'check-circle' : 'alert', 14)}<span>${ok ? `YouTube data: <b>${esc(s.best_label)}</b>` : k === 'youtube' ? 'Only YouTube directly — <b>connect NexLev or Algrow</b>' : '<b>Connect NexLev or Algrow</b>'}</span>
  </button>`;
}

function mcpLine(m) {
  if (!m) return '';
  const st = { connected: ['ok', 'MCP connected'], configured: ['queued', 'MCP added — sign in once'], needs_auth: ['warn', 'MCP needs a sign-in'], failed: ['err', 'MCP not answering'] }[m.state] || ['queued', m.state];
  return `<span class="status ${st[0]}"><i class="dot"></i>${esc(st[1])}${m.where ? ` · ${esc(m.where)}` : ''}</span>`;
}

// NexLev's own sign-in (Models & Keys has the same button): Frontier then reads YouTube through NexLev's MCP itself
async function connectNexlev(btn, done) {
  btn.disabled = true;
  const w = window.open('about:blank', 'frontier-nexlev', 'width=540,height=780');   // inside the click: no popup blocker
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
  const finish = () => {
    if (over) return;
    over = true;
    window.removeEventListener('message', onMsg);
    clearInterval(iv);
    btn.disabled = false;
    done();
  };
  const onMsg = e => { if (e.origin === location.origin && e.data && e.data.source === 'frontier-nexlev') finish(); };
  window.addEventListener('message', onMsg);
  iv = setInterval(() => { if (w.closed || Date.now() - t0 > 10 * 60e3) finish(); }, 1500);
}

export async function openSources({ onChange, onAnyway } = {}) {
  let s = _sources || {};
  const body = h('<div class="trx-srcs"></div>');
  const foot = h(`<div style="display:contents"><span class="left subtle trx-src-note"></span>${onAnyway ? '<button type="button" class="btn ghost" data-a="anyway">Try YouTube anyway</button>' : ''}<button type="button" class="btn primary" data-a="close">Done</button></div>`);
  const m = ui.modal({ title: 'Where Frontier reads YouTube from', subtitle: 'YouTube often refuses to answer a computer like this one (“confirm you’re not a bot”), so Frontier reads channels through NexLev or Algrow. One of them is enough.', size: 'lg', className: 'trx-src-modal', body, footer: foot });
  const draw = () => {
    const nx = s.nexlev || {}, al = s.algrow || {}, yt = s.youtube || {}, mc = s.mcp || {}, L = s.links || {};
    body.innerHTML = `
      <section class="card trx-srcard${nx.ok ? ' on' : ''}">
        <header><span class="icon-tile">${icon('chart', 18)}</span><div><b>NexLev</b><small class="subtle">Channel data, transcripts — and a video model that watches videos</small></div>
          <span class="spacer"></span>${nx.key ? '<span class="status ok"><i class="dot"></i>API key saved</span>' : ''}${nx.signin ? '<span class="status ok"><i class="dot"></i>Signed in</span>' : ''}${mcpLine(nx.mcp)}</header>
        <div class="trx-way"><span class="overline">Sign in — Frontier talks to NexLev’s MCP itself (every NexLev plan)</span>
          <div class="chx-row">${nx.signin ? `<span class="subtle">${icon('check', 13)} Connected — manage it in <a class="link" href="#/models?tab=keys">Models &amp; Keys</a></span>` : `<button type="button" class="btn sm primary" data-a="nx-connect">${icon('link', 14)}<span>Connect NexLev</span></button><span class="subtle">a NexLev sign-in opens in a new window</span>`}</div>
        </div>
        <div class="trx-way"><span class="overline">Or its MCP in Claude Code — free on every NexLev account</span>
          <div class="trx-cmd"><code>${esc(L.nexlev_add || '')}</code><button type="button" class="btn ghost xs" data-copy="${esc(L.nexlev_add || '')}">${icon('copy', 13)}<span>Copy</span></button></div>
          <p class="subtle">Paste it into Terminal, then run <code class="inline">claude</code>, type <code class="inline">/mcp</code>, pick <b>nexlev</b> → Authenticate (a NexLev sign-in opens in your browser). Then press Check again.</p>
          <div class="chx-row"><button type="button" class="btn sm" data-a="check" ${mc.checking ? 'disabled' : ''}>${mc.checking ? '<span class="spinner"></span>' : icon('refresh', 14)}<span>${mc.checking ? 'Checking Claude Code…' : 'Check again'}</span></button>
            ${mc.checked_at ? `<span class="subtle">checked ${esc(fmt.ago(mc.checked_at))}</span>` : ''}${mc.claude === false ? '<span class="chx-warn">' + icon('alert', 13) + ' Claude Code isn’t installed</span>' : ''}</div>
        </div>
        <form class="trx-way" data-form="nexlev"><span class="overline">Or its API key</span>
          <div class="chx-row"><input class="input" name="key" type="password" autocomplete="off" spellcheck="false" placeholder="${nx.key ? 'Saved — paste a new one to replace it' : 'NexLev API key'}">
            <button type="submit" class="btn sm">${icon('key', 14)}<span>Save</span></button>
            <a class="link" href="${esc(L.nexlev_key || '#')}" target="_blank" rel="noopener">Get a key ${icon('arrow-up-right', 12)}</a></div>
        </form>
      </section>
      <section class="card trx-srcard${al.ok ? ' on' : ''}">
        <header><span class="icon-tile">${icon('server', 18)}</span><div><b>Algrow</b><small class="subtle">Every video with its views, transcripts — the same key Ideation uses</small></div>
          <span class="spacer"></span>${al.key ? '<span class="status ok"><i class="dot"></i>API key saved</span>' : ''}${mcpLine(al.mcp)}</header>
        <form class="trx-way" data-form="algrow">
          <div class="chx-row"><input class="input" name="key" type="password" autocomplete="off" spellcheck="false" placeholder="${al.key ? 'Saved — paste a new one to replace it' : 'Algrow API key'}">
            <button type="submit" class="btn sm">${icon('key', 14)}<span>Save</span></button>
            <a class="link" href="${esc(L.algrow_key || '#')}" target="_blank" rel="noopener">Get a key ${icon('arrow-up-right', 12)}</a></div>
        </form>
      </section>
      <section class="card trx-srcard muted">
        <header><span class="icon-tile">${icon('globe', 18)}</span><div><b>YouTube directly</b><small class="subtle">Free — used when neither is connected. Often refused: “Sign in to confirm you’re not a bot”.</small></div>
          <span class="spacer"></span><span class="status ${yt.ok ? 'ready' : 'err'}"><i class="dot"></i>${yt.ok ? 'yt-dlp installed' : 'yt-dlp missing'}</span></header>
      </section>
      <p class="subtle trx-watch">${icon((s.watch || {}).gemini || (s.watch || {}).openlux ? 'check' : 'info', 14)} A video model watches their most popular video to see how it is made — ${(s.watch || {}).gemini ? 'Gemini is set up (free tier).' : (s.watch || {}).openlux ? 'OpenLux is set up.' : 'add a free Gemini key in <a class="link" href="#/models?key=GEMINI_API_KEY">Models &amp; Keys</a> (NexLev’s MCP or Algrow can watch too).'}</p>`;
    $('.trx-src-note', foot).innerHTML = s.connected ? `${icon('check', 14)} Reading through ${esc(s.best_label)}` : 'Not connected yet';
  };
  const typing = () => $$('input', body).some(i => i.value || i === document.activeElement);
  async function refresh(fresh) {
    try {
      s = (await api(`${API}/sources${fresh ? '?fresh=1' : ''}`)).sources || s; _sources = s;
      if (typing()) $('.trx-src-note', foot).innerHTML = s.connected ? `${icon('check', 14)} Reading through ${esc(s.best_label)}` : 'Not connected yet';
      else draw();
      if (onChange) onChange(s);
    } catch (e) { ui.toast(e.message, { kind: 'err' }); }
    if (s.mcp && s.mcp.checking) setTimeout(() => { if (body.isConnected) refresh(false); }, 4000);
  }
  body.addEventListener('click', e => {
    const c = e.target.closest('[data-copy]');
    if (c) { copyText(c.dataset.copy); return; }
    if (e.target.closest('[data-a=check]')) refresh(true);
    const nb = e.target.closest('[data-a=nx-connect]');
    if (nb) connectNexlev(nb, () => refresh(false));
  });
  body.addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target.closest('form');
    const key = (new FormData(f).get('key') || '').trim();
    if (!key) { ui.toast('Paste the key first', { kind: 'warn' }); return; }
    const b = $('button[type=submit]', f);
    b.classList.add('loading'); b.disabled = true;
    try {
      const d = await api(`${API}/key`, { body: { provider: f.dataset.form, key } });
      s = d.sources || s; _sources = s; f.reset(); draw(); if (onChange) onChange(s);
      ui.toast(`${f.dataset.form === 'nexlev' ? 'NexLev' : 'Algrow'} connected`, { kind: 'ok',
        description: 'Translating works now. Restart Frontier so your videos use the key too.',
        action: { label: 'Restart now', fn: () => api('/api/studio/restart', { body: {} }).then(() => ui.toast('Restarting…', { kind: 'info' })).catch(er => ui.toast(er.message, { kind: 'err' })) } });
    } catch (er) { ui.toast(er.message, { kind: 'err' }); b.classList.remove('loading'); b.disabled = false; }
  });
  $('[data-a=close]', foot).addEventListener('click', () => { m.close(); if (onAnyway && s.connected) onAnyway(); });
  $('[data-a=anyway]', foot)?.addEventListener('click', () => { m.close(); onAnyway(); });
  draw();
  refresh(false);
  return m;
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// THE START PAGE — paste, pick a language, Start; your translated channels
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function renderHome(root, query = {}) {
  const st = { link: query.link || '', language: query.lang || '', busy: false };
  root.innerHTML = `<div class="page trx-page">
    <header class="page-head">
      <div class="ph-icon">${icon('globe', 20)}</div>
      <div class="ph-text"><h1>Translate a channel</h1><p>Paste any YouTube channel that works and pick a language. Frontier reads it, studies how its videos are made and builds your version on its own engine — the style, the name and picture, their five biggest videos in your language, ready to make.</p></div>
    </header>
    <section class="card trx-start">
      <div class="field"><label class="field-label" for="trx-link">The channel to translate</label>
        <input id="trx-link" class="input trx-link" type="url" inputmode="url" placeholder="youtube.com/@channel — or one of its videos" spellcheck="false" autocomplete="off" value="${esc(st.link)}"></div>
      <div class="field"><span class="field-label">Your channel’s language</span><div class="chw-langs trx-langs" role="group" aria-label="Language"></div></div>
      <div class="trx-start-foot"><span class="trx-src-slot"></span><span class="spacer"></span>
        <span class="subtle trx-eta">${icon('timer', 13)} about 4 minutes</span>
        <button type="button" class="btn primary lg" data-a="go">${icon('rocket', 16)}<span>Start</span></button></div>
    </section>
    <ol class="trx-how">
      <li><span class="trx-how-n">1</span><b>Their channel</b><small>Every video and its views, what works, what footage they use — a video model watches their top video</small></li>
      <li><span class="trx-how-n">2</span><b>Your style</b><small>The Frontier look made for their kind of video — real footage, maps, documents, a narrator in your language</small></li>
      <li><span class="trx-how-n">3</span><b>Name &amp; picture</b><small>Three names, a new profile picture in the spirit of theirs, the banner, the About text</small></li>
      <li><span class="trx-how-n">4</span><b>First videos</b><small>Their five most popular titles in your language — Make the first video, then one a day</small></li>
    </ol>
    <div class="section-head chn-head"><h2>Your translated channels</h2><span class="spacer"></span></div>
    <div class="chn-list trx-list"></div>
    <div class="trx-also">
      <a class="trx-also-i" href="#/avatars">${icon('avatar', 16)}<span><b>A person talks to camera?</b><small>AI Avatars → Channels rebuilds it with an AI host</small></span></a>
      <a class="trx-also-i" href="#/makestyle?w=copy">${icon('palette', 16)}<span><b>Only their look?</b><small>Copy a style — their edit 1:1, for your own videos</small></span></a>
      <a class="trx-also-i" href="#/ideation">${icon('bulb', 16)}<span><b>Already run a channel?</b><small>Ideation writes new titles for it every morning</small></span></a>
    </div>
  </div>`;
  const page = root.firstElementChild;
  const list = $('.trx-list', page), slot = $('.trx-src-slot', page), langs = $('.trx-langs', page);
  function drawLangs(all) {
    const more = all.filter(l => !TOP_LANGS.includes(l));
    langs.innerHTML = TOP_LANGS.filter(l => all.includes(l)).map(l => `<button type="button" class="chip" data-l="${esc(l)}" aria-pressed="${st.language === l}">${badgeLang(l)}${esc(l)}</button>`).join('')
      + (more.length ? `<select class="select chw-more" aria-label="Other languages"><option value="">Other…</option>${more.map(l => `<option value="${esc(l)}"${st.language === l ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>` : '');
  }
  function drawSrc() { slot.innerHTML = srcChip(_sources); }
  async function load() {
    list.replaceChildren(ui.skeleton('card', 3));
    try {
      const d = await overview(true);
      drawLangs(d.languages); drawSrc();
      const rows = d.projects || [];
      if (!rows.length) { list.replaceChildren(ui.empty({ icon: 'globe', title: 'Nothing translated yet', text: 'Paste a channel above — in about four minutes it is ready to review, and the first video one click away.' })); return; }
      list.innerHTML = rows.map(c => `<a class="card interactive chn-card trx-card" href="#/translate/${enc(c.id)}">
        <span class="trx-pair"><span class="chn-ph">${c.source_avatar ? `<img src="${esc(c.source_avatar)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : icon('globe', 20)}</span>
          ${icon('arrow-right', 14)}<span class="chn-ph">${c.photo ? `<img src="${esc(c.photo)}" alt="" loading="lazy">` : icon('image', 18)}</span></span>
        <span class="chn-txt"><b class="truncate">${esc(c.name)}</b>
          <small class="truncate">From ${esc(c.source_title || c.input)} · ${badgeLang(c.language)}</small>
          <span class="chn-prog"><span class="progress" style="--p:${(c.done / c.steps).toFixed(2)}"><i></i></span><span class="mono">${c.done}/${c.steps}</span>
          ${c.made ? `<span class="subtle">${plural(c.made, 'video')}</span>` : ''}${c.running && c.running.length ? '<span class="status run"><i class="dot"></i>working</span>' : ''}</span></span>
        <span class="subtle chn-when">${esc(fmt.ago(c.updated))}</span></a>`).join('');
    } catch (e) { list.replaceChildren(errBox(e, load)); }
  }
  page.addEventListener('click', e => {
    const lb = e.target.closest('.trx-langs .chip');
    if (lb) { st.language = lb.dataset.l; drawLangs(_langs || Object.keys(CODE)); return; }
    if (e.target.closest('[data-a=sources]')) { openSources({ onChange: drawSrc }); return; }
    if (e.target.closest('[data-a=go]')) go(false);
  });
  page.addEventListener('change', e => { if (e.target.closest('.chw-more') && e.target.value) { st.language = e.target.value; drawLangs(_langs || []); } });
  page.addEventListener('input', e => { if (e.target.id === 'trx-link') st.link = e.target.value; });
  page.addEventListener('keydown', e => { if (e.target.id === 'trx-link' && e.key === 'Enter') { e.preventDefault(); go(false); } });
  async function go(anyway = false) {
    if (st.busy) return;
    const link = st.link.trim();
    if (!link) { ui.toast('Paste the channel’s link', { kind: 'warn' }); $('#trx-link', page).focus(); return; }
    if (!looksLikeChannel(link) && /\s/.test(link)) { ui.toast('That isn’t a YouTube link', { kind: 'warn', description: 'Paste youtube.com/@name, or one of its videos.' }); return; }
    if (!st.language) { ui.toast('Pick your channel’s language', { kind: 'warn' }); return; }
    if (_sources && !_sources.connected && !anyway) {
      // without NexLev or Algrow YouTube is read directly — often refused, and then no transcripts: connect first
      openSources({ onChange: drawSrc, onAnyway: () => go(true) });
      return;
    }
    st.busy = true;
    const b = $('[data-a=go]', page);
    b.classList.add('loading'); b.disabled = true;
    try {
      const d = await api(API, { body: { link, language: st.language } });
      router.go(`/translate/${enc(d.project.id)}`);
    } catch (e) {
      ui.toast(e.message || 'Could not start it', { kind: 'err' });
      st.busy = false; b.classList.remove('loading'); b.disabled = false;
    }
  }
  load();
  setTimeout(() => { if (!st.link) $('#trx-link', page)?.focus(); }, 60);
  return () => {};
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// ONE CHANNEL — the setup's progress, then five panes
// ═══════════════════════════════════════════════════════════════════════════════════════════════
async function renderWorkspace(root, pid, query = {}) {
  const W = { pid, p: null, pane: '', timer: 0, destroyed: false, sig: '', lineSig: '', caps: {}, voices: null };
  root.innerHTML = `<div class="page wide chx trx"><div class="chx-loading">${ui.skeleton('line', 4).outerHTML || ''}</div></div>`;
  const page = root.firstElementChild;
  try { W.caps = (await overview()).caps || {}; } catch { W.caps = {}; }
  const fetchP = async () => (await api(A(pid))).project;
  try { W.p = await fetchP(); } catch (e) {
    page.replaceChildren(ui.empty({ icon: 'alert', title: 'This channel isn’t here', text: e.message, action: { label: 'Back', fn: () => router.go('/translate') } }));
    return () => {};
  }
  if (W.destroyed) return () => {};
  W.pane = PANES.some(s => s.id === query.s) ? query.s : 'source';
  page.innerHTML = `<header class="chx-head"></header><div class="trx-setup" aria-live="polite"></div>
    <div class="chx-body"><nav class="chx-steps" aria-label="Steps"></nav><section class="chx-panel" aria-live="polite"></section></div>`;
  const head = $('.chx-head', page), setupEl = $('.trx-setup', page), nav = $('.chx-steps', page), panel = $('.chx-panel', page);

  function setPane(id) {
    W.pane = id;
    history.replaceState(null, '', `#/translate/${enc(pid)}?s=${enc(id)}`);
    drawNav(); drawPanel();
    panel.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }
  function drawHead() {
    const p = W.p, src = p.source || {}, pic = p.picture || {};
    head.innerHTML = `
      <a class="btn ghost sm chx-back" href="#/translate">${icon('arrow-left', 16)}<span>Channels</span></a>
      <span class="trx-pair big"><span class="chx-ph">${src.avatar ? `<img src="${esc(src.avatar)}" alt="${esc(src.title || '')}" referrerpolicy="no-referrer">` : icon('globe', 22)}</span>
        ${icon('arrow-right', 16)}<span class="chx-ph">${pic.profile ? `<img src="${esc(fileUrl(pid, pic.profile, pic.at))}" alt="">` : icon('image', 22)}</span></span>
      <div class="chx-title"><h1 class="truncate">${esc(p.name)}</h1>
        <p class="subtle truncate">${badgeLang(p.language)} From <b>${esc(src.title || p.input)}</b>${src.provider_label ? ` · read through ${esc(src.provider_label)}` : ''}${p.spent ? ` · spent ${fmt.usd(p.spent)}` : ''}</p></div>
      <span class="spacer"></span>
      <button type="button" class="btn ghost icon sm chx-menu" aria-label="More">${icon('more', 18)}</button>`;
    $('.chx-menu', head).addEventListener('click', e => ui.menu(e.currentTarget, [
      { label: 'Run the whole setup again', icon: 'refresh', onClick: () => run('setup') },
      { label: 'Copy the folder’s path', icon: 'folder', onClick: () => copyText(`~/.frontier/translate/${pid}`) },
      { label: 'Put this channel aside', icon: 'trash', danger: true, onClick: async () => {
        if (!(await ui.confirm({ title: 'Put this channel aside?', text: 'It leaves your list (kept in ~/.frontier/translate/_deleted). Its style stays in your Styles library.', ok: 'Put aside', danger: true }))) return;
        try { await api(A(pid), { method: 'DELETE' }); router.go('/translate'); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
      } },
    ]));
  }
  function drawSetup() {
    const p = W.p, t = taskOf(p, 'setup');
    const order = (p.setup_order || []).flat();
    const labels = p.task_labels || {};
    if (!t || (t.state === 'done' && Date.now() / 1000 - (t.ended || 0) > 20)) { setupEl.innerHTML = ''; return; }
    const done = order.filter(n => (taskOf(p, n) || {}).state === 'done').length;
    const bad = order.filter(n => (taskOf(p, n) || {}).state === 'error');
    const live = isRun(t);
    setupEl.innerHTML = `<div class="card trx-setup-card${live ? ' run' : t.state === 'error' ? ' err' : ' ok'}">
      <div class="trx-setup-head">${live ? '<span class="spinner"></span>' : icon(t.state === 'error' ? 'alert' : 'check-circle', 18)}
        <b>${live ? 'Setting up your channel' : t.state === 'error' ? 'The setup stopped' : 'Your channel is set up'}</b>
        <span class="subtle mono">${done}/${order.length}</span><span class="spacer"></span>
        ${live ? '<span class="subtle">about four minutes — you can look around meanwhile</span>' : bad.length ? `<span class="chx-warn">${icon('alert', 13)} ${esc(bad.map(n => labels[n] || n).join(' · '))} — run it again on its panel</span>` : ''}</div>
      <div class="progress${live ? ' run' : ''}" style="--p:${(done / Math.max(1, order.length)).toFixed(2)}"><i></i></div>
      <ol class="trx-setup-steps">${order.map(n => { const s = taskOf(p, n) || {}; const k = s.state || 'queued';
        return `<li class="${esc(k)}" title="${esc(s.error || s.line || '')}">${k === 'running' ? '<span class="spinner"></span>' : k === 'done' ? icon('check', 13) : k === 'error' ? icon('alert', 13) : '<i class="dot"></i>'}<span>${esc(labels[n] || n)}</span></li>`; }).join('')}</ol>
      ${live && t.line ? `<p class="subtle trx-setup-line">${esc(t.line)}</p>` : t.state === 'error' && t.error ? `<p class="chx-warn">${esc(t.error)}</p>` : ''}
    </div>`;
  }
  function paneState(s) {
    const p = W.p;
    const ts = s.tasks.map(n => taskOf(p, n)).filter(Boolean);
    return { run: ts.some(isRun), err: ts.some(t => t.state === 'error'), done: !!(p.progress || {})[s.id] };
  }
  function drawNav() {
    nav.innerHTML = PANES.map((s, i) => {
      const x = paneState(s);
      return `<button type="button" class="chx-step${s.id === W.pane ? ' on' : ''}${x.done ? ' done' : ''}" data-s="${s.id}" aria-current="${s.id === W.pane ? 'step' : 'false'}">
        <span class="chx-num">${x.run ? '<span class="spinner" aria-hidden="true"></span>' : x.done ? icon('check', 14) : x.err ? icon('alert', 14) : i + 1}</span>
        <span class="chx-step-t"><b>${esc(s.label)}</b><small>${esc(x.run ? 'working…' : x.err && !x.done ? 'needs another try' : s.hint)}</small></span></button>`;
    }).join('');
  }
  nav.addEventListener('click', e => { const b = e.target.closest('.chx-step'); if (b) setPane(b.dataset.s); });

  // ── tasks ──
  async function run(task, body = {}, { quiet = false } = {}) {
    try { W.p = (await api(A(pid, `/run/${task}`), { body })).project; redraw(true); schedule(800); return true; }
    catch (e) { if (!quiet) ui.toast(e.message, { kind: 'err' }); return false; }
  }
  function taskBox(name, { title = 'Working…', estimate = '' } = {}) {
    const t = taskOf(W.p, name);
    if (!t) return '';
    if (isRun(t)) {
      const q = t.state === 'queued';
      return `<div class="chx-task run" data-task="${esc(name)}"><span class="spinner"></span><div><b>${esc(q ? `${title} — next in the setup` : title)}</b><p class="chx-task-line">${esc(q ? 'Waiting for the step before it…' : t.line || '')}</p>${estimate ? `<p class="subtle">${esc(estimate)}</p>` : ''}</div></div>`;
    }
    if (t.state === 'error') return `<div class="callout err chx-task" data-task="${esc(name)}">${icon('alert', 18)}<div class="callout-body"><b>That didn’t work</b><p>${esc(t.error || 'Unknown error')}</p></div></div>`;
    return '';
  }
  function schedule(ms = 2500) { clearTimeout(W.timer); if (!W.destroyed) W.timer = setTimeout(refresh, ms); }
  async function refresh() {
    if (W.destroyed || !root.isConnected) return;
    let p;
    try { p = await fetchP(); } catch { schedule(6000); return; }
    W.p = p; redraw(false);
    const t = taskOf(p, 'setup');
    if (anyRunning(p) || (t && t.state === 'done' && Date.now() / 1000 - (t.ended || 0) < 25)) schedule(anyRunning(p) ? 2500 : 6000);
    else if (copying(p)) schedule(10000);                    // a copy of their style is on its way: it shows when done
  }
  function copying(p) { return (p.copies || []).some(c => c.state === 'running'); }
  function sigs(p) {
    const t = Object.entries(p.tasks || {}).map(([k, v]) => `${k}:${v.state}`).sort().join('|');
    const cp = (p.copies || []).map(c => `${c.job}:${c.state}:${Math.floor((c.progress || 0) * 10)}:${c.slug}`).join(',');
    return { big: `${t}#${JSON.stringify(p.progress)}#${(p.picture || {}).at || ''}#${(p.picture || {}).banner_at || ''}#${cp}#${((p.style || {}).design || {}).base || ''}`, line: Object.entries(p.tasks || {}).map(([k, v]) => `${k}:${v.line}`).join('|') };
  }
  function editing() {
    const a = document.activeElement;
    return !!(a && panel.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && a.type !== 'checkbox' && a.type !== 'radio');
  }
  function redraw(force) {
    const s = sigs(W.p);
    if (force || s.big !== W.sig) {
      W.sig = s.big; W.lineSig = s.line;
      drawHead(); drawSetup(); drawNav();
      if (force || !editing()) drawPanel();
      return;
    }
    if (s.line !== W.lineSig) {
      W.lineSig = s.line;
      drawSetup();
      for (const el of $$('.chx-task.run', panel)) {
        const t = taskOf(W.p, el.dataset.task), ln = $('.chx-task-line', el);
        if (t && ln && t.state === 'running') ln.textContent = t.line || '';
      }
    }
  }
  async function save(path, body, method = 'POST') {
    const d = await api(A(pid, path), { method, body });
    W.p = d.project; redraw(true);
    return d;
  }
  function drawPanel() {
    const s = PANES.find(x => x.id === W.pane) || PANES[0], i = PANES.indexOf(s);
    const el = h(`<div class="chx-pane" data-step="${s.id}">
      <div class="chx-pane-head"><span class="chx-pane-n mono">${i + 1}/${PANES.length}</span><h2>${esc(s.label)}</h2></div>
      <div class="chx-pane-body"></div>
      <div class="chx-pane-foot">${i > 0 ? `<button type="button" class="btn ghost" data-go="${PANES[i - 1].id}">${icon('arrow-left', 16)}<span>${esc(PANES[i - 1].label)}</span></button>` : '<span></span>'}
        ${i < PANES.length - 1 ? `<button type="button" class="btn${(W.p.progress || {})[s.id] ? ' primary' : ''}" data-go="${PANES[i + 1].id}"><span>Next: ${esc(PANES[i + 1].label)}</span>${icon('arrow-right', 16)}</button>` : ''}</div>
    </div>`);
    const b = $('.chx-pane-body', el);
    try { PANEL[s.id](b); } catch (e) { console.error(e); b.replaceChildren(errBox(e)); }
    el.addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g) setPane(g.dataset.go); });
    panel.replaceChildren(el);
  }
  const need = (text, go) => `<div class="callout info">${icon('info', 18)}<div class="callout-body"><p>${esc(text)}</p>${go ? `<p class="fix"><button type="button" class="btn sm" data-go="${go}">Go there</button></p>` : ''}</div></div>`;
  const list = (title, xs) => (xs || []).length ? `<span class="overline">${esc(title)}</span><ul class="chd-list">${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';

  const PANEL = {
    // 1 ─ THEIR CHANNEL
    source(b) {
      const p = W.p, src = p.source || {}, a = p.analysis || {};
      const box = taskBox('research', { title: 'Reading the channel…', estimate: 'Under a minute: every video and its views, the thumbnails, what is said in their top five.' })
        + taskBox('analyze', { title: 'Studying their videos…', estimate: W.caps.watch ? 'One or two minutes — a video model watches their most popular video.' : 'About a minute.' });
      if (!src.video_count_read) {
        b.innerHTML = box || `<p>Frontier reads the channel: every long video with its views, the most popular and the newest, their thumbnails, what is said in their top videos.</p><button type="button" class="btn primary" data-a="research">${icon('search', 16)}<span>Read it</span></button>`;
        if ((taskOf(p, 'research') || {}).state === 'error') b.insertAdjacentHTML('beforeend', `<div class="chx-row"><button type="button" class="btn" data-a="research">${icon('refresh', 15)}<span>Try again</span></button><button type="button" class="btn ghost" data-a="sources">${icon('key', 15)}<span>Connect NexLev or Algrow</span></button></div>`);
        wireSource(b);
        return;
      }
      const top = (src.popular_rows || [])[0];
      const foot = (a.footage || []).map(f => `<div class="trx-bar"><span class="trx-bar-k">${esc(FOOT[f.kind] || f.kind)}</span><span class="trx-bar-t"><i style="width:${Math.max(3, Math.min(100, f.share || 0))}%"></i></span><span class="mono">${f.share || 0}%</span><small class="subtle">${esc(f.what || '')}</small></div>`).join('');
      const nar = a.narration || {};
      b.innerHTML = `${box}
        ${p.presenter_led ? `<div class="callout warn">${icon('avatar', 18)}<div class="callout-body"><b>A person talks to camera in their videos</b><p>${esc(a.presenter_note || 'Their host is on screen most of the time.')} AI Avatars → Channels rebuilds a channel like this with an AI host who looks and sounds native in ${esc(p.language)}.</p><p class="fix"><button type="button" class="btn sm" data-a="avatars">${icon('avatar', 14)}<span>Open it in AI Avatars</span></button></p></div></div>` : ''}
        <div class="card chx-src">
          <div class="chx-src-head"><img src="${esc(src.avatar || '')}" alt="" referrerpolicy="no-referrer">
            <div><b>${esc(src.title || '')}</b><small class="subtle">${esc(src.handle || '')} · ${views(src.subs)} subscribers · ${src.video_count_read || 0} long videos${src.country ? ' · ' + esc(src.country) : ''}</small>
            <div class="hstack" style="gap:12px">${src.url ? `<a class="link" href="${esc(src.url)}" target="_blank" rel="noopener">YouTube ${icon('arrow-up-right', 12)}</a>` : ''}<span class="subtle">read through ${esc(src.provider_label || src.provider || '')} · ${Object.keys(src.transcripts || {}).length} transcripts</span></div></div></div>
          ${a.summary ? `<p class="chx-pitch">${esc(a.summary)}</p>` : ''}
          ${a.niche ? `<dl class="chx-dl"><dt>Niche</dt><dd>${esc(a.niche)}</dd><dt>Audience</dt><dd>${esc(a.audience || '')}</dd><dt>A video is</dt><dd>${esc(a.format || '')}</dd>${(a.pillars || []).length ? `<dt>Keeps coming back to</dt><dd>${esc(a.pillars.join(' · '))}</dd>` : ''}${a.source_language ? `<dt>Language</dt><dd>${esc(a.source_language)}</dd>` : ''}</dl>` : ''}
        </div>
        ${a.summary ? `<div class="chx-cols">
          <div class="card chx-col"><span class="overline">How their videos are made</span>
            ${foot ? `<div class="trx-bars">${foot}</div>` : ''}
            <dl class="chx-dl">${[['Narrator', [nar.gender, nar.age, nar.tone, nar.pace && nar.pace + ' pace'].filter(Boolean).join(' · ')], ['On screen', a.graphics], ['Maps', a.maps], ['3D', a.animation_3d], ['Captions', a.captions], ['Music', a.music], ['Pace', a.pace], ['Thumbnails', a.thumbnails]].filter(x => x[1] && x[1] !== 'none').map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
            <p class="subtle">${a.watched ? `${icon('eye', 13)} A video model watched “${esc((top || {}).title || 'their top video')}” for this.` : 'Judged from their thumbnails, titles and transcripts (no video model watched it).'}</p></div>
          <div class="card chx-col">${list('Why it works', a.works)}${list('Where Frontier can do better', a.weak)}${list('Their best titles do this', a.title_patterns)}</div>
        </div>` : (taskOf(p, 'analyze') ? '' : `<div class="chx-row"><button type="button" class="btn primary" data-a="analyze">${icon('eye', 15)}<span>Study their videos</span></button></div>`)}
        <div class="card chx-src"><span class="overline">Most popular</span>
          <div class="chx-vgrid">${(src.popular_rows || []).slice(0, 12).map(v => `<a class="chx-v" href="https://www.youtube.com/watch?v=${enc(v.id)}" target="_blank" rel="noopener">
            <span class="media16x9"><img src="${(src.thumbs || []).includes(v.id) ? esc(fileUrl(pid, `source/thumbs/${v.id}.jpg`)) : esc(ytThumb(v.id))}" alt="" loading="lazy"><span class="media-badge mono">${views(v.views)}</span></span>
            <span class="clamp-2">${esc(v.title)}</span></a>`).join('')}</div>
          ${(src.latest_rows || []).length ? `<span class="overline">Newest</span><ul class="chx-latest">${src.latest_rows.map(v => `<li><span class="mono">${views(v.views)}</span><span class="truncate">${esc(v.title)}</span><span class="subtle">${esc(v.date || '')}</span></li>`).join('')}</ul>` : ''}
        </div>
        <div class="chx-actions hstack" style="gap:8px"><button type="button" class="btn ghost sm" data-a="research" ${running(p, 'research') ? 'disabled' : ''}>${icon('refresh', 15)}<span>Read again</span></button>
          <button type="button" class="btn ghost sm" data-a="analyze" ${running(p, 'analyze') ? 'disabled' : ''}>${icon('eye', 15)}<span>Study again</span></button></div>`;
      wireSource(b);
    },
    // 2 ─ YOUR STYLE
    style(b) {
      const p = W.p, S = p.style || {}, d = S.design, a = p.analysis || {};
      const box = taskBox('style', { title: 'Designing your style…', estimate: 'About a minute.' });
      if (!a.summary) { b.innerHTML = box + need('First Frontier studies their videos.', 'source'); return; }
      if (!d) {
        b.innerHTML = `${box}${box ? '' : '<p>Frontier makes your channel a style of its own — ✨ AI Style: every video gets a new look, designed for its title — and sets it up for your channel: the language, the narrator, how the scripts are written, the thumbnails. A fixed Frontier look is one click away.</p>'}
          <div class="chx-row"><input class="input chx-note" placeholder="Anything it must have? e.g. “lots of maps”, “darker”" maxlength="600"><button type="button" class="btn primary" data-a="style" ${running(p, 'style') ? 'disabled' : ''}>${icon('palette', 15)}<span>Design your style</span></button></div>`;
        $('[data-a=style]', b)?.addEventListener('click', () => run('style', { note: $('.chx-note', b).value }));
        return;
      }
      const ready = !!(S.name && p.style_exists);
      const on = Object.entries(d.switches || {}).filter(([, v]) => v).map(([k]) => SWITCH[k] || k);
      const cps = p.copies || [], cur = d.copied ? cps.find(c => c.slug === d.base) : null;
      const pct = c => `${Math.round((c.progress || 0) * 100)}%`;
      const crow = c => c.state === 'running'
        ? `<div class="trx-alt trx-crow run"><img src="${esc(c.thumb || '')}" alt="" loading="lazy" onerror="this.remove()"><div><b>Copying their style… ${pct(c)}</b><small class="subtle">${esc(c.line || 'Working')} · it shows here when it is ready</small><span class="progress trx-cprog" style="--p:${(c.progress || 0).toFixed(2)}"><i></i></span></div><span class="spacer"></span><a class="btn ghost xs" href="#/makestyle?w=copy">Details</a></div>`
        : c.state === 'ready' || c.state === 'draft'
          ? `<div class="trx-alt trx-crow${d.copied && d.base === c.slug ? ' on' : ''}"><img src="${esc(c.thumb || '')}" alt="" loading="lazy" onerror="this.remove()"><div><b>${esc(c.label || c.slug)}</b><small class="subtle">Copied 1:1 from «${esc(c.title || 'their video')}»${c.fidelity != null ? ` · fidelity ${esc(c.fidelity)}/10` : ''}${c.state === 'draft' ? ' · a draft: its sample did not render' : ''}</small></div><span class="spacer"></span>
            ${c.sample ? `<a class="btn ghost xs" href="/sample/${enc(c.slug)}" target="_blank" rel="noopener">${icon('play', 12)}<span>Look</span></a>` : ''}
            ${d.copied && d.base === c.slug ? `<span class="badge accent">${icon('check', 12)} Your style</span>` : `<button type="button" class="btn primary xs" data-copied="${esc(c.slug)}" ${running(p, 'style') ? 'disabled' : ''}>Use their style</button>`}</div>`
          : `<div class="trx-alt trx-crow"><img src="${esc(c.thumb || '')}" alt="" loading="lazy" onerror="this.remove()"><div><b>${c.state === 'error' ? 'The copy did not finish' : 'The copy stopped'}</b><small class="subtle">${esc(c.line || '')}</small></div><span class="spacer"></span><a class="btn ghost xs" href="#/makestyle?w=copy">Open</a></div>`;
      b.innerHTML = `${box}
        <div class="chx-cols">
          <div class="card chx-col"><span class="overline">Their videos</span><p>${esc(a.format || a.summary || '')}</p>
            <div class="chips">${(a.footage || []).slice(0, 5).map(f => `<span class="badge outline">${esc(FOOT[f.kind] || f.kind)} ${f.share || 0}%</span>`).join('')}</div>
            ${list('We keep', d.keep)}</div>
          <div class="card chx-col ours"><span class="overline">Your style · ${esc(d.name || '')}</span>
            ${d.copied ? `<div class="trx-base trx-copied">${cur && cur.thumb ? `<img src="${esc(cur.thumb)}" alt="" loading="lazy" onerror="this.remove()">` : ''}<div><span class="subtle">Their own look, copied 1:1</span><b>${esc(d.base_label || d.base)}</b>
              <span class="subtle">From «${esc((d.copied_from || {}).title || 'their video')}»${d.fidelity != null ? ` · fidelity ${esc(d.fidelity)}/10` : ''}</span>
              <span class="hstack" style="gap:12px">${cur && cur.sample ? `<a class="link" href="/sample/${enc(d.base)}" target="_blank" rel="noopener">${icon('play', 12)} See the look</a>` : ''}<a class="link" href="#/styles?s=${enc(d.base)}">${icon('arrow-up-right', 12)} Open in Styles</a></span></div></div>`
            : d.auto ? `<div class="trx-base trx-ai"><span class="trx-ai-ic">${icon('sparkles', 22)}</span><div><span class="subtle">A new look for every video</span><b>AI Style</b>
              <span class="subtle">Frontier’s look engine designs each video’s own world, palette, fonts, grade and transitions for its title — on Documentary’s real footage, articles, maps and sound.</span></div></div>`
            : `<div class="trx-base"><img src="/ref/${enc(d.base)}" alt="" loading="lazy" onerror="this.remove()"><div><span class="subtle">Built on Frontier’s</span><b>${esc(d.base_label || d.base)}</b>
              <a class="link" href="/sample/${enc(d.base)}" target="_blank" rel="noopener">${icon('play', 12)} See the look</a></div></div>`}
            <p class="chx-pitch">${esc(d.pitch || '')}</p>
            <ul class="chd-list">${(d.points || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
            ${list('Frontier does better', d.better)}
            ${on.length ? `<div class="chips">${on.map(x => `<span class="badge accent">${esc(x)}</span>`).join('')}</div>` : ''}
            ${d.thumbnail ? `<p class="subtle"><b>Thumbnails:</b> ${esc(d.thumbnail)}</p>` : ''}
            ${d.music ? `<p class="subtle"><b>Music:</b> ${esc(d.music)}</p>` : ''}
          </div>
        </div>
        ${ready ? `<div class="callout ok-ish">${icon('check', 18)}<div class="callout-body"><b>Your style is ready — ${esc(p.name)}</b><p>It is in your <a class="link" href="#/styles">Styles</a> library and every video of this channel is made in it${d.auto ? ' — each with a look of its own, designed for its title' : ''}. A new name, narrator or writing reaches it at once.</p></div></div>` : ''}
        ${d.copied ? `<p class="subtle trx-manual">${icon('palette', 13)}<span>Their look is used as the Style Copier copied it — with this channel’s language, narrator and writing. To change the look itself, open it in <a class="link" href="#/styles?s=${enc(d.base)}">Styles</a> → Refine with Claude Code.</span></p>`
          : `<div class="chx-row"><input class="input chx-note" placeholder="Change it? e.g. “more maps”, “real footage only”, “calmer”" maxlength="600">
          <button type="button" class="btn" data-a="again" ${running(p, 'style') ? 'disabled' : ''}>${icon('refresh', 15)}<span>Design again</span></button></div>`}
        ${cps.length ? `<div class="trx-alts trx-theirs"><span class="overline">Their own look, copied 1:1</span>${cps.map(crow).join('')}</div>` : ''}
        ${d.auto && !(d.alternatives || []).length ? '' : `<div class="trx-alts"><span class="overline">${d.auto ? 'Or one fixed Frontier look' : 'Other looks'}</span>
          ${d.auto ? '' : `<div class="trx-alt trx-ai"><span class="trx-ai-ic">${icon('sparkles', 18)}</span><div><b>AI Style</b><small class="subtle">A new look for every video, designed for its title — not one fixed look</small></div><span class="spacer"></span><button type="button" class="btn primary xs" data-base="ai" ${running(p, 'style') ? 'disabled' : ''}>Use AI Style</button></div>`}
          ${(d.alternatives || []).map(x => `<div class="trx-alt" data-id="${esc(x.base)}"><img src="/ref/${enc(x.base)}" alt="" loading="lazy" onerror="this.remove()"><div><b>${esc(x.label || x.base)}</b><small class="subtle">${esc(x.why || '')}</small></div><span class="spacer"></span><a class="btn ghost xs" href="/sample/${enc(x.base)}" target="_blank" rel="noopener">${icon('play', 12)}<span>Look</span></a><button type="button" class="btn xs" data-base="${esc(x.base)}" ${running(p, 'style') ? 'disabled' : ''}>Use this look</button></div>`).join('')}</div>`}
        <div class="card trx-copy"><span class="trx-copy-ic">${icon('palette', 20)}</span><div><b>Copy their style 1:1</b>
          <p class="subtle">The Style Copier studies their most popular video frame by frame and rebuilds its exact look as a new style in your Styles library (30 min – 3 h).</p></div>
          ${cps.some(c => c.state === 'running') ? `<span class="subtle">A copy is on its way — above.</span>` : `<button type="button" class="btn lg" data-a="copy">${icon('palette', 18)}<span>${cps.some(c => c.slug) ? 'Copy another video' : 'Copy their style'}</span></button>`}</div>
        <div class="card trx-narr"></div>
        <div class="card trx-writing"></div>`;
      // Design again keeps a look the creator picked; otherwise AI Style (also for a channel styled before 10-16)
      $('[data-a=again]', b)?.addEventListener('click', () => run('style', { note: $('.chx-note', b).value, base: d.auto ? '' : (d.asked_base || '') }));
      $$('[data-copied]', b).forEach(x => x.addEventListener('click', async () => {
        x.classList.add('loading'); x.disabled = true;
        try { await save('/style/copied', { slug: x.dataset.copied }); ui.toast('Your channel now uses their own look', { kind: 'ok', description: 'Every new video of this channel is made in it, in your language and with your narrator.' }); }
        catch (er) { ui.toast(er.message, { kind: 'err' }); x.classList.remove('loading'); x.disabled = false; }
      }));
      $$('[data-base]', b).forEach(x => x.addEventListener('click', () => run('style', { base: x.dataset.base, note: $('.chx-note', b).value })));
      $('[data-a=copy]', b)?.addEventListener('click', () => {
        const top = ((p.source || {}).popular || [])[0];
        import('./stylecopy.js').then(m => m.openCopyModal({ url: top ? `https://www.youtube.com/watch?v=${top}` : (p.source || {}).url || '' })).catch(e => ui.toast(e.message, { kind: 'err' }));
        schedule(20000);                                     // the copy shows here once it has started
      });
      basesList().then(rows => { $$('.trx-alt[data-id]', b).forEach(el => { const r = rows.find(x => x.id === el.dataset.id); if (r) $('b', el).textContent = r.label; }); });
      narrator($('.trx-narr', b));
      writing($('.trx-writing', b));
    },
    // 3 ─ NAME & PICTURE
    channel(b) {
      const p = W.p, I = p.identity || {}, pic = p.picture || {}, src = p.source || {};
      if (!(p.progress || {}).source && !(I.options || []).length) { b.innerHTML = taskBox('identity', { title: 'Naming your channel…' }) + need('First Frontier reads and studies their channel.', 'source'); return; }
      const cur = p.identity_now || {}, opts = I.options || [];
      const box = taskBox('identity', { title: 'Naming your channel…', estimate: 'About a minute.' });
      const vs = pic.variants || [];
      b.innerHTML = `${box}
        ${opts.length ? `<div class="chx-hosts">${opts.map((o, k) => `<div class="card chx-host${cur.channel_name === o.channel_name ? ' on' : ''}">
          <b class="chx-host-ch">${esc(o.channel_name)}</b><span class="subtle">${esc(o.handle)}</span>
          ${o.tagline ? `<p class="chx-tag">“${esc(o.tagline)}”</p>` : ''}<p class="subtle clamp-3"><i>${esc(o.why || '')}</i></p>
          <button type="button" class="btn ${cur.channel_name === o.channel_name ? 'primary' : ''} sm" data-pick="${k}">${cur.channel_name === o.channel_name ? `${icon('check', 14)}<span>${I.auto ? 'Picked for you' : 'Your name'}</span>` : 'Use this name'}</button></div>`).join('')}</div>` : (box ? '' : '<p>Three names that work as a brand in your language, with the handle, the About text and the keywords.</p>')}
        <div class="chx-row"><input class="input chx-note" placeholder="${opts.length ? 'Something else? e.g. “shorter”, “with the word Geschichte”' : 'Anything the name must have? (optional)'}" maxlength="600">
          <button type="button" class="btn${opts.length ? '' : ' primary'}" data-a="names" ${running(p, 'identity') ? 'disabled' : ''}>${icon('sparkles', 15)}<span>${opts.length ? 'Three new names' : 'Name the channel'}</span></button></div>
        ${cur.channel_name ? `<form class="card chx-hostform trx-idform"><div class="chx-form-head"><b>Your channel</b><span class="subtle">Edit anything, then save — it is what you paste into YouTube.</span></div>
          <div class="chx-grid2"><div class="field"><label class="field-label">Channel name</label><input class="input" name="channel_name" maxlength="80" required value="${esc(cur.channel_name)}"></div>
            <div class="field"><label class="field-label">Handle</label><input class="input" name="handle" maxlength="31" value="${esc(cur.handle || '')}"></div></div>
          <div class="field"><label class="field-label">Banner line</label><input class="input" name="tagline" maxlength="90" value="${esc(cur.tagline || '')}"></div>
          <div class="field"><label class="field-label">YouTube About text</label><textarea class="textarea" name="about" rows="6" maxlength="1500">${esc(cur.about || '')}</textarea><div class="field-hint trx-count"></div></div>
          <div class="field"><label class="field-label">Channel keywords (comma-separated)</label><input class="input" name="keywords" value="${esc((cur.keywords || []).join(', '))}"></div>
          <div class="chx-row"><button type="submit" class="btn primary">${icon('check', 15)}<span>Save</span></button></div></form>` : ''}
        <div class="card trx-pics"><div class="chx-auto-head">${icon('image', 18)}<b>Profile picture</b><span class="spacer"></span><span class="subtle">a new picture in the spirit of theirs — never a copy of their mark</span></div>
          ${taskBox('picture', { title: 'Drawing two profile pictures…', estimate: 'About a minute · ≈ $0.03–0.05 a picture.' })}
          ${W.caps.images === false ? `<div class="callout warn">${icon('key', 18)}<div class="callout-body"><b>No image service</b><p><a class="link" href="#/models">Add a kie.ai or WaveSpeed key in Models &amp; Keys</a>.</p></div></div>` : ''}
          ${(() => { const sel = vs[pic.pick]; return sel && sel.text && p.picture_text_now && sel.text !== p.picture_text_now
            ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><p>Your picture says “${esc(sel.text)}” — the channel is now “${esc(cur.channel_name)}”. Draw two new pictures for the new name.</p></div></div>` : ''; })()}
          <div class="trx-pic-row">
            ${src.avatar_file ? `<figure class="trx-pic theirs"><img src="${esc(fileUrl(pid, src.avatar_file))}" alt="Their profile picture"><figcaption class="subtle">theirs</figcaption></figure>${icon('arrow-right', 16)}` : ''}
            ${vs.map((v, k) => `<figure class="trx-pic${pic.pick === k ? ' on' : ''}"><img src="${esc(fileUrl(pid, v.file, v.at))}" alt="Picture ${k + 1}" loading="lazy">
              <figcaption><button type="button" class="btn ${pic.pick === k ? 'primary' : ''} xs" data-pic="${k}">${pic.pick === k ? `${icon('check', 12)}<span>${pic.auto ? 'Picked' : 'Yours'}</span>` : 'Use'}</button>
              ${v.ok === false ? `<span class="chx-warn" title="It reads “${esc(v.read || '')}”">${icon('alert', 12)} spelling</span>` : ''}</figcaption></figure>`).join('') || (running(p, 'picture') ? '' : '<p class="subtle">No pictures yet.</p>')}
          </div>
          <div class="chx-row"><input class="input chx-pnote" placeholder="Change something? e.g. “a compass instead”, “blue”, “no letters”" maxlength="400">
            <button type="button" class="btn${vs.length ? '' : ' primary'} sm" data-a="pics" ${running(p, 'picture') || !cur.channel_name ? 'disabled' : ''}>${icon('image', 14)}<span>${vs.length ? 'Draw two more' : 'Draw two pictures'}</span></button>
            ${pic.profile ? `<a class="link" href="${esc(fileUrl(pid, pic.profile))}" download="profile.jpg">Download profile.jpg</a>` : ''}</div>
        </div>
        <div class="card trx-banner"><div class="chx-auto-head">${icon('monitor', 18)}<b>Channel banner</b><span class="subtle">2560 × 1440</span><span class="spacer"></span>
            <button type="button" class="btn ghost xs" data-a="banner" ${running(p, 'banner') || !cur.channel_name ? 'disabled' : ''}>${icon('refresh', 13)}<span>${pic.banner ? 'Draw again' : 'Draw it'}</span></button></div>
          ${taskBox('banner', { title: 'Drawing the banner…', estimate: 'About a minute: a picture of the channel’s world, the name where every screen shows it.' })}
          ${pic.banner ? `<div class="chx-asset wide"><img src="${esc(fileUrl(pid, pic.banner, pic.banner_at))}" alt="Banner">
            ${pic.banner_phone ? `<span class="chx-phone" title="What a phone shows"><img src="${esc(fileUrl(pid, pic.banner_phone, pic.banner_at))}" alt="Banner on a phone"><small class="subtle">on a phone</small></span>` : ''}
            <p class="subtle">${pic.banner_words === false ? 'No bundled font writes this language — add the words in YouTube Studio, or keep the picture alone. ' : ''}<a class="link" href="${esc(fileUrl(pid, pic.banner))}" download="banner.jpg">Download banner.jpg</a></p></div>` : ''}
        </div>`;
      $('[data-a=names]', b).addEventListener('click', () => run('identity', { note: $('.chx-note', b).value }));
      $('[data-a=pics]', b).addEventListener('click', () => run('picture', { note: $('.chx-pnote', b).value }));
      $('[data-a=banner]', b)?.addEventListener('click', () => run('banner'));
      b.addEventListener('click', async e => {
        const pk = e.target.closest('[data-pick]');
        if (pk) { try { await save('/identity', { pick: +pk.dataset.pick }); ui.toast(`${opts[+pk.dataset.pick].channel_name} it is`, { kind: 'ok', description: 'The banner is drawn again with it.' }); schedule(1200); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
        const pc = e.target.closest('[data-pic]');
        if (pc) { try { await save('/picture/pick', { k: +pc.dataset.pic }); ui.toast('Profile picture set', { kind: 'ok' }); } catch (er) { ui.toast(er.message, { kind: 'err' }); } }
      });
      const f = $('.trx-idform', b);
      if (f) {
        const ab = $('textarea[name=about]', f), ac = $('.trx-count', f);
        const upd = () => { ac.textContent = `${ab.value.length} characters · YouTube allows 1,000`; ac.classList.toggle('chx-warn', ab.value.length > 1000); };
        ab.addEventListener('input', upd); upd();
        f.addEventListener('submit', async e => {
          e.preventDefault();
          const fd = new FormData(f), data = {};
          for (const [k, v] of fd.entries()) data[k] = v;
          data.keywords = String(data.keywords || '').split(',').map(x => x.trim()).filter(Boolean);
          try { await save('/identity', { data }); ui.toast('Saved', { kind: 'ok', timeout: 1500 }); schedule(1200); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        });
      }
    },
    // 4 ─ FIRST VIDEOS
    videos(b) {
      const p = W.p, vids = (p.titles || {}).videos || [];
      const box = taskBox('titles', { title: 'Translating their most popular titles…', estimate: 'About a minute.' }) + taskBox('one', { title: 'Planning your video…', estimate: 'Under a minute.' });
      if (!(p.source || {}).video_count_read) { b.innerHTML = box + need('First Frontier reads their channel.', 'source'); return; }
      const ready = !!((p.style || {}).name && p.style_exists);
      const own = `<div class="chx-row chx-own"><input class="input chx-own-t" placeholder="Your own title — any language, it is translated" maxlength="160" aria-label="Your own title"><button type="button" class="btn" data-a="own" ${running(p, 'one') ? 'disabled' : ''}>${icon('plus', 15)}<span>Add to the plan</span></button></div>`;
      if (!vids.length) {
        b.innerHTML = `${box}${box ? '' : '<p>Their five most popular videos, the titles written the way a native creator in your language writes them — each with what it covers. One click makes it.</p>'}
          <button type="button" class="btn primary" data-a="plan" ${running(p, 'titles') ? 'disabled' : ''}>${icon('film', 15)}<span>Translate their five most popular videos</span></button>${own}`;
        $('[data-a=plan]', b).addEventListener('click', () => run('titles', { n: 5 }));
        wireOwn(b);
        return;
      }
      const planned = vids.filter(v => v.state === 'planned');
      const first = planned[0];
      b.innerHTML = `${box}
        ${ready ? '' : need('Your style isn’t ready yet — it is made in the Style step; then every video can be made.', 'style')}
        ${first ? heroCard(first, p, ready) : ''}
        <div class="chx-vids">${vids.filter(v => v !== first).map((v, k) => videoCard(v, k, p, ready)).join('')}</div>
        <div class="chx-row"><button type="button" class="btn" data-a="more" ${running(p, 'titles') ? 'disabled' : ''}>${icon('plus', 15)}<span>Translate five more</span></button><span class="subtle">what took off on their channel lately first, then their all-time best</span></div>
        ${own}`;
      $('[data-a=more]', b).addEventListener('click', () => run('titles', { n: 5, more: true }));
      wireOwn(b);
      b.addEventListener('click', async e => {
        const card = e.target.closest('[data-key]');
        if (!card) return;
        const v = vids.find(x => x.key === card.dataset.key);
        if (!v) return;
        if (e.target.closest('[data-a=make]')) {
          const where = ($('.trx-where button[aria-pressed=true]', card) || {}).dataset?.w || 'local';
          makeVideo(v, +($('.chx-min', card) || {}).value || v.minutes, where, ($('.trx-thumbs', card) || { checked: true }).checked, e.target.closest('[data-a=make]'));
        } else if (e.target.closest('.trx-where button')) {
          const w = e.target.closest('.trx-where button');
          if (w.disabled) return;
          $$('.trx-where button', card).forEach(x => x.setAttribute('aria-pressed', String(x === w)));
        } else if (e.target.closest('[data-a=edit]')) editVideo(v);
        else if (e.target.closest('[data-a=back]')) { try { await save(`/videos/${enc(v.key)}/made`, { state: 'planned' }); } catch (er) { ui.toast(er.message, { kind: 'err' }); } }
        else if (e.target.closest('[data-a=drop]')) {
          if (!(await ui.confirm({ title: 'Take this video out of the plan?', text: v.title, ok: 'Take it out', danger: true }))) return;
          try { await save(`/videos/${enc(v.key)}`, {}, 'DELETE'); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        }
      });
    },
    // 5 ─ LAUNCH
    launch(b) {
      const p = W.p;
      b.innerHTML = `<div class="sk-lines">${'<div class="skeleton sk-line"></div>'.repeat(5)}</div>`;
      api(A(pid, '/launch')).then(d => {
        const k = d.kit || {}, pic = p.picture || {}, ap = p.autopilot || {}, idn = k.ideation || {};
        const made = ((p.titles || {}).videos || []).filter(v => v.state !== 'planned').length;
        const checked = (p.launch || {}).checked || {};
        const item = (id, ok, title, html) => `<li class="chx-li${ok || checked[id] ? ' ok' : ''}"><label class="chx-check"><input type="checkbox" data-c="${id}" ${ok || checked[id] ? 'checked' : ''}${ok ? ' disabled' : ''}><span>${icon('check', 12)}</span></label><div><b>${title}</b>${html || ''}</div></li>`;
        const row = (label, val) => val ? `<div class="chx-copyrow"><span>${esc(label)}</span><code class="truncate">${esc(val)}</code><button type="button" class="btn ghost xs" data-copy="${esc(val)}">${icon('copy', 13)}</button></div>` : '';
        b.innerHTML = `<ol class="chx-launch">
          ${item('yt', false, 'Create the channel on YouTube', k.channel_name ? row('Name', k.channel_name) + row('Handle', k.handle) : '<p class="subtle">Name it first (Name &amp; picture).</p>')}
          ${item('pics', false, 'Profile picture and banner', pic.profile ? `<div class="chx-launch-pics"><img class="round" src="${esc(fileUrl(pid, pic.profile, pic.at))}" alt=""><a class="link" href="${esc(fileUrl(pid, pic.profile))}" download="profile.jpg">profile.jpg</a>${pic.banner ? `<a class="link" href="${esc(fileUrl(pid, pic.banner))}" download="banner.jpg">banner.jpg</a>` : ''}</div>` : '<p class="subtle">Draw them in Name &amp; picture.</p>')}
          ${item('about', false, 'About text and keywords', k.about ? `<div class="chx-copybox"><pre>${esc(k.about)}</pre><button type="button" class="btn ghost xs" data-copy="${esc(k.about)}">${icon('copy', 13)}<span>Copy</span></button></div>${row('Keywords', (k.keywords || []).join(', '))}` : '<p class="subtle">Name the channel first.</p>')}
          ${item('videos', made > 0, 'The first video', `<p class="subtle">${made ? `${plural(made, 'video')} made or on the way.` : 'Make it in First videos.'}</p>`)}
        </ol>
        <div class="card chx-auto">
          <div class="chx-auto-head">${icon('workflow', 18)}<b>One new video every day</b><span class="spacer"></span>
            <label class="switch"><input type="checkbox" class="trx-ap" ${ap.on && ap.enabled !== false ? 'checked' : ''} ${W.caps.workflows ? '' : 'disabled'}><span class="sw-track"></span><span class="sw-label sr-only">Daily video</span></label></div>
          <p class="subtle">${W.caps.workflows ? 'Every day at this time the next planned video is made. When the plan runs out Frontier reads their channel again and translates the next five — what took off there lately first. It runs while Frontier is open (or as soon as it opens).' : 'Needs the Workflows update of Frontier.'}</p>
          <div class="chx-row"><label class="field-label" for="trx-ap-t">At</label><input id="trx-ap-t" class="input trx-ap-time" type="time" value="${esc(ap.time || '08:00')}" style="width:120px;flex:none">
            <select class="select trx-ap-where" aria-label="Where it renders"><option value="local"${ap.where !== 'cloud' ? ' selected' : ''}>On this computer</option><option value="cloud"${ap.where === 'cloud' ? ' selected' : ''}${W.caps.farm ? '' : ' disabled'}>In the cloud${W.caps.farm ? '' : ' (set up Cloud Render)'}</option></select>
            ${ap.workflow ? `<a class="link" href="#/workflows">Open in Workflows ${icon('arrow-right', 12)}</a>` : ''}</div>
          ${(k.desk || {}).connected
            ? `<label class="switch trx-desk"><input type="checkbox" class="trx-ap-desk" ${ap.desk ? 'checked' : ''} ${W.caps.workflows ? '' : 'disabled'}><span class="sw-track"></span><span class="sw-label">Send each video to my <a class="link" href="#/desk">upload desk</a></span></label>
               <p class="subtle trx-manual">${icon('shield', 13)}<span>Your uploader finds it there with its title, description, thumbnails and settings, uploads it by hand in YouTube Studio (public at 17:00) and ticks it off. Frontier never uploads by itself: Google closes whole accounts for automated uploads.</span></p>`
            : `<p class="subtle trx-manual">${icon('shield', 13)}<span>You upload — or the person you hire for it. Every finished video waits in <a class="link" href="#/projects">All Projects</a>; with an <a class="link" href="#/desk">upload desk</a> it also lands on a page for your uploader, with its title, description and thumbnails, and they tick it off. Frontier never uploads by itself: Google closes whole accounts for automated uploads.</span></p>`}
        </div>
        <div class="card chx-auto">
          <div class="chx-auto-head">${icon('bulb', 18)}<b>New ideas every morning</b><span class="spacer"></span>${idn.mine_followed ? `<span class="status ok"><i class="dot"></i>In Ideation${idn.linked ? ', linked to theirs' : ''}</span>` : ''}</div>
          ${idn.available ? (idn.mine_followed ? `<p class="subtle">Ideation reads your channel every morning and writes new titles in ${esc(p.language)}, in your style${idn.linked ? ` — and what takes off on ${esc((p.source || {}).title || 'their channel')} becomes an idea for you` : ''}. <a class="link" href="#/ideation">Open Ideation</a></p>`
            : `<p class="subtle">Once your channel is on YouTube, paste its link: Ideation writes new titles for it every morning in ${esc(p.language)}, linked to ${esc((p.source || {}).title || 'their channel')} so their new hits become your ideas.</p>
               <div class="chx-row"><input class="input trx-mine" type="url" placeholder="youtube.com/@your-new-channel" spellcheck="false"><button type="button" class="btn sm" data-a="ideation">${icon('plus', 14)}<span>Follow it in Ideation</span></button></div>`)
            : '<p class="subtle">Ideation reads channels through Algrow — connect it (the same key) to get new titles every morning.</p>'}
        </div>
        <div class="chx-row"><span class="spacer"></span><button type="button" class="btn${(p.launch || {}).done ? '' : ' primary'}" data-a="done">${icon('rocket', 15)}<span>${(p.launch || {}).done ? 'Launched ✓' : 'Mark as launched'}</span></button></div>`;
        b.addEventListener('click', async e => {
          const cp = e.target.closest('[data-copy]');
          if (cp) { copyText(cp.dataset.copy); return; }
          if (e.target.closest('[data-a=done]')) { try { await save('/launch', { done: !(W.p.launch || {}).done }, 'PUT'); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
          const ib = e.target.closest('[data-a=ideation]');
          if (ib) {
            const link = ($('.trx-mine', b).value || '').trim();
            if (!link) { ui.toast('Paste your channel’s link', { kind: 'warn' }); return; }
            ib.classList.add('loading'); ib.disabled = true;
            try { const r = await save('/ideation', { link }); ui.toast('Ideation follows your channel', { kind: 'ok', description: r.linked ? `Linked to ${(W.p.source || {}).title || 'theirs'}.` : '' }); }
            catch (er) { ui.toast(er.message, { kind: 'err' }); ib.classList.remove('loading'); ib.disabled = false; }
          }
        });
        b.addEventListener('change', async e => {
          const c = e.target.closest('[data-c]');
          if (c) { const all = { ...((W.p.launch || {}).checked || {}), [c.dataset.c]: c.checked }; try { await api(A(pid, '/launch'), { method: 'PUT', body: { checked: all } }); W.p.launch = { ...(W.p.launch || {}), checked: all }; c.closest('.chx-li').classList.toggle('ok', c.checked); } catch (er) { ui.toast(er.message, { kind: 'err' }); } return; }
          if (e.target.closest('.trx-ap, .trx-ap-time, .trx-ap-where, .trx-ap-desk')) {
            const on = $('.trx-ap', b).checked;
            const deskBox = $('.trx-ap-desk', b);
            const body = { on, time: $('.trx-ap-time', b).value || '08:00', where: $('.trx-ap-where', b).value };
            if (deskBox) body.desk = deskBox.checked;
            try {
              await save('/autopilot', body);
              ui.toast(on ? `Every day at ${body.time}` : 'Daily video off', { kind: 'ok', description: on ? (body.desk ? 'The next planned video is made each day and goes to your upload desk' : 'The next planned video is made each day') : '' });
            } catch (er) { ui.toast(er.message, { kind: 'err' }); if (e.target.closest('.trx-ap')) $('.trx-ap', b).checked = !on; }
          }
        });
      }).catch(e => b.replaceChildren(errBox(e)));
    },
  };

  // ── pieces ──
  function wireSource(b) {
    b.addEventListener('click', async e => {
      if (e.target.closest('[data-a=research]')) run('research');
      else if (e.target.closest('[data-a=analyze]')) run('analyze');
      else if (e.target.closest('[data-a=sources]')) openSources({});
      else if (e.target.closest('[data-a=avatars]')) {
        const btn = e.target.closest('[data-a=avatars]');
        btn.classList.add('loading'); btn.disabled = true;
        try {
          const d = await api('/api/avatar-channels', { body: { mode: 'translate', language: W.p.language, url: W.p.input } });
          router.go(`/avatars/c/${enc(d.channel.id)}`);
        } catch (er) { ui.toast(er.message, { kind: 'err' }); btn.classList.remove('loading'); btn.disabled = false; }
      }
    });
  }
  function wireOwn(b) {
    const inp = $('.chx-own-t', b), btn = $('[data-a=own]', b);
    const add = () => { const t = inp.value.trim(); if (t.length < 4) { ui.toast('Write the title first', { kind: 'warn' }); inp.focus(); return; } run('one', { title: t }); };
    btn?.addEventListener('click', add);
    inp?.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
  }
  function based(v, p) {
    if (!v.based_on) return '<p class="chx-based subtle">Your own title</p>';
    const thumbs = ((p.source || {}).thumbs || []);
    return `<p class="chx-based"><img src="${thumbs.includes(v.based_on) ? esc(fileUrl(pid, `source/thumbs/${v.based_on}.jpg`)) : esc(ytThumb(v.based_on))}" alt="" loading="lazy">
      <span>Their <a class="link" href="https://www.youtube.com/watch?v=${enc(v.based_on)}" target="_blank" rel="noopener">${esc(v.based_title)}</a><br><span class="subtle">${views(v.based_views)} views${v.based_minutes ? ` · ${v.based_minutes} min` : ''}${v.based_date ? ` · ${esc(v.based_date.slice(0, 4))}` : ''}</span></span></p>`;
  }
  function makeControls(v, ready, big) {
    const mins = [5, 8, 10, 12, 15, 20, 25, 30, 40].concat([v.minutes]).filter((x, i, a) => x && a.indexOf(x) === i).sort((a, b) => a - b);
    return `<select class="select chx-min" aria-label="Length">${mins.map(m => `<option value="${m}"${m === v.minutes ? ' selected' : ''}>${m} min</option>`).join('')}</select>
      <span class="seg trx-where" role="group" aria-label="Where it renders"><button type="button" data-w="local" aria-pressed="true">${icon('monitor', 14)}This computer</button><button type="button" data-w="cloud" aria-pressed="false" ${W.caps.farm ? '' : 'disabled title="Set up Cloud Render first"'}>${icon('cloud', 14)}Cloud</button></span>
      <label class="trx-check"><input type="checkbox" class="trx-thumbs" checked><span>Thumbnail like theirs</span></label>
      <button type="button" class="btn primary${big ? ' lg' : ' sm'}" data-a="make" ${ready ? '' : 'disabled'}>${icon('video', big ? 16 : 14)}<span>${big ? 'Make the first video' : 'Make this video'}</span></button>`;
  }
  function beats(v) {
    return (v.beats || []).length || v.hook ? `<details class="chx-vid-more"><summary>What it covers${v.from_transcript ? ' — from their video' : ''}</summary>
      ${v.hook ? `<p><span class="overline">Opens with</span><br>${esc(v.hook)}</p>` : ''}
      ${(v.beats || []).length ? `<ol>${v.beats.map(o => `<li>${esc(o)}</li>`).join('')}</ol>` : ''}</details>` : '';
  }
  function heroCard(v, p, ready) {
    return `<div class="card trx-hero" data-key="${esc(v.key)}">
      <span class="overline">${icon('sparkles', 13)} Your first video</span>
      <div class="trx-hero-t"><b>${esc(v.title)}</b>${v.title_en ? `<small class="subtle">${esc(v.title_en)}</small>` : ''}</div>
      ${based(v, p)}${beats(v)}
      <div class="chx-vid-act trx-hero-act">${makeControls(v, ready, true)}<span class="spacer"></span>
        <button type="button" class="btn ghost xs" data-a="edit">${icon('edit', 13)}<span>Edit</span></button>
        <button type="button" class="btn ghost xs icon" data-a="drop" aria-label="Take it out">${icon('trash', 13)}</button></div>
    </div>`;
  }
  function videoCard(v, k, p, ready) {
    const made = v.state !== 'planned';
    return `<div class="card chx-vid${made ? ' made' : ''}" data-key="${esc(v.key)}">
      <div class="chx-vid-top"><span class="chx-vn mono">${k + 2}</span><div class="chx-vid-t"><b>${esc(v.title)}</b>${v.title_en ? `<small class="subtle">${esc(v.title_en)}</small>` : ''}</div>
        ${v.own ? '<span class="badge accent">your title</span>' : ''}</div>
      ${based(v, p)}${beats(v)}
      <div class="chx-vid-act">${made ? `<span class="status ok"><i class="dot"></i>${v.how === 'workflow' ? 'Sent by the daily workflow' : v.how === 'cloud' ? 'On its way in the cloud' : 'In the queue / made'}</span>${v.slug ? `<a class="link" href="#/${v.how === 'cloud' ? 'cloud' : 'progress/' + enc(v.slug)}">Follow it</a>` : ''}<button type="button" class="btn ghost xs" data-a="back">Put back in the plan</button>`
        : makeControls(v, ready, false)}
        <span class="spacer"></span><button type="button" class="btn ghost xs" data-a="edit">${icon('edit', 13)}<span>Edit</span></button>
        <button type="button" class="btn ghost xs icon" data-a="drop" aria-label="Take it out">${icon('trash', 13)}</button></div>
    </div>`;
  }
  function editVideo(v) {
    const body = h(`<form class="vstack" style="gap:14px">
      <div class="field"><label class="field-label">Title</label><input class="input" name="title" maxlength="100" value="${esc(v.title)}" required><div class="field-hint">${esc(v.title_en || '')}</div></div>
      <div class="field"><label class="field-label">Opens with</label><textarea class="textarea" name="hook" rows="3">${esc(v.hook || '')}</textarea></div>
      <div class="field"><label class="field-label">What it covers (one per line)</label><textarea class="textarea" name="beats" rows="7">${esc((v.beats || []).join('\n'))}</textarea></div>
    </form>`);
    const foot = h(`<div style="display:contents"><button type="button" class="btn" data-a="c">Cancel</button><button type="button" class="btn primary" data-a="s">Save</button></div>`);
    const m = ui.modal({ title: 'Edit the video', body, footer: foot, size: 'md' });
    $('[data-a=c]', foot).addEventListener('click', () => m.close());
    $('[data-a=s]', foot).addEventListener('click', async () => {
      const fd = new FormData(body);
      try { await save(`/videos/${enc(v.key)}`, { title: fd.get('title'), hook: fd.get('hook'), beats: String(fd.get('beats') || '').split('\n') }, 'PUT'); m.close(); }
      catch (er) { ui.toast(er.message, { kind: 'err' }); }
    });
  }
  async function makeVideo(v, minutes, where, thumbs, btn) {
    if (btn) { btn.classList.add('loading'); btn.disabled = true; }
    try {
      const d = await api(A(pid, `/videos/${enc(v.key)}/run?minutes=${minutes || ''}&thumbs=${thumbs ? 1 : 0}&where=${where}`));
      const r = await api(d.post, { body: d.body });
      const slug = where === 'cloud' ? ((r.run || {}).slug || '') : (((r.queued || [])[0] || {}).slug || '');
      await save(`/videos/${enc(v.key)}/made`, { slug, how: where });
      ui.toast(where === 'cloud' ? 'On its way to the cloud' : 'In the queue', { kind: 'ok', description: v.title,
        action: slug ? { label: 'Follow it', fn: () => router.go(where === 'cloud' ? '/cloud' : `/progress/${enc(slug)}`) } : null });
    } catch (e) { ui.toast(e.message || 'Could not start it', { kind: 'err' }); if (btn) { btn.classList.remove('loading'); btn.disabled = false; } }
  }
  function narrator(box) {
    const p = W.p, v = p.voice || {};
    box.innerHTML = `<div class="chx-auto-head">${icon('voice', 18)}<b>The narrator</b><span class="spacer"></span>
        <button type="button" class="btn ghost xs" data-a="voices">${icon('voice', 13)}<span>${v.voice_id ? 'Change' : 'Pick a voice'}</span></button></div>
      ${taskBox('voice', { title: 'Finding a narrator…' })}
      ${v.voice_id ? `<div class="chx-row trx-voice-now"><button type="button" class="btn icon round sm" data-a="hear" ${v.preview ? '' : 'disabled'} aria-label="Play">${icon('play', 14)}</button>
        <div><b>${esc(v.name || v.voice_id)}</b> <span class="subtle">· ${esc(v.provider)}${v.auto ? ' · picked for you' : ''}</span></div></div>` : '<p class="subtle">No narrator yet.</p>'}`;
    let audio = null;
    $('[data-a=hear]', box)?.addEventListener('click', e => {
      const btn = e.currentTarget;
      if (audio) { audio.pause(); audio = null; btn.innerHTML = icon('play', 14); return; }
      audio = new Audio(v.preview); btn.innerHTML = icon('pause', 14);
      audio.addEventListener('ended', () => { audio = null; btn.innerHTML = icon('play', 14); });
      audio.play().catch(() => { audio = null; btn.innerHTML = icon('play', 14); ui.toast('That sample would not play', { kind: 'warn' }); });
    });
    $('[data-a=voices]', box).addEventListener('click', openVoices);
  }
  function openVoices() {
    const p = W.p;
    const body = h(`<div class="chx-voices"><div class="sk-lines">${'<div class="skeleton sk-line"></div>'.repeat(5)}</div></div>`);
    const m = ui.modal({ title: `A narrator in ${p.language}`, subtitle: 'Play a few, keep one — every video of this channel speaks with it.', size: 'lg', body });
    let audio = null;
    const stop = () => { if (audio) { audio.pause(); audio = null; } $$('.chx-play', body).forEach(x => { x.innerHTML = icon('play', 14); }); };
    api(A(pid, '/voices')).then(d => {
      const picked = d.picked || {};
      if (!(d.voices || []).length) { body.innerHTML = `<div class="callout warn">${icon('key', 18)}<div class="callout-body"><b>No ${esc(p.language)} voices found</b><p>${esc((d.errors || []).join(' · ') || 'Add an ElevenLabs or ai33 key in Models & Keys.')}</p></div></div>`; return; }
      body.innerHTML = d.voices.map((v, k) => `<div class="row chx-voice${picked.voice_id === v.id ? ' on' : ''}">
        <button type="button" class="btn icon round sm chx-play" data-k="${k}" aria-label="Play ${esc(v.name)}">${icon('play', 14)}</button>
        <div class="row-main"><div class="row-title">${esc(v.name)} <span class="subtle">· ${esc(v.provider_label || v.provider)}${v.native ? '' : ' · not native'}</span></div>
          <div class="row-meta">${esc([v.gender, v.age, v.accent].filter(Boolean).join(' · '))}${v.description ? ' — ' + esc(v.description) : ''}</div></div>
        <div class="row-side"><button type="button" class="btn sm${picked.voice_id === v.id ? ' primary' : ''}" data-use="${k}">${picked.voice_id === v.id ? 'Picked' : 'Use'}</button></div></div>`).join('');
      body.addEventListener('click', async e => {
        const pl = e.target.closest('.chx-play');
        if (pl) {
          const was = audio && audio._k === pl.dataset.k;
          stop();
          if (was) return;
          const v = d.voices[+pl.dataset.k];
          audio = new Audio(v.preview); audio._k = pl.dataset.k; pl.innerHTML = icon('pause', 14);
          audio.addEventListener('ended', stop);
          audio.play().catch(() => { stop(); ui.toast('That sample would not play', { kind: 'warn' }); });
          return;
        }
        const u = e.target.closest('[data-use]');
        if (u) {
          const v = d.voices[+u.dataset.use];
          try { await save('/voice', { provider: v.provider, voice_id: v.id, name: v.name, gender: v.gender, preview: v.preview }); stop(); m.close(); ui.toast(`${v.name} narrates ${W.p.name}`, { kind: 'ok' }); }
          catch (er) { ui.toast(er.message, { kind: 'err' }); }
        }
      });
    }).catch(e => body.replaceChildren(errBox(e)));
  }
  function writing(box) {
    const p = W.p, c = p.craft || {};
    box.innerHTML = `<div class="chx-auto-head">${icon('edit', 18)}<b>How the scripts are written</b><span class="spacer"></span>
        <button type="button" class="btn ghost xs" data-a="craft" ${running(p, 'craft') ? 'disabled' : ''}>${icon('refresh', 13)}<span>${c.text ? 'Learn again' : 'Learn it'}</span></button></div>
      ${taskBox('craft', { title: 'Reading how they write…', estimate: 'About a minute.' })}
      ${c.text ? `<p class="subtle">${esc(c.summary || 'Learned from their most-watched videos.')}</p>
        <details class="trx-craft"><summary>Read or edit the writing notes</summary><textarea class="textarea chx-craft" rows="16" spellcheck="false" maxlength="12000">${esc(c.text)}</textarea>
          <div class="chx-row"><button type="button" class="btn primary sm" data-a="save">${icon('check', 14)}<span>Save</span></button></div></details>`
        : running(p, 'craft') ? '' : '<p class="subtle">Learned from what is said in their most-watched videos — the hook, the shape, the voice. Every script of your channel follows it.</p>'}`;
    $('[data-a=craft]', box).addEventListener('click', () => run('craft'));
    $('[data-a=save]', box)?.addEventListener('click', async () => {
      try { await save('/craft', { text: $('.chx-craft', box).value }, 'PUT'); ui.toast('Saved — the next script follows it', { kind: 'ok', timeout: 1800 }); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
    });
  }

  drawHead(); drawSetup(); drawNav(); drawPanel();
  W.sig = sigs(W.p).big; W.lineSig = sigs(W.p).line;
  if (anyRunning(W.p)) schedule(1500);
  else if (copying(W.p)) schedule(10000);
  const onFocus = () => { if (!W.destroyed) refresh(); };
  window.addEventListener('focus', onFocus);
  return () => { W.destroyed = true; clearTimeout(W.timer); window.removeEventListener('focus', onFocus); };
}

export default {
  id: 'translate',
  title: 'Translate a channel',
  icon: 'globe',
  async render(root, route) {
    const params = (route && route.params) || [];
    const q = (route && route.query) || {};
    if (params[0]) return renderWorkspace(root, params[0], q);
    return renderHome(root, q);
  },
};
