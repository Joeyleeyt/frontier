// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/rail.js (P1)
// "Explore styles": a horizontally scrolling rail of the current studio's real samples. Resting on a card plays
// its sample muted (core.hoverPreview — one player at a time), ▶ opens it big with sound, a click picks the style.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, bus, lightbox, hoverPreview, ls } from '../core.js';
import { sampleUrl } from '../data.js';
import * as D from '../draft.js';
import { splitLabel, stylePictureHtml, wirePosters, grabStill, cancelGrabs } from './util.js';

/** the sample url as the classic page plays it: under PRODUCTION a channel with a presenter cut plays it plain */
export function styleSample(c) { return sampleUrl(c.name, D.draft.tab === 'production' && !!c.plain_sample); }

export function mountRail(root) {
  root.innerHTML = `<div class="section-head hm-sec-head"><h2>Explore styles</h2><span class="hm-rail-sub subtle"></span><span class="spacer"></span>
      <div class="hm-rail-nav"><button type="button" class="btn icon ghost sm" data-dir="-1" aria-label="Scroll the styles back">${icon('chevron-left', 16)}</button>
      <button type="button" class="btn icon ghost sm" data-dir="1" aria-label="Scroll the styles on">${icon('chevron-right', 16)}</button></div>
      <a href="#/styles" class="hm-viewall">Browse all ${icon('chevron-right', 14)}</a></div>
    <div class="hm-rail-wrap"><div class="scroll-x hm-rail" role="list" aria-label="Styles"></div></div>`;
  const track = $('.hm-rail', root), sub = $('.hm-rail-sub', root);
  let cleanups = [], drawnFor = '';

  function cards() {
    const list = D.channels().filter(c => c.sample);
    const out = [];
    const ai = list.find(c => c.auto_style);
    if (ai) out.push({ c: ai, ai: true });
    for (const c of list) out.push({ c, ai: false });
    return out;
  }
  function cardHtml(e) {
    const c = e.c, src = styleSample(c);
    const cur = D.draft.style === c.name && (e.ai ? D.isAI() : !D.isAI() || !c.auto_style);
    const [nm, subl] = splitLabel(c.label || c.name);
    const line = e.ai ? D.AI_SHORT : c.auto_style ? `One fixed look${c.tagline ? ' · ' + c.tagline : ''}` : (c.tagline || subl || c.description || '');
    return `<div class="media-card hm-style${cur ? ' current' : ''}" role="listitem" tabindex="0" data-style="${esc(c.name)}" data-ai="${e.ai ? 1 : 0}"
        aria-label="${esc(e.ai ? '✨ AI Style' : nm)}${cur ? ' (current style)' : ''} — pick this style">
      <div class="media16x9">${stylePictureHtml(c, src)}
        ${e.ai ? '<span class="media-tl"><span class="badge accent">✨ AI Style</span></span>' : ''}
        ${cur ? `<span class="media-tr"><span class="badge hm-cur">${icon('check', 12)}Current</span></span>` : ''}
        ${c.language && c.language !== 'English' ? `<span class="media-badge">${esc(c.language)}</span>` : ''}
        <button type="button" class="media-play" data-play aria-label="Watch the ${esc(nm)} sample with sound">${icon('play-fill', 18)}</button>
      </div>
      <div class="mc-body"><span class="mc-title">${esc(e.ai ? '✨ AI Style' : nm)}</span><span class="mc-meta clamp-2">${esc(line)}</span></div>
    </div>`;
  }
  function draw() {
    const key = `${D.draft.tab}|${D.draft.style}|${D.isAI()}|${D.channels().length}`;
    if (key === drawnFor) return;
    drawnFor = key;
    cleanups.forEach(f => f()); cleanups = [];
    const list = cards();
    const st = D.studioOf();
    sub.textContent = list.length ? `${st.label} · ${list.length} ${list.length === 1 ? 'sample' : 'samples'}` : '';
    root.hidden = !list.length;
    if (!list.length) { track.innerHTML = ''; return; }
    const keepLeft = track.scrollLeft;
    track.innerHTML = list.map(cardHtml).join('');
    track.scrollLeft = keepLeft;
    wirePosters(track, D.catalog().byName);
    for (const card of $$('.hm-style', track)) {
      const c = D.catalog().byName[card.dataset.style];
      if (!c) continue;
      const media = $('.media16x9', card);
      cleanups.push(hoverPreview(media, { src: styleSample(c), delay: 160 }));
      // no reference still: take one from the sample (one hidden video at a time)
      if (!c.reference && media.querySelector('.media-ph')) {
        grabStill(styleSample(c)).then(url => {
          if (!url || !card.isConnected) return;
          const ph = media.querySelector('.media-ph');
          if (ph) ph.replaceWith(h(`<img src="${esc(url)}" alt="" decoding="async">`));
        });
      }
    }
    updateNav();
  }
  function pick(card) {
    const name = card.dataset.style, ai = card.dataset.ai === '1';
    const c = D.catalog().byName[name];
    if (!c) return;
    D.setStyle(name, c.auto_style ? { auto: ai } : {});
    const main = document.getElementById('main');
    const composer = document.querySelector('.composer');
    if (main && composer) composer.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  track.addEventListener('click', e => {
    const card = e.target.closest('.hm-style');
    if (!card) return;
    if (e.target.closest('[data-play]')) {
      e.stopPropagation();
      const c = D.catalog().byName[card.dataset.style];
      if (!c) return;
      ls.setRaw('fs.onb.sample', '1');
      bus.emit('onboarding');
      lightbox({ title: card.dataset.ai === '1' ? '✨ AI Style — sample' : `${splitLabel(c.label || c.name)[0]} — sample`, subtitle: c.tagline || '', src: styleSample(c) });
      return;
    }
    pick(card);
  });
  track.addEventListener('keydown', e => {
    const card = e.target.closest && e.target.closest('.hm-style');
    if (!card || e.target !== card) return;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(card); }
    else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const to = e.key === 'ArrowRight' ? card.nextElementSibling : card.previousElementSibling;
      if (to) { to.focus(); to.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' }); }
    }
  });
  function updateNav() {
    const max = track.scrollWidth - track.clientWidth - 2;
    const [prev, next] = $$('.hm-rail-nav button', root);
    prev.disabled = track.scrollLeft <= 2;
    next.disabled = track.scrollLeft >= max;
    root.classList.toggle('can-left', track.scrollLeft > 2);
    root.classList.toggle('can-right', track.scrollLeft < max);
  }
  for (const b of $$('.hm-rail-nav button', root)) {
    b.addEventListener('click', () => track.scrollBy({ left: (+b.dataset.dir) * Math.max(240, track.clientWidth * 0.8), behavior: 'smooth' }));
  }
  track.addEventListener('scroll', () => updateNav(), { passive: true });
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => updateNav()) : null;
  if (ro) ro.observe(track);

  const off = bus.on('draft', ({ keys }) => { if (keys.some(k => ['style', 'tab', 'auto', 'channels', 'ready'].includes(k))) draw(); });
  draw();
  return () => { off(); cleanups.forEach(f => f()); cleanups = []; cancelGrabs(); if (ro) ro.disconnect(); };
}
