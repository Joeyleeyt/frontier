// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/cloud.js (P5) — Cloud Render
// The classic render-farm panel (ui.html "the render farm" + "what the farm has finished") as a page:
//   GET  /api/farm                     ready / why / checks / jobs / state / lines / max_pods / max_minutes / gpu / cloud
//   POST /api/farm/run   body {}       start the machines (one video each)          — spends money
//   POST /api/farm/kill  body {}       switch every farm machine off (danger confirm)
//   GET  /api/farm/library             what the bucket holds   {videos, bucket, total} | {error, videos:[]} (HTTP 200)
//   GET  /api/farm/file/<slug>/<name>  302 → a 6-hour signed link (thumb, download, play)
//   POST /api/farm/fetch/<slug>        bring one video down into output/
//   POST /api/farm/forget/<slug>       delete one video from the bucket (confirm)
// localStorage 'fr.farm' = '1' | '' (the classic "CLOUD RENDER" switch — the composer's Local/Cloud default).
// Cadence as classic: /api/farm every 5 s (30 s while the tab is hidden), the library every 15 s once the farm is set up.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, esc, ls, bus, ui, fmt, icon, api, ApiError, copyText, hoverPreview, lightbox, platform } from '../core.js';
import { poll, getBalances, balancesCached, getChannels, channelsCached, getJobs } from '../data.js';

const enc = encodeURIComponent;
const FARM_MS = 5000, FARM_HIDDEN_MS = 30000, LIB_MS = 15000;
const CHECK_CMD = 'python -m farm.farm check';
const fileUrl = (slug, name) => `/api/farm/file/${enc(slug)}/${enc(name)}`;
const prefOn = () => !!ls.raw('fr.farm', '');

// Module state outlives the page: coming back shows the last answer at once, then refreshes.
const S = {
  farm: null, farmErr: '', burst: null, burstErr: '',
  lib: null, libErr: '', libInflight: null, libSeen: false, libSig: '',
  bal: null, balErr: '', balGone: false,
  starting: false, killing: false,
  fetching: new Set(), forgetting: new Set(),
};
let V = null;   // the mounted view

// ── small helpers ─────────────────────────────────────────────────────────────────────────────
const titleCase = s => String(s || '').toLowerCase().replace(/\b\w/g, c => c.toUpperCase());
function machineLine(f) {
  if (!f || !f.gpu) return '';
  return f.cloud ? `${f.gpu} · ${titleCase(f.cloud)} cloud` : f.gpu;
}
function maxMin(f) { return (f && f.max_minutes) || 240; }
function maxPods(f) { return (f && f.max_pods) || 5; }
function whenOf(iso) {
  const t = Date.parse(iso || '');
  return isFinite(t) ? { ago: fmt.ago(t / 1000), full: new Date(t).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) }
    : { ago: String(iso || '').replace('T', ' ').slice(0, 16), full: String(iso || '') };
}
function styleLabel(name) {
  const c = channelsCached();
  const row = c && c.byName && c.byName[name];
  return (row && (row.label || row.name)) || name || '';
}
function envCodes(env) {
  // "FARM_BUCKET_ENDPOINT, FARM_BUCKET, …" / "ALGROW_API_KEY or WAVESPEED_API_KEY" → separate <code> chips
  return String(env || '').split(/(,\s*|\s+or\s+)/).map(t => {
    if (/^,\s*$/.test(t)) return ' ';
    if (/^\s+or\s+$/.test(t)) return ' <span class="subtle">or</span> ';
    return t.trim() ? `<code class="inline">${esc(t.trim())}</code>` : '';
  }).join('');
}
function balRow(key) {
  const b = S.bal || balancesCached();
  return b && Array.isArray(b.rows) ? b.rows.find(r => r && r.key === key) || null : null;
}
function balText(r) {
  if (!r) return '—';
  if (r.text) return String(r.text);
  if (typeof r.amount === 'number') return r.unit === 'bytes' ? fmt.bytes(r.amount) : fmt.usd(r.amount);
  return r.state === 'nokey' ? 'no key' : '—';
}

// ── data ──────────────────────────────────────────────────────────────────────────────────────
function refreshFarm() { return poll.farmNow(); }          // emits 'farm' / 'farm-error' — the page listens

async function refreshLib({ force = false } = {}) {
  const f = S.farm;
  if (!f || !f.ready) return;                               // classic: libPoll returns unless the farm is set up
  if (S.libInflight && !force) return S.libInflight;
  S.libSeen = true;
  if (V && !S.lib) paintLib();
  const p = (async () => {
    try {
      const d = await api('/api/farm/library');
      S.lib = { videos: Array.isArray(d.videos) ? d.videos : [], bucket: d.bucket || '', total: +d.total || 0 };
      S.libErr = '';
    } catch (e) {
      if (e && e.name === 'AbortError') return;
      S.libErr = (e && e.message) || String(e);            // the server answers bucket trouble with 200 + {error}
    } finally {
      if (S.libInflight === p) S.libInflight = null;
      if (V) paintLib();
    }
  })();
  S.libInflight = p;
  return p;
}

async function refreshBalances(fresh = false) {
  if (S.balGone) return;
  try {
    S.bal = await getBalances(fresh);
    S.balErr = '';
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) S.balGone = true;
    else S.balErr = (e && e.message) || String(e);
  }
  if (V) paintAccounts();
}

// ── actions ───────────────────────────────────────────────────────────────────────────────────
async function setPref(on) {
  ls.setRaw('fr.farm', on ? '1' : '');                     // classic value format: '1' on, '' off
  bus.emit('farm-pref', { on: !!on });                      // extra: the composer's Local/Cloud pill may listen
  // the composer read fr.farm once, when it loaded: hand it the change through its own setter, or Home would
  // still send the next video where the switch said before (a page reload was the only way to sync it)
  import('../draft.js').then(D => { if (D.draft && D.draft.cloud !== !!on && typeof D.setCloud === 'function') D.setCloud(!!on); }).catch(() => {});
  paintDefault();
  refreshFarm();
}

async function startFarm() {
  const f = S.farm;
  if (!f || !f.ready || S.starting) return;
  const jobs = f.jobs || [];
  if (!jobs.length || f.state === 'running') return;
  const n = Math.min(jobs.length, maxPods(f));
  const rp = balRow('runpod');
  const money = rp && rp.state !== 'nokey' && rp.state !== 'error' && typeof rp.amount === 'number'
    ? ` Your RunPod balance is ${fmt.usd(rp.amount)}.` : '';
  const ok = await ui.confirm({
    title: `Start ${fmt.plural(n, 'machine')}?`,
    text: `${fmt.plural(jobs.length, 'video')} waiting. Each machine renders one video, uploads it to your bucket and switches itself off — and stops anyway after ${maxMin(f)} min.${money}`,
    ok: 'Start the farm',
  });
  if (!ok || S.starting) return;
  S.starting = true;                                        // classic: Start disables itself at once
  paintActions();
  try {
    const r = await api('/api/farm/run', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } });
    ui.toast(`The farm is starting · ${fmt.plural(r.started ?? jobs.length, 'video')}`, {
      kind: 'ok', description: `${fmt.plural(r.pods ?? n, 'machine')} at a time. The log on this page follows along.`,
    });
  } catch (e) {
    ui.toast(e.message || 'Could not start the farm', { kind: 'err' });
  } finally {
    S.starting = false;
    paintActions();
    refreshFarm();
  }
}

async function killFarm() {
  if (S.killing) return;
  const ok = await ui.confirm({
    title: 'Switch every farm machine off now?',
    text: 'Videos still rendering are lost.',
    ok: 'Switch them off', danger: true,
  });
  if (!ok || S.killing) return;
  S.killing = true;
  paintActions();
  try {
    const r = await api('/api/farm/kill', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } });
    const left = Array.isArray(r.left) ? r.left.filter(Boolean) : [];
    if (left.length) {
      ui.toast('These would not stop — switch them off at runpod.io', {
        kind: 'err', description: left.join(', '),
        action: { label: 'Open RunPod', fn: () => window.open('https://www.runpod.io/console/pods', '_blank', 'noopener') },
      });
    } else {
      ui.toast(r.killed ? `${fmt.plural(r.killed, 'machine')} switched off` : 'No farm machine was on', { kind: 'ok' });
    }
  } catch (e) {
    ui.toast(e.message || 'Could not reach RunPod', { kind: 'err' });
  } finally {
    S.killing = false;
    paintActions();
    refreshFarm();
    refreshBalances(true);
  }
}

function fetchBtn(slug) {
  return V ? $(`.cl-vid[data-slug="${CSS.escape(slug)}"] [data-act=fetch]`, V.root) : null;
}
function setFetchBusy(slug, on) {
  const b = fetchBtn(slug);
  if (!b) return;
  b.disabled = on;
  b.classList.toggle('loading', on);
}

async function fetchVideo(slug) {
  if (S.fetching.has(slug)) return;
  S.fetching.add(slug);
  setFetchBusy(slug, true);
  const t = ui.toast('Bringing it down to this computer…', { kind: 'info', timeout: 0, description: slug });
  try {
    const r = await api(`/api/farm/fetch/${enc(slug)}`, { method: 'POST' });
    t.close();
    const got = Array.isArray(r.fetched) ? r.fetched.length : 0;
    ui.toast(got ? `Saved ${fmt.plural(got, 'file')}` : 'Already on this computer', {
      kind: 'ok', description: r.into ? `Into ${r.into}` : '',
      action: { label: platform.revealLabel, fn: () => api(`/api/reveal/${enc(slug)}`, { method: 'POST' }).catch(e => ui.toast(e.message, { kind: 'err' })) },
      timeout: 8000,
    });
    getJobs(true).catch(() => {});                          // All Projects shows it right away
  } catch (e) {
    t.close();
    ui.toast(e.message || 'Could not bring it down', { kind: 'err' });
  } finally {
    S.fetching.delete(slug);
    setFetchBusy(slug, false);                              // the grid may have been redrawn meanwhile
  }
}

async function forgetVideo(slug) {
  if (S.forgetting.has(slug)) return;
  const ok = await ui.confirm({
    title: `Delete ${slug} from the bucket?`,
    text: 'This does not touch anything already on this computer.',
    ok: 'Delete from the cloud', danger: true,
  });
  if (!ok) return;
  S.forgetting.add(slug);
  const card = V && $(`.cl-vid[data-slug="${CSS.escape(slug)}"]`, V.root);
  if (card) card.classList.add('is-busy');
  try {
    const r = await api(`/api/farm/forget/${enc(slug)}`, { method: 'POST' });
    ui.toast(`Deleted ${fmt.plural(r.deleted || 0, 'file')} from the bucket`, { kind: 'ok' });
  } catch (e) {
    ui.toast(e.message || 'Could not delete it', { kind: 'err' });
    if (card) card.classList.remove('is-busy');
  } finally {
    S.forgetting.delete(slug);
    refreshLib({ force: true });
    refreshBalances(false);
  }
}

function openFiles(v) {
  const files = Array.isArray(v.files) ? v.files : [];
  const body = `<div class="row-list divided cl-files">${files.map(f => {
    const low = String(f.name).toLowerCase();
    const ic = /\.(mp4|mov)$/.test(low) ? 'film' : /\.(png|jpe?g|webp)$/.test(low) ? 'image'
      : /\.(mp3|wav|m4a)$/.test(low) ? 'music' : /\.(srt|vtt)$/.test(low) ? 'captions' : 'receipt';
    const w = whenOf(f.modified);
    return `<div class="row cl-file">
      <span class="cl-file-ic">${icon(ic, 16)}</span>
      <div class="row-main"><div class="cl-file-name truncate" title="${esc(f.name)}">${esc(f.name)}</div>
        <div class="row-meta"><span class="mono">${esc(fmt.bytes(f.size))}</span><span class="sep" aria-hidden="true">·</span><span title="${esc(w.full)}">${esc(w.ago)}</span></div></div>
      <a class="btn sm" href="${esc(fileUrl(v.slug, f.name))}" download>${icon('download', 16)}<span>Download</span></a>
    </div>`;
  }).join('')}</div>`;
  ui.sheet({
    title: v.video || v.slug,
    subtitle: `${fmt.plural(files.length, 'file')} · ${fmt.bytes(v.bytes)} · links work for 6 hours`,
    body, width: 560,
  });
}

// ── painting ──────────────────────────────────────────────────────────────────────────────────
function paintHead() {
  const el = V && $('.cl-head-status', V.root);
  if (!el) return;
  const off = S.farmErr && S.farm
    ? `<span class="badge warn" data-tip="${esc(S.farmErr)}">${icon('alert', 12)}Not answering — last known state</span>` : '';
  el.innerHTML = (S.farm ? statusPill(S.farm) : '') + off;
}
function statusPill(f) {
  if (!f.ready) return '<span class="status queued"><i class="dot"></i>Not set up</span>';
  if (f.state === 'running') return '<span class="status run"><i class="dot"></i>Rendering</span>';
  if (f.state === 'done') return '<span class="status ok"><i class="dot"></i>Finished</span>';
  if (f.state === 'failed') return '<span class="status err"><i class="dot"></i>Stopped</span>';
  return '<span class="status ok"><i class="dot"></i>Ready</span>';
}

function paintDefault() {
  const box = V && $('.cl-default', V.root);
  if (!box) return;
  const f = S.farm;
  if (!f) {
    box.innerHTML = `<div class="cl-default-sk"><div class="skeleton sk-line title" style="width:38%"></div><div class="cl-compare"><div class="skeleton cl-sk-opt"></div><div class="skeleton cl-sk-opt"></div></div></div>`;
    return;
  }
  const ready = !!f.ready;
  const on = prefOn() && ready;                             // classic: the switch is forced off (not forgotten) until ready
  const why = ready ? 'close the laptop — a rented machine makes the video instead' : (f.why || 'not set up yet');
  const ml = machineLine(f);
  const sig = [ready, on, why, ml, maxPods(f), maxMin(f)].join('|');
  if (sig === V.defSig) return;                              // redrawn only when something changed: keeps focus
  V.defSig = sig;
  const hadFocus = document.activeElement && document.activeElement.id === 'clOn';
  box.innerHTML = `
    <div class="cl-default-head">
      <label class="switch cl-switch">
        <input type="checkbox" role="switch" id="clOn" ${on ? 'checked' : ''} ${ready ? '' : 'disabled'} aria-describedby="clOnWhy">
        <span class="sw-track"></span>
        <span class="sw-label">Use cloud render by default<small id="clOnWhy">${esc(why)}</small></span>
      </label>
      ${ready ? '' : '<span class="badge warn">' + icon('alert', 12) + ' Not set up yet</span>'}
    </div>
    <div class="cl-compare">
      <div class="cl-opt${on ? '' : ' on'}">
        <div class="cl-opt-head">
          <span class="icon-tile${on ? '' : ' accent'}">${icon('monitor', 18)}</span>
          <div class="cl-opt-title"><b>Local</b><span>Keep this computer on</span></div>
          ${on ? '' : '<span class="badge accent">Default</span>'}
        </div>
        <ul class="cl-points">
          <li>${icon('check', 14)}<span>Renders on this computer, start to finish.</span></li>
          <li>${icon('check', 14)}<span>3D, FOLIO and your own voiceover always render here.</span></li>
          <li>${icon('check', 14)}<span>No machine to rent — you pay only the services a video uses.</span></li>
        </ul>
      </div>
      <div class="cl-opt${on ? ' on' : ''}${ready ? '' : ' off'}">
        <div class="cl-opt-head">
          <span class="icon-tile${on ? ' accent' : ''}">${icon('cloud', 18)}</span>
          <div class="cl-opt-title"><b>Cloud</b><span>Close the laptop</span></div>
          ${on ? '<span class="badge accent">Default</span>' : ''}
        </div>
        <ul class="cl-points">
          <li>${icon('check', 14)}<span>The script is written here, by the Claude Code signed in on this computer — only that travels.</span></li>
          <li>${icon('check', 14)}<span>${ready ? `One rented machine per video${ml ? ` (${esc(ml)})` : ''}, up to ${maxPods(f)} at once.` : 'One rented machine per video, several at once.'}</span></li>
          <li>${icon('check', 14)}<span>Each switches itself off, and stops anyway after ${maxMin(f)} min.</span></li>
        </ul>
      </div>
    </div>`;
  const inp = $('#clOn', box);
  inp.addEventListener('change', () => setPref(inp.checked));
  if (hadFocus) inp.focus({ preventScroll: true });
}

function paintMain() {
  const box = V && $('.cl-main', V.root);
  if (!box) return;
  const f = S.farm;
  const kind = !f ? (S.farmErr ? 'offline' : 'loading') : f.ready ? 'ready' : (f.checks || []).length ? 'setup' : 'missing';
  if (kind !== V.kind) {
    V.kind = kind;
    V.qSig = V.logSig = V.actSig = null;
    if (kind === 'loading') {
      box.innerHTML = `<div class="cl-grid"><div class="card pad">${ui.skeleton('row', 3).outerHTML}</div><div class="card pad">${ui.skeleton('line', 4).outerHTML}</div></div>`;
    } else if (kind === 'offline') {
      box.innerHTML = '';
      box.append(ui.empty({
        icon: 'alert', title: 'Couldn’t reach the farm', text: S.farmErr,
        action: { label: 'Try again', icon: 'refresh', fn: () => refreshFarm() },
      }));
    } else if (kind === 'missing') {
      box.innerHTML = `<div class="callout err" role="alert">${icon('alert-circle', 18)}<div class="callout-body">
        <b>Cloud render isn’t installed in this copy of Frontier</b><p>${esc(f.why || 'farm/ is missing.')}</p>
        <p class="fix">Everything renders on this computer meanwhile. Ask Claude Code — it reads the error and fixes it.</p></div></div>`;
    } else if (kind === 'setup') {
      box.innerHTML = '<section class="card cl-setup" aria-labelledby="clSetupH"></section>';
    } else {
      box.innerHTML = `
        <div class="cl-grid">
          <section class="card cl-queue" aria-labelledby="clQH">
            <header class="cl-card-head">
              <span class="icon-tile">${icon('list-check', 18)}</span>
              <div class="cl-card-title"><h2 id="clQH">Waiting to render</h2><p class="cl-qcount subtle"></p></div>
            </header>
            <div class="cl-qlist" aria-live="polite"></div>
            <footer class="cl-actions"></footer>
          </section>
          <aside class="cl-side">
            <section class="card cl-accounts" aria-labelledby="clAccH">
              <header class="cl-card-head sm"><h2 id="clAccH">Accounts</h2><span class="spacer"></span>
                <button type="button" class="btn icon ghost sm" data-act="bal-refresh" aria-label="Refresh balances" data-tip="Refresh balances">${icon('refresh', 16)}</button></header>
              <div class="cl-acc-rows"></div>
            </section>
            <section class="card cl-facts" aria-labelledby="clFactsH">
              <header class="cl-card-head sm"><h2 id="clFactsH">How it runs</h2></header>
              <ul class="cl-fact-list"></ul>
            </section>
          </aside>
        </div>
        <section class="card cl-logcard" hidden aria-labelledby="clLogH">
          <header class="cl-card-head sm"><span class="cl-log-ic">${icon('terminal', 16)}</span><h2 id="clLogH">Farm log</h2><span class="spacer"></span>
            <button type="button" class="btn xs ghost" data-act="copy-log">${icon('copy', 14)}<span>Copy</span></button></header>
          <pre class="cl-log" tabindex="0" aria-label="Farm log"></pre>
        </section>`;
    }
  }
  if (kind === 'setup') paintSetup();
  if (kind === 'ready') { paintQueue(); paintActions(); paintLog(); paintFacts(); paintAccounts(); }
}

function paintSetup() {
  const box = V && $('.cl-setup', V.root);
  const f = S.farm;
  if (!box || !f) return;
  const checks = f.checks || [];
  const okN = checks.filter(c => c.ok).length;
  const sig = JSON.stringify(checks);
  if (sig === V.setupSig) return;
  V.setupSig = sig;
  box.innerHTML = `
    <header class="cl-card-head">
      <span class="icon-tile">${icon('key', 18)}</span>
      <div class="cl-card-title"><h2 id="clSetupH">Set up cloud render</h2>
        <p class="subtle">What is still to connect, in the order you would do it.</p></div>
      <span class="badge mono">${okN}/${checks.length} connected</span>
    </header>
    <div class="progress thin cl-setup-bar" style="--p:${checks.length ? (okN / checks.length).toFixed(3) : 0}" role="progressbar" aria-valuemin="0" aria-valuemax="${checks.length}" aria-valuenow="${okN}" aria-label="Connected"><i></i></div>
    <ol class="cl-steps">${checks.map((c, i) => `
      <li class="cl-step${c.ok ? ' ok' : ''}">
        <span class="cl-tick" aria-hidden="true">${c.ok ? icon('check', 14) : i + 1}</span>
        <div class="cl-step-body">
          <div class="cl-step-title"><b>${esc(c.label)}</b>${c.ok ? '<span class="badge ok">Connected</span>' : '<span class="badge warn">Missing</span>'}</div>
          ${c.ok ? '' : `<p>${esc(c.how)}</p><p class="cl-env">${envCodes(c.env)} <span class="subtle">in</span> <code class="inline">.env</code></p>`}
        </div>
      </li>`).join('')}
    </ol>
    <div class="cl-guide">
      <p>Every step is walked through in <span class="mono">README-RENDER-FARM.md</span>. Then run
        <code class="inline">${esc(CHECK_CMD)}</code> — it tests the whole thing and rents nothing.</p>
      <div class="cl-guide-acts">
        <a class="btn primary" href="#/models">${icon('key', 16)}<span>Add keys in Models &amp; Keys</span></a>
        <button type="button" class="btn" data-act="copy-check">${icon('copy', 16)}<span>Copy the check command</span></button>
      </div>
    </div>`;
}

function paintQueue() {
  const list = V && $('.cl-qlist', V.root);
  const f = S.farm;
  if (!list || !f) return;
  const jobs = f.jobs || [];
  const sig = JSON.stringify(jobs) + '|' + (channelsCached() ? 1 : 0);
  if (sig === V.qSig) return;
  V.qSig = sig;
  $('.cl-qcount', V.root).textContent = jobs.length
    ? `${fmt.plural(jobs.length, 'video')} · scripts written here, ready for a machine`
    : 'Nothing waiting';
  if (!jobs.length) {
    list.innerHTML = '';
    list.append(Object.assign(ui.empty({
      icon: 'cloud', title: 'Nothing queued yet',
      text: 'Type a title on Home with Cloud picked next to the send button, and press send — it lands here.',
      action: { label: 'Go to Home', href: '#/', icon: 'arrow-right' },
    }), { className: 'empty compact' }));
    return;
  }
  list.innerHTML = `<div class="row-list divided">${jobs.map(j => {
    const words = +j.words || 0;
    return `<div class="row cl-qrow">
      <span class="cl-qic" aria-hidden="true">${icon('film', 16)}</span>
      <div class="row-main">
        <div class="row-title">${esc(j.title || j.slug)}</div>
        <div class="row-meta">${j.style ? `<span>${esc(styleLabel(j.style))}</span>` : ''}${j.minutes ? `<span class="sep" aria-hidden="true">·</span><span class="mono">${esc(fmt.mins(j.minutes))}</span>` : ''}</div>
      </div>
      <div class="row-side">${words
        ? `<span class="badge ok">${icon('check', 12)}<span class="mono">${fmt.num(words)}</span> words</span>`
        : `<span class="badge err">${icon('alert', 12)}No script</span>`}</div>
    </div>`;
  }).join('')}</div>`;
}

function stateLine(f) {
  if (f.state === 'running') return `Each machine switches itself off, and stops anyway after ${maxMin(f)} min.`;
  if (f.state === 'done') return 'Finished — the videos are below.';
  if (f.state === 'failed') return 'The farm stopped — the log below says why.';
  return machineLine(f);
}

function paintActions() {
  const box = V && $('.cl-actions', V.root);
  const f = S.farm;
  if (!box || !f) return;
  const jobs = f.jobs || [];
  const running = f.state === 'running';
  const n = Math.min(jobs.length, maxPods(f));
  const sig = [running, jobs.length, n, f.state, maxMin(f), machineLine(f), S.starting, S.killing].join('|');
  if (sig === V.actSig) return;
  V.actSig = sig;
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset.act : '';
  queueMicrotask(() => {
    const b = focused && $(`[data-act="${focused}"]`, box);
    if (b && !b.disabled) b.focus({ preventScroll: true });
  });
  const startTip = running ? 'The farm is rendering' : !jobs.length ? 'Nothing in the farm queue' : '';
  box.innerHTML = `
    <div class="cl-btns">
      <button type="button" class="btn primary${S.starting ? ' loading' : ''}" data-act="start" ${running || !jobs.length || S.starting ? 'disabled' : ''}${startTip ? ` data-tip="${esc(startTip)}"` : ''}>
        ${running ? '<span class="spinner" aria-hidden="true"></span><span>Rendering…</span>' : `${icon('rocket', 16)}<span>Start the farm (${fmt.plural(n, 'machine')})</span>`}
      </button>
      <button type="button" class="btn danger${S.killing ? ' loading' : ''}" data-act="kill" ${S.killing ? 'disabled' : ''}>${icon('stop', 16)}<span>Switch every machine off</span></button>
    </div>
    <p class="cl-state">${f.state === 'running' ? '<span class="status run"><i class="dot"></i>Rendering</span>'
      : f.state === 'failed' ? '<span class="status err"><i class="dot"></i>Stopped</span>'
        : f.state === 'done' ? '<span class="status ok"><i class="dot"></i>Finished</span>' : ''}<span>${esc(stateLine(f))}</span></p>`;
}

function paintLog() {
  const card = V && $('.cl-logcard', V.root);
  const f = S.farm;
  if (!card || !f) return;
  const lines = Array.isArray(f.lines) ? f.lines : [];
  card.hidden = !lines.length;                              // classic: hidden while there are no lines
  const sig = lines.join('\n');
  if (sig === V.logSig) return;
  V.logSig = sig;
  const pre = $('.cl-log', card);
  const stuck = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;   // classic 30-px sticky auto-scroll
  pre.textContent = sig;
  if (stuck || !V.logScrolled) { pre.scrollTop = pre.scrollHeight; V.logScrolled = true; }
}

function paintFacts() {
  const ul = V && $('.cl-fact-list', V.root);
  const f = S.farm;
  if (!ul || !f) return;
  const ml = machineLine(f);
  ul.innerHTML = `
    ${ml ? `<li><span class="cl-fact-ic">${icon('server', 16)}</span><span><b>${esc(ml)}</b><small>the machine each video gets</small></span></li>` : ''}
    <li><span class="cl-fact-ic">${icon('layers', 16)}</span><span><b>Up to <span class="mono">${maxPods(f)}</span> at once</b><small>one video per machine</small></span></li>
    <li><span class="cl-fact-ic">${icon('timer', 16)}</span><span><b>Stops after <span class="mono">${maxMin(f)}</span> min</b><small>at the latest — normally when its video is up</small></span></li>
    <li><span class="cl-fact-ic">${icon('monitor', 16)}</span><span><b>3D, FOLIO and your own voiceover</b><small>always render on this computer</small></span></li>`;
}

function paintAccounts() {
  const box = V && $('.cl-acc-rows', V.root);
  if (!box) return;
  const card = box.closest('.cl-accounts');
  if (S.balGone) { card.hidden = true; return; }
  const b = S.bal || balancesCached();
  if (!b) {
    box.innerHTML = S.balErr ? `<p class="subtle cl-acc-err">${esc(S.balErr)}</p>` : ui.skeleton('line', 3).outerHTML;
    return;
  }
  const rows = [
    { key: 'runpod', label: 'RunPod', hint: 'the machines', add: 'RUNPOD_API_KEY' },
    { key: 'r2', label: 'Cloudflare R2', hint: 'the bucket', add: 'FARM_BUCKET_*' },
  ];
  box.innerHTML = rows.map(x => {
    const r = balRow(x.key);
    if (!r) return '';
    const low = r.state === 'low' || r.state === 'empty';
    const cls = low ? 'low' : r.state === 'error' ? 'error' : r.state === 'nokey' ? 'off' : '';
    const flag = low ? `<span class="badge err">${icon('alert', 12)}${r.state === 'empty' ? 'Empty' : 'Low'}</span>`
      : r.state === 'error' ? `<span class="badge warn">${icon('alert', 12)}Couldn’t check</span>` : '';
    const link = r.state === 'nokey'
      ? `<a class="link cl-acc-link" href="#/models">Add key</a>`
      : r.topup ? `<a class="link-quiet cl-acc-link" href="${esc(r.topup)}" target="_blank" rel="noopener">${x.key === 'runpod' ? 'Top up' : 'Dashboard'} ${icon('arrow-up-right', 12)}</a>` : '';
    return `<div class="cl-acc ${cls}"${r.why ? ` data-tip="${esc(r.why)}"` : ''}>
      <div class="cl-acc-top"><span class="cl-acc-label">${esc(r.label || x.label)}</span>${flag}<span class="spacer"></span>
        <span class="cl-acc-val mono">${esc(balText(r))}</span></div>
      <div class="cl-acc-sub"><span>${esc(r.state === 'nokey' ? `no key — ${x.hint} need it` : (r.sub || x.hint))}</span>${link}</div>
    </div>`;
  }).join('') || '<p class="subtle">No farm accounts connected yet.</p>';
}

function paintLibShell() {
  const sec = V && $('.cl-lib', V.root);
  if (!sec) return;
  const show = !!(S.farm && S.farm.ready);
  sec.hidden = !show;
  if (show && !S.lib && !S.libInflight && !S.libErr) refreshLib();
}

function libSigOf(lib) {
  return (lib && lib.videos || []).map(v => [v.slug, v.bytes, v.modified, (v.files || []).length, v.video, v.thumb].join(':')).join('|');
}

function paintLib() {
  const sec = V && $('.cl-lib', V.root);
  if (!sec) return;
  const sub = $('.cl-lib-sub', sec), body = $('.cl-lib-body', sec);
  const lib = S.lib;
  // the sub-line: classic "N in <bucket> · <size> · downloading them is free", or the error text
  if (S.libErr) sub.innerHTML = `<span class="warn-text">${icon('alert', 12)} ${esc(S.libErr)}</span>`;
  else if (lib && lib.videos.length) sub.textContent = `${lib.videos.length} in ${lib.bucket} · ${fmt.bytes(lib.total)} · downloading them is free`;
  else sub.textContent = '';
  if (!lib) {
    if (S.libErr) {
      V.libSig = null;
      body.innerHTML = '';
      body.append(ui.empty({ icon: 'alert', title: 'Couldn’t read the bucket', text: S.libErr, action: { label: 'Try again', icon: 'refresh', fn: () => refreshLib({ force: true }) } }));
    } else if (V.libSig !== 'sk') {
      V.libSig = 'sk';
      body.replaceChildren(ui.skeleton('card', 3));
    }
    return;
  }
  const sig = libSigOf(lib);
  if (sig === V.libSig) return;
  V.libSig = sig;
  V.previews.forEach(fn => fn());
  V.previews = [];
  if (!lib.videos.length) {
    body.innerHTML = '';
    body.append(ui.empty({ icon: 'cloud', title: 'Nothing yet', text: 'A machine uploads its video here the moment it finishes, then switches itself off.' }));
    return;
  }
  body.innerHTML = `<div class="grid cl-vids">${lib.videos.map(v => {
    const name = v.video || v.slug;
    const w = whenOf(v.modified);
    const files = (v.files || []).length;
    const media = v.thumb
      ? `<img src="${esc(fileUrl(v.slug, v.thumb))}" alt="" loading="lazy" decoding="async">`
      : `<div class="media-ph" style="--h:${hueOf(v.slug)}"><b class="clamp-2">${esc(name.replace(/\.(mp4|mov)$/i, ''))}</b></div>`;
    return `<article class="media-card cl-vid${S.forgetting.has(v.slug) ? ' is-busy' : ''}" data-slug="${esc(v.slug)}">
      <div class="media16x9"${v.video ? ` data-act="play" role="button" tabindex="0" aria-label="Play ${esc(name)}"` : ''}>
        ${media}
        <span class="media-tl"><span class="badge">${icon('cloud', 12)}In the cloud</span></span>
        ${v.video ? `<span class="media-play" aria-hidden="true">${icon('play-fill', 18)}</span>` : ''}
      </div>
      <div class="mc-body">
        <div class="mc-title clamp-2" title="${esc(name)}">${esc(name)}</div>
        <div class="mc-meta"><span class="mono">${esc(fmt.bytes(v.bytes))}</span><span class="sep" aria-hidden="true"></span><span>${fmt.plural(files, 'file')}</span><span class="sep" aria-hidden="true"></span><span title="${esc(w.full)}">${esc(w.ago)}</span></div>
        ${v.video ? '' : `<span class="status err cl-failed"><i class="dot"></i>No video — the render failed</span>`}
      </div>
      <div class="cl-vid-acts">
        ${v.video ? `<a class="btn sm" href="${esc(fileUrl(v.slug, v.video))}" download>${icon('download', 16)}<span>Download</span></a>` : ''}
        <button type="button" class="btn sm${S.fetching.has(v.slug) ? ' loading' : ''}" data-act="fetch" data-tip="Copies it into output/, next to the videos made here" ${S.fetching.has(v.slug) ? 'disabled' : ''}>${icon('arrow-down', 16)}<span>Bring to this computer</span></button>
        <button type="button" class="btn sm icon ghost" data-act="more" aria-label="More for ${esc(name)}" aria-haspopup="menu">${icon('more', 16)}</button>
      </div>
    </article>`;
  }).join('')}</div>`;
  // hover autoplay straight from the bucket (one player at a time, preload none until hover)
  for (const v of lib.videos) {
    if (!v.video) continue;
    const box = $(`.cl-vid[data-slug="${CSS.escape(v.slug)}"] .media16x9`, body);
    if (box) V.previews.push(hoverPreview(box, { src: fileUrl(v.slug, v.video) }));
  }
  $$('img', body).forEach(img => img.addEventListener('error', () => {
    const v = lib.videos.find(x => img.closest(`[data-slug="${CSS.escape(x.slug)}"]`));
    img.replaceWith(Object.assign(document.createElement('div'), {
      className: 'media-ph', innerHTML: `<b class="clamp-2">${esc(((v && (v.video || v.slug)) || '').replace(/\.(mp4|mov)$/i, ''))}</b>`,
    }));
  }, { once: true }));
}

function hueOf(s) {
  let x = 0;
  for (const ch of String(s || '')) x = (x * 31 + ch.charCodeAt(0)) >>> 0;
  return 20 + (x % 220);
}

function paint() {
  paintHead();
  paintDefault();
  paintModal();
  paintMain();
  paintLibShell();
}

// ── Local + Modal finish (Burst, README-BURST.md): GET /api/burst = {ready, why[], cap_usd} ────────────────────
const MODAL_CMDS = { setup: 'python -m burst setup', token: '~/.frontier/modal/bin/modal token new' };
async function refreshModal() {
  try { S.burst = await api('/api/burst'); S.burstErr = ''; }
  catch (e) { S.burstErr = (e && e.message) || String(e); }
  if (V) paintModal();
}
function paintModal() {
  const box = V && $('.cl-modal', V.root);
  if (!box) return;
  const b = S.burst;
  if (!b && !S.burstErr) { box.innerHTML = `<div class="skeleton sk-line title" style="width:38%"></div>`; return; }
  const ready = !!(b && b.ready), why = (b && b.why) || (S.burstErr ? [S.burstErr] : []);
  const cap = b && b.cap_usd ? `$${Number(b.cap_usd).toFixed(2)}` : '$2.00';
  const step = (n, html) => `<li><span class="cl-step-n mono" style="opacity:.6;min-width:1.4em">${n}</span><span>${html}</span></li>`;
  const cmd = (k) => `<code class="inline">${esc(MODAL_CMDS[k])}</code> <button type="button" class="btn xs ghost" data-act="modal-copy" data-k="${k}" aria-label="Copy the command">${icon('copy', 13)}</button>`;
  box.innerHTML = `
    <header class="cl-card-head">
      <span class="icon-tile${ready ? ' accent' : ''}">${icon('zap', 18)}</span>
      <div class="cl-card-title"><h2 id="clModalH">Local + Modal finish</h2>
        <p class="subtle">Footage and graphics here; the final render on ~50 Modal machines at once. Pick it under the title on Home.</p></div>
      <span class="spacer"></span>
      ${ready ? '<span class="status ok"><i class="dot"></i>Ready</span>' : '<span class="status queued"><i class="dot"></i>Not set up</span>'}
    </header>
    <ul class="cl-points">
      <li>${icon('check', 14)}<span>The graphics and the final render — segments, footage treatments, the final pass — run on ~50 machines at once; the slower this computer and the faster your line, the more it saves (a 20-minute film comes back as ~1.8 GB). Footage is still found here.</span></li>
      <li>${icon('check', 14)}<span>Your own Modal account pays — about $0.50 for a 20-minute video, capped at ${esc(cap)} a video (FRONTIER_BURST_MAX_USD).</span></li>
      <li>${icon('check', 14)}<span>Keep Frontier open until the video is back. Whatever Modal can’t make finishes on this computer by itself.</span></li>
    </ul>
    ${ready ? '' : `<ol class="cl-points cl-modal-steps" style="margin-top:14px">
      ${step(1, 'An account on <a href="https://modal.com" target="_blank" rel="noopener">modal.com</a> with a payment method (without one Modal stops at $1.00 of credit) — set a monthly budget there too.')}
      ${step(2, `In the Frontier folder: ${cmd('setup')}`)}
      ${step(3, `Sign this computer in (it opens the browser): ${cmd('token')}`)}
      ${step(4, 'The bucket: the same four <code class="inline">FARM_BUCKET_*</code> keys as Cloud render below.')}
    </ol>
    ${why.length ? `<p class="subtle" style="margin-top:12px">Still missing: ${why.map(esc).join(' · ')}</p>` : ''}`}`;
}

// ── page ──────────────────────────────────────────────────────────────────────────────────────
function onClick(e) {
  const t = e.target.closest('[data-act]');
  if (!t || !V || !V.root.contains(t)) return;
  const act = t.dataset.act;
  const card = t.closest('.cl-vid');
  const slug = card && card.dataset.slug;
  const v = slug && S.lib ? S.lib.videos.find(x => x.slug === slug) : null;
  switch (act) {
    case 'start': startFarm(); break;
    case 'kill': killFarm(); break;
    case 'refresh':
      t.classList.add('spin-once');
      setTimeout(() => t.classList.remove('spin-once'), 700);
      refreshFarm(); refreshLib({ force: true }); refreshBalances(true); refreshModal();
      break;
    case 'bal-refresh': refreshBalances(true); break;
    case 'copy-log': copyText((S.farm && S.farm.lines || []).join('\n')); break;
    case 'copy-check': copyText(CHECK_CMD); break;
    case 'modal-copy': copyText(MODAL_CMDS[t.dataset.k] || ''); break;
    case 'lib-refresh': refreshLib({ force: true }); break;
    case 'fetch': if (slug) fetchVideo(slug); break;
    case 'play':
      if (v && v.video) lightbox({ title: v.video, subtitle: `In the cloud · ${fmt.bytes(v.bytes)}`, src: fileUrl(v.slug, v.video), poster: v.thumb ? fileUrl(v.slug, v.thumb) : undefined });
      break;
    case 'more':
      if (!v) break;
      ui.menu(t, [
        { label: 'Files', icon: 'list', hint: `${fmt.plural((v.files || []).length, 'file')} · download any of them`, onClick: () => openFiles(v) },
        ...(v.video ? [{ label: 'Play', icon: 'play', onClick: () => lightbox({ title: v.video, src: fileUrl(v.slug, v.video), poster: v.thumb ? fileUrl(v.slug, v.thumb) : undefined }) }] : []),
        { label: 'Copy the name', icon: 'copy', onClick: () => copyText(v.slug) },
        '-',
        { label: 'Delete from the cloud', icon: 'trash', danger: true, hint: 'nothing on this computer is touched', onClick: () => forgetVideo(v.slug) },
      ], { align: 'end' });
      break;
    default: break;
  }
}
function onKey(e) {
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('.cl-vid .media16x9[data-act=play]')) {
    e.preventDefault();
    e.target.click();
  }
}

function scheduleFarm() {
  if (!V) return;
  clearTimeout(V.farmT);
  V.farmT = setTimeout(() => { refreshFarm(); scheduleFarm(); }, document.hidden ? FARM_HIDDEN_MS : FARM_MS);
}
function scheduleLib() {
  if (!V) return;
  clearTimeout(V.libT);
  V.libT = setTimeout(() => {
    if (!document.hidden) refreshLib();
    scheduleLib();
  }, LIB_MS);
}

export default {
  id: 'cloud',
  title: 'Cloud Render',
  icon: 'cloud',
  render(root) {
    root.innerHTML = `<div class="page cloud-page">
      <header class="page-head">
        <div class="ph-icon">${icon('cloud', 20)}</div>
        <div class="ph-text"><h1>Cloud Render</h1><p>Close the laptop — a rented machine makes the video instead. Local: keep this computer on. Cloud: close the laptop.</p></div>
        <div class="ph-actions">
          <span class="cl-head-status" aria-live="polite"></span>
          <button type="button" class="btn icon ghost" data-act="refresh" aria-label="Check again" data-tip="Check again">${icon('refresh', 18)}</button>
        </div>
      </header>
      <section class="card cl-default" aria-label="Where videos render"></section>
      <section class="card pad cl-modal" aria-labelledby="clModalH"></section>
      <div class="cl-main"></div>
      <section class="cl-lib" hidden aria-labelledby="clLibH">
        <div class="section-head">
          <h2 id="clLibH">Finished in the cloud</h2>
          <span class="cl-lib-sub subtle"></span>
          <span class="spacer"></span>
          <button type="button" class="btn sm ghost" data-act="lib-refresh">${icon('refresh', 16)}<span>Refresh</span></button>
        </div>
        <div class="cl-lib-body"></div>
      </section>
    </div>`;

    S.farm = S.farm || poll.farm() || null;
    V = { root, kind: null, previews: [], offs: [], farmT: 0, libT: 0 };
    paint();
    if (S.lib) paintLib();

    V.offs.push(bus.on('farm', d => {
      if (!V || !d) return;
      const wasReady = !!(S.farm && S.farm.ready);
      S.farm = d; S.farmErr = '';
      paint();
      if (d.ready && (!S.libSeen || !wasReady)) refreshLib();   // classic: the first time ready is seen, read the bucket now
    }));
    V.offs.push(bus.on('farm-error', d => {
      if (!V) return;
      S.farmErr = (d && d.error) || 'Frontier is not answering — is it still running?';
      if (!S.farm) paintMain(); else paintHead();         // keep the last known state on screen, flagged
    }));
    V.offs.push(bus.on('balances', d => { S.bal = d; S.balErr = ''; paintAccounts(); }));
    V.offs.push(bus.on('channels', () => { if (V) { V.qSig = null; paintQueue(); } }));
    const vis = () => { if (!document.hidden) { refreshFarm(); scheduleFarm(); } };
    document.addEventListener('visibilitychange', vis);
    root.addEventListener('click', onClick);
    root.addEventListener('keydown', onKey);

    refreshFarm();
    scheduleFarm();
    scheduleLib();
    refreshBalances(false);
    refreshModal();
    if (!channelsCached()) getChannels().catch(() => {});

    return () => {
      if (!V) return;
      clearTimeout(V.farmT); clearTimeout(V.libT);
      V.offs.forEach(off => off());
      V.previews.forEach(fn => fn());
      document.removeEventListener('visibilitychange', vis);
      root.removeEventListener('click', onClick);
      root.removeEventListener('keydown', onKey);
      V = null;
    };
  },
};
