// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/refs.js (references in Extra instructions, 10-16)
// attachRefs(textarea, {onChange}) → {destroy(), refresh()}: an Extra-instructions field that borrows from Frontier
// styles, YouTube videos and photos — and stays plain text (what it shows is exactly what the engine reads):
//   "@" list  typing @ at a word start opens a list under the field: "Add a photo…", then the styles (the replicated
//             edit styles first). ↑/↓ move, Enter/Tab pick, Esc closes. A pick replaces the typed "@query" with
//             "@tag " and fires 'input', so the field's own listeners (D.set, the counter) see it.
//   photos    a picture pasted or dropped on the field is uploaded (POST /api/refs/photo); "@photo-<id> " goes in at
//             the caret.
//   chips     one per reference in the text (POST /api/refs/parse, 350 ms after typing stops); × takes its token out.
//   notes     the minutes linked videos and photos add (Frontier watches each one first), else how to add references.
// GET /api/refs/styles is asked once per page load (loadRefStyles; draft.estimate reads refRates()). A server without
// these routes (404) leaves the field as it was: no list, no chips, no errors.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { h, esc, icon, ui, api, bus, uid, clamp, debounce, fmt, copyText } from '../core.js';
import { countRefs, refsSeconds, REF_RATES } from '../refcount.js';
import { splitLabel } from './util.js';

const PHOTO_TYPES = /^image\/(png|jpe?g|webp|gif)$/i;
const ACCEPT = 'image/png,image/jpeg,image/webp,image/gif';
const PHOTO_MAX = 10 * 1024 * 1024;
const TAG_CH = /[A-Za-z0-9-]/;             // what a style tag is made of while it is typed
const NOT_BEFORE = /[A-Za-z0-9._]/;        // an "@" right after one of these is an e-mail address, not a tag
const MAYBE = /@|https?:\/\//i;            // a text without either holds no reference: no request
const timeLine = n => `Frontier watches each linked video and photo before it starts — about +${n} min.`;

// ── the styles a tag can name: GET /api/refs/styles, once per page load ────────────────────────
let _cat = null, _catP = null;
let _gone = false, _parseGone = false;     // this server has no /api/refs/* yet (404): the fields stay plain
const _thumbs = new Map();                 // "@photo-<id>" → its picture, for the chip until the server lists it
const secs = (v, d) => { const n = +v; return Number.isFinite(n) && n >= 0 ? n : d; };

/** → {styles:[{tag, name, label, sub, family, edit, poster, sample}], video_s, photo_s, max_refs}, or null on a server
 *  without it. Never throws; a 404 is remembered until the page reloads. */
export function loadRefStyles() {
  if (_cat) return Promise.resolve(_cat);
  if (_gone) return Promise.resolve(null);
  if (_catP) return _catP;
  _catP = api('/api/refs/styles')
    .then(d => {
      _cat = {
        styles: (Array.isArray(d.styles) ? d.styles : []).filter(s => s && s.tag),
        video_s: secs(d.video_s, REF_RATES.video_s), photo_s: secs(d.photo_s, REF_RATES.photo_s),
        max_refs: Math.max(0, Math.round(+d.max_refs || 0)),
      };
      bus.emit('draft', { keys: ['refs'] });            // the estimates take the server's own rates
      return _cat;
    })
    .catch(e => { if (e && (e.status === 404 || e.status === 405)) _gone = true; return null; })
    .finally(() => { _catP = null; });
  return _catP;
}
/** the server's rates {video_s, photo_s, max_refs}, or null until /api/refs/styles has answered (draft.estimate) */
export function refRates() {
  return _cat ? { video_s: _cat.video_s, photo_s: _cat.photo_s, max_refs: _cat.max_refs } : null;
}

/** how well a style answers what follows the "@": 0 its tag starts so, 1 its name does, 2 it is in there, -1 no */
function scoreOf(s, q) {
  if (!q) return 0;
  const tag = String(s.tag).toLowerCase(), name = String(s.name || '').toLowerCase();
  const label = splitLabel(s.label || '')[0].toLowerCase(), fam = String(s.family || '').toLowerCase();
  if (tag.startsWith(q)) return 0;
  if ([label, name, name.replace(/^edit-/, ''), fam].some(t => t && t.startsWith(q))) return 1;
  if ([tag, label, name, fam].some(t => t && t.includes(q))) return 2;
  return -1;
}
const sameRef = (a, b) => a.kind === b.kind && String(a.token).toLowerCase() === String(b.token).toLowerCase();
/** a link as a tooltip shows it: "youtu.be/dQw4w9WgXcQ?t=42", at most 48 characters */
const shortLink = t => { const s = String(t).replace(/^https?:\/\/(www\.)?/i, ''); return s.length > 48 ? `${s.slice(0, 47)}…` : s; };

/**
 * Wire one Extra-instructions field. The chips, the notes and the hint go right under it; the "@" list is a popover
 * anchored to it. onChange({refs, seconds, videos, photos, styles}) follows what the text references (refs: the server's
 * chips, null without its answer). Call refresh() after setting .value by hand, destroy() when the field goes.
 */
export function attachRefs(ta, { onChange } = {}) {
  if (!ta || ta.dataset.refs) return { destroy() {}, refresh() {} };
  ta.dataset.refs = '1';
  const hintId = uid('refs-hint');
  let lbId = '';                           // a new id for every list: the last one fades out beside it for a moment
  const meta = h(`<div class="refs-meta" hidden>
    <div class="refs-strip" role="list" aria-label="References in these instructions" hidden></div>
    <p class="refs-time" aria-live="polite" hidden></p>
    <p class="refs-note" hidden></p>
    <p class="refs-hint" id="${hintId}">Type <b>@</b> to borrow from a style (@roster, @pages, @meta…), paste a YouTube link or <button type="button" class="refs-add">add a photo</button> — and say what to take from it.</p>
    <input type="file" class="sr-only" accept="${ACCEPT}" tabindex="-1" aria-hidden="true">
  </div>`);
  const strip = meta.querySelector('.refs-strip'), timeEl = meta.querySelector('.refs-time');
  const noteEl = meta.querySelector('.refs-note'), hintEl = meta.querySelector('.refs-hint');
  const fileIn = meta.querySelector('input[type=file]');
  // a field inside a <label> would take the chips' words into its name: they go after the label then
  (ta.parentElement && ta.parentElement.tagName === 'LABEL' ? ta.parentElement : ta).after(meta);
  const described = ta.getAttribute('aria-describedby');
  ta.setAttribute('aria-describedby', [described, hintId].filter(Boolean).join(' '));
  ta.setAttribute('aria-autocomplete', 'list');
  ta.setAttribute('aria-haspopup', 'listbox');
  ta.setAttribute('aria-expanded', 'false');

  let destroyed = false, inserting = false, touched = document.activeElement === ta, uploads = 0;
  let result = null;                       // the last /api/refs/parse answer {text, refs, extraS, note}
  let ctrl = null, seq = 0, shown = [], stripKey = '', sumKey = '', pendingAt = null;
  let pop = null, list = null, items = [], active = 0, ctx = null, dismissedAt = -1, waiting = false;
  const offs = [];
  const on = (el, type, fn, opts) => { el.addEventListener(type, fn, opts); offs.push(() => el.removeEventListener(type, fn, opts)); };

  // ── editing the text ──────────────────────────────────────────────────────────────────────
  /** puts text over [start, end) as if it were typed — one undo step where the browser allows it — and ends in an
   *  'input' event, so the field's own listeners see the change. space: a space after it. → the caret, or -1 */
  function putText(start, end, text, { space = false, focus = true, caret = null } = {}) {
    const v = ta.value;
    start = clamp(start, 0, v.length);
    end = clamp(end, start, v.length);
    let s = String(text || ''), skip = 0;
    if (s[0] === '@' && start > 0 && !/[\s([{"'“‘]/.test(v[start - 1])) s = ' ' + s;    // "@" after a word is no tag
    if (space && s) {
      const next = v.charAt(end);
      if (!next) s += ' ';
      else if (/\s/.test(next)) skip = 1;
      else if (!/[,.;:!?)\]}"'”’]/.test(next)) s += ' ';
    }
    const want = v.slice(0, start) + s + v.slice(end);
    if (want === v) return start;
    if (ta.maxLength > 0 && want.length > ta.maxLength) {
      ui.toast('The instructions are full', { kind: 'warn', description: `They hold up to ${fmt.num(ta.maxLength)} characters — shorten them first.` });
      return -1;
    }
    const at = caret == null ? start + s.length + skip : caret;
    inserting = true;
    try {
      let done = false;
      if (focus && document.activeElement !== ta) ta.focus({ preventScroll: true });
      if (document.activeElement === ta) {                        // execCommand edits the focused field only
        ta.setSelectionRange(start, end);
        try { done = s ? document.execCommand('insertText', false, s) : document.execCommand('delete'); } catch { done = false; }
        if (done && ta.value === v) done = false;                  // it said yes and changed nothing
      }
      if (!done) {
        ta.setRangeText(s, start, end, 'end');
        ta.dispatchEvent(new Event('input', { bubbles: true }));
      }
      if (document.activeElement === ta) ta.setSelectionRange(at, at);
    } finally { inserting = false; }
    return at;
  }

  /** where a reference's token sits in the text: [[start, end], …] */
  function tokenSpans(v, r) {
    const tok = String(r.token || ''), link = r.kind === 'youtube' || r.kind === 'image';
    if (!tok) return [];
    const hay = link ? v : v.toLowerCase(), needle = link ? tok : tok.toLowerCase(), out = [];
    for (let i = hay.indexOf(needle); i >= 0; i = hay.indexOf(needle, i + needle.length)) {
      const e = i + needle.length, before = v.charAt(i - 1), after = v.charAt(e);
      const whole = link ? !after || /[\s)\]}>"',.;:!?]/.test(after)
        : (!before || !NOT_BEFORE.test(before)) && (!after || !/[A-Za-z0-9_-]/.test(after));
      if (whole) out.push([i, e]);
    }
    return out;
  }
  /** × on a chip: its token leaves the text (with one space beside it) as one undoable edit */
  function removeRef(r) {
    const v = ta.value, spans = tokenSpans(v, r);
    if (!spans.length) { refresh(); return; }
    const widen = (s, e, str) => (str.charAt(e) === ' ' ? [s, e + 1] : s > 0 && str.charAt(s - 1) === ' ' ? [s - 1, e] : [s, e]);
    if (spans.length === 1) {
      const [s, e] = widen(spans[0][0], spans[0][1], v);
      putText(s, e, '');
    } else {
      let out = v, caret = 0;
      for (const [s0, e0] of spans.slice().reverse()) {          // from the end: the earlier spans keep their place
        const [s, e] = widen(s0, e0, out);
        out = out.slice(0, s) + out.slice(e);
        caret = s;
      }
      putText(0, v.length, out, { caret });
    }
    if (result) result = { ...result, refs: result.refs.filter(x => !sameRef(x, r)) };   // the chip goes now
    draw();
  }
  /** a click on a chip shows its token in the text */
  function selectRef(r) {
    const sp = tokenSpans(ta.value, r)[0];
    if (!sp) return;
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(sp[0], sp[1]);
  }

  // ── photos ────────────────────────────────────────────────────────────────────────────────
  function choosePhoto(at) {
    pendingAt = at;
    fileIn.value = '';
    try { fileIn.click(); } catch { pendingAt = null; }
  }
  async function uploadPhoto(f) {
    if (!f) return '';
    if (f.type && !PHOTO_TYPES.test(f.type)) { ui.toast('Add a JPEG, PNG, WebP or GIF picture', { kind: 'warn', description: f.name || '' }); return ''; }
    if (f.size > PHOTO_MAX) { ui.toast('That picture is over 10 MB', { kind: 'warn', description: f.name || '' }); return ''; }
    uploads++;
    draw();
    const fd = new FormData();
    fd.append('file', f, f.name || 'photo.png');
    try {
      const d = await api('/api/refs/photo', { body: fd });
      const p = (d && d.photo) || {};
      const tok = String(p.token || (p.id ? `@photo-${p.id}` : ''));
      if (!tok) throw new Error('Frontier did not say which photo it kept.');
      if (p.url) _thumbs.set(tok, p.url);
      return tok;
    } catch (e) {
      ui.toast('The photo didn’t upload', { kind: 'err', description: e.message || String(e) });
      return '';
    } finally {
      uploads--;
      if (!destroyed) draw();
    }
  }
  /** the token goes where `at` says ({start, end, value}) while the text is still that value, else at the caret, else
   *  at the end; the field is only focused when nothing else took the focus meanwhile. → the caret after it, or -1 */
  function placeToken(tok, at) {
    if (destroyed || !ta.isConnected) {
      ui.toast('The photo is uploaded', { kind: 'info', description: `The field closed first — paste ${tok} into the instructions to use it.`,
        action: { label: 'Copy', fn: () => copyText(tok) } });
      return -1;
    }
    const v = ta.value, here = document.activeElement;
    let start = v.length, end = v.length;
    if (at && at.value === v) { start = at.start; end = at.end; }
    else if (here === ta) { start = ta.selectionStart; end = ta.selectionEnd; }
    const free = !here || here === document.body || here === ta || meta.contains(here);
    return putText(start, end, tok, { space: true, focus: free });
  }
  async function addPhotos(files, at) {
    for (const f of files.slice(0, 6)) {
      const tok = await uploadPhoto(f);
      if (!tok) continue;
      const after = placeToken(tok, at);
      at = after >= 0 ? { start: after, end: after, value: ta.value } : null;
    }
  }

  // ── the "@" list ──────────────────────────────────────────────────────────────────────────
  /** the "@query" the caret is in: {at, end, q} (at = the "@", end = the end of the tag typed so far), or null */
  function atQuery() {
    if (document.activeElement !== ta || ta.readOnly || ta.disabled) return null;
    const v = ta.value, pos = ta.selectionStart;
    if (pos == null || pos !== ta.selectionEnd) return null;
    let i = pos;
    while (i > 0 && pos - i < 40 && TAG_CH.test(v[i - 1])) i--;
    if (i === 0 || v[i - 1] !== '@') return null;
    const at = i - 1;
    if (at > 0 && NOT_BEFORE.test(v[at - 1])) return null;                       // an e-mail address
    let w = at;
    while (w > 0 && !/\s/.test(v[w - 1])) w--;
    if (/:\/\/|^www\./i.test(v.slice(w, at))) return null;                       // in a link (youtube.com/@channel)
    let end = pos;
    while (end < v.length && TAG_CH.test(v[end])) end++;
    return { at, end, q: v.slice(i, pos).toLowerCase() };
  }
  /** "Add a photo…" (while what is typed could still be "photo"), then the styles: edit styles first, best match first */
  function rowsFor(q) {
    const rows = [], hits = [];
    if (!q || 'photo'.startsWith(q)) rows.push({ photo: true });
    (_cat ? _cat.styles : []).forEach((s, i) => { const sc = scoreOf(s, q); if (sc >= 0) hits.push({ s, sc, i }); });
    hits.sort((a, b) => (b.s.edit ? 1 : 0) - (a.s.edit ? 1 : 0) || a.sc - b.sc || a.i - b.i);
    for (const x of hits.slice(0, 80)) rows.push({ style: x.s });
    return rows;
  }
  function optHtml(r, i) {
    const id = `${lbId}-${i}`;
    if (r.photo) {
      return `<div class="refs-opt refs-opt-photo" role="option" id="${id}" data-i="${i}" aria-selected="false">
        <span class="ro-thumb ph">${icon('upload', 15)}</span>
        <span class="ro-text"><b>Add a photo…</b><small>From this computer — then say what to take from it</small></span></div>`;
    }
    const s = r.style, [nm, rest] = splitLabel(s.label || s.name || s.tag), sub = s.sub || rest || '';
    return `<div class="refs-opt" role="option" id="${id}" data-i="${i}" aria-selected="false">
      ${s.poster ? `<img class="ro-thumb" src="${esc(s.poster)}" alt="" loading="lazy" decoding="async">` : `<span class="ro-thumb ph">${icon('styles', 15)}</span>`}
      <span class="ro-text"><b>${esc(nm)}</b>${sub ? `<small>${esc(sub)}</small>` : ''}</span>
      <span class="ro-tag mono">@${esc(s.tag)}</span></div>`;
  }
  function drawList() {
    if (!list) return;
    const edit = items.some(r => r.style && r.style.edit), other = items.some(r => r.style && !r.style.edit);
    const heads = !(ctx && ctx.q) && edit && other;
    let html = '', group = '';
    items.forEach((r, i) => {
      const g = r.photo ? 'photo' : r.style.edit ? 'edit' : 'other';
      if (heads && g !== 'photo' && g !== group) html += `<div class="refs-group" aria-hidden="true">${g === 'edit' ? 'Edit styles' : 'Other styles'}</div>`;
      group = g;
      html += optHtml(r, i);
    });
    list.innerHTML = html;
    setActive(active, false);
    if (pop && pop.reposition) pop.reposition();
  }
  /** i = -1: nothing highlighted (a lone "@" — Enter still makes a new line) */
  function setActive(i, scroll) {
    if (!list) return;
    active = items.length && i >= 0 ? i % items.length : -1;
    if (active < 0) ta.removeAttribute('aria-activedescendant');
    for (const o of list.querySelectorAll('.refs-opt')) {
      const now = +o.dataset.i === active;
      o.classList.toggle('on', now);
      o.setAttribute('aria-selected', String(now));
      if (!now) continue;
      ta.setAttribute('aria-activedescendant', o.id);
      if (scroll && o.scrollIntoView) o.scrollIntoView({ block: 'nearest' });
    }
  }
  function openList() {
    lbId = uid('refs-lb');
    list = h(`<div class="refs-list" role="listbox" id="${lbId}" aria-label="Styles and photos"></div>`);
    drawList();
    list.addEventListener('mousedown', e => e.preventDefault());               // the caret stays in the field
    list.addEventListener('click', e => { const o = e.target.closest('.refs-opt'); if (o) pick(+o.dataset.i); });
    list.addEventListener('pointermove', e => { const o = e.target.closest('.refs-opt'); if (o && +o.dataset.i !== active) setActive(+o.dataset.i, false); });
    list.addEventListener('error', e => {
      if (e.target && e.target.tagName === 'IMG') e.target.replaceWith(h(`<span class="ro-thumb ph">${icon('styles', 15)}</span>`));
    }, true);
    const w = Math.round(clamp(ta.getBoundingClientRect().width, 280, 440));
    const p = ui.popover(ta, list, { align: 'start', side: 'bottom', width: w, focus: 'none', className: 'refs-pop', onClose: listClosed });
    if (p.toggledOff) { list = null; items = []; ctx = null; ta.removeAttribute('aria-activedescendant'); return; }
    pop = p;
    ta.setAttribute('aria-controls', lbId);
    ta.setAttribute('aria-expanded', 'true');
    setActive(active, false);
  }
  function listClosed(reason) {
    if (reason === 'esc' && ctx) dismissedAt = ctx.at;      // Esc: this "@" stays closed while you type on
    pop = null; list = null; items = []; ctx = null;
    if (destroyed) return;
    ta.setAttribute('aria-expanded', 'false');
    ta.removeAttribute('aria-controls');
    ta.removeAttribute('aria-activedescendant');
  }
  const closeList = () => { if (pop) pop.close(); };
  /** after typing (typed: it may open) or a caret move (it only follows or closes) */
  function syncList(typed) {
    const c = atQuery();
    if (!c) { dismissedAt = -1; closeList(); return; }
    if (c.at !== dismissedAt) dismissedAt = -1;
    if (dismissedAt >= 0 || (!pop && !typed)) return;
    if (!_cat) {                                           // the styles are on their way: the list opens when they are here
      if (typed && !_gone && !waiting) {
        waiting = true;
        loadRefStyles().then(() => { waiting = false; if (!destroyed && _cat) syncList(true); });
      }
      return;
    }
    if (pop && ctx && ctx.at === c.at && ctx.q === c.q) { ctx = c; return; }
    ctx = c;
    items = rowsFor(c.q);
    if (!items.length) { closeList(); return; }
    active = c.q ? 0 : -1;
    if (pop) drawList(); else openList();
  }
  function pick(i) {
    const r = items[i], c = ctx && atQuery();
    closeList();
    if (!r || !c) return;
    if (r.photo) { choosePhoto({ start: c.at, end: c.end, value: ta.value }); return; }   // "@query" stays until it is in
    putText(c.at, c.end, `@${r.style.tag}`, { space: true });
  }

  // ── the chips, the notes, the hint ────────────────────────────────────────────────────────
  function chipHtml(r, i) {
    const k = r.kind, unknown = r.known === false;
    const label = k === 'style' ? splitLabel(r.label || r.token)[0]
      : r.label || (k === 'youtube' ? 'YouTube video' : k === 'photo' ? 'Photo' : 'Picture link');
    const thumb = r.thumb || _thumbs.get(r.token) || '';
    const tile = thumb ? `<img class="refs-thumb${k === 'photo' || k === 'image' ? ' pic' : ''}" src="${esc(thumb)}" alt="" loading="lazy" decoding="async">`
      : `<span class="refs-thumb ph">${icon(k === 'youtube' ? 'video' : k === 'style' ? 'styles' : 'image', 13)}</span>`;
    const name = k === 'style' || k === 'photo' ? r.token : shortLink(r.token);
    const tip = unknown ? `${name} — ${k === 'style' ? 'no Frontier style has this name' : 'Frontier has no photo with this name'}`
      : `${name}\n${r.ask ? `What to take: ${r.ask}` : 'Say what to take from it.'}`;
    const what = k === 'style' || k === 'photo' ? r.token : `${label} ${name}`;
    return `<span class="chip refs-chip${unknown ? ' unknown' : ''}" role="listitem" data-i="${i}" data-k="${esc(k)}" data-tip="${esc(tip)}">
      ${tile}<span class="refs-l">${esc(label)}</span>${unknown ? `<small class="refs-why">${k === 'style' ? 'not a style' : 'not found'}</small>` : ''}
      <button type="button" class="x" data-a="rm" aria-label="Remove ${esc(what)}">${icon('x', 12)}</button></span>`;
  }
  function draw() {
    if (destroyed) return;
    meta.hidden = _gone || (!_cat && !!_catP);             // nothing to show until this server is known to have it
    const text = ta.value, fresh = !!result && result.text === text;
    // the chips: the server's last answer (the previous one while a newer is on its way)
    const refs = [];
    for (const r of (result ? result.refs : [])) if (!refs.some(x => sameRef(x, r))) refs.push(r);
    const key = JSON.stringify([refs.map(r => [r.kind, r.token, r.label, r.thumb, r.known, r.ask, _thumbs.get(r.token)]), uploads]);
    if (key !== stripKey) {
      stripKey = key;
      shown = refs;
      strip.innerHTML = refs.map(chipHtml).join('')
        + (uploads ? `<span class="chip refs-chip busy" role="listitem"><span class="spinner" aria-hidden="true"></span><span class="refs-l">Uploading ${uploads > 1 ? `${uploads} photos` : 'the photo'}…</span></span>` : '');
      strip.hidden = !refs.length && !uploads;
      strip.setAttribute('aria-busy', String(uploads > 0));
    }
    // the time note: the server's seconds for this very text, else the same count made here
    const s = fresh ? result.extraS : refsSeconds(text, refRates() || REF_RATES);
    const n = s > 0 ? Math.max(1, Math.round(s / 60)) : 0;
    timeEl.hidden = !n;
    if (n && timeEl.dataset.n !== String(n)) { timeEl.dataset.n = String(n); timeEl.innerHTML = `${icon('timer', 14)}<span>${esc(timeLine(n))}</span>`; }
    const note = fresh ? String(result.note || '').trim() : '';
    noteEl.hidden = !note || note === timeLine(n);
    if (!noteEl.hidden && noteEl.textContent !== note) noteEl.textContent = note;
    const c = countRefs(text);
    hintEl.hidden = uploads > 0 || (fresh ? result.refs.length : c.videos + c.photos + c.styles) > 0;
    if (onChange) {
      const sum = { refs: fresh ? refs : null, seconds: s, ...c };
      const k = JSON.stringify(sum);
      if (k !== sumKey) { sumKey = k; try { onChange(sum); } catch (e) { console.error(e); } }
    }
  }

  // ── POST /api/refs/parse ──────────────────────────────────────────────────────────────────
  async function parseNow() {
    if (destroyed) return;
    const text = ta.value;
    if (result && result.text === text) {                  // back to the text already answered: drop any older question
      if (ctrl) ctrl.abort();
      seq++;
      draw();
      return;
    }
    if (_gone || _parseGone || !MAYBE.test(text)) {
      result = _gone || _parseGone ? null : { text, refs: [], extraS: 0, note: '' };
      draw();
      return;
    }
    if (ctrl) ctrl.abort();
    const mine = ctrl = new AbortController(), n = ++seq;
    let next = null;
    try {
      const d = await api('/api/refs/parse', { body: { text }, signal: mine.signal });
      next = { text, refs: (Array.isArray(d.refs) ? d.refs : []).filter(r => r && r.kind && r.token),
        extraS: Math.max(0, +d.extra_s || 0), note: String(d.note || '') };
    } catch (e) {
      if (e && e.name === 'AbortError') return;
      if (e && (e.status === 404 || e.status === 405)) _parseGone = true;          // chips need a newer Frontier
    } finally { if (ctrl === mine) ctrl = null; }
    if (destroyed || n !== seq) return;
    result = next;
    draw();
  }
  const parseSoon = debounce(parseNow, 350);
  function refresh() {
    if (destroyed) return;
    parseSoon.cancel();
    if (pop) syncList(false);
    draw();
    parseNow();
  }

  // ── wiring ────────────────────────────────────────────────────────────────────────────────
  on(ta, 'input', () => {
    if (!inserting) syncList(true);
    if (MAYBE.test(ta.value)) parseSoon();
    else {                                                 // nothing left to look up: the chips go at once
      parseSoon.cancel();
      if (ctrl) ctrl.abort();
      seq++;
      result = { text: ta.value, refs: [], extraS: 0, note: '' };
    }
    draw();
  });
  on(ta, 'keydown', e => {
    if (!pop || e.defaultPrevented || e.isComposing || e.keyCode === 229) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = items.length, down = e.key === 'ArrowDown';
      setActive(active < 0 ? (down ? 0 : n - 1) : (active + (down ? 1 : n - 1)) % n, true);
    } else if ((e.key === 'Enter' || e.key === 'Tab') && !e.shiftKey) {
      if (active < 0) { closeList(); return; }           // nothing chosen: the key does what it always does
      e.preventDefault();
      pick(active);
    } else if (e.key === 'Tab') closeList();
  });
  const caretMoved = () => { if (pop) syncList(false); };
  on(ta, 'click', caretMoved);
  on(ta, 'keyup', e => { if (/^(Arrow(Left|Right)|Home|End|PageUp|PageDown)$/.test(e.key)) caretMoved(); });
  on(ta, 'focus', () => { touched = true; });
  on(ta, 'blur', () => setTimeout(() => { if (!destroyed && pop && document.activeElement !== ta) closeList(); }, 150));
  // a picture pasted (not text that comes with a picture of itself, as from a spreadsheet) or dropped is uploaded
  on(ta, 'paste', e => {
    const dt = e.clipboardData;
    if (!dt || _gone) return;
    let files = [...(dt.files || [])];
    if (!files.length && dt.items) files = [...dt.items].filter(it => it.kind === 'file').map(it => it.getAsFile()).filter(Boolean);
    files = files.filter(f => /^image\//i.test(f.type || ''));
    if (!files.length || (dt.getData('text/plain') || '').trim()) return;
    e.preventDefault();
    addPhotos(files, { start: ta.selectionStart, end: ta.selectionEnd, value: ta.value });
  });
  const hasFiles = e => [...((e.dataTransfer && e.dataTransfer.types) || [])].includes('Files');
  on(ta, 'dragover', e => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; ta.classList.add('refs-drag'); });
  on(ta, 'dragleave', () => ta.classList.remove('refs-drag'));
  on(ta, 'drop', e => {
    ta.classList.remove('refs-drag');
    if (!hasFiles(e)) return;                              // dragged text drops as text
    e.preventDefault();                                    // a file never opens in place of the Studio
    const pics = [...(e.dataTransfer.files || [])].filter(f => /^image\//i.test(f.type || ''));
    if (!pics.length) { ui.toast('Drop a picture here', { kind: 'info', description: 'A JPEG, PNG, WebP or GIF — then say what to take from it.' }); return; }
    if (_gone) { ui.toast('This Frontier can’t take photos here yet', { kind: 'info', description: 'Restart Frontier once it is updated.' }); return; }
    addPhotos(pics, document.activeElement === ta ? { start: ta.selectionStart, end: ta.selectionEnd, value: ta.value } : null);
  });
  on(fileIn, 'change', () => {
    const f = fileIn.files && fileIn.files[0], at = pendingAt;
    pendingAt = null;
    fileIn.value = '';
    if (f) addPhotos([f], at);
  });
  on(meta.querySelector('.refs-add'), 'click', () => {
    const v = ta.value;
    choosePhoto(touched ? { start: ta.selectionStart, end: ta.selectionEnd, value: v } : { start: v.length, end: v.length, value: v });
  });
  on(strip, 'click', e => {
    const chip = e.target.closest('.refs-chip[data-i]'), r = chip && shown[+chip.dataset.i];
    if (!r) return;
    if (e.target.closest('[data-a=rm]')) removeRef(r); else selectRef(r);
  });
  on(strip, 'error', e => {
    if (e.target && e.target.tagName === 'IMG') e.target.replaceWith(h(`<span class="refs-thumb ph">${icon('image', 13)}</span>`));
  }, true);

  const known = loadRefStyles();                          // first: the strip stays hidden until the server is known
  draw();
  known.then(() => { if (!destroyed) { draw(); parseNow(); } });

  return {
    destroy() {
      if (destroyed) return;
      destroyed = true;
      parseSoon.cancel();
      seq++;
      if (ctrl) { try { ctrl.abort(); } catch { /* ignore */ } ctrl = null; }
      if (pop) pop.close();
      offs.forEach(off => off());
      meta.remove();
      ta.classList.remove('refs-drag');
      for (const a of ['aria-autocomplete', 'aria-haspopup', 'aria-expanded', 'aria-controls', 'aria-activedescendant']) ta.removeAttribute(a);
      if (described) ta.setAttribute('aria-describedby', described); else ta.removeAttribute('aria-describedby');
      delete ta.dataset.refs;
    },
    refresh,
  };
}
