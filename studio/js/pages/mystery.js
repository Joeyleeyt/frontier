// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/mystery.js — Mystery Engine (#/mystery, #/mystery/<film>)
// A title and a script → a documentary film directed on the helper machine: the facts are checked and the script comes
// back to be approved, then the film is made and lands here. The routes: mysteryweb/api.py. Classes start with my-.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, ui, icon, router, copyText } from '../core.js';

const GDOC = /^https?:\/\/docs\.google\.com\/document\/\S+$/;
const DRAFT = 'fs.mysteryDraft';
const BUSY = ['queued', 'writing', 'building'];
const EMPTY = { title: '', script: '', minutes: 5, identity: '', identity_new: '', look: '', voice: 'Brian', notes: '', mode: '' };
let S = null;

const STATE = {
  queued: ['In line', ''], writing: ['Writing the script', 'run'], review: ['Needs your approval', 'accent'],
  building: ['Making the film', 'run'], done: ['Finished', 'ok'], failed: ['Stopped with a problem', 'err'],
  cancelled: ['Stopped', ''], limit: ['Waiting for Claude', 'warn'],
};
const ago = t => {
  if (!t) return '';
  const s = Date.now() / 1000 - t;
  if (s < 90) return 'just now';
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return new Date(t * 1000).toLocaleDateString();
};
const len = s => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '');
const url = (id, x = '') => `/api/mystery/films/${encodeURIComponent(id)}${x}`;
const lines = v => (Array.isArray(v) ? v : v ? [v] : []).map(x => (typeof x === 'string' ? x : Object.values(x || {}).join(' — '))).filter(Boolean);
const list = v => `<ul class="my-ul">${lines(v).map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
const badge = f => {
  const [t, k] = STATE[f.state] || [f.state || '', ''];
  return `<span class="badge ${k}">${esc(t)}</span>`;
};

function stepsHtml(f, big) {
  const names = S.info.steps || [];
  if (!names.length || ['cancelled'].includes(f.state)) return '';
  const at = f.state === 'done' ? names.length : f.state === 'queued' ? -1 : f.state === 'review' ? 2 : (f.step || 0);
  return `<ol class="my-steps${big ? ' big' : ''}" aria-label="Steps">${names.map((n, i) =>
    `<li class="${i < at ? 'did' : i === at && f.state !== 'review' ? 'now' : ''}" title="${esc(n)}"><i></i>${big ? `<span>${esc(n)}</span>` : ''}</li>`).join('')}</ol>`;
}

// ── the order ──
function orderHtml() {
  const d = S.draft, I = S.info;
  const opt = (rows, v) => rows.map(r => `<option value="${esc(r.id)}"${r.id === v ? ' selected' : ''}>${esc(r.label)}</option>`).join('');
  const words = d.script.trim() ? d.script.trim().split(/\s+/).length : 0;
  const modes = I.modes || [], mode = modes.find(m => m.id === (d.mode || '')) || modes[0];
  return `<section class="card pad my-order">
    ${modes.length ? `<div class="field"><span class="field-label">Mode</span>
      <div class="chips my-mode">${modes.map(m => `<button type="button" class="chip" data-mode="${esc(m.id)}" aria-pressed="${m === mode}">${esc(m.label)}</button>`).join('')}</div>
      <span class="field-hint my-modehint">${esc(mode.about)}</span></div>` : ''}
    <label class="field"><span class="field-label">Title</span>
      <input class="input my-title" maxlength="200" placeholder="Merle Haggard's Ranch: The Place He Never Left" value="${esc(d.title)}"></label>
    <label class="field"><span class="field-label">Script <span class="opt">— paste the text, or a Google Docs link</span></span>
      <textarea class="textarea my-script" rows="9" placeholder="Paste the script here. A Google Docs link works too, when the doc is shared as &quot;Anyone with the link&quot;.">${esc(d.script)}</textarea>
      <span class="field-hint my-words">${wordsLine(words, d.mode)}</span></label>
    <div class="field my-len"${d.mode === 'movie' ? ' hidden' : ''}><span class="field-label">Length of the film</span>
      <div class="chips my-min">${(I.minutes || []).map(m => `<button type="button" class="chip" data-m="${m}" aria-pressed="${m === d.minutes}">${m} min</button>`).join('')}</div></div>
    <div class="field-row">
      <label class="field"><span class="field-label">Channel look</span>
        <select class="select my-ident"><option value="">Pick one…</option>${opt(I.identities || [], d.identity)}<option value="+"${d.identity === '+' ? ' selected' : ''}>+ A new channel look</option></select>
        <span class="field-hint">Fonts, captions and camera of the channel. Always the same one for the same channel.</span></label>
      <label class="field"><span class="field-label">Voice</span>
        <select class="select my-voice">${(I.voices || []).map(v => `<option value="${esc(v.name)}"${v.name === d.voice ? ' selected' : ''}>${esc(v.name)} — ${esc(v.about)}</option>`).join('')}</select></label>
      <label class="field"><span class="field-label">Title style</span>
        <select class="select my-look">${opt(I.looks || [], d.look)}</select>
        <span class="field-hint">What the big words are made of in this film.</span></label>
    </div>
    <label class="field my-newident"${d.identity === '+' ? '' : ' hidden'}><span class="field-label">Name of the new channel look</span>
      <input class="input my-identname" maxlength="40" placeholder="e.g. Ohio History" value="${esc(d.identity_new)}"></label>
    <label class="field"><span class="field-label">Notes <span class="opt">— optional</span></span>
      <textarea class="textarea my-notes" rows="2" maxlength="4000" placeholder="Anything the film must show or leave out">${esc(d.notes)}</textarea></label>
    <div class="my-go"><button type="button" class="btn primary lg my-start">${icon('film', 18)}<span>Start the film</span></button>
      <span class="muted">First you get the checked script to approve. The film is made after that.</span></div>
  </section>`;
}
function wordsLine(n, mode) {
  const movie = mode === 'movie';
  if (!n) return movie ? 'Movie mode makes the film from your whole script, so paste the script.'
    : 'No script? Then the film is researched and written from the title alone.';
  const m = n / 156, about = m < 1.2 ? '1 minute' : Math.round(m) + ' minutes';
  return movie ? `${n.toLocaleString()} words: the whole script becomes the film, about ${about} long.`
    : `${n.toLocaleString()} words, about ${about} when read. It is cut to the length you pick.`;
}
const countWords = t => t.trim() ? t.trim().split(/\s+/).length : 0;

// ── a film in the list ──
function rowHtml(f) {
  const poster = f.state === 'done' || f.version ? `<img src="${url(f.id, '/poster')}?v=${f.version || 1}" alt="" loading="lazy">` : icon('film', 22);
  const line = f.state === 'failed' ? f.error : f.state === 'review' ? 'The script is ready. Read it and approve it.'
    : f.state === 'done' ? `${len(f.duration)} · finished ${ago(f.finished)}` : BUSY.includes(f.state) ? (f.step_text || f.last || 'Waiting for its turn') : f.last;
  return `<a class="card interactive my-row" href="#/mystery/${esc(f.id)}" data-id="${esc(f.id)}">
    <span class="my-thumb">${poster}</span>
    <span class="my-mid"><b>${esc(f.title)}</b><span class="muted my-line">${esc(line || '')}</span>${BUSY.includes(f.state) || f.state === 'review' || f.state === 'limit' ? stepsHtml(f) : ''}</span>
    <span class="my-end">${badge(f)}<span class="muted">${f.mode === 'movie' ? 'Movie mode · ' : ''}${esc(f.minutes)} min · ${esc(ago(f.created))}</span></span></a>`;
}
function listHtml() {
  const L = S.info.films || [];
  return `<div class="my-listhead"><h2>Your films</h2>${S.info.waking ? `<span class="muted my-wake"><i class="my-spin"></i>The film server is waking up, this takes up to a minute</span>` : ''}</div>
    ${L.length ? L.map(rowHtml).join('') : `<p class="muted">${S.info.waking ? '' : 'No films yet.'}</p>`}`;
}

// ── one film ──
function askBox(id, title, hint, button) {
  return `<div class="my-ask"><label class="field"><span class="field-label">${title}</span>
    <textarea class="textarea my-text" data-key="${id}" rows="3" maxlength="6000" placeholder="${esc(hint)}">${esc(S.texts[id] || '')}</textarea></label>
    <button type="button" class="btn" data-do="change" data-key="${id}">${icon('edit', 16)}<span>${button}</span></button></div>`;
}
function reviewHtml(f) {
  const r = f.review;
  if (!r) return '';
  const ask = f.state === 'review';
  const waits = (f.sent || []).length;
  const body = `${lines(r.changes).length ? `<h3>What changed from your script</h3>${list(r.changes)}` : ''}
    ${lines(r.unsure).length ? `<h3>Could not be confirmed</h3>${list(r.unsure)}` : ''}
    <h3>The script <span class="muted">${esc(r.words || '')}${r.words ? ' words' : ''}${r.seconds ? ` · about ${len(r.seconds)}` : ''}</span></h3>
    <div class="my-scripttext">${esc(r.script || '')}</div>
    ${lines(r.ideas).length ? `<h3>The film's own pictures</h3>${list(r.ideas)}` : ''}
    ${lines(r.footage).length ? `<h3>Footage</h3>${list(r.footage)}` : ''}
    ${lines(r.sources).length ? `<details><summary>Sources (${lines(r.sources).length})</summary>${list(r.sources)}</details>` : ''}`;
  if (!ask) return `<details class="card pad my-panel"><summary><b>The approved script</b></summary>${body}</details>`;
  return `<section class="card pad my-panel my-review"><header><h2>Read the script, then approve it</h2>
      <p class="muted">Nothing is recorded yet. After your approval the voice, the footage and the film are made.</p></header>${body}
    <div class="my-decide">${waits ? `<span class="muted"><i class="my-spin"></i>Sent. It starts in a moment.</span>`
      : `<button type="button" class="btn primary lg" data-do="approve">${icon('check', 18)}<span>Approve and make the film</span></button>
      ${askBox('review', 'Or ask for a change first', 'e.g. Leave out the part about the divorce. Start with the boxcar.', 'Send the change')}`}</div></section>`;
}
function doneHtml(f) {
  if (!f.version) return '';
  const d = f.done || {};
  const part = (t, v) => (lines(v).length ? `<h3>${t}</h3>${list(v)}` : '');
  return `<section class="card pad my-panel"><video class="my-player" controls playsinline preload="metadata" poster="${url(f.id, '/poster')}?v=${f.version}" src="${url(f.id, '/film')}?v=${f.version}"></video>
    <div class="my-actions"><a class="btn primary" href="${url(f.id, '/film')}?dl=1" download>${icon('download', 16)}<span>Download the film</span></a>
      <span class="muted">${len(f.duration)} · ${f.size ? Math.round(f.size / 1e6) + ' MB' : ''}</span></div>
    ${part('Please listen to these places', d.listen)}${part('Weaker than it should be', d.weaker)}${part('Not verified', d.unsure)}${part('Different from the approved script', d.changes)}
    ${lines(d.credits).length ? `<details class="my-credits"><summary>Footage credits (${lines(d.credits).length})</summary>${list(d.credits)}<button type="button" class="btn sm" data-do="credits">Copy the credits</button></details>` : ''}
    ${f.state === 'done' && !f.closed ? ((f.sent || []).length ? `<span class="muted"><i class="my-spin"></i>Sent. It starts in a moment.</span>`
      : askBox('fix', 'Something to fix?', 'Write the time and what is wrong, e.g. 1:24 the photo is not his brother.', 'Send the fix')) : ''}
    ${f.closed ? '<p class="muted">The working files of this film were cleaned up after five days, so it can no longer be changed.</p>' : ''}</section>`;
}
function filmHtml(f) {
  const busy = BUSY.includes(f.state);
  const say = f.state === 'limit' ? `Claude's usage limit is reached${f.limit_until ? `, it opens again about ${new Date(f.limit_until * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : ''}. The film goes on by itself.`
    : f.state === 'failed' ? f.error : f.state === 'queued' ? 'Waiting for its turn. One film is made at a time.' : busy ? (f.step_text || f.last) : '';
  return `<div class="my-filmhead"><a class="btn ghost sm" href="#/mystery">${icon('chevron-left', 16)}<span>All films</span></a>
      <div class="my-filmtitle"><h1>${esc(f.title)}</h1>${badge(f)}</div>
      <p class="muted">${f.mode === 'movie' ? 'Movie mode · ' : ''}${esc(f.minutes)} min · ${esc(f.voice || '')} · ordered ${esc(ago(f.created))}</p></div>
    ${busy || f.state === 'limit' || f.state === 'failed' ? `<section class="card pad my-panel">${stepsHtml(f, true)}
      <p class="my-now${f.state === 'failed' ? ' bad' : ''}">${busy ? '<i class="my-spin"></i>' : ''}${esc(say || '')}</p>
      <div class="my-actions">${f.state === 'failed' || f.state === 'limit' ? ((f.sent || []).length ? '<span class="muted">Sent. It starts in a moment.</span>' : `<button type="button" class="btn primary" data-do="continue">${icon('refresh', 16)}<span>${f.state === 'limit' ? 'Try now' : 'Continue'}</span></button>`) : ''}
        <button type="button" class="btn danger" data-do="cancel">${icon('stop', 16)}<span>Stop this film</span></button></div></section>` : ''}
    ${doneHtml(f)}${reviewHtml(f)}
    ${(f.stills || []).length ? `<section class="card pad my-panel"><h2>Pictures from the film</h2><div class="my-stills">${f.stills.map(n => `<img src="${url(f.id, '/still/' + encodeURIComponent(n))}" alt="" loading="lazy">`).join('')}</div></section>` : ''}
    ${(f.log || []).length ? `<details class="card pad my-panel my-log"${S.logOpen ? ' open' : ''}><summary><b>What happened so far</b></summary><ol>${f.log.slice().reverse().map(l => `<li class="${l.k === 'sys' ? 'sys' : ''}"><time>${new Date(l.t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time><span>${esc(l.x)}</span></li>`).join('')}</ol></details>` : ''}
    ${busy || f.state === 'limit' ? '' : `<div class="my-actions my-foot">${f.state === 'review' ? `<button type="button" class="btn danger" data-do="cancel">${icon('stop', 16)}<span>Stop this film</span></button>` : ''}
      <button type="button" class="btn ghost" data-do="delete">${icon('trash', 16)}<span>Delete this film</span></button></div>`}`;
}

// ── drawing ──
function paint() {
  const film = S.id;
  if (film) {
    const f = S.film;
    S.root.replaceChildren(h(`<div class="page my-page">${f ? filmHtml(f) : '<p class="muted"><i class="my-spin"></i>Loading the film. A sleeping film server needs up to a minute.</p>'}</div>`));
    wireFilm();
    return;
  }
  S.root.replaceChildren(h(`<div class="page my-page"><div class="page-head"><div><h1>Mystery Engine</h1>
      <p class="muted">Documentary films of 1 to 10 minutes. The facts are checked first, the footage is real, and every film gets its own pictures and titles.</p></div></div>
    ${orderHtml()}<div class="my-list">${listHtml()}</div></div>`));
  wireOrder();
}
function keep() { ls.set(DRAFT, S.draft); }
function wireOrder() {
  const r = S.root, d = S.draft;
  const on = (c, k, ev = 'input') => $(c, r).addEventListener(ev, e => { d[k] = e.target.value; keep(); });
  on('.my-title', 'title'); on('.my-notes', 'notes'); on('.my-look', 'look', 'change'); on('.my-voice', 'voice', 'change'); on('.my-identname', 'identity_new');
  const box = $('.my-script', r), hint = $('.my-words', r);
  box.addEventListener('input', () => {
    d.script = box.value; keep();
    hint.textContent = wordsLine(countWords(box.value), d.mode);
    if (GDOC.test(box.value.trim())) fetchDoc(box, hint);
  });
  $('.my-ident', r).addEventListener('change', e => { d.identity = e.target.value; keep(); $('.my-newident', r).hidden = d.identity !== '+'; });
  for (const c of $$('.my-min .chip', r)) c.addEventListener('click', () => {
    d.minutes = +c.dataset.m; keep();
    for (const x of $$('.my-min .chip', r)) x.setAttribute('aria-pressed', x === c);
  });
  for (const c of $$('.my-mode .chip', r)) c.addEventListener('click', () => {
    d.mode = c.dataset.mode; keep();
    for (const x of $$('.my-mode .chip', r)) x.setAttribute('aria-pressed', x === c);
    $('.my-modehint', r).textContent = (S.info.modes.find(m => m.id === d.mode) || {}).about || '';
    $('.my-len', r).hidden = d.mode === 'movie';
    hint.textContent = wordsLine(countWords(d.script), d.mode);
  });
  $('.my-start', r).addEventListener('click', start);
}
async function fetchDoc(box, hint) {
  const link = box.value.trim();
  hint.textContent = 'Reading the Google Doc…';
  try {
    const g = await api('/api/script/fetch', { method: 'POST', body: { url: link } });
    if (!S || box.value.trim() !== link) return;
    box.value = g.text || ''; S.draft.script = box.value;
    const t = $('.my-title', S.root);
    if (!t.value.trim() && g.title) { t.value = g.title; S.draft.title = g.title; }
    keep();
    hint.textContent = wordsLine(countWords(box.value), S.draft.mode);
  } catch (e) { hint.textContent = e.message; }
}
async function start() {
  const d = S.draft, btn = $('.my-start', S.root);
  if (d.title.trim().length < 4) { ui.toast('Give the film a title.', { kind: 'err' }); $('.my-title', S.root).focus(); return; }
  if (GDOC.test(d.script.trim())) { ui.toast('The Google Doc could not be read yet. Share it as "Anyone with the link", or paste the text.', { kind: 'err' }); return; }
  if (d.mode === 'movie' && countWords(d.script) < 40) { ui.toast('Movie mode makes the film from your whole script: paste the script.', { kind: 'err' }); $('.my-script', S.root).focus(); return; }
  if (!d.identity) { ui.toast('Pick the channel look.', { kind: 'err' }); $('.my-ident', S.root).focus(); return; }
  if (d.identity === '+' && !d.identity_new.trim()) { ui.toast('Name the new channel look.', { kind: 'err' }); $('.my-identname', S.root).focus(); return; }
  btn.classList.add('loading');
  try {
    const r = await api('/api/mystery/films', { method: 'POST', body: { ...d, identity: d.identity === '+' ? '' : d.identity } });
    S.draft = { ...EMPTY, identity: d.identity === '+' ? '' : d.identity, voice: d.voice }; keep();
    router.go(`/mystery/${r.id}`);
  } finally { btn.classList.remove('loading'); }
}
function wireFilm() {
  const r = S.root;
  for (const t of $$('.my-text', r)) t.addEventListener('input', () => { S.texts[t.dataset.key] = t.value; });
  const log = $('.my-log', r);
  if (log) log.addEventListener('toggle', () => { S.logOpen = log.open; });
  for (const b of $$('[data-do]', r)) b.addEventListener('click', () => act(b));
}
async function act(b) {
  const what = b.dataset.do, id = S.id;
  if (what === 'credits') { copyText(lines((S.film.done || {}).credits).join('\n')); ui.toast('The credits are copied.'); return; }
  if (what === 'cancel' && !await ui.confirm({ title: 'Stop this film?', text: 'The film is not finished and cannot be continued.', ok: 'Stop it', danger: true })) return;
  if (what === 'delete' && !await ui.confirm({ title: 'Delete this film?', text: 'The film and everything made for it is deleted for good. Download it first if you want to keep it.', ok: 'Delete', danger: true })) return;
  const text = b.dataset.key ? (S.texts[b.dataset.key] || '').trim() : '';
  if (what === 'change' && text.length < 3) { ui.toast('Write what should change.', { kind: 'err' }); return; }
  b.classList.add('loading');
  try {
    if (what === 'delete') { await api(url(id), { method: 'DELETE' }); ui.toast('The film is deleted.'); router.go('/mystery'); return; }
    await api(url(id, '/' + what), { method: 'POST', body: { text } });
    if (b.dataset.key) S.texts[b.dataset.key] = '';
    ui.toast({ approve: 'Approved. The film is being made now.', change: 'Sent.', continue: 'The film goes on.', cancel: 'The film is being stopped.' }[what]);
    S.sig = '';
    await load();
  } finally { b.classList.remove('loading'); }
}

// ── fetching ──
async function load() {
  const my = S;
  clearTimeout(S.timer);
  try {
    if (S.id) {
      if (!(S.info.steps || []).length) S.info = await api('/api/mystery/films');
      const f = await api(url(S.id));
      if (S !== my) return;
      const sig = JSON.stringify([f.state, f.step, f.step_text, f.sent, f.version, f.error, f.closed, (f.log || []).length, (f.stills || []).length]);
      const typing = document.activeElement && document.activeElement.classList.contains('my-text');
      const v = $('.my-player', S.root);
      S.film = f;
      if (sig !== S.sig && !(typing && f.state === S.was) && !(v && !v.paused && f.state === 'done')) { S.sig = sig; S.was = f.state; paint(); }
    } else {
      const d = await api('/api/mystery/films');
      if (S !== my) return;
      const first = !(S.info.voices || []).length;
      S.info = d;
      if (first) paint();
      else { const box = $('.my-list', S.root); if (box) box.innerHTML = listHtml(); }
    }
    S.fails = 0;
  } catch (e) {
    if (S !== my) return;
    S.fails = (S.fails || 0) + 1;
    if (e.status === 404) { S.root.replaceChildren(h('<div class="page my-page"></div>')); $('.my-page', S.root).append(ui.empty({ icon: 'film', title: 'This film is not here any more', action: { label: 'All films', fn: () => router.go('/mystery') } })); return; }
    if (S.fails > 12) throw e;
  }
  const live = S.id ? S.film && (BUSY.includes(S.film.state) || (S.film.sent || []).length) : S.info.waking || (S.info.films || []).some(f => BUSY.includes(f.state) || (f.sent || []).length);
  const slow = S.fails || !live ? 30000 : 8000;
  S.timer = setTimeout(() => load().catch(() => {}), S.info.waking || S.fails ? 5000 : slow);
}

export default {
  id: 'mystery',
  title: 'Mystery Engine',
  icon: 'search',
  async render(root, route) {
    S = { root, id: (route.params || [])[0] || '', info: { films: [], steps: [], waking: true }, film: null, texts: {}, sig: '', was: '',
      draft: { ...EMPTY, ...(ls.get(DRAFT) || {}) }, timer: 0, fails: 0, logOpen: false };
    paint();
    load().catch(() => {});
    return () => { clearTimeout(S && S.timer); S = null; };
  },
};
