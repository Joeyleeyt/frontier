// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/scriptfmt.js — "Add the chapter headings" (2026-11-22)
// A channel whose chapters are cards (NOSTALGIA, VINTAGE, HEARTH, MOVIE COUNTDOWN, GTA 6, COURTSIDE) reads them from
// the script's "## " lines. A pasted script without them is formatted by the server (POST /api/script/format →
// scriptfmt.py: never a spoken word changed) and shown here for review — the cards it will make, anything that would
// come out wrong, and the script itself, editable — before the video starts.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, h, esc, icon, ui, api } from '../core.js';
import * as D from '../draft.js';

// ── bold lines are headings (2026-11-22: the VAs mark every heading in bold and never type "##") ───────────────
/** the whole text is one Google Docs link (pasted in place of the script) */
export const isDocLink = D.isDocLink;
const normT = s => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
// scriptfmt.py LABELS: a writer's label is neither a part nor spoken
const LABELS = new Set(['intro', 'introduction', 'hook', 'the hook', 'cold open', 'opening', 'conclusion', 'outro',
  'closing', 'ending', 'the end', 'script', 'voiceover', 'narration']);

/** HTML on the clipboard (Google Docs, Word, a web page) -> {text, headings}: every paragraph that is bold all the
 *  way through (or an h1–h3) and short becomes a "## " line; null when the HTML holds no paragraphs. Google Docs
 *  wraps everything in <b style="font-weight:normal">, so an element's own font-weight wins over its tag. */
export function boldToHeadings(html, title = '') {
  let doc;
  try { doc = new DOMParser().parseFromString(String(html || ''), 'text/html'); } catch { return null; }
  const BLOCK = 'p,h1,h2,h3,h4,h5,h6,li';
  let blocks = Array.from(doc.body.querySelectorAll(BLOCK)).filter(b => !b.querySelector(BLOCK));
  if (!blocks.length) blocks = Array.from(doc.body.querySelectorAll('div')).filter(b => !b.querySelector('div,' + BLOCK));
  if (!blocks.length) return null;
  const weight = el => {
    const fw = (el.style && el.style.fontWeight || '').toLowerCase();
    if (fw) return fw === 'bold' || fw === 'bolder' || parseInt(fw, 10) >= 600;
    if (/^(B|STRONG)$/.test(el.tagName)) return true;
    return null;                                     // says nothing: ask the parent
  };
  const isBold = (node, block) => {
    if (/^H[1-3]$/.test(block.tagName)) return true;       // a "Heading 1" in Google Docs is not bold, and is a title
    for (let el = node.parentElement; el; el = el.parentElement) {
      const w = weight(el);
      if (w !== null) return w;
      if (el === block) break;
    }
    return false;
  };
  // the lines of a block: a title and its narration often share one paragraph (Shift+Enter)
  const linesOf = b => {
    const walker = doc.createTreeWalker(b, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    const lines = [[]];
    for (let t = walker.nextNode(); t; t = walker.nextNode()) {
      if (t.nodeType === 1) { if (t.tagName === 'BR') lines.push([]); continue; }
      lines[lines.length - 1].push(t);
    }
    return lines.map(nodes => {
      const text = nodes.map(t => t.nodeValue).join('').replace(/[\s\u00a0]+/g, ' ').trim();
      const said = nodes.filter(t => /[\p{L}\p{N}]/u.test(t.nodeValue));      // a colon left out of the bold is no narration
      return { text, bold: said.length > 0 && said.every(t => isBold(t, b)) };
    }).filter(l => l.text);
  };
  const out = [], heads = [], dropped = [];
  let n = 0, long = 0, longBold = 0;
  for (const { text, bold } of blocks.flatMap(linesOf)) {
    if (bold && text.split(' ').length <= 15) {
      const t = text.replace(/^[#\s]+/, '').replace(/\s*:$/, '');
      // the video's own title on top, or "Introduction" / "Outro": no card, and the narrator never reads it
      if (LABELS.has(normT(t)) || (!out.length && title && normT(t) === normT(title))) { dropped.push(t); continue; }
      out.push('## ' + t); heads.push(t); n++;
    } else { out.push(text); if (text.split(' ').length > 15) { long++; if (bold) longBold++; } }
  }
  // narration in bold too (a doc bold all the way through): bold marks nothing here, the formatter finds the titles
  if (longBold * 2 > long) return null;
  return { text: out.join('\n\n') + '\n', headings: n, heads, dropped, paragraphs: out.length };
}

/** The narration is the clipboard's plain text, never a word less: where the HTML reads differently (nested lists, text
 *  outside its paragraphs) the plain lines stand and only the lines that are bold titles get their "## ". */
function keepWords(got, plain) {
  if (!got || !got.headings) return got;
  const letters = t => String(t).replace(/[^\p{L}]/gu, '').toLowerCase();
  if (letters(got.dropped.join(' ') + got.text).length === letters(plain).length) return got;
  const heads = new Set(got.heads.map(normT)), dropped = new Set(got.dropped.map(normT));
  const lines = plain.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
  const out = [];
  let n = 0;
  for (const l of lines) {
    const k = normT(l.replace(/^\s*(?:\d+[.)]|[*•◦-])\s+/, '')) || normT(l);
    if (dropped.has(k)) { dropped.delete(k); continue; }
    if (heads.has(k)) { out.push('## ' + l.replace(/^\s*(?:\d+[.)]|[*•◦-])\s+/, '').replace(/\s*:$/, '')); n++; } else out.push(l);
  }
  return { ...got, text: out.join('\n\n') + '\n', headings: n, paragraphs: out.length };
}

/** A paste into a script box: the bold titles of a Google Doc (or Word, or a page) become "## " headings, for a channel
 *  that reads them — plain text loses the bold, and the narrator read the titles out loud (2026-11-23). Says what it did,
 *  with Undo (the plain paste) and Check. `write(text)` puts the box's whole new text in place. */
export function attachScriptPaste(ta, { write, check } = {}) {
  ta.addEventListener('paste', e => {
    const cd = e.clipboardData, mk = (D.channel() || {}).script_marks || {};
    if (!cd || !mk.heads || mk.unsupported) return;
    const plain = cd.getData('text/plain') || '';
    if (isDocLink(plain) || /^[ \t]*#{1,3}[ \t]*\S/m.test(plain)) return;       // a link is read, "##" is already there
    const got = keepWords(boldToHeadings(cd.getData('text/html'), D.titleLines()[0] || ''), plain);
    // a whole script in bold marks nothing
    if (!got || !got.headings || got.headings * 2 > got.paragraphs) return;
    e.preventDefault();
    const v = ta.value, a = ta.selectionStart, z = ta.selectionEnd;
    const put = text => { const left = v.slice(0, a), right = v.slice(z);
      write((left && !/\n\s*$/.test(left) ? left + '\n\n' : left) + text + right); };
    put(got.text);
    ui.toast(`${got.headings} bold ${got.headings === 1 ? 'title' : 'titles'} became ${got.headings === 1 ? 'a part heading' : 'part headings'}`, {
      kind: 'ok', timeout: 9000,
      description: `The narrator doesn’t read ${got.headings === 1 ? 'it' : 'them'}.${got.dropped.length ? ` Taken out: ${got.dropped.map(t => `“${t}”`).join(', ')}.` : ''}`,
      action: check ? { label: 'Check them', fn: check } : { label: 'Undo', fn: () => put(plain) } });
  });
}

/** "Read the script from the doc": the link in the script box is replaced by the doc's text, its bold lines as headings.
 *  `check` opens the card preview, the same as after a paste (2026-11-23). */
export async function readDocInto(write, check) {
  const url = String(D.draft.script || '').trim();
  try {
    const r = await readDoc(url);
    if (String(D.draft.script || '').trim() !== url) return;                  // changed meanwhile
    write(r.text || '');
    const mk = (D.channel() || {}).script_marks || {}, heads = mk.heads && !mk.unsupported;
    ui.toast(`Script read from the doc${r.headings ? ` · ${r.headings} bold ${r.headings === 1 ? 'title' : 'titles'} became headings` : ''}`, check && r.headings && heads
      ? { kind: 'ok', timeout: 15000, description: 'Check the cards before the video starts.', action: { label: 'Check them', fn: check } }
      : { kind: 'ok', timeout: 5000 });
  } catch (e) {
    ui.toast('The doc could not be read', { kind: 'err', description: e.message || String(e), timeout: 12000 });
  }
}

/** read a Google Docs link through the server (gdoc.py) -> {title, text, headings}; throws with the reason */
export async function readDoc(url) {
  return api('/api/script/fetch', { body: { url: String(url || '').trim() } });
}

/** openFormat({ sending, onUse, onSkip }) — `sending`: opened by the send button (footer offers to make it). */
export function openFormat({ sending = false, onUse, onSkip } = {}) {
  const c = D.channel() || {};
  const label = String(c.label || '').split(' — ')[0] || 'this style';
  const mk = c.script_marks || {}, lacks = D.missingMarks(), miss = lacks || { heads: !!mk.heads, clips: !!mk.clips };
  const reads = [mk.heads ? (mk.cards ? 'a title card for every chapter from the script’s “##” lines' : 'its chapter headings and music changes from the script’s “##” lines') : '',
    mk.clips ? 'real interview clips where the script has a “[[clip: …]]” line' : ''].filter(Boolean).join(', and ');
  const body = h(`<div class="cmodal sfm">
    <div class="cmodal-tip">${icon('type', 18)}<div>
      <b>${esc(label)} makes ${esc(reads || 'its chapters from the script’s marker lines')}.</b>
      <p>${lacks ? `This script is missing ${miss.heads && miss.clips ? 'both' : 'them'}, so Frontier is adding them. A title on a line of its own becomes a heading. The narrator never reads headings, and every other word stays exactly as you wrote it.` : 'Check them before the video starts. The narrator never reads a heading, and every other word stays exactly as you wrote it.'}</p>
    </div></div>
    <div class="sfm-state"><span class="spinner"></span><span>Adding the chapter headings…</span></div>
    <div class="sfm-result" hidden>
      <div class="sfm-fixes"></div>
      <div class="sfm-problems"></div>
      <div class="field">
        <span class="field-label"><span class="sfm-count"></span><span class="spacer"></span><span class="sfm-same mono"></span></span>
        <ol class="sfm-cards"></ol>
      </div>
      <div class="field sfm-clips-wrap" hidden>
        <span class="field-label"><span class="sfm-clips-count"></span></span>
        <ul class="sfm-clips"></ul>
      </div>
      <div class="field">
        <span class="field-label"><label for="sfmScript">The script with its headings</label><span class="spacer"></span>
          <button type="button" class="btn ghost xs sfm-recheck" hidden>${icon('refresh', 14)}<span>Check my changes</span></button></span>
        <textarea id="sfmScript" class="textarea cm-script sfm-script" rows="12" spellcheck="false"></textarea>
        <p class="sfm-hint subtle">You can edit them here. A heading is a line that starts with “## ”, an interview clip a line like “[[clip: who, talking about what]]”; the narrator reads neither.</p>
      </div>
    </div>
  </div>`);
  const foot = h(`<div style="display:contents">
    <button type="button" class="btn ghost left" data-a="cancel">Cancel</button>
    ${sending ? '<button type="button" class="btn" data-a="skip">Make it without headings</button>' : ''}
    <button type="button" class="btn primary" data-a="use" disabled>${sending ? 'Use this script and make the video' : 'Use this script'}</button></div>`);
  const m = ui.modal({ title: mk.heads ? 'Chapter headings' : 'Interview clips', subtitle: `${label} · check them before the video starts`, body, footer: foot, size: 'lg' });
  const state = $('.sfm-state', body), result = $('.sfm-result', body), ta = $('.sfm-script', body);
  const useBtn = foot.querySelector('[data-a=use]'), recheck = $('.sfm-recheck', body);
  let lastChecked = '';

  const draw = r => {
    state.hidden = true; result.hidden = false;
    const cards = r.cards || [], probs = r.problems || [], clips = r.clips || [];
    const noun = r.kind === 'cards' ? ['card', 'cards'] : ['chapter heading', 'chapter headings'];
    $('.sfm-count', body).textContent = cards.length
      ? `${cards.length} ${cards.length === 1 ? noun[0] : noun[1]} in the video`
      : (mk.heads ? `No ${noun[1]} would be made` : '');
    $('.sfm-cards', body).hidden = !cards.length;
    $('.sfm-clips-wrap', body).hidden = !mk.clips;
    $('.sfm-clips-count', body).textContent = clips.length
      ? `${clips.length} real interview ${clips.length === 1 ? 'clip' : 'clips'} — Frontier finds and cuts them`
      : 'No interview clips';
    $('.sfm-clips', body).innerHTML = clips.map(k => `<li>${icon('mic', 14)}<span>${esc(k.what)}${k.first ? ' <em>· opens the video</em>' : ''}</span></li>`).join('');
    $('.sfm-same', body).innerHTML = r.same_words
      ? `${icon('check', 14)} every spoken word unchanged` : `${icon('alert', 14)} spoken words changed`;
    $('.sfm-same', body).classList.toggle('bad', !r.same_words);
    $('.sfm-cards', body).innerHTML = cards.map(k => `<li><span class="sfm-kick mono">${esc(k.kicker)}</span>
      <span class="sfm-title">${esc(k.title)}${k.mood ? ` <em>· ${esc(k.mood)} music</em>` : ''}</span>
      <span class="sfm-said subtle">narrator: “${esc(k.said)}”</span></li>`).join('');
    const fixes = r.fixes || [];
    $('.sfm-fixes', body).innerHTML = fixes.length
      ? `<div class="callout info">${icon('check', 18)}<div class="callout-body"><b>Fixed for you</b>
          <ul>${fixes.slice(0, 6).map(p => `<li>${esc(p)}</li>`).join('')}</ul></div></div>` : '';
    $('.sfm-problems', body).innerHTML = probs.length
      ? `<div class="callout warn">${icon('alert', 18)}<div class="callout-body"><b>Check ${probs.length === 1 ? 'this' : 'these'} before you make the video</b>
          <ul>${probs.slice(0, 8).map(p => `<li>${esc(p)}</li>`).join('')}${probs.length > 8 ? `<li>…and ${probs.length - 8} more</li>` : ''}</ul></div></div>`
      : '';
    ta.value = r.script || '';
    lastChecked = ta.value;
    recheck.hidden = true;
    useBtn.disabled = !(cards.length || clips.length) || !r.same_words;
  };
  const run = async script => {
    state.hidden = false; result.hidden = true; useBtn.disabled = true;
    state.innerHTML = `<span class="spinner"></span><span>${D.draft.script === script
      ? 'Adding the chapter headings… <span class="subtle">a numbered list takes a second; any other script is read by Claude, up to a minute</span>'
      : 'Checking your changes…'}</span>`;
    try {
      draw(await api('/api/script/format', { body: { style: D.draft.style, script, title: D.titleLines()[0] || '' } }));
    } catch (e) {
      state.innerHTML = `<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><span>${esc(e.message || String(e))}</span></div></div>`;
    }
  };
  // an edited script is checked again before it can be used — the cards above must be the cards it makes
  ta.addEventListener('input', () => {
    const changed = ta.value !== lastChecked;
    recheck.hidden = !changed;
    if (changed) useBtn.disabled = true;
  });
  recheck.addEventListener('click', () => run(ta.value));
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => m.close());
  const skip = foot.querySelector('[data-a=skip]');
  if (skip) skip.addEventListener('click', () => { m.close(); if (onSkip) onSkip(); });
  useBtn.addEventListener('click', () => {
    D.set({ script: ta.value });
    m.close();
    ui.toast(mk.heads ? 'Chapter headings added to the script' : 'Interview clips added to the script', { kind: 'ok', timeout: 3000 });
    if (onUse) onUse();
  });
  run(D.draft.script || '');
  return m;
}
