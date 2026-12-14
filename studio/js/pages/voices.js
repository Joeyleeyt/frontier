// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/voices.js (P2)
// The classic Voice step as a page (#/voices) and a picker (openVoicePicker), ported 1:1 from ui.html:
// GET /api/voice?style= (the channel's voice, your pick, the services), GET /api/voices (one page of a
// service's library: provider, source, search, gender, language, page), POST /api/voice/pick (pick / reset /
// a pasted id), one sample at a time (▶ turns into ■), and "My own voiceover": POST /api/voiceover (field
// "file"), GET /api/voiceovers, /api/voiceover/<id>. The pick lives on the server (voice_picks.json), per style.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, ApiError, bus, router, ui, icon, fmt, debounce, canHover, uid } from '../core.js';
import { getChannels, posterUrl } from '../data.js';

// ── copy (classic) ────────────────────────────────────────────────────────────────────────────
const PLACE_Q = 'Search a name, an accent or a mood — deep, calm, documentary…';
const NOTE_AI = 'The voice you pick is kept for this channel: every video it makes speaks with it — here, from Claude Code '
  + 'and on the render farm. A title that already has its voice keeps it until you tick <i>Redo everything</i>.';
const NOTE_BRAND = 'This voice is kept with the brand profile only. It becomes the style’s voice when you send a video with this brand — '
  + 'until then every video of the style keeps the voice it has now.';
const NOTE_OWN = 'Frontier transcribes your recording for the captions and plans every picture on it, in this channel’s look. '
  + 'The video is as long as the recording, so one recording makes one video and the length setting no longer applies. '
  + 'Want names spelled your way in the captions? Paste your script in Options.';
const DROP_MSG = '<b>Drop your recording here</b> or <u>choose a file</u><small>mp3, wav, m4a, flac… or a video — its sound is used</small>';
const ACCEPT = 'audio/*,video/*,.mp3,.wav,.m4a,.aac,.flac,.ogg,.opus';
const FAV_KEY = 'fs.vofav';

// ── helpers (classic) ─────────────────────────────────────────────────────────────────────────
/** "Jon - Warm & Grounded Storyteller" → ["Jon", "Warm & Grounded Storyteller"] */
export function voSplit(name) {
  const m = /^(.+?)\s+[-—–]\s+(.+)$/.exec(String(name || ''));
  return m ? [m[1], m[2]] : [String(name || ''), ''];
}
/** an ai33 "elevenlabs_X" id is ElevenLabs id X */
export const voBare = id => String(id || '').replace(/^elevenlabs_/, '');
const mmss = s => { s = Math.round(+s || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
function voMeta(v) {
  return [v.gender === 'female' ? 'woman' : v.gender === 'male' ? 'man' : '', v.accent, v.age].filter(Boolean).join(' · ');
}
const hueOf = s => [...String(s || '?')].reduce((hh, ch) => (hh * 31 + ch.charCodeAt(0)) % 360, 7);
const initial = s => (String(s || '').trim().match(/[\p{L}\p{N}]/u) || ['?'])[0].toUpperCase();
const avHTML = (name, lg = false) => `<span class="vo-av${lg ? ' lg' : ''}" style="--h:${hueOf(name)}" aria-hidden="true">${esc(initial(name))}</span>`;
const splitLabel = l => { l = String(l || ''); const i = l.indexOf(' — '); return i > 0 ? [l.slice(0, i), l.slice(i + 3)] : [l, '']; };
const perMinText = p => p > 0 ? `≈ $${p < 0.1 ? p.toFixed(3) : p.toFixed(2)} a minute` : 'free';

// ── one sample at a time; its button turns into a stop button ──────────────────────────────────
let AUDIO = null, PLAY_BTN = null, PLAY_URL = '';
function audioEl() {
  if (AUDIO || typeof Audio === 'undefined') return AUDIO;
  AUDIO = new Audio();
  AUDIO.preload = 'none';
  AUDIO.addEventListener('ended', () => stopVoiceSample());
  AUDIO.addEventListener('error', () => {
    if (!PLAY_URL) return;
    if (PLAY_BTN) PLAY_BTN.dataset.tip = 'This sample does not play';
    stopVoiceSample();
  });
  return AUDIO;
}
function setPlayBtn(b, on) {
  if (!b) return;
  b.classList.toggle('on', on);
  b.setAttribute('aria-pressed', String(on));
  b.setAttribute('aria-label', on ? 'Stop the sample' : 'Play a sample');
  b.innerHTML = icon(on ? 'stop-fill' : 'play-fill', 14);
}
/** stop whatever voice sample is playing (extra export; the style sheet calls it on close) */
export function stopVoiceSample() {
  if (AUDIO) { try { AUDIO.pause(); } catch { /* ignore */ } }
  if (PLAY_BTN) setPlayBtn(PLAY_BTN, false);
  PLAY_BTN = null; PLAY_URL = '';
}
function togglePlay(btn, url) {
  if (!url || !btn) return;
  if (PLAY_BTN === btn) { stopVoiceSample(); return; }
  stopVoiceSample();
  const a = audioEl();
  if (!a) return;
  PLAY_BTN = btn; PLAY_URL = url;
  setPlayBtn(btn, true);
  a.src = url;
  const p = a.play();
  if (p && p.catch) p.catch(() => { if (PLAY_BTN === btn) stopVoiceSample(); });
}
/** after a list redraw: the button of the sample still playing gets its ■ back */
function rebindPlaying(root) {
  if (!PLAY_URL || (PLAY_BTN && PLAY_BTN.isConnected)) return;
  const b = $$('.vo-play', root).find(x => x.dataset.u === PLAY_URL);
  if (b) { PLAY_BTN = b; setPlayBtn(b, true); }
}
function playBtnHTML(url, label = '') {
  return url
    ? `<button type="button" class="btn icon round sm vo-play" data-u="${esc(url)}" aria-pressed="false" aria-label="Play a sample${label ? ' of ' + esc(label) : ''}">${icon('play-fill', 14)}</button>`
    : `<button type="button" class="btn icon round sm vo-play" disabled aria-label="No sample for this voice" data-tip="No sample for this voice">${icon('play-fill', 14)}</button>`;
}

// ── favourites (fs.vofav: the voice rows you hearted, with their service) ───────────────────────
function favs() {
  const v = ls.get(FAV_KEY, []);
  return Array.isArray(v) ? v.filter(x => x && x.id && x.provider) : [];
}
const favKey = (p, id) => `${p}|${voBare(id)}`;
const isFav = (p, id) => favs().some(f => favKey(f.provider, f.id) === favKey(p, id));
function toggleFav(p, v) {
  const list = favs(), k = favKey(p, v.id), i = list.findIndex(f => favKey(f.provider, f.id) === k);
  if (i >= 0) list.splice(i, 1);
  else list.unshift({ provider: p, id: v.id, name: v.name || v.id, gender: v.gender || '', accent: v.accent || '', age: v.age || '',
    language: v.language || '', description: v.description || '', tags: (v.tags || []).slice(0, 3), preview: v.preview || '', at: Date.now() });
  ls.set(FAV_KEY, list.slice(0, 200));
  return i < 0;
}

// ── own voiceover upload with real progress (same endpoint + field as classic: POST /api/voiceover, "file") ──
function uploadVoiceover(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/voiceover');
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = e => { if (e.lengthComputable && e.total) onProgress(Math.min(1, e.loaded / e.total)); };
    xhr.upload.onload = () => onProgress(1);
    xhr.onload = () => {
      let d = null;
      try { d = xhr.responseText ? JSON.parse(xhr.responseText) : null; } catch { d = null; }
      if (xhr.status >= 200 && xhr.status < 300 && d && !d.error && d.voiceover) resolve(d);
      else reject(new ApiError((d && (d.error || d.message)) || `The upload did not go through (HTTP ${xhr.status}).`, { status: xhr.status, data: d }));
    };
    xhr.onerror = () => reject(new ApiError('The upload did not go through — is Frontier still running?', { status: 0 }));
    const fd = new FormData();
    fd.append('file', file);
    xhr.send(fd);
  });
}

// ── the panel: the whole classic voice step, used by the page and the picker ────────────────────
/** a voice given as {provider, voice_id, voice_name, gender} (a brand's) or a /api/voice row → the row shape */
function asVoiceRow(v) {
  if (!v || typeof v !== 'object') return null;
  const id = v.voice_id || v.id;
  if (!id) return null;
  return { provider: String(v.provider || ''), id: String(id), name: String(v.voice_name || v.name || id),
    gender: v.gender === 'male' || v.gender === 'female' ? v.gender : '', accent: v.accent || '', age: v.age || '', preview: v.preview || '' };
}
/**
 * createVoicePanel({style, mode:'ai'|'own', byo, context:'page'|'picker', save = true, purpose, current,
 *                   onPicked(voice, data, info), onOwn(byo|null, info), onState(), onStyleChange(style), onModeChange(mode)})
 * save:false (the brand editor) never touches the server: a row, a pasted id → onPicked(voice, null, {local:true}),
 * no Reset and no "My own voiceover"; `current` ({provider, voice_id, voice_name, gender}) is shown as the pick.
 */
function createVoicePanel(o) {
  const noSave = o.save === false;
  const S = {
    style: o.style || '', mode: !noSave && o.mode === 'own' ? 'own' : 'ai', ctx: o.context === 'picker' ? 'picker' : 'page',
    VO: null, voError: '', loading: true, loadSeq: 0,
    lib: { provider: '', source: '', page: 1, rows: [], more: false, total: null, seq: 0, loading: false },
    fav: false, gender: '', lang: true,
    own: !noSave && o.byo && o.byo.id ? { ...o.byo } : null, recent: [], uploading: false, destroyed: false,
    chLabel: '', ch: null,
    noSave, purpose: o.purpose || '', sel: noSave ? asVoiceRow(o.current) : null,
  };
  const pasteId = uid('vo-id');
  const el = h(`<div class="vo-panel" data-context="${S.ctx}"${noSave ? ' data-save="off"' : ''}>
    <div class="vo-modebar"${noSave ? ' hidden' : ''}>
      <div class="seg vo-mode" role="group" aria-label="Who reads the video">
        <button type="button" data-m="ai" aria-pressed="false">${icon('voice', 16)}AI voice</button>
        <button type="button" data-m="own" aria-pressed="false">${icon('mic', 16)}My own voiceover</button>
      </div>
      <span class="vo-hint"></span>
    </div>
    <div class="vo-err" role="alert" hidden></div>
    <div class="vo-ai">
      <div class="vo-cur-host"></div>
      <div class="vo-warn" hidden></div>
      <section class="vo-lib" aria-label="Voice library">
        <div class="vo-lib-head"><h2>Voice library</h2><span class="vo-count" aria-live="polite"></span></div>
        <div class="vo-provs" role="group" aria-label="Voice service"></div>
        <div class="tabs vo-srcs" role="tablist" aria-label="Library" hidden></div>
        <div class="vo-model" hidden><label class="field-label">Model <select class="vo-msel"></select></label>
          <span class="vo-mnote small muted">for every channel on this service — Models &amp; Keys has the same setting</span></div>
        <div class="vo-filters">
          <div class="search vo-search" role="search">${icon('search', 16)}<input type="search" spellcheck="false" autocomplete="off" placeholder="${esc(PLACE_Q)}" aria-label="Search voices"></div>
          <div class="seg vo-gender" role="group" aria-label="Who">
            <button type="button" data-g="" aria-pressed="true">Anyone</button>
            <button type="button" data-g="male" aria-pressed="false">Men</button>
            <button type="button" data-g="female" aria-pressed="false">Women</button>
          </div>
          <button type="button" class="chip vo-lang" aria-pressed="true">${icon('globe', 14)}<span>Speaks <b class="vo-lname">English</b></span></button>
        </div>
        <div class="vo-clone" hidden></div>
        <div class="vo-list"></div>
        <button type="button" class="btn block vo-more" hidden>More voices</button>
        <div class="vo-paste">
          <label class="field-label" for="${pasteId}">Or paste a voice id</label>
          <div class="vo-paste-row"><input id="${pasteId}" class="input vo-id" spellcheck="false" autocomplete="off" placeholder="an id from your voice service"><button type="button" class="btn vo-id-use">Use it</button></div>
        </div>
        <p class="vo-note">${noSave ? esc(NOTE_BRAND) : NOTE_AI}</p>
      </section>
    </div>
    <div class="vo-own" hidden>
      <label class="vo-drop">
        <input type="file" class="sr-only vo-file-in" accept="${ACCEPT}" aria-label="Choose a recording">
        <span class="vo-drop-icon">${icon('upload', 22)}</span>
        <span class="vo-drop-msg">${DROP_MSG}</span>
        <span class="vo-up" hidden><span class="progress"><i></i></span><span class="vo-up-pct mono"></span></span>
      </label>
      <div class="vo-file-host"></div>
      <div class="vo-recent"></div>
      <p class="vo-note">${esc(NOTE_OWN)}</p>
    </div>
  </div>`);
  const q = sel => $(sel, el);
  const list = q('.vo-list'), more = q('.vo-more'), input = q('.vo-search input'), drop = q('.vo-drop'), fileIn = q('.vo-file-in');

  const voProv = k => ((S.VO && S.VO.providers) || []).find(p => p.key === k) || { key: k, label: k || '—', ok: false, why: '' };
  // the voice shown as in use: a save:false panel's own pick first, else the style's (your pick or its own)
  const voCur = () => S.sel || (S.VO ? (S.VO.pick || S.VO.default) : null);
  const state = () => { try { o.onState && o.onState(); } catch (e) { console.error(e); } };
  function showErr(m) {
    const box = q('.vo-err');
    box.hidden = !m;
    box.innerHTML = m ? `<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><p>${esc(m)}</p></div></div>` : '';
  }

  // mode
  function drawMode() {
    for (const b of $$('.vo-mode button', el)) b.setAttribute('aria-pressed', String(b.dataset.m === S.mode));
    q('.vo-hint').textContent = S.mode === 'own' ? 'your recording, in this channel’s look' : 'who reads the video';
    q('.vo-ai').hidden = S.mode !== 'ai';
    q('.vo-own').hidden = S.mode !== 'own';
  }
  function setMode(m) {
    m = m === 'own' ? 'own' : 'ai';
    if (m === S.mode) return;
    S.mode = m;
    stopVoiceSample(); showErr('');
    drawMode();
    if (m === 'own') { drawOwn(); loadRecent(); } else if (!S.fav && !S.lib.rows.length && !S.lib.loading && S.VO) voFetch(true);
    try { o.onModeChange && o.onModeChange(m); } catch (e) { console.error(e); }
    state();
  }

  // the voice in use for this style
  function styleBit() {
    const c = S.ch, name = S.chLabel || S.style || '—';
    if (S.ctx !== 'page') return `<b class="vo-style-name">${esc(name)}</b>`;
    const thumb = c && c.reference ? `<img class="thumb" src="${esc(posterUrl(c.name))}" alt="">` : `<span class="dot" style="background:hsl(${hueOf(S.style)} 60% 50%)"></span>`;
    return `<button type="button" class="pill vo-style-pill" data-a="style" aria-haspopup="dialog" data-tip="Every style keeps its own voice">${thumb}<span class="label">${esc(name)}</span><span class="chev">${icon('chevron-down', 16)}</span></button>`;
  }
  function drawCurrent() {
    const host = q('.vo-cur-host');
    let inner;
    if (S.loading) {
      inner = `<div class="vo-cur-skel">${ui.skeleton('row', 1).outerHTML}</div>`;
    } else if (!S.VO) {
      inner = `${avHTML('!', true)}<div class="vo-cur-main"><div class="vo-cur-name"><b>The voices could not load</b></div>
        <div class="vo-cur-meta"><span>${esc(S.voError || 'Is Frontier still running? Reload the page.')}</span></div></div>
        <div class="vo-cur-acts"><button type="button" class="btn sm" data-a="retry">${icon('refresh', 14)}<span>Try again</span></button></div>`;
    } else {
      const cur = voCur();
      if (!cur) {
        inner = `${avHTML('?', true)}<div class="vo-cur-main"><div class="vo-cur-name"><b>No voice yet</b></div>
          <div class="vo-cur-meta"><span>This channel names no voice — pick one below.</span></div></div>`;
      } else {
        const [nm, what] = voSplit(cur.name), prov = voProv(cur.provider);
        // the service you picked has no key here: the engine hands the read to one that has
        const swap = !S.sel && S.VO.speaking && S.VO.speaking !== cur.provider ? `No ${prov.label} key here — ${voProv(S.VO.speaking).label} reads it.` : '';
        const dname = voSplit((S.VO.default || {}).name)[0];
        const meta = voMeta(cur);
        const whose = S.sel ? (S.purpose === 'brand' ? 'this brand’s voice' : 'picked here')
          : S.noSave ? (S.VO.pick ? 'the style’s pick now — pick one below to change it here' : 'the style’s own voice — pick one below to change it here')
          : S.VO.pick ? 'your pick for this channel' : 'this channel’s own voice';
        inner = `${avHTML(nm, true)}
          <div class="vo-cur-main">
            <div class="vo-cur-name"><b>${esc(nm)}</b>${what ? `<span>— ${esc(what)}</span>` : ''}</div>
            <div class="vo-cur-meta"><span class="badge outline">${esc(prov.label)}</span><span>${whose}</span>${meta ? `<span class="sep" aria-hidden="true">·</span><span>${esc(meta)}</span>` : ''}</div>
            ${swap ? `<div class="vo-swap">${icon('info', 14)}<span>${esc(swap)}</span></div>` : ''}
          </div>
          <div class="vo-cur-acts">
            ${playBtnHTML(cur.preview, nm)}
            ${S.VO.pick && !S.noSave ? `<button type="button" class="btn sm ghost" data-a="reset" data-tip="Back to ${esc(dname || 'the channel’s own voice')}">${icon('undo', 14)}<span>Reset</span></button>` : ''}
          </div>`;
      }
    }
    // a redraw keeps the keyboard where it was (the style pill, Reset, ▶)
    const ae = document.activeElement, keep = ae && host.contains(ae)
      ? (ae.dataset.a ? `[data-a="${ae.dataset.a}"]` : ae.classList.contains('vo-play') ? '.vo-play' : '') : '';
    host.innerHTML = `<div class="card vo-cur"><div class="vo-cur-for"><span>Voice for</span>${styleBit()}</div><div class="vo-cur-row">${inner}</div></div>`;
    rebindPlaying(host);
    if (keep) { const t = $(keep, host); if (t) t.focus({ preventScroll: true }); }
  }
  function drawWarn() {
    const box = q('.vo-warn');
    const none = !!(S.VO && !(S.VO.providers || []).some(p => p.ok));
    box.hidden = !none;
    box.innerHTML = none ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>No voice service yet</b>
      <p>The voiceover needs a voice service: add <code>ELEVENLABS_API_KEY</code> (elevenlabs.io — Eleven v4, the most natural voice),
      <code>ALGROW_API_KEY</code> (go.algrow.online/tool), <code>AI33_API_KEY</code> (ai33.pro) or <code>WAVESPEED_API_KEY</code> (wavespeed.ai) to .env —
      or upload your own voiceover. README.md opens with a table of every key.</p>
      <p class="fix"><a href="#/models">Fix in Models &amp; Keys</a></p></div></div>` : '';
  }

  // providers, sources, filters
  function voDefaultSource() {
    const srcs = voProv(S.lib.provider).sources || [], cur = voCur();
    if (cur && cur.provider === S.lib.provider) {
      const pre = String(cur.id).split('_')[0];
      if (srcs.some(s => s[0] === pre)) return pre;
    }
    return (srcs[0] || [''])[0];
  }
  function drawLibHead() {
    const provs = (S.VO && S.VO.providers) || [];
    const nf = favs().length;
    // (Local voice opens on an Apple Silicon Mac before anything is installed: its 'Your cloned voices' form)
    q('.vo-provs').innerHTML = provs.map(p => { const open = p.ok || p.clonable; return `<button type="button" class="vo-prov${open ? '' : ' off'}" data-k="${esc(p.key)}"
        aria-pressed="${!S.fav && p.key === S.lib.provider}"${open ? '' : ` aria-disabled="true" data-tip="${esc(p.why || '')}"`}>
        <b>${esc(p.label)}</b><small${p.ok ? ' class="tnum"' : ''}>${p.ok ? perMinText(+p.per_min || 0) : p.clonable ? 'clone your voice' : p.key === 'local' ? 'not installed' : 'key missing in .env'}</small></button>`; }).join('')
      + `<button type="button" class="vo-prov fav" data-fav="1" aria-pressed="${S.fav}"><b>${icon(S.fav || nf ? 'heart-fill' : 'heart', 14)}Favourites</b><small class="tnum">${nf} saved</small></button>`;
    const srcs = voProv(S.lib.provider).sources || [];
    if (!S.lib.source) S.lib.source = voDefaultSource();
    const tabs = q('.vo-srcs');
    tabs.hidden = S.fav || srcs.length < 2;
    tabs.innerHTML = srcs.length > 1 ? srcs.map(([k, l]) => `<button type="button" class="tab" role="tab" data-s="${esc(k)}" aria-selected="${k === S.lib.source}">${esc(l)}</button>`).join('') : '';
    // the model this service reads with (voices.models): a choice only where there is one
    const m = voProv(S.lib.provider).models || {}, mrow = q('.vo-model');
    const mopts = (m.options || []);
    mrow.hidden = S.fav || !m.env || mopts.length < 2;
    if (!mrow.hidden) q('.vo-msel').innerHTML = mopts.map(o => `<option value="${esc(o.value)}"${o.value === m.current ? ' selected' : ''}>${esc(o.label)}</option>`).join('');
    // Local voice → Your cloned voices (local_clone.py): a recording in, a voice out
    const cl = q('.vo-clone'), showClone = !S.fav && S.lib.provider === 'local' && S.lib.source === 'clone';
    cl.hidden = !showClone;
    if (showClone && !cl.dataset.drawn) drawClone(cl);
    q('.vo-lname').textContent = (S.VO && S.VO.language_name) || 'English';
    // a clone speaks whatever it was recorded in, and ElevenLabs' presets speak every language
    q('.vo-lang').hidden = S.fav || S.lib.source === 'clone' || ['wavespeed', 'openrouter'].includes(S.lib.provider);
    q('.vo-lang').setAttribute('aria-pressed', String(S.lang));
    q('.vo-id').placeholder = S.lib.provider === 'wavespeed' ? 'any ElevenLabs voice id' : S.lib.provider === 'openrouter' ? 'a voice name, e.g. callum' : `a voice id from ${voProv(S.lib.provider).label}`;
    for (const b of $$('.vo-gender button', el)) b.setAttribute('aria-pressed', String(b.dataset.g === S.gender));
  }

  async function drawClone(cl) {
    cl.dataset.drawn = '1';
    let st = {};
    try { st = (await api('/api/voices/local-clone')).status || {}; } catch { st = {}; }
    if (!st.supported) {
      cl.innerHTML = '<p class="small muted">Cloning a voice runs on an Apple Silicon Mac (M1 or newer). On this computer, pick one of the Kokoro voices.</p>';
      return;
    }
    cl.innerHTML = `<div class="vo-clone-box">
      <p class="small">Clone a voice from a recording: 10–20 seconds of one person talking, no music. Free, on this Mac — it reads English, German, Spanish, French, Italian and Portuguese (not Czech or Polish yet; a video in another language reads with your normal voice).${st.installed ? '' : ' The first clone installs Chatterbox (about 3 GB, a few minutes).'}</p>
      <div class="vo-clone-row">
        <input type="text" class="input vo-cl-name" maxlength="40" placeholder="Name, e.g. Robin" aria-label="Name of the cloned voice">
        <input type="file" class="vo-cl-file" accept="${ACCEPT}" aria-label="The recording">
      </div>
      <label class="small vo-cl-consent"><input type="checkbox" class="vo-cl-ok"> This is my own voice, or its owner agreed to the clone</label>
      <div><button type="button" class="btn sm vo-cl-go">${icon('zap', 15)}<span>Clone this voice</span></button></div>
      <p class="vo-cl-msg small" aria-live="polite"></p>
    </div>`;
  }
  async function cloneGo(btn) {
    const box = btn.closest('.vo-clone-box'), msg = $('.vo-cl-msg', box), file = $('.vo-cl-file', box).files[0];
    const say = t => { msg.textContent = t; };
    if (!file) { say('Choose a recording first.'); return; }
    if (!$('.vo-cl-ok', box).checked) { say('Tick the box: only your own voice, or one whose owner agreed.'); return; }
    const fd = new FormData();
    fd.append('file', file); fd.append('name', $('.vo-cl-name', box).value.trim()); fd.append('consent', '1');
    btn.disabled = true; say('Making the clone…');
    try {
      const d = await api('/api/voices/local-clone', { body: fd });
      let st = d.status || {};
      for (let i = 0; !st.installed && st.state === 'installing' && i < 1800; i++) {   // at most an hour
        say(st.text || 'Installing the clone voice (one time)…');
        await new Promise(r => setTimeout(r, 2000));
        st = (await api('/api/voices/local-clone')).status || {};
      }
      say(st.installed ? `${(d.voice && d.voice.name) || 'The clone'} is ready — play it below, then pick it.`
        : (st.text || 'The clone is saved; the clone voice is not installed yet.'));
      // the services again (clones_ready: the new clone's Use button), staying on Local voice → Your cloned voices
      const seq = S.loadSeq;
      try {
        const vo = await api('/api/voice?style=' + encodeURIComponent(S.style || ''));
        if (seq === S.loadSeq && !S.destroyed && vo) { S.VO = vo; drawWarn(); drawLibHead(); }
      } catch { /* the list below still shows the clone */ }
      voFetch(true);
    } catch (e) {
      say((e && e.message) || 'The clone could not be made.');
    } finally { btn.disabled = false; }
  }

  // the list
  function rowHTML(v, i, pkey) {
    const [nm, what] = voSplit(v.name);
    const cur = voCur(), on = !!cur && voBare(cur.id) === voBare(v.id);
    const mine = !!(S.VO && S.VO.default && voBare(S.VO.default.id) === voBare(v.id));
    const prov = voProv(pkey), fav = isFav(pkey, v.id);
    const chips = [v.gender === 'female' ? 'woman' : v.gender === 'male' ? 'man' : '', v.accent, v.age].filter(Boolean);
    const tags = (v.tags || []).slice(0, 3).join(', ');
    const usable = prov.ok !== false || (!!prov.clones_ready && String(v.id).startsWith('local_clone_'));   // (a clone: pick it)
    return `<div class="row vo-row${on ? ' on' : ''}" data-i="${i}">
      ${avHTML(nm)}
      <div class="row-main">
        <div class="vo-name"><b>${esc(nm)}</b>${what ? `<span class="vo-what">${esc(what)}</span>` : ''}</div>
        <div class="vo-meta"><span class="badge outline">${esc(prov.label)}</span>${chips.map(c => `<span class="badge">${esc(c)}</span>`).join('')}${mine ? '<span class="badge accent">channel’s voice</span>' : ''}${tags ? `<span class="vo-tags">${esc(tags)}</span>` : ''}</div>
        ${v.description ? `<p class="vo-desc">${esc(v.description)}</p>` : ''}
      </div>
      <div class="row-side vo-side">
        <button type="button" class="btn icon ghost sm vo-fav${fav ? ' on' : ''}" data-a="fav" aria-pressed="${fav}" aria-label="${fav ? 'Remove ' + esc(nm) + ' from favourites' : 'Add ' + esc(nm) + ' to favourites'}">${icon(fav ? 'heart-fill' : 'heart', 16)}</button>
        ${playBtnHTML(v.preview, nm)}
        ${on ? `<span class="status ok vo-inuse"><i class="dot"></i>${S.sel ? 'Picked' : 'In use'}</span>`
          : `<button type="button" class="btn sm vo-use" data-a="use"${usable ? '' : ` aria-disabled="true" data-tip="${esc(prov.why || 'No key for this service in .env')}"`} aria-label="Use ${esc(nm)}">Use</button>`}
      </div>
    </div>`;
  }
  function favRows() {
    const toks = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return favs().filter(f => (!S.gender || f.gender === S.gender)
      && toks.every(t => [f.name, f.accent, f.age, f.description, (f.tags || []).join(' '), voProv(f.provider).label].join(' ').toLowerCase().includes(t)));
  }
  function drawList() {
    const count = q('.vo-count');
    if (S.fav) {
      const rows = favRows();
      S.view = rows.map(f => ({ v: f, p: f.provider }));
      count.textContent = `${fmt.plural(rows.length, 'favourite')}`;
      more.hidden = true;
      if (!rows.length) {
        list.replaceChildren(ui.empty({ icon: 'heart', title: favs().length ? 'No favourite matches' : 'No favourites yet',
          text: favs().length ? 'Try other words, or set the filter back to Anyone.' : 'Tap ♥ on any voice in the library to keep it here — from every service, in one list.' }));
        list.firstElementChild.classList.add('compact');
        return;
      }
      list.innerHTML = rows.map((f, i) => rowHTML(f, i, f.provider)).join('');
      rebindPlaying(list);
      return;
    }
    S.view = S.lib.rows.map(v => ({ v, p: S.lib.provider }));
    const total = S.lib.total;
    count.textContent = S.lib.rows.length ? (typeof total === 'number' && total >= S.lib.rows.length
      ? `Showing ${fmt.num(S.lib.rows.length)} of ${fmt.num(total)}` : fmt.plural(S.lib.rows.length, 'voice')) : '';
    if (!S.lib.rows.length) {
      const lang = !q('.vo-lang').hidden && S.lang ? `, or untick “speaks ${(S.VO && S.VO.language_name) || ''}”` : '';
      list.replaceChildren(ui.empty({ icon: 'search', title: 'No voices match', text: `Try other words${lang}.` }));
      list.firstElementChild.classList.add('compact');
    } else {
      list.innerHTML = S.lib.rows.map((v, i) => rowHTML(v, i, S.lib.provider)).join('');
      rebindPlaying(list);
    }
    more.hidden = !S.lib.more;
    more.disabled = false;
    more.classList.remove('loading');
  }
  async function voFetch(reset) {
    if (S.fav) { drawList(); return; }
    if (!S.VO || !S.lib.provider) {
      S.lib.rows = []; more.hidden = true; q('.vo-count').textContent = '';
      list.replaceChildren(ui.empty({ icon: 'key', title: 'No voice service yet', text: 'Add a voice service’s key to .env to see its voices.',
        action: { label: 'Open Models & Keys', href: '#/models', icon: 'key' } }));
      list.firstElementChild.classList.add('compact');
      return;
    }
    if (reset) { S.lib.page = 1; S.lib.rows = []; S.lib.total = null; }
    const seq = ++S.lib.seq;
    const lang = S.lang && S.lib.source !== 'clone' && !['wavespeed', 'openrouter'].includes(S.lib.provider) ? (S.VO.language || '') : '';
    const params = new URLSearchParams({ provider: S.lib.provider, source: S.lib.source, search: input.value.trim(),
      gender: S.gender, language: lang, page: S.lib.page });
    if (reset) {
      const sk = ui.skeleton('row', 6);
      sk.querySelector('.sr-only').textContent = `Loading ${voProv(S.lib.provider).label} voices…`;
      list.replaceChildren(sk);
      q('.vo-count').textContent = '';
      more.hidden = true;
    } else { more.disabled = true; more.classList.add('loading'); }
    S.lib.loading = true;
    let d = null, err = '';
    try { d = await api('/api/voices?' + params); } catch (e) { err = (e && e.message) || 'Frontier is not running.'; }
    if (seq !== S.lib.seq || S.destroyed) return;            // a newer search has started
    S.lib.loading = false;
    if (err) {
      list.innerHTML = `<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><b>The voices did not load</b><p>${esc(err)}</p></div></div>`;
      more.hidden = true; more.classList.remove('loading');
      return;
    }
    const have = new Set(S.lib.rows.map(r => r.id));
    S.lib.rows = S.lib.rows.concat((d.voices || []).filter(r => r.id && !have.has(r.id)));
    S.lib.more = !!d.more;
    S.lib.total = typeof d.total === 'number' ? d.total : null;
    drawList();
  }
  const refetch = debounce(() => voFetch(true), 380);

  // pick / reset / a pasted id
  async function voPick(p, btn, info = {}, row = null) {
    if (!S.style) return;
    if (S.noSave) {                                          // save:false: hand the voice over, the server is not told
      if (!p) return;
      const v = asVoiceRow({ ...(row || {}), provider: p.provider, voice_id: p.voice_id, voice_name: p.voice_name, gender: p.gender });
      if (!v) return;
      S.sel = v;
      showErr('');
      drawCurrent(); drawLibHead(); drawList();
      state();
      try { o.onPicked && o.onPicked(v, null, { reset: false, local: true, ...info }); } catch (e) { console.error(e); }
      return;
    }
    if (btn) btn.classList.add('loading');
    let r;
    try {
      r = await api('/api/voice/pick', { method: 'POST', body: p ? { style: S.style, ...p } : { style: S.style, reset: true } });
    } catch (e) {
      if (btn && btn.isConnected) btn.classList.remove('loading');
      showErr((e && e.message) || 'Frontier is not running.');
      return;
    }
    if (S.destroyed) return;
    showErr('');
    S.VO = r;
    drawCurrent(); drawLibHead(); drawList();
    state();
    try { o.onPicked && o.onPicked(voCur(), r, { reset: !p, ...info }); } catch (e) { console.error(e); }
  }

  // own voiceover
  function drawOwn() {
    drop.classList.toggle('slim', !!S.own);
    if (!S.uploading) q('.vo-drop-msg').innerHTML = S.own ? '<b>Use another recording</b> — drop it here or <u>choose a file</u>' : DROP_MSG;
    const host = q('.vo-file-host');
    if (S.own) {
      host.innerHTML = `<div class="card vo-file">
        <span class="icon-tile accent">${icon('mic', 18)}</span>
        <div class="vo-file-main"><b class="truncate">${esc(S.own.name || S.own.id)}</b><span><span class="mono">${mmss(S.own.seconds)}</span> — the video is this long</span></div>
        <audio controls preload="none" src="/api/voiceover/${encodeURIComponent(S.own.id)}"></audio>
        <div class="vo-file-acts">
          <button type="button" class="btn ghost sm" data-a="remove">Remove</button>
          ${S.ctx === 'page' ? `<button type="button" class="btn primary sm" data-a="make"><span>Make a video with it</span>${icon('arrow-right', 14)}</button>` : ''}
        </div>
      </div>`;
    } else host.innerHTML = '';
    drawRecent();
  }
  function drawRecent() {
    const box = q('.vo-recent');
    const rest = S.recent.filter(v => !S.own || v.id !== S.own.id);
    S.restView = rest;
    box.innerHTML = rest.length ? `<h3>Uploaded before</h3><div class="row-list vo-recs">${rest.map((v, i) => `<div class="row vo-rec" data-r="${i}">
        <span class="icon-tile">${icon('wave', 16)}</span>
        <div class="row-main"><span class="row-title truncate" title="${esc(v.name)}">${esc(v.name)}</span>
          <span class="row-meta"><span class="mono">${mmss(v.seconds)}</span>${v.at ? `<span aria-hidden="true">·</span><span>${esc(v.at)}</span>` : ''}</span></div>
        <div class="row-side">${playBtnHTML(`/api/voiceover/${encodeURIComponent(v.id)}`, v.name)}
          <button type="button" class="btn sm" data-a="rec-use" aria-label="Use ${esc(v.name)}">Use</button></div>
      </div>`).join('')}</div>` : '';
    rebindPlaying(box);
  }
  async function loadRecent() {
    try { S.recent = (await api('/api/voiceovers')).voiceovers || []; } catch { S.recent = []; }
    if (!S.destroyed) drawRecent();
  }
  function setUp(p) {
    const up = q('.vo-up');
    up.hidden = false;
    $('.progress', up).style.setProperty('--p', String(Math.max(0.02, p)));
    $('.progress', up).classList.toggle('finishing', p >= 1);
    q('.vo-up-pct').textContent = p >= 1 ? '' : `${Math.round(p * 100)}%`;
    if (p >= 1 && S.uploading) {
      q('.vo-drop-msg').innerHTML = `<b>Levelling ${esc(S.uploading)}…</b><small>to a steady loudness — a long recording takes a minute</small>`;
    }
  }
  async function upload(file) {
    if (!file || S.uploading) return;
    showErr('');
    S.uploading = file.name;
    drop.classList.add('busy');
    fileIn.disabled = true;
    q('.vo-drop-msg').innerHTML = `<b>Uploading ${esc(file.name)}…</b><small>then it is levelled to a steady loudness — a long recording takes a minute</small>`;
    setUp(0);
    let r = null;
    try { r = await uploadVoiceover(file, setUp); } catch (e) { showErr((e && e.message) || 'The upload did not go through — is Frontier still running?'); }
    S.uploading = false;
    if (S.destroyed) return;
    drop.classList.remove('busy');
    fileIn.disabled = false;
    q('.vo-up').hidden = true;
    if (r) S.own = r.voiceover;
    drawOwn();
    state();
    if (r) {
      ui.toast(`Recording ready · ${mmss(S.own.seconds)}`, { kind: 'ok', description: S.own.name, timeout: 3200 });
      try { o.onOwn && o.onOwn(S.own, { from: 'upload' }); } catch (e) { console.error(e); }
      loadRecent();
    }
  }

  // load a style's voice
  async function loadVoice() {
    const st = S.style, seq = ++S.loadSeq;
    S.loading = true;
    drawCurrent();
    let d = null, err = '';
    try { d = await api('/api/voice?style=' + encodeURIComponent(st || '')); } catch (e) { err = (e && e.message) || 'Frontier is not running.'; }
    if (seq !== S.loadSeq || S.destroyed) return;            // the style changed meanwhile
    S.loading = false;
    S.VO = d; S.voError = err;
    const cur = voCur(), ok = ((d && d.providers) || []).filter(p => p.ok).map(p => p.key);
    S.lib.provider = cur && ok.includes(cur.provider) ? cur.provider : (ok[0] || '');
    S.lib.source = '';
    S.lib.rows = []; S.lib.more = false; S.lib.total = null;
    showErr('');
    drawCurrent(); drawWarn(); drawLibHead();
    if (S.mode === 'ai') voFetch(true); else drawList();
    state();
  }
  async function loadChannel() {
    try {
      const d = await getChannels();
      S.ch = d.byName[S.style] || null;
      S.chLabel = S.ch ? splitLabel(S.ch.label || S.ch.name)[0] : S.style;
    } catch { S.ch = null; S.chLabel = S.style; }
    if (!S.destroyed) { drawCurrent(); state(); }
  }
  function setStyle(name) {
    if (!name || name === S.style) return;
    S.style = name;
    stopVoiceSample();
    S.ch = null; S.chLabel = '';
    loadChannel();
    loadVoice();
    try { o.onStyleChange && o.onStyleChange(name); } catch (e) { console.error(e); }
  }
  async function chooseStyle() {
    const m = await import('./styles.js');
    const c = S.ch;
    const tab = c ? m.studiosOf(c)[0] : (ls.raw('fr.tab', 'production') || 'production');
    m.openStylePicker({ tab, current: { style: S.style, auto: false }, title: 'Voice for which style?',
      onPick: ({ style }) => setStyle(style) });
  }

  // events
  el.addEventListener('click', e => {
    const play = e.target.closest('.vo-play');
    if (play) { e.preventDefault(); togglePlay(play, play.dataset.u); return; }
    const mb = e.target.closest('.vo-mode [data-m]');
    if (mb) { setMode(mb.dataset.m); return; }
    const a = e.target.closest('[data-a]');
    if (a) {
      const act = a.dataset.a;
      if (act === 'retry') { loadVoice(); return; }
      if (act === 'reset') { voPick(null, a); return; }
      if (act === 'style') { chooseStyle(); return; }
      if (act === 'remove') { S.own = null; drawOwn(); state(); try { o.onOwn && o.onOwn(null, { from: 'remove' }); } catch (err) { console.error(err); } return; }
      if (act === 'make') { try { o.onOwn && o.onOwn(S.own, { from: 'make' }); } catch (err) { console.error(err); } return; }
      if (act === 'rec-use') {
        const row = a.closest('[data-r]'), v = S.restView && S.restView[+row.dataset.r];
        if (!v) return;
        S.own = v; drawOwn(); state();
        try { o.onOwn && o.onOwn(v, { from: 'recent' }); } catch (err) { console.error(err); }
        return;
      }
      const row = a.closest('.vo-row'), it = row && S.view && S.view[+row.dataset.i];
      if (!it) return;
      if (act === 'fav') {
        const on = toggleFav(it.p, it.v);
        if (S.fav) { drawList(); drawLibHead(); return; }
        a.classList.toggle('on', on);
        a.setAttribute('aria-pressed', String(on));
        a.setAttribute('aria-label', `${on ? 'Remove' : 'Add'} ${voSplit(it.v.name)[0]} ${on ? 'from' : 'to'} favourites`);
        a.innerHTML = icon(on ? 'heart-fill' : 'heart', 16);
        drawLibHead();
        return;
      }
      if (act === 'use') {
        if (a.getAttribute('aria-disabled') === 'true') { showErr(voProv(it.p).why || 'This voice service has no key in .env.'); return; }
        if (row.classList.contains('on')) return;
        voPick({ provider: it.p, voice_id: it.v.id, voice_name: it.v.name, gender: it.v.gender }, a, { fromRow: true }, it.v);
      }
      return;
    }
    const prov = e.target.closest('.vo-prov');
    if (prov) {
      if (prov.dataset.fav) {
        if (S.fav) return;
        S.fav = true; stopVoiceSample(); showErr('');
        drawLibHead(); drawList();
        return;
      }
      const p = voProv(prov.dataset.k);
      if (!p.ok && !p.clonable) { showErr(p.why || 'This voice service has no key in .env.'); return; }
      showErr('');
      if (!S.fav && p.key === S.lib.provider) return;
      const was = S.lib.provider;
      S.fav = false;
      S.lib.provider = p.key;
      if (was !== p.key) S.lib.source = p.ok ? '' : 'clone';      // (nothing installed yet: straight to the clone form)
      stopVoiceSample();
      drawLibHead(); voFetch(true);
      return;
    }
    const cgo = e.target.closest('.vo-cl-go');
    if (cgo) { cloneGo(cgo); return; }
    const src = e.target.closest('.vo-srcs [data-s]');
    if (src) {
      if (src.dataset.s === S.lib.source) return;
      S.lib.source = src.dataset.s;
      drawLibHead(); voFetch(true);
      return;
    }
    const g = e.target.closest('.vo-gender [data-g]');
    if (g) {
      if (g.dataset.g === S.gender) return;
      S.gender = g.dataset.g;
      drawLibHead(); voFetch(true);
      return;
    }
    if (e.target.closest('.vo-lang')) { S.lang = !S.lang; drawLibHead(); voFetch(true); return; }
    if (e.target.closest('.vo-id-use')) {
      const id = q('.vo-id').value.trim();
      if (id) voPick({ provider: S.lib.provider, voice_id: id, voice_name: id }, e.target.closest('.vo-id-use'), { fromPaste: true });
    }
  });
  q('.vo-id').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); q('.vo-id-use').click(); } });
  input.addEventListener('input', () => { if (S.fav) drawList(); else refetch(); });
  more.addEventListener('click', () => { if (more.disabled) return; S.lib.page += 1; voFetch(false); });
  q('.vo-msel').addEventListener('change', async e => {                // Model: saved to .env like Models & Keys
    const m = voProv(S.lib.provider).models || {};
    if (!m.env) return;
    const value = e.target.value;
    try {
      if (value) await api('/api/studio/settings', { body: { values: { [m.env]: value } } });
      else await api('/api/studio/settings', { body: { values: {}, remove: [m.env] } });
      m.current = value || (m.options[0] || {}).value || '';
      const o = (m.options || []).find(x => x.value === value);
      ui.toast(`Model · ${(o && o.label) || value}`, { kind: 'ok', description: 'Used from the next video on.', timeout: 2600 });
    } catch (err) {
      ui.toast('The model was not saved', { kind: 'warn', description: (err && err.message) || '' });
    }
  });
  q('.vo-srcs').addEventListener('keydown', e => {                     // arrow keys between the source tabs
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const tabs = $$('.tab', q('.vo-srcs')), i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    e.preventDefault();
    tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length].focus();
  });
  fileIn.addEventListener('change', e => { const f = e.target.files && e.target.files[0]; e.target.value = ''; upload(f); });
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); if (!S.uploading) drop.classList.add('drag'); }));
  drop.addEventListener('dragleave', e => { if (!drop.contains(e.relatedTarget)) drop.classList.remove('drag'); });
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('drag'); upload((e.dataTransfer && e.dataTransfer.files || [])[0]); });

  // first paint
  drawMode(); drawCurrent(); drawOwn();
  q('.vo-provs').innerHTML = '<div class="skeleton vo-prov-sk"></div>'.repeat(3);
  list.replaceChildren(ui.skeleton('row', 6));
  loadChannel();
  loadVoice();
  if (S.mode === 'own') loadRecent();

  return {
    el,
    setStyle, setMode,
    get mode() { return S.mode; },
    get style() { return S.style; },
    get styleLabel() { return S.chLabel || S.style; },
    get own() { return S.own; },
    get voice() { return voCur(); },
    get data() { return S.VO; },
    /** save:false only: the voice picked here (null = none yet, the style's is shown) */
    get selected() { return S.sel; },
    focusSearch() { if (S.mode === 'ai') input.focus({ preventScroll: true }); },
    setOwn(b) { if (S.destroyed || S.uploading) return; S.own = b && b.id ? { ...b } : null; drawOwn(); state(); },
    destroy() {
      S.destroyed = true;
      refetch.cancel && refetch.cancel();
      stopVoiceSample();
      $$('audio', el).forEach(a => { try { a.pause(); } catch { /* ignore */ } });
    },
  };
}

// ── the picker (the composer's Voice pill and the "My own voiceover" quick action) ──────────────
/**
 * openVoicePicker({style, mode:'ai'|'own', byo, onPicked(voice, data), onOwn(byo|null)}) → {close, el}
 * AI: picking a row saves it for the style (POST /api/voice/pick), closes and calls onPicked; the footer
 *     button keeps the voice in use (onPicked without a request). Reset calls onPicked with the channel's own.
 * Own: an upload or a recent recording calls onOwn(byo) at once ({id, name, seconds, at}); Remove → onOwn(null).
 * byo (extra) = the recording the composer already holds, so the picker shows it (left out: read from draft.byo).
 * save:false (extra; the brand editor, with purpose:'brand' and current {provider, voice_id, voice_name, gender}):
 *     nothing is saved — a row or a pasted id calls onPicked({provider, id, name, gender, …}, null) and closes;
 *     no Reset, no "My own voiceover". The footer button hands over the voice shown (data null once one is picked).
 * onClose (extra): called when the picker closes, however it closes.
 */
export function openVoicePicker({ style, mode = 'ai', byo, onPicked, onOwn, save = true, purpose = '', current = null, onClose } = {}) {
  const noSave = save === false;
  if (noSave) mode = 'ai';
  let panel = null;
  const foot = h(`<div style="display:contents">
    <span class="left vo-foot-note"></span>
    <button type="button" class="btn ghost" data-a="close">Close</button>
    <button type="button" class="btn primary" data-a="use"></button>
  </div>`);
  const m = ui.modal({
    title: 'Voice', subtitle: ' ', body: '', footer: foot, size: 'lg', className: 'vo-picker',
    initialFocus: () => (panel && panel.mode === 'ai' && canHover() ? $('.vo-search input', panel.el) : null),
    onClose: () => {
      if (panel) panel.destroy();
      try { onClose && onClose(); } catch (e) { console.error(e); }
    },
  });
  const sub = $('.modal-head p', m.el);
  const useBtn = $('[data-a=use]', foot);
  const firstName = v => voSplit((v && v.name) || '')[0];
  const sync = () => {
    if (!panel) return;
    if (sub) {
      sub.textContent = noSave
        ? (purpose === 'brand' ? `for this brand — set for ${panel.styleLabel} only when you send a video with it` : `for ${panel.styleLabel}`)
        : panel.mode === 'own' ? `Your recording, in ${panel.styleLabel}’s look` : `for ${panel.styleLabel} — every video in this style speaks with it`;
    }
    if (panel.mode === 'own') {
      useBtn.innerHTML = `${icon('check', 16)}<span>Use this recording</span>`;
      useBtn.disabled = !panel.own;
    } else {
      const v = panel.voice;
      useBtn.innerHTML = `${icon('check', 16)}<span>${v ? `Use ${esc(firstName(v))}` : 'Use this voice'}</span>`;
      useBtn.disabled = !v;
    }
  };
  // the picker closes BEFORE the caller hears of the pick: a caller that redraws its trigger (the voice line, the
  // brand editor) then finds focus already back on it, and keeps it there (the style / avatar pickers do the same)
  panel = createVoicePanel({
    style, mode, byo, context: 'picker', save, purpose, current,
    onState: sync,
    onPicked: (v, data, info) => {
      if (v) {
        ui.toast(info.local ? `Voice · ${firstName(v)}${purpose === 'brand' ? ' — for this brand' : ''}`
          : info.reset ? `Back to ${firstName(v)} — the channel’s own voice` : `Voice · ${firstName(v)} — kept for ${panel.styleLabel}`, { kind: 'ok', timeout: 2600 });
      }
      if (!info.reset) m.close();
      try { onPicked && onPicked(v, data); } catch (e) { console.error(e); }
    },
    onOwn: (b, info) => {
      if (info.from === 'recent') m.close();
      try { onOwn && onOwn(b); } catch (e) { console.error(e); }
    },
  });
  m.body.append(panel.el);
  if (byo === undefined && !noSave) {                         // not passed: show the recording the composer holds
    import('../draft.js').then(D => { const b = D.draft && D.draft.byo; if (b && b.id && !panel.own) panel.setOwn(b); }).catch(() => {});
  }
  useBtn.addEventListener('click', () => {
    if (panel.mode === 'own') {
      if (!panel.own) return;
      const b = panel.own;
      m.close();
      try { onOwn && onOwn(b); } catch (e) { console.error(e); }
    } else {
      const v = panel.voice;
      if (!v) return;
      const data = noSave && panel.selected ? null : panel.data;
      m.close();
      try { onPicked && onPicked(v, data); } catch (e) { console.error(e); }
    }
  });
  $('[data-a=close]', foot).addEventListener('click', () => m.close());
  sync();
  return { close: m.close, el: m.el };
}

// ── a compact voice line for other places (the style detail sheet) ─────────────────────────────
/** mountVoiceLine(host, style) — GET /api/voice?style=, ▶ sample, "Change" opens the picker. → {reload} */
export function mountVoiceLine(host, style) {
  let seq = 0;
  const draw = (d, err) => {
    const cur = d ? (d.pick || d.default) : null;
    if (!d) {
      host.innerHTML = `<div class="vo-line"><div class="vo-line-main"><b>The voice did not load</b><span>${esc(err || 'Is Frontier still running?')}</span></div>
        <button type="button" class="btn sm" data-a="retry">${icon('refresh', 14)}<span>Try again</span></button></div>`;
      return;
    }
    if (!cur) {
      host.innerHTML = `<div class="vo-line">${avHTML('?')}<div class="vo-line-main"><b>No voice yet</b><span>This channel names no voice — pick one.</span></div>
        <button type="button" class="btn sm" data-a="change">Pick a voice</button></div>`;
      return;
    }
    const [nm, what] = voSplit(cur.name);
    const prov = (d.providers || []).find(p => p.key === cur.provider) || { label: cur.provider || '—' };
    const speaking = d.speaking && d.speaking !== cur.provider ? (d.providers || []).find(p => p.key === d.speaking) : null;
    host.innerHTML = `<div class="vo-line">${avHTML(nm)}
      <div class="vo-line-main"><b>${esc(nm)}${what ? ` <span>— ${esc(what)}</span>` : ''}</b>
        <span>${esc(prov.label)} · ${d.pick ? 'your pick for this channel' : 'this channel’s own voice'}${voMeta(cur) ? ' · ' + esc(voMeta(cur)) : ''}${speaking ? ` — no ${esc(prov.label)} key here, ${esc(speaking.label)} reads it` : ''}</span></div>
      <div class="vo-line-acts">${playBtnHTML(cur.preview, nm)}<button type="button" class="btn sm" data-a="change">Change</button></div></div>`;
    rebindPlaying(host);
  };
  const focusLine = () => { const b = $('[data-a=change]', host) || $('[data-a=retry]', host); if (b) b.focus({ preventScroll: true }); };
  // quiet: no skeleton (after a pick). A redraw keeps the keyboard on the line's button when it was there.
  const load = async ({ quiet = false } = {}) => {
    const my = ++seq;
    const had = host.contains(document.activeElement);
    if (!quiet) host.innerHTML = ui.skeleton('row', 1).outerHTML;
    let d = null, err = '';
    try { d = await api('/api/voice?style=' + encodeURIComponent(style)); } catch (e) { err = (e && e.message) || ''; }
    if (my !== seq || !host.isConnected) return;
    const ae = document.activeElement;
    const keep = host.contains(ae) || (had && (!ae || ae === document.body));
    draw(d, err);
    if (keep) focusLine();
  };
  host.addEventListener('click', e => {
    const play = e.target.closest('.vo-play');
    if (play) { togglePlay(play, play.dataset.u); return; }
    const a = e.target.closest('[data-a]');
    if (!a) return;
    if (a.dataset.a === 'retry') load();
    else if (a.dataset.a === 'change') {
      stopVoiceSample();
      openVoicePicker({
        style, mode: 'ai',
        onPicked: (v, data) => { bus.emit('pick-voice', { style, mode: 'ai', voice: v, byo: null, data }); load({ quiet: true }); },
        // a Reset redraws the line while the picker is still open, so the button it would return to is gone
        onClose: () => setTimeout(() => {
          const ae = document.activeElement;
          if (host.isConnected && (!ae || ae === document.body || !ae.isConnected || ae.closest('.ov.closing'))) focusLine();
        }, 0),
      });
    }
  });
  load();
  return { reload: load };
}

// ── the page ──────────────────────────────────────────────────────────────────────────────────
let PAGE = null;
function syncUrl(style, mode) {
  if (!/^#\/voices(\?|$)/.test(location.hash || '')) return;      // never rewrite another page's hash
  const qs = new URLSearchParams();
  if (style) qs.set('style', style);
  if (mode === 'own') qs.set('mode', 'own');
  const target = '#/voices' + (qs.toString() ? '?' + qs : '');
  if (location.hash !== target) history.replaceState(null, '', target);
}
async function defaultStyle(asked) {
  let d = null;
  try { d = await getChannels(); } catch { return asked || ''; }
  const ok = n => !!(n && d.byName[n]);
  if (ok(asked)) return asked;
  try {
    const m = await import('../draft.js');
    const c = typeof m.channel === 'function' ? m.channel() : null;
    if (c && ok(c.name)) return c.name;
  } catch { /* the composer's draft is not there yet */ }
  const tab = ls.raw('fr.tab', 'production') || 'production';
  const saved = ls.raw('fr.ch.' + tab, '') || ls.raw('fr.ch', '');
  if (ok(saved)) return saved;
  const first = d.channels.find(c => c.auto_style) || d.channels[0];
  return first ? first.name : (asked || '');
}
export default {
  id: 'voices',
  title: 'Voices',
  icon: 'voice',
  async render(root, route) {
    const view = h(`<div class="page vo-page">
      <header class="page-head">
        <div class="ph-icon">${icon('voice', 20)}</div>
        <div class="ph-text"><h1>Voices</h1><p>Who reads your videos. Every style keeps its own voice — here, in Claude Code and on the render farm. Or bring your own recording.</p></div>
      </header>
      <div class="vo-host">${ui.skeleton('row', 4).outerHTML}</div>
    </div>`);
    root.append(view);
    const P = { panel: null };
    PAGE = P;
    const query = (route && route.query) || {};
    const style = await defaultStyle(query.style || '');
    if (PAGE !== P) return () => {};
    P.panel = createVoicePanel({
      style, mode: query.mode === 'own' ? 'own' : 'ai', context: 'page',
      onPicked: (v, data, info) => {
        if (v) ui.toast(info.reset ? `Back to ${voSplit(v.name)[0]} — the channel’s own voice` : `Voice · ${voSplit(v.name)[0]} — kept for ${P.panel.styleLabel}`, { kind: 'ok', timeout: 2600 });
        bus.emit('pick-voice', { style: P.panel.style, mode: 'ai', voice: v, byo: null, data });
      },
      onOwn: async (b, info) => {
        if (info.from !== 'make' || !b) return;
        let D = null;
        try { D = await import('../draft.js'); } catch { D = null; }
        if (!D || typeof D.setOwnVoiceover !== 'function') {
          ui.toast('The composer did not load', { kind: 'warn', description: 'On Home, open My own voiceover — this recording is under “Uploaded before”.' });
          return;
        }
        try { D.setOwnVoiceover(b); } catch (e) { console.error(e); }
        ui.toast(`Voiceover · ${b.name || b.id}`, { kind: 'ok', description: `${mmss(b.seconds)} — the video is this long`, timeout: 3200 });
        router.go('/');
      },
      onStyleChange: st => syncUrl(st, P.panel && P.panel.mode),
      onModeChange: md => syncUrl(P.panel && P.panel.style, md),
    });
    $('.vo-host', view).replaceChildren(P.panel.el);
    syncUrl(style, P.panel.mode);
    return () => {
      if (P.panel) P.panel.destroy();
      if (PAGE === P) PAGE = null;
    };
  },
  /** same page, new query: ?style=<name> switches the style, ?mode=own the segment */
  update(route) {
    const P = PAGE;
    if (!P || !P.panel) return;
    const qy = (route && route.query) || {};
    if (qy.style && qy.style !== P.panel.style) P.panel.setStyle(qy.style);
    P.panel.setMode(qy.mode === 'own' ? 'own' : 'ai');
  },
};
