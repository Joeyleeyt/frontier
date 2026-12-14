// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/makestyle.js (engine v6, UI row) — "Make your own style" (#/makestyle)
// One clear path for a first-time user, three ways in, each with what it needs and how long it takes:
//   A  Copy a video you like    → the Style Copier (stylecopy.js openCopyModal; times = its measured DEPTHS)
//   B  Describe it to Claude Code → a message built from three fields, the Frontier folder to open, copy buttons
//   C  Let AI design every video → ✨ AI Style (#/styles?s=ai), nothing to set up
// Then "what happens next" (Your styles, the measured render time on every card, refine with Claude Code).
// GET /api/v6/makestyle → {folder, claude_cli, copier, guide, own_styles}. Deep link #/makestyle?w=copy|claude|ai.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, api, router, copyText, ui } from '../core.js';
import * as SC from './stylecopy.js';
import * as V6 from '../v6/estimates.js';

const LANGS = ['English', 'Czech', 'Polish', 'German', 'Spanish', 'French', 'Portuguese', 'Italian'];
const ASK_DEFAULT = { niche: '', look: '', ref: '', lang: 'English' };

/** the first message for Claude Code, from the three fields (placeholders kept where a field is empty) */
export function claudeMessage(f) {
  const niche = (f.niche || '').trim() || '<the niche — e.g. Cold War spy stories>';
  const look = (f.look || '').trim() || '<the look — e.g. dark archival footage, slow push-ins, serif titles, map animations>';
  const ref = (f.ref || '').trim();
  const lang = f.lang && f.lang !== 'English' ? ` The narration and every word on screen are in ${f.lang}.` : '';
  return `Make me a new Frontier style for ${niche} videos. The look: ${look}.${lang}`
    + (ref ? ` Study ${ref} for its editing only — pace, cuts, type, colour, sound — and never copy its name, logo, presenter or narration.` : '')
    + ' Write the style file as CLAUDE.md → "Creating a style" says (start from the closest shipped style), check that it loads,'
    + ' render a short sample, look at it, and tell me when it shows under Your styles in the Style library.';
}

function depthLine() {
  const d = SC.DEPTHS || [];
  return d.length ? d.map(x => `<li><b>${esc(x.label)}</b><span class="mono">${esc(x.est)}</span><small>${esc(x.line)}</small></li>`).join('') : '';
}

function pathCard(k, n, title, sub, time, body, cta) {
  return `<section class="mk-path card" data-w="${k}" id="mk-${k}" aria-labelledby="mk-${k}-h">
    <header class="mk-path-head">
      <span class="mk-num" aria-hidden="true">${n}</span>
      <div class="mk-path-title"><h2 id="mk-${k}-h">${title}</h2><p>${sub}</p></div>
      <span class="mk-time badge outline">${icon('timer', 12)}${time}</span>
    </header>
    <div class="mk-path-body">${body}</div>
    <footer class="mk-path-foot">${cta}</footer>
  </section>`;
}

function pageHTML(info) {
  const copier = info.copier !== false;
  const a = pathCard('copy', 'A', 'Copy a video you like', 'The fastest way to a look you already know works.',
    `${esc((SC.DEPTHS || [])[0] ? SC.DEPTHS[0].est : '30–45 min')} – ${esc((SC.DEPTHS || [])[2] ? SC.DEPTHS[2].est : '3 h')}`,
    `<ol class="mk-steps">
      <li><b>Paste a link</b> to a YouTube video or channel, or an X post — or upload a video file.</li>
      <li><b>Choose how closely Claude studies it.</b><ul class="mk-depths">${depthLine()}</ul></li>
      <li><b>Frontier builds the style and renders a 1-minute sample.</b> It shows under <i>Your styles</i>, with its own render time.</li>
    </ol>
    <p class="mk-rule">${icon('shield', 14)}<span>It copies the editing — pace, cuts, type, colour, sound — never the channel: no names, logos, presenters or narration.</span></p>
    ${copier ? '' : `<p class="mk-warn">${icon('alert', 14)}<span>The style copier is not in this Frontier folder yet — update Frontier, then restart it.</span></p>`}`,
    `<button type="button" class="btn primary" data-a="copy"${copier ? '' : ' disabled'}>${icon('link', 16)}<span>Paste a link</span></button>
     <button type="button" class="btn ghost" data-a="upload"${copier ? '' : ' disabled'}>${icon('upload', 16)}<span>Upload a video</span></button>`);
  const b = pathCard('claude', 'B', 'Describe it to Claude Code', 'Say what you want in plain words; Claude writes the style file.',
    'about 10–20 min',
    `<div class="mk-fields">
      <label class="field"><span class="field-label">Your niche</span><input class="input" data-f="niche" maxlength="120" placeholder="e.g. Cold War spy stories"></label>
      <label class="field"><span class="field-label">The look</span><input class="input" data-f="look" maxlength="200" placeholder="e.g. dark archival footage, slow push-ins, serif titles"></label>
      <label class="field"><span class="field-label">Inspiration <span class="mk-opt">optional</span></span><input class="input" data-f="ref" maxlength="200" placeholder="a video link or a channel name"></label>
      <label class="field"><span class="field-label">Language</span><select class="select" data-f="lang">${LANGS.map(l => `<option>${l}</option>`).join('')}</select></label>
    </div>
    <div class="field mk-msg"><span class="field-label">Your first message</span><textarea class="textarea" rows="5" readonly data-msg></textarea></div>
    <ol class="mk-steps compact">
      <li>Open this folder in Claude Code: <span class="mk-folder"><code data-folder>${esc(info.folder || 'the Frontier folder')}</code>
        <button type="button" class="btn xs ghost" data-a="folder" aria-label="Copy the folder path">${icon('copy', 13)}</button></span></li>
      <li>Paste the message. Claude asks what it needs, writes the style and renders a sample.</li>
      <li>Reload this page — the style is under <i>Your styles</i>.</li>
    </ol>
    <p class="mk-cli ${info.claude_cli ? 'ok' : 'warn'}">${icon(info.claude_cli ? 'check' : 'info', 14)}<span>${info.claude_cli
      ? 'Claude Code is installed on this computer.' : 'Claude Code is not installed yet — get it at claude.ai/code, sign in, then open this folder.'}</span></p>`,
    `<button type="button" class="btn primary" data-a="msg">${icon('copy', 16)}<span>Copy the message</span></button>`);
  const c = pathCard('ai', 'C', 'Let AI design every video', 'No setup at all: each title gets its own look.', 'nothing to set up',
    `<p class="mk-p">✨ <b>AI Style</b> designs a new look for every title — it learns from a viral video in your niche, follows your extra
      instructions like a prompt, and matches real footage to every sentence. Pick it once; switch to a fixed style any time.</p>
     <div class="mk-est" data-mk-est></div>`,
    `<button type="button" class="btn" data-a="ai">${icon('sparkles', 16)}<span>Use ✨ AI Style</span></button>`);
  return `<div class="page mk-page ms-page">
    <header class="page-head">
      <div class="ph-icon">${icon('wand', 20)}</div>
      <div class="ph-text"><h1>Make your own style</h1><p>A style is the look of every video a channel makes — footage, type, colour, captions, pace, voice and sound. Pick the way in that fits you.</p></div>
      <div class="ph-actions"><a class="btn ghost sm" href="#/styles">${icon('styles', 16)}<span>Browse styles</span></a></div>
    </header>
    <div class="mk-quick" role="group" aria-label="Which describes you?">
      <button type="button" class="mk-q" data-go="copy">${icon('video', 18)}<span><b>I have a video I love</b><small>Copy its look</small></span></button>
      <button type="button" class="mk-q" data-go="claude">${icon('wand', 18)}<span><b>I can describe the look</b><small>Claude Code builds it</small></span></button>
      <button type="button" class="mk-q" data-go="ai">${icon('sparkles', 18)}<span><b>I just want good videos</b><small>✨ AI Style</small></span></button>
    </div>
    <a class="mk-trx" href="#/translate">${icon('globe', 18)}<span><b>Want a whole channel like one that already works — in your language?</b><small>Translate a channel: Frontier studies their videos, builds this style for you, names the channel and translates their five biggest titles.</small></span>${icon('arrow-right', 16)}</a>
    <div class="mk-paths">${a}${b}${c}</div>
    <section class="mk-next" aria-labelledby="mk-next-h"><h2 id="mk-next-h" class="overline">What happens next</h2>
      <ul>
        <li>${icon('layers', 16)}<span>Your style shows under <b>Styles → Your styles</b>${info.own_styles ? ` — you have <b>${esc(info.own_styles)}</b> already` : ''}. Use it like any other.</span></li>
        <li>${icon('timer', 16)}<span>Every style card shows its <b>render time</b>, measured on this computer from your own renders. 3D is always an option you switch on, with its own time.</span></li>
        <li>${icon('edit', 16)}<span>Want it different? Open the style in Styles → <b>Refine with Claude Code</b>, or just tell Claude what to change.</span></li>
      </ul>
    </section>
  </div>`;
}

// ── the page ──────────────────────────────────────────────────────────────────────────────────
let _form = { ...ASK_DEFAULT };

function focusPath(root, k) {
  const card = $(`#mk-${k}`, root);
  if (!card) return;
  for (const c of $$('.mk-path', root)) c.classList.toggle('picked', c === card);
  card.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  const first = card.querySelector('input, button.btn.primary, button.btn');
  if (first) setTimeout(() => first.focus({ preventScroll: true }), 250);
}

export default {
  id: 'makestyle',
  title: 'Make your own style',
  icon: 'wand',
  async render(root, route) {
    let info = {};
    try { info = await api('/api/v6/makestyle'); } catch { info = {}; }
    const view = h(pageHTML(info));
    root.replaceChildren(view);
    const msg = $('[data-msg]', view);
    const draw = () => { msg.value = claudeMessage(_form); };
    for (const el of $$('[data-f]', view)) {
      el.value = _form[el.dataset.f] || (el.tagName === 'SELECT' ? 'English' : '');
      el.addEventListener('input', () => { _form[el.dataset.f] = el.value; draw(); });
    }
    draw();
    // the AI Style's render time, measured on this computer (the same numbers as the style cards)
    const est = $('[data-mk-est]', view);
    V6.load().then(() => {
      const e = V6.renderMin(info.ai_style || 'documentary', 10);
      if (!e || !est.isConnected) return;
      est.innerHTML = `${icon('timer', 14)}<span>A 10-minute video renders in <b>≈ ${esc(V6.approx(e.mid))}</b> on this computer.</span>`
        + `<small>${esc(V6.basisText(e))}</small>`;
    });
    view.addEventListener('click', ev => {
      const q = ev.target.closest('[data-go]');
      if (q) { focusPath(view, q.dataset.go); return; }
      const b = ev.target.closest('[data-a]');
      if (!b || b.disabled) return;
      const a = b.dataset.a;
      if (a === 'copy' || a === 'upload') SC.openCopyModal({});
      else if (a === 'msg') copyText(msg.value);
      else if (a === 'folder') copyText(info.folder || '');
      else if (a === 'ai') router.go('/styles?s=ai');
    });
    const w = (route && route.query && route.query.w) || '';
    if (['copy', 'claude', 'ai'].includes(w)) setTimeout(() => focusPath(view, w), 60);
    if (!info.folder) ui.toast('Restart Frontier to finish setting up this page (Models & Keys → Restart now).', { kind: 'warn' });
    return () => {};
  },
};
