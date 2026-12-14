// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · progress/theatre.js (P4) — the job theatre  #/progress/<slug>
//
// One render, live: a big tweened percentage that never goes backwards ("Finishing — final mix" above 95 %),
// the progress bar, elapsed time and an ETA range (only after 10 % and 3 minutes), the stage stepper (classic
// drawStages, ported exactly — see stages.js), the director's sentence + the raw last log line, the full log,
// files appearing as they are made (GET /api/result every 15 s), and the completion moment: the bar completes,
// the last check lands, the video blooms into an ambient-glow player.
//
// Data: the shared poll ('queue' bus events) for the job's row (title, elapsed, state, queue position);
// GET /api/status/<slug> every 1.5 s while it runs (only this job); GET /api/result/<slug> every 15 s.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, api, bus, router, ui, fmt, icon, platform, copyText, clamp, reducedMotion, sleep } from '../core.js';
import { getJobs, getChannels, poll, jobPoster, posterUrl } from '../data.js';
import { computeStages, markFailure, stickStages, currentStage, lookOf, lineKind, directorLine, etaText, titleInfo, isQuietRun,
  isTimelineLog, isStoppedOutside, isShortsLog, IC3_ICON, estimateProgress, phaseText } from './stages.js';
import { enc, cinema, countUp, textModal, imageModal, fetchText, revealJob, fileSafe, shortLabel } from '../projects/media.js';
import { hasLimit, limitText, limitSub } from './limit.js';
import { hasWait, waitText, waitSub, waitShort, waitFor } from './wait.js';

const STATUS_EVERY = 1500, STATUS_HIDDEN = 6000, RESULT_EVERY = 15000, SAY_GAP = 1500;
const words = s => (String(s).trim().match(/\S+/g) || []).length;

// What this page session saw of each render, by slug: when it started (from the poll's elapsed), whether it is a
// timeline-editor render, and what each stage was seen doing (stickStages). A new run of the same slug — the editor's
// Render again, the same title made again — starts a fresh record: another start time, a run after one that ended,
// or a log that starts over.
const RUNS = new Map();
function runRecord(slug, { started = null, running = false, lines = null } = {}) {
  let r = RUNS.get(slug);
  if (!r || (started != null && r.started != null && Math.abs(started - r.started) > 120) || (running && r.ended)
      || (lines != null && lines < r.len)) {
    r = { started: null, tl: false, kind: '', mem: new Map(), ended: false, len: 0 };
    RUNS.set(slug, r);
  }
  if (started != null && r.started == null) r.started = started;
  return r;
}
/** the poll row's start, in seconds (null unless it is running) */
export const rowStarted = (row, at = Date.now()) => (row && row.state === 'running' && row.elapsed != null ? at / 1000 - row.elapsed : null);
/** In Progress list: is this render (running now, or the last one of this slug seen) a timeline-editor render? */
export function runIsTimeline(slug, started = null) {
  return started != null || RUNS.has(slug) ? runRecord(slug, { started, running: started != null }).tl : false;
}
/** In Progress list: it read a timeline-editor render off this run's log */
export function noteTimeline(slug, started = null) { runRecord(slug, { started, running: started != null }).tl = true; }

export function mountTheatre(root, slug) {
  const T = {
    slug, alive: true, ac: new AbortController(),
    state: 'loading', sawRunning: false, finished: false, failed: false, doneShown: false,
    status: null, row: null, rowAt: 0, title: '', info: { title: slug, timeline: false, cloud: false },
    external: false, threed: false, shorts: false, vertical: false, style: '', quiet: false,
    target: 0, shown: 0, raf: 0,
    stages: [], stepKeys: '', stepPrev: new Map(),
    logSig: '', logDirty: true, lines: [],
    sayWant: '', sayAt: 0, sayT: 0,
    result: null, resultMissing: 0, tiles: new Map(), thumbSeen: new Set(), posterTick: 0,
    lib: null, cin: null, timers: new Set(), offs: [], lastElapsed: null, tl: false, renderS: null,
    limit: null, limitSig: '',             // token diet: waiting for your Claude plan's limit to reset (claude_limit)
    wait: null, waitSig: '',               // 10-21: waiting for room, memory or disk, or a step running long (waiting)
    stopped: false, stopping: false, canStop: false, canContinue: false,   // 10-21: Stop / Continue / Cancel
  };
  const later = (fn, ms) => { const t = setTimeout(() => { T.timers.delete(t); if (T.alive) fn(); }, ms); T.timers.add(t); return t; };

  root.innerHTML = `<div class="page th" data-state="loading">
    <div class="th-top">
      <a class="btn ghost sm th-back" href="#/progress">${icon('chevron-left', 16)}<span>In Progress</span></a>
      <span class="spacer"></span>
      <span class="th-ctl"></span>
      <span class="th-status"></span>
      <button type="button" class="btn icon ghost sm th-more" aria-label="More" aria-haspopup="menu" aria-expanded="false">${icon('more', 18)}</button>
    </div>
    <header class="th-head">
      <div class="th-poster" aria-hidden="true"><img alt="" decoding="async"></div>
      <div class="th-head-text">
        <div class="th-kicker"></div>
        <h1 class="th-title"><span class="skeleton sk-line title" style="width:60%;height:28px;display:block"></span></h1>
      </div>
    </header>
    <div class="th-grid">
      <div class="th-main">
        <div class="th-reveal" hidden></div>
        <section class="th-hero card" aria-label="Progress">
          <div class="th-pct-row">
            <div class="th-pct" aria-hidden="true"><span class="th-num">0</span><span class="th-unit">%</span></div>
            <div class="th-words" hidden></div>
          </div>
          <div class="progress th-bar" role="progressbar" aria-label="Render progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><i></i></div>
          <div class="th-stats"><span class="th-el mono"></span><span class="th-eta mono"></span><span class="th-sdone"></span></div>
          <div class="th-limit callout warn" role="status" hidden></div>
          <div class="th-wait callout warn" role="status" hidden></div>
          <div class="th-director">
            <p class="th-say" aria-live="polite"><span class="th-say-a on"></span><span class="th-say-b" aria-hidden="true"></span></p>
            <p class="th-raw mono"></p>
          </div>
          <div class="th-look" hidden></div>
        </section>
        <section class="th-error" hidden></section>
        <section class="th-files card" aria-label="Files made so far">
          <div class="th-sec-h"><h2>Made so far</h2><span class="subtle th-files-sub">Files show up here as Frontier makes them.</span></div>
          <div class="th-files-grid"></div>
          <div class="th-thumbs" hidden></div>
          <p class="th-files-none subtle">Nothing on disk yet.</p>
        </section>
        <details class="th-log card">
          <summary><span class="th-log-sum">${icon('terminal', 16)}<span>Full log</span><span class="th-log-n subtle mono"></span></span>
            <span class="spacer"></span><button type="button" class="btn xs ghost th-log-copy">${icon('copy', 14)}<span>Copy</span></button></summary>
          <pre class="th-pre" tabindex="0" aria-label="Log"></pre>
        </details>
      </div>
      <aside class="th-side">
        <section class="th-stepper card" aria-label="Stages">
          <div class="th-sec-h"><h2>Stages</h2><span class="th-steps-kind subtle"></span></div>
          <ol class="th-steps"></ol>
        </section>
      </aside>
    </div>
  </div>`;
  const R = $('.th', root);
  const el = {
    status: $('.th-status', R), ctl: $('.th-ctl', R), kicker: $('.th-kicker', R), title: $('.th-title', R), poster: $('.th-poster img', R),
    num: $('.th-num', R), pct: $('.th-pct', R), words: $('.th-words', R), bar: $('.th-bar', R),
    elapsed: $('.th-el', R), eta: $('.th-eta', R), sdone: $('.th-sdone', R),
    sayA: $('.th-say-a', R), sayB: $('.th-say-b', R), raw: $('.th-raw', R), look: $('.th-look', R),
    reveal: $('.th-reveal', R), error: $('.th-error', R), hero: $('.th-hero', R), limit: $('.th-limit', R),
    wait: $('.th-wait', R),
    files: $('.th-files-grid', R), thumbs: $('.th-thumbs', R), filesNone: $('.th-files-none', R), filesSec: $('.th-files', R),
    log: $('.th-log', R), pre: $('.th-pre', R), logN: $('.th-log-n', R), steps: $('.th-steps', R), stepsKind: $('.th-steps-kind', R),
  };
  el.poster.addEventListener('error', () => { el.poster.closest('.th-poster').classList.add('broken'); });
  el.poster.addEventListener('load', () => { el.poster.closest('.th-poster').classList.remove('broken'); });
  el.poster.src = jobPoster(slug);

  // ── header ────────────────────────────────────────────────────────────────────────────────
  // a short is 9:16: a portrait header thumb and a portrait player (not pillarboxed in 16:9). Told by the status /
  // queue flag or the library row (kind shorts, aspect 9:16); once a short, always a short on this page
  function syncShape(row) {
    if (row && (row.shorts || row.kind === 'shorts' || row.aspect === '9:16')) T.vertical = true;
    if (T.shorts) T.vertical = true;
    R.classList.toggle('is-short', T.vertical);
  }
  function setTitle(raw) {
    if (!raw || raw === T.title) return;
    T.title = raw;
    T.info = titleInfo(raw);
    if (T.tl) T.info.timeline = true;
    el.title.textContent = T.info.title;
    renderKicker();
    updateDocTitle();
  }
  async function renderKicker() {
    const bits = [];
    let label = T.style, ref = false;
    if (T.style) {
      try {
        const ch = (await getChannels()).byName[T.style];
        if (ch) { label = shortLabel(ch.label) || T.style; ref = !!ch.reference; }
      } catch { /* the channel list is optional here */ }
    }
    if (!T.alive) return;
    if (T.shorts && T.style === 'shorts') label = '';           // the "Short · 9:16" badge says it — not a raw "shorts" style chip
    if (label) bits.push(`<span class="th-style">${ref ? `<img src="${esc(posterUrl(T.style))}" alt="" decoding="async">` : icon('styles', 14)}<span>${esc(label)}</span></span>`);
    if (T.threed) bits.push(`<span class="badge">${icon('cube', 12)}3D</span>`);
    if (T.shorts) bits.push(`<span class="badge">${icon('play', 12)}Short · 9:16</span>`);
    if (T.info.timeline) bits.push(`<span class="badge accent">${icon('scissors', 12)}Timeline render</span>`);
    if (T.info.cloud) bits.push(`<span class="badge run">${icon('cloud', 12)}Cloud</span>`);
    if (T.external) bits.push(`<span class="badge outline" data-tip="Started by a command-line chain or the cloud driver, not from this page. Its log shows here as it is written.">${icon('terminal', 12)}Outside the app</span>`);
    el.kicker.innerHTML = bits.join('');
    for (const img of $$('img', el.kicker)) img.addEventListener('error', () => img.remove(), { once: true });
  }
  // a run outside the app the server gave up on (its log stood still for 3 hours): stopped, not a red failure
  const stoppedOutside = () => T.state === 'error' && isStoppedOutside({ external: T.external, state: 'error', error: T.status && T.status.error });
  function setStatusPill() {
    const s = T.state;
    const qpos = queuePos();
    if (stoppedOutside()) { el.status.innerHTML = '<span class="status queued" data-tip="Started outside the app; its log has not moved for 3 hours, or was deleted.">Stopped</span>'; return; }
    el.status.innerHTML = s === 'running' && T.stopping ? '<span class="status warn" data-tip="Ending everything this render started — a few seconds."><i class="dot"></i>Stopping…</span>'
      : s === 'stopped' ? `<span class="status queued">${icon('stop-fill', 12)}Stopped</span>`
      : s === 'running' && T.quiet ? '<span class="status warn" data-tip="Started outside the app and quiet for a while — it may have finished elsewhere or stopped."><i class="dot"></i>Quiet</span>'
      : s === 'running' && T.limit ? `<span class="status warn" data-tip="${esc(limitSub(T.limit))}"><i class="dot"></i>${T.limit.gave_up ? 'Claude limit hit' : 'Waiting for Claude'}</span>`
      : s === 'running' && T.wait ? `<span class="status warn" data-tip="${esc(waitSub(T.wait))}"><i class="dot"></i>${esc(waitShort(T.wait))}</span>`
      : s === 'running' ? '<span class="status run"><i class="dot"></i>Rendering</span>'
      : s === 'queued' ? `<span class="status queued"><i class="dot"></i>${qpos ? `Queued · #${qpos.n}` : 'Queued'}</span>`
      : s === 'done' ? `<span class="status ready">${icon('check', 12)}Ready</span>`
      : s === 'error' ? `<span class="status err">${icon('x', 12)}Failed</span>`
      : '';
  }
  function updateDocTitle() {
    const t = T.info.title || slug;
    if (T.state === 'running' && T.limit) document.title = `⏸ ${t} — waiting for Claude`;
    else if (T.state === 'running' && T.wait) document.title = `(${Math.floor(T.shown * 100)}%) ${waitShort(T.wait)} — ${t}`;
    else if (T.state === 'running') document.title = `(${Math.floor(T.shown * 100)}%) ${t} — Frontier`;
    else if (T.state === 'queued') document.title = `Queued · ${t} — Frontier`;
    else if (T.state === 'done') document.title = `✓ Done — ${t}`;
    else if (T.state === 'error') document.title = stoppedOutside() ? `Stopped — ${t}` : `✕ Failed — ${t}`;
    else if (T.state === 'stopped') document.title = `■ Stopped — ${t}`;
    else document.title = `${t} — Frontier`;
  }

  // ── Stop / Cancel while it renders, Remove while it waits in line (2026-10-21) ─────────────────────────────────
  function renderCtl() {
    const s = T.state;
    let html = '';
    if (s === 'running' && T.canStop && !T.stopping && !T.external) {
      html = `<button type="button" class="btn sm" data-a="stop">${icon('stop-fill', 14)}<span>Stop</span></button>`
        + `<button type="button" class="btn sm ghost" data-a="cancel">${icon('x', 14)}<span>Cancel video</span></button>`;
    } else if (s === 'queued') {
      html = `<button type="button" class="btn sm ghost" data-a="unqueue">${icon('x', 14)}<span>Remove from queue</span></button>`;
    }
    if (el.ctl.dataset.h !== html) { el.ctl.dataset.h = html; el.ctl.innerHTML = html; }
  }
  async function doStop(btn) {
    const ok = await ui.confirm({
      title: 'Stop this render?',
      text: 'It stops within a few seconds. Everything made so far stays in its folder — Continue picks it up from there.',
      ok: 'Stop render', cancel: 'Keep rendering',
    });
    if (!ok || !T.alive) return;
    btn.classList.add('loading');
    try {
      await api(`/api/job/${enc(slug)}/stop`, { method: 'POST' });
      T.stopping = true;
      setStatusPill();
      renderCtl();
    } catch (e) {
      ui.toast('Couldn’t stop it', { kind: 'err', description: e.message });
    } finally {
      btn.classList.remove('loading');
      poll.now();
      clearTimeout(statusT);
      fetchStatus();
    }
  }
  async function doCancel(btn) {
    const ok = await ui.confirm({
      title: 'Cancel this video?',
      text: `${T.state === 'running' ? 'It stops now and' : 'It'} leaves In Progress. What it made so far goes to the Trash — a video you finished before stays in your library.`,
      ok: 'Cancel video', cancel: 'Keep it', danger: true,
    });
    if (!ok || !T.alive) return;
    btn.classList.add('loading');
    try {
      const r = await api(`/api/job/${enc(slug)}/cancel`, { method: 'POST', body: { discard: true } });
      ui.toast('Video cancelled', { kind: r.trash ? 'warn' : 'ok',
        description: r.trash ? `Its folder stays: ${r.trash}.` : r.state === 'stopping' ? 'What it made goes to the Trash once it has stopped.' : 'What it made is in the Trash.' });
      poll.now();
      router.go('/progress');
    } catch (e) {
      ui.toast('Couldn’t cancel it', { kind: 'err', description: e.message });
      btn.classList.remove('loading');
    }
  }
  async function doUnqueue(btn) {
    btn.classList.add('loading');
    try {
      await api(`/api/job/${enc(slug)}/cancel`, { method: 'POST', body: { discard: false } });
      ui.toast('Removed from the queue', { kind: 'ok' });
      poll.now();
      router.go('/progress');
    } catch (e) {
      ui.toast('Couldn’t remove it', { kind: 'err', description: e.message });
      btn.classList.remove('loading');
    }
  }
  async function doContinue(btn) {
    btn.classList.add('loading');
    try {
      await api(`/api/job/${enc(slug)}/continue`, { method: 'POST' });
      ui.toast(T.state === 'error' ? 'Trying it again' : 'Back in the queue', { kind: 'ok', description: 'What is finished is not made again.' });
      poll.now();
      bus.emit('theatre-again', slug);                   // progress.js opens this page again, on the new run
    } catch (e) {
      ui.toast('Couldn’t continue it', { kind: 'err', description: e.message });
      btn.classList.remove('loading');
    }
  }
  el.ctl.addEventListener('click', e => {
    const a = e.target.closest('[data-a]');
    if (!a || a.classList.contains('loading')) return;
    if (a.dataset.a === 'stop') doStop(a);
    else if (a.dataset.a === 'cancel') doCancel(a);
    else if (a.dataset.a === 'unqueue') doUnqueue(a);
  });

  // ── progress: tweened, never backwards ───────────────────────────────────────────────────────
  function paintNumber() {
    const v = T.state === 'done' ? Math.round(T.shown * 100) : Math.min(99, Math.floor(T.shown * 100));
    el.num.textContent = String(v);
    el.bar.setAttribute('aria-valuenow', String(v));
  }
  function setTarget(p) {
    p = clamp(+p || 0, 0, 1);
    if (p <= T.target && !(p === 1 && T.target < 1)) { syncWords(); return; }
    T.target = p;
    el.bar.style.setProperty('--p', String(p));
    cancelAnimationFrame(T.raf);
    const from = T.shown, t0 = performance.now(), ms = reducedMotion() ? 0 : 1200;
    const step = now => {
      if (!T.alive) return;
      const k = ms ? Math.min(1, (now - t0) / ms) : 1, e = 1 - Math.pow(1 - k, 3);
      T.shown = from + (p - from) * e;
      paintNumber();
      if (k < 1) T.raf = requestAnimationFrame(step);
    };
    T.raf = requestAnimationFrame(step);
    syncWords();
  }
  function syncWords() {
    const s = T.state;
    let words = '';
    if (s === 'queued') { const q = queuePos(); words = q ? `<span>#${q.n} in line</span>` : '<span>Waiting in line</span>'; }
    else if (s === 'running' && T.target > 0.95) words = '<span>Finishing</span> <span class="serif">— final mix</span>';
    else if (s === 'done' && T.doneShown) words = `<span class="th-ok">${icon('check-circle', 40)}</span><span>Ready</span>`;
    else if (s === 'error') words = stoppedOutside() ? '<span>Stopped</span>' : `<span class="th-bad">${icon('x-circle', 40)}</span><span>Failed</span>`;
    else if (s === 'stopped') words = `<span class="th-stop">${icon('stop-fill', 36)}</span><span>Stopped</span>`;
    if (el.words.dataset.w !== words) { el.words.dataset.w = words; el.words.innerHTML = words; }
    el.words.hidden = !words;
    el.pct.hidden = !!words;
    el.bar.classList.toggle('finishing', s === 'running' && T.target > 0.95);
    el.bar.classList.toggle('err', s === 'error' && !stoppedOutside());
  }

  // ── elapsed + ETA (ticks every second from the poll row) ─────────────────────────────────────
  function elapsedNow() {
    if (!T.row || T.row.elapsed == null || T.row.state !== 'running') return null;
    return T.row.elapsed + Math.max(0, (Date.now() - T.rowAt) / 1000);
  }
  function tick() {
    if (!T.alive) return;
    if (!document.hidden) {
      if (T.state === 'running') {
        const e = elapsedNow();
        if (e != null) T.lastElapsed = e;
        el.elapsed.textContent = e != null ? `${fmt.dur(e)} elapsed` : '';
        el.eta.textContent = e != null ? etaText(e, T.target) : '';
        updateDocTitle();
      } else if (T.state === 'queued') {
        const q = queuePos();
        el.elapsed.textContent = '';
        el.eta.textContent = '';
        el.sdone.textContent = q ? `${q.ahead ? `${fmt.plural(q.ahead, 'video')} ahead` : 'Next in line'}${q.front ? ` · starts after “${titleInfo(q.front.title).title}”` : ''}` : '';
      }
    }
    later(tick, 1000);
  }
  function queuePos() {
    const q = poll.last();
    if (!q) return null;
    const i = (q.queued || []).findIndex(j => j.slug === slug);
    if (i < 0) return null;
    const front = (q.active || []).find(j => !j.external) || null;
    return { n: i + 1, ahead: i + (front ? 1 : 0), front };
  }

  // ── director's sentence: one change per 1.5 s, crossfaded ───────────────────────────────────
  function say(text) {
    if (!text || text === T.sayWant) return;
    T.sayWant = text;
    clearTimeout(T.sayT);
    const wait = Math.max(0, T.sayAt + SAY_GAP - Date.now());
    T.sayT = later(() => {
      T.sayAt = Date.now();
      const on = el.sayA.classList.contains('on') ? el.sayA : el.sayB, off = on === el.sayA ? el.sayB : el.sayA;
      if (on.textContent === T.sayWant) return;
      off.textContent = T.sayWant;
      off.classList.add('on'); off.removeAttribute('aria-hidden');
      on.classList.remove('on'); on.setAttribute('aria-hidden', 'true');
    }, wait);
  }

  // ── stepper ─────────────────────────────────────────────────────────────────────────────────
  function stepNode(s) {
    if (s.cls === 'done') return icon('check', 12);
    if (s.cls === 'error') return icon('x', 12);
    if (s.cls === 'active') return '<i class="th-pulse" aria-hidden="true"></i>';
    return '';
  }
  const STATE_WORD = { done: 'Done', active: 'Now', wait: 'Up next', skip: 'Skipped', error: 'Stopped here', unreached: 'Not reached' };
  function renderSteps(stages) {
    const keys = (T.shorts ? 'sh:' : T.threed ? '3d:' : '2d:') + stages.map(s => s.k).join(',');
    if (keys !== T.stepKeys) {
      T.stepKeys = keys;
      T.stepPrev.clear();
      el.stepsKind.textContent = T.shorts ? 'Short' : T.threed ? '3D video' : T.tl ? 'Timeline render' : '';
      el.steps.innerHTML = stages.map(s => `<li class="th-step" data-k="${esc(s.k)}">
        <span class="th-node"></span>
        <div class="th-step-body">
          <div class="th-step-top">${s.ic && (T.threed || T.shorts) ? `<span class="th-step-ic">${icon(IC3_ICON[s.ic] || 'cube', 14)}</span>` : ''}<b>${esc(s.label)}</b><span class="th-step-state"></span></div>
          <p class="th-step-note"></p>
          <div class="th-mini" hidden><span class="progress hair"><i></i></span><span class="th-mini-n mono"></span></div>
        </div>
      </li>`).join('');
    }
    const nextIdx = stages.findIndex((s, i) => s.cls === 'wait' && stages.slice(0, i).some(x => x.cls === 'active' || x.cls === 'done'));
    stages.forEach((s, i) => {
      const li = el.steps.querySelector(`[data-k="${CSS.escape(s.k)}"]`);
      if (!li) return;
      const prev = T.stepPrev.get(s.k);
      if (prev !== s.cls) {
        li.className = `th-step is-${s.cls}${prev && prev !== 'done' && s.cls === 'done' ? ' landed' : ''}`;
        $('.th-node', li).innerHTML = stepNode(s);
        if (s.cls === 'active') li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
        T.stepPrev.set(s.k, s.cls);
      }
      const st = $('.th-step-state', li);
      const word = s.cls === 'wait' ? (i === nextIdx ? 'Up next' : '') : (STATE_WORD[s.cls] || '');
      if (st.textContent !== word) st.textContent = word;
      const stCls = `th-step-state${s.cls === 'active' ? ' badge accent' : ''}`;
      if (st.className !== stCls) st.className = stCls;
      const note = $('.th-step-note', li);
      const n = s.note || '';
      if (note.textContent !== n) note.textContent = n;
      note.hidden = !n;
      const mini = $('.th-mini', li);
      mini.hidden = !s.mini;
      if (s.mini) {
        $('i', mini).style.setProperty('--p', String(clamp(s.fr || 0, 0, 1)));
        $('.th-mini-n', mini).textContent = s.phase ? phaseText(s) : s.frN ? `${s.frK}/${s.frN}` : fmt.pct(s.fr);
      }
    });
    if (T.state === 'running') {
      const total = stages.filter(s => s.cls !== 'skip').length;
      const done = stages.filter(s => s.cls === 'done').length;
      el.sdone.textContent = total ? `${done} of ${total} stages done` : '';
    }
  }

  // ── log ─────────────────────────────────────────────────────────────────────────────────────
  function renderLog(force = false) {
    const lines = T.lines;
    el.logN.textContent = lines.length ? `${fmt.num(lines.length)} ${lines.length >= 500 ? 'latest lines' : lines.length === 1 ? 'line' : 'lines'}` : 'empty so far';
    const sig = `${lines.length}|${lines[lines.length - 1] || ''}|${lines[lines.length - 2] || ''}|${lines[0] || ''}`;
    if (sig === T.logSig && !force) return;
    if (!el.log.open && !force) { T.logDirty = true; return; }
    T.logSig = sig;
    T.logDirty = false;
    const pre = el.pre;
    const stick = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
    pre.innerHTML = lines.map(l => {
      const k = lineKind(l, T.threed);
      const ic = k.icon ? `<span class="th-li">${icon(k.icon, 12)}</span>` : '';
      return k.err ? `<span class="e">${esc(l)}</span>` : k.head ? `${ic}<b>${esc(l)}</b>` : ic + esc(l);
    }).join('\n');
    if (stick || force) pre.scrollTop = pre.scrollHeight;
  }
  el.log.addEventListener('toggle', () => { if (el.log.open) { renderLog(true); } });
  $('.th-log-copy', R).addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); copyText(T.lines.join('\n')); });

  // ── files as they appear (/api/result) ──────────────────────────────────────────────────────
  function tile(key, html, after) {
    let t = T.tiles.get(key);
    if (!t) {
      t = h(`<div class="th-tile" data-key="${esc(key)}">${html}</div>`);
      T.tiles.set(key, t);
      el.files.append(t);
      if (!reducedMotion()) t.classList.add('enter');
      if (after) after(t);
    }
    return t;
  }
  function renderResult(r) {
    const s = enc(slug), base = fileSafe(T.info.title || slug);
    let any = false;
    if (r.script) {
      any = true;
      tile('script', `<span class="icon-tile">${icon('type', 18)}</span><div class="th-tile-text"><b>Script</b><span class="th-script-n">ready</span></div>
        <button type="button" class="btn sm" data-a="script">${icon('eye', 16)}<span>Read the script</span></button>`, t => {
        fetchText(`/f/script/${s}`, { signal: T.ac.signal }).then(txt => { const n = $('.th-script-n', t); if (n) n.textContent = `${fmt.num(words(txt))} words`; }).catch(() => {});
      });
    }
    if (r.audio) {
      any = true;
      tile('audio', `<span class="icon-tile">${icon('mic', 18)}</span><div class="th-tile-text"><b>Narration</b><span>The voiceover, recorded</span></div>
        <audio controls preload="none" src="/f/audio/${s}"></audio>`);
    }
    if (+r.images > 0) {
      any = true;
      const t = tile('images', `<span class="icon-tile">${icon('image', 18)}</span><div class="th-tile-text"><b class="th-count mono" data-v="0">0</b><span>${T.shorts ? 'keyframes drawn' : 'pictures made'}</span></div>`);
      countUp($('.th-count', t), +r.images);
    }
    if (+r.clips > 0) {
      any = true;
      const t = tile('clips', `<span class="icon-tile">${icon('video', 18)}</span><div class="th-tile-text"><b class="th-count mono" data-v="0">0</b><span>${T.shorts ? 'shots filmed' : 'stock clips downloaded'}</span></div>`);
      countUp($('.th-count', t), +r.clips);
    }
    if (r.srt) {
      any = true;
      tile('srt', `<span class="icon-tile">${icon('captions', 18)}</span><div class="th-tile-text"><b>Captions</b><span>${T.shorts ? 'SRT, word by word' : 'SRT for YouTube'}</span></div>
        <a class="btn sm" href="/f/srt/${s}" download="${esc(base)}.srt">${icon('download', 16)}<span>Download</span></a>`);
    }
    if (r.desc) {
      any = true;
      tile('desc', `<span class="icon-tile">${icon('list', 18)}</span><div class="th-tile-text"><b>YouTube description</b><span>Text, chapters and tags</span></div>
        <button type="button" class="btn sm" data-a="desc">${icon('eye', 16)}<span>Read</span></button>`);
    }
    const thumbs = Array.isArray(r.thumbs) ? r.thumbs : [];
    if (thumbs.length) {
      any = true;
      el.thumbs.hidden = false;
      for (const name of thumbs) {
        if (T.thumbSeen.has(name)) continue;
        T.thumbSeen.add(name);
        const src = `/f/thumb/${s}/${enc(name)}?t=${Date.now()}`;
        const b = h(`<button type="button" class="th-thumb${reducedMotion() ? '' : ' enter'}" data-thumb="${esc(name)}" data-src="${esc(src)}" aria-label="Open ${esc(name)}"><img src="${esc(src)}" alt="" decoding="async"></button>`);
        $('img', b).addEventListener('error', () => b.remove(), { once: true });
        el.thumbs.append(b);
      }
      if (T.posterTick !== thumbs.length) {           // the header poster becomes the real thumbnail
        T.posterTick = thumbs.length;
        el.poster.src = `${jobPoster(slug)}?t=${Date.now()}`;
      }
    }
    el.filesNone.hidden = any;
  }
  async function fetchResult(again = true) {
    try {
      const r = await api(`/api/result/${enc(slug)}`, { signal: T.ac.signal });
      T.result = r;
      T.resultMissing = 0;
      setTitle(T.title || r.title);
      renderResult(r);
    } catch (e) {
      if (e && e.name === 'AbortError') return;
      if (e && e.status === 404) {
        T.resultMissing++;
        if (T.external && T.resultMissing >= 2) {           // a run outside the app writes elsewhere: say so, stop asking
          el.filesNone.textContent = 'This run writes its files outside Frontier’s output folder, so they don’t show here.';
          return;
        }
      }
    }
    if (again && T.alive && !T.finished && !T.failed && !T.stopped) later(() => fetchResult(true), RESULT_EVERY);
  }
  el.filesSec.addEventListener('click', e => {
    const a = e.target.closest('[data-a]');
    const th = e.target.closest('[data-thumb]');
    if (th) { imageModal({ title: th.dataset.thumb, src: th.dataset.src, filename: `${fileSafe(T.info.title || slug)} — ${th.dataset.thumb}` }); return; }
    if (!a) return;
    if (a.dataset.a === 'script') textModal({ title: 'Script', subtitle: T.info.title, url: `/f/script/${enc(slug)}`, filename: `${fileSafe(T.info.title || slug)} — script.txt`, countWords: true });
    else if (a.dataset.a === 'desc') textModal({ title: 'YouTube description', subtitle: T.info.title, url: `/f/desc/${enc(slug)}`, filename: `${fileSafe(T.info.title || slug)} — description.txt` });
  });

  // ── /api/status ─────────────────────────────────────────────────────────────────────────────
  let statusT = 0, statusBusy = false;
  function scheduleStatus() {
    clearTimeout(statusT);
    T.timers.delete(statusT);
    if (!T.alive || T.finished || T.failed) return;
    const ms = T.state === 'running' ? (document.hidden ? STATUS_HIDDEN : STATUS_EVERY) : (document.hidden ? 20000 : 6000);
    statusT = later(fetchStatus, ms);
  }
  async function fetchStatus() {
    if (statusBusy || !T.alive) return;
    statusBusy = true;
    let s = null, gone = false;
    try {
      s = await api(`/api/status/${enc(slug)}`, { signal: T.ac.signal });
    } catch (e) {
      if (e && e.name === 'AbortError') { statusBusy = false; return; }
      // a failed job answers HTTP 200 with its message in `error`; core.api throws on that, but it IS the status
      if (e && e.status === 200 && e.data && Array.isArray(e.data.lines)) s = e.data;
      else if (e && e.status === 404) gone = true;
      // else offline: the shell says so; keep the last picture and try again
    } finally {
      statusBusy = false;
    }
    if (!T.alive) return;
    if (gone) { onGone(); return; }
    if (s) { try { onStatus(s); } catch (err) { console.error('[theatre]', err); } }
    scheduleStatus();
  }

  function onStatus(s) {
    if (!T.alive) return;
    T.status = s;
    T.lines = Array.isArray(s.lines) ? s.lines.map(l => String(l ?? '')) : [];
    const was3d = T.threed, wasShort = T.shorts;
    T.threed = !!s.threed;
    // a short (Short-form studio): the flag, or its own "=== Shorts: …" lines for a row that carries none
    T.shorts = !!s.shorts || (T.row && T.row.slug === slug && !!T.row.shorts) || isShortsLog(T.lines);
    syncShape();
    if (s.style && s.style !== T.style) { T.style = s.style; renderKicker(); }
    else if (was3d !== T.threed || wasShort !== T.shorts) renderKicker();
    // 10-21: a stopped render (Stop in the Studio, or Frontier closed while it rendered) is neither done nor failed
    const isStopped = s.state === 'stopped' || !!s.stopped;
    if (T.stopped && !isStopped) { bus.emit('theatre-again', slug); return; }   // continued meanwhile: a new run
    const error = isStopped ? null : (s.error || null);
    const done = !!s.done && !isStopped;
    const state = isStopped ? 'stopped' : error ? 'error' : done ? 'done' : s.state === 'queued' ? 'queued' : 'running';
    const stopSig = `${!!s.stopping}|${!!s.can_stop}`, stopWas = `${T.stopping}|${T.canStop}`;
    T.stopping = !!s.stopping;
    T.canStop = !!s.can_stop;
    T.canContinue = !!s.can_continue;
    if (state === 'running') T.sawRunning = true;
    // this run's record (a new run of the slug starts a fresh one); a timeline-editor render is told by its log
    const run = runRecord(slug, { started: rowStarted(T.row && T.row.slug === slug ? T.row : null, T.rowAt),
      running: state === 'running' || state === 'queued', lines: T.lines.length });
    if (!run.tl && (s.timeline || (T.row && T.row.timeline) || T.info.timeline || isTimelineLog(T.lines))) run.tl = true;
    if (run.tl !== T.tl) { T.tl = run.tl; T.info = { ...T.info, timeline: T.tl || titleInfo(T.title).timeline }; renderKicker(); }
    setState(state);
    syncLimit(state === 'running' && hasLimit(s.claude_limit) ? s.claude_limit : null);
    syncWait(state === 'running' && !T.limit && hasWait(s.waiting) ? s.waiting : null);

    // stages, ported exactly; a failure names the stage that stopped (studio presentation). Stages this page saw
    // working or done keep it when their lines fall out of the last 500 (stickStages).
    const kind = T.shorts ? 'shorts' : T.threed ? '3d' : run.tl ? 'tl' : '2d';
    if (run.kind !== kind) { run.kind = kind; run.mem = new Map(); }
    let stages = computeStages(T.lines, done, error, T.threed, run.tl, T.shorts,
      { presenter: !!s.presenter, doneKeys: Array.isArray(s.stages_done) ? s.stages_done : [] });
    if (error || isStopped) stages = markFailure(stages, error || 'stopped');      // "Stopped here"
    stages = stickStages(run.mem, stages, { ended: done || !!error || isStopped });
    run.len = T.lines.length;
    if (done || error || isStopped) run.ended = true;
    T.stages = stages;
    if (!(state === 'done' && !T.finished && T.sawRunning && !reducedMotion())) renderSteps(stages);

    // director + raw line + look
    const cur = currentStage(stages);
    say(state === 'stopped' ? (s.interrupted ? 'Frontier was closed while it rendered. Continue picks it up where it was.'
      : 'Stopped. Everything it made so far is kept — Continue picks it up from there.')
      : T.stopping && state === 'running' ? 'Stopping — ending everything this render started…'
      : T.limit && state === 'running' ? limitText(T.limit)
      : T.quiet && state === 'running' ? 'No news from this run for a while — it may have finished elsewhere or stopped.'
      : directorLine(cur, { state, error, timeline: T.info.timeline, threed: T.threed, shorts: T.shorts }));
    const last = [...T.lines].reverse().find(l => l.trim()) || '';
    el.raw.textContent = last;
    el.raw.title = last;
    el.raw.hidden = !last || state === 'done';
    const lk = lookOf(T.lines);
    el.look.hidden = !lk;
    if (lk) el.look.innerHTML = `<span class="th-look-k">✨ Look</span><b>${esc(lk.name)}</b><span class="subtle">— ${esc(lk.line)}</span>`;

    renderLog();
    if (stopSig !== stopWas) setStatusPill();
    renderCtl();
    if (state === 'error') fail(error);
    else if (state === 'stopped') stopped(s);
    else if (state === 'done') finish();
    else {
      // a normal render: its own stages and step bars (estimateProgress) — the server's count put a 30-minute video at
      // 67 % in its 20th minute. 3D, timeline, shorts, runs of a few steps and runs started outside the app
      // (full: false) keep the server's own numbers.
      const est = !T.threed && !T.tl && !T.shorts && s.full !== false ? estimateProgress(T.stages) : null;
      setTarget(est != null ? est : s.progress);
    }
  }

  // token diet: a render waiting for your Claude plan's limit to reset — the callout, the pill, the tab title
  function syncLimit(lim) {
    const sig = lim ? `${limitText(lim)}|${limitSub(lim)}` : '';
    T.limit = lim;
    if (sig === T.limitSig) return;
    T.limitSig = sig;
    el.limit.hidden = !lim;
    el.limit.innerHTML = lim ? `${icon('hourglass', 18)}<div class="callout-body"><b>${esc(limitText(lim))}</b><p>${esc(limitSub(lim))}</p></div>` : '';
    setStatusPill();
    updateDocTitle();
  }

  // 10-21: what else the render waits for (browser room, memory, disk, a step running long) and what to do about it
  function syncWait(w) {
    const since = w ? waitFor(w) : '';
    const sig = w ? `${w.kind}|${waitText(w)}|${waitSub(w)}|${since}` : '';
    T.wait = w;
    if (sig === T.waitSig) return;
    T.waitSig = sig;
    el.wait.hidden = !w;
    el.wait.dataset.kind = w ? String(w.kind || '') : '';
    el.wait.innerHTML = w ? `${icon(w.kind === 'slow' ? 'hourglass' : 'alert', 18)}<div class="callout-body"><b>${esc(waitText(w))}</b>`
      + `<p>${esc(waitSub(w))}${since ? ` <span class="subtle">(${esc(since)})</span>` : ''}</p></div>` : '';
    setStatusPill();
    updateDocTitle();
  }

  function setState(state) {
    if (state === T.state) return;
    T.state = state;
    R.dataset.state = state;
    setStatusPill();
    syncWords();
    updateDocTitle();
    if (state === 'queued') { el.elapsed.textContent = ''; el.eta.textContent = ''; }
    if (state === 'running') el.sdone.textContent = '';
  }

  // ── completion moment ─────────────────────────────────────────────────────────────────────────
  async function finish() {
    if (T.finished) return;
    T.finished = true;
    const animated = T.sawRunning && !reducedMotion();
    el.eta.textContent = '';
    setTarget(1);
    paintNumber();
    // the library row: editable, render time, the poster
    let lib = null;
    try { const d = await getJobs(true); lib = d.jobs.find(j => j.slug === slug) || null; } catch { lib = null; }
    if (!T.alive) return;
    T.lib = lib;
    syncShape(lib);
    if (lib) setTitle(T.title || lib.title);
    // the render time: measured here when this page watched it run; else the library's — never for a timeline-editor
    // render, whose library number counts from the first render's start
    const watched = T.sawRunning && +T.lastElapsed > 0;
    const rendered = watched ? +T.lastElapsed : (!T.info.timeline && lib && +lib.render_s > 0 ? +lib.render_s : null);
    T.renderS = rendered;
    el.elapsed.textContent = rendered ? `Rendered in ${fmt.mins(rendered / 60)}` : '';
    el.sdone.textContent = '';
    if (animated) await sleep(1100);                    // the bar completes, then the last check lands
    if (!T.alive) return;
    T.doneShown = true;
    syncWords();
    renderSteps(T.stages);
    await fetchResult(false);                            // the last files (thumbnails, captions, description)
    if (animated) await sleep(500);
    if (!T.alive) return;
    let hasVideo = !!(T.status && T.status.video);
    if (!hasVideo && T.result && T.result.video) hasVideo = true;
    buildReveal(hasVideo, lib, animated);
  }

  function buildReveal(hasVideo, lib, animated) {
    const box = el.reveal;
    box.hidden = false;
    if (!hasVideo) {
      box.innerHTML = `<div class="callout info">${icon('info', 18)}<div class="callout-body"><b>It finished${T.external ? ' outside the app' : ''}.</b>
        <p>${T.external ? 'This run was made by a command-line chain or the cloud driver; its video is wherever that run puts it — check All Projects and Cloud Render.' : 'The video file isn’t in Frontier’s output folder.'}</p>
        <p class="fix"><a href="#/projects">All Projects</a> · <a href="#/cloud">Cloud Render</a></p></div></div>`;
      return;
    }
    const poster = `${jobPoster(slug)}?t=${Date.now()}`;
    T.cin = cinema({ slug, poster, title: T.info.title, pre: animated });
    const title = T.info.title || slug;
    const actions = h(`<div class="th-actions">
      <button type="button" class="btn primary lg" data-a="play">${icon('play-fill', 16)}<span>Play</span></button>
      <button type="button" class="btn lg" data-a="reveal">${icon('folder-open', 16)}<span>${esc(platform.revealLabel)}</span></button>
      ${lib && lib.editable ? `<a class="btn lg" href="/editor/${enc(slug)}">${icon('scissors', 16)}<span>Edit timeline</span></a>` : ''}
      <button type="button" class="btn lg" data-a="share">${icon('share', 16)}<span>Share card</span></button>
      <a class="btn ghost lg" href="#/projects/${enc(slug)}">${icon('arrow-up-right', 16)}<span>Open the project</span></a>
    </div>`);
    const warns = lib && Array.isArray(lib.warnings) ? lib.warnings : [];
    box.replaceChildren(T.cin.el, ...(warns.length ? [h(`<div class="callout warn" role="status">${icon('alert', 18)}<div class="callout-body"><b>Check this video before you use it</b>${warns.map(w => `<p>${esc(w)}</p>`).join('')}</div></div>`)] : []), actions);
    actions.addEventListener('click', e => {
      const a = e.target.closest('[data-a]');
      if (!a) return;
      if (a.dataset.a === 'play') { const v = T.cin.video; v.focus({ preventScroll: true }); v.play().catch(() => {}); }
      else if (a.dataset.a === 'reveal') revealJob(slug, a);
      else if (a.dataset.a === 'share') {
        // the share card prints the render time this page stands behind (none for a timeline-editor re-render)
        const render_s = T.info.timeline ? null : T.renderS;
        const job = lib ? { ...lib, render_s } : { slug, title, style: T.style, style_label: '', seconds: null, est_usd: null, render_s, poster: jobPoster(slug) };
        import('../share.js').then(m => m.openShareCard(job));
      }
    });
    if (animated) {
      requestAnimationFrame(() => requestAnimationFrame(() => { if (T.cin) T.cin.bloom(); }));
      later(() => box.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
    }
  }

  // ── failure ─────────────────────────────────────────────────────────────────────────────────
  function fail(error) {
    if (T.failed) return;
    T.failed = true;
    el.eta.textContent = '';
    const e = elapsedNow() ?? T.lastElapsed;
    el.elapsed.textContent = e != null ? `Stopped after ${fmt.dur(e)}` : '';
    el.sdone.textContent = '';
    el.error.hidden = false;
    paintFail(error);
    el.log.open = true;
    renderLog(true);
  }
  // the failure's and the stop's buttons (one listener: the box is painted again when the poll learns more)
  el.error.addEventListener('click', ev => {
    const a = ev.target.closest('[data-a]');
    if (!a || a.classList.contains('loading')) return;
    const error = String((T.status && T.status.error) || '');
    if (a.dataset.a === 'ask') import('../shell.js').then(m => m.openAskClaude({ context: `the render of “${T.info.title || slug}” ${stoppedOutside() ? 'stopped outside the app' : 'failed'}: ${error.slice(0, 300)}` }));
    else if (a.dataset.a === 'copy-err') copyText(error);
    else if (a.dataset.a === 'copy-log') copyText(T.lines.join('\n'));
    else if (a.dataset.a === 'continue') doContinue(a);
    else if (a.dataset.a === 'cancel') doCancel(a);
  });
  /** the callout (again when the poll says late that the run was started outside the app) */
  function paintFail(error) {
    const quiet = stoppedOutside();
    el.error.innerHTML = `<div class="callout ${quiet ? 'info' : 'err'}">${icon(quiet ? 'info' : 'alert-circle', 18)}<div class="callout-body">
      <b>${quiet ? 'It stopped outside the app' : 'The render stopped'}</b>
      <p class="th-err-msg"></p>
      <p class="fix">${quiet ? 'A command-line chain or the cloud driver started it. It may have finished elsewhere — check All Projects — or died; ask Claude Code to look at its log.' : '<strong>How to fix:</strong> Ask Claude Code — it reads the log and fixes it.'}</p>
      <div class="th-err-acts">
        ${T.canContinue && !quiet ? `<button type="button" class="btn sm" data-a="continue">${icon('refresh', 16)}<span>Try again</span></button>` : ''}
        <button type="button" class="btn sm" data-a="ask">${icon('terminal', 16)}<span>Ask Claude Code</span></button>
        <button type="button" class="btn sm ghost" data-a="copy-err">${icon('copy', 16)}<span>Copy the error</span></button>
        <button type="button" class="btn sm ghost" data-a="copy-log">${icon('copy', 16)}<span>Copy the log</span></button>
      </div></div></div>`;
    $('.th-err-msg', el.error).textContent = String(error);
  }

  // ── stopped (10-21): Stop in the Studio, or Frontier closed while it rendered — neither done nor failed ─────────
  function stopped(s) {
    if (T.stopped) return;
    T.stopped = true;
    el.eta.textContent = '';
    el.elapsed.textContent = s.stop_after != null ? `Stopped after ${fmt.dur(s.stop_after)}` : '';
    el.sdone.textContent = '';
    if (s.stop_progress != null) setTarget(s.stop_progress);       // how far it got
    el.error.hidden = false;
    el.error.innerHTML = `<div class="callout info">${icon('info', 18)}<div class="callout-body">
      <b>${s.interrupted ? 'Frontier was closed while this video rendered' : 'You stopped this render'}</b>
      <p>Everything it made so far stays in its folder. <strong>Continue</strong> puts it back in the queue and picks up where it
        stopped: what is finished — the script, the voice, the footage, finished segments — is not made again.</p>
      <div class="th-err-acts">
        ${T.canContinue ? `<button type="button" class="btn sm primary" data-a="continue">${icon('play-fill', 16)}<span>Continue</span></button>` : ''}
        <button type="button" class="btn sm ghost" data-a="cancel">${icon('trash', 16)}<span>Cancel video</span></button>
        <button type="button" class="btn sm ghost" data-a="copy-log">${icon('copy', 16)}<span>Copy the log</span></button>
      </div></div></div>`;
  }

  // ── gone: Frontier does not know this slug ──────────────────────────────────────────────────
  async function onGone() {
    if (!T.alive) return;
    let lib = null;
    try { const d = await getJobs(true); lib = d.jobs.find(j => j.slug === slug) || null; } catch { lib = null; }
    if (!T.alive) return;
    if (lib) { router.replace(`/projects/${enc(slug)}`); return; }
    const q = poll.last();
    if (q && (q.queued || []).some(j => j.slug === slug)) { setState('queued'); later(fetchStatus, 6000); return; }
    T.alive = false;
    R.replaceChildren(ui.empty({ icon: 'help', title: 'Frontier doesn’t know this render',
      text: 'It isn’t rendering, waiting or in your library. Frontier forgets finished renders when it restarts — finished videos are in All Projects.',
      action: { label: 'All Projects', href: '#/projects', icon: 'folder' } }));
    document.title = 'In Progress — Frontier';
  }

  // ── the shared poll: title, elapsed, queue position, state changes ─────────────────────────────
  function onQueue(q) {
    if (!T.alive || !q) return;
    const row = (q.jobs || []).find(j => j.slug === slug) || null;
    const prevState = T.row && T.row.state;
    T.row = row;
    T.rowAt = q.at || Date.now();
    syncShape(row);
    if (row) {
      if (row.external && !T.external) {
        T.external = true;
        renderKicker();
        if (stoppedOutside()) { setStatusPill(); syncWords(); updateDocTitle(); if (T.failed) paintFail(T.status.error); }
      }
      const quiet = isQuietRun(row) && row.state === 'running';
      if (quiet !== T.quiet) { T.quiet = quiet; R.toggleAttribute('data-quiet', quiet); setStatusPill(); }
      setTitle(row.title);
      if (row.state === 'running' && row.elapsed != null) T.lastElapsed = Math.max(+T.lastElapsed || 0, +row.elapsed);
      if (row.state === 'queued' && (T.state === 'loading' || T.state === 'queued')) { setState('queued'); setStatusPill(); syncWords(); }
      if (row.state !== prevState && prevState) fetchStatus();          // started, finished or failed: look now
    }
    if (T.state === 'queued') { setStatusPill(); syncWords(); }
  }

  // ── more menu ──────────────────────────────────────────────────────────────────────────────
  $('.th-more', R).addEventListener('click', e => {
    const items = [
      { label: 'Copy the log', icon: 'copy', disabled: !T.lines.length, onClick: () => copyText(T.lines.join('\n')) },
      { label: 'Ask Claude Code', icon: 'terminal', hint: 'It reads the log and fixes problems', onClick: () => import('../shell.js').then(m => m.openAskClaude({ context: T.failed ? `the render of “${T.info.title || slug}” failed` : '' })) },
    ];
    if (T.finished && T.lib) items.push('-', { label: 'Open the project', icon: 'arrow-up-right', onClick: () => router.go(`/projects/${enc(slug)}`) });
    items.push('-', { label: 'All renders', icon: 'clock', onClick: () => router.go('/progress') });
    ui.menu(e.currentTarget, items, { align: 'end', width: 260 });
  });

  // ── start ────────────────────────────────────────────────────────────────────────────────────
  T.offs.push(bus.on('queue', onQueue));
  const onVis = () => { if (!document.hidden && T.alive && !T.finished && !T.failed) { clearTimeout(statusT); fetchStatus(); } };
  document.addEventListener('visibilitychange', onVis);
  onQueue(poll.last());
  if (!T.title) {
    getJobs().then(d => { const j = d.jobs.find(x => x.slug === slug); if (j && T.alive) syncShape(j); if (j && !T.title) setTitle(j.title); }).catch(() => {});
  }
  setStatusPill();
  syncWords();
  paintNumber();
  say('Getting started…');
  fetchStatus();
  fetchResult(true);
  later(tick, 0);

  return () => {
    T.alive = false;
    T.ac.abort();
    cancelAnimationFrame(T.raf);
    for (const t of T.timers) clearTimeout(t);
    T.timers.clear();
    clearTimeout(statusT);
    T.offs.forEach(off => off());
    document.removeEventListener('visibilitychange', onVis);
    if (T.cin) T.cin.destroy();
    for (const a of $$('audio', root)) { try { a.pause(); } catch { /* ignore */ } }
  };
}
