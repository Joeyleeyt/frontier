// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/modals.js (P1)
// "Extra instructions" (fr.extra, ≤ 4000 characters; "@" styles, YouTube links and photos as references — refs.js)
// and the roomy script editor (the composer's script field, with a live word count and the length it makes at the
// channel's words a minute).
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, h, icon, ui, fmt } from '../core.js';
import * as D from '../draft.js';
import { wordCount } from './util.js';
import { attachRefs } from './refs.js';
import { attachScriptPaste } from './scriptfmt.js';

const EXTRA_MAX = 4000;

export function openExtra() {
  const body = h(`<div class="cmodal">
    <div class="cmodal-tip">${icon('wand', 18)}<div>
      <b>Talk to it like a prompt.</b>
      <p>The script writer, the storyboard and the graphics all read this — for this video and the next ones, until you change it.</p>
      <p class="subtle">e.g. Use the movement from @roster, the post graphics from @pages and the person animations from @meta. Make the intro like https://youtu.be/…</p>
    </div></div>
    <div class="field">
      <span class="field-label"><label for="cmExtra">Extra instructions</label><span class="spacer"></span><span class="cm-count mono" aria-live="polite"></span></span>
      <textarea id="cmExtra" class="textarea" rows="7" maxlength="${EXTRA_MAX}" placeholder="e.g. Explain it for beginners. Use the movement from @roster. Make the intro like https://youtu.be/…"></textarea>
    </div>
  </div>`);
  const ta = $('textarea', body), count = $('.cm-count', body);
  ta.value = D.draft.extra || '';
  const upd = () => {
    const n = ta.value.length;
    count.textContent = `${fmt.num(n)} / ${fmt.num(EXTRA_MAX)}`;
    count.classList.toggle('warn-text', n > EXTRA_MAX * 0.9);
  };
  upd();
  ta.addEventListener('input', upd);
  const foot = h(`<div style="display:contents">
    ${D.draft.extra.trim() ? `<button type="button" class="btn ghost left" data-a="clear">${icon('trash', 16)}<span>Clear</span></button>` : ''}
    <button type="button" class="btn" data-a="cancel">Discard</button>
    <button type="button" class="btn primary" data-a="save">Save instructions</button></div>`);
  let refs = null;
  const m = ui.modal({ title: 'Extra instructions', subtitle: 'Anything the writer should know — tone, focus, what to leave out.', body, footer: foot, size: 'md', initialFocus: () => ta,
    onClose: () => refs && refs.destroy() });
  refs = attachRefs(ta);                       // "@" styles, YouTube links and photos (refs.js)
  const save = () => { D.set({ extra: ta.value.slice(0, EXTRA_MAX) }); m.close(); ui.toast(ta.value.trim() ? 'Extra instructions saved' : 'Extra instructions cleared', { kind: 'ok', timeout: 1800 }); };
  foot.querySelector('[data-a=save]').addEventListener('click', save);
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => m.close());
  const clr = foot.querySelector('[data-a=clear]');
  if (clr) clr.addEventListener('click', () => { ta.value = ''; upd(); refs.refresh(); ta.focus(); });
  ta.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); } });
  setTimeout(() => { ta.setSelectionRange(ta.value.length, ta.value.length); }, 40);
  return m;
}

export function openScript() {
  const c = D.channel() || {};
  const wpm = c.wpm || 140;
  const body = h(`<div class="cmodal">
    <div class="cmodal-tip">${icon('type', 18)}<div>
      <b>Frontier reads it word for word.</b>
      <p>Write it the way it should be spoken: full sentences, numbers as you’d say them, no stage directions. The video is as long as the script, so the length setting no longer applies.</p>
    </div></div>
    <div class="field">
      <span class="field-label"><label for="cmScript">Your script</label><span class="spacer"></span><span class="cm-count mono" aria-live="polite"></span></span>
      <textarea id="cmScript" class="textarea cm-script" rows="14" placeholder="Paste your script — or leave it empty and Frontier writes one in your channel’s style…"></textarea>
    </div>
  </div>`);
  const ta = $('textarea', body), count = $('.cm-count', body);
  ta.value = D.draft.script || '';
  const upd = () => {
    const w = wordCount(ta.value);
    count.textContent = w ? `${fmt.num(w)} ${w === 1 ? 'word' : 'words'} · ≈ ${fmt.mins(Math.max(0.3, w / wpm))} at ${wpm} wpm` : 'empty — Frontier writes it';
  };
  upd();
  ta.addEventListener('input', upd);
  attachScriptPaste(ta, { write: text => { ta.value = text; upd(); } });
  const foot = h(`<div style="display:contents">
    ${D.draft.script.trim() ? `<button type="button" class="btn ghost left" data-a="clear">${icon('trash', 16)}<span>Clear</span></button>` : ''}
    <button type="button" class="btn" data-a="cancel">Discard</button>
    <button type="button" class="btn primary" data-a="save">Save script</button></div>`);
  const m = ui.modal({ title: 'Your script', subtitle: c.label ? `For ${c.label.split(' — ')[0]} · ${wpm} words a minute` : 'Paste a finished script', body, footer: foot, size: 'lg', initialFocus: () => ta });
  const save = () => { D.set({ script: ta.value }); m.close(); };
  foot.querySelector('[data-a=save]').addEventListener('click', save);
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => m.close());
  const clr = foot.querySelector('[data-a=clear]');
  if (clr) clr.addEventListener('click', () => { ta.value = ''; upd(); ta.focus(); });
  ta.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); } });
  return m;
}
