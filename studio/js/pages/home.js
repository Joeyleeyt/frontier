// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/home.js (P1) — Home / Create
// "What will you make today?": the quick-action cards, the composer (title, script, the pills (Quality too), Studio,
// Local/Cloud, send), the live estimate and validation callouts, Recent Generations, Explore styles, the
// first-run checklist and the room tinted by the picked style. The model behind it is draft.js.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, esc, icon, ui, bus, api, fmt, notify, router, platform, reducedMotion, isMobile } from '../core.js';
import * as D from '../draft.js';
import * as P from '../composer/pickers.js';
import { openLength, openQuality, openLanguage, openBrand, openStudio, openCloud, openPlus, brandDot, cloudWhyNot } from '../composer/popovers.js';
import { openOptions } from '../composer/options.js';
import { openExtra, openScript } from '../composer/modals.js';
import { openFormat, attachScriptPaste, readDocInto } from '../composer/scriptfmt.js';
import { openThumbRef } from '../composer/thumbref.js';
import { mountRecent } from '../composer/recent.js';
import { mountRail, styleSample } from '../composer/rail.js';
import { mountChecklist } from '../composer/checklist.js';
import { estimateHtml } from '../composer/estimate.js';
import { mountPower } from '../composer/power.js';
import { tintFor, clearTint } from '../composer/ambient.js';
import { splitLabel, stylePictureHtml, wirePosters, hueOf, mmss, wordCount, grabStill, cachedStill } from '../composer/util.js';

const AUDIO_EXT = /\.(mp3|wav|m4a|aac|flac|ogg|opus|webm|aif|aiff|wma|mp4|mov|m4v|mkv)$/i;
const TEXT_EXT = /\.(txt|md|markdown|text)$/i;
const chev = () => `<span class="chev">${icon('chevron-down', 14)}</span>`;

const TEMPLATE = () => `<div class="page home">
  <section class="hm-hero">
    <h1 class="display hm-display">What will you <span class="serif">make</span> today?</h1>
    <p class="hm-subline">Type a title. Get a finished video.</p>
  </section>

  <div class="hm-qa" role="group" aria-label="Quick actions">
    <div class="qa-card" data-qa="avatar">
      <button type="button" class="qa-main"><span class="icon-tile qa-tile">${icon('avatar', 18)}</span>
        <span class="qa-text"><b>Use AI avatar</b><small>A presenter opens the video</small></span></button>
      <button type="button" class="qa-x" hidden aria-label="Turn the presenter off">${icon('x', 12)}</button>
    </div>
    <div class="qa-card" data-qa="shorts">
      <a class="qa-main" href="#/shorts"><span class="icon-tile qa-tile">${icon('zap', 18)}</span>
        <span class="qa-text"><b>Short-form videos</b><small>Any niche, with or without a product</small></span></a>
    </div>
    <div class="qa-card" data-qa="thumb">
      <button type="button" class="qa-main"><span class="icon-tile qa-tile">${icon('image', 18)}</span>
        <span class="qa-text"><b>Match a thumbnail</b><small>Model it on a competitor video</small></span></button>
      <button type="button" class="qa-x" hidden aria-label="Remove the thumbnail reference">${icon('x', 12)}</button>
    </div>
    <div class="qa-card" data-qa="own">
      <button type="button" class="qa-main"><span class="icon-tile qa-tile">${icon('mic', 18)}</span>
        <span class="qa-text"><b>My own voiceover</b><small>Upload a recording</small></span></button>
      <button type="button" class="qa-x" hidden aria-label="Back to an AI voice">${icon('x', 12)}</button>
    </div>
  </div>

  <div class="composer is-loading" id="composer">
    <div class="cmp-drop" aria-hidden="true"><span class="icon-tile accent">${icon('upload', 20)}</span>
      <b>Drop to attach</b><small>A script (.txt), your voiceover (audio or video) or a thumbnail to match</small></div>
    <div class="cmp-tray" role="list" aria-label="Attached to this video" hidden></div>
    <div class="cmp-top">
      <div class="cmp-title-row">
        <label class="sr-only" for="cmpTitle">Video title — one per line makes several</label>
        <textarea id="cmpTitle" class="cmp-title" rows="1" placeholder="Video title — one per line makes several" autocomplete="off" spellcheck="true"></textarea>
        <span class="cmp-count badge accent mono" hidden aria-live="polite"></span>
      </div>
      <p class="cmp-why" hidden>${icon('alert-circle', 14)}<span>Your own voiceover belongs to one video — give it one title.</span></p>
      <div class="cmp-script-row">
        <label class="sr-only" for="cmpScript">Your script — optional</label>
        <textarea id="cmpScript" class="cmp-script" rows="2" placeholder="Paste your script — or leave it empty and Frontier writes one in your channel’s style…" autocomplete="off"></textarea>
        <button type="button" class="btn icon ghost xs cmp-expand" aria-label="Open the script editor" data-tip="Open the script editor">${icon('maximize', 14)}</button>
      </div>
      <div class="cmp-script-meta" hidden></div>
    </div>
    <div class="cmp-bar">
      <button type="button" class="cmp-plus" aria-label="Add to this video" aria-haspopup="menu" aria-expanded="false" data-tip="Add — a script, your voiceover, a thumbnail to match…">${icon('plus', 18)}</button>
      <div class="cmp-pills">
        <button type="button" class="pill cmp-pill" data-pill="style" aria-haspopup="dialog"><span class="thumb sk"></span><span class="label">Style</span>${chev()}</button>
        <button type="button" class="pill cmp-pill" data-pill="voice" aria-haspopup="dialog"><span class="dot sk"></span><span class="label">Voice</span>${chev()}</button>
        <button type="button" class="pill cmp-pill" data-pill="brand" aria-haspopup="listbox" aria-expanded="false"><span class="bdot none"></span><span class="label">No brand</span>${chev()}</button>
        <button type="button" class="pill cmp-pill" data-pill="length" aria-haspopup="dialog" aria-expanded="false">${icon('clock', 15)}<span class="label">10 min</span>${chev()}</button>
        <button type="button" class="pill cmp-pill" data-pill="quality" aria-haspopup="dialog" aria-expanded="false">${icon('star', 15)}<span class="label">High</span>${chev()}</button>
        <button type="button" class="pill cmp-pill" data-pill="language" aria-haspopup="dialog" aria-expanded="false">${icon('globe', 15)}<span class="label">Auto</span>${chev()}</button>
        <button type="button" class="btn icon ghost cmp-opts" aria-label="Options" data-tip="Options — what goes in, subtitles, thumbnails, description">${icon('sliders', 18)}</button>
      </div>
      <div class="cmp-right">
        <button type="button" class="pill text cmp-studio" aria-haspopup="dialog" aria-expanded="false"><span class="label">Production</span>${chev()}</button>
        <button type="button" class="pill cmp-cloud" aria-haspopup="dialog" aria-expanded="false">${icon('cloud', 16)}<span class="label">Local</span></button>
        <button type="button" class="send" aria-label="Make the video" aria-disabled="true">${icon('arrow-up', 20)}</button>
      </div>
    </div>
  </div>

  <div class="hm-under">
    <div class="hm-est"></div>
    <div class="hm-callouts" aria-live="polite"></div>
    <div class="hm-g6" hidden aria-label="Today's GTA 6 video ideas"></div>
  </div>

  <section class="hm-sec hm-check-wrap" hidden></section>
  <section class="hm-sec hm-recent" aria-label="Recent Generations"></section>
  <section class="hm-sec hm-rail-sec" aria-label="Explore styles"></section>
</div>`;

function render(root) {
  root.innerHTML = TEMPLATE();
  const page = $('.home', root);
  const composer = $('#composer', page);
  const titleEl = $('#cmpTitle', page), scriptEl = $('#cmpScript', page);
  const tray = $('.cmp-tray', page), countEl = $('.cmp-count', page), whyEl = $('.cmp-why', page);
  const scriptRow = $('.cmp-script-row', page), scriptMeta = $('.cmp-script-meta', page);
  const pill = k => $(`[data-pill=${k}]`, page);
  const studioBtn = $('.cmp-studio', page), cloudBtn = $('.cmp-cloud', page), sendBtn = $('.send', page);
  const estEl = $('.hm-est', page), calloutsEl = $('.hm-callouts', page);
  const cleanups = [];
  let attempted = false, sending = false, serverErr = null, serverWarn = null, loadErr = null, uploading = null;
  let scriptOpen = false, collapseT = 0, skipHeadings = false;
  let pw = null;                                      // the power banner (composer/power.js)

  // ── text fields ───────────────────────────────────────────────────────────────────────────
  const grow = (ta, min, max, lh) => {
    ta.style.height = 'auto';
    const pad = parseFloat(getComputedStyle(ta).paddingTop || 0) + parseFloat(getComputedStyle(ta).paddingBottom || 0);
    const hgt = Math.min(Math.max(ta.scrollHeight, min * lh + pad), max * lh + pad);
    ta.style.height = `${hgt}px`;
    ta.style.overflowY = ta.scrollHeight > max * lh + pad + 1 ? 'auto' : 'hidden';
  };
  const growTitle = () => grow(titleEl, 1, 6, 28);
  const growScript = () => grow(scriptEl, 2, 10, 22);
  titleEl.value = D.draft.title;
  scriptEl.value = D.draft.script;
  titleEl.addEventListener('input', () => { serverErr = null; D.set({ title: titleEl.value }); growTitle(); });
  scriptEl.addEventListener('input', () => { serverErr = null; D.set({ script: scriptEl.value }); growScript(); });
  const writeScript = text => { serverErr = null; scriptEl.value = text; D.set({ script: text }); growScript(); };
  attachScriptPaste(scriptEl, { write: writeScript, check: () => openFormat() });

  // the script field folds into a chip when it holds a script and you are elsewhere
  const setScriptOpen = open => {
    scriptOpen = open;
    const hasScript = !!D.draft.script.trim();
    scriptRow.hidden = hasScript && !open;
    if (!scriptRow.hidden) requestAnimationFrame(growScript);
    drawTray();
  };
  scriptRow.addEventListener('focusin', () => { clearTimeout(collapseT); if (!scriptOpen) { scriptOpen = true; drawTray(); } });
  scriptRow.addEventListener('focusout', e => {
    if (scriptRow.contains(e.relatedTarget)) return;
    clearTimeout(collapseT);
    collapseT = setTimeout(() => { if (!scriptRow.contains(document.activeElement)) setScriptOpen(false); }, 140);
  });
  const focusScript = () => { setScriptOpen(true); requestAnimationFrame(() => { scriptEl.focus(); scriptEl.setSelectionRange(scriptEl.value.length, scriptEl.value.length); }); };
  $('.cmp-expand', page).addEventListener('mousedown', e => e.preventDefault());
  $('.cmp-expand', page).addEventListener('click', () => openScript());

  // ── pills ─────────────────────────────────────────────────────────────────────────────────
  function drawStyle() {
    const b = pill('style'), c = D.channel(), ai = D.isAI();
    if (!c) {
      b.innerHTML = `${icon('styles', 16)}<span class="label">${D.draft.ready ? 'No styles here' : 'Style'}</span>${chev()}`;
      b.removeAttribute('data-tip');
      b.setAttribute('aria-label', 'Style');
      return;
    }
    const [nm, sub] = splitLabel(c.label || c.name);
    const src = styleSample(c);
    b.innerHTML = `${stylePictureHtml(c, src, { cls: 'thumb', small: true })}<span class="label">${esc(ai ? '✨ AI Style' : nm)}</span>${chev()}`;
    wirePosters(b, D.catalog().byName, { small: true });
    if (!c.reference && c.sample && !cachedStill(src)) grabStill(src).then(u => { if (u && D.draft.style === c.name) drawStyle(); });
    const tip = ai ? D.AI_SHORT : (sub || c.tagline || '');
    b.dataset.tip = `${ai ? '✨ AI Style' : nm}${tip ? `\n${tip}` : ''}\nClick to browse every style`;
    b.setAttribute('aria-label', `Style: ${ai ? 'AI Style' : nm}. Change the style`);
  }
  function drawVoice() {
    const b = pill('voice'), v = D.voiceInfo();
    b.classList.toggle('warn', !!(v.noKey && v.mode === 'ai') || !!v.missing);
    if (v.mode === 'own') {
      b.innerHTML = `${icon('mic', 16)}<span class="label">${esc(v.missing ? 'My voiceover' : v.label)}</span>${v.missing ? '' : `<span class="pill-meta mono">${esc(mmss(v.seconds))}</span>`}${chev()}`;
      b.dataset.tip = v.missing ? 'Your own voiceover — upload a recording first' : `${v.name}\n${v.sub}`;
      b.setAttribute('aria-label', `Voice: your own voiceover${v.missing ? ', not uploaded yet' : ''}. Change the voice`);
      return;
    }
    if (v.loading && !D.draft.vo) {
      b.innerHTML = `<span class="dot sk"></span><span class="label">Voice</span>${chev()}`;
      b.removeAttribute('data-tip');
      return;
    }
    const hue = hueOf(v.name || v.label || 'voice');
    b.innerHTML = `<span class="dot" style="background:linear-gradient(135deg,hsl(${hue} 70% 62%),hsl(${(hue + 50) % 360} 72% 44%))"></span><span class="label">${esc(v.label)}</span>${v.pending ? `<span class="pill-flag" aria-hidden="true">${icon('brand', 12)}</span>` : ''}${chev()}`;
    const tip = [v.name || v.label, v.what && !String(v.name || '').includes(v.what) ? v.what : '', v.sub, v.noKey ? 'No voice service key in .env — add one in Models & Keys, or use your own voiceover.' : '', v.error ? `The voice did not load: ${v.error}` : ''].filter(Boolean);
    b.dataset.tip = tip.join('\n');
    b.setAttribute('aria-label', `Voice: ${v.label}. Change the voice`);
  }
  function drawBrand() {
    const b = pill('brand'), br = D.draft.brandObj;
    b.innerHTML = `${brandDot(br)}<span class="label">${esc(br ? br.name : 'No brand')}</span>${chev()}`;
    b.dataset.tip = br ? `Brand profile: ${br.name}\nIts style, voice, presenter and script persona are set` : 'Brand profile — your channel’s defaults in one pick';
    b.setAttribute('aria-label', `Brand profile: ${br ? br.name : 'none'}`);
  }
  function drawLength() {
    const b = pill('length'), src = D.lengthSource();
    const label = src === 'voiceover' ? mmss(D.draft.byo.seconds) : src === 'script' ? 'Set by script' : `${D.draft.minutes} min`;
    b.innerHTML = `${icon(src === 'length' ? 'clock' : src === 'script' ? 'type' : 'mic', 15)}<span class="label">${esc(label)}</span>${chev()}`;
    b.classList.toggle('derived', src !== 'length');
    b.dataset.tip = src === 'voiceover' ? 'Your own voiceover sets the length'
      : src === 'script' ? `Your script sets the length — ≈ ${fmt.mins(D.estimate().minutes)}` : 'Length of the video';
    b.setAttribute('aria-label', `Length: ${label}`);
  }
  function drawQuality() {
    // the Quality dial (quality.py): 1-10 for this video, remembered per channel; hidden while the dial is off
    const b = pill('quality'), info = D.qualityInfo(), n = D.qualityLevel(), t = D.qualityTier(n);
    b.hidden = !info.on;
    b.innerHTML = `${icon('star', 15)}<span class="label">${esc(t.label)}</span><span class="pill-meta mono">${n}</span>${chev()}`;
    b.dataset.tip = `Quality ${n}/10 — ${t.label}\n${t.line}\nHigher takes longer; ${info.default} is the default`;
    b.setAttribute('aria-label', `Quality: ${n} of 10, ${t.label}. Change the quality`);
  }
  function drawLanguage() {
    const b = pill('language'), L = D.languageInfo();
    b.innerHTML = `${icon('globe', 15)}<span class="label">${esc(L.label)}</span>${L.warn || L.scriptWins ? '<span class="pill-warn" aria-hidden="true"></span>' : ''}${chev()}`;
    b.classList.toggle('derived', L.auto);
    b.dataset.tip = L.tip;
    b.setAttribute('aria-label', `Language: ${L.label}. Change the language`);
  }
  function drawStudio() {
    const s = D.studioOf();
    studioBtn.innerHTML = `<span class="label">${esc(s.short)}</span>${chev()}`;
    studioBtn.dataset.tip = `${s.label}\n${s.line}`;
    studioBtn.setAttribute('aria-label', `Studio: ${s.label}. Change the studio`);
  }
  function drawCloud() {
    const on = D.farmOn(), wanted = D.draft.cloud;
    const why = wanted && !on ? cloudWhyNot() : '';
    const modal = !on && D.draft.modal && !D.draft.cloud, mOn = modal && D.modalOn(), mWhy = modal ? D.modalWhyNot() : '';
    cloudBtn.classList.toggle('on', on || mOn);
    cloudBtn.innerHTML = `${icon(modal ? 'zap' : 'cloud', 16)}<span class="label">${on ? 'Cloud' : modal ? 'Local + Modal' : 'Local'}</span>${why || mWhy ? '<span class="pill-warn" aria-hidden="true"></span>' : ''}`;
    cloudBtn.dataset.tip = on ? 'Cloud: close the laptop — a rented machine makes it'
      : modal ? `Local + Modal: made here, the final render on Modal${mWhy ? `\nModal is off for this one — ${mWhy}` : ''}`
        : `Local: keep this computer on${why ? `\nCloud is off for this one — ${why}` : ''}`;
    cloudBtn.setAttribute('aria-label', `Renders: ${on ? 'in the cloud' : modal ? 'here, finished on Modal' : 'on this computer'}. Change where it renders`);
  }

  // ── quick-action cards ────────────────────────────────────────────────────────────────────
  function setCard(k, { on, sub, tile, xLabel }) {
    const card = $(`[data-qa=${k}]`, page);
    card.classList.toggle('on', !!on);
    $('.qa-main', card).setAttribute('aria-pressed', String(!!on));
    const small = $('.qa-text small', card);
    if (small.textContent !== sub) { small.textContent = sub; small.classList.remove('swap'); void small.offsetWidth; if (!reducedMotion()) small.classList.add('swap'); }
    const t = $('.qa-tile', card);
    const fallback = () => icon(k === 'avatar' ? 'avatar' : k === 'thumb' ? 'image' : 'mic', 18);
    if (tile && t.dataset.src !== tile && t.dataset.bad !== tile) {
      t.dataset.src = tile;
      t.innerHTML = `<img src="${esc(tile)}" alt="" loading="lazy">`;
      t.firstElementChild.addEventListener('error', () => { t.dataset.bad = tile; t.dataset.src = ''; t.innerHTML = fallback(); }, { once: true });
    }
    if (!tile && t.dataset.src) { t.dataset.src = ''; t.innerHTML = fallback(); }
    const x = $('.qa-x', card);
    x.hidden = !on;
    if (xLabel) x.setAttribute('aria-label', xLabel);
  }
  function drawQA() {
    const a = D.avatarInfo();
    setCard('avatar', {
      on: a.on,
      sub: a.on && a.name ? `${a.name} · ${a.seconds} s${a.count > 1 ? ` · ${a.count}×` : ''}`
        : !a.ok && (a.offered || D.draft.tab === 'avatar') ? 'Connect HeyGen in Models & Keys'
        : a.offered ? 'A presenter opens the video' : 'Switches to the AI Avatar studio',
      tile: a.on && a.image ? a.image : '', xLabel: 'Turn the presenter off',
    });
    // why the presenter is off, in the server's own words (HeyGen first; WaveSpeed or kie.ai as the fallback)
    const avMain = $('[data-qa=avatar] .qa-main', page);
    if (!a.ok && a.why) avMain.dataset.tip = a.why; else delete avMain.dataset.tip;
    const r = D.draft.thumbRef;
    setCard('thumb', { on: !!r, sub: r ? (r.title || (r.source === 'youtube' ? 'YouTube thumbnail' : 'Your picture')) : 'Model it on a competitor video', tile: r ? r.image : '' });
    const own = D.draft.voMode === 'own' && D.draft.byo;
    setCard('own', { on: !!own, sub: own ? `${D.draft.byo.name} · ${mmss(D.draft.byo.seconds)}` : (uploading ? `Uploading ${uploading.name}…` : 'Upload a recording') });
  }
  $('[data-qa=avatar] .qa-main', page).addEventListener('click', () => P.pickAvatar());
  $('[data-qa=avatar] .qa-x', page).addEventListener('click', () => { D.setFeat('avatar', false); ui.toast('Presenter off for this style', { kind: 'info', timeout: 2200 }); });
  $('[data-qa=thumb] .qa-main', page).addEventListener('click', () => openThumbRef());
  $('[data-qa=thumb] .qa-x', page).addEventListener('click', () => D.set({ thumbRef: null }));
  $('[data-qa=own] .qa-main', page).addEventListener('click', () => P.pickVoice('own'));
  $('[data-qa=own] .qa-x', page).addEventListener('click', () => { D.setOwnVoiceover(null); D.setVoiceMode('ai'); });

  // ── attachment tray ───────────────────────────────────────────────────────────────────────
  function chip(kind, inner, { x = '', tip = '', busy = false } = {}) {
    return `<span class="tchip${busy ? ' busy' : ''}" role="listitem" data-chip="${kind}">
      <button type="button" class="tchip-main"${tip ? ` data-tip="${esc(tip)}"` : ''}>${inner}</button>
      ${x ? `<button type="button" class="tchip-x" aria-label="${esc(x)}">${icon('x', 12)}</button>` : ''}</span>`;
  }
  function drawTray() {
    const parts = [];
    const script = D.draft.script.trim();
    if (script && !scriptOpen) {
      const w = wordCount(script);
      parts.push(chip('script', `${icon('type', 14)}<span>Script · <span class="mono">${fmt.num(w)}</span> ${w === 1 ? 'word' : 'words'}</span>`, { x: 'Remove the script', tip: script.slice(0, 160) + (script.length > 160 ? '…' : '') }));
    }
    if (uploading) parts.push(chip('upload', `<span class="spinner"></span><span>Uploading ${esc(uploading.name)}…</span>`, { busy: true }));
    if (D.draft.voMode === 'own' && D.draft.byo) parts.push(chip('byo', `${icon('mic', 14)}<span>Voiceover · <span class="mono">${mmss(D.draft.byo.seconds)}</span></span>`, { x: 'Remove your voiceover', tip: D.draft.byo.name }));
    if (D.draft.thumbRef) parts.push(chip('thumb', `<img class="tchip-img" src="${esc(D.draft.thumbRef.image)}" alt=""><span>Thumbnail reference</span>`, { x: 'Remove the thumbnail reference', tip: D.draft.thumbRef.title || '' }));
    const ci = D.characterInfo();
    if (ci.uses && ci.rel) parts.push(chip('character', `${ci.src ? `<img class="tchip-img tall" src="${esc(ci.src)}" alt="">` : icon('user', 14)}<span>Character · ${esc(ci.label)}</span>`, { x: ci.own ? '' : 'Back to this channel’s own character', tip: (ci.text || '').slice(0, 160) }));
    const pi = D.productInfo();
    if (pi) parts.push(chip('product', `${icon('box', 14)}<span>Product · ${esc(pi.title)} <span class="mono">×${pi.plugs}</span></span>`, { x: 'Sell nothing in this video' }));
    if (D.draft.extra.trim()) parts.push(chip('extra', `${icon('wand', 14)}<span>Extra instructions</span>`, { x: 'Remove the extra instructions', tip: D.draft.extra.trim().slice(0, 200) + (D.draft.extra.trim().length > 200 ? '…' : '') }));
    tray.hidden = !parts.length;
    const html = parts.join('');
    if (tray.dataset.html !== html) {
      tray.dataset.html = html;
      tray.innerHTML = html;
      for (const im of tray.querySelectorAll('img.tchip-img')) im.addEventListener('error', () => im.remove(), { once: true });
    }
  }
  function undoToast(text, restore) { ui.toast(text, { kind: 'info', timeout: 6000, action: { label: 'Undo', fn: restore } }); }
  tray.addEventListener('click', e => {
    const c = e.target.closest('.tchip');
    if (!c) return;
    const kind = c.dataset.chip, isX = !!e.target.closest('.tchip-x');
    if (kind === 'script') {
      if (isX) { const old = D.draft.script; D.set({ script: '' }); scriptEl.value = ''; setScriptOpen(false); undoToast('Script removed', () => { D.set({ script: old }); }); }
      else focusScript();
    } else if (kind === 'byo') {
      if (isX) { D.setOwnVoiceover(null); D.setVoiceMode('ai'); } else P.pickVoice('own');
    } else if (kind === 'thumb') {
      if (isX) D.set({ thumbRef: null }); else openThumbRef();
    } else if (kind === 'character') {
      if (isX) D.resetCharacter(); else P.pickCharacter();
    } else if (kind === 'product') {
      if (isX) D.setProduct(''); else P.pickProduct();
    } else if (kind === 'extra') {
      if (isX) { const old = D.draft.extra; D.set({ extra: '' }); undoToast('Extra instructions removed', () => D.set({ extra: old })); }
      else openExtra();
    }
  });

  // ── title count, script meta, estimate, send ──────────────────────────────────────────────
  function drawCount() {
    const n = D.titleLines().length, own = D.draft.voMode === 'own';
    countEl.hidden = n < 2;
    countEl.textContent = `${n} videos`;
    countEl.classList.toggle('err', own && n > 1);
    whyEl.hidden = !(own && n > 1);
  }
  function drawScriptMeta() {
    const e = D.estimate();
    const has = e.source === 'script';
    scriptMeta.hidden = !has || !scriptOpen;
    if (has) scriptMeta.innerHTML = `<span class="mono">${fmt.num(e.words)}</span> ${e.words === 1 ? 'word' : 'words'} · ≈ <span class="mono">${esc(fmt.mins(e.minutes))}</span> at ${e.wpm} wpm <span class="subtle">· the script sets the length</span>`;
  }
  function drawEstimate() {
    if (!D.draft.ready || !D.channel()) { estEl.innerHTML = ''; return; }
    const html = estimateHtml(D.estimate());
    if (estEl.dataset.html !== html) { estEl.dataset.html = html; estEl.innerHTML = html; }
  }
  function drawSend() {
    const has = D.titleLines().length > 0;
    sendBtn.setAttribute('aria-disabled', String(!has || !D.draft.ready));
    sendBtn.setAttribute('aria-busy', String(sending));
    sendBtn.classList.toggle('loading', sending);
    const cloud = D.farmOn();
    const lbl = cloud ? 'Prepare it here, then render it in the cloud' : 'Make the video';
    sendBtn.setAttribute('aria-label', lbl);
    sendBtn.dataset.tip = has ? `${lbl} ${platform.combo('mod+enter')}` : 'Type a title first';
  }

  // ── callouts (validation + the server's own words) ────────────────────────────────────────
  function fixFor(msg, key) {
    const m = String(msg || '');
    if (key === 'brand-voice') return { label: 'Pick another voice', action: 'voice' };
    if (/already made/i.test(m)) return { label: 'Turn on Redo everything', action: 'force' };
    if (/voiceover is not there/i.test(m)) return { label: 'Upload it again', action: 'own' };
    if (/No channel called/i.test(m)) return { label: 'Pick a style', action: 'style' };
    if (/render farm|farm\/ is not installed|graphics card|FOLIO draws/i.test(m)) return { label: 'Render it here instead', action: 'local' };
    if (/[A-Z0-9_]+_API_KEY|\.env|Models & Keys/.test(m)) return { label: 'Fix in Models & Keys', href: '#/models' };
    if (/^Before this video can start/i.test(m)) return { label: 'Check again', action: 'send' };   // 6.0.2 start check
    if (/not answering|still running/i.test(m)) return { label: 'Try again', action: 'send' };
    return null;
  }
  function calloutHtml(c, i) {
    const ic = c.kind === 'err' ? 'alert-circle' : c.kind === 'warn' ? 'alert' : 'info';
    const fix = c.fix ? (c.fix.href
      ? `<span class="fix">How to fix: <a href="${esc(c.fix.href)}">${esc(c.fix.label)}</a></span>`
      : `<span class="fix">How to fix: <button type="button" class="link" data-fix="${esc(c.fix.action)}">${esc(c.fix.label)}</button></span>`) : '';
    return `<div class="callout ${c.kind} hm-callout" data-i="${i}">${icon(ic, 18)}<div class="callout-body">${c.title ? `<b>${esc(c.title)}</b>` : ''}<span>${esc(c.text)}</span>${fix}</div>
      ${c.dismiss ? `<button type="button" class="btn icon ghost xs hm-callout-x" aria-label="Dismiss">${icon('x', 14)}</button>` : ''}</div>`;
  }
  function renderCallouts() {
    const items = [];
    if (loadErr) items.push({ kind: 'err', title: 'The styles didn’t load', text: loadErr, fix: { label: 'Try again', action: 'reload' } });
    if (serverErr) items.push({ kind: 'err', title: serverErr.client ? '' : 'Frontier couldn’t start this video', text: serverErr.message, fix: serverErr.client ? null : fixFor(serverErr.message, serverErr.key), dismiss: true, key: 'server' });
    if (D.draft.ready) {
      const v = D.validate();
      for (const b of v.block) {
        if (b.key === 'loading' || b.key === 'byo-one') continue;
        if (b.key === 'title' && !attempted) continue;
        if (serverErr && serverErr.client && serverErr.message === b.text) continue;
        items.push({ kind: 'err', text: b.text, fix: b.fix || null });
      }
      for (const w of v.warn) items.push({ kind: 'warn', text: w.text, fix: w.fix || null });
    }
    if (serverWarn) items.push({ kind: 'warn', title: 'Some titles were not added', text: serverWarn, dismiss: true, key: 'serverWarn' });
    const pc = pw && pw.callout();                    // on battery / lid would sleep it: last, never hides a warning
    if (pc) items.push(pc);
    const shown = items.slice(0, 3);
    const html = shown.map(calloutHtml).join('');
    if (calloutsEl.dataset.html === html) return;
    calloutsEl.dataset.html = html;
    calloutsEl.innerHTML = html;
    calloutsEl._items = shown;
  }
  calloutsEl.addEventListener('click', e => {
    const x = e.target.closest('.hm-callout-x');
    if (x) {
      const it = (calloutsEl._items || [])[+x.closest('.hm-callout').dataset.i];
      if (it && it.key === 'server') serverErr = null;
      if (it && it.key === 'serverWarn') serverWarn = null;
      if (it && it.key === 'power' && pw) pw.dismiss();
      renderCallouts();
      return;
    }
    const f = e.target.closest('[data-fix]');
    if (f) runFix(f.dataset.fix, f);
  });
  function runFix(a, el) {
    if (a === 'own') P.pickVoice('own');
    else if (a === 'voice') P.pickVoice('ai');
    else if (a === 'style') P.pickStyle(pill('style'));
    else if (a === 'thumb-on') D.set({ out: { thumb: true } });
    else if (a === 'options') openOptions();
    else if (a === 'force') { D.set({ force: true }); serverErr = null; renderCallouts(); ui.toast('Redo everything is on', { kind: 'warn', description: 'Send again to make it from scratch — its voice and pictures are made again too.' }); }
    else if (a === 'local') { D.setCloud(false); serverErr = null; renderCallouts(); }
    else if (a === 'cloud') {
      D.setCloud(true); serverErr = null; renderCallouts();
      ui.toast('Cloud render on', { kind: 'info', timeout: 2600, description: 'Videos go to the cloud queue — close the laptop.' });
    }
    else if (a === 'send') send();
    else if (a === 'format') openFormat();
    else if (a === 'readdoc') readDocInto(writeScript, () => openFormat());
    else if (a === 'reload') boot();
    if (el && el.isConnected) el.blur();
  }

  // ── send ──────────────────────────────────────────────────────────────────────────────────
  function shake() {
    if (reducedMotion()) return;
    composer.classList.remove('shake'); void composer.offsetWidth; composer.classList.add('shake');
  }
  async function send() {
    if (sending) return;
    if (!D.draft.ready) { ui.toast('One moment — the styles are still loading', { kind: 'info', timeout: 2000 }); return; }
    attempted = true;
    serverErr = null; serverWarn = null;
    const v = D.validate();
    if (v.block.length) {
      renderCallouts(); shake();
      const k = v.block[0].key;
      if (k === 'title' || k === 'byo-one') titleEl.focus();
      return;
    }
    // a channel whose chapters are cards and a pasted script without "##" lines: the headings are added and checked
    // first (composer/scriptfmt.js) — "Make it without headings" goes on as before, once
    if (D.needsHeadings() && !skipHeadings) {
      openFormat({ sending: true, onUse: () => send(), onSkip: () => { skipHeadings = true; send(); } });
      return;
    }
    skipHeadings = false;
    notify.ask();                                     // only asks once, and only from this click
    sending = true; drawSend();
    const titles = D.titleLines();
    try {
      const r = await D.submit();
      attempted = false;
      const first = r.queued[0];
      const name = first ? first.title : titles[0];
      if (r.cloud) {
        ui.toast(r.queued.length > 1 ? `Added ${r.queued.length} videos to the cloud queue` : `Added to the cloud queue · ${name}`, {
          kind: 'ok', description: 'Its script was written here. Start the farm on Cloud Render when you’re ready.',
          action: { label: 'Cloud Render', fn: () => router.go('/cloud') }, timeout: 8000,
        });
      } else {
        ui.toast(r.queued.length > 1 ? `Queued ${r.queued.length} videos` : `Queued · ${name}`, {
          kind: 'ok', description: r.queued.length > 1 ? 'They run one after the other.' : 'You can close the tab — it keeps going.',
          action: first ? { label: 'Watch', fn: () => router.go(`/progress/${encodeURIComponent(first.slug)}`) } : null, timeout: 7000,
        });
      }
      if (r.voice) ui.toast(`Voice ${r.voice.name} is now kept for this style`, { kind: 'info', timeout: 7000, description: 'Voice picks are per style — other videos in it speak with this voice too, until you pick another.' });
      if (r.problems && r.problems.length) serverWarn = r.problems.join(' · ');
      titleEl.value = ''; scriptEl.value = '';
      growTitle(); setScriptOpen(false);
      titleEl.focus({ preventScroll: true });
    } catch (e) {
      serverErr = { message: e.message || String(e), key: e.data && e.data.key, client: !!(e.data && e.data.client) };
      shake();
    } finally {
      sending = false;
      drawSend(); renderCallouts();
    }
  }
  sendBtn.addEventListener('click', () => {
    if (sendBtn.getAttribute('aria-disabled') === 'true' && !D.titleLines().length) {
      attempted = true; renderCallouts(); shake(); titleEl.focus(); return;
    }
    send();
  });

  // ── wiring the bar ────────────────────────────────────────────────────────────────────────
  const plusBtn = $('.cmp-plus', page);
  plusBtn.addEventListener('click', () => openPlus(plusBtn, {
    script: focusScript, own: () => P.pickVoice('own'), thumb: () => openThumbRef(), extra: () => openExtra(),
    character: () => P.pickCharacter(), product: () => P.pickProduct(), options: () => openOptions(),
  }));
  pill('style').addEventListener('click', e => P.pickStyle(e.currentTarget));
  pill('voice').addEventListener('click', () => P.pickVoice(D.draft.voMode));
  pill('brand').addEventListener('click', e => openBrand(e.currentTarget));
  pill('length').addEventListener('click', e => openLength(e.currentTarget));
  pill('quality').addEventListener('click', e => openQuality(e.currentTarget));
  pill('language').addEventListener('click', e => openLanguage(e.currentTarget));
  $('.cmp-opts', page).addEventListener('click', () => openOptions());
  studioBtn.addEventListener('click', () => openStudio(studioBtn));
  cloudBtn.addEventListener('click', () => openCloud(cloudBtn));

  // ── drag & drop onto the composer ─────────────────────────────────────────────────────────
  let dragDepth = 0;
  const hasFiles = e => [...((e.dataTransfer && e.dataTransfer.types) || [])].includes('Files');
  composer.addEventListener('dragenter', e => { if (!hasFiles(e)) return; e.preventDefault(); dragDepth++; composer.classList.add('dragging'); });
  composer.addEventListener('dragover', e => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
  composer.addEventListener('dragleave', e => { if (!hasFiles(e)) return; dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) composer.classList.remove('dragging'); });
  composer.addEventListener('drop', e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); dragDepth = 0; composer.classList.remove('dragging');
    const f = (e.dataTransfer.files || [])[0];
    if (f) attachFile(f);
  });
  async function attachFile(f) {
    const name = f.name || 'file', type = f.type || '';
    if (type.startsWith('image/')) { openThumbRef({ file: f }); return; }
    if (type.startsWith('audio/') || type.startsWith('video/') || AUDIO_EXT.test(name)) { uploadVoiceover(f); return; }
    if (type.startsWith('text/') || TEXT_EXT.test(name)) {
      if (f.size > 2 * 1024 * 1024) { ui.toast('That text file is too big for a script', { kind: 'warn' }); return; }
      const text = await f.text();
      D.set({ script: text.trim() });
      scriptEl.value = D.draft.script;
      setScriptOpen(false);
      ui.toast(`Script attached · ${fmt.num(wordCount(text))} words`, { kind: 'ok', timeout: 2600 });
      return;
    }
    ui.toast('Frontier can’t use that file here', { kind: 'warn', description: 'Drop a script (.txt), a recording (audio or video) or a thumbnail picture.' });
  }
  async function uploadVoiceover(f) {
    if (uploading) return;
    uploading = { name: f.name || 'recording' };
    drawTray(); drawQA();
    const fd = new FormData();
    fd.append('file', f);
    try {
      const r = await api('/api/voiceover', { body: fd });
      if (r.voiceover) {
        D.setOwnVoiceover(r.voiceover);
        ui.toast('Your voiceover is in', { kind: 'ok', description: `${r.voiceover.name} · ${mmss(r.voiceover.seconds)} — the video is this long.` });
      }
    } catch (e) {
      ui.toast('The upload didn’t go through', { kind: 'err', description: e.message || String(e) });
    } finally {
      uploading = null;
      drawTray(); drawQA();
    }
  }

  // ── keyboard ──────────────────────────────────────────────────────────────────────────────
  const focusComposer = () => {
    composer.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center' });
    titleEl.focus({ preventScroll: true });
    const n = titleEl.value.length;
    titleEl.setSelectionRange(n, n);
  };
  const onKey = e => {
    if (!(e.metaKey || e.ctrlKey) || e.key !== 'Enter' || e.altKey || e.shiftKey) return;
    if (ui.depth() > 0) return;
    if (!document.querySelector('.view[data-page="home"]')) return;
    e.preventDefault();
    send();
  };
  document.addEventListener('keydown', onKey);
  cleanups.push(() => document.removeEventListener('keydown', onKey));
  cleanups.push(bus.on('focus-composer', focusComposer));

  // ── everything that follows the draft ─────────────────────────────────────────────────────
  let tinted = '';
  function tint() {
    const c = D.channel();
    const key = c ? c.name : '';
    if (key === tinted) return;
    tinted = key;
    if (c) tintFor(c, styleSample(c)); else clearTint();
  }
  function syncText() {
    if (titleEl.value !== D.draft.title) { titleEl.value = D.draft.title; growTitle(); }
    if (scriptEl.value !== D.draft.script) { scriptEl.value = D.draft.script; if (!scriptRow.hidden) growScript(); }
    if (!D.draft.script.trim() && scriptRow.hidden) setScriptOpen(false);
  }
  // GTA 6 LIVE: the GTA 6 API's video ideas of the last days, one click puts one in the title
  const g6El = $('.hm-g6', page);
  let g6Ideas = null, g6Loading = false;
  async function drawG6() {
    const on = D.draft.style === 'gta6live';
    if (!on) { g6El.hidden = true; return; }
    if (g6Ideas === null) {
      if (g6Loading) return;
      g6Loading = true;
      try { const r = await api('/api/gta6/ideas?limit=12'); g6Ideas = (r && r.ideas) || []; }
      catch (e) { g6Ideas = []; }
      g6Loading = false;
      if (!page.isConnected) return;
      if (D.draft.style !== 'gta6live') { g6El.hidden = true; return; }
    }
    if (!g6Ideas.length) { g6El.hidden = true; return; }
    g6El.innerHTML = `<div class="hm-g6-head">Today's ideas from the GTA 6 API — click one to use it as the title</div>
      <div class="hm-g6-list">${g6Ideas.map((x, i) => `<button type="button" class="hm-g6-idea" data-i="${i}"
        title="${esc((x.angle || '') + (x.why_now ? ' — why now: ' + x.why_now : ''))}">${esc(x.title)}<small>${esc(x.date || '')}</small></button>`).join('')}</div>`;
    g6El.hidden = false;
    g6El.querySelectorAll('.hm-g6-idea').forEach(b => b.addEventListener('click', () => {
      const x = g6Ideas[+b.dataset.i];
      if (!x) return;
      D.set({ title: x.title });
      syncText();
      titleEl.focus({ preventScroll: true });
    }));
  }
  function drawAll() {
    composer.classList.toggle('is-loading', !D.draft.ready);
    drawStyle(); drawVoice(); drawBrand(); drawLength(); drawQuality(); drawLanguage(); drawStudio(); drawCloud();
    drawQA(); drawTray(); drawCount(); drawScriptMeta(); drawEstimate(); drawSend(); renderCallouts();
    tint(); drawG6();
  }
  cleanups.push(bus.on('draft', ({ keys }) => {
    if (!page.isConnected) return;
    const has = (...k) => k.some(x => keys.includes(x));
    if (has('title', 'script', 'sent')) syncText();
    if (has('ready', 'style', 'tab', 'auto', 'channels')) { drawStyle(); drawStudio(); tint(); drawG6(); }
    if (has('ready', 'voice', 'voMode', 'byo', 'style', 'brand')) drawVoice();
    if (has('ready', 'brand')) drawBrand();
    if (has('ready', 'minutes', 'script', 'voice', 'voMode', 'byo', 'style', 'sent')) drawLength();
    if (has('ready', 'lang', 'sent')) drawLanguage();
    if (has('ready', 'quality', 'style', 'tab', 'channels', 'estimates')) drawQuality();
    if (has('ready', 'cloud', 'farm', 'modal', 'burst', 'features', 'voMode', 'style', 'tab', 'byo')) drawCloud();
    if (!has('title')) { drawQA(); drawTray(); }
    drawCount(); drawScriptMeta(); drawEstimate(); drawSend(); renderCallouts();
    if (pw) pw.nudge();
  }));
  cleanups.push(bus.on('channels', () => { if (page.isConnected) renderCallouts(); }));

  // ── sections ──────────────────────────────────────────────────────────────────────────────
  cleanups.push(mountRecent($('.hm-recent', page)));
  cleanups.push(mountChecklist($('.hm-check-wrap', page), { focusComposer }));
  pw = mountPower(() => { if (page.isConnected) renderCallouts(); });
  cleanups.push(() => pw.stop());
  let railOff = null;
  const railSec = $('.hm-rail-sec', page);

  // ── boot ──────────────────────────────────────────────────────────────────────────────────
  async function boot() {
    loadErr = null;
    renderCallouts();
    try {
      await D.ready();
      if (!page.isConnected) return;
      if (!railOff) { railOff = mountRail(railSec); cleanups.push(() => railOff && railOff()); }
      drawAll();
    } catch (e) {
      loadErr = e.message || String(e);
      composer.classList.remove('is-loading');
      renderCallouts();
    }
  }
  drawCount(); drawTray(); drawSend(); growTitle();
  setScriptOpen(false);
  if (D.draft.ready) { railOff = mountRail(railSec); cleanups.push(() => railOff && railOff()); drawAll(); }
  else boot();
  requestAnimationFrame(growTitle);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { if (page.isConnected) { growTitle(); if (!scriptRow.hidden) growScript(); } });
  if (!isMobile() && !D.draft.title) setTimeout(() => { if (page.isConnected && (document.activeElement === document.body || document.activeElement === document.getElementById('main'))) titleEl.focus({ preventScroll: true }); }, 60);

  return () => {
    cleanups.forEach(f => { try { f(); } catch (e) { console.error(e); } });
    clearTimeout(collapseT);
    clearTint();
  };
}

export default { id: 'home', title: 'Home', icon: 'home', render };
