// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/checklist.js (P1)
// The first-run checklist on Home — only while there are no videos yet or a base key is missing:
//   Add your keys → Pick a style → Watch its sample → Make your first video. Each step ticks from real state.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, bus, ls, lightbox } from '../core.js';
import { baseMissing, getJobs, jobsCached, channelsCached } from '../data.js';
import * as D from '../draft.js';
import { splitLabel } from './util.js';
import { styleSample } from './rail.js';
import * as P from './pickers.js';

export function mountChecklist(root, { focusComposer }) {
  let jobs = jobsCached();
  // the voice counts as set up when GET /api/voice names a service with a key (ElevenLabs too) — draft.missingBase
  const missingNow = () => (D.draft.ready ? D.missingBase() : baseMissing(channelsCached()));

  function steps() {
    const missing = missingNow();
    const c = D.channel();
    const name = c ? (D.isAI() ? '✨ AI Style' : splitLabel(c.label || c.name)[0]) : '';
    const made = !!((jobs && jobs.jobs && jobs.jobs.length) || ls.raw('fs.onb.sent') === '1');
    return [
      { k: 'keys', done: !missing.length, title: 'Add your keys',
        sub: missing.length ? missing[0].why.replace(/\s*\.$/, '') : 'Claude and a voice service are ready',
        act: missing.length ? { label: 'Models & Keys', href: '#/models' } : null },
      { k: 'style', done: ls.raw('fs.onb.style') === '1', title: 'Pick a style',
        sub: name ? `Now: ${name}` : 'Every style has a real sample', act: { label: 'Browse styles', id: 'style' } },
      { k: 'sample', done: ls.raw('fs.onb.sample') === '1', title: 'Watch its sample',
        sub: c && c.sample ? 'See what this style makes' : 'This style has no sample yet', act: c && c.sample ? { label: 'Watch', id: 'sample' } : null },
      { k: 'video', done: made, title: 'Make your first video',
        sub: made ? 'On its way' : 'Type a title — Frontier does the rest', act: made ? null : { label: 'Type a title', id: 'title' } },
    ];
  }

  function draw() {
    const missing = missingNow();
    const show = !!jobs && ((!jobs.failed && !(jobs.jobs || []).length) || missing.length > 0);
    root.hidden = !show;
    if (!show) { root.innerHTML = ''; root.dataset.html = ''; return; }
    const list = steps(), n = list.filter(s => s.done).length;
    const cur = list.findIndex(s => !s.done);
    const html = `<div class="hm-check card">
      <div class="hc-head"><div><h2>Get your first video out</h2><p>Four steps, about two minutes — then Frontier does the rest.</p></div>
        <span class="hc-count mono" aria-label="${n} of 4 done">${n}/4</span></div>
      <div class="progress thin hc-bar" style="--p:${n / 4}" aria-hidden="true"><i></i></div>
      <ol class="hc-steps">${list.map((s, i) => `
        <li class="hc-step${s.done ? ' done' : ''}${i === cur ? ' now' : ''}">
          <span class="hc-mark" aria-hidden="true">${s.done ? icon('check', 14) : i + 1}</span>
          <span class="hc-text"><b>${esc(s.title)}</b><small class="clamp-2">${esc(s.sub)}</small>
            <span class="sr-only">${s.done ? '— done' : i === cur ? '— next' : ''}</span></span>
          ${s.act ? (s.act.href ? `<a class="btn xs${i === cur ? '' : ' ghost'}" href="${esc(s.act.href)}">${esc(s.act.label)}</a>`
            : `<button type="button" class="btn xs${i === cur ? '' : ' ghost'}" data-act="${esc(s.act.id)}">${esc(s.act.label)}</button>`) : ''}
        </li>`).join('')}</ol></div>`;
    if (root.dataset.html === html) return;          // nothing changed (a voice refresh): keep the nodes and the focus
    root.dataset.html = html;
    root.innerHTML = html;
    for (const b of $$('[data-act]', root)) {
      b.addEventListener('click', () => {
        const a = b.dataset.act;
        if (a === 'style') P.pickStyle(b);
        else if (a === 'title') focusComposer();
        else if (a === 'sample') {
          const c = D.channel();
          if (!c) return;
          ls.setRaw('fs.onb.sample', '1');
          lightbox({ title: `${D.isAI() ? '✨ AI Style' : splitLabel(c.label || c.name)[0]} — sample`, subtitle: c.tagline || '', src: styleSample(c) });
          draw();
        }
      });
    }
  }

  const offs = [
    bus.on('jobs', d => { jobs = d; draw(); }),
    bus.on('channels', () => draw()),
    bus.on('onboarding', () => draw()),
    bus.on('draft', ({ keys }) => { if (keys.some(k => ['style', 'auto', 'tab', 'sent', 'ready', 'voice', 'channels'].includes(k))) draw(); }),
  ];
  if (!jobs) getJobs().then(d => { jobs = d; draw(); }).catch(() => { jobs = { jobs: [], failed: true }; draw(); });
  draw();
  return () => offs.forEach(f => f());
}
