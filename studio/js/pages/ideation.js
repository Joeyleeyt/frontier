// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/ideation.js — Ideation
// Channels read every day through Algrow; new titles in each channel's own language; one click to a video.
//   GET    /api/ideation                         algrow {ok,has_key,why,plan}, affiliate, key_help, channels[], farm, hour, languages
//   POST   /api/ideation/key {key}               is this Algrow key alive → {ok, plan, why} (saved with POST /api/studio/settings)
//   POST   /api/ideation/channels {link}         add a channel → {channel} (its first scan starts at once)
//   GET    /api/ideation/channels/<id>           {channel, days[], marks{}, runs[]}
//   PUT    /api/ideation/channels/<id>           {daily, ideas, language, style, minutes}
//   DELETE /api/ideation/channels/<id>
//   POST   /api/ideation/channels/<id>/scan      new ideas now
//   POST   /api/ideation/channels/<id>/mark      {idea, state: saved|dismissed|made|new, where, slug, title}
//   POST   /api/ideation/make                    one idea → the cloud (script here, render on a rented machine)
//   POST   /api/run                              one idea → this computer's queue (the same route as Home)
// The numbers on an idea are Algrow's own rows; bet/swing and the pairing are worked out by ideation.py.
// localStorage: fs.idea.sel (the open channel), fs.idea.where ('cloud' | 'local').
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, bus, ui, fmt, icon, api, ApiError, copyText, router } from '../core.js';
import { getChannels, channelsCached, poll } from '../data.js';
import { attachRefs } from '../composer/refs.js';

const enc = encodeURIComponent;
const FAST_MS = 4000, SLOW_MS = 30000, DETAIL_MS = 12000;
const LENS = [5, 10, 20, 30];
const STEPS = ['script', 'voiceover', 'images', 'pexels', 'video'];
const AI_STYLE = 'documentary';            // ✨ AI Style = documentary with auto_style (as on Home)

// Module state outlives the page: coming back shows the last answer at once, then refreshes.
const S = {
  ov: null, ovErr: '', sel: ls.raw('fs.idea.sel', '') || '',
  detail: {}, detailErr: {}, detailAt: {},
  queue: null, showDismissed: false, open: new Set(),
};
let V = null;

// ── small helpers ─────────────────────────────────────────────────────────────────────────────
const numK = n => {
  const v = +n;
  if (!Number.isFinite(v)) return '—';
  if (v >= 1e6) return `${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)}M`;
  if (v >= 1e3) return `${Math.round(v / 1e3)}K`;
  return String(Math.round(v));
};
const mult = x => (x == null || !Number.isFinite(+x)) ? '—' : `${(+x).toFixed(+x >= 10 ? 0 : 1)}×`;
const plural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + 's')}`;
function dayLabel(date, today) {
  if (date === today) return 'Today';
  const d = new Date(date + 'T12:00:00'), t = new Date(today + 'T12:00:00');
  const diff = Math.round((t - d) / 86400000);
  if (diff === 1) return 'Yesterday';
  return d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' });
}
function hourText(hh) { const d = new Date(); d.setHours(hh, 0, 0, 0); return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); }
function chan(cid) { return ((S.ov && S.ov.channels) || []).find(c => c.id === cid) || null; }
function scanning(c) { return !!(c && c.scan && (c.scan.state === 'running' || c.scan.state === 'queued')); }
function callout(kind, title, text, fix = '') {
  const ic = kind === 'err' ? 'alert-circle' : kind === 'warn' ? 'alert' : kind === 'ok' ? 'check-circle' : 'info';
  return `<div class="callout ${kind}" ${kind === 'err' ? 'role="alert"' : ''}>${icon(ic, 18)}<div class="callout-body">${title ? `<b>${esc(title)}</b>` : ''}${text ? `<p>${esc(text)}</p>` : ''}${fix}</div></div>`;
}
function avatarHtml(c, size = 32) {
  const letter = esc(String(c.title || '?').trim().charAt(0).toUpperCase() || '?');
  return c.avatar
    ? `<img class="id-av" src="${esc(c.avatar)}" alt="" width="${size}" height="${size}" loading="lazy" decoding="async" referrerpolicy="no-referrer" style="--s:${size}px">`
    : `<span class="id-av ph" style="--s:${size}px" aria-hidden="true">${letter}</span>`;
}
function fixAvatars(root) {
  for (const img of $$('img.id-av', root)) {
    if (img.dataset.fb) continue;
    img.dataset.fb = '1';
    img.addEventListener('error', () => {
      const s = h(`<span class="id-av ph" style="--s:${img.style.getPropertyValue('--s') || '32px'}" aria-hidden="true">?</span>`);
      img.replaceWith(s);
    }, { once: true });
  }
}

// ── data ──────────────────────────────────────────────────────────────────────────────────────
async function loadOverview() {
  try {
    S.ov = await api('/api/ideation');
    S.ovErr = '';
  } catch (e) {
    if (e && e.name === 'AbortError') return;
    S.ovErr = (e && e.message) || String(e);
  }
  const chans = (S.ov && S.ov.channels) || [];
  if (chans.length && !chans.some(c => c.id === S.sel)) setSel(chans[0].id, false);
  paint();
  // a scan that just finished: its ideas are new
  const c = chan(S.sel);
  if (c) {
    const d = S.detail[c.id];
    const scanAt = (c.last_scan && c.last_scan.at) || 0;
    if (!d || (d.channel && ((d.channel.last_scan || {}).at || 0) !== scanAt) || (d.channel && d.channel.scan && d.channel.scan.state !== c.scan.state)) {
      loadDetail(c.id);
    }
  }
}

async function loadDetail(cid) {
  if (!cid) return;
  try {
    S.detail[cid] = await api(`/api/ideation/channels/${enc(cid)}?days=21`);
    S.detailErr[cid] = '';
    S.detailAt[cid] = Date.now();
  } catch (e) {
    S.detailErr[cid] = (e && e.message) || String(e);
  }
  if (V && S.sel === cid) paintChannel();
}

function busyNow() {
  const ov = S.ov;
  if (!ov) return false;
  if ((ov.channels || []).some(scanning)) return true;
  return (ov.running || []).length > 0;
}

function schedule() {
  if (!V) return;
  clearTimeout(V.t);
  V.t = setTimeout(async () => {
    if (!V) return;
    if (!document.hidden) {
      await loadOverview();
      const d = S.detail[S.sel];
      const active = d && (d.runs || []).some(r => ['queued', 'preparing', 'rendering'].includes(r.state));
      if (active && Date.now() - (S.detailAt[S.sel] || 0) > DETAIL_MS) loadDetail(S.sel);
    }
    schedule();
  }, document.hidden ? SLOW_MS : (busyNow() ? FAST_MS : SLOW_MS));
}

function setSel(cid, render = true) {
  S.sel = cid || '';
  ls.setRaw('fs.idea.sel', S.sel);
  if (render) {
    paint();
    if (cid && !S.detail[cid]) loadDetail(cid);
    else if (cid) { paintChannel(); loadDetail(cid); }
  }
}

// ── painting ──────────────────────────────────────────────────────────────────────────────────
function paint() {
  if (!V) return;
  const body = $('.id-body', V.root);
  const ov = S.ov;
  if (!ov) {
    if (S.ovErr) {
      body.replaceChildren(ui.empty({ icon: 'alert', title: 'Ideation didn’t load', text: S.ovErr, action: { label: 'Try again', icon: 'refresh', fn: () => loadOverview() } }));
    } else if (!body.firstChild) body.replaceChildren(ui.skeleton('row', 4));
    return;
  }
  const a = ov.algrow || {}, nx = ov.nexlev || {};
  const kind = !(a.ok || nx.ok) ? 'connect' : !(ov.channels || []).length ? 'first' : 'main';
  if (V.kind !== kind) {
    V.kind = kind;
    V.sig = {};
    if (kind === 'connect') body.innerHTML = '<section class="card id-connect" aria-labelledby="idConnH"></section>';
    else if (kind === 'first') body.innerHTML = '<section class="card id-first" aria-labelledby="idFirstH"></section>';
    else body.innerHTML = `<nav class="id-strip" aria-label="Your channels"></nav><div class="id-chan"></div>`;
  }
  paintHead();
  if (kind === 'connect') paintConnect();
  else if (kind === 'first') paintFirst();
  else { paintStrip(); paintChannel(); }
}

function paintHead() {
  const box = V && $('.id-head-status', V.root);
  if (!box || !S.ov) return;
  const a = S.ov.algrow || {}, nx = S.ov.nexlev || {};
  const first = (S.ov.sources || [])[0] || (a.ok ? 'algrow' : 'nexlev');
  const al = a.ok
    ? `<a class="badge ok id-algrow" href="#/models?tab=keys" data-tip="Ideation reads YouTube through your Algrow subscription — no credits">${icon('check', 12)}<span>Algrow${a.plan ? ` · ${esc(a.plan[0].toUpperCase() + a.plan.slice(1))}` : ''}</span></a>`
    : '';
  const nl = nx.ok
    ? `<a class="badge ok id-algrow" href="#/models?tab=keys" data-tip="${a.ok ? (first === 'nexlev' ? 'Ideation reads YouTube through NexLev’s MCP first — Algrow takes over when NexLev can’t' : 'NexLev’s MCP takes over when Algrow has no credit, no key or a used-up day') : 'Ideation reads YouTube through NexLev’s MCP, on your NexLev plan’s daily allowances'}">${icon('check', 12)}<span>NexLev${nx.how === 'key' ? ' · API key' : ''}</span></a>`
    : '';
  const html = first === 'nexlev' ? nl + al : al + nl;
  if (box.innerHTML !== html) box.innerHTML = html;
  const add = $('[data-act=add]', V.root);
  if (add) add.hidden = !(a.ok || nx.ok) || !(S.ov.channels || []).length;
}

function paintConnect() {
  const box = $('.id-connect', V.root);
  const ov = S.ov, a = ov.algrow || {}, nx = ov.nexlev || {};
  const sig = JSON.stringify([a, nx, ov.affiliate]);
  if (V.sig.connect === sig) return;
  V.sig.connect = sig;
  const bad = a.has_key && !a.ok;
  box.innerHTML = `
    <div class="id-conn-hero">
      <span class="icon-tile accent">${icon('bulb', 20)}</span>
      <div>
        <h2 id="idConnH">Fresh video ideas for your channels, every morning</h2>
        <p>Paste your channel and Frontier reads it once a day — your hits and flops, the title formats and subjects that worked on the channels most like yours, and this month’s outliers from other niches — then writes finished titles you haven’t made yet, in your channel’s language. Click one and it becomes a video.</p>
      </div>
    </div>
    ${bad ? callout('err', 'Algrow didn’t accept the key', a.why || '') : ''}
    ${nx.how && !nx.ok ? callout('err', 'NexLev didn’t answer', nx.why || '') : ''}
    <div class="id-conn-grid">
      <form class="id-conn-opt" data-form="key" novalidate>
        <div class="id-conn-title">${icon('key', 16)}<b>I have Algrow</b></div>
        <p>Ideation reads YouTube through Algrow — it’s part of the subscription, no credits per idea. Use the MCP? The same subscription has an API key.</p>
        <label class="field">
          <span class="field-label">Algrow API key</span>
          <input type="password" name="key" autocomplete="off" spellcheck="false" placeholder="algrow_…" required>
          <span class="field-hint">Algrow → Settings → API keys. <a class="link" href="${esc(ov.key_help || '#')}" target="_blank" rel="noopener">Where is it?</a></span>
        </label>
        <button type="submit" class="btn primary">${icon('check', 16)}<span>Connect Algrow</span></button>
      </form>
      <div class="id-conn-opt">
        <div class="id-conn-title">${icon('chart', 16)}<b>I have NexLev</b></div>
        <p>Ideation can read YouTube through NexLev’s MCP instead: your channel, its outliers and what’s breaking out in your niche, on your NexLev plan’s daily allowances (every plan, Free too). The title-format and subject rows are Algrow’s own.</p>
        <button type="button" class="btn primary" data-act="nexlev-connect">${icon('link', 16)}<span>Connect NexLev</span></button>
        <p class="field-hint">Or paste its API key (Pro plan) in <a class="link" href="#/models?tab=keys&amp;key=NEXLEV_API_KEY">Models &amp; Keys</a>.</p>
      </div>
      <div class="id-conn-opt alt">
        <div class="id-conn-title">${icon('bulb', 16)}<b>No Algrow yet?</b></div>
        <p>Algrow is the YouTube research Ideation runs on: outlier videos, the channels like yours, what’s breaking out in your niche. Get it, then come back with the key.</p>
        <a class="btn" href="${esc(ov.affiliate)}" target="_blank" rel="noopener">${icon('external', 16)}<span>Get Algrow</span></a>
        <p class="id-aff">Affiliate link — it costs you nothing extra and supports Frontier.</p>
      </div>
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
    btn.disabled = false;
    await loadOverview();
    if ((S.ov && S.ov.nexlev || {}).ok) ui.toast('NexLev connected', { kind: 'ok', description: 'Now add your channel.' });
  };
  const onMsg = e => { if (e.origin === location.origin && e.data && e.data.source === 'frontier-nexlev') finish(); };
  window.addEventListener('message', onMsg);
  iv = setInterval(() => { if (w.closed || Date.now() - t0 > 10 * 60e3) finish(); }, 1500);
}

function addFormHtml(id, big = false) {
  return `<form class="id-add${big ? ' big' : ''}" data-form="add" novalidate>
    <label class="sr-only" for="${id}">Your channel’s link</label>
    <div class="id-add-row">
      <span class="id-add-ic" aria-hidden="true">${icon('link', 16)}</span>
      <input id="${id}" class="input" name="link" type="url" inputmode="url" autocomplete="off" spellcheck="false" placeholder="youtube.com/@yourchannel — or any of its videos" required>
      <button type="submit" class="btn primary">${icon('plus', 16)}<span>Add channel</span></button>
    </div>
    <p class="field-hint id-add-err" hidden></p>
  </form>`;
}

function paintFirst() {
  const box = $('.id-first', V.root);
  const ov = S.ov;
  const sig = JSON.stringify([ov.hour, ov.daily]);
  if (V.sig.first === sig) return;
  V.sig.first = sig;
  box.innerHTML = `
    <div class="id-conn-hero">
      <span class="icon-tile accent">${icon('bulb', 20)}</span>
      <div>
        <h2 id="idFirstH">Add your first channel</h2>
        <p>Paste its link. The first ideas take a few minutes; after that new ones are waiting every morning${ov.daily ? ` from ${esc(hourText(ov.hour))}` : ''} while Frontier is running.</p>
      </div>
    </div>
    ${addFormHtml('idAddFirst', true)}
    <ul class="id-how">
      <li>${icon('chart', 16)}<span><b>Your hits and flops first</b> — what your flops share filters every idea.</span></li>
      <li>${icon('layers', 16)}<span><b>Formats × subjects</b> from the channels most like yours, ranked on the median, never one lucky video.</span></li>
      <li>${icon('globe', 16)}<span><b>In your channel’s language</b> — and the video comes out in it too.</span></li>
    </ul>`;
  setTimeout(() => { const i = $('#idAddFirst', V && V.root); if (i && !i.value) i.focus({ preventScroll: true }); }, 30);
}

function paintStrip() {
  const box = $('.id-strip', V.root);
  const chans = S.ov.channels || [];
  const sig = JSON.stringify([S.sel, chans.map(c => [c.id, c.title, c.avatar, c.lang, c.today, scanning(c), c.scan && c.scan.state])]);
  if (V.sig.strip === sig) return;
  V.sig.strip = sig;
  box.innerHTML = `<div class="id-strip-in" role="tablist" aria-label="Channels">${chans.map(c => `
    <button type="button" class="id-tab" role="tab" data-ch="${esc(c.id)}" aria-selected="${c.id === S.sel}" title="${esc(c.title)}">
      ${avatarHtml(c, 24)}<span class="id-tab-name">${esc(c.title)}</span>
      ${scanning(c) ? '<span class="spinner" aria-label="Reading the channel"></span>'
        : c.scan && c.scan.state === 'error' ? `<span class="id-dot err" aria-label="The last scan failed"></span>`
          : c.today ? `<span class="id-count mono" aria-label="${c.today} ideas today">${c.today}</span>` : ''}
    </button>`).join('')}
    <button type="button" class="id-tab add" data-act="add" aria-label="Add a channel">${icon('plus', 16)}<span>Add</span></button>
  </div>`;
  fixAvatars(box);
}

function scanLine(c) {
  const ov = S.ov;
  const st = c.scan || {};
  if (scanning(c)) return `<span class="status run"><i class="dot"></i>${esc(st.step || 'Reading the channel')}…</span><span class="subtle">a few minutes</span>`;
  if (st.state === 'error') return `<span class="status err"><i class="dot"></i>The last scan failed</span>`;
  const last = c.last_scan || {};
  const parts = [];
  if (last.at) parts.push(`Ideas ${esc(fmt.ago(last.at))}`);
  if (c.daily !== false && ov.daily) parts.push(last.date === ov.today ? `next tomorrow at ${esc(hourText(ov.hour))}` : `next today at ${esc(hourText(ov.hour))} or later`);
  else parts.push('daily ideas off');
  return `<span class="subtle">${parts.join(' · ')}</span>`;
}

function paintChannel() {
  if (!V || V.kind !== 'main') return;
  const box = $('.id-chan', V.root);
  const c = chan(S.sel);
  if (!c) { box.innerHTML = ''; return; }
  const d = S.detail[c.id];
  const err = S.detailErr[c.id];
  const qsig = S.queue ? S.queue.jobs.map(j => `${j.slug}:${j.state}`).join(',') : '';
  const sig = JSON.stringify([c, d, err, S.showDismissed, [...S.open], qsig, (S.ov.languages || []).length]);
  if (V.sig.chan === sig) return;
  V.sig.chan = sig;
  const keepOpen = new Set(S.open);
  const st = c.scan || {};
  const langOpts = langOptions(c);
  box.innerHTML = `
    <section class="card id-head" aria-label="${esc(c.title)}">
      <div class="id-head-main">
        ${avatarHtml(c, 56)}
        <div class="id-head-text">
          <h2>${esc(c.title)}</h2>
          <p class="id-head-meta">
            ${c.handle ? `<a class="link-quiet" href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.handle)} ${icon('arrow-up-right', 12)}</a>` : `<a class="link-quiet" href="${esc(c.url)}" target="_blank" rel="noopener">YouTube ${icon('arrow-up-right', 12)}</a>`}
            ${c.subs != null ? `<span>${numK(c.subs)} subscribers</span>` : ''}
            ${c.videos != null ? `<span>${fmt.num(c.videos)} videos</span>` : ''}
            ${c.niche && c.niche.core_short ? `<span class="id-niche" data-tip="${esc(`${c.niche.core || c.niche.core_short}. Researched on English YouTube as: ${(c.niche.queries || []).join(', ')}`)}">${icon('globe', 12)}${esc(c.niche.core_short)}${c.niche.share ? ` · ${Math.round(c.niche.share * 100)} %` : ''}</span>` : ''}
          </p>
          <p class="id-head-scan" aria-live="polite">${scanLine(c)}</p>
        </div>
        <div class="id-head-acts">
          <button type="button" class="btn${scanning(c) ? ' loading' : ''}" data-act="scan" ${scanning(c) ? 'disabled' : ''} data-tip="Read the channel again and write new ideas now">${icon('bulb', 16)}<span>New ideas now</span></button>
          <button type="button" class="btn icon ghost" data-act="chan-menu" aria-label="More for this channel">${icon('more', 18)}</button>
        </div>
      </div>
      <div class="id-head-set">
        <label class="switch"><input type="checkbox" data-set="daily" ${c.daily !== false ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">New ideas every morning</span></label>
        <label class="id-set"><span>Ideas a day</span>
          <select class="select sm" data-set="ideas" aria-label="Ideas a day">${[5, 10, 15, 20].map(n => `<option value="${n}" ${+(c.ideas || 10) === n ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
        <label class="id-set"><span>Language</span>
          <select class="select sm" data-set="language" aria-label="Language of the ideas">${langOpts}</select></label>
      </div>
      <div class="id-head-more">
        <label class="field id-brief">
          <span class="field-label">Instructions for the ideas <span class="opt">— read first, like a prompt</span></span>
          <textarea data-set="brief" rows="2" maxlength="1500" placeholder="e.g. Only North Korea. More escape stories. Nothing about South Korean politics.">${esc(c.brief || '')}</textarea>
        </label>
        <div class="field id-links">
          <span class="field-label">Linked channels</span>
          <div class="chips">${linkChips(c)}<button type="button" class="chip" data-act="link">${icon('plus', 14)}<span>Link a channel</span></button></div>
          <span class="field-hint">The same niche in other languages — what blows up on one comes to the others.</span>
        </div>
      </div>
      ${st.state === 'error' ? `<div class="id-head-err">${callout('err', 'The last scan stopped', st.error || '', `${['auth', 'credits', 'daily_limit'].includes(st.kind) ? '<p class="fix"><a href="#/models?tab=keys">Check Algrow and NexLev in Models &amp; Keys</a> — either one can read the channel</p>' : ''}${(st.log_tail || []).length ? `<details class="id-log"><summary>Show the log</summary><pre>${esc((st.log_tail || []).join('\n'))}</pre></details>` : ''}`)}</div>` : ''}
    </section>
    <div class="id-days">${daysHtml(c, d, err)}</div>`;
  fixAvatars(box);
  S.open = keepOpen;
}

function linkChips(c) {
  return (c.links || []).map(id => {
    const o = chan(id);
    if (!o) return '';
    return `<span class="chip on">${avatarHtml(o, 18)}<span>${esc(o.title)} · ${esc(o.lang)}</span><button type="button" class="x" data-act="unlink" data-link="${esc(id)}" aria-label="Unlink ${esc(o.title)}">${icon('x', 12)}</button></span>`;
  }).join('');
}

function linkMenu(anchor) {
  const c = chan(S.sel);
  if (!c) return;
  const others = (S.ov.channels || []).filter(o => o.id !== c.id && !(c.links || []).includes(o.id));
  if (!others.length) {
    ui.toast('Add the channel in the other language first', { kind: 'info', description: 'Then link the two — when a video blows up on one, Ideation brings the idea to the other.', action: { label: 'Add a channel', fn: () => openAdd() } });
    return;
  }
  ui.menu(anchor, others.map(o => ({ label: `${o.title} · ${o.lang}`, icon: 'link', onClick: () => saveSetting(c.id, { links: [...(c.links || []), o.id] }) })));
}

function langOptions(c) {
  const langs = new Set((S.ov.languages || []).slice());
  if (c.lang) langs.add(c.lang);
  const auto = c.lang_auto;
  return `<option value="" ${auto ? 'selected' : ''}>Auto${auto && c.lang ? ` (${esc(c.lang)})` : ''}</option>`
    + [...langs].sort().map(l => `<option value="${esc(l)}" ${!auto && c.lang === l ? 'selected' : ''}>${esc(l)}</option>`).join('');
}

function daysHtml(c, d, err) {
  if (!d) {
    if (err) return callout('err', 'Couldn’t read this channel’s ideas', err);
    return ui.skeleton('row', 3).outerHTML;
  }
  const marks = d.marks || {};
  const runs = d.runs || [];
  const days = (d.days || []).filter(x => (x.ideas || []).length);
  if (!days.length) {
    if (scanning(c)) {
      return `<div class="card id-wait">${icon('bulb', 20)}<div><b>Writing the first ideas</b><p>Reading ${esc(c.title)}, the channels most like it and what’s breaking out — usually 2–5 minutes. You can leave this page.</p></div></div>`;
    }
    return ui.empty({ icon: 'bulb', title: 'No ideas yet', text: 'Press New ideas now — or wait for the morning.' }).outerHTML;
  }
  const today = S.ov.today;
  const out = [];
  days.forEach((day, k) => {
    const ideas = day.ideas || [];
    const visible = ideas.filter(i => S.showDismissed || ((marks[i.id] || {}).state !== 'dismissed'));
    const dismissed = ideas.length - ideas.filter(i => (marks[i.id] || {}).state !== 'dismissed').length;
    const first = k === 0;
    const open = first || S.open.has(day.date);
    const label = dayLabel(day.date, today);
    const head = `<span class="id-day-label">${esc(label)}</span><span class="badge mono">${ideas.length}</span>${day.language ? `<span class="badge outline">${esc(day.language)}</span>` : ''}`;
    const list = visible.length ? groupsHtml(c, visible, marks, runs) : '<p class="subtle id-none">Every idea of this day was dismissed.</p>';
    const readBox = first && day.read && (day.read.hits || day.read.flops) ? readHtml(day) : '';
    if (first) {
      out.push(`<section class="id-day" data-day="${esc(day.date)}">
        <div class="section-head">${head}<span class="spacer"></span>
          ${dismissed ? `<button type="button" class="btn sm ghost" data-act="toggle-dismissed">${S.showDismissed ? 'Hide' : 'Show'} dismissed (${dismissed})</button>` : ''}
        </div>
        ${readBox}${list}
      </section>`);
    } else {
      out.push(`<details class="id-day older" data-day="${esc(day.date)}" ${open ? 'open' : ''}>
        <summary class="section-head">${head}${icon('chevron-down', 16)}</summary>${list}
      </details>`);
    }
  });
  return out.join('');
}

/** similar ideas together: one block per group, the group with the strongest idea first */
function groupsHtml(c, ideas, marks, runs) {
  const groups = new Map();
  for (const it of ideas) {
    const g = String(it.group || '').trim() || 'More ideas';
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(it);
  }
  const best = list => Math.max(...list.map(i => (i.verdict === 'bet' ? 1000 : 0) + (+i.score || 0)));
  const ordered = [...groups.entries()].sort((a, b) => best(b[1]) - best(a[1]));
  if (ordered.length === 1) return `<div class="id-list">${ordered[0][1].map(i => ideaHtml(c, i, marks[i.id], runs)).join('')}</div>`;
  return ordered.map(([g, list]) => `<section class="id-group" aria-label="${esc(g)}">
      <div class="id-group-head"><span>${esc(g)}</span><span class="badge mono">${list.length}</span></div>
      <div class="id-list">${list.map(i => ideaHtml(c, i, marks[i.id], runs)).join('')}</div>
    </section>`).join('');
}

function readHtml(day) {
  const r = day.read || {};
  const st = day.stats || {};
  const filt = (r.filter || []).filter(Boolean);
  return `<details class="card id-read">
    <summary>${icon('chart', 16)}<span>How Frontier read the channel</span>
      <span class="subtle">${st.formats_untried != null ? `${st.formats_untried} untried formats · ${st.subjects_untried} untried subjects` : ''}${st.peer_channels ? ` · ${fmt.num(st.peer_channels)} similar channels` : ''}${st.source ? ` · through ${esc(String(st.source).split('+').map(s => s === 'nexlev' ? 'NexLev' : s === 'algrow' ? 'Algrow' : s).join(' + '))}` : ''}</span>${icon('chevron-down', 16)}</summary>
    <div class="id-read-body">
      ${st.thin ? callout('warn', 'Thin data', String(st.source || '').includes('algrow') ? 'Algrow holds little about the channels like this one yet, so today’s ideas lean on its own hits and what’s breaking out in the niche.' : 'Today’s research came from NexLev, which has no title-format or subject rows (those are Algrow’s), so the ideas lean on the channel’s own hits and what’s breaking out in the niche.') : ''}
      ${Object.keys(st.dropped || {}).length ? callout('info', 'A source took over', Object.entries(st.dropped).map(([k, v]) => `${k}: ${v}`).join(' · ')) : ''}
      ${st.core ? `<div><b>Core niche</b><p>${esc(st.core)}${st.core_share ? ` · about ${Math.round(st.core_share * 100)} % of the videos` : ''}. ${st.outliers ? `${plural(st.outliers, 'outlier')} to double down on.` : 'No outlier yet (2× the median).'}</p></div>` : ''}
      ${(st.queries || []).length ? `<div><b>Researched on English YouTube</b><p>${(st.queries || []).map(q => `“${esc(q)}”`).join(', ')}${(st.learned_from || []).length ? ` · formats from ${esc(st.learned_from.join(', '))}` : ''}</p></div>` : ''}
      ${r.hits ? `<div><b>What works</b><p>${esc(r.hits)}</p></div>` : ''}
      ${r.flops ? `<div><b>What flops</b><p>${esc(r.flops)}</p></div>` : ''}
      ${filt.length ? `<div><b>Every idea had to pass</b><ul>${filt.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}
    </div>
  </details>`;
}

function sideTip(label, s) {
  if (!s) return '';
  return `${label}: ${s.name} — median ${mult(s.median)} over ${s.videos} videos on ${s.channels} channels, ${s.hit_channels} made it work. Best example: “${s.ex_title}” (${s.ex_channel})`;
}

function ideaStatus(it, mk, runs) {
  if (!mk || mk.state !== 'made') return '';
  if (mk.where === 'cloud') {
    const r = runs.find(x => x.id === mk.run) || runs.find(x => x.idea === it.id);
    if (!r) return `<span class="status ok"><i class="dot"></i>Sent to the cloud</span>`;
    if (r.state === 'queued' || r.state === 'preparing') return `<span class="status run"><i class="dot"></i>Writing the script here</span>`;
    if (r.state === 'rendering') return `<span class="status run"><i class="dot"></i>Rendering in the cloud${r.started ? ` · ${esc(fmt.mins((Date.now() / 1000 - r.started) / 60))}` : ''}</span>`;
    if (r.state === 'done') return `<a class="status ok" href="#/cloud"><i class="dot"></i>Done · in Cloud Render</a>`;
    if (r.state === 'error') return `<button type="button" class="status err" data-act="run-log" data-run="${esc(r.id)}"><i class="dot"></i>Stopped · why?</button>`;
    return '';
  }
  if (mk.where === 'local') {
    const j = S.queue && S.queue.jobs.find(x => x.slug === mk.slug);
    if (j && j.state === 'running') return `<a class="status run" href="#/progress/${enc(mk.slug)}"><i class="dot"></i>Rendering here</a>`;
    if (j && j.state === 'queued') return `<a class="status queued" href="#/progress"><i class="dot"></i>In the queue</a>`;
    if (j && j.state === 'error') return `<a class="status err" href="#/progress/${enc(mk.slug)}"><i class="dot"></i>Stopped</a>`;
    if (j && j.state === 'done') return `<a class="status ok" href="#/projects/${enc(mk.slug)}"><i class="dot"></i>Done</a>`;
    return `<a class="status ok" href="#/projects"><i class="dot"></i>Made here</a>`;
  }
  return `<span class="status ok"><i class="dot"></i>Made</span>`;
}

function ideaHtml(c, it, mk, runs) {
  const state = (mk && mk.state) || 'new';
  const f = it.format, s = it.subject;
  const chips = [];
  chips.push(it.verdict === 'bet'
    ? `<span class="badge ok" data-tip="Ranked on the median of every attempt — what an average try gets">${icon('check', 12)}Bet</span>`
    : `<span class="badge warn" data-tip="${esc(it.source === 'other_niche' ? 'A title shape borrowed from another niche’s outlier — one video, not a proven row' : 'Most attempts at this sink (median under 1×) or it rests on one row — a swing, not a bet')}">Swing</span>`);
  if (f && f.own) chips.push(`<span class="badge outline id-row" data-tip="${esc(`Your own hit format: ${f.name} — median ${mult(f.median)} of your channel’s median over ${f.videos} of your videos. Best: “${f.ex_title}”`)}">${icon('star', 12)}<span>Your format ·</span><span class="mono">${mult(f.median)}</span><span>· ${plural(f.videos, 'video')}</span></span>`);
  else if (f) chips.push(`<span class="badge outline id-row" data-tip="${esc(sideTip('Format', f))}">${icon('type', 12)}<span class="mono">${mult(f.median)}</span><span>· ${plural(f.hit_channels, 'channel')}</span></span>`);
  if (s) chips.push(`<span class="badge outline id-row" data-tip="${esc(sideTip('Subject', s))}">${icon('tag', 12)}<span class="mono">${mult(s.median)}</span><span>· ${plural(s.hit_channels, 'channel')}</span></span>`);
  if (it.relation === 'different channels') chips.push(`<span class="badge outline" data-tip="The format and the subject worked for different creators — the strongest pairing">2 creators</span>`);
  else if (it.relation === 'same channel') chips.push(`<span class="badge outline" data-tip="Both rows lean on one creator’s formula — one strong signal, not two">1 creator</span>`);
  if (it.double_down) chips.push(`<span class="badge accent" data-tip="${esc(`Doubles down on your outlier “${it.double_down.title}” — ${mult(it.double_down.x)} your channel’s median`)}">${icon('zap', 12)}Double down · ${mult(it.double_down.x)}</span>`);
  if (it.linked) chips.push(`<span class="badge run" data-tip="${esc(`Blew up on ${it.linked.channel} (${it.linked.lang}): “${it.linked.title}” — ${mult(it.linked.x)} its median`)}">${icon('link', 12)}From ${esc(it.linked.channel)} · ${mult(it.linked.x)}</span>`);
  if (it.borrowed) chips.push(`<span class="badge accent" data-tip="${esc(`Title shape borrowed from “${it.borrowed.title}” (${it.borrowed.channel}, ${mult(it.borrowed.outlier)} its channel’s average)`)}">${icon('globe', 12)}Other niche</span>`);
  if (it.timely) chips.push(`<span class="badge outline" data-tip="${esc(`Niche outlier on English YouTube: “${it.timely.title}” (${it.timely.channel}) — ${mult(it.timely.outlier)} its channel’s average`)}">${icon('globe', 12)}Niche outlier · ${mult(it.timely.outlier)}</span>`);
  const status = ideaStatus(it, mk, runs);
  return `<article class="card id-idea${state === 'dismissed' ? ' dismissed' : ''}${state === 'made' ? ' made' : ''}" data-idea="${esc(it.id)}">
    <button type="button" class="id-idea-main" data-act="open" aria-label="Make a video: ${esc(it.title)}">
      <span class="id-idea-title">${esc(it.title)}</span>
      ${it.title_en ? `<span class="id-idea-en">${esc(it.title_en)}</span>` : ''}
      ${(it.why || it.survives) ? `<span class="id-idea-why"><b>Why it will work:</b> ${esc(it.why || it.survives)}</span>` : ''}
      ${it.story ? `<span class="id-idea-story">${esc(it.story)}</span>` : ''}
    </button>
    <div class="id-idea-foot">
      <div class="id-chips">${chips.join('')}</div>
      <div class="id-idea-acts">
        ${status}
        ${state !== 'made' ? `<button type="button" class="btn sm primary" data-act="open">${icon('play', 14)}<span>Make video</span></button>` : `<button type="button" class="btn sm" data-act="open">${icon('redo', 14)}<span>Again</span></button>`}
        <button type="button" class="btn icon sm ghost" data-act="save" aria-pressed="${state === 'saved'}" aria-label="${state === 'saved' ? 'Saved — unsave' : 'Save for later'}" data-tip="${state === 'saved' ? 'Saved' : 'Save for later'}">${icon(state === 'saved' ? 'star-fill' : 'star', 16)}</button>
        <button type="button" class="btn icon sm ghost" data-act="copy" aria-label="Copy the title" data-tip="Copy the title">${icon('copy', 16)}</button>
        <button type="button" class="btn icon sm ghost" data-act="${state === 'dismissed' ? 'undismiss' : 'dismiss'}" aria-label="${state === 'dismissed' ? 'Bring it back' : 'Not for me'}" data-tip="${state === 'dismissed' ? 'Bring it back' : 'Not for me'}">${icon(state === 'dismissed' ? 'undo' : 'x', 16)}</button>
      </div>
    </div>
  </article>`;
}

// ── finding things ────────────────────────────────────────────────────────────────────────────
function findIdea(cid, iid) {
  const d = S.detail[cid];
  for (const day of (d && d.days) || []) {
    const it = (day.ideas || []).find(i => i.id === iid);
    if (it) return it;
  }
  return null;
}

// ── actions ───────────────────────────────────────────────────────────────────────────────────
async function connectKey(form) {
  const btn = $('button[type=submit]', form);
  const key = String(new FormData(form).get('key') || '').trim();
  if (!key) { $('input', form).focus(); return; }
  btn.classList.add('loading'); btn.disabled = true;
  try {
    const r = await api('/api/ideation/key', { body: { key } });
    if (!r.ok) throw new ApiError(r.why || 'Algrow didn’t accept the key.', { status: 200, data: r });
    await api('/api/studio/settings', { body: { values: { ALGROW_API_KEY: key } } });
    ui.toast('Algrow connected', { kind: 'ok', description: r.plan ? `${r.plan[0].toUpperCase() + r.plan.slice(1)} plan — now add your channel.` : 'Now add your channel.' });
    await loadOverview();
  } catch (e) {
    ui.toast(e.message || 'Couldn’t check the key', { kind: 'err' });
  } finally {
    btn.classList.remove('loading'); btn.disabled = false;
  }
}

async function addChannel(link, form) {
  const btn = form ? $('button[type=submit]', form) : null;
  const errEl = form ? $('.id-add-err', form) : null;
  if (!link) { if (form) $('input', form).focus(); return false; }
  if (btn) { btn.classList.add('loading'); btn.disabled = true; }
  if (errEl) errEl.hidden = true;
  try {
    const r = await api('/api/ideation/channels', { body: { link } });
    const c = r.channel;
    await loadOverview();
    setSel(c.id);
    ui.toast(r.existed ? 'Already here' : `Reading ${c.title || 'the channel'}`, {
      kind: 'ok', description: r.existed ? '' : 'The first ideas take a few minutes — you can leave this page.',
    });
    return true;
  } catch (e) {
    const msg = e.message || 'Couldn’t add the channel';
    if (errEl) { errEl.textContent = msg; errEl.hidden = false; errEl.closest('form').classList.add('err'); }
    else ui.toast(msg, { kind: 'err' });
    return false;
  } finally {
    if (btn) { btn.classList.remove('loading'); btn.disabled = false; }
  }
}

function openAdd() {
  const body = h(`<div>${addFormHtml('idAddModal')}<p class="subtle id-add-note">Your own channel, or one you want to follow. Ideas come in its language.</p></div>`);
  const m = ui.modal({ title: 'Add a channel', body, size: 'sm', initialFocus: () => $('#idAddModal', body) });
  $('form', body).addEventListener('submit', async e => {
    e.preventDefault();
    const ok = await addChannel(String(new FormData(e.target).get('link') || '').trim(), e.target);
    if (ok) m.close();
  });
}

async function saveSetting(cid, patch) {   // → true when the server kept it
  try {
    const r = await api(`/api/ideation/channels/${enc(cid)}`, { method: 'PUT', body: JSON.stringify(patch), headers: { 'Content-Type': 'application/json' } });
    // a Frontier started before this page was updated answers 200 but has no idea what instructions or links are
    if (('brief' in patch || 'links' in patch) && !(r.channel && 'brief' in r.channel)) {
      ui.toast('Restart Frontier to save this', { kind: 'warn', description: 'The app that is running is older than this page — Models & Keys → Restart (when nothing is rendering).' });
      await loadOverview();
      return false;
    }
    await loadOverview();
    if ('language' in patch) {
      const c = chan(cid);
      ui.toast(`Ideas in ${c ? c.lang : patch.language || 'the channel’s language'} from the next scan`, {
        kind: 'ok', action: c && !scanning(c) ? { label: 'New ideas now', fn: () => scanNow(cid) } : null,
      });
    }
    return true;
  } catch (e) {
    ui.toast(e.message || 'Couldn’t save that', { kind: 'err' });
    V && (V.sig.chan = null);
    paintChannel();
    return false;
  }
}

async function scanNow(cid) {
  try {
    await api(`/api/ideation/channels/${enc(cid)}/scan`, { method: 'POST' });
    ui.toast('Writing new ideas', { kind: 'ok', description: 'A few minutes — they appear at the top.' });
  } catch (e) {
    ui.toast(e.message || 'Couldn’t start', { kind: 'err' });
  }
  await loadOverview();
  schedule();
}

async function mark(cid, iid, state, extra = {}) {
  const d = S.detail[cid];
  const prev = d && d.marks ? d.marks[iid] : undefined;
  if (d) {                                   // at once on the page; the server's answer follows
    d.marks = d.marks || {};
    if (state === 'new') delete d.marks[iid]; else d.marks[iid] = { ...(d.marks[iid] || {}), state, ...extra };
    paintChannel();
  }
  try {
    await api(`/api/ideation/channels/${enc(cid)}/mark`, { body: { idea: iid, state, ...extra } });
  } catch (e) {
    if (d) { if (prev) d.marks[iid] = prev; else delete d.marks[iid]; paintChannel(); }
    ui.toast(e.message || 'Couldn’t save that', { kind: 'err' });
  }
}

function chanMenu(anchor) {
  const c = chan(S.sel);
  if (!c) return;
  ui.menu(anchor, [
    { label: 'Open on YouTube', icon: 'external', onClick: () => window.open(c.url, '_blank', 'noopener') },
    { label: 'Copy every title of today', icon: 'copy', onClick: () => copyToday(c) },
    '-',
    { label: 'Stop following this channel', icon: 'trash', danger: true, onClick: () => removeChannel(c) },
  ]);
}

async function copyToday(c) {
  const d = S.detail[c.id];
  const day = d && (d.days || [])[0];
  const ideas = ((day && day.ideas) || []).filter(i => ((d.marks || {})[i.id] || {}).state !== 'dismissed');
  if (!ideas.length) { ui.toast('No ideas to copy yet', { kind: 'info' }); return; }
  await copyText(ideas.map(i => i.title).join('\n'));
  ui.toast(`Copied ${plural(ideas.length, 'title')}`, { kind: 'ok' });
}

async function removeChannel(c) {
  const ok = await ui.confirm({ title: `Stop following ${c.title}?`, text: 'No more daily ideas for it. Its ideas so far stay — add it again to see them.', ok: 'Stop following', danger: true });
  if (!ok) return;
  try {
    await api(`/api/ideation/channels/${enc(c.id)}`, { method: 'DELETE' });
    delete S.detail[c.id];
    if (S.sel === c.id) S.sel = '';
    await loadOverview();
  } catch (e) {
    ui.toast(e.message || 'Couldn’t remove it', { kind: 'err' });
  }
}

function runLog(cid, rid) {
  const d = S.detail[cid];
  const r = d && (d.runs || []).find(x => x.id === rid);
  if (!r) return;
  ui.modal({
    title: 'Why it stopped', subtitle: r.title, size: 'md',
    body: `${callout('err', '', r.error || 'It stopped before it finished.')}${(r.log_tail || []).length ? `<pre class="id-pre">${esc(r.log_tail.join('\n'))}</pre>` : ''}<p class="subtle" style="margin-top:12px">Make video again on the idea to retry — Ask Claude Code if it keeps stopping.</p>`,
  });
}

// ── make a video from an idea ─────────────────────────────────────────────────────────────────
/** a style's name for a menu: the short label, or the whole label when another style shares the short one
 *  (NORTH KOREA — PL / — DE / Czech NORTH KOREA all read "NORTH KOREA" otherwise) */
function styleText(c, all) {
  const short = x => String(x.label || x.name).split(' — ')[0];
  const s = short(c);
  return (all || []).filter(x => short(x) === s).length > 1 ? String(c.label || c.name) : s;
}

function styleOptions(chs, cur) {
  const groups = { production: [], avatar: [], '3d': [] };
  for (const c of chs) {
    const tabs = (c.tabs && c.tabs.length) ? c.tabs : [c.tab || 'production'];
    (groups[tabs.includes('production') ? 'production' : tabs[0]] || groups.production).push(c);
  }
  const lab = c => styleText(c, chs);
  const opt = (value, text) => `<option value="${esc(value)}" ${value === cur ? 'selected' : ''}>${esc(text)}</option>`;
  const ai = chs.find(c => c.name === AI_STYLE && c.auto_style);
  return (ai ? opt(`${AI_STYLE}|auto`, '✨ AI Style — a new look for every title') : '')
    + [['production', 'Frontier Production'], ['avatar', 'AI Avatar'], ['3d', 'Frontier 3D']].map(([k, label]) =>
      groups[k].length ? `<optgroup label="${esc(label)}">${groups[k].map(c => opt(c.name, lab(c))).join('')}</optgroup>` : '').join('');
}

function cloudBlock(style, chs) {
  const c = chs.find(x => x.name === style) || {};
  const f = c.features || {};
  const on = Array.isArray(f.on) ? f.on : [];
  if (((c.tabs || []).includes('3d') || c.tab === '3d') && (on.includes('threed') || c.tab === '3d')) return '3D renders on this computer’s graphics card — the cloud machines have none.';
  if (style === 'folio') return 'FOLIO draws every shot through the Claude Code signed in here.';
  return '';
}

async function openMake(cid, iid) {
  const c = chan(cid);
  const it = findIdea(cid, iid);
  if (!c || !it) return;
  let cat;
  try { cat = channelsCached() || await getChannels(); } catch (e) { ui.toast(e.message || 'Couldn’t load the styles', { kind: 'err' }); return; }
  const chs = (cat.channels || []).filter(x => !x.hidden);
  const farm = S.ov.farm || { ready: false, missing: [] };
  const defStyle = c.style ? (c.style === AI_STYLE && c.auto !== false ? `${AI_STYLE}|auto` : c.style)
    : (chs.some(x => x.name === AI_STYLE && x.auto_style) ? `${AI_STYLE}|auto` : (chs[0] && chs[0].name) || '');
  let where = ls.raw('fs.idea.where', 'cloud') === 'local' || !farm.ready ? 'local' : 'cloud';
  const saved = Math.round(+c.minutes);
  const minutes = saved >= 1 && saved <= 60 ? saved : 10;
  const custom = !LENS.includes(minutes);      // a saved length outside the chips comes back as Other
  const lang = it.language || c.lang || 'English';
  const langs = new Set(S.ov.languages || []); langs.add(lang);
  const f = it.format, s = it.subject;
  const why = [
    (it.why || it.survives) ? `<li>${icon('info', 14)}<span><b>Why it will work</b> <span class="subtle">${esc(it.why || it.survives)}</span></span></li>` : '',
    it.double_down ? `<li>${icon('zap', 14)}<span><b>Doubles down on your outlier</b> <span class="subtle">“${esc(it.double_down.title)}” — <span class="mono">${mult(it.double_down.x)}</span> your median</span></span></li>` : '',
    it.linked ? `<li>${icon('link', 14)}<span><b>Blew up on ${esc(it.linked.channel)}</b> <span class="subtle">(${esc(it.linked.lang)}) “${esc(it.linked.title)}” — <span class="mono">${mult(it.linked.x)}</span></span></span></li>` : '',
    f && f.own ? `<li>${icon('star', 14)}<span><b>Your hit format</b> ${esc(f.name)} <span class="subtle">— median <span class="mono">${mult(f.median)}</span> of your channel’s median over ${plural(f.videos, 'video')} · best <a class="link-quiet" href="${esc(f.ex_url)}" target="_blank" rel="noopener">${esc(f.ex_title)}</a></span></span></li>`
      : f ? `<li>${icon('type', 14)}<span><b>Format</b> ${esc(f.name)} <span class="subtle">— median <span class="mono">${mult(f.median)}</span> · ${plural(f.hit_channels, 'channel')} made it work · e.g. <a class="link-quiet" href="${esc(f.ex_url)}" target="_blank" rel="noopener">${esc(f.ex_title)}</a></span></span></li>` : '',
    s ? `<li>${icon('tag', 14)}<span><b>Subject</b> ${esc(s.name)} <span class="subtle">— median <span class="mono">${mult(s.median)}</span> · ${plural(s.hit_channels, 'channel')} · e.g. <a class="link-quiet" href="${esc(s.ex_url)}" target="_blank" rel="noopener">${esc(s.ex_title)}</a></span></span></li>` : '',
    it.borrowed ? `<li>${icon('globe', 14)}<span><b>Shape from another niche</b> <a class="link-quiet" href="https://www.youtube.com/watch?v=${esc(it.borrowed.id)}" target="_blank" rel="noopener">${esc(it.borrowed.title)}</a> <span class="subtle">— ${mult(it.borrowed.outlier)} its channel’s average</span></span></li>` : '',
  ].join('');
  const extra0 = it.story ? `The story: ${it.story}` : '';
  const body = h(`<form class="id-make" novalidate>
    <label class="field">
      <span class="field-label">Title</span>
      <input name="title" value="${esc(it.title)}" maxlength="140" required>
      ${it.title_en ? `<span class="field-hint">${esc(it.title_en)}</span>` : ''}
    </label>
    ${why ? `<ul class="id-why">${why}</ul>` : ''}
    <div class="field-row">
      <label class="field"><span class="field-label">Style</span><select name="style">${styleOptions(chs, defStyle)}</select></label>
      <label class="field"><span class="field-label">Language</span><select name="language">${[...langs].sort().map(l => `<option ${l === lang ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
    </div>
    <div class="field">
      <span class="field-label">Length</span>
      <div class="seg" role="radiogroup" aria-label="Length">${LENS.map(n => `<button type="button" role="radio" data-min="${n}" aria-pressed="${n === minutes}" aria-checked="${n === minutes}">${n} min</button>`).join('')}<label class="id-len-other${custom ? ' on' : ''}">Other <input type="number" min="1" max="60" step="1" value="${custom ? minutes : 15}" aria-label="Other length in minutes, 1 to 60"> min</label></div>
    </div>
    <div class="field">
      <label class="field-label" for="idMakeExtra">Extra instructions <span class="opt">— the script writer reads this like a prompt</span></label>
      <textarea id="idMakeExtra" name="extra" rows="4" maxlength="4000" placeholder="Tone, a point to make, what to leave out…">${esc(extra0)}</textarea>
    </div>
    <div class="id-make-opts">
      <label class="switch"><input type="checkbox" name="thumb" checked><span class="sw-track"></span><span class="sw-label">Thumbnails</span></label>
    </div>
    <div class="field">
      <span class="field-label">Where it renders</span>
      <div class="id-where" role="radiogroup" aria-label="Where it renders">
        <button type="button" class="id-where-opt" role="radio" data-where="cloud" aria-checked="${where === 'cloud'}" ${farm.ready ? '' : 'aria-disabled="true"'}>
          ${icon('cloud', 18)}<span><b>Cloud render</b><small>${farm.ready ? 'Script and voice here, then a rented machine renders it and switches itself off. Close the laptop.' : 'Not set up yet — Cloud Render shows the steps.'}</small></span>
        </button>
        <button type="button" class="id-where-opt" role="radio" data-where="local" aria-checked="${where === 'local'}">
          ${icon('monitor', 18)}<span><b>This computer</b><small>Joins the queue here, like a video from Home. Keep the computer on.</small></span>
        </button>
      </div>
      <p class="field-hint id-where-note" hidden></p>
    </div>
  </form>`);
  const foot = h(`<div style="display:contents">
    ${farm.ready ? '' : '<a class="btn ghost left" href="#/cloud">Set up cloud render</a>'}
    <button type="button" class="btn" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="go">${icon('rocket', 16)}<span class="go-label"></span></button>
  </div>`);
  let refs = null;
  const m = ui.modal({ title: 'Make this video', subtitle: `${c.title} · ideas in ${lang}`, body, footer: foot, size: 'lg', className: 'id-make-modal', initialFocus: () => $('[data-a=go]', foot),
    onClose: () => refs && refs.destroy() });
  const form = body;                         // the body IS the form
  refs = attachRefs(form.elements.extra);    // "@" styles, YouTube links and photos (composer/refs.js)
  let mins = minutes;
  const sync = () => {
    const style = String(form.elements.style.value || '').split('|')[0];
    const block = cloudBlock(style, chs);
    const cloudOk = farm.ready && !block;
    if (where === 'cloud' && !cloudOk) where = 'local';
    for (const b of $$('.id-where-opt', body)) {
      const on = b.dataset.where === where;
      b.setAttribute('aria-checked', String(on));
      b.classList.toggle('on', on);
      if (b.dataset.where === 'cloud') b.setAttribute('aria-disabled', String(!cloudOk));
    }
    const note = $('.id-where-note', body);
    note.hidden = !block;
    note.textContent = block ? `${block} This one renders on this computer.` : '';
    $('.go-label', foot).textContent = where === 'cloud' ? 'Render in the cloud' : 'Make it here';
  };
  const other = $('.id-len-other', body), otherIn = $('input', other);
  let lenOther = custom;
  const pickLen = n => {                       // n = a chip's minutes; null = Other (go() reads the number)
    lenOther = n == null;
    if (!lenOther) mins = n;
    $$('.seg [data-min]', body).forEach(x => { const on = +x.dataset.min === n; x.setAttribute('aria-pressed', String(on)); x.setAttribute('aria-checked', String(on)); });
    other.classList.toggle('on', lenOther);
  };
  $$('.seg [data-min]', body).forEach(b => b.addEventListener('click', () => pickLen(+b.dataset.min)));
  other.addEventListener('click', () => pickLen(null));
  otherIn.addEventListener('input', () => pickLen(null));
  otherIn.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); otherIn.blur(); } });   // Enter takes the number, it doesn't start the video
  // a second typed field switches off the browser's Enter-to-submit, so the title's Enter (make the video) is wired by hand
  form.elements.title.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); go(); } });
  $$('.id-where-opt', body).forEach(b => b.addEventListener('click', () => {
    if (b.getAttribute('aria-disabled') === 'true') {
      if (b.dataset.where === 'cloud' && !farm.ready) ui.toast('Cloud render isn’t set up yet', { kind: 'info', description: 'Cloud Render walks you through it.', action: { label: 'Open Cloud Render', fn: () => { m.close(); router.go('/cloud'); } } });
      return;
    }
    where = b.dataset.where;
    ls.setRaw('fs.idea.where', where);
    sync();
  }));
  form.elements.style.addEventListener('change', sync);
  form.addEventListener('submit', e => { e.preventDefault(); go(); });
  $('[data-a=cancel]', foot).addEventListener('click', () => m.close());
  const goBtn = $('[data-a=go]', foot);
  goBtn.addEventListener('click', () => go());
  sync();

  async function go() {
    if (goBtn.disabled) return;                  // already starting (a second Enter)
    const title = String(form.elements.title.value || '').replace(/\s+/g, ' ').trim();
    if (title.length < 4) { form.elements.title.focus(); return; }
    if (lenOther) {
      const v = Math.round(+otherIn.value);
      if (!(v >= 1 && v <= 60)) { otherIn.focus(); otherIn.select(); ui.toast('Type a length from 1 to 60 minutes', { kind: 'info' }); return; }
      mins = v;
    }
    const [style, autoTag] = String(form.elements.style.value || '').split('|');
    const row = chs.find(x => x.name === style) || {};
    const auto = row.auto_style ? autoTag === 'auto' : undefined;
    const language = String(form.elements.language.value || '');
    const extra = String(form.elements.extra.value || '').trim();
    const thumb = !!form.elements.thumb.checked;
    goBtn.classList.add('loading'); goBtn.disabled = true;
    try {
      if (where === 'cloud') {
        await api('/api/ideation/make', { body: { channel: cid, idea: iid, title, style, auto_style: auto === undefined ? null : auto, minutes: mins, extra, language, thumb } });
        ui.toast('On its way to the cloud', { kind: 'ok', description: 'The script and the voice are written here first (a few minutes), then a machine renders it.' });
      } else {
        const p = { title, style, minutes: mins, steps: STEPS.concat(thumb ? ['thumbnail'] : []), extra, language, burn_subs: true, thumb_count: 2, desc: true, chapters: 8, sources: 0 };
        if (auto !== undefined) p.auto_style = auto;
        const r = await api('/api/run', { body: p });
        const q = (r.queued || [])[0];
        if (q) await mark(cid, iid, 'made', { where: 'local', slug: q.slug, title });
        poll.now();
        ui.toast('Added to the queue on this computer', { kind: 'ok', action: q ? { label: 'Watch it', fn: () => router.go(`/progress/${q.slug}`) } : null });
      }
      // remember the channel's last choices for the next idea
      const patch = { style, minutes: mins };
      if (auto !== undefined) patch.auto = auto;
      api(`/api/ideation/channels/${enc(cid)}`, { method: 'PUT', body: JSON.stringify(patch), headers: { 'Content-Type': 'application/json' } }).catch(() => {});
      m.close();
      await loadDetail(cid);
      loadOverview();
    } catch (e) {
      const need = e && e.data && e.data.need;
      ui.toast(e.message || 'Couldn’t start it', { kind: 'err', action: need === 'farm' ? { label: 'Open Cloud Render', fn: () => router.go('/cloud') } : null });
    } finally {
      goBtn.classList.remove('loading'); goBtn.disabled = false;
    }
  }
}

// ── events ────────────────────────────────────────────────────────────────────────────────────
function onClick(e) {
  const t = e.target.closest('[data-act], [data-ch]');
  if (!t || !V || !V.root.contains(t)) return;
  if (t.dataset.ch && !t.dataset.act) { if (t.dataset.ch !== S.sel) setSel(t.dataset.ch); return; }
  const act = t.dataset.act;
  const card = t.closest('[data-idea]');
  const iid = card ? card.dataset.idea : '';
  const cid = S.sel;
  switch (act) {
    case 'add': openAdd(); break;
    case 'nexlev-connect': connectNexlev(t); break;
    case 'scan': scanNow(cid); break;
    case 'chan-menu': chanMenu(t); break;
    case 'toggle-dismissed': S.showDismissed = !S.showDismissed; paintChannel(); break;
    case 'open': openMake(cid, iid); break;
    case 'save': {
      const cur = ((S.detail[cid] || {}).marks || {})[iid];
      mark(cid, iid, cur && cur.state === 'saved' ? 'new' : 'saved');
      break;
    }
    case 'dismiss': {
      mark(cid, iid, 'dismissed');
      ui.toast('Dismissed', { kind: 'info', action: { label: 'Undo', fn: () => mark(cid, iid, 'new') } });
      break;
    }
    case 'undismiss': mark(cid, iid, 'new'); break;
    case 'copy': {
      const it = findIdea(cid, iid);
      if (it) copyText(it.title).then(() => ui.toast('Title copied', { kind: 'ok' }));
      break;
    }
    case 'run-log': runLog(cid, t.dataset.run); break;
    case 'link': linkMenu(t); break;
    case 'unlink': { const c = chan(cid); if (c) saveSetting(cid, { links: (c.links || []).filter(x => x !== t.dataset.link) }); break; }
    default: break;
  }
}

function onChange(e) {
  const t = e.target.closest('[data-set]');
  if (!t || !V || !V.root.contains(t)) return;
  const cid = S.sel;
  if (!cid) return;
  if (t.dataset.set === 'daily') saveSetting(cid, { daily: !!t.checked });
  else if (t.dataset.set === 'ideas') saveSetting(cid, { ideas: +t.value });
  else if (t.dataset.set === 'language') saveSetting(cid, { language: t.value });
  else if (t.dataset.set === 'brief') saveSetting(cid, { brief: t.value }).then(ok => { if (ok) ui.toast('Instructions saved — the next ideas follow them', { kind: 'ok' }); });
}

function onSubmit(e) {
  const f = e.target.closest('form[data-form]');
  if (!f || !V || !V.root.contains(f)) return;
  e.preventDefault();
  if (f.dataset.form === 'key') connectKey(f);
  else if (f.dataset.form === 'add') addChannel(String(new FormData(f).get('link') || '').trim(), f);
}

function onToggle(e) {
  const d = e.target;
  if (!d || !d.matches || !d.matches('details.id-day')) return;
  const day = d.dataset.day;
  if (d.open) S.open.add(day); else S.open.delete(day);
}

export default {
  id: 'ideation',
  title: 'Ideation',
  icon: 'bulb',
  render(root) {
    root.innerHTML = `<div class="page idea-page">
      <header class="page-head">
        <div class="ph-icon">${icon('bulb', 20)}</div>
        <div class="ph-text"><h1>Ideation</h1><p>New titles for your channels every morning — doubling down on your outliers, with what is breaking out in your niche on English YouTube. In each channel’s own language, with why every idea should work, one click from a video.</p></div>
        <div class="ph-actions">
          <span class="id-head-status"></span>
          <button type="button" class="btn" data-act="add" hidden>${icon('plus', 16)}<span>Add a channel</span></button>
        </div>
      </header>
      <div class="id-body"></div>
    </div>`;
    V = { root, kind: null, sig: {}, t: 0, offs: [] };
    paint();
    V.offs.push(bus.on('queue', q => { S.queue = q; if (V) paintChannel(); }));
    S.queue = poll.last();
    root.addEventListener('click', onClick);
    root.addEventListener('change', onChange);
    root.addEventListener('submit', onSubmit);
    root.addEventListener('toggle', onToggle, true);
    const vis = () => { if (!document.hidden && V) { loadOverview(); schedule(); } };
    document.addEventListener('visibilitychange', vis);
    loadOverview().then(() => { if (S.sel) loadDetail(S.sel); });
    schedule();
    if (!channelsCached()) getChannels().catch(() => {});
    return () => {
      if (!V) return;
      clearTimeout(V.t);
      V.offs.forEach(off => off());
      document.removeEventListener('visibilitychange', vis);
      root.removeEventListener('click', onClick);
      root.removeEventListener('change', onChange);
      root.removeEventListener('submit', onSubmit);
      root.removeEventListener('toggle', onToggle, true);
      V = null;
    };
  },
};
