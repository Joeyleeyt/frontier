// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/projects.js (P4) — All Projects  #/projects  and  #/projects/<slug>
//
// Every finished video on this computer (GET /api/studio/library via data.getJobs), plus what the cloud render
// farm finished (GET /api/farm/library when the farm is set up). A project opens in a large right sheet —
// openProject(slug) — with the cinema player, render receipt, thumbnails, every download, the editor link,
// Show in Finder, Make another like this, Send to the upload desk (pages/desk.js) and the share card.
//
// Classic parity (ui.html loadLibrary / libPoll / libFetch / libForget): the player, "Edit timeline" only when
// editable, the reveal button worded for the platform, the description link, the farm rows with Download,
// Save to this computer and Delete (confirm), the farm's own error text.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, bus, router, ui, fmt, icon, platform, hoverPreview, lightbox, copyText, debounce, clamp } from '../core.js';
import { getJobs, getChannels, channelsCached, poll, jobPoster, posterUrl } from '../data.js';
import { enc, videoUrl, videoDownloadUrl, cinema, videoDuration, textModal, imageModal, fetchText, download, fileSafe, revealJob, makeAnother, shortLabel, isAutoLook } from '../projects/media.js';
import { isQuietRun, titleInfo } from '../progress/stages.js';

const VIEW_KEY = 'fs.projView', SORT_KEY = 'fs.projSort';
const SORTS = [
  { id: 'new', label: 'Newest first', fn: (a, b) => b.mtime - a.mtime },
  { id: 'old', label: 'Oldest first', fn: (a, b) => a.mtime - b.mtime },
  { id: 'long', label: 'Longest first', fn: (a, b) => (b.seconds || b.minutes * 60 || 0) - (a.seconds || a.minutes * 60 || 0) },
  { id: 'big', label: 'Largest file first', fn: (a, b) => (b.size || 0) - (a.size || 0) },
  { id: 'az', label: 'Title A–Z', fn: (a, b) => String(a.title).localeCompare(String(b.title), undefined, { sensitivity: 'base' }) },
];
const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
// the channel's own label wins (the library's style_label can come back as the raw name while the server reloads styles)
const _labels = {};
// a Short-form video (9:16, kind "shorts" in its run_spec.json): its own card, its own chip
const isShort = j => !!j && (j.kind === 'shorts' || j.aspect === '9:16' || j.style === 'shorts');
const styleName = j => (isShort(j) ? 'Short-form' : shortLabel(_labels[j.style] || j.style_label || j.style) || 'No style');
/** where "Make another like this" goes for a short: its batch, or the Short-form page */
const shortsHome = j => `/shorts${j && j.batch ? '/' + enc(String(j.batch)) : ''}`;
// every ✨ AI Style video has a look of its own ("auto-<look>-<hash>"): the style filter shows them as one chip
const AUTO_KEY = 'auto-*';
const styleKey = j => (isShort(j) ? 'shorts' : isAutoLook(j.style) ? AUTO_KEY : (j.style || ''));
const mins = j => (+j.seconds > 0 ? fmt.dur(j.seconds) : '');
const fullDate = ts => {
  try { return new Date(ts * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' }); }
  catch { return ''; }
};
// token diet: what Claude used for a video (the library row's `claude`, from its claude_report.json). "≈ $" is the API
// list-price equivalent — on a Claude plan nothing is paid per token; no share of a plan's limit is ever shown
const tok = n => { const v = +n || 0; return v >= 1e6 ? `${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)}M` : v >= 1e3 ? `${Math.round(v / 1e3)}k` : String(Math.round(v)); };
const CLAUDE_TIP = 'What the same Claude work would cost on the paid API. On a Claude plan you don’t pay per token — it shows how heavily this video weighed on your plan.';
const claudeTip = c => `${tok(c.tokens)} tokens in ${fmt.plural(c.calls, 'Claude call')}${c.api ? ` (${c.api} through the paid API)` : ''}${c.saver ? ' · token saver on' : ''}${c.left_out ? ` · ${fmt.plural(c.left_out, 'step')} left out to save Claude` : ''}.\n${CLAUDE_TIP}`;
// R2 archive: a video safely in the bucket stays on the server (playable, editable) until server_until, then it is
// listed under "Saved in R2 only". r2 null = no archive on this machine; false = not uploaded yet
const r2Meta = j => {
  if (j.r2 == null) return '';
  if (j.r2 === false) return `<span class="warn-text" data-tip="Not in the R2 archive yet — the server keeps it until it is">${icon('cloud', 12)} Not in R2 yet</span>`;
  if (!j.server_until) return `<span class="ok-text" data-tip="A copy is saved in the R2 archive">${icon('cloud', 12)} In R2</span>`;
  const left = j.server_until - Date.now() / 1000;
  const d = Math.max(1, Math.ceil(left / 86400));
  const txt = left <= 0 ? 'Moving to R2 only' : `${j.editable ? 'Editable' : 'On server'} · ${d} day${d === 1 ? '' : 's'} left`;
  return `<span class="pj-r2" data-tip="${esc(`Saved in R2. The server keeps its own copy${j.editable ? ' (playable and editable here)' : ''} until ${fullDate(j.server_until)} — then it moves to “Saved in R2 only” below, still downloadable. Editing it again resets the 3 days.`)}">${icon('cloud', 12)} ${esc(txt)}</span>`;
};
const claudeMeta = j => (j.claude && +j.claude.calls > 0 ? `<span class="mono pj-claude" data-tip="${esc(claudeTip(j.claude))}">Claude ${esc(fmt.usd(+j.claude.usd || 0, { approx: true }))}</span>` : '');

// page state (module level: openProject works from any page)
const S = {
  root: null, jobs: null, error: null,
  q: '', style: 'all',
  view: ls.raw(VIEW_KEY, 'grid') === 'list' ? 'list' : 'grid',
  sort: SORTS.some(s => s.id === ls.raw(SORT_KEY, 'new')) ? ls.raw(SORT_KEY, 'new') : 'new',
  farm: { ready: false, loaded: false, loading: false, videos: [], bucket: '', total: 0, error: '' },
  offs: [], hps: [], timers: [],
  sheet: null, sheetSlug: null, sheetFromRoute: false,
  durationRetry: 0, renderedSig: '', opening: null,
};

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// page
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function pageHtml() {
  return `<div class="page pj">
    <header class="page-head">
      <div class="ph-icon">${icon('folder', 20)}</div>
      <div class="ph-text"><h1>All Projects</h1><p>Every video made on this computer — watch it, take its parts, edit it, share it.</p></div>
      <div class="ph-actions">
        <div class="seg pj-view" role="group" aria-label="Layout">
          <button type="button" data-view="grid" aria-pressed="${S.view === 'grid'}" data-tip="Grid">${icon('grid', 16)}<span class="sr-only">Grid</span></button>
          <button type="button" data-view="list" aria-pressed="${S.view === 'list'}" data-tip="List">${icon('list', 16)}<span class="sr-only">List</span></button>
        </div>
      </div>
    </header>
    <section class="pj-live" hidden aria-label="Rendering now">
      <div class="section-head pj-live-head"><h2>Rendering now</h2><span class="spacer"></span><a href="#/progress">In Progress ${icon('chevron-right', 14)}</a></div>
      <div class="pj-live-list scroll-x"></div>
    </section>
    <div class="pj-toolbar">
      <label class="search pj-search">${icon('search', 16)}
        <input type="search" placeholder="Search your videos" aria-label="Search your videos" autocomplete="off" spellcheck="false">
      </label>
      <button type="button" class="pill text pj-sort" aria-haspopup="menu" aria-expanded="false">${icon('sort', 16)}<span class="label"></span>${icon('chevron-down', 14).replace('class="i ', 'class="chev i ')}</button>
    </div>
    <div class="chips scroll pj-chips" role="group" aria-label="Filter by style"></div>
    <div class="pj-count subtle" aria-live="polite"></div>
    <div class="pj-body"></div>
    <section class="pj-r2only" hidden aria-label="Saved in R2 only">
      <div class="section-head"><h2>Saved in R2 only</h2><span class="pj-r2-sub subtle"></span><span class="spacer"></span>
        <button type="button" class="btn ghost sm pj-r2-refresh" data-tip="Check the archive again">${icon('refresh', 16)}<span class="sr-only">Refresh</span></button></div>
      <div class="pj-r2-body"></div>
    </section>
    <section class="pj-cloud" hidden aria-label="In the cloud">
      <div class="section-head"><h2>In the cloud</h2><span class="pj-cloud-sub subtle"></span><span class="spacer"></span>
        <button type="button" class="btn ghost sm pj-cloud-refresh" data-tip="Check the bucket again">${icon('refresh', 16)}<span class="sr-only">Refresh</span></button></div>
      <div class="pj-cloud-body"></div>
    </section>
  </div>`;
}

function filtered() {
  const jobs = S.jobs || [];
  const q = norm(S.q.trim());
  const sort = (SORTS.find(s => s.id === S.sort) || SORTS[0]).fn;
  return jobs
    .filter(j => S.style === 'all' || styleKey(j) === S.style)
    .filter(j => !q || norm(`${j.title} ${styleName(j)} ${j.style} ${j.auto_look || ''}`).includes(q))
    .sort(sort);
}

function renderChips() {
  const box = $('.pj-chips', S.root);
  if (!box) return;
  const jobs = S.jobs || [];
  const by = new Map();
  for (const j of jobs) {
    const k = styleKey(j);
    const e = by.get(k) || { k, label: k === AUTO_KEY ? '✨ AI Style' : styleName(j), n: 0 };
    e.n++;
    by.set(k, e);
  }
  if (S.style !== 'all' && !by.has(S.style)) S.style = 'all';
  const list = [...by.values()].sort((a, b) => b.n - a.n || a.label.localeCompare(b.label));
  box.hidden = jobs.length === 0 || list.length < 2;
  box.innerHTML = [`<button type="button" class="chip" data-style="all" aria-pressed="${S.style === 'all'}">All <span class="count">${jobs.length}</span></button>`,
    ...list.map(s => `<button type="button" class="chip" data-style="${esc(s.k)}" aria-pressed="${S.style === s.k}">${esc(s.label)} <span class="count">${s.n}</span></button>`)].join('');
}

function cardHtml(j) {
  const len = mins(j);
  const short = isShort(j);
  const meta = [esc(styleName(j)), `<span data-tip="${esc(fullDate(j.mtime))}">${esc(fmt.ago(j.mtime))}</span>`, `<span class="mono">${esc(fmt.bytes(j.size))}</span>`];
  if (short) meta.shift();                                  // the card's badge already says Short
  if (claudeMeta(j)) meta.push(claudeMeta(j));              // token diet: what Claude used for it
  if (r2Meta(j)) meta.push(r2Meta(j));                      // R2 archive: days left on the server
  return `<div class="media-card pj-card${short ? ' pj-short' : ''}" data-slug="${esc(j.slug)}">
    <div class="media16x9${short ? ' pj-916' : ''}">
      ${short ? `<div class="media-tl"><span class="badge">${icon('zap', 12)}Short</span></div>` : ''}
      <img src="${esc(j.poster || jobPoster(j.slug))}" alt="" loading="lazy" decoding="async">
      ${len ? `<span class="media-badge">${esc(len)}</span>` : ''}
      ${j.editable && !short ? `<div class="media-tl"><span class="badge" data-tip="Opens in the timeline editor">${icon('scissors', 12)}Editable</span></div>` : ''}
    </div>
    <div class="mc-body">
      <a class="pj-hit mc-title clamp-2" href="#/projects/${enc(j.slug)}">${esc(j.title || j.slug)}</a>
      <div class="mc-meta">${meta.join('<span class="sep" aria-hidden="true"></span>')}</div>
    </div>
    <button type="button" class="btn icon sm pj-more" aria-label="More for ${esc(j.title || j.slug)}" aria-haspopup="menu" aria-expanded="false">${icon('more', 18)}</button>
  </div>`;
}

function rowHtml(j) {
  const len = mins(j);
  const short = isShort(j);
  return `<div class="pj-row${short ? ' pj-short' : ''}" role="row" data-slug="${esc(j.slug)}">
    <img class="thumb${short ? ' pj-thumb916' : ''}" src="${esc(j.poster || jobPoster(j.slug))}" alt="" loading="lazy" decoding="async" role="presentation">
    <div class="pj-r-main" role="cell">
      <a class="pj-hit row-title" href="#/projects/${enc(j.slug)}">${esc(j.title || j.slug)}</a>
      <div class="row-meta">${short ? `<span class="badge">${icon('zap', 12)}Short</span>` : esc(styleName(j))}${j.editable && !short ? `<span class="sep" aria-hidden="true">·</span><span>${icon('scissors', 12)} Editable</span>` : ''}</div>
    </div>
    <div class="pj-r-len mono" role="cell">${len ? esc(len) : '<span class="subtle">—</span>'}</div>
    <div class="pj-r-date" role="cell" data-tip="${esc(fullDate(j.mtime))}">${esc(fmt.ago(j.mtime))}</div>
    <div class="pj-r-size mono" role="cell">${esc(fmt.bytes(j.size))}</div>
    <div class="pj-r-status" role="cell">${r2Meta(j) || `<span class="status ready">${icon('check', 12)}Ready</span>`}</div>
    <div class="pj-r-more" role="cell"><button type="button" class="btn icon ghost sm pj-more" aria-label="More for ${esc(j.title || j.slug)}" aria-haspopup="menu" aria-expanded="false">${icon('more', 18)}</button></div>
  </div>`;
}

function clearHovers() { S.hps.forEach(f => { try { f(); } catch { /* ignore */ } }); S.hps = []; }

function renderBody() {
  const body = $('.pj-body', S.root);
  if (!body) return;
  if (R2.loaded) renderR2();                                // the same search and style filter
  clearHovers();
  const count = $('.pj-count', S.root);
  if (S.error && !S.jobs) {
    count.textContent = '';
    body.replaceChildren(ui.empty({ icon: 'alert', title: 'Couldn’t load your videos', text: S.error,
      action: { label: 'Try again', icon: 'refresh', fn: () => load(true) } }));
    return;
  }
  if (!S.jobs) { count.textContent = ''; body.replaceChildren(S.view === 'list' ? ui.skeleton('row', 6) : ui.skeleton('card', 6)); return; }
  if (!S.jobs.length) { count.textContent = ''; body.replaceChildren(emptyLibrary()); return; }
  const list = filtered();
  count.textContent = list.length === S.jobs.length ? fmt.plural(list.length, 'video') : `${fmt.num(list.length)} of ${fmt.plural(S.jobs.length, 'video')}`;
  if (!list.length) {
    body.replaceChildren(ui.empty({ icon: 'search', title: 'Nothing matches', text: S.q ? `No video matches “${S.q.trim()}”${S.style !== 'all' ? ' in this style' : ''}.` : 'No video in this style.',
      action: { label: 'Clear filters', icon: 'x', fn: () => { S.q = ''; S.style = 'all'; const inp = $('.pj-search input', S.root); if (inp) inp.value = ''; renderChips(); renderBody(); } } }));
    body.firstElementChild.classList.add('compact');
    return;
  }
  if (S.view === 'list') {
    body.innerHTML = `<div class="pj-table" role="table" aria-label="Your videos">
      <div class="pj-row pj-thead" role="row"><span role="columnheader"><span class="sr-only">Poster</span></span><span role="columnheader">Title</span><span role="columnheader">Length</span><span role="columnheader">Made</span><span role="columnheader">Size</span><span role="columnheader">Status</span><span role="columnheader"><span class="sr-only">Actions</span></span></div>
      ${list.map(rowHtml).join('')}
    </div>`;
  } else {
    // shorts are 9:16: they get their own tighter grid (a portrait card in a 16:9 row would stretch the whole row)
    const longs = list.filter(j => !isShort(j)), shorts = list.filter(isShort);
    body.innerHTML = (longs.length ? `<div class="grid pj-grid">${longs.map(cardHtml).join('')}</div>` : '')
      + (shorts.length ? `${longs.length ? `<div class="section-head pj-short-head"><h2>${icon('zap', 16)}Short-form</h2><span class="spacer"></span><a href="#/shorts">Open Short-form ${icon('chevron-right', 14)}</a></div>` : ''}
        <div class="pj-grid-short" role="group" aria-label="Short-form videos">${shorts.map(cardHtml).join('')}</div>` : '');
    for (const card of $$('.pj-card', body)) {
      const media = $('.media16x9', card);
      S.hps.push(hoverPreview(media, { src: videoUrl(card.dataset.slug) }));
    }
  }
  for (const img of $$('img', body)) img.addEventListener('error', () => img.classList.add('broken'), { once: true });
}

function emptyLibrary() {
  const box = h(`<div class="pj-empty">
    <div class="pj-ghosts" aria-hidden="true"><div class="pj-ghost"></div><div class="pj-ghost"></div><div class="pj-ghost"></div></div>
    <div class="pj-empty-text">
      <h3>Your first video lands here.</h3>
      <p>Type a title on Home and Frontier makes the whole video — script, voice, pictures, edit. It shows up here when it’s done.</p>
      <a class="btn primary" href="#/">${icon('plus', 16)}<span>Make one</span></a>
    </div>
  </div>`);
  getChannels().then(ch => {
    const withRef = ch.channels.filter(c => c.reference).sort((a, b) => (a.order ?? 99) - (b.order ?? 99)).slice(0, 3);
    $$('.pj-ghost', box).forEach((g, i) => {
      const c = withRef[i];
      if (!c) return;
      g.append(h(`<img src="${esc(posterUrl(c.name))}" alt="" loading="lazy" decoding="async">`));
      g.querySelector('img').addEventListener('error', e => e.target.remove(), { once: true });
    });
  }).catch(() => {});
  return box;
}

// ── "Rendering now" strip (from the shared poll) ───────────────────────────────────────────────
let _liveSig = '';
function renderLive(q) {
  const sec = $('.pj-live', S.root);
  if (!sec) return;
  const rows = q ? [...q.active.filter(j => !j.external), ...q.active.filter(j => j.external && !isQuietRun(j)), ...q.queued] : [];
  sec.hidden = rows.length === 0;
  const box = $('.pj-live-list', sec);
  const sig = rows.map(j => `${j.slug}:${j.state}`).join('|');
  if (sig !== _liveSig) {
    _liveSig = sig;
    box.innerHTML = rows.map(j => {
      const t = titleInfo(j.title || j.slug).title;
      const run = j.state === 'running';
      return `<a class="pj-live-card" href="#/progress/${enc(j.slug)}" data-slug="${esc(j.slug)}">
        <img class="thumb" src="${esc(jobPoster(j.slug))}" alt="" loading="lazy" decoding="async">
        <span class="pj-lc-main"><span class="pj-lc-title truncate">${esc(t)}</span>
          <span class="pj-lc-meta">${run ? `<span class="status run"><i class="dot"></i><span class="pj-lc-pct">Rendering ${fmt.pct(j.progress || 0)}</span></span>` : '<span class="status queued"><i class="dot"></i>Queued</span>'}</span>
          ${run ? `<span class="progress hair"><i style="--p:${clamp(j.progress || 0, 0, 1)}"></i></span>` : ''}</span>
      </a>`;
    }).join('');
    for (const img of $$('img', box)) img.addEventListener('error', () => img.classList.add('broken'), { once: true });
  } else {
    for (const j of rows) {
      const card = box.querySelector(`[data-slug="${CSS.escape(j.slug)}"]`);
      if (!card || j.state !== 'running') continue;
      const pct = card.querySelector('.pj-lc-pct');
      if (pct) pct.textContent = `Rendering ${fmt.pct(j.progress || 0)}`;
      const bar = card.querySelector('.progress > i');
      if (bar) bar.style.setProperty('--p', String(clamp(j.progress || 0, 0, 1)));
    }
  }
}

// ── videos only the R2 archive still has (the server deleted its copy after FRONTIER_ARCHIVE_KEEP_DAYS) ────────
const R2 = { loaded: false, loading: false, on: false, rows: [], bytes: 0, keep: 0, error: '' };
const r2Link = (v, name, dl) => `/api/studio/r2file?key=${encodeURIComponent(`${v.base}/${name}`)}${dl ? '&dl=1' : ''}`;

function r2RowHtml(v) {
  const t = Date.parse(v.modified || '');
  const when = isFinite(t) ? fmt.ago(t / 1000) : '';
  const full = isFinite(t) ? fullDate(t / 1000) : '';
  const thumb = v.thumbs && v.thumbs.length
    ? `<img class="thumb" src="${esc(r2Link(v, v.thumbs[0]))}" alt="" loading="lazy" decoding="async">`
    : `<span class="thumb pj-cthumb">${icon('cloud', 18)}</span>`;
  return `<div class="row pj-cloud-row" data-r2="${esc(v.id)}">
    ${thumb}
    <div class="row-main">
      <div class="row-title">${esc(v.title)}</div>
      <div class="row-meta"><span>${esc(shortLabel(_labels[v.channel] || v.style_label || v.channel))}</span><span aria-hidden="true">·</span><span class="mono">${esc(fmt.bytes(v.size))}</span>${when ? `<span aria-hidden="true">·</span><span data-tip="${esc(full)}">${esc(when)}</span>` : ''}<span aria-hidden="true">·</span><span class="subtle">${icon('cloud', 12)} R2 only — not editable</span></div>
    </div>
    <div class="row-side">
      <a class="btn sm" href="${esc(r2Link(v, v.video, true))}" data-tip="Straight from R2 — downloading is free">${icon('download', 16)}<span>Video</span></a>
      ${v.desc ? `<a class="btn ghost sm" href="${esc(r2Link(v, v.desc, true))}">${icon('download', 16)}<span>Description</span></a>` : ''}
      ${v.thumbs && v.thumbs.length ? `<a class="btn ghost sm" href="${esc(r2Link(v, v.thumbs[0], true))}">${icon('download', 16)}<span>Thumbnail</span></a>` : ''}
    </div>
  </div>`;
}

function renderR2() {
  const sec = $('.pj-r2only', S.root);
  if (!sec) return;
  sec.hidden = !R2.on || (!R2.rows.length && !R2.error);
  if (sec.hidden) return;
  const sub = $('.pj-r2-sub', sec), body = $('.pj-r2-body', sec);
  if (R2.error) {
    sub.textContent = '';
    body.replaceChildren(h(`<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Couldn’t read the R2 archive</b><p>${esc(R2.error)}</p></div></div>`));
    return;
  }
  const q = norm(S.q.trim());
  const rows = R2.rows
    .filter(v => S.style === 'all' || S.style === v.channel)
    .filter(v => !q || norm(`${v.title} ${v.style_label} ${v.channel}`).includes(q));
  sub.textContent = `${fmt.plural(R2.rows.length, 'video')} · ${fmt.bytes(R2.bytes)}${R2.keep ? ` · the server keeps each video ${fmt.plural(R2.keep, 'day')} after its last change, then only R2 has it` : ''}`;
  if (!rows.length) { body.replaceChildren(h(`<div class="pj-cloud-none subtle">No archived video matches.</div>`)); return; }
  body.innerHTML = `<div class="row-list divided pj-cloud-list">${rows.map(r2RowHtml).join('')}</div>`;
  for (const img of $$('img', body)) img.addEventListener('error', () => img.replaceWith(h(`<span class="thumb pj-cthumb">${icon('cloud', 18)}</span>`)), { once: true });
}

async function loadR2(force = false) {
  if (R2.loading) return;
  R2.loading = true;
  try {
    const d = await api(`/api/studio/r2${force ? '?fresh=1' : ''}`);
    R2.on = !!d.on; R2.rows = Array.isArray(d.rows) ? d.rows : []; R2.bytes = +d.bytes || 0;
    R2.keep = +d.keep_days || 0; R2.error = d.error || '';
  } catch (e) {
    R2.on = false;                                   // an older server without the route: no section
  } finally {
    R2.loading = false; R2.loaded = true;
    if (S.root) renderR2();
  }
}

// ── the farm's finished videos (bucket) ───────────────────────────────────────────────────────
function farmRowHtml(v) {
  const local = (S.jobs || []).some(j => j.slug === v.slug);
  const t = Date.parse(v.modified || '');
  const when = isFinite(t) ? fmt.ago(t / 1000) : '';
  const full = (v.modified || '').replace('T', ' ').slice(0, 16);
  const thumb = v.thumb
    ? `<img class="thumb" src="/api/farm/file/${enc(v.slug)}/${enc(v.thumb)}" alt="" loading="lazy" decoding="async">`
    : `<span class="thumb pj-cthumb">${icon('cloud', 18)}</span>`;
  const files = Array.isArray(v.files) ? v.files : [];
  return `<div class="row pj-cloud-row" data-slug="${esc(v.slug)}">
    ${thumb}
    <div class="row-main">
      <div class="row-title">${esc(v.video || v.slug)}</div>
      <div class="row-meta"><span class="mono">${esc(fmt.bytes(v.bytes))}</span><span aria-hidden="true">·</span><span>${fmt.plural(files.length, 'file')}</span>${when ? `<span aria-hidden="true">·</span><span data-tip="${esc(full)}">${esc(when)}</span>` : ''}
        ${v.video ? '' : '<span aria-hidden="true">·</span><span class="err-text">no video — the render failed</span>'}
        ${local ? '<span aria-hidden="true">·</span><span class="ok-text">Also on this computer</span>' : ''}</div>
    </div>
    <div class="row-side">
      ${v.video ? `<a class="btn sm" href="/api/farm/file/${enc(v.slug)}/${enc(v.video)}" download target="_blank" rel="noopener" data-tip="Straight from the bucket — downloading is free">${icon('download', 16)}<span>Download</span></a>` : ''}
      <button type="button" class="btn sm" data-a="fetch" data-tip="Copy it into output/ next to your other videos">${icon('arrow-down', 16)}<span>Bring to this computer</span></button>
      <button type="button" class="btn icon ghost sm" data-a="more" aria-label="More for ${esc(v.video || v.slug)}" aria-haspopup="menu" aria-expanded="false">${icon('more', 18)}</button>
    </div>
  </div>`;
}

function renderFarm() {
  const sec = $('.pj-cloud', S.root);
  if (!sec) return;
  const F = S.farm;
  sec.hidden = !F.ready;
  if (!F.ready) return;
  const sub = $('.pj-cloud-sub', sec), body = $('.pj-cloud-body', sec);
  if (F.loading && !F.loaded) { sub.textContent = 'Reading the bucket…'; body.replaceChildren(ui.skeleton('row', 2)); return; }
  if (F.error) {
    sub.textContent = '';
    body.replaceChildren(h(`<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Couldn’t read the cloud bucket</b><p>${esc(F.error)}</p><p class="fix">Check the farm setup on <a href="#/cloud">Cloud Render</a>.</p></div></div>`));
    return;
  }
  const vids = F.videos;
  sub.textContent = vids.length ? `${fmt.plural(vids.length, 'video')} in ${F.bucket} · ${fmt.bytes(F.total)} · downloading them is free` : '';
  if (!vids.length) {
    body.replaceChildren(h(`<div class="pj-cloud-none subtle">Nothing yet. A pod uploads its video here the moment it finishes, then switches itself off.</div>`));
    return;
  }
  body.innerHTML = `<div class="row-list divided pj-cloud-list">${vids.map(farmRowHtml).join('')}</div>`;
  for (const img of $$('img', body)) img.addEventListener('error', () => img.replaceWith(h(`<span class="thumb pj-cthumb">${icon('cloud', 18)}</span>`)), { once: true });
}

async function loadFarm(force = false) {
  const F = S.farm;
  if (F.loading) return;
  let farm = poll.farm();
  if (!farm || force) { try { farm = await poll.farmNow(); } catch { farm = null; } }
  F.ready = !!(farm && farm.ready);
  if (!F.ready) { renderFarm(); return; }
  F.loading = true;
  renderFarm();
  try {
    const d = await api('/api/farm/library');
    F.videos = Array.isArray(d.videos) ? d.videos : [];
    F.bucket = d.bucket || '';
    F.total = +d.total || 0;
    F.error = '';
  } catch (e) {
    F.error = e.message;                         // the server answers HTTP 200 + {error} when the bucket fails
  } finally {
    F.loading = false;
    F.loaded = true;
    if (S.root) renderFarm();
  }
}

async function farmFetch(slug, btn) {
  btn.classList.add('loading');
  btn.disabled = true;
  const t = ui.toast('Bringing it down from the cloud…', { kind: 'info', timeout: 0, description: 'A long video can take a few minutes.' });
  try {
    const r = await api(`/api/farm/fetch/${enc(slug)}`, { method: 'POST' });
    t.close();
    const n = (r.fetched || []).length;
    ui.toast(n ? `Saved ${fmt.plural(n, 'file')} to this computer` : 'Already on this computer', {
      kind: 'ok', description: r.into || '', timeout: 6000,
      action: { label: 'Open', fn: () => getJobs(true).then(d => { if (d.jobs.some(j => j.slug === slug)) openProject(slug); }) },
    });
    getJobs(true).catch(() => {});
  } catch (e) {
    t.close();
    ui.toast('Couldn’t bring it down', { kind: 'err', description: e.message });
  } finally {
    btn.classList.remove('loading');
    btn.disabled = false;
  }
}

async function farmForget(v) {
  const ok = await ui.confirm({
    title: 'Delete it from the cloud?',
    text: `${v.video || v.slug} is deleted from the bucket. This does not touch anything already on this computer.`,
    ok: 'Delete from cloud', danger: true,
  });
  if (!ok) return;
  try {
    const r = await api(`/api/farm/forget/${enc(v.slug)}`, { method: 'POST' });
    ui.toast(`Deleted ${fmt.plural(r.deleted || 0, 'file')} from the cloud`, { kind: 'ok' });
  } catch (e) {
    ui.toast('Couldn’t delete it', { kind: 'err', description: e.message });
  }
  loadFarm(true);
}

function farmMenu(anchor, v) {
  const files = Array.isArray(v.files) ? v.files : [];
  const items = [];
  if (v.video) items.push({ label: 'Play', icon: 'play', hint: 'Streams from the bucket', onClick: () => lightbox({ title: v.video, src: `/api/farm/file/${enc(v.slug)}/${enc(v.video)}` }) });
  items.push({ heading: `Files · ${files.length}` });
  for (const f of files.slice(0, 40)) {
    items.push({ label: f.name, icon: /\.(mp4|mov)$/i.test(f.name) ? 'film' : /\.(png|jpe?g|webp)$/i.test(f.name) ? 'image' : /\.(mp3|wav|m4a)$/i.test(f.name) ? 'music' : 'download',
      hint: fmt.bytes(f.size), onClick: () => window.open(`/api/farm/file/${enc(v.slug)}/${enc(f.name)}`, '_blank', 'noopener') });
  }
  if (files.length > 40) items.push({ label: `${files.length - 40} more — see Cloud Render`, icon: 'cloud', onClick: () => router.go('/cloud') });
  items.push('-', { label: 'Delete from cloud', icon: 'trash', danger: true, onClick: () => farmForget(v) });
  ui.menu(anchor, items, { align: 'end', width: 340 });
}

// ── delete the server's copy (R2 keeps the video) ─────────────────────────────────────────────
/** why Delete from server is not offered for this video yet, or '' when it can go */
function serverDeleteBlock(j) {
  if (j.r2 == null) return 'The R2 archive is off on this server';
  if (j.r2 === false) return 'Not fully saved in R2 yet — wait a few minutes';
  return '';
}

async function serverDelete(j, after) {
  const block = serverDeleteBlock(j);
  if (block) { ui.toast('Can’t delete it yet', { kind: 'warn', description: block }); return; }
  const ok = await ui.confirm({
    title: 'Delete this video from the server?',
    text: `“${j.title || j.slug}” (${fmt.bytes(j.size)}) is deleted from the server to free space. The copy in R2 stays: it moves to “Saved in R2 only” below, where it can still be downloaded. It can no longer be edited in the timeline editor. Download everything you need first.`,
    ok: 'Delete from server', danger: true,
  });
  if (!ok) return;
  try {
    const r = await api(`/api/studio/server-delete/${enc(j.slug)}`, { method: 'POST' });
    ui.toast('Deleted from the server', { kind: 'ok', description: `${fmt.bytes(r.freed || 0)} freed — the video stays in R2.` });
    if (after) after();
  } catch (e) {
    ui.toast('Couldn’t delete it', { kind: 'err', description: e.message });
  }
  getJobs(true).then(d => takeJobs(d.jobs)).catch(() => {});
  loadR2(true);
}

// ── card ⋯ menu ───────────────────────────────────────────────────────────────────────────────
function jobMenu(anchor, j) {
  const items = [
    { label: 'Open', icon: 'arrow-up-right', onClick: () => router.go(`/projects/${enc(j.slug)}`) },
    { label: 'Play with sound', icon: 'play', onClick: () => lightbox({ title: j.title, src: videoUrl(j.slug), poster: j.poster }) },
    { label: 'Download video', icon: 'download', hint: fmt.bytes(j.size), onClick: () => download(videoDownloadUrl(j.slug, `${fileSafe(j.title)}.mp4`), `${fileSafe(j.title)}.mp4`) },
    { label: platform.revealLabel, icon: 'folder-open', onClick: () => revealJob(j.slug) },
  ];
  if (j.editable && !isShort(j)) items.push({ label: 'Edit timeline', icon: 'scissors', onClick: () => { location.href = `/editor/${enc(j.slug)}`; } });
  if (!isShort(j)) items.push({ label: 'Send to the upload desk', icon: 'upload', hint: 'for your uploader', onClick: () => import('./desk.js').then(m => m.openSendModal(j)) });
  items.push('-',
    { label: 'Make another like this', icon: 'redo', onClick: () => (isShort(j) ? router.go(shortsHome(j)) : makeAnother(j)) },
    { label: 'Share card', icon: 'share', onClick: () => import('../share.js').then(m => m.openShareCard(j)) },
    { label: 'Copy title', icon: 'copy', onClick: () => copyText(j.title || '') });
  const block = serverDeleteBlock(j);
  items.push('-', { label: 'Delete from server', icon: 'trash', danger: true, hint: block ? '' : 'R2 keeps it',
    disabled: !!block, disabledReason: block, onClick: () => serverDelete(j) });
  ui.menu(anchor, items, { align: 'end', width: 260 });
}

function onSortClick(btn) {
  ui.menu(btn, SORTS.map(s => ({ label: s.label, checked: S.sort === s.id, onClick: () => {
    S.sort = s.id; ls.setRaw(SORT_KEY, s.id); syncSortLabel(); renderBody();
  } })), { align: 'end', width: 220 });
}
function syncSortLabel() {
  const label = (SORTS.find(s => s.id === S.sort) || SORTS[0]).label;
  const l = $('.pj-sort .label', S.root);
  if (l) l.textContent = label;
  const b = $('.pj-sort', S.root);
  if (b) b.setAttribute('aria-label', `Sort: ${label}`);
}

// ── grid keyboard: arrows move between cards ─────────────────────────────────────────────────
function onGridKey(e) {
  if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
  const link = e.target.closest && e.target.closest('.pj-hit');
  if (!link) return;
  const links = $$('.pj-body .pj-hit', S.root);
  const i = links.indexOf(link);
  if (i < 0) return;
  let j = i;
  if (S.view === 'list' || e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    j = e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? i - 1 : i + 1;
  } else {
    const top = el => el.closest('.pj-card').getBoundingClientRect();
    const r0 = top(link);
    const cols = links.filter(l => Math.abs(top(l).top - r0.top) < 4).length || 1;
    j = e.key === 'ArrowDown' ? i + cols : i - cols;
  }
  if (j < 0 || j >= links.length) return;
  e.preventDefault();
  links[j].focus();
  links[j].scrollIntoView({ block: 'nearest' });
}

const jobsSig = jobs => (jobs || []).map(j => `${j.slug}:${j.mtime}:${j.size}:${j.seconds}:${j.editable}:${j.claude ? j.claude.usd : ''}:${j.r2}:${j.server_until}`).join('|');
/** new library rows → re-render only when something a card shows has changed (keeps a playing preview alive) */
function takeJobs(jobs) {
  const changed = !S.jobs || jobsSig(jobs) !== S.renderedSig;
  S.jobs = jobs;
  S.error = null;
  if (!S.root || !changed) return;
  S.renderedSig = jobsSig(jobs);
  renderChips();
  renderBody();
  if (S.farm.loaded) renderFarm();
}

async function load(force = false) {
  try {
    const d = await getJobs(force);
    takeJobs(d.jobs);
  } catch (e) {
    S.error = e.message;
    if (S.root && !S.jobs) renderBody();
  }
  if (!S.root) return;
  // a length the server is still measuring (ffprobe in the background) arrives with the next read
  if (S.jobs && S.jobs.some(j => j.seconds == null) && S.durationRetry < 2) {
    S.durationRetry++;
    S.timers.push(setTimeout(() => { if (S.root) getJobs(true).catch(() => {}); }, 5000));
  }
}

function takeLabels(ch) {
  let changed = false;
  for (const c of (ch && ch.channels) || []) if (c.label && _labels[c.name] !== c.label) { _labels[c.name] = c.label; changed = true; }
  return changed;
}

function render(root, route) {
  takeLabels(channelsCached());
  S.root = root;
  S.durationRetry = 0;
  S.renderedSig = jobsSig(S.jobs);
  _liveSig = '';
  root.innerHTML = pageHtml();
  syncSortLabel();
  renderChips();
  renderBody();
  renderLive(poll.last());

  const search = $('.pj-search input', root);
  search.value = S.q;
  const onSearch = debounce(() => { S.q = search.value; renderBody(); }, 120);
  search.addEventListener('input', onSearch);
  search.addEventListener('keydown', e => { if (e.key === 'Escape' && search.value) { e.preventDefault(); e.stopPropagation(); search.value = ''; S.q = ''; renderBody(); } });

  root.addEventListener('click', e => {
    const v = e.target.closest('.pj-view [data-view]');
    if (v) {
      S.view = v.dataset.view === 'list' ? 'list' : 'grid';
      ls.setRaw(VIEW_KEY, S.view);
      $$('.pj-view [data-view]', root).forEach(b => b.setAttribute('aria-pressed', String(b === v)));
      renderBody();
      return;
    }
    const chip = e.target.closest('.pj-chips [data-style]');
    if (chip) {
      S.style = chip.dataset.style;
      $$('.pj-chips [data-style]', root).forEach(b => b.setAttribute('aria-pressed', String(b === chip)));
      renderBody();
      return;
    }
    if (e.target.closest('.pj-sort')) { onSortClick(e.target.closest('.pj-sort')); return; }
    const more = e.target.closest('.pj-body .pj-more');
    if (more) {
      const slug = more.closest('[data-slug]').dataset.slug;
      const j = (S.jobs || []).find(x => x.slug === slug);
      if (j) jobMenu(more, j);
      return;
    }
    const row = e.target.closest('.pj-row:not(.pj-thead)');
    if (row && !e.target.closest('a, button')) { router.go(`/projects/${enc(row.dataset.slug)}`); return; }
    if (e.target.closest('.pj-cloud-refresh')) { loadFarm(true); return; }
    if (e.target.closest('.pj-r2-refresh')) { loadR2(true); return; }
    const fa = e.target.closest('.pj-cloud-row [data-a]');
    if (fa) {
      const slug = fa.closest('[data-slug]').dataset.slug;
      const v = S.farm.videos.find(x => x.slug === slug);
      if (!v) return;
      if (fa.dataset.a === 'fetch') farmFetch(slug, fa);
      else if (fa.dataset.a === 'more') farmMenu(fa, v);
    }
  });
  root.addEventListener('keydown', onGridKey);

  S.offs.push(bus.on('jobs', d => takeJobs(d.jobs)));
  S.offs.push(bus.on('queue', q => renderLive(q)));
  S.offs.push(bus.on('farm', f => {
    const was = S.farm.ready;
    S.farm.ready = !!(f && f.ready);
    if (S.farm.ready && !was) loadFarm();
    else if (!S.farm.ready && was) renderFarm();
  }));
  // the bucket again every minute while the page is open and in front (classic: 15 s while the switch was on)
  const farmIv = setInterval(() => { if (!document.hidden && S.farm.ready && S.root) loadFarm(); }, 60000);
  S.timers.push(farmIv);

  load(false);
  loadFarm(false);
  loadR2(false);
  S.timers.push(setInterval(() => { if (!document.hidden && S.root) loadR2(); }, 120000));
  getChannels().then(ch => { if (takeLabels(ch) && S.root && S.jobs) { S.renderedSig = ''; takeJobs(S.jobs); } }).catch(() => {});
  if (route && route.params && route.params[0]) openProject(route.params[0], { fromRoute: true });

  return () => {
    S.offs.forEach(off => off());
    S.offs = [];
    S.timers.forEach(t => { clearTimeout(t); clearInterval(t); });
    S.timers = [];
    clearHovers();
    S.root = null;
  };
}

function update(route) {
  const slug = route.params && route.params[0];
  if (slug) {
    if (S.sheet && S.sheetSlug === slug) return;
    openProject(slug, { fromRoute: true });
  } else if (S.sheet) {
    const s = S.sheet;
    S.sheet = null; S.sheetSlug = null;
    s.close('route');
  }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// one project — the large right sheet
// ═══════════════════════════════════════════════════════════════════════════════════════════════
async function findJob(slug) {
  let d = null;
  try { d = await getJobs(); } catch { d = null; }
  let j = d && d.jobs.find(x => x.slug === slug);
  if (!j) {
    try { d = await getJobs(true); } catch { d = null; }
    j = d && d.jobs.find(x => x.slug === slug);
  }
  return j || null;
}

function receiptHtml(j) {
  const rows = [];
  rows.push(['Length', +j.seconds > 0 ? `<span class="mono" data-len>${esc(fmt.dur(j.seconds))}</span>` : '<span class="mono subtle" data-len>reading…</span>', 'From the video file itself']);
  if (+j.render_s > 0) rows.push(['Render time', `<span class="mono">${esc(fmt.mins(j.render_s / 60))}</span>`, `Measured on this ${platform.isMac ? 'Mac' : platform.isWindows ? 'PC' : 'computer'}: from the start of the run to the finished file`]);
  if (j.est_usd != null && isFinite(+j.est_usd)) rows.push(['Cost', `<span class="mono">${esc(fmt.usd(+j.est_usd, { approx: true }))}</span>`, 'An estimate from Frontier’s own price table. Your providers’ dashboards have the exact bill.']);
  if (j.claude && +j.claude.calls > 0) rows.push(['Claude', `<span class="mono">${esc(fmt.usd(+j.claude.usd || 0, { approx: true }))}</span> <span class="subtle">· ${esc(tok(j.claude.tokens))} tokens</span>`, claudeTip(j.claude)]);
  if (j.server_usd != null && isFinite(+j.server_usd)) rows.push([j.server_machine ? 'Server (Fly helper)' : 'Server (Fly)', `<span class="mono">${esc(fmt.usd(+j.server_usd, { approx: true }))}</span>`, `The Fly machine’s time while this video rendered${j.server_machine ? ' (on the helper machine)' : ''}, at $${(+j.server_rate || 0).toFixed(3)} an hour. Videos rendering on the same machine at the same time share it. Storage and idle time are not included — Fly’s dashboard has the exact bill.`]);
  rows.push(['Style', esc(styleName(j)), '']);
  if (j.auto_look) rows.push(['✨ AI look', esc(j.auto_look), 'The look Frontier made for this title']);
  if (j.offer) rows.push(['Product', esc(j.offer), 'The product this video sells']);
  if (j.thumb_ref) rows.push(['Thumbnail', 'Matched a competitor’s', '']);
  rows.push(['File', `<span class="mono">${esc(fmt.bytes(j.size))}</span>`, '']);
  rows.push(['Finished', esc(fullDate(j.mtime)), '']);
  return `<dl class="pj-receipt">${rows.map(([k, v, tip]) => `<div class="pj-rc-row"><dt>${esc(k)}</dt><dd${tip ? ` data-tip="${esc(tip)}"` : ''}>${v}</dd></div>`).join('')}</dl>`;
}

function dlRow({ icon: ic, label, hint, href, filename, read, extra = '' }) {
  return `<div class="pj-dl">
    <span class="icon-tile">${icon(ic, 18)}</span>
    <div class="pj-dl-text"><b>${esc(label)}</b>${hint ? `<span>${hint}</span>` : ''}</div>
    <div class="pj-dl-acts">${extra}${read ? `<button type="button" class="btn sm ghost" data-read="${esc(read)}">${icon('eye', 16)}<span>Read</span></button>` : ''}<a class="btn sm" href="${esc(href)}" download="${esc(filename || '')}">${icon('download', 16)}<span>Download</span></a></div>
  </div>`;
}

/** a project's Claude section: the totals, what the token diet did, one row per step (biggest first) */
function claudeHtml(d) {
  if (!d || !d.found) return `<p class="subtle">${esc((d && d.why) || 'No Claude report for this video.')}</p>`;
  const t = d.total || {};
  const big = [
    [fmt.usd(+t.usd || 0, { approx: true }), 'API-equivalent', CLAUDE_TIP],
    [tok(t.tokens), 'tokens', `fresh input ${tok(t.in)} · cache read ${tok(t.cache_read)} · cache write ${tok(t.cache_write)} · output ${tok(t.out)}`],
    [tok(t.out), 'written', `Output tokens Claude wrote, thinking included (${tok(t.thinking)} of it thinking)`],
    [fmt.num(t.calls || 0), t.calls === 1 ? 'call' : 'calls', `${t.subscription || 0} on your Claude plan${t.api ? ` · ${t.api} through the paid API (real money)` : ''}${t.handoff ? ` · ${t.handoff} answered for a cloud machine` : ''}${t.errors ? ` · ${t.errors} failed` : ''}`],
  ];
  const lines = (d.diet_lines || []).map(l => `<li>${icon('zap', 14)}<span>${esc(l)}</span></li>`);
  if (d.run_total) lines.push(`<li>${icon('redo', 14)}<span>${esc(`Made in more than one render — the last one: ${fmt.usd(+d.run_total.usd || 0, { approx: true })}, ${fmt.plural(d.run_total.calls, 'call')}.`)}</span></li>`);
  if (+t.api > 0) lines.push(`<li class="warn">${icon('alert', 14)}<span>${esc(`${fmt.plural(t.api, 'call')} went through the paid API — those are billed per token.`)}</span></li>`);
  const rows = (d.rows || []).map(r => `<tr>
      <th scope="row"><span data-tip="${esc((r.kinds || []).join(', '))}">${esc(r.label)}</span></th>
      <td class="mono">${esc(fmt.num(r.calls || 0))}</td>
      <td class="mono" data-tip="${esc(`fresh ${tok(r.in)} · cache read ${tok(r.cache_read)} · cache write ${tok(r.cache_write)}`)}">${esc(tok((+r.in || 0) + (+r.cache_read || 0) + (+r.cache_write || 0)))}</td>
      <td class="mono" data-tip="${esc(`thinking ${tok(r.thinking)}`)}">${esc(tok(r.out))}</td>
      <td class="mono">${esc(fmt.usd(+r.usd || 0, { approx: true }))}</td>
    </tr>`).join('');
  return `<div class="pj-cl-sum">${big.map(([v, k, tip]) => `<div class="pj-cl-n" data-tip="${esc(tip)}"><b class="mono">${esc(v)}</b><span>${esc(k)}</span></div>`).join('')}</div>
    ${lines.length ? `<ul class="pj-cl-diet">${lines.join('')}</ul>` : ''}
    ${rows ? `<div class="pj-cl-wrap"><table class="pj-cl-table"><thead><tr><th scope="col">Step</th><th scope="col">Calls</th><th scope="col">Read</th><th scope="col">Written</th><th scope="col">≈ $</th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}
    <p class="pj-cl-note subtle">${esc(d.note || '')}</p>`;
}

function detailHtml(j) {
  const s = enc(j.slug), base = fileSafe(j.title);
  const thumbs = Array.isArray(j.thumbs) ? j.thumbs : [];
  const short = isShort(j);
  return `<div class="pj-detail${short ? ' is-short' : ''}">
    <div class="pj-d-player"></div>
    <div class="pj-d-head">
      <div class="pj-d-meta">
        <span class="badge outline">${esc(styleName(j))}</span>
        <span data-tip="${esc(fullDate(j.mtime))}">${esc(fmt.ago(j.mtime))}</span>
        <span class="mono">${esc(fmt.bytes(j.size))}</span>
        <span class="mono" data-len-inline>${+j.seconds > 0 ? esc(fmt.dur(j.seconds)) : ''}</span>
      </div>
      <div class="pj-d-actions">
        <a class="btn primary" href="${videoDownloadUrl(j.slug, `${base}.mp4`)}" download="${esc(base)}.mp4">${icon('download', 16)}<span>Download video</span></a>
        <button type="button" class="btn" data-a="reveal">${icon('folder-open', 16)}<span>${esc(platform.revealLabel)}</span></button>
        ${j.editable && !short ? `<a class="btn" href="/editor/${s}">${icon('scissors', 16)}<span>Edit timeline</span></a>` : ''}
        <button type="button" class="btn" data-a="again">${icon('redo', 16)}<span>Make another like this</span></button>
        ${short ? '' : `<button type="button" class="btn" data-a="desk" data-tip="A page for the person who uploads your videos">${icon('upload', 16)}<span>Send to the upload desk</span></button>`}
        <button type="button" class="btn danger pj-srv-del" data-a="server-delete"${serverDeleteBlock(j) ? ` aria-disabled="true" data-tip="${esc(serverDeleteBlock(j))}"` : ' data-tip="Frees the server — the video stays in R2"'}>${icon('trash', 16)}<span>Delete from server</span></button>
      </div>
    </div>

    ${Array.isArray(j.warnings) && j.warnings.length ? `<div class="callout warn" role="status">${icon('alert', 18)}<div class="callout-body"><b>Check this video before you use it</b>${j.warnings.map(w => `<p>${esc(w)}</p>`).join('')}</div></div>` : ''}

    <section class="pj-d-sec pj-d-receipt" aria-labelledby="rc-${s}">
      <div class="pj-d-sech"><h3 id="rc-${s}">${icon('receipt', 16)}Render receipt</h3><span class="spacer"></span>
        <button type="button" class="btn sm" data-a="share">${icon('share', 16)}<span>Share card</span></button></div>
      ${receiptHtml(j)}
    </section>

    ${j.claude && +j.claude.calls > 0 ? `<section class="pj-d-sec pj-d-claude" aria-labelledby="cl-${s}">
      <div class="pj-d-sech"><h3 id="cl-${s}">${icon('chart', 16)}Claude</h3><span class="subtle pj-cl-sub">${esc(fmt.plural(j.claude.calls, 'call'))}</span></div>
      <div class="pj-cl-body">${ui.skeleton('line', 3).outerHTML}</div>
    </section>` : ''}

    ${thumbs.length ? `<section class="pj-d-sec" aria-label="Thumbnails">
      <div class="pj-d-sech"><h3>${icon('image', 16)}Thumbnails <span class="count mono">${thumbs.length}</span></h3></div>
      <div class="pj-thumbs">${thumbs.map((t, i) => `<div class="pj-thumb">
        <button type="button" class="pj-thumb-open" data-thumb="${esc(t)}" aria-label="Open thumbnail ${i + 1}"><img src="/f/thumb/${s}/${enc(t)}" alt="" loading="lazy" decoding="async"></button>
        <a class="btn icon xs pj-thumb-dl" href="/f/thumb/${s}/${enc(t)}" download="${esc(`${base} — thumbnail ${i + 1}.png`)}" aria-label="Download thumbnail ${i + 1}" data-tip="Download">${icon('download', 14)}</a>
      </div>`).join('')}</div>
    </section>` : ''}

    <section class="pj-d-sec" aria-label="Downloads">
      <div class="pj-d-sech"><h3>${icon('download', 16)}Downloads</h3></div>
      <div class="pj-dls">
        ${dlRow({ icon: 'film', label: 'Video', hint: `<span class="mono">MP4 · ${esc(fmt.bytes(j.size))}</span>`, href: videoDownloadUrl(j.slug, `${base}.mp4`), filename: `${base}.mp4` })}
        ${j.audio !== false ? dlRow({ icon: 'mic', label: 'Narration', hint: 'MP3 · the voiceover alone', href: `/f/audio/${s}`, filename: `${base} — narration.mp3`,
          extra: `<button type="button" class="btn sm ghost" data-a="listen" aria-pressed="false">${icon('play', 16)}<span>Listen</span></button>` }) : ''}
        ${j.script !== false && !short ? dlRow({ icon: 'type', label: 'Script', hint: 'TXT · what the voice reads', href: `/f/script/${s}`, filename: `${base} — script.txt`, read: 'script' }) : ''}
        ${j.srt !== false ? dlRow({ icon: 'captions', label: 'Captions', hint: short ? 'SRT · word by word' : 'SRT · for YouTube’s subtitles', href: `/f/srt/${s}`, filename: `${base}.srt` }) : ''}
        <div class="pj-dl-zips"></div>
        ${short ? '<div class="pj-dl-shorts"></div>' : ''}
      </div>
      <audio class="pj-narr" preload="none" hidden></audio>
    </section>

    ${j.desc ? `<section class="pj-d-sec" aria-label="YouTube description">
      <div class="pj-d-sech"><h3>${icon('list', 16)}YouTube description</h3><span class="spacer"></span>
        <button type="button" class="btn sm ghost" data-a="desc-copy" disabled>${icon('copy', 16)}<span>Copy</span></button>
        <a class="btn sm ghost" href="/f/desc/${s}" download="${esc(`${base} — description.txt`)}">${icon('download', 16)}<span>Download</span></a></div>
      <div class="pj-desc"><div class="pj-desc-text">${ui.skeleton('line', 4).outerHTML}</div>
        <button type="button" class="pj-desc-more link-quiet" hidden aria-expanded="false">Show all</button></div>
    </section>` : ''}
  </div>`;
}

/**
 * openProject(slug, {fromRoute}) — the project in a large right sheet (a bottom sheet on phones).
 * Works from any page. A running job goes to its job theatre instead.
 */
export async function openProject(slug, { fromRoute = false } = {}) {
  if (!slug) return null;
  if (S.sheet && S.sheetSlug === slug) return S.sheet;
  if (S.opening === slug) return null;                                     // a double click opens it once
  S.opening = slug;
  let j = null;
  try { j = await findJob(slug); } finally { if (S.opening === slug) S.opening = null; }
  if (!j) {
    const q = poll.last();
    const live = q && [...(q.active || []), ...(q.queued || [])].find(x => x.slug === slug);
    if (live) { router.go(`/progress/${enc(slug)}`); return null; }
    ui.toast('That video isn’t in your library', { kind: 'warn', description: 'It may have been moved or deleted on disk.' });
    if (fromRoute && router.current().name === 'projects') router.replace('/projects');
    return null;
  }
  if (fromRoute && router.current().params[0] !== slug) return null;      // the route moved on meanwhile
  if (S.sheet) { const old = S.sheet; S.sheet = null; old.close('replaced'); }

  const body = h(detailHtml(j));
  const cin = cinema({ slug: j.slug, poster: j.poster || jobPoster(j.slug), title: j.title });
  $('.pj-d-player', body).append(cin.el);
  const ac = new AbortController();
  const sheet = ui.sheet({
    title: j.title || j.slug,
    subtitle: [styleName(j), j.auto_look ? `✨ ${j.auto_look}` : ''].filter(Boolean).join(' · '),
    body, width: 760, className: 'pj-sheet',
    initialFocus: () => cin.video,
    onClose: reason => {
      ac.abort();
      cin.destroy();
      const narr = $('.pj-narr', body);
      if (narr) { try { narr.pause(); } catch { /* ignore */ } narr.removeAttribute('src'); }
      if (S.sheet === sheet) { S.sheet = null; S.sheetSlug = null; }
      const r = router.current();
      if (reason !== 'replaced' && r.name === 'projects' && r.params[0] === slug) router.replace('/projects');
    },
  });
  S.sheet = sheet; S.sheetSlug = slug; S.sheetFromRoute = fromRoute;

  // the real length, from the video's own metadata when the library has not measured it yet
  const setLen = sec => {
    if (!(sec > 0)) return;
    const a = $('[data-len]', body); if (a) { a.textContent = fmt.dur(sec); a.classList.remove('subtle'); }
    const b = $('[data-len-inline]', body); if (b) b.textContent = fmt.dur(sec);
    j.seconds = j.seconds || sec;
  };
  if (!(+j.seconds > 0)) {
    cin.video.addEventListener('loadedmetadata', () => { if (isFinite(cin.video.duration)) setLen(cin.video.duration); }, { once: true });
    videoDuration(videoUrl(j.slug)).then(sec => { if (sec == null) { const a = $('[data-len]', body); if (a && a.textContent === 'reading…') a.textContent = '—'; } else setLen(sec); });
  }

  // the pictures as a ZIP, when the job has any (count from /api/result). Frontier packs a ZIP in memory before the
  // first byte leaves (app.py f_zip), so the stock clips (pexels/, hundreds of MB of mp4) are not offered as one, and
  // the pictures' row says it is packing and takes no second click meanwhile.
  api(`/api/result/${enc(j.slug)}`, { signal: ac.signal }).then(r => {
    const box = $('.pj-dl-zips', body);
    if (!box) return;
    box.innerHTML = +r.images > 0 ? dlRow({ icon: 'image', label: 'Pictures', hint: isShort(j) ? `ZIP · ${fmt.plural(r.images, 'keyframe')}, one per shot` : `ZIP · ${fmt.plural(r.images, 'picture')} from images/`, href: `/f/zip/${enc(j.slug)}/images`, filename: `${j.slug}-images.zip` }) : '';
    const a = $('a[download]', box);
    if (!a) return;
    a.addEventListener('click', e => {
      if (a.getAttribute('aria-disabled') === 'true') { e.preventDefault(); return; }
      a.setAttribute('aria-disabled', 'true');
      const hint = a.closest('.pj-dl').querySelector('.pj-dl-text span');
      const was = hint ? hint.innerHTML : '';
      if (hint) hint.textContent = 'Packing the ZIP — the download starts when it is ready';
      setTimeout(() => {
        a.removeAttribute('aria-disabled');
        if (hint && hint.isConnected) hint.innerHTML = was;
      }, 30000);
    });
  }).catch(() => {});

  // token diet: the video's Claude report, step by step (GET /api/studio/tokens/<slug>)
  if (j.claude && +j.claude.calls > 0) {
    api(`/api/studio/tokens/${enc(j.slug)}`, { signal: ac.signal }).then(d => {
      const box = $('.pj-cl-body', body);
      if (box) box.innerHTML = claudeHtml(d);
    }).catch(e => {
      if (e && e.name === 'AbortError') return;
      const box = $('.pj-cl-body', body);
      if (box) box.innerHTML = `<p class="subtle">${esc(e.message || 'The Claude report could not be read.')}</p>`;
    });
  }

  // a short's other versions and its post caption, each offered only when its file is there
  if (isShort(j)) {
    const box = $('.pj-dl-shorts', body);
    const base = fileSafe(j.title);
    const parts = [
      { file: 'ad_cut.mp4', icon: 'scissors', label: 'Ad cut', hint: 'MP4 · up to 30 s, for ads', name: `${base} — ad cut.mp4` },
      { file: 'teaser.mp4', icon: 'zap', label: 'Teaser', hint: 'MP4 · up to 15 s', name: `${base} — teaser.mp4` },
      { file: 'post.txt', icon: 'type', label: 'Caption', hint: 'TXT · caption, hashtags and the AI label line', name: `${base} — caption.txt` },
    ];
    // the library lists a short's files when it knows them (j.files); an older server: ask each file with a HEAD
    const listed = j.files && typeof j.files === 'object';
    const key = { 'ad_cut.mp4': 'ad_cut', 'teaser.mp4': 'teaser', 'post.txt': 'post' };
    Promise.all(parts.map(p => (listed ? Promise.resolve(!!j.files[key[p.file]])
      : fetch(`/f/thumb/${enc(j.slug)}/${p.file}`, { method: 'HEAD', cache: 'no-store', signal: ac.signal }).then(r => r.ok).catch(() => false))))
      .then(oks => {
        if (!box || !box.isConnected) return;
        box.innerHTML = parts.filter((p, i) => oks[i]).map(p => dlRow({ icon: p.icon, label: p.label, hint: esc(p.hint), href: `/f/thumb/${enc(j.slug)}/${p.file}`, filename: p.name,
          extra: p.file === 'post.txt' ? '<button type="button" class="btn sm ghost" data-a="post-copy">' + icon('copy', 16) + '<span>Copy</span></button>' : '' })).join('');
      });
  }

  // the YouTube description, previewed
  if (j.desc) {
    fetchText(`/f/desc/${enc(j.slug)}`, { signal: ac.signal }).then(t => {
      const box = $('.pj-desc-text', body);
      if (!box) return;
      const pre = h('<pre class="pj-pre pj-desc-pre"></pre>');
      pre.textContent = t;
      box.replaceChildren(pre);
      const lines = t.split('\n').length;
      const more = $('.pj-desc-more', body);
      if (lines > 8) { more.hidden = false; box.classList.add('clipped'); }
      const cp = $('[data-a=desc-copy]', body);
      cp.disabled = false;
      cp.addEventListener('click', () => copyText(t));
      more.addEventListener('click', () => {
        const open = box.classList.toggle('clipped') === false;
        more.textContent = open ? 'Show less' : 'Show all';
        more.setAttribute('aria-expanded', String(open));
      });
    }).catch(e => {
      if (e && e.name === 'AbortError') return;
      const box = $('.pj-desc-text', body);
      if (box) box.innerHTML = `<p class="subtle">${esc(e.message)}</p>`;
    });
  }

  body.addEventListener('click', e => {
    const a = e.target.closest('[data-a]');
    const th = e.target.closest('[data-thumb]');
    const rd = e.target.closest('[data-read]');
    if (th) {
      const i = (j.thumbs || []).indexOf(th.dataset.thumb);
      imageModal({ title: `Thumbnail ${i + 1}`, src: `/f/thumb/${enc(j.slug)}/${enc(th.dataset.thumb)}`, filename: `${fileSafe(j.title)} — thumbnail ${i + 1}.png` });
      return;
    }
    if (rd && rd.dataset.read === 'script') { textModal({ title: 'Script', subtitle: j.title, url: `/f/script/${enc(j.slug)}`, filename: `${fileSafe(j.title)} — script.txt`, countWords: true }); return; }
    if (!a) return;
    if (a.dataset.a === 'server-delete') serverDelete(j, () => sheet.close('deleted'));
    else if (a.dataset.a === 'reveal') revealJob(j.slug, a);
    else if (a.dataset.a === 'again') { sheet.close('again'); if (isShort(j)) router.go(shortsHome(j)); else makeAnother(j); }
    else if (a.dataset.a === 'share') import('../share.js').then(m => m.openShareCard(j));
    else if (a.dataset.a === 'desk') import('./desk.js').then(m => m.openSendModal(j));
    else if (a.dataset.a === 'post-copy') fetchText(`/f/thumb/${enc(j.slug)}/post.txt`).then(t => copyText(t.trim()), e => ui.toast(e.message, { kind: 'err' }));
    else if (a.dataset.a === 'listen') {
      const narr = $('.pj-narr', body);
      const on = a.getAttribute('aria-pressed') !== 'true';
      if (on) {
        cin.video.pause();
        if (!narr.getAttribute('src')) narr.src = `/f/audio/${enc(j.slug)}`;
        narr.play().catch(() => ui.toast('Couldn’t play the narration', { kind: 'warn' }));
      } else narr.pause();
    }
  });
  const narr = $('.pj-narr', body);
  if (narr) {
    const sync = () => {
      const b = $('[data-a=listen]', body);
      if (!b) return;
      const playing = !narr.paused && !narr.ended;
      b.setAttribute('aria-pressed', String(playing));
      b.innerHTML = `${icon(playing ? 'pause' : 'play', 16)}<span>${playing ? 'Pause' : 'Listen'}</span>`;
    };
    narr.addEventListener('play', sync); narr.addEventListener('pause', sync); narr.addEventListener('ended', sync);
    cin.video.addEventListener('play', () => { if (!narr.paused) narr.pause(); });
  }
  for (const img of $$('.pj-thumbs img', body)) img.addEventListener('error', () => img.closest('.pj-thumb')?.remove(), { once: true });
  return sheet;
}

export default {
  id: 'projects',
  title: 'All Projects',
  icon: 'folder',
  render,
  update,
};
