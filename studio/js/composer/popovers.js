// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/popovers.js (P1)
// The composer's dropdowns: Length, Quality, Language, Brand, Studio, Local/Cloud — and the + menu.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, ui, bus, fmt, router } from '../core.js';
import * as D from '../draft.js';
import { getBrands, poll } from '../data.js';
import { splitLabel, voSplit, mmss, titleCase } from './util.js';
import * as P from './pickers.js';

/** arrow keys / Home / End move between the items of a popover list */
function listNav(root, sel) {
  root.addEventListener('keydown', e => {
    const items = $$(sel, root).filter(b => !b.disabled && b.getAttribute('aria-disabled') !== 'true');
    if (!items.length) return;
    const i = items.indexOf(document.activeElement);
    let to = null;
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') to = items[(i + 1) % items.length];
    else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') to = items[(i - 1 + items.length) % items.length];
    else if (e.key === 'Home') to = items[0];
    else if (e.key === 'End') to = items[items.length - 1];
    if (to) { e.preventDefault(); to.focus(); }
  });
}
const focusFirst = (root, sel) => setTimeout(() => {
  const el = root.querySelector(`${sel}[aria-checked="true"], ${sel}[aria-pressed="true"], ${sel}[aria-selected="true"]`) || root.querySelector(sel);
  if (el) el.focus({ preventScroll: true });
}, 30);

// ── Length ────────────────────────────────────────────────────────────────────────────────────
export function openLength(anchor) {
  const src = D.lengthSource();
  const est = m => D.estimate({ minutes: m });
  const opt = m => {
    const e = est(m);
    return `<button type="button" class="lenopt" role="radio" aria-checked="${src === 'length' && D.draft.minutes === m}" data-m="${m}" ${src !== 'length' ? 'disabled' : ''}>
      <b>${m} min</b><span class="mono">${esc(e.money)}</span><span class="lo-sub">≈ ${fmt.mins(e.renderMin)} render</span></button>`;
  };
  const custom = !D.LENS.includes(D.draft.minutes);
  const ce = est(D.draft.minutes);
  // price over render time, like the chips — on one line "≈ $2.81 · ≈ 2 h 18 min render" ran out of the popover
  const estHtml = e => `<span class="mono">${esc(e.money)}</span><span class="lo-sub">≈ ${esc(fmt.mins(e.renderMin))} render</span>`;
  const note = src === 'voiceover' ? `Your own voiceover sets the length — ${mmss(D.draft.byo.seconds)}.`
    : src === 'script' ? `Your own script sets the length — ≈ ${fmt.mins(D.estimate().minutes)} at ${D.estimate().wpm} words a minute. The chips come back when the script field is empty.` : '';
  const el = h(`<div class="cpop lenpop">
    <div class="cpop-head"><b>Length</b><span>of the finished video · prices are estimates</span></div>
    ${note ? `<p class="cpop-note">${icon('info', 16)}<span>${esc(note)}</span></p>` : ''}
    <div class="lenpop-grid" role="radiogroup" aria-label="Length">${D.LENS.map(opt).join('')}</div>
    <label class="lenpop-custom${custom && src === 'length' ? ' on' : ''}">
      <span class="lc-label">Other</span>
      <input class="input" type="number" min="1" max="60" step="1" value="${custom ? D.draft.minutes : 15}" ${src !== 'length' ? 'disabled' : ''} aria-label="Other length in minutes, 1 to 60">
      <span class="lc-unit">min</span>
      <span class="lc-est">${custom ? estHtml(ce) : '<span class="lo-sub">1–60 min</span>'}</span>
    </label>
  </div>`);
  const pop = ui.popover(anchor, el, { align: 'start', side: 'top', width: 340, focus: 'none' });
  if (pop.toggledOff) return pop;
  listNav($('.lenpop-grid', el), '.lenopt');
  for (const b of $$('.lenopt', el)) {
    b.addEventListener('click', () => { D.set({ minutes: +b.dataset.m }); pop.close(); });
  }
  const inp = $('input', el), estEl = $('.lc-est', el);
  inp.addEventListener('input', () => {
    const m = Math.max(1, Math.min(60, Math.round(+inp.value) || 1));
    D.set({ minutes: m });
    estEl.innerHTML = estHtml(est(m));
    $('.lenpop-custom', el).classList.add('on');
    for (const b of $$('.lenopt', el)) b.setAttribute('aria-checked', String(+b.dataset.m === m));
  });
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); pop.close(); } });
  if (src === 'length') focusFirst(el, '.lenopt');
  else setTimeout(() => el.focus({ preventScroll: true }), 30);
  return pop;
}

// ── Quality ───────────────────────────────────────────────────────────────────────────────────
// Robin 10-22: "if they select 10 out of 10 the render will be long, really long, but the quality will be insane; if
// they select low, the opposite". 1-10 for this video, remembered per channel (D.setQuality → fr.quality.<style>);
// what each tier does is quality.py's one table (GET /api/channels "quality"), said only for what a render really
// reads (a tier with nothing wired yet says it renders like High). The render times are the composer's estimate × the
// tier's rough multiplier — said as estimates.
export function openQuality(anchor) {
  const info = D.qualityInfo();
  const pickOf = t => (info.default >= t.lo && info.default <= t.hi ? info.default : t.lo);
  const pct = n => `${((n - 1) / 9) * 100}%`;
  const el = h(`<div class="cpop qualpop">
    <div class="cpop-head"><b>Quality</b><span>how good vs how fast · render times are estimates</span></div>
    <div class="qp-now"><span class="qp-num mono"></span><span class="qp-tier"></span><span class="qp-time mono"></span></div>
    <input class="range qp-range" type="range" min="1" max="10" step="1" aria-label="Quality, 1 to 10">
    <div class="qp-ends" aria-hidden="true"><span>1 · fastest</span><span>10 · best, slowest</span></div>
    <div class="qp-tiers" role="radiogroup" aria-label="Quality tier">${info.tiers.map(t => `
      <button type="button" class="qpopt" role="radio" data-k="${esc(t.key)}" data-n="${pickOf(t)}">
        <b>${esc(t.label)}</b><span class="mono">${t.lo}–${t.hi}</span><span class="lo-sub qp-est"></span></button>`).join('')}
    </div>
    <p class="cpop-note qp-line">${icon('info', 16)}<span></span></p>
    <p class="qp-foot">Higher takes longer and checks more; 7 is how Frontier has always made videos${info.default !== 7 ? ` — this Frontier starts at ${info.default}` : ''}. Remembered for this channel.</p>
  </div>`);
  const range = $('.qp-range', el);
  const draw = () => {
    const n = D.qualityLevel(), t = D.qualityTier(n), e = D.estimate();
    range.value = String(n);
    range.style.setProperty('--p', pct(n));
    range.setAttribute('aria-valuetext', `${n} of 10, ${t.label}`);
    $('.qp-num', el).textContent = `${n}/10`;
    $('.qp-tier', el).textContent = t.label;
    $('.qp-time', el).textContent = `≈ ${fmt.mins(e.renderMin)} render`;
    $('.qp-line span', el).textContent = t.line;
    for (const b of $$('.qpopt', el)) {
      b.setAttribute('aria-checked', String(b.dataset.k === t.key));
      $('.qp-est', b).textContent = `≈ ${fmt.mins(D.estimate({ quality: +b.dataset.n }).renderMin)}`;
    }
  };
  const pop = ui.popover(anchor, el, { align: 'start', side: 'top', width: 380, focus: 'none' });
  if (pop.toggledOff) return pop;
  draw();
  range.addEventListener('input', () => { D.setQuality(+range.value); draw(); });
  for (const b of $$('.qpopt', el)) {
    b.addEventListener('click', () => { D.setQuality(+b.dataset.n); draw(); });
  }
  listNav($('.qp-tiers', el), '.qpopt');
  setTimeout(() => range.focus({ preventScroll: true }), 30);
  return pop;
}

// ── Language ──────────────────────────────────────────────────────────────────────────────────
// One language per video — the title's (Auto), or the one picked here. The server says what each title will be made
// in (POST /api/studio/lang → D.languageInfo()); /api/run resolves it exactly the same way.
const LANG_TIERS = [['full', 'Fully supported'], ['good', 'Supported'], ['limited', 'Limited — some fonts miss letters'],
  ['none', 'Not available yet']];
const langNat = r => (r && (r.native || r.name)) || '';
function autoLine(L) {
  if (!L.titles.length) return L.style ? `The title’s language — ${langNat(L.style)}, the style’s own, until you type one` : 'The language of the title';
  if (L.titles.length > 1) {
    const autos = [...new Set(L.titles.map(t => langNat(t.auto)))];
    return autos.length > 1 ? `Each title its own — ${autos.join(', ')}` : `${autos[0]} — from the titles`;
  }
  const a = L.titles[0].auto || {};
  return a.source === 'script' ? `${langNat(a)} — from your script`
    : a.source === 'title' ? `${langNat(a)} — from the title`
    : `${langNat(a)} — the style’s own; the title does not say clearly`;
}
export function openLanguage(anchor) {
  if (!D.draft.langInfo || !D.languages().length) D.detectLanguage();
  const build = () => {
    const L = D.languageInfo(), cur = D.draft.lang, list = D.languages();
    const notes = [];
    if (L.scriptWins) notes.push(`Your script reads ${langNat(L.script)} — the video will be ${langNat(L.script)}, whatever is picked here.`);
    if (L.guess && L.titles[0] && L.titles[0].detected) notes.push(`The title might be ${langNat(L.titles[0].detected)} — pick it below if it is.`);
    if (L.voice && L.voice.why) notes.push({ text: L.voice.why.replace(/^narrator:\s*/, ''), warn: L.voice.native === false });
    const row = r => {
      const off = r.tier === 'none';
      return `<button type="button" class="lgopt" role="radio" aria-checked="${cur === r.code}" data-code="${esc(r.code)}" data-q="${esc(`${r.native} ${r.name} ${r.code}`.toLowerCase())}"${off ? ' aria-disabled="true"' : ''}>
        <span class="lg-text"><b>${esc(r.native)}</b><small>${esc(r.name)}${off ? ' · no font for this script yet' : ''}</small></span>
        <span class="lg-check">${cur === r.code ? icon('check', 16) : ''}</span></button>`;
    };
    const groups = LANG_TIERS.map(([t, label]) => {
      const rows = list.filter(r => r.tier === t);
      return rows.length ? `<div class="lg-group" data-tier="${t}"><div class="lg-tier">${esc(label)}</div>${rows.map(row).join('')}</div>` : '';
    }).join('');
    return `<div class="cpop-head"><b>Language</b><span>of the script, the voice, the captions and every word on screen</span></div>
      ${notes.map(n => `<p class="cpop-note${n.warn ? ' err' : ''}">${icon(n.warn ? 'alert' : 'info', 16)}<span>${esc(n.text || n)}</span></p>`).join('')}
      <div class="lgpop-list" role="radiogroup" aria-label="Language">
        <button type="button" class="lgopt lg-auto" role="radio" aria-checked="${!cur}" data-code="">
          <span class="icon-tile${!cur ? ' accent' : ''}">${icon('globe', 16)}</span>
          <span class="lg-text"><b>Auto</b><small>${esc(autoLine(L))}</small></span>
          <span class="lg-check">${!cur ? icon('check', 16) : ''}</span></button>
        ${list.length ? `<input class="input lg-search" type="search" placeholder="Search languages" aria-label="Search languages" autocomplete="off">${groups}`
          : `<div class="sk-lines" style="padding:8px 6px">${'<div class="skeleton sk-line" style="width:70%"></div>'.repeat(3)}</div>`}
      </div>`;
  };
  const el = h(`<div class="cpop lgpop">${build()}</div>`);
  let off = () => {};
  const pop = ui.popover(anchor, el, { align: 'start', side: 'top', width: 340, focus: 'none', onClose: () => off() });
  if (pop.toggledOff) return pop;
  let query = '';
  const filter = () => {
    for (const b of $$('.lgopt[data-q]', el)) b.hidden = !!query && !b.dataset.q.includes(query);
    for (const g of $$('.lg-group', el)) g.hidden = !$$('.lgopt[data-q]', g).some(b => !b.hidden);
  };
  const wire = () => {
    for (const b of $$('.lgopt', el)) {
      b.addEventListener('click', () => {
        if (b.getAttribute('aria-disabled') === 'true') return;
        pop.close();
        D.setLanguage(b.dataset.code || '');
      });
    }
    const s = $('.lg-search', el);
    if (s) {
      s.value = query;
      s.addEventListener('input', () => { query = s.value.trim().toLowerCase(); filter(); });
      s.addEventListener('keydown', e => {
        if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) { e.stopPropagation(); return; }   // the caret, not the list
        if (e.key !== 'Enter') return;
        e.preventDefault();
        const first = $$('.lgopt[data-q]', el).find(b => !b.hidden && b.getAttribute('aria-disabled') !== 'true');
        if (first) first.click();
      });
    }
    filter();
  };
  wire();
  listNav(el, '.lgopt:not([hidden])');
  focusFirst(el, '.lgopt');
  // the detection answers later (and again after a pick): redraw in place, keeping the search
  off = bus.on('draft', ({ keys }) => {
    if (!keys.includes('lang') || !el.isConnected) return;
    const had = el.contains(document.activeElement), inSearch = document.activeElement && document.activeElement.classList.contains('lg-search');
    el.innerHTML = build();
    wire();
    pop.reposition && pop.reposition();
    if (inSearch) { const s = $('.lg-search', el); if (s) s.focus({ preventScroll: true }); }
    else if (had) focusFirst(el, '.lgopt');
  });
  return pop;
}

// ── Brand ─────────────────────────────────────────────────────────────────────────────────────
function brandLine(b) {
  const bits = [];
  const c = b.style && D.catalog().byName[b.style];
  if (c) bits.push(c.auto_style && b.auto_style !== false ? '✨ AI Style' : splitLabel(c.label || c.name)[0]);
  if (b.voice && (b.voice.voice_name || b.voice.voice_id)) bits.push(voSplit(b.voice.voice_name || b.voice.voice_id)[0]);
  if (b.minutes) bits.push(`${b.minutes} min`);
  if (b.avatar && b.avatar.id) bits.push(titleCase(b.avatar.id));
  return bits.join(' · ') || (b.niche || 'Your channel’s defaults');
}
export function brandDot(b) {
  if (!b) return '<span class="bdot none" aria-hidden="true"></span>';
  return `<span class="bdot" style="--c:${esc(b.color || '#FFB224')}" aria-hidden="true">${b.emoji ? esc(b.emoji) : ''}</span>`;
}
export function openBrand(anchor) {
  const el = h(`<div class="cpop brandpop">
    <div class="cpop-head"><b>Brand profile</b><span>your channel’s defaults in one pick</span></div>
    <div class="brandpop-list" role="listbox" aria-label="Brand profiles"><div class="sk-lines" style="padding:8px 6px">${'<div class="skeleton sk-line" style="width:70%"></div>'.repeat(3)}</div></div>
    <div class="cpop-sep"></div>
    <button type="button" class="cpop-link" data-a="manage">${icon('brand', 16)}<span>Manage brand profiles</span>${icon('chevron-right', 14)}</button>
  </div>`);
  const pop = ui.popover(anchor, el, { align: 'start', side: 'top', width: 340, focus: 'none' });
  if (pop.toggledOff) return pop;
  const list = $('.brandpop-list', el);
  const draw = brands => {
    const cur = D.draft.brand;
    const rows = brands.map(b => `<button type="button" class="brandopt" role="option" aria-selected="${b.id === cur}" data-id="${esc(b.id)}">
        ${brandDot(b)}<span class="bo-text"><b>${esc(b.name)}</b><small>${esc(brandLine(b))}</small></span>${b.id === cur ? icon('check', 16) : ''}</button>`).join('');
    list.innerHTML = rows + `<button type="button" class="brandopt" role="option" aria-selected="${!cur}" data-id="">
        ${brandDot(null)}<span class="bo-text"><b>No brand</b><small>${brands.length ? 'Keep the settings as they are' : 'A brand profile sets style, voice, presenter and how the script talks'}</small></span>${!cur ? icon('check', 16) : ''}</button>`;
    for (const b of $$('.brandopt', list)) {
      b.addEventListener('click', () => {
        const id = b.dataset.id;
        pop.close();
        if (!id) { if (D.draft.brand) { D.applyBrand(null); ui.toast('No brand — your settings stay as they are', { kind: 'info', timeout: 2400 }); } return; }
        const brand = brands.find(x => x.id === id);
        if (!brand) return;
        const did = D.applyBrand(brand);
        ui.toast(`Brand: ${brand.name}`, { kind: 'ok', description: did.length ? `Set ${did.join(' · ')}.` : 'This profile has no defaults yet — add some on Brand Profiles.' });
      });
    }
    pop.reposition && pop.reposition();
    focusFirst(list, '.brandopt');
  };
  listNav(el, '.brandopt, .cpop-link');
  getBrands().then(d => draw(d.brands || [])).catch(e => {
    list.innerHTML = `<p class="cpop-note err">${icon('alert-circle', 16)}<span>${esc(e.message || 'The brand profiles did not load.')}</span></p>`;
  });
  $('[data-a=manage]', el).addEventListener('click', () => {
    pop.close();
    P.editBrand(D.draft.brand || '', saved => {
      getBrands(true).then(d => {
        const b = saved && saved.id ? saved : null;
        if (b && b.id === D.draft.brand) {
          const fresh = (d.brands || []).find(x => x.id === b.id) || b;
          D.applyBrand(fresh);
          ui.toast(`Brand updated: ${fresh.name}`, { kind: 'ok', timeout: 2400 });
        }
      }).catch(() => {});
    });
  });
  return pop;
}

// ── Studio ("Production ▾") ───────────────────────────────────────────────────────────────────
export function openStudio(anchor) {
  const count = t => { const l = D.channels(t); return l.length + (l.some(c => c.auto_style) ? 1 : 0); };
  const el = h(`<div class="cpop studiopop">
    <div class="cpop-head"><b>Studio</b><span>what kind of video Frontier makes</span></div>
    <div class="studiopop-list" role="radiogroup" aria-label="Studio">
    ${D.STUDIOS.map(s => `<button type="button" class="studioopt" role="radio" aria-checked="${D.draft.tab === s.key}" data-t="${s.key}">
        <span class="icon-tile${D.draft.tab === s.key ? ' accent' : ''}">${icon(s.icon, 18)}</span>
        <span class="so-text"><b>${esc(s.label)}</b><small>${esc(s.line)}</small><em class="mono">${fmt.plural(count(s.key), 'style')}</em></span>
        <span class="so-check">${D.draft.tab === s.key ? icon('check', 16) : ''}</span></button>`).join('')}
    </div>
    ${D.STUDIOS.some(s => s.key === 'shorts') ? '' : `<a class="studioopt so-route" href="#/shorts" data-route="/shorts">
        <span class="icon-tile">${icon('zap', 18)}</span>
        <span class="so-text"><b>Short-form</b><small>AI-avatar videos for TikTok, Reels and Shorts — any niche, with or without a product, 9:16, 20–60 s.</small></span>
        <span class="so-check">${icon('chevron-right', 16)}</span></a>`}
    <div class="cpop-sep"></div>
    <a class="cpop-link" href="#/models">${icon('model', 16)}<span>Compare the studios</span>${icon('chevron-right', 14)}</a>
  </div>`);
  const pop = ui.popover(anchor, el, { align: 'end', side: 'top', width: 380, focus: 'none' });
  if (pop.toggledOff) return pop;
  listNav(el, '.studioopt, .cpop-link');
  // Short-form is its own page, not a composer studio: the row opens it
  for (const a of $$('.so-route', el)) a.addEventListener('click', e => { e.preventDefault(); pop.close(); router.go(a.dataset.route || '/shorts'); });
  for (const b of $$('.studioopt[data-t]', el)) {
    b.addEventListener('click', () => {
      const t = b.dataset.t;
      if (t === 'shorts') { pop.close(); router.go('/shorts'); return; }     // if draft.js ever lists it as a studio
      pop.close();
      if (t === D.draft.tab) return;
      D.setStudio(t);
      const s = D.studioOf(t);
      ui.toast(`Studio: ${s.label}`, { kind: 'info', timeout: 2200, description: D.channel() ? `Style: ${D.isAI() ? '✨ AI Style' : splitLabel(D.channel().label || D.channel().name)[0]}` : 'No styles here yet.' });
    });
  }
  $('.cpop-link', el).addEventListener('click', () => pop.close());
  focusFirst(el, '.studioopt');
  return pop;
}

// ── Local / Cloud ─────────────────────────────────────────────────────────────────────────────
/** why Cloud can't be picked right now ('' = it can) */
export function cloudWhyNot() {
  const f = D.draft.farm;
  if (!f) return 'Checking the render farm…';
  if (!f.ready) return `Not set up yet${f.why ? ` — ${f.why}` : ''}. Cloud Render walks you through it.`;
  if (D.farmBlocked()) return `${D.farmBlockReason()}.`;
  return '';
}
export function openCloud(anchor) {
  if (!D.draft.farm) poll.farmNow();
  if (!D.draft.burst) D.loadBurst();
  const build = () => {
    const why = cloudWhyNot(), on = D.farmOn();
    const q = D.draft.farm && D.draft.farm.ready && (D.draft.farm.queued || 0);
    const mOn = !on && D.draft.modal && !D.draft.cloud, mWhy = D.modalWhyNot();
    const local = !on && !mOn;
    return `<div class="cpop-head"><b>Where it renders</b><span>the same video, made here or on a rented machine</span></div>
      <div class="cloudpop-list" role="radiogroup" aria-label="Where it renders">
        <button type="button" class="cloudopt" role="radio" aria-checked="${local}" data-v="local">
          <span class="icon-tile${local ? ' accent' : ''}">${icon('monitor', 18)}</span>
          <span class="so-text"><b>Local</b><small>Keep this computer on — it makes the video here.</small></span>
          <span class="so-check">${local ? icon('check', 16) : ''}</span></button>
        <button type="button" class="cloudopt" role="radio" aria-checked="${mOn}" data-v="modal" ${mWhy && !mOn ? 'aria-disabled="true"' : ''}>
          <span class="icon-tile${mOn ? ' accent' : ''}">${icon('zap', 18)}</span>
          <span class="so-text"><b>Local + Modal finish</b><small>Footage here; the graphics and the final render on ~50 Modal machines at once — fastest on a slow computer with a fast line. Keep Frontier open until it’s back.</small>
            ${mWhy ? `<small class="so-why">${icon('lock', 13)}<span>${esc(mWhy)}</span></small>` : ''}</span>
          <span class="so-check">${mOn ? icon('check', 16) : ''}</span></button>
        <button type="button" class="cloudopt" role="radio" aria-checked="${on}" data-v="cloud" ${why ? 'aria-disabled="true"' : ''}>
          <span class="icon-tile${on ? ' accent' : ''}">${icon('cloud', 18)}</span>
          <span class="so-text"><b>Cloud</b><small>Close the laptop — a rented machine makes the video instead.</small>
            ${why ? `<small class="so-why">${icon('lock', 13)}<span>${esc(why)}</span></small>` : ''}
            ${!why && q ? `<small class="so-q mono">${fmt.plural(q, 'video')} waiting in the cloud queue</small>` : ''}</span>
          <span class="so-check">${on ? icon('check', 16) : ''}</span></button>
      </div>
      ${on ? `<p class="cpop-note">${icon('info', 16)}<span>The script is written here, then the job waits in the cloud queue — start the farm on Cloud Render.</span></p>` : ''}
      ${mOn ? `<p class="cpop-note">${icon('info', 16)}<span>Your own Modal account pays for the finish (about $0.50 for a 20-minute video; capped at $${esc(String((D.draft.burst && D.draft.burst.cap_usd) || 2))} each). If Modal can’t make it, it finishes here.</span></p>` : ''}
      <div class="cpop-sep"></div>
      <a class="cpop-link" href="#/cloud">${icon('cloud', 16)}<span>Cloud Render</span>${icon('chevron-right', 14)}</a>`;
  };
  const el = h(`<div class="cpop cloudpop">${build()}</div>`);
  let off = () => {};
  const pop = ui.popover(anchor, el, { align: 'end', side: 'top', width: 360, focus: 'none', onClose: () => off() });
  if (pop.toggledOff) return pop;
  const wire = () => {
    for (const b of $$('.cloudopt', el)) {
      b.addEventListener('click', () => {
        if (b.getAttribute('aria-disabled') === 'true') return;
        const v = b.dataset.v;
        if (v === 'modal') D.setModal(true);
        else { D.setModal(false); D.setCloud(v === 'cloud'); }
        pop.close();
        ui.toast(v === 'cloud' ? 'Cloud render on' : v === 'modal' ? 'Local + Modal finish' : 'Local render', {
          kind: 'info', timeout: 2600,
          description: v === 'cloud' ? 'Videos go to the cloud queue — close the laptop.'
            : v === 'modal' ? 'Made here, finished on Modal — keep Frontier open until the video is back.'
              : 'Keep this computer on until the video is done.',
        });
      });
    }
    $('.cpop-link', el).addEventListener('click', () => pop.close());
  };
  wire();
  listNav(el, '.cloudopt, .cpop-link');
  focusFirst(el, '.cloudopt');
  // the farm answers later: redraw in place
  off = bus.on('draft', ({ keys }) => {
    if (!(keys.includes('farm') || keys.includes('burst')) || !el.isConnected) return;
    const had = el.contains(document.activeElement);
    el.innerHTML = build();
    wire();
    pop.reposition && pop.reposition();
    if (had) focusFirst(el, '.cloudopt');
  });
  return pop;
}

// ── the + menu ────────────────────────────────────────────────────────────────────────────────
export function openPlus(anchor, actions) {
  const items = [
    { label: 'Paste a script', hint: 'Frontier follows it word for word', icon: 'type', onClick: actions.script },
    { label: 'Upload my own voiceover', hint: 'The video is built on your recording', icon: 'mic', onClick: actions.own },
    { label: 'Match a thumbnail', hint: 'Model it on a competitor video', icon: 'image', onClick: actions.thumb },
    { label: 'Extra instructions', hint: D.draft.extra.trim() ? 'Edit what you wrote' : 'Like a prompt for this video', icon: 'wand', onClick: actions.extra },
  ];
  if (D.usesCharacter()) items.push({ label: 'Character', hint: 'The person in every picture', icon: 'user', onClick: actions.character });
  if (D.draft.tab === 'avatar') items.push({ label: 'Product to sell', hint: D.productInfo() ? D.productInfo().title : 'A book or guide the host mentions', icon: 'box', onClick: actions.product });
  items.push('-', { label: 'Options…', hint: 'What goes in, subtitles, thumbnails, description', icon: 'sliders', onClick: actions.options });
  return ui.menu(anchor, items, { side: 'top', width: 300 });
}
