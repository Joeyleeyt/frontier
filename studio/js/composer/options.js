// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/options.js (P1)
// The Options sheet — everything from the classic Options box: the feature switches the channel offers
// (fr.feat2.<style>, a red line naming a missing key, depth under AI images, the channel's note), the presenter
// (who draws it, intro seconds ≤ 30, appearances 1–6 — or a presenter-led style's own pace, read-only — and the live
// cost from draft.avPlan), the product, your own script, extra instructions ("@" styles, links and photos — refs.js),
// the character, the output switches, and a live estimate.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, ui, bus, fmt } from '../core.js';
import * as D from '../draft.js';
import { splitLabel, wordCount, shortCost } from './util.js';
import * as P from './pickers.js';
import { estimateHtml } from './estimate.js';
import { attachRefs } from './refs.js';
import { attachScriptPaste } from './scriptfmt.js';

let _open = null;

/** "a 10-min video" / "an 8-min video" */
function minVideo(m) {
  const n = Math.max(1, Math.round(+m || 0));
  return `${[8, 11, 18].includes(n) ? 'an' : 'a'} ${n}-min video`;
}

/** a picture that does not load becomes a quiet icon tile */
function fallbackImgs(root, ic) {
  for (const im of root.querySelectorAll('img.opt-av-img, img.opt-prod-img, img.opt-char-img')) {
    im.addEventListener('error', () => {
      const t = h(`<span class="${im.className} empty">${icon(ic, 20)}</span>`);
      im.replaceWith(t);
    }, { once: true });
  }
}

export function openOptions({ focus = '' } = {}) {
  if (_open) { _open.close(); }
  const c0 = D.channel() || {};
  const body = h(`<div class="opts">
    <section class="opt-sec" data-sec="features"></section>
    <section class="opt-sec" data-sec="presenter"></section>
    <section class="opt-sec" data-sec="product"></section>
    <section class="opt-sec" data-sec="script">
      <div class="opt-h"><h3>Your own script</h3><span class="opt-sub">optional</span></div>
      <p class="opt-p">Paste a finished script and Frontier follows it word for word — the length no longer applies. With your own voiceover it is used for the spelling of the captions.</p>
      <div class="field"><label class="sr-only" for="optScript">Your own script</label>
        <textarea id="optScript" class="textarea" rows="5" placeholder="Leave empty and Frontier writes the script from your title and your channel’s style — or paste your own here."></textarea>
        <span class="field-hint opt-words"></span></div>
    </section>
    <section class="opt-sec" data-sec="extra">
      <div class="opt-h"><h3>Extra instructions</h3><span class="opt-sub">kept for the next videos</span></div>
      <div class="field"><label class="sr-only" for="optExtra">Extra instructions</label>
        <textarea id="optExtra" class="textarea" rows="3" maxlength="4000" placeholder="e.g. Explain it for beginners. Use the movement from @roster. Make the intro like https://youtu.be/…"></textarea></div>
    </section>
    <section class="opt-sec" data-sec="character"></section>
    <section class="opt-sec" data-sec="output"></section>
  </div>`);
  const foot = h(`<div style="display:contents"><div class="opt-est left"></div><button type="button" class="btn primary" data-a="done">Done</button></div>`);
  let refs = null;
  const sheet = ui.sheet({
    title: 'Options', subtitle: `${c0.label ? splitLabel(c0.label)[0] : 'This video'} · what goes into it and what comes out`,
    body, footer: foot, width: 560, className: 'opt-sheet',
    onClose: () => { off(); if (refs) refs.destroy(); _open = null; },
  });
  _open = sheet;
  foot.querySelector('[data-a=done]').addEventListener('click', () => sheet.close());

  // ── features ──
  const secF = $('[data-sec=features]', body);
  const drawFeatures = () => {
    const c = D.channel() || {};
    const list = D.offeredFeatures();
    const had = document.activeElement && secF.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    secF.innerHTML = `<div class="opt-h"><h3>What goes into this video</h3>${c.cost ? `<span class="opt-sub" data-tip="${esc(c.cost)}">${esc(shortCost(c.cost))}</span>` : ''}</div>
      ${list.length ? `<div class="opt-feats">${list.map(f => `
        <label class="opt-feat${f.child ? ' child' : ''}${f.ok ? '' : ' missing'}${f.blocked ? ' blocked' : ''}">
          <span class="switch"><input type="checkbox" data-k="${esc(f.key)}" ${f.on ? 'checked' : ''} ${f.ok && !f.blocked ? '' : 'disabled'}><span class="sw-track"></span></span>
          <span class="of-text"><span class="of-top"><b>${esc(f.label)}</b><em class="of-price mono${f.tag === 'free' ? ' free' : ''}"${f.note ? ` data-tip="${esc(f.note)}"` : ''}>${esc(f.tag)}</em></span>
            ${f.hint ? `<small>${esc(f.hint)}</small>` : ''}
            ${f.ok ? '' : `<small class="of-miss">${icon('key', 13)}<span>${esc(f.why)}</span></small>`}
            ${f.ok && f.blocked ? `<small class="of-block">${esc(f.blockedWhy)}</small>` : ''}</span>
        </label>`).join('')}</div>`
      : `<p class="opt-p">${c.name === 'folio' ? 'FOLIO draws every shot itself — there is nothing to switch.' : 'This style has no switches — it always makes its own look.'}</p>`}
      ${c.options_note ? `<p class="opt-note">${icon('info', 15)}<span>${esc(c.options_note)}</span></p>` : ''}
      <p class="opt-tip">On = in this video. Red = an API key is missing (the line says which). Want your own look? README → <b>Make it yours</b>.</p>`;
    for (const inp of $$('input[data-k]', secF)) {
      inp.addEventListener('change', () => D.setFeat(inp.dataset.k, inp.checked));
    }
    if (had) { const el = secF.querySelector(`input[data-k="${CSS.escape(had)}"]`); if (el) el.focus({ preventScroll: true }); }
  };

  // ── presenter ──
  const secA = $('[data-sec=presenter]', body);
  const drawPresenter = () => {
    const a = D.avatarInfo();
    const show = D.draft.tab === 'avatar' || a.on;
    secA.hidden = !show || !a.offered;
    if (secA.hidden) { secA.innerHTML = ''; return; }
    const keepFocus = document.activeElement && secA.contains(document.activeElement) ? (document.activeElement.dataset.c || document.activeElement.id) : null;
    const costLine = a.paced
      ? `≈ $${a.usd.toFixed(2)} for about ${a.appearances} appearance${a.appearances === 1 ? '' : 's'} (≈ ${Math.round(a.presenterSeconds)} s of presenter) in ${minVideo(a.minutes)}`
      : a.count > 1
        ? `up to ≈ $${a.usd.toFixed(2)} for ${a.count} appearances — a short video fits fewer, and only those are paid for`
        : `≈ $${a.introUsd.toFixed(2)} for the intro, once per video`;
    const every = a.paced && a.perMin > 0 ? Math.round(60 * (a.windowS || a.seconds) / a.perMin) : 0;
    secA.innerHTML = `<div class="opt-h"><h3>Presenter</h3><span class="opt-sub">${!a.on ? 'off for this video' : a.paced ? 'leads the video' : 'opens the video'}</span></div>
      ${a.ok ? '' : `<div class="callout warn">${icon('key', 18)}<div class="callout-body"><span>${esc(a.why)}</span><a href="#/models" class="fix">Fix in Models & Keys</a></div></div>`}
      <div class="opt-av">
        ${a.image ? `<img class="opt-av-img" src="${esc(a.image)}" alt="" loading="lazy">` : `<span class="opt-av-img empty">${icon('avatar', 20)}</span>`}
        <div class="opt-av-text"><b>${esc(a.name || 'No presenter yet')}</b><small class="clamp-2">${esc(a.persona || 'Pick a face from the presenter library.')}</small></div>
        <button type="button" class="btn sm" data-a="avatar">${icon('avatar', 16)}<span>Change</span></button>
      </div>
      ${a.ok ? `<p class="opt-p subtle">${esc(a.providerLine)}</p>` : ''}
      <p class="opt-p">${a.paced
        ? `On screen about ${Math.round(a.perMin)} s of every minute: the intro, then back about every ${every} s — always from the start of a sentence to its end.`
        : 'The presenter speaks your first lines to camera, then it cuts to the pictures — the cut lands on a pause in the read, never mid-word.'}</p>
      <div class="opt-range">
        <label for="optAvSec">${a.paced ? 'Intro seconds' : 'Seconds of presenter'} <b class="mono">${a.seconds}</b></label>
        <input id="optAvSec" class="range" type="range" min="1" max="${a.max}" step="1" value="${a.seconds}" style="--p:${((a.seconds - 1) / Math.max(1, a.max - 1)) * 100}%">
      </div>
      ${a.paced
        ? `<div class="opt-times"><span class="ot-label">Appearances</span><b class="mono">about ${a.appearances}</b><span class="ot-label">in ${minVideo(a.minutes)} — the style sets the pace</span></div>`
        : `<div class="opt-times"><span class="ot-label">Appearances</span>
        <div class="chips" role="radiogroup" aria-label="Appearances">${[1, 2, 3, 4, 5, 6].map(n => `<button type="button" class="chip" role="radio" aria-pressed="${n === a.count}" aria-checked="${n === a.count}" data-c="${n}">${n === 1 ? 'Intro only' : n + '×'}</button>`).join('')}</div></div>
      <p class="opt-p subtle">Beyond the intro the presenter comes back during the video, on a pause in the read; while the presenter is on screen nothing else is shown.</p>`}
      <p class="opt-cost mono">${esc(costLine)}</p>`;
    fallbackImgs(secA, 'avatar');
    $('[data-a=avatar]', secA).addEventListener('click', () => P.pickAvatar());
    const r = $('#optAvSec', secA);
    r.addEventListener('input', () => {
      r.style.setProperty('--p', `${((+r.value - 1) / Math.max(1, a.max - 1)) * 100}%`);
      $('label b', secA.querySelector('.opt-range')).textContent = r.value;
    });
    r.addEventListener('change', () => D.setAvatar({ seconds: +r.value }));
    for (const b of $$('.chip[data-c]', secA)) b.addEventListener('click', () => D.setAvatar({ count: +b.dataset.c }));
    if (keepFocus) { const el = keepFocus === 'optAvSec' ? $('#optAvSec', secA) : secA.querySelector(`[data-c="${keepFocus}"]`); if (el) el.focus({ preventScroll: true }); }
  };

  // ── product (AI AVATAR) ──
  const secP = $('[data-sec=product]', body);
  const drawProduct = () => {
    secP.hidden = D.draft.tab !== 'avatar';
    if (secP.hidden) { secP.innerHTML = ''; return; }
    const p = D.productInfo();
    const plugs = parseInt(D.draft.plugs, 10) || 1;
    secP.innerHTML = `<div class="opt-h"><h3>Your product</h3><span class="opt-sub">what the video sells — optional</span></div>
      <div class="opt-av">
        ${p && p.slug ? `<img class="opt-prod-img" src="/api/products/${encodeURIComponent(p.slug)}/cover.jpg" alt="" loading="lazy">` : `<span class="opt-prod-img empty">${icon('box', 20)}</span>`}
        <div class="opt-av-text"><b>${esc(p ? p.title : 'No product')}</b><small>${p ? esc([p.price, p.ready === false ? 'not ready yet' : ''].filter(Boolean).join(' · ') || 'The host mentions it with the cover, price and a QR code on screen.') : 'The video sells nothing.'}</small></div>
        <button type="button" class="btn sm" data-a="product">${icon('box', 16)}<span>${p ? 'Change' : 'Pick one'}</span></button>
      </div>
      <div class="seg opt-plugs" role="radiogroup" aria-label="How often the host mentions it"${p ? '' : ' aria-disabled="true"'}>
        <button type="button" role="radio" aria-pressed="${plugs === 1}" aria-checked="${plugs === 1}" data-p="1" ${p ? '' : 'disabled'}>Once, halfway</button>
        <button type="button" role="radio" aria-pressed="${plugs === 2}" aria-checked="${plugs === 2}" data-p="2" ${p ? '' : 'disabled'}>Twice</button>
      </div>`;
    fallbackImgs(secP, 'box');
    $('[data-a=product]', secP).addEventListener('click', () => P.pickProduct());
    for (const b of $$('[data-p]', secP)) b.addEventListener('click', () => D.set({ plugs: +b.dataset.p }));
  };

  // ── script + extra (synced with the composer) ──
  const sTa = $('#optScript', body), sWords = $('.opt-words', body), eTa = $('#optExtra', body);
  const drawWords = () => {
    const w = wordCount(sTa.value), c = D.channel() || {};
    sWords.textContent = w ? `${fmt.num(w)} words · ≈ ${fmt.mins(Math.max(0.3, w / (c.wpm || 140)))} at ${c.wpm || 140} wpm` : '';
  };
  sTa.value = D.draft.script; eTa.value = D.draft.extra; drawWords();
  sTa.addEventListener('input', () => { D.set({ script: sTa.value }); drawWords(); });
  attachScriptPaste(sTa, { write: text => { sTa.value = text; D.set({ script: text }); drawWords(); } });
  eTa.addEventListener('input', () => D.set({ extra: eTa.value }));
  refs = attachRefs(eTa);                      // "@" styles, YouTube links and photos (refs.js)

  // ── character ──
  const secC = $('[data-sec=character]', body);
  const drawCharacter = () => {
    const ci = D.characterInfo();
    secC.hidden = !ci.uses;
    if (!ci.uses) { secC.innerHTML = ''; return; }
    const typing = document.activeElement && document.activeElement.id === 'optChar';
    if (typing) return;
    secC.innerHTML = `<div class="opt-h"><h3>Your character</h3><span class="opt-sub">the person in every picture</span></div>
      <div class="opt-av">
        ${ci.src ? `<img class="opt-char-img" src="${esc(ci.src)}" alt="" loading="lazy">` : `<span class="opt-char-img empty">${icon('user', 20)}</span>`}
        <div class="opt-av-text"><b>${esc(ci.label || 'Character')}</b><small>The picture goes to the image model for every still; full-body on a plain background works best.</small></div>
        <div class="hstack">${ci.own ? '' : `<button type="button" class="btn ghost sm" data-a="reset" data-tip="Back to this channel’s own character">${icon('undo', 16)}</button>`}
          <button type="button" class="btn sm" data-a="char">${icon('user', 16)}<span>Change</span></button></div>
      </div>
      <div class="field"><label class="field-label" for="optChar">The same person in words</label>
        <textarea id="optChar" class="textarea" rows="4" placeholder="THE MAIN CHARACTER is the woman from the reference image, and she is in EVERY frame: …"></textarea></div>`;
    fallbackImgs(secC, 'user');
    const ta = $('#optChar', secC);
    ta.value = ci.text || '';
    ta.addEventListener('input', () => D.setCharText(ta.value));
    $('[data-a=char]', secC).addEventListener('click', () => P.pickCharacter());
    const rs = $('[data-a=reset]', secC);
    if (rs) rs.addEventListener('click', () => D.resetCharacter());
  };

  // ── output ──
  const secO = $('[data-sec=output]', body);
  const drawOutput = () => {
    const o = D.draft.out;
    const keep = document.activeElement && secO.contains(document.activeElement) ? document.activeElement.dataset.o : null;
    const num = (key, val, min, max, dis, label) => `<span class="opt-num${dis ? ' off' : ''}"><button type="button" class="btn icon ghost xs" data-o="${key}-" data-step="-1" aria-label="Fewer ${label}" ${dis || val <= min ? 'disabled' : ''}>${icon('minus', 14)}</button><output class="mono" aria-live="polite">${val}</output><button type="button" class="btn icon ghost xs" data-o="${key}+" data-step="1" aria-label="More ${label}" ${dis || val >= max ? 'disabled' : ''}>${icon('plus', 14)}</button></span>`;
    const sw = (key, on, label, small, extra = '', dis = false) => `<div class="opt-out${dis ? ' off' : ''}">
        <label class="switch"><input type="checkbox" data-o="${key}" ${on ? 'checked' : ''} ${dis ? 'disabled' : ''}><span class="sw-track"></span><span class="sw-label">${label}<small>${small}</small></span></label>${extra}</div>`;
    secO.innerHTML = `<div class="opt-h"><h3>Output</h3><span class="opt-sub">what you get besides the video</span></div>
      <div class="opt-outs">
        ${sw('subs', o.subs, 'Burn in subtitles', 'in your channel colour')}
        ${sw('thumb', o.thumb, 'Thumbnails', D.draft.thumbRef ? 'modelled on your thumbnail reference' : 'designed from the title', num('thumbn', o.thumbn, 1, 4, !o.thumb, 'thumbnails'))}
        ${sw('desc', o.desc, 'YouTube description', 'description, chapters and tags, ready to paste', num('chapters', o.chapters, 0, 20, !o.desc, 'chapters') + '<span class="opt-num-l">chapters</span>')}
        ${sw('sources', o.sources, 'Look for sources', o.desc ? 'real references; a link that does not answer is dropped' : 'needs the YouTube description', num('sourcesn', o.sourcesn, 3, 10, !o.desc || !o.sources, 'sources'), !o.desc)}
        ${sw('force', D.draft.force, 'Redo everything', 'ignore anything already made for this title — also its voice')}
      </div>`;
    for (const inp of $$('input[data-o]', secO)) {
      inp.addEventListener('change', () => {
        if (inp.dataset.o === 'force') D.set({ force: inp.checked });
        else D.set({ out: { [inp.dataset.o]: inp.checked } });
      });
    }
    for (const b of $$('button[data-step]', secO)) {
      b.addEventListener('click', () => {
        const key = b.dataset.o.replace(/[+-]$/, '');
        D.set({ out: { [key]: D.draft.out[key] + (+b.dataset.step) } });
      });
    }
    if (keep) { const el = secO.querySelector(`[data-o="${CSS.escape(keep)}"]`); if (el && !el.disabled) el.focus({ preventScroll: true }); }
  };

  // ── live estimate ──
  const estEl = $('.opt-est', foot);
  const drawEst = () => { estEl.innerHTML = estimateHtml(D.estimate(), { compact: true }); };

  drawFeatures(); drawPresenter(); drawProduct(); drawCharacter(); drawOutput(); drawEst();
  const off = bus.on('draft', ({ keys }) => {
    if (!body.isConnected) return;
    const has = (...k) => k.some(x => keys.includes(x));
    if (has('style', 'tab', 'features', 'channels', 'avatar')) drawFeatures();
    if (has('style', 'tab', 'features', 'avatar', 'minutes', 'script', 'voMode', 'byo', 'channels')) drawPresenter();
    if (has('product', 'tab')) drawProduct();
    if (has('style', 'character')) drawCharacter();
    if (has('out', 'force', 'thumbRef')) drawOutput();
    if (has('script') && document.activeElement !== sTa && sTa.value !== D.draft.script) { sTa.value = D.draft.script; drawWords(); }
    if (has('extra') && document.activeElement !== eTa && eTa.value !== D.draft.extra) { eTa.value = D.draft.extra; refs.refresh(); }
    drawEst();
  });
  if (focus) setTimeout(() => {
    const sec = $(`[data-sec=${focus}]`, body);
    if (sec && !sec.hidden) { sec.scrollIntoView({ block: 'start' }); const f = sec.querySelector('textarea, input, button'); if (f) f.focus({ preventScroll: true }); }
  }, 360);
  return sheet;
}
