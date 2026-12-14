// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/desk.js — Upload desk (#/desk)
// A page for the person who uploads your videos, in your own Cloudflare: every finished video lands there with its
// thumbnails, title, description with chapters, tags and settings; they upload it BY HAND in YouTube Studio and tick
// it off; the files are deleted a day later. Frontier never uploads by itself — Google closes whole accounts for
// automated uploads (Robin 2026-10-15).
// Not connected: what it is, why a person, the three steps to connect (account + R2, the key, paste).
// Connected: the uploader's link, how to hire one, this computer's queue + the desk, the settings.
// openSendModal(job) — "Send to the upload desk" for one finished video (All Projects uses it too).
// Backend: updesk_api.py (/api/updesk…) → updesk.py; the uploader's page is updesk/worker.js.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, api, router, ui, fmt, icon, copyText } from '../core.js';
import { getJobs } from '../data.js';

const API = '/api/updesk';
const enc = encodeURIComponent;
const KEEP_LABEL = { 6: '6 hours', 24: '1 day', 72: '3 days', 168: '1 week' };
const WHEN = [
  { id: 'schedule', label: 'Schedule' },
  { id: 'now', label: 'Public at once' },
  { id: 'unlisted', label: 'Unlisted' },
  { id: 'private', label: 'Private' },
];
const JOB_POST = `YouTube upload assistant — about 10 minutes a video

I run YouTube channels and need someone reliable to upload my finished videos by hand, every day.

What you do:
• Open my upload page (one link). Each video waits there with its file, thumbnails, title, description, tags and settings — all prepared, no editing.
• Download it, upload it in YouTube Studio on the channel shown, copy-paste the details, schedule it as the page says.
• Paste the video link back and tick it done.

What you need:
• Your own Google account — I add you to my channels as an Editor (no passwords shared).
• A computer with a stable internet connection (videos are 1–3 GB).
• Care with details, and time every day at about the same hour.

Please tell me your time zone, when you can upload each day, and whether you have uploaded on YouTube Studio before.`;

let _status = null;                                  // the last /api/updesk status (the send window reads it)

function stateChip(r) {
  const pct = r.pct != null && r.state === 'sending' ? ` ${r.pct}%` : '';
  return ({
    waiting: `<span class="status queued"><i class="dot"></i>Waiting for the video</span>`,
    sending: `<span class="status run"><i class="dot"></i>Sending${pct}</span>`,
    on_desk: `<span class="status warn"><i class="dot"></i>On the desk</span>`,
    uploaded: `<span class="status ok"><i class="dot"></i>Uploaded</span>`,
    cleared: `<span class="status ok"><i class="dot"></i>Uploaded · files deleted</span>`,
    gone: `<span class="status queued"><i class="dot"></i>Done</span>`,
    error: `<span class="status err"><i class="dot"></i>Failed</span>`,
  })[r.state] || `<span class="status queued"><i class="dot"></i>${esc(r.state || '')}</span>`;
}

function chanHtml(c) {
  c = c || {};
  const p = String(c.picture || '');
  const img = /^https:\/\//.test(p) ? `<img src="${esc(p)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : icon('user', 12);
  return c.name ? `<span class="dk-chan"><span class="dk-av">${img}</span>${esc(c.name)}</span>` : '<span class="dk-chan subtle">No channel named</span>';
}

function rowHtml(r) {
  const thumb = r.thumb ? `<img src="${esc(r.thumb)}" alt="" loading="lazy">` : `<span class="dk-th-ph">${icon('film', 18)}</span>`;
  const when = r.state === 'uploaded' || r.state === 'cleared' || r.state === 'gone'
    ? (r.uploaded_at ? `uploaded ${fmt.ago(r.uploaded_at)}` : '')
    : r.state === 'on_desk' ? (r.sent_at ? `on the desk ${fmt.ago(r.sent_at)}` : 'on the desk') : (r.created ? `added ${fmt.ago(r.created)}` : '');
  const link = r.youtube_url ? `<a class="link" href="${esc(r.youtube_url)}" target="_blank" rel="noopener">${esc(r.youtube_url.replace(/^https:\/\//, ''))}</a>` : '';
  return `<div class="dk-row" data-id="${esc(r.id)}"${r.elsewhere ? ' data-else="1"' : ''}>
    <span class="dk-th">${thumb}</span>
    <div class="dk-txt"><b class="truncate">${esc(r.title || r.slug || 'Video')}</b>
      <small>${chanHtml(r.channel)}${r.publish && !['uploaded', 'cleared', 'gone'].includes(r.state) ? `<span>${esc(r.publish)}</span>` : ''}${when ? `<span>${esc(when)}</span>` : ''}${r.elsewhere ? '<span>sent from another computer</span>' : ''}${link}</small>
      ${r.state === 'sending' && r.pct != null ? `<span class="progress dk-prog" style="--p:${(r.pct / 100).toFixed(2)}"><i></i></span>` : ''}
      ${r.state === 'error' && r.error ? `<p class="dk-rerr">${icon('alert-circle', 13)}<span>${esc(r.error)}</span></p>` : ''}
      ${r.state === 'waiting' && r.error ? `<p class="dk-rerr soft">${icon('refresh', 13)}<span>${esc(r.error)}</span></p>` : ''}</div>
    <div class="dk-state">${stateChip(r)}</div>
    <div class="dk-acts">${r.state === 'error' ? `<button type="button" class="btn sm" data-a="retry">${icon('refresh', 14)}<span>Retry</span></button>` : ''}
      <button type="button" class="btn icon ghost sm" data-a="more" aria-label="More for ${esc(r.title || 'this video')}" aria-haspopup="menu">${icon('more', 18)}</button></div>
  </div>`;
}

const ALSO = `<div class="dk-also">
  <a class="dk-also-i" href="#/workflows">${icon('workflow', 16)}<span><b>Every day, by itself</b><small>In a workflow, put “Send to the upload desk” after “Make the video”</small></span></a>
  <a class="dk-also-i" href="#/translate">${icon('globe', 16)}<span><b>Translate a channel</b><small>Launch → “Send each video to my upload desk”</small></span></a>
  <a class="dk-also-i" href="#/projects">${icon('folder', 16)}<span><b>Any finished video</b><small>All Projects → a video → Send to the upload desk</small></span></a>
</div>`;

// ── not connected ─────────────────────────────────────────────────────────────────────────────

function connectHtml(st) {
  return `<header class="page-head">
      <div class="ph-icon">${icon('upload', 20)}</div>
      <div class="ph-text"><h1>Upload desk</h1><p>A page for the person who uploads your videos. Every finished video lands there with its thumbnails, title, description with chapters, tags and settings — they upload it by hand in YouTube Studio and tick it off. The files delete themselves a day later.</p></div>
    </header>
    <ol class="dk-flow">
      <li>${icon('film', 18)}<b>Frontier makes the video</b><small>By hand or every morning in a workflow</small></li>
      <li>${icon('upload', 18)}<b>It lands on your desk</b><small>Video, thumbnails, title, description, tags, when it goes live</small></li>
      <li>${icon('users', 18)}<b>Your uploader puts it on YouTube</b><small>By hand, in YouTube Studio, from their own browser</small></li>
      <li>${icon('check-circle', 18)}<b>Ticked off</b><small>You see the link here; the files go a day later</small></li>
    </ol>
    <section class="card dk-why">${icon('shield', 18)}<div><b>Why a person, not a bot</b><p>Google closes whole accounts — every channel on them — for automated uploads. A person who uploads by hand as an Editor of your channel is the safe way, and it costs a few minutes a video.</p></div></section>
    <section class="card dk-connect">
      <div class="card-head"><span class="card-title">Connect your Cloudflare</span><span class="badge">2 minutes · free</span></div>
      <ol class="dk-steps">
        <li><span class="dk-n">1</span><div><b>A Cloudflare account with R2 switched on</b>
          <p class="subtle">The desk lives in your own account — your videos never pass through anyone else’s server. R2 storage is free up to 10 GB and downloads are free; Cloudflare asks for a card once.</p>
          <div class="dk-btns"><a class="btn sm" href="${esc(st.signup_url)}" target="_blank" rel="noopener">${icon('external', 14)}<span>Create an account</span></a>
            <a class="btn sm" href="${esc(st.r2_url)}" target="_blank" rel="noopener">${icon('external', 14)}<span>Switch on R2</span></a></div></div></li>
        <li><span class="dk-n">2</span><div><b>Make a key for Frontier</b>
          <p class="subtle">The button opens Cloudflare with the three permissions already filled in. Press <b>Continue to summary</b>, then <b>Create Token</b>, and copy the token it shows.</p>
          <div class="dk-btns"><a class="btn sm" href="${esc(st.token_url)}" target="_blank" rel="noopener">${icon('key', 14)}<span>Create the key</span></a></div></div></li>
        <li><span class="dk-n">3</span><div><b>Paste it here</b>
          <div class="dk-paste"><input class="input dk-token" type="password" placeholder="Paste the API token" autocomplete="off" spellcheck="false" aria-label="Cloudflare API token">
            <button type="button" class="btn primary" data-a="connect">${icon('link', 15)}<span>Connect</span></button></div>
          <div class="dk-accounts" hidden></div>
          <ul class="dk-said" hidden></ul>
          <p class="dk-cerr" role="alert" hidden></p>
          <p class="subtle dk-fine">Frontier keeps the key on this computer only. It makes one storage bucket and one small page, both called frontier-upload-desk, and touches nothing else in your account.</p></div></li>
      </ol>
    </section>
    ${ALSO}`;
}

function wireConnect(page, reload) {
  const go = async (account = '', fresh = false) => {
    const tok = ($('.dk-token', page).value || '').trim();
    const err = $('.dk-cerr', page), said = $('.dk-said', page), accs = $('.dk-accounts', page);
    if (!tok) { ui.toast('Paste the key first', { kind: 'warn' }); $('.dk-token', page).focus(); return; }
    const b = $('[data-a=connect]', page);
    b.classList.add('loading'); b.disabled = true; err.hidden = true;
    said.hidden = false;
    said.innerHTML = `<li class="run">${icon('refresh', 13)}<span>Setting up your desk — about half a minute…</span></li>`;
    try {
      const d = await api(`${API}/connect`, { body: { token: tok, account, fresh } });
      said.innerHTML = (d.said || []).map(s => `<li>${icon('check', 13)}<span>${esc(s)}</span></li>`).join('');
      ui.toast('Your upload desk is ready', { kind: 'ok', description: d.status && d.status.online ? 'Copy the link for your uploader.' : 'It is starting up — the link works in a minute or two.' });
      reload(true);
    } catch (e) {
      const data = (e && e.data) || {};
      said.innerHTML = (data.said || []).map(s => `<li>${icon('check', 13)}<span>${esc(s)}</span></li>`).join('');
      said.hidden = !(data.said || []).length;
      if (data.need === 'join') {
        err.hidden = false;
        err.innerHTML = `${icon('alert-circle', 14)}<span>${esc(e.message)} <button type="button" class="link dk-inline" data-a="fresh">Make a new desk</button></span>`;
      } else if ((data.accounts || []).length) {
        accs.hidden = false;
        accs.innerHTML = `<p class="subtle">${esc(e.message)}</p>${data.accounts.map(a => `<button type="button" class="btn sm" data-acc="${esc(a.id)}">${icon('cloud', 14)}<span>${esc(a.name)}</span></button>`).join('')}`;
      } else {
        err.hidden = false;
        err.innerHTML = `${icon('alert-circle', 14)}<span>${esc(e.message)}${data.need === 'r2' ? ` <a class="link" href="${esc((_status || {}).r2_url || '#')}" target="_blank" rel="noopener">Switch on R2</a>` : ''}</span>`;
      }
    } finally { b.classList.remove('loading'); b.disabled = false; }
  };
  page.addEventListener('click', async e => {
    if (e.target.closest('[data-a=connect]')) go();
    const acc = e.target.closest('[data-acc]');
    if (acc) go(acc.dataset.acc);
    if (e.target.closest('[data-a=fresh]') && (await ui.confirm({ title: 'Make a new desk?', text: 'The desk in your Cloudflare is set up again with new keys: the link your uploader has stops working (send them the new one), and Frontier on your other computers has to connect again.', ok: 'Make a new desk', danger: true }))) go('', true);
  });
  page.addEventListener('keydown', e => { if (e.target.closest('.dk-token') && e.key === 'Enter') { e.preventDefault(); go(); } });
}

// ── connected ─────────────────────────────────────────────────────────────────────────────────

function deskHtml(st) {
  const keep = +st.keep_hours || 24;
  return `<header class="page-head">
      <div class="ph-icon">${icon('upload', 20)}</div>
      <div class="ph-text"><h1>Upload desk</h1><p>Your uploader’s page: every video sent here waits with its thumbnails, title, description, tags and settings until they upload it by hand and tick it off.</p></div>
      <div class="ph-actions"><a class="btn dk-open" href="${esc(st.va_link)}" target="_blank" rel="noopener">${icon('external', 15)}<span>Open the desk</span></a>
        <button type="button" class="btn primary" data-a="send">${icon('send', 15)}<span>Send a video</span></button></div>
    </header>
    <div class="dk-top">
      <section class="card dk-card">
        <div class="card-head">${icon('link', 16)}<span class="card-title">Your uploader’s link</span><span class="spacer"></span><span class="dk-online"></span></div>
        <div class="dk-link"><code class="truncate dk-va"></code><button type="button" class="btn sm" data-a="copy-link">${icon('copy', 14)}<span>Copy</span></button></div>
        <p class="subtle">Send it to the person who uploads your videos — it opens their desk on any computer. Anyone with this link can see and download what is on the desk; <button type="button" class="link-quiet dk-inline" data-a="new-link">make a new link</button> and the old one stops working at once.</p>
      </section>
      <section class="card dk-card">
        <div class="card-head">${icon('users', 16)}<span class="card-title">Hire an uploader</span></div>
        <ol class="dk-hire">
          <li>Post the job on OnlineJobs.ph, Upwork or Fiverr — <button type="button" class="link dk-inline" data-a="copy-job">copy a ready job post</button>.</li>
          <li>Let them in without your password: YouTube Studio → <b>Settings</b> → <b>Permissions</b> → <b>Invite</b> → their Gmail → <b>Editor</b>. Once per channel.</li>
          <li>Send them the link. The desk walks them through every video, step by step.</li>
        </ol>
      </section>
    </div>
    <div class="dk-lists"></div>
    <div class="section-head"><h2>Settings</h2></div>
    <section class="card dk-settings">
      <div class="field"><span class="field-label">Delete the files after the tick</span>
        <div class="seg dk-keep" role="group" aria-label="Keep the files">${(st.keep_choices || [6, 24, 72, 168]).map(k => `<button type="button" data-keep="${k}" aria-pressed="${k === keep}">${esc(KEEP_LABEL[k] || k + ' h')}</button>`).join('')}</div>
        <span class="field-hint">The video stays downloadable this long after your uploader ticks it — in case something needs fixing. Storage is free up to 10 GB.</span></div>
      <div class="field"><label class="field-label" for="dk-name">Name on the desk <span class="opt">optional</span></label>
        <input id="dk-name" class="input dk-name" maxlength="80" placeholder="e.g. Robin’s channels" value="${esc(st.desk_name || '')}"></div>
      <div class="field"><label class="field-label" for="dk-notes">Notes for your uploader <span class="opt">shown at the top of the desk</span></label>
        <textarea id="dk-notes" class="textarea dk-notes" rows="3" maxlength="4000" placeholder="e.g. Upload before 16:00 my time. Add every Korea video to the playlist “North Korea”.">${esc(st.notes || '')}</textarea></div>
      <div class="dk-set-foot"><button type="button" class="btn sm primary" data-a="save">${icon('check', 14)}<span>Save</span></button>
        <span class="spacer"></span><span class="subtle dk-acct"></span>
        <button type="button" class="btn ghost sm" data-a="disconnect">${icon('x', 14)}<span>Disconnect</span></button></div>
    </section>
    ${ALSO}`;
}

function listsHtml(d) {
  const rows = [...(d.rows || []), ...(d.others || [])];
  if (!rows.length) return '';
  const group = (title, hint, list) => list.length ? `<div class="section-head"><h2>${esc(title)} <span class="count mono">${list.length}</span></h2><span class="spacer"></span>${hint}</div>
    <div class="card dk-list">${list.map(rowHtml).join('')}</div>` : '';
  const desk = rows.filter(r => r.state === 'on_desk');
  const way = rows.filter(r => ['waiting', 'sending', 'error'].includes(r.state));
  const done = rows.filter(r => ['uploaded', 'cleared', 'gone'].includes(r.state))
    .sort((a, b) => (+b.uploaded_at || 0) - (+a.uploaded_at || 0)).slice(0, 30);
  return group('For your uploader', '<button type="button" class="btn ghost sm" data-a="sync">' + icon('refresh', 14) + '<span>Check now</span></button>', desk)
    + group('On their way', '', way)
    + group('Uploaded', '', done);
}

// ── send one video ────────────────────────────────────────────────────────────────────────────

/** openSendModal(job?) — the window that sends one finished video to the desk. job: a library row (All Projects). */
export async function openSendModal(job = null, { onSent } = {}) {
  let st;
  try { st = await api(API); } catch (e) { ui.toast(e.message, { kind: 'err' }); return; }
  _status = st.status;
  if (!st.status.connected) {
    ui.toast('Set up your upload desk first', { kind: 'info', description: 'Two minutes: your Cloudflare and one key.' });
    router.go('/desk');
    return;
  }
  const chans = st.channels || [];
  const body = h('<div class="dk-send"></div>');
  const foot = h(`<div class="dk-send-foot"><span class="spacer"></span><button type="button" class="btn ghost" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="go" disabled>${icon('send', 15)}<span>Send to the desk</span></button></div>`);
  const m = ui.modal({ title: 'Send to the upload desk', subtitle: 'Your uploader finds it on the desk with everything they need, uploads it by hand and ticks it off.', size: 'md', body, footer: foot });
  const f = { job, when: 'schedule', at: '17:00', altered: false, ab: true, notes: '', channel: '' };
  const guess = j => { const c = chans.find(x => j && x.style && x.style.split('|')[0] === j.style); return c ? c.name : ''; };

  let jobs = [];
  async function pick() {
    body.innerHTML = `<div class="dk-pick"><input class="input dk-q" type="search" placeholder="Find a finished video" aria-label="Find a video"><div class="dk-vids">${ui.skeleton('row', 4).outerHTML}</div></div>`;
    try { jobs = ((await getJobs(true)).jobs || []).filter(j => j.kind !== 'shorts'); } catch (e) { $('.dk-vids', body).innerHTML = `<p class="subtle">${esc(e.message)}</p>`; return; }
    const draw = q => {
      const n = q.trim().toLowerCase();
      const list = jobs.filter(j => !n || String(j.title || '').toLowerCase().includes(n)).slice(0, 40);
      $('.dk-vids', body).innerHTML = list.length ? list.map(j => `<button type="button" class="dk-vid" data-slug="${esc(j.slug)}">
          <img src="${esc(j.poster)}" alt="" loading="lazy"><span><b class="truncate">${esc(j.title || j.slug)}</b><small>${esc(fmt.ago(j.mtime))} · ${esc(fmt.bytes(j.size))}${j.seconds ? ' · ' + esc(fmt.dur(j.seconds)) : ''}</small></span></button>`).join('')
        : '<p class="subtle">No finished video matches.</p>';
    };
    draw('');
    $('.dk-q', body).addEventListener('input', e => draw(e.target.value));
    setTimeout(() => $('.dk-q', body)?.focus(), 50);
  }

  function form() {
    const j = f.job;
    f.channel = f.channel || guess(j);
    const thumbs = (j.thumbs || []).length;
    body.innerHTML = `<div class="dk-form">
      <div class="dk-picked">${j.poster ? `<img src="${esc(j.poster)}" alt="" onerror="this.style.visibility='hidden'">` : '<span class="dk-th-ph">' + icon('film', 18) + '</span>'}<span><b class="truncate">${esc(j.title || j.slug)}</b><small>${esc(fmt.bytes(j.size))}${j.seconds ? ' · ' + esc(fmt.dur(j.seconds)) : ''}${thumbs ? ` · ${thumbs} thumbnail${thumbs > 1 ? 's' : ''}` : ''}</small></span>
        ${job ? '' : '<button type="button" class="btn ghost sm" data-a="repick">Change</button>'}</div>
      <div class="field"><label class="field-label" for="dk-ch">Channel</label>
        <input id="dk-ch" class="input dk-ch" list="dk-chans" placeholder="The channel it goes on" value="${esc(f.channel)}" autocomplete="off">
        <datalist id="dk-chans">${chans.map(c => `<option value="${esc(c.name)}">${esc(c.from || '')}</option>`).join('')}</datalist>
        <span class="field-hint">As your uploader sees it in YouTube Studio.</span></div>
      <div class="field"><span class="field-label">Publish</span>
        <div class="dk-when"><div class="seg" role="group" aria-label="Publish">${WHEN.map(w => `<button type="button" data-when="${w.id}" aria-pressed="${f.when === w.id}">${esc(w.label)}</button>`).join('')}</div>
          <input class="input dk-at" type="time" value="${esc(f.at)}" aria-label="Goes public at" ${f.when === 'schedule' ? '' : 'hidden'}></div>
        <span class="field-hint dk-when-hint">${f.when === 'schedule' ? 'Your time, today. If that hour has passed when your uploader gets to it, it goes public right away.' : f.when === 'private' ? 'Uploaded as private — you make it public yourself.' : ''}</span></div>
      <label class="switch"><input type="checkbox" class="dk-alt" ${f.altered ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">Altered or synthetic content (AI label) <span class="subtle">— realistic AI scenes of real people, places or events</span></span></label>
      ${thumbs > 1 ? `<label class="switch"><input type="checkbox" class="dk-ab" ${f.ab ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">A/B test the ${thumbs} thumbnails <span class="subtle">— Studio’s Test &amp; compare</span></span></label>` : ''}
      <div class="field"><label class="field-label" for="dk-nt">Notes for your uploader <span class="opt">optional</span></label>
        <textarea id="dk-nt" class="textarea dk-nt" rows="2" maxlength="4000" placeholder="e.g. add it to the playlist “North Korea”">${esc(f.notes)}</textarea></div>
    </div>`;
    $('[data-a=go]', foot).disabled = false;
  }

  body.addEventListener('click', e => {
    const v = e.target.closest('.dk-vid');
    if (v) { f.job = jobs.find(j => j.slug === v.dataset.slug) || null; if (f.job) form(); return; }
    const w = e.target.closest('[data-when]');
    if (w) { f.when = w.dataset.when; sync(); form(); return; }
    if (e.target.closest('[data-a=repick]')) { f.job = null; $('[data-a=go]', foot).disabled = true; pick(); }
  });
  const sync = () => {
    if (!f.job || !$('.dk-form', body)) return;
    f.channel = ($('.dk-ch', body).value || '').trim();
    f.at = $('.dk-at', body).value || '17:00';
    f.altered = $('.dk-alt', body).checked;
    const ab = $('.dk-ab', body); if (ab) f.ab = ab.checked;
    f.notes = $('.dk-nt', body).value || '';
  };
  foot.addEventListener('click', async e => {
    if (e.target.closest('[data-a=cancel]')) { m.close(); return; }
    const b = e.target.closest('[data-a=go]');
    if (!b || !f.job) return;
    sync();
    const send = async again => api(`${API}/send`, { body: { slug: f.job.slug, channel: f.channel, when: f.when, at: f.at, altered: f.altered, ab: f.ab, notes: f.notes, again } });
    b.classList.add('loading'); b.disabled = true;
    try {
      let d;
      try { d = await send(false); } catch (er) {
        if (er.status === 409 && er.data && er.data.row && (await ui.confirm({ title: 'It is already on the desk', text: 'Send it once more — as a second video on the desk?', ok: 'Send again' }))) d = await send(true);
        else throw er;
      }
      m.close();
      ui.toast('On its way to the desk', { kind: 'ok', description: 'It is sent in the background — Upload desk shows when your uploader has it.', action: { label: 'Open', fn: () => router.go('/desk') } });
      if (onSent) onSent(d.row);
    } catch (er) { if (er && er.message) ui.toast(er.message, { kind: 'err' }); b.classList.remove('loading'); b.disabled = false; }
  });
  if (f.job) form(); else pick();
}

// ── the page ──────────────────────────────────────────────────────────────────────────────────

function render(root) {
  root.innerHTML = '<div class="page dk-page"></div>';
  const page = root.firstElementChild;
  const S = { d: null, timer: 0, dead: false, mode: '' };

  function schedule() {
    clearTimeout(S.timer);
    if (S.dead || !S.d || !S.d.status.connected) return;
    const busy = (S.d.rows || []).some(r => r.state === 'sending' || (r.state === 'waiting' && !r.error));
    const fresh = !S.d.status.online;
    S.timer = setTimeout(() => load(fresh), busy || fresh ? 5000 : 30000);
  }

  function draw() {
    const d = S.d, st = d.status;
    _status = st;
    if (!st.connected) {
      if (S.mode !== 'connect') { page.innerHTML = connectHtml(st); S.mode = 'connect'; }
      return;
    }
    if (S.mode !== 'desk') { page.innerHTML = deskHtml(st); S.mode = 'desk'; }
    // what changes while the page is open: online or not, the link (a new one made on another computer), the account
    $('.dk-online', page).innerHTML = st.online ? '<span class="status ok"><i class="dot"></i>Online</span>'
      : `<span class="status warn" data-tip="${esc(st.error || 'A brand-new desk takes a minute or two to come online')}"><i class="dot"></i>Not answering yet</span>`;
    $('.dk-va', page).textContent = st.va_link;
    $('.dk-open', page).href = st.va_link;
    $('.dk-acct', page).textContent = `Cloudflare: ${st.account || ''}${st.version && st.current && st.version !== st.current ? ' · the page updates itself at the next start' : ''}${st.cron === false ? ' · clean-up runs while Frontier is open' : ''}`;
    const lists = $('.dk-lists', page);
    const html = listsHtml(d);
    lists.innerHTML = html || `<div class="section-head"><h2>On the desk</h2></div>`;
    if (!html) lists.append(ui.empty({ icon: 'upload', title: 'Nothing on the desk yet', text: 'Send a finished video — or add “Send to the upload desk” after “Make the video” in a workflow, and every new video comes here by itself.', action: { label: 'Send a video', icon: 'send', fn: () => openSendModal(null, { onSent: () => load() }) } }));
  }

  async function load(check = false) {
    try {
      S.d = await api(`${API}${check ? '?check=1&fresh=1' : ''}`);
      if (S.dead) return;
      draw();
    } catch (e) {
      if (S.dead) return;
      if (!S.d) page.replaceChildren(ui.empty({ icon: 'alert', title: 'Couldn’t load the upload desk', text: e.message, action: { label: 'Try again', icon: 'refresh', fn: () => load() } }));
    }
    schedule();
  }

  wireConnect(page, () => { S.mode = ''; load(true); });
  page.addEventListener('click', async e => {
    const a = e.target.closest('[data-a]');
    const k = e.target.closest('[data-keep]');
    if (k && S.d) {
      const val = +k.dataset.keep;
      try { await api(`${API}/settings`, { method: 'PUT', body: { keep_hours: val } }); $$('[data-keep]', page).forEach(x => x.setAttribute('aria-pressed', String(+x.dataset.keep === val))); ui.toast(`Files go ${KEEP_LABEL[val] || val + ' hours'} after the tick`, { kind: 'ok', timeout: 2200 }); }
      catch (er) { ui.toast(er.message, { kind: 'err' }); }
      return;
    }
    if (!a || !S.d) return;
    const st = S.d.status;
    const row = a.closest('[data-id]');
    const r = row ? [...(S.d.rows || []), ...(S.d.others || [])].find(x => x.id === row.dataset.id) : null;
    switch (a.dataset.a) {
      case 'send': openSendModal(null, { onSent: () => load() }); break;
      case 'copy-link': copyText(st.va_link); break;
      case 'copy-job': {
        const box = h(`<div class="dk-job"><p class="subtle">Add what you pay (per video or per month) and paste it on OnlineJobs.ph, Upwork or Fiverr.</p><textarea class="textarea dk-job-text" rows="16" spellcheck="true">${esc(JOB_POST)}</textarea></div>`);
        const ft = h(`<div class="dk-send-foot"><span class="spacer"></span><button type="button" class="btn primary" data-a="copy">${icon('copy', 15)}<span>Copy</span></button></div>`);
        const jm = ui.modal({ title: 'A job post for your uploader', size: 'md', body: box, footer: ft });
        ft.addEventListener('click', async ev => { if (ev.target.closest('[data-a=copy]') && (await copyText($('.dk-job-text', box).value))) jm.close(); });
        break;
      }
      case 'new-link':
        if (!(await ui.confirm({ title: 'Make a new link?', text: 'The link your uploader has stops working at once — send them the new one.', ok: 'New link', danger: true }))) return;
        a.disabled = true;
        try { await api(`${API}/link`, { body: {} }); S.mode = ''; await load(true); ui.toast('New link made', { kind: 'ok', description: 'Copy it and send it to your uploader.' }); }
        catch (er) { ui.toast(er.message, { kind: 'err' }); a.disabled = false; }
        break;
      case 'save':
        a.classList.add('loading');
        try { await api(`${API}/settings`, { method: 'PUT', body: { desk_name: $('.dk-name', page).value, notes: $('.dk-notes', page).value } }); ui.toast('Saved — your uploader sees it at their next refresh', { kind: 'ok', timeout: 2400 }); }
        catch (er) { ui.toast(er.message, { kind: 'err' }); }
        a.classList.remove('loading');
        break;
      case 'disconnect':
        if (!(await ui.confirm({ title: 'Disconnect the upload desk?', text: 'Frontier forgets it on this computer. The desk and the videos on it stay in your Cloudflare (Workers & Pages → frontier-upload-desk) — connect again with a key to come back.', ok: 'Disconnect', danger: true }))) return;
        try { await api(`${API}/disconnect`, { body: {} }); S.mode = ''; load(); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        break;
      case 'sync':
        a.classList.add('loading');
        try { await api(`${API}/sync`, { body: {} }); await load(); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        a.classList.remove('loading');
        break;
      case 'retry':
        if (!r) return;
        try { await api(`${API}/${enc(r.id)}/retry`, { body: {} }); load(); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        break;
      case 'more': {
        if (!r) return;
        const items = [];
        if (r.youtube_url) items.push({ label: 'Open on YouTube', icon: 'external', onClick: () => window.open(r.youtube_url, '_blank', 'noopener') });
        if (r.state === 'on_desk') items.push({ label: 'Open the desk', icon: 'arrow-up-right', onClick: () => window.open(st.va_link, '_blank', 'noopener') });
        if (r.slug) items.push({ label: 'Open the video', icon: 'film', onClick: () => router.go(`/projects/${enc(r.slug)}`) });
        if (r.run) items.push({ label: 'Its workflow', icon: 'workflow', onClick: () => router.go('/workflows') });
        if (r.log && r.log.length) items.push({ label: 'What happened', icon: 'list', onClick: () => ui.modal({ title: r.title || 'Video', body: `<pre class="dk-log">${esc(r.log.join('\n'))}</pre>`, size: 'md' }) });
        items.push('-', { label: ['uploaded', 'cleared', 'gone'].includes(r.state) ? 'Remove from the list' : 'Take it off the desk', icon: 'trash', danger: true, onClick: async () => {
          if (r.state !== 'cleared' && r.state !== 'gone' && !(await ui.confirm({ title: 'Take it off the desk?', text: `${r.title || 'This video'} — its files on the desk are deleted. The video stays in All Projects.`, ok: 'Take it off', danger: true }))) return;
          try { await api(`${API}/${enc(r.id)}`, { method: 'DELETE' }); load(); } catch (er) { ui.toast(er.message, { kind: 'err' }); }
        } });
        ui.menu(a, items, { align: 'end', width: 240 });
        break;
      }
      default: break;
    }
  });

  page.replaceChildren(ui.skeleton('card', 2));
  load(true);
  const onFocus = () => { if (!S.dead) load(); };
  window.addEventListener('focus', onFocus);
  return () => { S.dead = true; clearTimeout(S.timer); window.removeEventListener('focus', onFocus); };
}

export default {
  id: 'desk',
  title: 'Upload desk',
  icon: 'upload',
  render,
};
