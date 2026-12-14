// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/thumbref.js (P1)
// "Match a thumbnail": paste a YouTube link (or a picture link) or upload a picture → POST /api/studio/thumbref
// → {ref:{id, image, source, video_id, title}}. Using it sets draft.thumbRef (sent as thumb_ref) and switches the
// Thumbnails output on. Earlier references come from GET /api/studio/thumbrefs.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, icon, ui, api } from '../core.js';
import * as D from '../draft.js';

const ACCEPT = 'image/png,image/jpeg,image/webp';

export function openThumbRef({ file = null } = {}) {
  let ref = D.draft.thumbRef || null, busy = false, mode = 'link';
  const body = h(`<div class="cmodal tref">
    <div class="seg tref-seg" role="tablist" aria-label="Where the thumbnail comes from">
      <button type="button" role="tab" aria-selected="true" data-m="link">${icon('link', 15)}<span>YouTube link</span></button>
      <button type="button" role="tab" aria-selected="false" data-m="upload">${icon('upload', 15)}<span>Upload a picture</span></button>
    </div>
    <form class="tref-link" data-p="link" novalidate>
      <label class="sr-only" for="trefUrl">A YouTube link or a picture link</label>
      <input id="trefUrl" class="input" type="url" inputmode="url" autocomplete="off" spellcheck="false" placeholder="https://www.youtube.com/watch?v=…  — or a picture link">
      <button type="submit" class="btn" data-a="get">${icon('download', 16)}<span>Get it</span></button>
    </form>
    <label class="tref-drop" data-p="upload" hidden>
      <input type="file" accept="${ACCEPT}" class="sr-only">
      <span class="icon-tile">${icon('image', 18)}</span>
      <span class="td-text"><b>Drop a thumbnail here</b> or <u>choose a file</u><small>JPEG, PNG or WebP · up to 10 MB</small></span>
    </label>
    <div class="tref-status" aria-live="polite"></div>
    <div class="tref-preview" hidden></div>
    <div class="tref-recent" hidden><div class="overline">Used before</div><div class="tref-recent-row scroll-x"></div></div>
    <p class="tref-note">${icon('info', 15)}<span>Frontier models the <b>layout, composition, text placement, colour energy and emotion</b> on this thumbnail — never its people, logos, brands or words. Thumbnails are made on this computer; the render farm makes its own without it.</span></p>
  </div>`);
  const foot = h(`<div style="display:contents">
    ${D.draft.thumbRef ? `<button type="button" class="btn ghost left" data-a="remove">${icon('x', 16)}<span>Remove reference</span></button>` : ''}
    <button type="button" class="btn" data-a="cancel">Cancel</button>
    <button type="button" class="btn primary" data-a="use" disabled>Use this reference</button></div>`);
  const m = ui.modal({ title: 'Match a thumbnail', subtitle: 'Model your thumbnails on a competitor video.', body, footer: foot, size: 'lg', className: 'tref-modal',
    initialFocus: () => $('#trefUrl', body) });

  const status = $('.tref-status', body), prev = $('.tref-preview', body), useBtn = $('[data-a=use]', foot);
  const linkForm = $('.tref-link', body), drop = $('.tref-drop', body), inp = $('#trefUrl', body), fileIn = $('input[type=file]', body);

  const setMode = mm => {
    mode = mm;
    for (const b of $$('.tref-seg button', body)) b.setAttribute('aria-selected', String(b.dataset.m === mm));
    linkForm.hidden = mm !== 'link';
    drop.hidden = mm !== 'upload';
    (mm === 'link' ? inp : drop).focus({ preventScroll: true });
  };
  for (const b of $$('.tref-seg button', body)) b.addEventListener('click', () => setMode(b.dataset.m));
  drop.tabIndex = 0;
  drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileIn.click(); } });

  const say = (kind, text) => {
    status.innerHTML = text ? `<div class="callout ${kind}">${icon(kind === 'err' ? 'alert-circle' : 'info', 18)}<div class="callout-body"><span>${esc(text)}</span></div></div>` : '';
  };
  const showRef = r => {
    ref = r;
    useBtn.disabled = !ref;
    if (!ref) { prev.hidden = true; prev.innerHTML = ''; return; }
    const src = ref.source === 'youtube' ? 'YouTube' : ref.source === 'url' ? 'Picture link' : 'Your upload';
    prev.hidden = false;
    prev.innerHTML = `<div class="media16x9 no-shade tref-img"><img src="${esc(ref.image)}" alt="The reference thumbnail"></div>
      <div class="tref-meta"><span class="badge">${icon(ref.source === 'youtube' ? 'video' : 'image', 12)}${esc(src)}</span>
        ${ref.title ? `<b class="clamp-2">${esc(ref.title)}</b>` : '<b>Reference ready</b>'}
        <span class="subtle">Your thumbnails copy how this one is built — not what is in it.</span></div>`;
  };
  const setBusy = (on, text) => {
    busy = on;
    linkForm.querySelector('[data-a=get]').classList.toggle('loading', on);
    drop.classList.toggle('busy', on);
    if (on) say('info', text);
  };
  async function fetchRef(payload, label) {
    if (busy) return;
    setBusy(true, label);
    try {
      const d = await api('/api/studio/thumbref', { body: payload });
      say('', '');
      showRef(d.ref || null);
      loadRecent();
      useBtn.focus({ preventScroll: true });
    } catch (e) {
      say('err', e.message || 'That did not work — try another link or picture.');
    } finally { setBusy(false); }
  }
  linkForm.addEventListener('submit', e => {
    e.preventDefault();
    const url = inp.value.trim();
    if (!url) { say('err', 'Paste a YouTube link or a picture link — or upload a picture.'); inp.focus(); return; }
    fetchRef({ url }, 'Getting the thumbnail…');
  });
  const upload = f => {
    if (!f) return;
    if (f.size > 10 * 1024 * 1024) { say('err', 'That picture is over 10 MB.'); return; }
    if (f.type && !/^image\/(png|jpe?g|webp)$/i.test(f.type)) { say('err', 'Upload a JPEG, PNG or WebP picture.'); return; }
    const fd = new FormData();
    fd.append('file', f);
    fetchRef(fd, `Reading ${f.name}…`);
  };
  fileIn.addEventListener('change', () => { upload(fileIn.files[0]); fileIn.value = ''; });
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('drag'); }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('drag'); }));
  drop.addEventListener('drop', e => upload((e.dataTransfer.files || [])[0]));

  async function loadRecent() {
    const box = $('.tref-recent', body), row = $('.tref-recent-row', body);
    let refs = [];
    try { refs = (await api('/api/studio/thumbrefs')).refs || []; } catch { refs = []; }
    refs = refs.filter(r => !ref || r.id !== ref.id).slice(0, 12);
    box.hidden = !refs.length;
    row.innerHTML = refs.map(r => `<button type="button" class="tref-tile" data-id="${esc(r.id)}" title="${esc(r.title || 'A reference you used before')}">
        <img src="${esc(r.image)}" alt="" loading="lazy" decoding="async"></button>`).join('');
    for (const b of $$('.tref-tile', row)) {
      b.addEventListener('click', () => { const r = refs.find(x => x.id === b.dataset.id); if (r) { say('', ''); showRef(r); loadRecent(); } });
    }
  }

  useBtn.addEventListener('click', () => {
    if (!ref) return;
    const wasOff = !D.draft.out.thumb;
    D.set({ thumbRef: ref, out: { thumb: true } });
    m.close();
    ui.toast('Thumbnail reference set', { kind: 'ok', description: wasOff ? 'Thumbnails are on — they follow its layout.' : 'Your thumbnails follow its layout.' });
  });
  foot.querySelector('[data-a=cancel]').addEventListener('click', () => m.close());
  const rm = foot.querySelector('[data-a=remove]');
  if (rm) rm.addEventListener('click', () => { D.set({ thumbRef: null }); m.close(); ui.toast('Thumbnail reference removed', { kind: 'info', timeout: 1800 }); });

  showRef(ref);
  loadRecent();
  if (file) { setMode('upload'); upload(file); }
  return m;
}
