// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/progress.js (P4) — In Progress  #/progress  and the job theatre  #/progress/<slug>
//
// The list is drawn from the ONE shared poll (data.js 'queue' events): what renders now (this app's job and
// runs started outside it), what waits in line (Clear queue → POST /api/queue/clear, after a confirm), what the
// cloud farm has queued (GET /api/farm, when it is set up) and what just finished or failed (history).
// Timeline-editor renders show as "Timeline render": told by a "✂ " title or a timeline flag when the server sends one,
// else read off the run's own log (its last line, or /api/status once for the render running here). Runs started
// outside the app that the server gave up on (their log stood still for 3 hours) sit in a collapsed "Stopped outside
// the app" group, not among the failures. The theatre lives in progress/theatre.js.
//
// Classic parity (ui.html tick / queue rows): running rows show "NN % · m:ss", failed rows the error text or
// "failed", a click on a running row follows it; the server's Clear queue (unused by the classic page) is here.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, esc, ls, api, bus, ui, fmt, icon, clamp } from '../core.js';
import { getJobs, getChannels, poll, jobPoster } from '../data.js';
import { mountTheatre, runIsTimeline, noteTimeline, rowStarted } from '../progress/theatre.js';
import { shortLabel } from '../projects/media.js';
import { stageOfLine, titleInfo, isQuietRun, isStoppedOutside, isTimelineLog } from '../progress/stages.js';
import { hasLimit, limitText, limitSub, limitShort } from '../progress/limit.js';
import { hasWait, waitText, waitSub, waitShort } from '../progress/wait.js';

const enc = s => encodeURIComponent(s);

const P = { root: null, cleanup: null };

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// the list
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function mountList(root) {
  const L = { alive: true, q: null, sig: '', lib: new Set(), libLoaded: false, farm: poll.farm(), channels: null, offs: [], timer: 0, farmIv: 0, staleOpen: false,
    stoppedOpen: false, tlAsked: new Map() };
  root.innerHTML = `<div class="page pg">
    <header class="page-head">
      <div class="ph-icon">${icon('clock', 20)}</div>
      <div class="ph-text"><h1>In Progress</h1><p>What is rendering now, what waits, and what just finished.</p></div>
      <div class="ph-actions"><a class="btn" href="#/">${icon('plus', 16)}<span>New video</span></a></div>
    </header>
    <div class="pg-body"></div>
  </div>`;
  const body = $('.pg-body', root);
  body.append(ui.skeleton('row', 3));

  const isStale = isQuietRun;
  const styleLabel = s => shortLabel((L.channels && L.channels.byName[s] && L.channels.byName[s].label) || s || '');
  // the title without its marks, and whether it is a timeline-editor render (see the header). A queued row is only
  // what the server says: a slug's earlier render must not label the next one.
  function infoOf(j) {
    const info = titleInfo(j.title || j.slug);
    const started = rowStarted(j, (L.q && L.q.at) || Date.now());
    if (j.timeline || (j.state !== 'queued' && runIsTimeline(j.slug, started))) info.timeline = true;
    return info;
  }
  // the render running here: is it one from the timeline editor? Its last line may say; else its log, once
  // (asked again after 15 s while the log is too short to tell)
  function classify(running) {
    for (const j of running) {
      if (j.external) continue;                                  // the timeline editor renders only in this app
      const started = rowStarted(j, (L.q && L.q.at) || Date.now());
      if (j.timeline || runIsTimeline(j.slug, started)) continue;
      if (isTimelineLog(j.line)) { noteTimeline(j.slug, started); continue; }
      const was = L.tlAsked.get(j.slug);
      const sameRun = was && (was.started == null || started == null || Math.abs(was.started - started) <= 120);
      if (sameRun && (was.known || Date.now() - was.at < 15000)) continue;
      const ask = { started, at: Date.now(), known: false };
      L.tlAsked.set(j.slug, ask);
      api(`/api/status/${enc(j.slug)}`).then(st => {
        const lines = Array.isArray(st.lines) ? st.lines : [];
        if (isTimelineLog(lines)) { ask.known = true; noteTimeline(j.slug, started); if (L.alive) { L.sig = ''; render(); } }
        else if (lines.length >= 8) ask.known = true;           // long enough to tell: an ordinary render
      }).catch(() => { ask.known = true; });
    }
  }

  function badges(info, j) {
    const b = [];
    if (info.timeline) b.push(`<span class="badge accent">${icon('scissors', 12)}Timeline render</span>`);
    if (info.cloud) b.push(`<span class="badge run">${icon('cloud', 12)}Cloud</span>`);
    if (j.external) b.push(`<span class="badge outline" data-tip="Started by a command-line chain or the cloud driver, not from this page.">${icon('terminal', 12)}Outside the app</span>`);
    if (j.threed) b.push(`<span class="badge">${icon('cube', 12)}3D</span>`);
    return b.join('');
  }

  // token diet: a render waiting for your Claude plan's limit to reset says so instead of looking stuck — and so does
  // one waiting for room, memory or disk, or a step running far longer than usual (`waiting`, 10-21)
  const pctText = (j, p) => (j.stopping ? 'Stopping…' : hasLimit(j.claude_limit) ? limitShort(j.claude_limit)
    : hasWait(j.waiting) ? `${waitShort(j.waiting)} · ${fmt.pct(p)}`
    : p > 0.95 ? 'Finishing' : `Rendering ${fmt.pct(p)}`);
  // the row under the bar: the Claude limit first, else the other wait — {t, s} or null
  const waitRow = j => (hasLimit(j.claude_limit) ? { t: limitText(j.claude_limit), s: limitSub(j.claude_limit) }
    : hasWait(j.waiting) ? { t: waitText(j.waiting), s: waitSub(j.waiting) } : null);

  function runCard(j) {
    const info = infoOf(j);
    const p = clamp(j.progress || 0, 0, 1);
    const stage = stageOfLine(j.line, j.threed);
    const lim = waitRow(j);
    // Stop (10-21): beside the card's link, never inside it
    const ctl = !j.external && j.can_stop ? `<div class="pg-ctl">${j.stopping
      ? '<span class="status warn"><i class="dot"></i>Stopping…</span>'
      : `<button type="button" class="btn sm pg-stop" data-slug="${esc(j.slug)}" aria-label="Stop “${esc(info.title)}”">${icon('stop-fill', 14)}<span>Stop</span></button>`}</div>` : '';
    return `<div class="pg-run-w${ctl ? ' has-ctl' : ''}"><a class="pg-run card" href="#/progress/${enc(j.slug)}" data-slug="${esc(j.slug)}">
      <span class="pg-run-media${j.shorts ? ' is-short' : ''}"><img src="${esc(jobPoster(j.slug))}" alt="" loading="lazy" decoding="async"></span>
      <span class="pg-run-main">
        <span class="pg-run-top"><span class="pg-run-title clamp-2">${esc(info.title)}</span><span class="pg-badges">${badges(info, j)}</span></span>
        <span class="pg-run-meta"><span class="mono pg-el" data-el="${+j.elapsed || 0}">${esc(fmt.dur(j.elapsed || 0))} elapsed</span>${j.helper ? '<span class="sep" aria-hidden="true">·</span><span class="pg-helper" title="Rendering on the second machine (peer.py) — it comes back to this library when it is done">On the helper machine</span>' : ''}${stage ? `<span class="sep" aria-hidden="true">·</span><span class="pg-stage">${esc(stage)}</span>` : ''}<span class="pg-step-w"${j.step ? '' : ' hidden'}><span class="sep" aria-hidden="true">·</span><span class="pg-step">${esc(j.step || '')}</span></span></span>
        <span class="pg-run-bar"><span class="progress"><i style="--p:${p}"></i></span><span class="status ${lim ? 'warn' : 'run'} pg-st"><i class="dot"></i><span class="pg-pct">${esc(pctText(j, p))}</span></span></span>
        <span class="pg-wait" role="status"${lim ? '' : ' hidden'}>${icon('hourglass', 14)}<span><b class="pg-wait-t">${esc(lim ? lim.t : '')}</b> <span class="pg-wait-s">${esc(lim ? lim.s : '')}</span></span></span>
        <span class="pg-line mono truncate">${esc(j.line || '')}</span>
      </span>
      <span class="pg-go" aria-hidden="true">${icon('chevron-right', 18)}</span>
    </a>${ctl}</div>`;
  }

  function queueRow(j, i, front) {
    const info = infoOf(j);
    return `<div class="pg-row-w"><a class="row pg-q" href="#/progress/${enc(j.slug)}" data-slug="${esc(j.slug)}">
      <span class="pg-qn mono" aria-label="Number ${i + 1} in line">${i + 1}</span>
      <img class="thumb${j.shorts ? ' pg-thumb916' : ''}" src="${esc(jobPoster(j.slug))}" alt="" loading="lazy" decoding="async">
      <span class="row-main"><span class="row-title">${esc(info.title)}</span>
        <span class="row-meta">${i === 0 ? (front ? 'Starts when the render in front finishes' : 'Starting…') : `${fmt.plural(i + (front ? 1 : 0), 'video')} ahead`}${badges(info, j) ? `<span class="pg-badges">${badges(info, j)}</span>` : ''}</span></span>
      <span class="row-side"><span class="status queued"><i class="dot"></i>Queued</span></span>
    </a><div class="pg-row-ctl"><button type="button" class="btn icon ghost sm pg-unq" data-slug="${esc(j.slug)}" aria-label="Remove “${esc(info.title)}” from the queue" data-tip="Remove from the queue">${icon('x', 16)}</button></div></div>`;
  }

  // 10-21: a video stopped in the Studio (or when Frontier quit) — Continue picks it up, the bin cancels it
  function stoppedRow(j) {
    const info = infoOf(j);
    const what = j.interrupted ? 'Frontier was closed while it rendered'
      : `Stopped${j.stop_after ? ` after ${fmt.dur(j.stop_after)}` : ''}`;
    return `<div class="pg-row-w pg-row-w2"><a class="row pg-s" href="#/progress/${enc(j.slug)}" data-slug="${esc(j.slug)}">
      <img class="thumb${j.shorts ? ' pg-thumb916' : ''}" src="${esc(jobPoster(j.slug))}" alt="" loading="lazy" decoding="async">
      <span class="row-main"><span class="row-title">${esc(info.title)}</span>
        <span class="row-meta"><span>${esc(what)}${(j.progress || 0) > 0 ? ` · ${esc(fmt.pct(j.progress))} done` : ''}</span>${badges(info, j) ? `<span class="pg-badges">${badges(info, j)}</span>` : ''}</span></span>
    </a><div class="pg-row-ctl">${j.can_continue ? `<button type="button" class="btn sm pg-cont" data-slug="${esc(j.slug)}">${icon('play-fill', 14)}<span>Continue</span></button>` : ''}
      <button type="button" class="btn icon ghost sm pg-del" data-slug="${esc(j.slug)}" aria-label="Cancel “${esc(info.title)}”" data-tip="Cancel the video — what it made goes to the Trash">${icon('trash', 16)}</button></div></div>`;
  }

  function histRow(j) {
    const info = infoOf(j);
    const ok = j.state === 'done';
    const href = ok && L.lib.has(j.slug) && !info.timeline ? `#/projects/${enc(j.slug)}` : `#/progress/${enc(j.slug)}`;
    return `<a class="row pg-h" href="${href}" data-slug="${esc(j.slug)}">
      <img class="thumb${j.shorts ? ' pg-thumb916' : ''}" src="${esc(jobPoster(j.slug))}" alt="" loading="lazy" decoding="async">
      <span class="row-main"><span class="row-title">${esc(info.title)}</span>
        <span class="row-meta">${ok ? (info.timeline ? 'The edited timeline is rendered' : 'Finished') : `<span class="err-text pg-err">${esc(j.error || 'failed')}</span>`}${badges(info, j) ? `<span class="pg-badges">${badges(info, j)}</span>` : ''}</span></span>
      <span class="row-side">${ok ? `<span class="status ready">${icon('check', 12)}Ready</span>` : `<span class="status err">${icon('x', 12)}Failed</span>`}</span>
    </a>`;
  }

  function farmRows(f) {
    const jobs = Array.isArray(f.jobs) ? f.jobs : [];
    return jobs.map(j => `<a class="row pg-f" href="#/cloud">
      <span class="thumb pg-fthumb">${icon('cloud', 18)}</span>
      <span class="row-main"><span class="row-title">${esc(j.title || j.slug)}</span>
        <span class="row-meta">${esc(styleLabel(j.style))}${j.minutes ? `<span aria-hidden="true">·</span><span class="mono">${esc(fmt.mins(j.minutes))}</span>` : ''}${j.words ? `<span aria-hidden="true">·</span><span>${fmt.plural(j.words, 'word')}</span>` : ''}</span></span>
      <span class="row-side"><span class="status queued"><i class="dot"></i>Waiting for a machine</span></span>
    </a>`).join('');
  }

  function render() {
    const q = L.q;
    if (!q) return;
    const active = q.active || [];
    const running = [...active.filter(j => !j.external), ...active.filter(j => j.external && !isStale(j))];
    const stale = active.filter(isStale);
    const queued = q.queued || [];
    const front = active.find(j => !j.external) || null;
    const stopped = (q.history || []).filter(isStoppedOutside);
    const history = (q.history || []).filter(j => !isStoppedOutside(j));
    // 10-21: stopped in the Studio (or when Frontier quit), each once, never one that renders or waits again
    const live = new Set([...active, ...queued].map(j => j.slug));
    const stoppedHere = (q.jobs || []).filter((j, i, all) => j.state === 'stopped' && !live.has(j.slug)
      && all.findIndex(x => x.slug === j.slug) === i);
    const f = L.farm && L.farm.ready ? L.farm : null;
    const farmOn = !!(f && ((f.jobs || []).length || (f.state && f.state !== 'idle')));
    classify(running);
    const sig = [running.map(j => j.slug + (infoOf(j).timeline ? '✂' : '') + (j.stopping ? '■' : '') + (j.can_stop ? '' : '-')).join(','), queued.map(j => j.slug).join(','), stale.map(j => j.slug).join(','),
      history.map(j => j.slug + j.state + (infoOf(j).timeline ? '✂' : '')).join(','), stopped.map(j => j.slug).join(','),
      stoppedHere.map(j => j.slug + (j.can_continue ? '+' : '') + (j.interrupted ? '!' : '')).join(','),
      farmOn ? `${(f.jobs || []).map(j => j.slug).join(',')}:${f.state}` : '', L.libLoaded ? 'L' : ''].join('#');
    if (sig === L.sig) { patch(running); return; }
    L.sig = sig;

    if (!running.length && !queued.length && !history.length && !stale.length && !stopped.length && !stoppedHere.length && !farmOn) {
      body.replaceChildren(ui.empty({ icon: 'clock', title: 'Nothing is rendering',
        text: 'Start a video on Home. It shows up here with every stage as it happens — and you can close this tab, it keeps going.',
        action: { label: 'Make a video', href: '#/', icon: 'plus', primary: true } }));
      return;
    }
    const parts = [];
    parts.push(`<section class="pg-sec" aria-labelledby="pg-now"><div class="section-head"><h2 id="pg-now">Rendering now</h2>${running.length ? `<span class="pg-n mono">${running.length}</span>` : ''}</div>
      ${running.length ? `<div class="pg-runs">${running.map(runCard).join('')}</div>`
        : `<div class="pg-idle subtle">${icon('check-circle', 16)}<span>Nothing renders right now${queued.length ? ' — the next one starts in a moment' : ''}.</span></div>`}</section>`);
    if (queued.length) {
      parts.push(`<section class="pg-sec" aria-labelledby="pg-q"><div class="section-head"><h2 id="pg-q">Waiting in line</h2><span class="pg-n mono">${queued.length}</span><span class="spacer"></span>
        <button type="button" class="btn sm pg-clear">${icon('trash', 16)}<span>Clear queue</span></button></div>
        <div class="row-list">${queued.map((j, i) => queueRow(j, i, front)).join('')}</div></section>`);
    }
    if (stoppedHere.length) {
      parts.push(`<section class="pg-sec" aria-labelledby="pg-s"><div class="section-head"><h2 id="pg-s">Stopped</h2><span class="pg-n mono">${stoppedHere.length}</span>
        <span class="subtle pg-s-why">Everything each one made is kept — Continue picks it up from there.</span></div>
        <div class="row-list">${stoppedHere.map(stoppedRow).join('')}</div></section>`);
    }
    if (farmOn) {
      parts.push(`<section class="pg-sec" aria-labelledby="pg-f"><div class="section-head"><h2 id="pg-f">In the cloud</h2>
        <span class="subtle pg-fstate">Farm: ${esc(f.state || 'idle')}${f.queued ? ` · ${fmt.plural(f.queued, 'video')} waiting` : ''}</span><span class="spacer"></span>
        <a href="#/cloud">Cloud Render ${icon('chevron-right', 14)}</a></div>
        ${(f.jobs || []).length ? `<div class="row-list">${farmRows(f)}</div>` : '<div class="pg-idle subtle">No video waits for a cloud machine.</div>'}</section>`);
    }
    if (stale.length) {
      parts.push(`<section class="pg-sec"><details class="pg-stale card"${L.staleOpen ? ' open' : ''}>
        <summary>${icon('terminal', 16)}<span>${fmt.plural(stale.length, 'run')} started outside the app ${stale.length === 1 ? 'hasn’t' : 'haven’t'} reported progress</span>${icon('chevron-down', 16)}</summary>
        <p class="subtle pg-stale-why">Command-line chains and the cloud driver register here when they start. These have been quiet for a while — they may have finished elsewhere or stopped.</p>
        <div class="row-list">${stale.map(j => {
          const info = titleInfo(j.title || j.slug);
          return `<a class="row" href="#/progress/${enc(j.slug)}"><span class="thumb pg-fthumb">${icon('terminal', 16)}</span>
            <span class="row-main"><span class="row-title">${esc(info.title)}</span><span class="row-meta">Started ${esc(fmt.ago(Date.now() / 1000 - (j.elapsed || 0)))} · ${(j.progress || 0) > 0 ? `${fmt.pct(j.progress)} reported` : 'no progress reported'}${info.cloud ? ' · cloud' : ''}</span></span>
            <span class="row-side"><span class="status warn"><i class="dot"></i>Quiet</span></span></a>`;
        }).join('')}</div></details></section>`);
    }
    if (history.length) {
      parts.push(`<section class="pg-sec" aria-labelledby="pg-h"><div class="section-head"><h2 id="pg-h">Recently finished</h2><span class="spacer"></span>
        <a href="#/projects">All Projects ${icon('chevron-right', 14)}</a></div>
        <div class="row-list">${history.map(histRow).join('')}</div></section>`);
    }
    if (stopped.length) {
      parts.push(`<section class="pg-sec"><details class="pg-stale pg-stopped card"${L.stoppedOpen ? ' open' : ''}>
        <summary>${icon('terminal', 16)}<span>Stopped outside the app <span class="pg-n mono">${stopped.length}</span></span>${icon('chevron-down', 16)}</summary>
        <p class="subtle pg-stale-why">Command-line chains and the cloud driver register here when they start. Frontier stopped counting these as rendering — they may have finished elsewhere (check All Projects) or died.</p>
        <div class="row-list">${stopped.map(j => {
          const info = infoOf(j);
          return `<a class="row" href="#/progress/${enc(j.slug)}"><span class="thumb pg-fthumb">${icon('terminal', 16)}</span>
            <span class="row-main"><span class="row-title">${esc(info.title)}</span><span class="row-meta">${esc(String(j.error || '').replace(/^./, c => c.toUpperCase()))}${(j.progress || 0) > 0 ? ` · ${fmt.pct(j.progress)} reported` : ''}${info.cloud ? ' · cloud' : ''}</span></span>
            <span class="row-side"><span class="status queued">Stopped</span></span></a>`;
        }).join('')}</div></details></section>`);
    }
    body.innerHTML = parts.join('');
    for (const img of $$('img', body)) img.addEventListener('error', () => img.classList.add('broken'), { once: true });
    const det = $('.pg-stale:not(.pg-stopped)', body);
    if (det) det.addEventListener('toggle', () => { L.staleOpen = det.open; });
    const det2 = $('.pg-stopped', body);
    if (det2) det2.addEventListener('toggle', () => { L.stoppedOpen = det2.open; });
    patch(running);
  }

  // in-place updates: progress, %, stage, last line, elapsed base (no rebuild → no jank)
  function patch(running) {
    for (const j of running) {
      const card = body.querySelector(`.pg-run[data-slug="${CSS.escape(j.slug)}"]`);
      if (!card) continue;
      const p = clamp(j.progress || 0, 0, 1);
      const bar = $('.progress > i', card); if (bar) bar.style.setProperty('--p', String(p));
      const pct = $('.pg-pct', card); if (pct) pct.textContent = pctText(j, p);
      const lim = waitRow(j);
      const pill = $('.pg-st', card); if (pill) { pill.classList.toggle('warn', !!lim); pill.classList.toggle('run', !lim); }
      const wait = $('.pg-wait', card);
      if (wait) {
        wait.hidden = !lim;
        const wt = $('.pg-wait-t', wait), ws = $('.pg-wait-s', wait);
        const t = lim ? lim.t : '', s = lim ? lim.s : '';
        if (wt && wt.textContent !== t) wt.textContent = t;
        if (ws && ws.textContent !== s) ws.textContent = s;
      }
      const el = $('.pg-el', card); if (el) { el.dataset.el = String(+j.elapsed || 0); el.dataset.at = String(L.q.at || Date.now()); }
      const line = $('.pg-line', card); if (line && line.textContent !== (j.line || '')) line.textContent = j.line || '';
      const stage = stageOfLine(j.line, j.threed);
      const st = $('.pg-stage', card);
      if (st && stage && st.textContent !== stage) st.textContent = stage;
      // what the working step has done so far: "86 of 145 videos watched" (app.py _progress_step)
      const sw = $('.pg-step-w', card), sp = $('.pg-step', card);
      if (sw && sp) { sw.hidden = !j.step; if (sp.textContent !== (j.step || '')) sp.textContent = j.step || ''; }
    }
  }

  function tickElapsed() {
    if (!L.alive) return;
    if (!document.hidden) {
      for (const el of $$('.pg-el', body)) {
        const base = +el.dataset.el || 0, at = +el.dataset.at || (L.q && L.q.at) || Date.now();
        el.textContent = `${fmt.dur(base + Math.max(0, (Date.now() - at) / 1000))} elapsed`;
      }
    }
    L.timer = setTimeout(tickElapsed, 1000);
  }

  // Stop a render, take one out of the queue, Continue or cancel a stopped one (10-21; app.py /api/job/<slug>/…)
  async function rowAction(b) {
    if (b.classList.contains('loading')) return;
    const slug = b.dataset.slug;
    const row = ((L.q && L.q.jobs) || []).find(j => j.slug === slug) || {};
    const title = titleInfo(row.title || slug).title;
    let url = `/api/job/${enc(slug)}/cancel`, body, done = '', ask = null;
    if (b.classList.contains('pg-stop')) {
      url = `/api/job/${enc(slug)}/stop`;
      ask = { title: 'Stop this render?', ok: 'Stop render', cancel: 'Keep rendering',
        text: `“${title}” stops within a few seconds. Everything made so far stays in its folder — Continue picks it up from there.` };
    } else if (b.classList.contains('pg-unq')) {
      body = { discard: false };
      done = 'Removed from the queue';
    } else if (b.classList.contains('pg-cont')) {
      url = `/api/job/${enc(slug)}/continue`;
      done = 'Back in the queue';
    } else {
      body = { discard: true };
      done = 'Video cancelled';
      ask = { title: 'Cancel this video?', ok: 'Cancel video', cancel: 'Keep it', danger: true,
        text: `“${title}” leaves In Progress. What it made so far goes to the Trash — a video you finished before stays in your library.` };
    }
    if (ask && !(await ui.confirm(ask))) return;
    b.classList.add('loading');
    try {
      const r = await api(url, { method: 'POST', body });
      if (done) {
        ui.toast(done, { kind: r && r.trash ? 'warn' : 'ok', description: r && r.trash ? `Its folder stays: ${r.trash}.`
          : b.classList.contains('pg-cont') ? 'What is finished is not made again.' : body && body.discard ? 'What it made is in the Trash.' : '' });
      }
    } catch (err) {
      ui.toast('That didn’t work', { kind: 'err', description: err.message });
    } finally {
      b.classList.remove('loading');
      poll.now();
    }
  }

  body.addEventListener('click', async e => {
    const act = e.target.closest('.pg-stop, .pg-unq, .pg-cont, .pg-del');
    if (act) { e.preventDefault(); rowAction(act); return; }
    const clear = e.target.closest('.pg-clear');
    if (!clear) return;
    const n = (L.q && L.q.queued || []).length;
    const ok = await ui.confirm({
      title: 'Clear the queue?',
      text: `${fmt.plural(n, 'video')} waiting to start ${n === 1 ? 'is' : 'are'} removed. The one rendering now keeps going.`,
      ok: 'Clear queue', danger: true,
    });
    if (!ok) return;
    clear.classList.add('loading');
    try {
      const r = await api('/api/queue/clear', { method: 'POST' });
      ui.toast(`Cleared ${fmt.plural(r.cleared || 0, 'video')} from the queue`, { kind: 'ok' });
    } catch (err) {
      ui.toast('Couldn’t clear the queue', { kind: 'err', description: err.message });
    } finally {
      clear.classList.remove('loading');
      poll.now();
    }
  });

  L.offs.push(bus.on('queue', q => { L.q = q; render(); }));
  L.offs.push(bus.on('farm', f => { L.farm = f; render(); }));
  L.offs.push(bus.on('jobs', d => { L.lib = new Set(d.jobs.map(j => j.slug)); L.libLoaded = true; render(); }));
  getJobs().then(d => { if (!L.alive) return; L.lib = new Set(d.jobs.map(j => j.slug)); L.libLoaded = true; render(); }).catch(() => {});
  getChannels().then(c => { if (!L.alive) return; L.channels = c; L.sig = ''; render(); }).catch(() => {});
  // the farm once, even when the cloud switch is off (GET only): its queued videos belong here
  const farmFetch = () => poll.farmNow().then(f => { if (!L.alive) return; L.farm = f; render(); }).catch(() => {});
  if (!L.farm) farmFetch();
  // with the cloud switch off the shared poll does not read the farm: look every 30 s while this page is open
  L.farmIv = setInterval(() => { if (!document.hidden && L.alive && !ls.raw('fr.farm', '') && L.farm && L.farm.ready) farmFetch(); }, 30000);
  L.q = poll.last();
  if (L.q) render(); else poll.now().catch(() => {});
  tickElapsed();

  return () => {
    L.alive = false;
    clearTimeout(L.timer);
    clearInterval(L.farmIv);
    L.offs.forEach(off => off());
  };
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// routing between the list and the theatre (same page module; update() swaps the view in place)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function mount(root, route) {
  if (P.cleanup) { try { P.cleanup(); } catch (e) { console.error(e); } P.cleanup = null; }
  const slug = route && route.params && route.params[0];
  root.replaceChildren();
  P.cleanup = slug ? mountTheatre(root, slug) : mountList(root);
}

// a stopped render continued from its own page (theatre.js, 10-21): the page opens again, on the new run
bus.on('theatre-again', slug => {
  if (P.root && location.hash === `#/progress/${enc(slug)}`) mount(P.root, { params: [slug] });
});

export default {
  id: 'progress',
  title: 'In Progress',
  icon: 'clock',
  render(root, route) {
    P.root = root;
    mount(root, route);
    return () => {
      if (P.cleanup) { try { P.cleanup(); } catch (e) { console.error(e); } }
      P.cleanup = null;
      P.root = null;
    };
  },
  update(route) {
    if (!P.root) return;
    mount(P.root, route);
    const main = document.getElementById('main');
    if (main) main.scrollTop = 0;
    if (!(route.params && route.params[0])) document.title = 'In Progress — Frontier';
  },
};
