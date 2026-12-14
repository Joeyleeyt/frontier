// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/stylecopy.js — "Copy a style" (not a route: styles.js mounts it)
// A YouTube video / channel link, an X post or an uploaded video → POST /api/stylecopy → one background job
// (python -m stylecopy.run <id>) → a style of your own under "Your styles". This module owns:
//   · the store of jobs + copied styles (GET /api/stylecopy; polls only while a copy is running)
//   · the "Copy a style" tile and the running-job tiles inside the style wall (mountSlots)
//   · the modal (openCopyModal: Link | Upload, depth, name, consent; XHR upload progress)
//   · the job sheet (openJobSheet: steps, contact sheets, reference-vs-ours, log, stop/resume/delete)
//   · the "Copied from" block in a copied style's detail sheet (mountSheet, Refine with Claude Code)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ui, icon, api, bus, router, copyText } from '../core.js';
import { getChannels, channelsCached } from '../data.js';

// measured 2026-10-13 (stylecopy/run.py WEIGHTS): the sample render alone takes 12–21 min whatever the depth
export const DEPTHS = [
  { k: 'quick', label: 'Quick', est: '30–45 min', mins: 38,
    line: 'Claude reads contact sheets of the video in one or two passes. Good for a first try.' },
  { k: 'standard', label: 'Standard', est: '45–75 min', mins: 55, rec: true,
    line: 'Several Claude analysts study it part by part — every overlay, transition and caption.' },
  { k: 'deep', label: 'Deep 1:1', est: '1½–3 hours', mins: 120,
    line: 'Analysts plus camera, type, colour, graphics, sound and script specialists, then a critic checks frames.' },
];
const DEPTH = Object.fromEntries(DEPTHS.map(d => [d.k, d]));
export const STEPS = [
  ['ingest', 'Get the video'], ['measure', 'Measure cuts, frames, words and sound'], ['analyse', 'Claude studies the video'],
  ['synthesise', 'Write the style bible'], ['build', 'Build the style'], ['verify', 'Compare our frames with the reference'],
  ['sample', 'Make a sample video'], ['publish', 'Add it to your styles'],
];
const KIND = {
  youtube: { label: 'YouTube video', icon: 'video' }, channel: { label: 'YouTube channel', icon: 'users' },
  x: { label: 'X post', icon: 'hash' }, upload: { label: 'Your upload', icon: 'upload' },
};
const RESTART = 'This Frontier has the new page but not the style copier yet — restart Frontier (Models & Keys → Restart now), then try again.';
const VIDEO_EXT = /\.(mp4|mov|m4v|webm|mkv|avi)$/i;
const MAX_UPLOAD = 4 * 1024 ** 3;

/** the link's kind as the server will see it (stylecopy/run.py detect): 'youtube' | 'channel' | 'x' | '' */
export function detectKind(raw) {
  let u = String(raw || '').trim();
  if (!u) return '';
  if (!/^https?:\/\//i.test(u) && /^(www\.|m\.)?(youtube\.com|youtu\.be|x\.com|twitter\.com)\//i.test(u)) u = 'https://' + u;
  if (/^https?:\/\/(www\.|m\.|music\.)?(youtube\.com\/(watch\?(.*&)?v=|shorts\/|live\/|embed\/)|youtu\.be\/)[A-Za-z0-9_-]{11}/i.test(u)) return 'youtube';
  if (/^https?:\/\/(www\.|m\.)?youtube\.com\/(@[\w.\-%]+|channel\/UC[\w-]{20,}|c\/[\w.\-%]+|user\/[\w.\-%]+)(\/(videos|featured|streams|shorts)?)?\/?([?#].*)?$/i.test(u)) return 'channel';
  if (/^https?:\/\/(www\.|mobile\.)?(x|twitter)\.com\/\w{1,30}\/status(es)?\/\d{5,25}/i.test(u)) return 'x';
  return '';
}
const mb = n => (n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GB` : `${Math.max(0.1, n / 1024 ** 2).toFixed(n < 10 * 1024 ** 2 ? 1 : 0)} MB`);
const pct = p => `${Math.round(Math.max(0, Math.min(1, +p || 0)) * 100)}%`;
function ago(sec) {
  const m = Math.max(0, Math.round(sec / 60));
  return m < 1 ? 'just now' : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60 ? (m % 60) + ' min' : ''}`.trim();
}
/** minutes → "25 min" / "1 h 10 min" (rounded to 5 above 15 min: it is an estimate) */
function mins(m) {
  m = Math.max(1, +m || 0);
  m = m > 15 ? Math.round(m / 5) * 5 : Math.round(m);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
}
/** "2026-10-13 17:03" (what build writes) or epoch seconds → a local date */
function day(v) {
  if (v == null || v === '') return '';
  const d = typeof v === 'number' || /^\d+(\.\d+)?$/.test(String(v)) ? new Date(+v * 1000) : new Date(String(v).trim().replace(' ', 'T'));
  return isNaN(d) ? String(v).slice(0, 10) : d.toLocaleDateString();
}
const clock = sec => { sec = Math.round(+sec || 0); const hh = Math.floor(sec / 3600), mm = Math.floor(sec / 60) % 60, ss = String(sec % 60).padStart(2, '0'); return hh ? `${hh}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`; };
const shortUrl = u => String(u || '').replace(/^https?:\/\/(www\.)?/i, '').replace(/\/$/, '');
export const jobTitle = j => j.name || (j.source || {}).title || (j.source || {}).file_name || shortUrl((j.source || {}).url) || 'Style copy';

// ── the store: jobs + copied styles; polls only while a copy is queued or running ─────────────────
const S = { jobs: [], styles: [], disk: null, loaded: false, p: null, subs: new Set(), timer: 0, names: '', prev: new Map() };
const isActive = j => j && (j.state === 'queued' || j.state === 'running');

export function load() {
  if (S.p) return S.p;
  S.p = (async () => {
    try {
      const d = await api('/api/stylecopy');
      S.jobs = Array.isArray(d.jobs) ? d.jobs : [];
      S.styles = Array.isArray(d.styles) ? d.styles : [];
      S.disk = d.disk || null;
      S.loaded = true;
      announce();
      const names = S.styles.map(s => s.name).sort().join('|');
      const changed = names !== S.names;
      S.names = names;
      bus.emit('stylecopy', { jobs: S.jobs, styles: S.styles, disk: S.disk, stylesChanged: changed });
    } catch { /* the page keeps the last list; the next poll tries again */ }
    finally { S.p = null; schedule(); }
    return S;
  })();
  return S.p;
}
function schedule() {
  clearTimeout(S.timer);
  const active = S.jobs.some(isActive);
  // nothing running: a slow look while a wall is open, so a copy started from another tab or the CLI shows up
  if (!active && (!S.subs.size || document.hidden)) return;
  S.timer = setTimeout(load, !active ? 30000 : document.hidden ? 20000 : S.subs.size ? 2500 : 15000);
}
/** a job that just finished: a toast, and the library reloads so the new style shows */
function announce() {
  const now = new Map(S.jobs.map(j => [j.id, j.state]));
  for (const j of S.jobs) {
    const was = S.prev.get(j.id);
    if (!was || !(was === 'queued' || was === 'running') || j.state === was) continue;
    if (j.state === 'done') {
      getChannels(true).catch(() => {});
      const loose = j.ran_as ? ` It ran as a ${(DEPTH[j.ran_as] || DEPTH.quick).label} copy${j.remote ? ' from a remote watch' : ''}, so it is looser than you asked for.`
        : j.remote ? ' It was made from a remote watch, so it is looser than a frame-by-frame copy.' : '';
      ui.toast(`Your style “${jobTitle(j)}” is ready`, { kind: 'ok', timeout: 9000,
        description: (j.shape === 'presenter'
          ? 'A presenter talks to camera in the reference, so it is an AI avatar style: open the AI Avatar studio → Your styles and pick your own presenter.'
          : 'It is under Your styles, with a sample video.') + loose,
        action: j.style ? { label: 'Open', fn: () => router.go(`/styles?s=${encodeURIComponent(j.style)}`) } : null });
    } else if (j.state === 'error') {
      ui.toast(`The style copy “${jobTitle(j)}” stopped with a problem`, { kind: 'err', timeout: 9000, description: j.error || '',
        action: { label: 'Details', fn: () => openJobSheet(j.id) } });
    }
  }
  S.prev = now;
}
/** subscribe(fn) → off; fn({jobs, styles, disk, stylesChanged}) on every load */
export function subscribe(fn) {
  const off = bus.on('stylecopy', fn);
  S.subs.add(fn);
  if (!S.loaded) load(); else schedule();
  return () => { off(); S.subs.delete(fn); };
}
/** resolves once the first list is in (never rejects; gives up waiting after 1.5 s) */
export function ready() {
  if (S.loaded) return Promise.resolve(S);
  return Promise.race([load().catch(() => S), new Promise(r => setTimeout(() => r(S), 1500))]);
}
export const state = () => S;
export const copiedOf = name => S.styles.find(s => s.name === name) || null;
export const isCopied = c => !!(c && (c.copied || copiedOf(c.name)));
/** jobs that get a tile of their own: everything but a finished copy whose style is already in the library */
export function tileJobs() {
  const ch = channelsCached();
  return S.jobs.filter(j => j.state !== 'done' || !(j.style && ch && ch.byName[j.style]));
}
export const hasJobs = () => tileJobs().length > 0;
/** the small badge a copied style's card carries */
export function cardBadge(c) {
  const r = copiedOf(c && c.name);
  if (!r) return '';
  return r.draft ? `<span class="badge sc-badge draft">${icon('alert', 12)}Draft</span>`
    : `<span class="badge sc-badge">${icon('copy', 12)}Copied</span>`;
}
if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => { if (!document.hidden && (S.subs.size || S.jobs.some(isActive))) { clearTimeout(S.timer); S.timer = setTimeout(load, 300); } });
}

// ── tiles inside the style wall ─────────────────────────────────────────────────────────────────────
/** the place in a wall grid where the "Copy a style" tile and the job tiles go (filled by mountSlots) */
export const slotHTML = () => '<div class="sc-slot" style="display:contents"></div>';

function newTileHTML() {
  return `<div class="media-card st-pick sc-tile sc-new" role="button" tabindex="0" data-k="" data-sc="new"
      aria-label="Copy a style — from a YouTube or X link, or a video you upload">
    <div class="media16x9 no-shade sc-new-media">
      <div class="sc-new-art" aria-hidden="true">
        <span class="sc-new-plus">${icon('plus', 22)}</span>
        <span class="sc-new-kinds"><i>${icon('video', 14)}YouTube</i><i>${icon('users', 14)}Channel</i><i>${icon('hash', 14)}X</i><i>${icon('upload', 14)}Upload</i></span>
      </div>
      <div class="media-tl"><span class="badge sc-new-badge">${icon('sparkles', 12)}New</span></div>
    </div>
    <div class="mc-body st-text">
      <div class="st-name">Copy a style</div>
      <div class="st-line clamp-2">Paste a YouTube or X link, or upload a video — Frontier learns its look and edit, then makes your videos in it.</div>
    </div>
  </div>`;
}
const STATUS = {
  queued: ['queued', 'Waiting'], running: ['run', 'Copying'], stopped: ['warn', 'Stopped'], error: ['err', 'Needs a look'], done: ['ok', 'Ready'],
  stopping: ['warn', 'Stopping…'],
};
const stKey = j => (j.stopping ? 'stopping' : j.state);
const statusOf = j => STATUS[stKey(j)] || STATUS.queued;
/** the depth as it really ran: "Standard → Quick" when the analysis fell back (no frames, no Claude Code) */
const depthLabel = j => {
  const d = DEPTH[j.depth] || DEPTH.standard, r = j.ran_as && DEPTH[j.ran_as];
  return r && r !== d ? `${d.label} → ${r.label}` : d.label;
};
const leftText = j => (j.state === 'running' && !j.stopping && j.eta_min != null ? `about ${mins(j.eta_min)} left` : '');
function jobTileHTML(j) {
  const [cls, word] = statusOf(j);
  const k = KIND[(j.source || {}).kind] || KIND.youtube;
  const run = isActive(j) && !j.stopping, left = leftText(j);
  const line = j.state === 'error' ? (j.error || j.line) : j.line;
  return `<div class="media-card st-pick sc-tile sc-job" role="button" tabindex="0" data-k="" data-sc="job" data-job="${esc(j.id)}" data-state="${esc(stKey(j))}"
      aria-label="${esc(`${jobTitle(j)} — ${word}${run ? ' ' + pct(j.progress) : ''}${left ? ', ' + left : ''}`)}">
    <div class="media16x9 sc-job-media">
      ${j.thumb ? `<img src="${esc(j.thumb)}" alt="" loading="lazy" decoding="async">` : `<div class="media-ph sc-job-ph">${icon(k.icon, 28)}</div>`}
      <div class="media-tl st-flags"><span class="status ${cls}"><i class="dot"></i><span class="sc-word">${word}${run ? ` · <span class="tnum">${pct(j.progress)}</span>` : ''}</span></span></div>
      <div class="media-bl st-tags"${j.ghost ? ' hidden' : ''}><span class="st-tag">${icon(k.icon, 12)}${esc(k.label)}</span><span class="st-tag${j.ran_as ? ' sc-tag-warn' : ''}"${j.ran_as ? ` title="${esc(j.fallback || '')}"` : ''}>${esc(depthLabel(j))}</span>${j.remote ? `<span class="st-tag sc-tag-warn" title="YouTube refused the download — Claude watched it online">${icon('globe', 12)}Remote</span>` : ''}</div>
      <div class="sc-job-bar"><div class="progress ${j.state === 'error' ? 'err' : j.state === 'done' ? 'ok' : 'run'}" style="--p:${Math.max(0.02, +j.progress || 0)}"><i></i></div></div>
    </div>
    <div class="mc-body st-text">
      <div class="st-name">${esc(jobTitle(j))}</div>
      <div class="st-line clamp-2 sc-line">${esc(line || '')}</div>
      <div class="sc-left tnum">${esc(left)}</div>
      <div class="sc-job-acts">
        ${run ? `<button type="button" class="btn xs" data-sc="stop">${icon('stop', 12)}<span>Stop</span></button>`
          : j.state === 'done' || j.stopping || j.ghost ? '' : `<button type="button" class="btn xs" data-sc="resume">${icon('play', 12)}<span>Resume</span></button>`}
        <button type="button" class="btn xs ghost" data-sc="open">${icon('eye', 12)}<span>Details</span></button>
      </div>
    </div>
  </div>`;
}
function updateTile(el, j) {                                    // in place, so hovering and focus survive a poll
  const tags = `${j.ran_as}|${j.remote}`;
  if (el.dataset.state !== stKey(j) || !!el.querySelector('img') !== !!j.thumb || (el.dataset.tags || tags) !== tags) {
    const nu = h(jobTileHTML(j)); nu.dataset.tags = tags; el.replaceWith(nu); return;
  }
  el.dataset.tags = tags;
  const word = $('.sc-word', el), bar = $('.progress', el), line = $('.sc-line', el), left = $('.sc-left', el);
  const [, w] = statusOf(j);
  if (word) word.innerHTML = `${w}${isActive(j) && !j.stopping ? ` · <span class="tnum">${pct(j.progress)}</span>` : ''}`;
  if (bar) bar.style.setProperty('--p', String(Math.max(0.02, +j.progress || 0)));
  if (line) line.textContent = (j.state === 'error' ? (j.error || j.line) : j.line) || '';
  if (left) left.textContent = leftText(j);
}
async function act(name, id, btn) {
  if (btn) btn.classList.add('loading');
  try {
    let d = null;
    if (name === 'stop') d = await api(`/api/stylecopy/${encodeURIComponent(id)}/stop`, { method: 'POST' });
    else if (name === 'resume') d = await api(`/api/stylecopy/${encodeURIComponent(id)}/resume`, { method: 'POST' });
    else if (name === 'delete') d = await api(`/api/stylecopy/${encodeURIComponent(id)}`, { method: 'DELETE' });
    await load();
    return d || true;
  } catch (e) {
    ui.toast(e.message || String(e), { kind: 'err' });
    return false;
  } finally { if (btn) btn.classList.remove('loading'); }
}
/** compact (the composer's style picker): the copies in progress fold into one line above the cards, so the styles
 *  you can pick stay in view; "Show" unfolds the tiles (remembered for this page load) */
let unfolded = false;
function jobsLineHTML(jobs) {
  const n = st => jobs.filter(j => (st === 'stopping' ? j.stopping : j.state === st && !j.stopping)).length;
  const runJ = jobs.find(j => j.state === 'running' && !j.stopping);
  const bits = [];
  if (runJ) bits.push(`${esc(jobTitle(runJ))} · <span class="tnum">${pct(runJ.progress)}</span>`);
  const more = n('running') - (runJ ? 1 : 0);
  if (more > 0) bits.push(`${more} more copying`);
  [['queued', 'waiting'], ['stopping', 'stopping'], ['stopped', 'stopped'], ['error', 'need a look'], ['done', 'ready']]
    .forEach(([st, w]) => { const k = n(st); if (k) bits.push(`${k} ${w}`); });
  const [cls] = statusOf(runJ || jobs[0]);
  return `<div class="sc-jobsline" role="group" aria-label="Style copies">
      <span class="status ${cls}"><i class="dot"></i>${jobs.length === 1 ? 'Style copy' : `${jobs.length} style copies`}</span>
      <span class="sc-jl-t truncate">${bits.join(' · ')}</span>
      <button type="button" class="btn xs ghost" data-sc="fold" aria-expanded="${unfolded}">${icon(unfolded ? 'chevron-up' : 'chevron-down', 12)}<span>${unfolded ? 'Hide' : 'Show'}</span></button>
    </div>`;
}
/** fill every .sc-slot under root with the tile + job tiles, keep them live → cleanup() */
export function mountSlots(root, { compact = false } = {}) {
  const slots = $$('.sc-slot', root);
  if (!slots.length) return () => {};
  const paint = () => {
    const all = tileJobs(), jobs = compact && !unfolded ? [] : all;
    for (const slot of slots) {
      if (!slot.isConnected) continue;
      if (!$('.sc-new', slot)) slot.prepend(h(newTileHTML()));
      const ln = $('.sc-jobsline', slot);
      if (compact && all.length) {
        const nu = h(jobsLineHTML(all));
        if (!ln) slot.prepend(nu); else if (ln.innerHTML !== nu.innerHTML) ln.replaceWith(nu);
      } else if (ln) ln.remove();
      const have = new Map($$('.sc-job', slot).map(el => [el.dataset.job, el]));
      let after = $('.sc-new', slot);
      for (const j of jobs) {
        let el = have.get(j.id);
        if (el) { have.delete(j.id); updateTile(el, j); el = $(`.sc-job[data-job="${CSS.escape(j.id)}"]`, slot); }
        else el = h(jobTileHTML(j));
        if (after.nextElementSibling !== el) after.after(el);
        after = el;
      }
      have.forEach(el => el.remove());
    }
  };
  const onClick = e => {
    const fold = e.target.closest('[data-sc=fold]');
    if (fold && slots.some(s => s.contains(fold))) { e.stopPropagation(); unfolded = !unfolded; paint(); return; }
    const tile = e.target.closest('.sc-tile');
    if (!tile || !slots.some(s => s.contains(tile))) return;
    e.stopPropagation();
    const b = e.target.closest('button[data-sc]');
    if (tile.dataset.sc === 'new') { openCopyModal(); return; }
    const id = tile.dataset.job;
    if (b && (b.dataset.sc === 'stop' || b.dataset.sc === 'resume')) { act(b.dataset.sc, id, b); return; }
    openJobSheet(id);
  };
  const onKey = e => {
    const tile = e.target.closest && e.target.closest('.sc-tile');
    if (!tile || e.target !== tile || !(e.key === 'Enter' || e.key === ' ')) return;
    e.preventDefault(); e.stopPropagation();
    if (tile.dataset.sc === 'new') openCopyModal(); else openJobSheet(tile.dataset.job);
  };
  root.addEventListener('click', onClick, true);
  root.addEventListener('keydown', onKey, true);
  paint();
  const off = subscribe(paint);
  return () => { off(); root.removeEventListener('click', onClick, true); root.removeEventListener('keydown', onKey, true); };
}

// ── the modal: Link | Upload → depth → name → consent → start ─────────────────────────────────────
export function openCopyModal({ url = '', file = null } = {}) {
  let mode = 'link', picked = null, xhr = null, busy = false;
  const body = h(`<div class="cmodal sc-modal">
    <div class="sc-disk"></div>
    <div class="seg sc-seg" role="tablist" aria-label="Where the video comes from">
      <button type="button" role="tab" aria-selected="true" data-m="link">${icon('link', 15)}<span>Link</span></button>
      <button type="button" role="tab" aria-selected="false" data-m="upload">${icon('upload', 15)}<span>Upload</span></button>
    </div>
    <div class="sc-panel" data-p="link">
      <div class="sc-url">
        <label class="sr-only" for="scUrl">A YouTube video or channel link, or an X post</label>
        <input id="scUrl" class="input" type="url" inputmode="url" autocomplete="off" spellcheck="false"
          placeholder="https://www.youtube.com/watch?v=…  ·  youtube.com/@channel  ·  x.com/…/status/…">
        <span class="sc-kind" aria-live="polite"></span>
      </div>
      <p class="field-hint">A YouTube video, a whole channel (Frontier studies its best recent video and checks the rules on a second one) or an X post with a video.</p>
    </div>
    <div class="sc-panel" data-p="upload" hidden>
      <label class="tref-drop sc-drop" tabindex="0">
        <input type="file" accept="video/mp4,video/quicktime,video/webm,video/x-matroska,video/x-msvideo,.mp4,.mov,.m4v,.webm,.mkv,.avi" class="sr-only">
        <span class="icon-tile">${icon('film', 18)}</span>
        <span class="td-text"><span><b>Drop a video here</b> or <u>choose a file</u></span><small>MP4, MOV, WebM or MKV · up to 4 GB</small></span>
      </label>
      <div class="sc-file" hidden></div>
    </div>
    <fieldset class="sc-depths"><legend class="field-label">How closely to study it</legend>
      ${DEPTHS.map(d => `<label class="sc-depth"><input type="radio" name="scDepth" value="${d.k}"${d.rec ? ' checked' : ''}>
        <span class="sc-depth-top"><b>${esc(d.label)}</b>${d.rec ? '<span class="badge accent">Recommended</span>' : ''}</span>
        <span class="sc-est">${icon('clock', 13)}${esc(d.est)}</span>
        <span class="sc-depth-line">${esc(d.line)}</span></label>`).join('')}
    </fieldset>
    <label class="field"><span class="field-label">Name <span class="opt">optional</span></span>
      <input class="input sc-name" maxlength="60" autocomplete="off" placeholder="e.g. Cold War Maps — Frontier names it when you leave this empty"></label>
    <label class="sc-consent"><input type="checkbox" class="sc-ok"><span>I have the right to use this video as a style reference</span></label>
    <p class="tref-note">${icon('info', 15)}<span>Frontier copies the <b>look and the edit</b> — graphics, transitions, type, colours, captions, pacing, sound design and script shape. Never the channel’s name, logo, presenter, voice or words.</span></p>
    <div class="sc-status" aria-live="polite"></div>
  </div>`);
  const foot = h(`<div style="display:contents">
    <button type="button" class="btn" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="start">${icon('sparkles', 16)}<span>Start copying</span></button></div>`);
  let upPct = 0, asking = false, closedEarly = false;
  // still SENDING: closing would lose it. Once every byte is in (Frontier is checking the video) closing is harmless —
  // the copy starts anyway and its toast still comes.
  const uploading = () => !!(xhr && busy && mode === 'upload' && upPct < 1);
  const onUnload = e => { if (uploading()) { e.preventDefault(); e.returnValue = ''; } };
  const m = ui.modal({ title: 'Copy a style', subtitle: 'Frontier studies a video and rebuilds its look as a style of your own.',
    body, footer: foot, size: 'lg', className: 'sc-modal-wrap', initialFocus: () => $('#scUrl', body),
    onClose: () => {
      window.removeEventListener('keydown', onEsc, true);
      window.removeEventListener('beforeunload', onUnload);
      if (xhr && upPct < 1) {                                     // closed some other way mid-upload (the page changed)
        try { xhr.abort(); } catch { /* ignore */ }
        ui.toast('The upload stopped', { kind: 'info', description: 'Nothing was copied — upload the video again to copy its style.' });
      } else if (xhr) closedEarly = true;
    } });
  /** a click outside, Esc, × or Cancel during an upload asks first — one stray click must not throw it away */
  async function askStop() {
    if (asking) return;
    asking = true;
    const yes = await ui.confirm({ title: 'Stop the upload?', danger: true, ok: 'Stop the upload', cancel: 'Keep uploading',
      text: `${pct(upPct)} of the video is uploaded. If you close this now the upload stops and nothing is copied.` });
    asking = false;
    if (yes && xhr) { const x = xhr; xhr = null; try { x.abort(); } catch { /* ignore */ } m.close(); ui.toast('Upload stopped', { kind: 'info', description: 'Nothing was copied.' }); }
  }
  const ov = m.el.parentElement, scrim = ov && $('.ov-scrim', ov);
  if (ov) ov.addEventListener('click', e => {
    if (!uploading()) return;
    if (e.target === scrim || e.target.closest('.ov-close')) { e.preventDefault(); e.stopPropagation(); askStop(); }
  }, true);
  function onEsc(e) {
    if (e.key !== 'Escape' || !uploading() || asking || !m.el.isConnected || m.el.closest('[inert]')) return;
    e.preventDefault(); e.stopPropagation(); askStop();
  }
  window.addEventListener('keydown', onEsc, true);
  window.addEventListener('beforeunload', onUnload);
  const inp = $('#scUrl', body), kind = $('.sc-kind', body), drop = $('.sc-drop', body), fileIn = $('input[type=file]', body);
  const fileBox = $('.sc-file', body), ok = $('.sc-ok', body), start = $('[data-a=start]', foot), status = $('.sc-status', body);
  const diskBox = $('.sc-disk', body);
  const say = (k, text) => {
    status.innerHTML = text ? `<div class="callout ${k}">${icon(k === 'err' ? 'alert' : 'info', 18)}<div class="callout-body"><span>${esc(text)}</span></div></div>` : '';
  };
  const diskShort = () => S.disk && S.disk.free_gb < S.disk.min_gb;
  const paintDisk = () => {
    diskBox.innerHTML = diskShort() ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Not enough free disk</b>
      <span>Only ${esc(String(S.disk.free_gb))} GB free — a copy needs ${esc(String(S.disk.min_gb))} GB for the video, its frames and the sample. Empty the Trash or delete old videos, then try again.</span></div></div>` : '';
    valid();
  };
  /** Start stays pressable: pressing it says what is missing (a greyed-out button explains nothing) */
  function valid() {
    const k = detectKind(inp.value);
    const okSource = mode === 'link' ? !!k : !!picked;
    start.disabled = busy || diskShort();
    start.classList.toggle('sc-not-ready', !okSource || !ok.checked);
    return okSource;
  }
  const consentBox = $('.sc-consent', body);
  function needConsent() {
    consentBox.classList.remove('need'); void consentBox.offsetWidth; consentBox.classList.add('need');
    consentBox.scrollIntoView({ block: 'center', behavior: 'smooth' });
    ok.focus({ preventScroll: true });
  }
  function paintKind() {
    const v = inp.value.trim(), k = detectKind(v);
    kind.className = 'sc-kind' + (k ? ' ok' : v ? ' bad' : '');
    kind.innerHTML = k ? `${icon(KIND[k].icon, 13)}${esc(KIND[k].label)}` : v ? `${icon('alert', 13)}Not a link Frontier can read` : '';
    inp.classList.toggle('err', !!v && !k && v.length > 12);
    valid();
  }
  const setMode = mm => {
    mode = mm;
    for (const b of $$('.sc-seg button', body)) b.setAttribute('aria-selected', String(b.dataset.m === mm));
    for (const p of $$('.sc-panel', body)) p.hidden = p.dataset.p !== mm;
    say('', '');
    (mm === 'link' ? inp : drop).focus({ preventScroll: true });
    valid();
  };
  const pick = f => {
    if (!f) return;
    if (!VIDEO_EXT.test(f.name || '')) { say('err', 'Upload a video file — MP4, MOV, M4V, WebM, MKV or AVI.'); return; }
    if (f.size > MAX_UPLOAD) { say('err', `That video is ${mb(f.size)} — the limit is 4 GB. Trim it, or paste its YouTube link instead.`); return; }
    say('', '');
    picked = f;
    drop.hidden = true; fileBox.hidden = false;
    fileBox.innerHTML = `<div class="sc-file-row"><span class="icon-tile">${icon('film', 18)}</span>
      <span class="sc-file-main"><b class="truncate">${esc(f.name)}</b><small class="mono">${esc(mb(f.size))}</small></span>
      <button type="button" class="btn xs ghost" data-a="unpick">${icon('x', 12)}<span>Remove</span></button></div>
      <div class="sc-up" hidden><div class="progress run"><i></i></div><span class="sc-up-t mono"></span></div>`;
    $('[data-a=unpick]', fileBox).addEventListener('click', () => { if (busy) return; picked = null; fileBox.hidden = true; drop.hidden = false; valid(); });
    valid();
  };
  for (const b of $$('.sc-seg button', body)) b.addEventListener('click', () => { if (!busy) setMode(b.dataset.m); });
  inp.addEventListener('input', paintKind);
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
  ok.addEventListener('change', () => { consentBox.classList.remove('need'); if (ok.checked && /Tick/.test(status.textContent)) say('', ''); valid(); });
  drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileIn.click(); } });
  fileIn.addEventListener('change', () => { pick(fileIn.files[0]); fileIn.value = ''; });
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('drag'); }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('drag'); }));
  drop.addEventListener('drop', e => pick((e.dataTransfer.files || [])[0]));
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => (uploading() ? askStop() : m.close()));
  start.addEventListener('click', () => go());
  const fields = () => ({
    depth: ($('input[name=scDepth]:checked', body) || {}).value || 'standard',
    name: $('.sc-name', body).value.trim().slice(0, 60), consent: ok.checked,
  });
  const START = start.innerHTML;
  const lock = on => {
    busy = on;
    start.classList.toggle('loading', on && mode === 'link');
    start.innerHTML = on && mode === 'upload' ? `${icon('upload', 16)}<span class="sc-up-btn">Uploading…</span>` : START;
    for (const el of $$('input, .sc-seg button', body)) el.disabled = on;
    const un = $('[data-a=unpick]', fileBox);
    if (un) un.hidden = on;
    valid();
  };
  const started = j => {
    m.close();
    load();
    ui.toast('Copying started', { kind: 'ok', timeout: 6000,
      description: `${(DEPTH[j.depth] || DEPTH.standard).label} copy · usually ${(DEPTH[j.depth] || DEPTH.standard).est}. It keeps going if you close this page.`,
      action: { label: 'Watch', fn: () => openJobSheet(j.id) } });
    bus.emit('stylecopy-started', j);
  };
  function upload(f, extra) {
    const fd = new FormData();
    Object.entries(extra).forEach(([k, v]) => fd.append(k, String(v)));
    fd.append('file', f, f.name);
    const box = $('.sc-up', fileBox), bar = $('.progress', box), t = $('.sc-up-t', box);
    box.hidden = false;
    const t0 = Date.now();
    xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/stylecopy');
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = e => {
      if (!e.lengthComputable) return;
      const p = e.loaded / e.total, s = (Date.now() - t0) / 1000, left = p > 0.02 ? s / p - s : 0;
      upPct = p;
      bar.style.setProperty('--p', String(p));
      const lb = $('.sc-up-btn', foot);
      if (lb) lb.textContent = p >= 1 ? 'Checking…' : `Uploading… ${pct(p)}`;
      t.textContent = p >= 1 ? 'Checking the video…' : `${pct(p)} · ${mb(e.loaded)} of ${mb(e.total)}${left > 5 ? ` · about ${ago(left) === 'just now' ? '1 min' : ago(left)} left` : ''}`;
    };
    xhr.onload = () => {
      const st = xhr.status;
      let d = null;
      try { d = JSON.parse(xhr.responseText || '{}'); } catch { d = null; }
      xhr = null; lock(false);
      if (st < 400 && d && d.job && !d.error) { started(d.job); return; }
      if (closedEarly) { ui.toast('The uploaded video was not copied', { kind: 'err', timeout: 9000, description: (d && d.error) || `HTTP ${st}` }); return; }
      box.hidden = true;
      say('err', (d && d.error) || (st === 404 ? RESTART : `The upload did not go through (HTTP ${st}).`));
    };
    xhr.onerror = () => { xhr = null; lock(false); box.hidden = true; say('err', 'The upload stopped — is Frontier still running? Try again.'); };
    xhr.onabort = () => { xhr = null; if (m.el.isConnected) { lock(false); box.hidden = true; } };
    xhr.send(fd);
  }
  async function go() {
    if (busy) return;
    if (diskShort()) { diskBox.scrollIntoView({ block: 'nearest' }); return; }
    if (!valid()) {
      if (mode === 'upload') { say('err', 'Choose a video file to upload — or drop one on the box.'); drop.focus(); return; }
      say('err', inp.value.trim() ? 'That is not a link Frontier can read — paste a YouTube video or channel link, or an X post with a video.'
        : 'Paste a YouTube video or channel link, or an X post — or switch to Upload.');
      inp.focus(); return;
    }
    if (!ok.checked) { say('err', 'Tick “I have the right to use this video as a style reference” first.'); needConsent(); return; }
    const f = fields();
    say('', '');
    lock(true);
    if (mode === 'upload') { upload(picked, f); return; }
    try {
      const d = await api('/api/stylecopy', { body: { url: inp.value.trim(), ...f } });
      lock(false);
      started(d.job);
    } catch (e) {
      lock(false);
      say('err', e && e.status === 404 ? RESTART : (e.message || 'That did not start — try again.'));
    }
  }
  if (url) { inp.value = url; paintKind(); }
  if (file) { setMode('upload'); pick(file); }
  paintDisk();
  load().then(paintDisk);
  return m;
}

// ── the job sheet ───────────────────────────────────────────────────────────────────────────────────
function showPicture(src, title) {
  const img = h(`<img class="sc-big" src="${esc(src)}" alt="">`);
  ui.modal({ title, body: img, size: 'xl', className: 'sc-img-modal' });
}
function dur(st, until = 0) {
  if (!st || !st.started) return '';
  const s = (st.ended || until || Date.now() / 1000) - st.started;
  return s < 60 ? `${Math.max(1, Math.round(s))} s` : ago(s);
}
/** the hero's time line: how long it has been running and about how long is left; the real total once done */
function timeLine(j, d, elapsed) {
  if (j.state === 'done') return j.took_min ? `Took ${mins(j.took_min)}` : '';
  if (j.stopping) return 'Stopping — the step in progress is finishing its current call';
  if (j.state === 'running') {
    const left = j.eta_min != null ? (elapsed / 60 > d.mins * 1.6 && j.eta_min < 3 ? 'nearly done — taking longer than usual' : `about ${mins(j.eta_min)} left`) : '';
    return [elapsed > 30 ? `${ago(elapsed)} in` : '', left].filter(Boolean).join(' · ');
  }
  if (j.state === 'queued') return `Starts when the copy ahead of it finishes · then usually ${d.est}`;
  return `${d.label} copy · usually ${d.est}`;
}
const CC = 'ask Claude Code';
/** the message for Claude Code when a copy keeps failing (the job folder + its logs, absolute paths) */
function helpText(j) {
  const f = j.folder || `~/.frontier/stylecopy/${j.id}`;
  return `My Frontier style copy "${jobTitle(j)}" (job ${j.id}) stopped with a problem during "${(STEPS.find(([k]) => k === j.step) || [, 'a step'])[1]}": ${j.error || j.line || ''}\n`
    + `The job folder is ${f} — read log.txt and runner.log there (and job.json), find the cause, fix it in Frontier, then tell me when to press Resume.`;
}
function sections(j) {
  const src = j.source || {}, k = KIND[src.kind] || KIND.youtube, d = DEPTH[j.depth] || DEPTH.standard;
  const [cls, word] = statusOf(j);
  const run = isActive(j), f = j.files || {}, steps = j.steps || {};
  const t0 = j.started || j.created, elapsed = t0 ? (j.ended && !run ? j.ended : Date.now() / 1000) - t0 : 0;
  const out = {};
  const ranAs = j.ran_as && DEPTH[j.ran_as];
  const errFix = /resume/i.test(j.error || '') ? 'Finished steps are kept.' : 'Press <strong>Resume</strong> to try again from this step — finished steps are kept.';
  out.hero = `<div class="sc-hero">
      <div class="sc-hero-top"><span class="status ${cls}"><i class="dot"></i>${word}${run && !j.stopping ? ` · <span class="tnum">${pct(j.progress)}</span>` : ''}</span>
        <span class="sc-hero-t">${esc(timeLine(j, d, elapsed))}</span></div>
      <div class="progress ${j.state === 'error' ? 'err' : j.state === 'done' ? 'ok' : 'run'}" style="--p:${Math.max(0.02, +j.progress || 0)}"><i></i></div>
      <p class="sc-hero-line">${esc((j.state === 'error' || (j.state === 'stopped' && j.interrupted) ? '' : j.line) || '')}</p></div>`
    + (ranAs ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Ran as a ${esc(ranAs.label)} copy, not ${esc(d.label)}</b><span>${esc(j.fallback ? j.fallback.replace(/\.?$/, '.') : 'The deeper study could not run on this computer.')} The style is looser than a ${esc(d.label)} copy${src.url ? ' — upload the video file and copy it again for the full study' : ''}.</span></div></div>` : '')
    + (j.remote && !ranAs ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Working from a remote watch</b><span>YouTube refused the download, so Claude watched the video online instead of frame by frame. The copy will be looser — upload the video file for a 1:1 copy.</span></div></div>` : '')
    + (j.state === 'error' ? `<div class="callout err">${icon('alert', 18)}<div class="callout-body"><b>The copy stopped with a problem</b><span>${esc(j.error || j.line || '')}</span><span class="fix">${errFix} If it fails again, ${CC} to look — it reads the job's log and fixes the cause.</span>
        <span class="sc-help"><button type="button" class="btn xs" data-a="help">${icon('wand', 12)}<span>Ask Claude Code</span></button><button type="button" class="btn xs ghost" data-a="folder" title="Copy the folder path">${icon('copy', 12)}<span class="mono">${esc(j.folder_short || j.folder || '')}</span></button></span></div></div>` : '')
    + (j.state === 'stopped' && j.interrupted ? `<div class="callout info">${icon('info', 18)}<div class="callout-body"><span>${esc(j.line || '')}</span></div></div>` : '');
  out.steps = `<section class="sd-sec"><h3>Steps</h3><ol class="sc-steps">${STEPS.map(([key, label]) => {
    const st = steps[key] || {};
    let s = st.state || (j.step === key && run ? 'running' : '');
    if (s === 'running' && !run) s = j.state === 'error' ? 'error' : 'stopped';      // the runner went away mid-step
    const c = s === 'done' ? 'done' : s === 'running' ? 'run' : s === 'error' ? 'err' : s === 'stopped' ? 'stop' : 'todo';
    const ic = { done: 'check', run: 'refresh', err: 'alert', stop: 'pause', todo: 'dot' }[c];
    return `<li class="${c}"><span class="sc-st-ic">${icon(ic, 13)}</span><span class="sc-st-l">${esc(label)}</span><span class="sc-st-t tnum">${esc(c === 'todo' ? '' : dur(st, run ? 0 : (j.ended || j.updated)))}</span></li>`;
  }).join('')}</ol></section>`;
  out.sample = f.sample ? `<section class="sd-sec"><h3>Sample video</h3><video class="sc-sample" src="${esc(f.sample)}" controls preload="metadata" playsinline></video>
      <p class="sd-small">Made by Frontier in the new style — a short script in the reference's niche, never its words.</p></section>` : '';
  const pics = (list, cls2) => `<div class="sc-pics ${cls2}">${list.map((u, i) => `<button type="button" class="sc-pic" data-pic="${esc(u)}" data-n="${i + 1}"><img src="${esc(u)}" alt="" loading="lazy" decoding="async"></button>`).join('')}</div>`;
  const rounds = (j.verify && j.verify.rounds) || [], probs = j.problems || [];
  const scores = j.scores && !Array.isArray(j.scores) ? Object.entries(j.scores).filter(([, v]) => typeof v === 'number') : [];
  out.compare = (f.compares || []).length || j.fidelity != null || scores.length ? `<section class="sd-sec"><h3>Reference vs ours</h3>
      ${j.fidelity != null ? `<div class="sc-fid"><span class="sc-fid-n tnum">${esc(String(j.fidelity))}</span><span class="sc-fid-of">/ 10 fidelity</span><span class="sc-fid-bar"><i style="width:${Math.min(100, j.fidelity * 10)}%"></i></span></div>` : ''}
      ${rounds.length > 1 ? `<p class="sd-small sc-rounds">${rounds.map(r => `Round ${esc(String(r.round))}: <span class="tnum">${esc(String(r.mean ?? '—'))}</span>`).join(' → ')}${j.verify.best ? ` · round ${esc(String(j.verify.best))} kept` : ''}</p>` : ''}
      ${(f.compares || []).length ? pics(f.compares, 'wide') : ''}
      ${scores.length ? `<h4 class="sc-h4">Score per device</h4><ul class="sc-scores">${scores.slice(0, 24).map(([n, v]) => `<li><span>${esc(n.replace(/_/g, ' '))}</span><b class="mono${v < 6 ? ' low' : ''}">${esc(String(v))}</b></li>`).join('')}</ul>` : ''}
      ${probs.length ? `<h4 class="sc-h4">What the critic says is still off</h4><ul class="sc-probs">${probs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        <p class="sd-small">“Refine with Claude Code” on the finished style starts from this list.</p>` : ''}
    </section>` : '';
  out.sheets = (f.sheets || []).length ? `<section class="sd-sec"><h3>Contact sheets <span class="sc-h-n">${f.sheets.length}</span></h3>${pics(f.sheets.slice(0, 24), '')}
      <p class="sd-small">What Claude looked at — timestamped frames from the reference.</p></section>` : '';
  const link = src.url ? `<a class="link sc-src" href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">${esc(shortUrl(src.url))}${icon('external', 12)}</a>` : esc(src.file_name || '—');
  out.source = `<section class="sd-sec"><h3>Source</h3><dl class="sd-facts">
      <div><dt>From</dt><dd>${icon(k.icon, 13)} ${esc(k.label)}</dd></div>
      <div><dt>Depth</dt><dd>${esc(depthLabel(j))}</dd></div>
      <div class="wide"><dt>${src.url ? 'Link' : 'File'}</dt><dd>${link}</dd></div>
      ${src.title ? `<div class="wide"><dt>Video</dt><dd>${esc(src.title)}${src.duration ? ` · <span class="tnum">${esc(clock(src.duration))}</span>` : ''}</dd></div>` : ''}
      ${j.cost && (j.cost.usd || j.cost.minutes) ? `<div><dt>Cost so far</dt><dd class="mono">≈ $${(+j.cost.usd || 0).toFixed(2)}</dd></div>` : ''}
      ${j.folder ? `<div class="wide"><dt>Job folder</dt><dd><button type="button" class="link sc-folder" data-a="folder" title="Copy the path"><span class="mono">${esc(j.folder_short || j.folder)}</span>${icon('copy', 12)}</button></dd></div>` : ''}
    </dl></section>`;
  out.log = (j.lines || []).length ? `<details class="sc-logbox"><summary>What it is doing <span class="sc-h-n">${j.lines.length}</span></summary><pre class="sc-log">${esc(j.lines.slice(-40).join('\n'))}</pre></details>` : '';
  return out;
}

/** the job's own sheet: live while it runs (its own 2.5 s look at GET /api/stylecopy/<id>, like the job theatre) */
export function openJobSheet(id) {
  let j = S.jobs.find(x => x.id === id) || null, timer = 0, closed = false, footKey = '';
  const KEYS = ['hero', 'steps', 'sample', 'compare', 'sheets', 'source', 'log'];
  const body = h(`<div class="sc-sheet">${KEYS.map(k => `<div class="sc-sec" data-s="${k}"></div>`).join('')}</div>`);
  $('[data-s=hero]', body).append(ui.skeleton('line', 3));
  const foot = h('<div style="display:contents"></div>');
  const sh = ui.sheet({ title: j ? jobTitle(j) : 'Style copy', subtitle: 'Copy a style', body, footer: foot, width: 620,
    className: 'sc-sheet-wrap', onClose: () => { closed = true; clearTimeout(timer); },
    initialFocus: () => body.closest('.sheet') });                // not the sample video's controls
  const last = {};
  function paint() {
    if (!j) return;
    const head = sh.el.querySelector('.sheet-head h2'), sub = sh.el.querySelector('.sheet-head p');
    if (head) head.textContent = jobTitle(j);
    if (sub) sub.textContent = `${(KIND[(j.source || {}).kind] || KIND.youtube).label} · ${depthLabel(j)} copy`;
    const sec = sections(j);
    for (const k of KEYS) {
      const html = sec[k] || '';
      if (last[k] === html) continue;
      const box = $(`[data-s=${k}]`, body), open = k === 'log' && $('details', box) && $('details', box).open;
      if (k === 'sample' && html && $('video', box) && $('video', box).getAttribute('src') === (j.files || {}).sample) { last[k] = html; continue; }
      box.innerHTML = html;
      if (open) $('details', box).open = true;
      last[k] = html;
    }
    const ch = channelsCached(), inLib = !!(j.style && ch && ch.byName[j.style]);
    const key = `${j.state}|${inLib}|${!!j.stopping}|${!!j.ghost}`;
    if (key === footKey) return;
    footKey = key;
    const run = isActive(j);
    foot.innerHTML = `<button type="button" class="btn ghost left" data-a="delete">${icon('trash', 16)}<span>${j.state === 'done' ? 'Delete the study' : 'Delete'}</span></button>
      ${run ? (j.stopping ? `<button type="button" class="btn" disabled>${icon('stop', 16)}<span>Stopping…</span></button>`
        : `<button type="button" class="btn" data-a="stop">${icon('stop', 16)}<span>Stop</span></button>`) : ''}
      ${(j.state === 'stopped' || j.state === 'error') && !j.ghost ? `<button type="button" class="btn primary" data-a="resume">${icon('play', 16)}<span>Resume</span></button>` : ''}
      ${j.state === 'done' ? (inLib ? `<button type="button" class="btn primary" data-a="open">${icon('styles', 16)}<span>Open the style</span></button>`
        : `<button type="button" class="btn" data-a="close">Close</button>`) : ''}`;
  }
  async function refresh() {
    clearTimeout(timer);
    try {
      const d = await api(`/api/stylecopy/${encodeURIComponent(id)}`);
      if (closed) return;
      j = d.job;
      paint();
    } catch (e) {
      if (closed) return;
      if (e && e.status === 404) { sh.close(); ui.toast('That style copy is gone.', { kind: 'info' }); return; }
    }
    if (!closed && (!j || isActive(j))) timer = setTimeout(refresh, document.hidden ? 15000 : 2500);
  }
  body.addEventListener('click', e => {
    const b = e.target.closest('[data-pic]');
    if (b) { showPicture(b.dataset.pic, b.closest('.wide') ? 'Reference vs ours' : `Contact sheet ${b.dataset.n}`); return; }
    const a = e.target.closest('[data-a]');
    if (!a || !j) return;
    if (a.dataset.a === 'folder') copyText(j.folder || '');
    else if (a.dataset.a === 'help') askClaude(helpText(j), 'Get help from Claude Code', 'Open the Frontier folder in Claude Code and paste this. Claude reads this copy’s log, fixes the cause, then tells you to press Resume.');
  });
  foot.addEventListener('click', async e => {
    const b = e.target.closest('[data-a]');
    if (!b || !j) return;
    const a = b.dataset.a;
    if (a === 'close') { sh.close(); return; }
    if (a === 'open') { sh.close(); router.go(`/styles?s=${encodeURIComponent(j.style)}`); return; }
    if (a === 'delete') {
      const yes = await ui.confirm({ title: j.state === 'done' ? 'Delete the study?' : 'Delete this style copy?', ok: 'Delete', danger: true,
        text: j.state === 'done' ? 'The study goes: the style bible, the list of devices, the contact sheets, the side-by-side checks and the reference video. '
          + 'The style itself stays in your library — but “Refine with Claude Code” then has only the style file and the link to work from, so later fixes are rougher.'
          : 'It stops, and the study so far, its pictures and the reference video go.' });
      if (yes) {
        const r = await act('delete', id, b);
        if (r) { sh.close(); ui.toast(r.pending ? 'Deleting — it disappears once the copy has stopped' : 'Style copy deleted', { kind: 'info', timeout: 3000 }); }
      }
      return;
    }
    if (await act(a, id, b)) refresh();
  });
  if (j) paint();
  refresh();
  return sh;
}

// ── a copied style's detail sheet: Copied from · fidelity · Refine with Claude Code ───────────────────
function refineText(c, r) {
  const cp = (r && r.copied) || {}, job = cp.job, kit = r && r.kit ? ` Its graphics kit is in learned/copies/${c.name}/kit/.` : '';
  const study = r && r.job_exists && job
    ? ` The study is in ~/.frontier/stylecopy/${job}/ — learned/STYLE_BIBLE.md, learned/DEVICE_LIBRARY.md, learned/STYLE_SPEC.json, the side-by-side checks in build/compare_*.jpg and the critic's notes in job.json (verify.rounds[].problems).`
    : ` The study it was made from has been deleted, so work from the style file itself${cp.url ? ` and look at the reference again (${cp.url})` : ''} — and ask me for a screenshot of what looks off.`;
  return `Refine my copied Frontier style "${c.name}" (styles/${c.name}.json).${kit}${study}`
    + ' Keep it a copy of the look and the edit only — no channel name, logo, presenter, voice or words.'
    + ' What I want changed: <describe what looks off — a graphic, the captions, the colours, the pacing>.';
}
/** a message for Claude Code: written into the desktop app's Claude panel, else shown to copy */
function askClaude(text, title, intro) {
  const fd = typeof window !== 'undefined' && window.frontierDesktop;
  if (fd && typeof fd.prefillInstructions === 'function') {
    Promise.resolve(fd.prefillInstructions(text)).then(() => ui.toast('Written into the Claude panel', { kind: 'ok', timeout: 3000,
      description: 'Check it, then send it.' })).catch(() => openRefineModal(text, title, intro));
    return;
  }
  openRefineModal(text, title, intro);
}
export function openRefine(c) {
  askClaude(refineText(c, copiedOf(c.name)), 'Refine with Claude Code',
    'Open the Frontier folder in Claude Code and paste this. Claude reads the study it made of the reference and fixes what you point at — then reload this page.');
}
function openRefineModal(text, title = 'Refine with Claude Code', intro = '') {
  const body = h(`<div class="vstack" style="gap:16px">
    <p style="color:var(--text-1)">${esc(intro)}</p>
    <div class="field"><span class="field-label">The message</span><textarea class="textarea" rows="5" readonly style="min-height:120px;font-size:13px"></textarea></div>
  </div>`);
  $('textarea', body).value = text;
  const foot = h(`<div style="display:contents"><button type="button" class="btn primary" data-a="copy">${icon('copy', 16)}<span>Copy the message</span></button></div>`);
  ui.modal({ title, subtitle: title.startsWith('Refine') ? 'Tell Claude what looks different from the reference.' : 'Claude Code reads the log and fixes the cause.', body, footer: foot, size: 'md' });
  $('[data-a=copy]', foot).addEventListener('click', () => copyText(text));
}
/** fill `slot` (in openStyleSheet) for a copied style; nothing for any other style */
export function mountSheet(slot, c, { close } = {}) {
  if (!slot) return;
  const paint = () => {
    const r = copiedOf(c.name);
    if (!r) { slot.innerHTML = ''; return; }
    const cp = r.copied || {}, d = DEPTH[cp.depth] || null, url = cp.url || '', ran = r.ran_as && DEPTH[r.ran_as];
    slot.innerHTML = `<section class="sd-sec sc-copied"><h3>Copied style</h3>
      ${r.draft ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Draft</b><span>The sample video did not render, so this style has not been seen end to end yet. Make a short video with it, or ask Claude Code to fix it.</span></div></div>` : ''}
      ${ran || r.remote ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>A looser copy</b><span>${ran ? `The study ran as ${esc(ran.label)}, not ${esc(d ? d.label : 'the depth you picked')}${r.fallback ? ` — ${esc(r.fallback.replace(/\.$/, ''))}` : ''}. ` : ''}${r.remote && !(ran && /youtube/i.test(r.fallback || '')) ? 'Claude watched the video online (YouTube refused the download), not frame by frame. ' : ''}Upload the video file and copy it again for a closer one.</span></div></div>` : ''}
      <dl class="sd-facts">
        <div class="wide"><dt>Copied from</dt><dd>${url ? `<a class="link sc-src" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(shortUrl(url))}${icon('external', 12)}</a>` : esc(cp.title || 'A video you uploaded')}</dd></div>
        <div><dt>Fidelity</dt><dd>${r.fidelity != null ? `<span class="sc-fid sm"><span class="sc-fid-n tnum">${esc(String(r.fidelity))}</span><span class="sc-fid-of">/ 10</span><span class="sc-fid-bar"><i style="width:${Math.min(100, r.fidelity * 10)}%"></i></span></span>` : '—'}</dd></div>
        <div><dt>Study</dt><dd>${d ? esc(d.label) : '—'}${ran ? ` <span class="sc-ran">(ran as ${esc(ran.label)})</span>` : ''}${day(cp.created) ? ` · ${esc(day(cp.created))}` : ''}${r.job_exists ? '' : ' · <span class="sc-ran">study deleted</span>'}</dd></div>
      </dl>
      <div class="sc-copied-acts">
        <button type="button" class="btn sm" data-sc="refine">${icon('wand', 14)}<span>Refine with Claude Code</span></button>
        ${r.job_exists && cp.job ? `<button type="button" class="btn sm ghost" data-sc="study">${icon('eye', 14)}<span>See the study</span></button>` : ''}
      </div>
      <p class="sd-small">The link is for your own reference. Videos in this style copy the look and the edit — never the channel’s name, logo, presenter, voice or words.</p>
    </section>`;
  };
  slot.addEventListener('click', e => {
    const b = e.target.closest('[data-sc]');
    if (!b) return;
    if (b.dataset.sc === 'refine') openRefine(c);
    else if (b.dataset.sc === 'study') { const r = copiedOf(c.name); if (r && r.copied.job) { if (close) close(); setTimeout(() => openJobSheet(r.copied.job), 60); } }
  });
  paint();
  if (!S.loaded) load().then(paint);
}
