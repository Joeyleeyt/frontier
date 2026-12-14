// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/recent.js (P1)
// Recent Generations (velvet rows) on Home: running and queued jobs first (the shared poller's 'queue'
// payload — elapsed ticks every second, the % tweens toward the server's progress and never goes back),
// then failed ones from the queue history, then the newest finished videos from the library.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, ui, bus, fmt, ls, reducedMotion } from '../core.js';
import { getJobs, jobsCached, poll, jobPoster, posterUrl, channelsCached } from '../data.js';
import { stageOf, splitLabel, cachedStill } from './util.js';
import { styleSample } from './rail.js';
import * as P from './pickers.js';
import { hasLimit, limitText, limitSub, limitShort } from '../progress/limit.js';

const MAX_RUNNING = 4, MAX_DONE = 5;
const stageMem = new Map();             // slug → last known stage label (a log line does not always name one)
const tween = new Map();                // slug → {shown, target}

const cleanTitle = t => String(t || '').replace(/^✂\s*/, '').replace(/\s*\[cloud\]\s*$/i, '');
const isTimeline = t => /^✂/.test(String(t || ''));
const isCloud = t => /\[cloud\]\s*$/i.test(String(t || ''));

function styleLabel(name) {
  const ch = channelsCached();
  const c = ch && ch.byName && ch.byName[name];
  return c ? splitLabel(c.label || c.name)[0] : (name ? String(name).toUpperCase() : '');
}

/** the style a queue row uses: the row's own, else the one Studio remembered when it sent the job (fs.sent) */
function styleOfRow(j) {
  if (j.style) return j.style;
  const sent = ls.get('fs.sent', null);
  return (sent && sent[j.slug] && sent[j.slug].style) || '';
}
/**
 * the picture of a row ('' = the placeholder). A finished video and the app's own jobs ask for their poster (their
 * folder is here; the server falls back to the style card). A run started outside the app (a CLI chain, the render
 * farm) may have no folder here, so it never asks: its style's card when the style is known and has one, else a
 * still already taken from the style's sample, else the placeholder.
 */
function thumbSrc(d) {
  const j = d.j;
  if (d.kind === 'done') return j.poster || jobPoster(j.slug);
  if (!j.external) return jobPoster(j.slug);
  const ch = channelsCached();
  const c = ch && ch.byName && ch.byName[styleOfRow(j)];
  if (!c) return '';
  return c.reference ? posterUrl(c.name) : (c.sample ? cachedStill(styleSample(c)) : '');
}
const thumbPh = kind => `<span class="thumb hm-thumb-ph">${icon(kind === 'failed' ? 'alert' : 'film', 16)}</span>`;

export function mountRecent(root) {
  root.innerHTML = `<div class="section-head hm-sec-head"><h2>Recent Generations</h2><span class="spacer"></span>
      <a href="#/projects" class="hm-viewall">View all ${icon('arrow-up-right', 14)}</a></div>
    <div class="hm-rows-wrap"><div class="row-list hm-rows" role="list" aria-label="Recent videos"></div></div>`;
  const list = $('.hm-rows', root);
  let queue = poll.last(), lib = jobsCached(), libErr = null, first = true;
  const seen = new Set();
  list.append(ui.skeleton('row', 3));

  function descriptors() {
    const out = [];
    const active = (queue && queue.active) || [];
    const running = [...active.filter(j => !j.external), ...active.filter(j => j.external)];
    for (const j of running.slice(0, MAX_RUNNING)) out.push({ kind: 'run', j });
    const more = running.length - MAX_RUNNING;
    const queued = (queue && queue.queued) || [];
    queued.slice(0, 3).forEach((j, i) => out.push({ kind: 'queued', j, pos: i + 1 }));
    const activeSlugs = new Set([...active, ...queued].map(j => j.slug));
    const libJobs = ((lib && lib.jobs) || []).filter(j => !activeSlugs.has(j.slug));
    const libSlugs = new Set(libJobs.map(j => j.slug));
    // runs started outside the app that stopped are not this page's failures — In Progress lists them under their own group
    const failed = ((queue && queue.history) || []).filter(j => j.state === 'error' && !j.external && !libSlugs.has(j.slug) && !activeSlugs.has(j.slug));
    const doneRows = [...failed.slice(0, 2).map(j => ({ kind: 'failed', j })), ...libJobs.map(j => ({ kind: 'done', j }))].slice(0, MAX_DONE);
    out.push(...doneRows);
    return { rows: out, more: Math.max(0, more), queuedMore: Math.max(0, queued.length - 3) };
  }

  function rowHtml(d) {
    const j = d.j, slug = j.slug, title = cleanTitle(j.title || slug);
    const src = thumbSrc(d);
    const thumb = `<span class="hm-thumb">${src ? `<img class="thumb" src="${esc(src)}" alt="" loading="lazy" decoding="async">` : thumbPh(d.kind)}</span>`;
    if (d.kind === 'run') {
      const st = stageOf(j.line, j.threed);
      if (st) stageMem.set(slug, st.label);
      const stage = isTimeline(j.title) ? 'Timeline render' : (stageMem.get(slug) || (j.external ? (isCloud(j.title) ? 'on the render farm' : 'started outside this page') : 'Starting'));
      return `<a class="row hm-row" role="listitem" href="#/progress/${encodeURIComponent(slug)}" data-key="r:${esc(slug)}" data-slug="${esc(slug)}" data-kind="run">
        ${thumb}<span class="row-main"><span class="row-title">${esc(title)}</span>
        <span class="row-meta">${isCloud(j.title) ? icon('cloud', 13) : ''}<span class="mono hm-el">${fmt.dur(j.elapsed || 0)}</span> elapsed<span class="hm-dot">·</span><span class="hm-stage">${esc(stage)}</span></span></span>
        <span class="row-side">${hasLimit(j.claude_limit)   // token diet: waiting for your Claude plan's limit to reset
          ? `<span class="status warn" data-tip="${esc(`${limitText(j.claude_limit)}. ${limitSub(j.claude_limit)}`)}"><i class="dot"></i>${esc(limitShort(j.claude_limit))}</span>`
          : `<span class="status run"><i class="dot"></i>Rendering <b class="mono hm-pct">${Math.round(shownOf(slug, j.progress) * 100)}%</b></span>`}</span></a>`;
    }
    if (d.kind === 'queued') {
      return `<a class="row hm-row" role="listitem" href="#/progress/${encodeURIComponent(slug)}" data-key="q:${esc(slug)}" data-kind="queued">
        ${thumb}<span class="row-main"><span class="row-title">${esc(title)}</span>
        <span class="row-meta">${d.pos === 1 ? 'Next in line' : `#${d.pos} in line`} — it starts when the one before it is done</span></span>
        <span class="row-side"><span class="status queued"><i class="dot"></i>Queued</span></span></a>`;
    }
    if (d.kind === 'failed') {
      return `<a class="row hm-row" role="listitem" href="#/progress/${encodeURIComponent(slug)}" data-key="f:${esc(slug)}" data-kind="failed">
        ${thumb}<span class="row-main"><span class="row-title">${esc(title)}</span>
        <span class="row-meta hm-err">${esc(j.error ? String(j.error).slice(0, 140) : 'It stopped — open it to see why')}</span></span>
        <span class="row-side"><span class="status err"><i class="dot"></i>Failed</span></span></a>`;
    }
    const meta = [fmt.ago(j.mtime), j.style_label || styleLabel(j.style), j.seconds ? fmt.dur(j.seconds) : ''].filter(x => x && x !== '—');
    return `<a class="row hm-row" role="listitem" href="#/projects/${encodeURIComponent(slug)}" data-key="d:${esc(slug)}" data-slug="${esc(slug)}" data-kind="done">
      ${thumb}<span class="row-main"><span class="row-title">${esc(title)}</span>
      <span class="row-meta">${meta.map((m, i) => `${i ? '<span class="hm-dot">·</span>' : ''}<span${/^\d+:\d\d/.test(m) ? ' class="mono"' : ''}>${esc(m)}</span>`).join('')}</span></span>
      <span class="row-side"><span class="status ready">Ready</span></span></a>`;
  }

  function wireThumb(row) {
    const img = row.querySelector('.hm-thumb img');
    if (!img || img.dataset.wired) return;
    img.dataset.wired = '1';
    img.addEventListener('error', () => {
      const box = img.closest('.hm-thumb');
      if (box) box.dataset.failed = '1';              // shown as the placeholder from now on: no second request
      img.replaceWith(h(thumbPh(row.dataset.kind)));
    }, { once: true });
  }

  function render() {
    if (!lib && !libErr) return;                         // still loading: the skeleton stays
    const { rows, more, queuedMore } = descriptors();
    const live = new Set(((queue && queue.active) || []).map(j => j.slug));
    for (const s of [...tween.keys()]) if (!live.has(s)) tween.delete(s);
    for (const s of [...stageMem.keys()]) if (!live.has(s)) stageMem.delete(s);
    const want = new Map();
    for (const d of rows) want.set(`${d.kind === 'run' ? 'r' : d.kind === 'queued' ? 'q' : d.kind === 'failed' ? 'f' : 'd'}:${d.j.slug}`, d);
    const sk = list.querySelector('[aria-busy]');
    if (sk) sk.remove();
    for (const el of $$('.hm-row', list)) if (!want.has(el.dataset.key)) el.remove();
    for (const el of $$('.hm-more, .hm-empty, .hm-liberr', list)) el.remove();
    let prev = null;
    for (const [key, d] of want) {
      let el = list.querySelector(`.hm-row[data-key="${CSS.escape(key)}"]`);
      const fresh = h(rowHtml(d));
      if (el) {
        // keep the node (its poster stays loaded); refresh what changes
        for (const part of ['.row-meta', '.row-side']) {
          const a = el.querySelector(part), b = fresh.querySelector(part);
          if (a && b && a.innerHTML !== b.innerHTML) a.replaceWith(b);
        }
        const t = el.querySelector('.row-title'), tf = fresh.querySelector('.row-title');
        if (t && tf && t.textContent !== tf.textContent) t.textContent = tf.textContent;
        // a placeholder becomes the style's card once the style is known (the catalogue came later); never after a failed load
        const th = el.querySelector('.hm-thumb'), thf = fresh.querySelector('.hm-thumb');
        if (th && thf && !th.dataset.failed && !th.querySelector('img') && thf.querySelector('img')) { th.replaceWith(thf); wireThumb(el); }
      } else {
        el = fresh;
        if (!first && !seen.has(key) && !reducedMotion()) el.classList.add('enter');
        wireThumb(el);
      }
      seen.add(key);
      if (prev ? prev.nextElementSibling !== el : list.firstElementChild !== el) {
        if (prev) prev.after(el); else list.prepend(el);
      }
      prev = el;
    }
    if (more > 0 || queuedMore > 0) {
      const txt = [more > 0 ? `${more} more running` : '', queuedMore > 0 ? `${queuedMore} more queued` : ''].filter(Boolean).join(' · ');
      const m = h(`<a class="hm-more" href="#/progress">${icon('clock', 14)}<span>${esc(txt)}</span>${icon('chevron-right', 14)}</a>`);
      const lastRun = [...list.querySelectorAll('.hm-row[data-kind="run"], .hm-row[data-kind="queued"]')].pop();
      if (lastRun) lastRun.after(m); else list.prepend(m);
    }
    if (libErr && !(lib && lib.jobs && lib.jobs.length)) {
      const e = h(`<div class="hm-liberr callout warn">${icon('alert', 18)}<div class="callout-body"><span>Your finished videos didn’t load — ${esc(libErr)}</span></div><button type="button" class="btn sm">Retry</button></div>`);
      e.querySelector('button').addEventListener('click', () => { libErr = null; getJobs(true).then(d => { lib = d; render(); }).catch(err => { libErr = err.message || String(err); render(); }); });
      list.append(e);
    } else if (!want.size) {
      list.append(h(`<div class="hm-empty">${icon('film', 18)}<span>Nothing yet — your first video lands here.</span></div>`));
    }
    first = false;
    kick();
  }

  // ── the % tween and the ticking elapsed time ──
  function shownOf(slug, p) {
    const t = tween.get(slug) || { shown: +p || 0, target: +p || 0 };
    t.target = Math.max(t.target, Math.min(1, +p || 0));
    tween.set(slug, t);
    return t.shown;
  }
  let raf = 0, tick = 0;
  function frame() {
    raf = 0;
    let moving = false;
    for (const el of $$('.hm-row[data-kind="run"]', list)) {
      const t = tween.get(el.dataset.slug);
      if (!t) continue;
      if (t.shown < t.target) {
        t.shown = reducedMotion() ? t.target : Math.min(t.target, t.shown + Math.max(0.0015, (t.target - t.shown) * 0.08));
        moving = moving || t.shown < t.target;
      }
      const pct = el.querySelector('.hm-pct');
      if (pct) pct.textContent = `${Math.round(t.shown * 100)}%`;
    }
    if (moving) raf = requestAnimationFrame(frame);
  }
  function kick() { if (!raf) raf = requestAnimationFrame(frame); }
  tick = setInterval(() => {
    if (document.hidden || !queue) return;
    const since = (Date.now() - (queue.at || Date.now())) / 1000;
    for (const el of $$('.hm-row[data-kind="run"]', list)) {
      const j = (queue.active || []).find(x => x.slug === el.dataset.slug);
      const out = el.querySelector('.hm-el');
      if (j && out) out.textContent = fmt.dur((j.elapsed || 0) + since);
    }
  }, 1000);

  // ── clicks: a finished video opens in the project view ──
  list.addEventListener('click', e => {
    const a = e.target.closest('.hm-row[data-kind="done"]');
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    P.openProject(a.dataset.slug);
  });

  const offs = [
    bus.on('queue', q => { queue = q; render(); }),
    bus.on('jobs', d => { lib = d; libErr = null; render(); }),
    bus.on('channels', () => render()),
  ];
  getJobs().then(d => { lib = d; render(); }).catch(e => { libErr = e.message || String(e); render(); });
  if (!queue) poll.now().then(q => { if (q) { queue = q; render(); } }).catch(() => {});
  render();

  return () => {
    offs.forEach(f => f());
    clearInterval(tick);
    if (raf) cancelAnimationFrame(raf);
  };
}
