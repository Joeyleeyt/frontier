// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · projects/media.js (P4)
// Shared by All Projects (projects.js) and the job theatre (progress/theatre.js): the cinema player with an
// ambient glow sampled from the poster, the real video length from its metadata, text/image viewers,
// "Show in Finder", "Make another like this" and small download helpers.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, h, esc, api, bus, router, ui, icon, platform, copyText, fmt, reducedMotion } from '../core.js';
import { getChannels } from '../data.js';

export const enc = s => encodeURIComponent(s);
/** "COURTSIDE — sports documentaries" → "COURTSIDE" (channel labels carry a tagline after " — ") */
export const shortLabel = l => { const s = String(l || ''); const i = s.indexOf(' — '); return i > 0 ? s.slice(0, i) : s; };
export const videoUrl = slug => `/f/video/${enc(slug)}`;
/** The video as a DOWNLOAD (2026-11-23): straight from the R2 archive when it is there (app.py f_video ?dl=1),
 *  saved as `name` — a 13 GB film crawled out of the Fly server. */
export const videoDownloadUrl = (slug, name) => `/f/video/${enc(slug)}?dl=1${name ? `&name=${enc(name)}` : ''}`;

// ── colour sampling (same-origin posters → the canvas stays readable) ──────────────────────────
const _colors = new Map();
function _rgbToHsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
  if (mx === mn) return [0, 0, l];
  const d = mx - mn, s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
  let hh = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [hh * 60, s, l];
}
function _glow([r, g, b], alpha) {
  const [hh, s, l] = _rgbToHsl(r, g, b);
  const s2 = Math.min(0.9, s * 1.35 + 0.08), l2 = Math.min(0.6, Math.max(0.38, l));
  return `hsla(${Math.round(hh)} ${Math.round(s2 * 100)}% ${Math.round(l2 * 100)}% / ${alpha})`;
}
/** three soft colours from a poster (left, centre/bottom, right) as CSS colour strings; null when it fails */
export function sampleColors(url) {
  if (!url) return Promise.resolve(null);
  if (_colors.has(url)) return _colors.get(url);
  const p = new Promise(resolve => {
    const img = new Image();
    img.decoding = 'async';
    const done = v => { img.onload = img.onerror = null; resolve(v); };
    img.onload = () => {
      try {
        const W = 24, H = 14;
        const c = document.createElement('canvas');
        c.width = W; c.height = H;
        const x = c.getContext('2d', { willReadFrequently: true });
        x.drawImage(img, 0, 0, W, H);
        const d = x.getImageData(0, 0, W, H).data;
        const avg = (x0, x1, y0, y1) => {
          let r = 0, g = 0, b = 0, n = 0;
          for (let yy = y0; yy < y1; yy++) for (let xx = x0; xx < x1; xx++) {
            const i = (yy * W + xx) * 4;
            r += d[i]; g += d[i + 1]; b += d[i + 2]; n++;
          }
          return [r / n, g / n, b / n];
        };
        const left = avg(0, 8, 0, H), mid = avg(6, 18, 6, H), right = avg(16, W, 0, H);
        done({ a: _glow(left, 0.55), b: _glow(mid, 0.42), c: _glow(right, 0.55), avg: mid });
      } catch { done(null); }
    };
    img.onerror = () => done(null);
    img.src = url;
  });
  _colors.set(url, p);
  return p;
}

// ── the real length of a video, from its metadata ──────────────────────────────────────────────
const _durations = new Map();
/** Promise<seconds|null> — reads only the metadata (preload=metadata), gives up after `timeout` ms */
export function videoDuration(src, timeout = 12000) {
  if (!src) return Promise.resolve(null);
  if (_durations.has(src)) return _durations.get(src);
  const p = new Promise(resolve => {
    const v = document.createElement('video');
    v.preload = 'metadata'; v.muted = true;
    let t = 0;
    const end = val => {
      clearTimeout(t);
      v.onloadedmetadata = v.onerror = null;
      v.removeAttribute('src');
      try { v.load(); } catch { /* ignore */ }
      resolve(val);
    };
    v.onloadedmetadata = () => end(isFinite(v.duration) && v.duration > 0 ? v.duration : null);
    v.onerror = () => end(null);
    t = setTimeout(() => end(null), timeout);
    v.src = src;
  });
  _durations.set(src, p);
  p.then(v => { if (v == null) _durations.delete(src); });
  return p;
}

// ── the cinema player: big, with an ambient glow behind it (static gradients, never an animated blur) ──
/**
 * cinema({slug, src, poster, title, pre}) → {el, video, bloom(), destroy()}
 * pre = start hidden (opacity 0, scale .96) for the completion reveal; bloom() plays the reveal.
 */
export function cinema({ slug, src, poster, title = '', pre = false } = {}) {
  const el = h(`<div class="cin${pre ? ' cin-pre' : ''}">
    <div class="cin-glow" aria-hidden="true"></div>
    <div class="cin-frame"><video class="cin-video" controls playsinline preload="metadata"></video></div>
  </div>`);
  const video = $('video', el);
  if (title) video.setAttribute('aria-label', title);
  if (poster) video.poster = poster;
  video.src = src || videoUrl(slug);
  let alive = true;
  sampleColors(poster).then(c => {
    if (!alive || !c) return;
    el.style.setProperty('--amb-1', c.a);
    el.style.setProperty('--amb-2', c.b);
    el.style.setProperty('--amb-3', c.c);
    el.classList.add('has-glow');
  });
  return {
    el, video,
    bloom() {
      if (!el.classList.contains('cin-pre')) return;
      el.classList.remove('cin-pre');
      if (!reducedMotion()) el.classList.add('cin-bloom');
    },
    destroy() {
      alive = false;
      try { video.pause(); } catch { /* ignore */ }
      video.removeAttribute('src');
      try { video.load(); } catch { /* ignore */ }
    },
  };
}

// ── a number that counts up (real values only; reduced motion → set at once) ──────────────────────
export function countUp(el, to, { format = v => fmt.num(v), ms = 700 } = {}) {
  if (!el) return;
  const from = +(el.dataset.v || 0), target = +to || 0;
  el.dataset.v = String(target);
  if (from === target || reducedMotion()) { el.textContent = format(target); return; }
  const t0 = performance.now();
  const step = now => {
    if (!el.isConnected) return;
    const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = format(Math.round(from + (target - from) * e));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ── text files (script, description) ─────────────────────────────────────────────────────────
export async function fetchText(url, { signal } = {}) {
  let r;
  try { r = await fetch(url, { cache: 'no-store', signal }); } catch (e) {
    if (e && e.name === 'AbortError') throw e;
    throw new Error('Frontier is not answering — is it still running?');
  }
  if (!r.ok) {
    let msg = `HTTP ${r.status}`;
    try { const d = await r.json(); msg = d.error || msg; } catch { /* not json */ }
    throw new Error(msg === 'not found' ? 'That file is not there (yet).' : msg);
  }
  return r.text();
}

const words = s => (String(s).trim().match(/\S+/g) || []).length;

/** a modal that shows a text file with Copy and Download */
export function textModal({ title, subtitle = '', url, filename, countWords = false }) {
  const body = h(`<div class="pj-textview"><div class="skeleton-wrap"></div></div>`);
  body.firstElementChild.append(ui.skeleton('line', 8));
  const foot = h(`<div style="display:contents">
    <span class="left subtle pj-tv-meta"></span>
    <a class="btn" href="${esc(url)}" download="${esc(filename || '')}">${icon('download', 16)}<span>Download</span></a>
    <button type="button" class="btn primary" data-a="copy" disabled>${icon('copy', 16)}<span>Copy</span></button>
  </div>`);
  const m = ui.modal({ title, subtitle, body, footer: foot, size: 'lg', className: 'pj-text-modal' });
  let text = '';
  fetchText(url).then(t => {
    text = t;
    const pre = h('<pre class="pj-pre" tabindex="0"></pre>');
    pre.textContent = t;
    body.replaceChildren(pre);
    const meta = $('.pj-tv-meta', foot);
    if (meta) meta.textContent = countWords ? `${fmt.num(words(t))} words` : `${fmt.num(t.split('\n').length)} lines`;
    $('[data-a=copy]', foot).disabled = false;
  }).catch(e => {
    body.replaceChildren(ui.empty({ icon: 'alert', title: 'Couldn’t open it', text: e.message }));
  });
  $('[data-a=copy]', foot).addEventListener('click', () => copyText(text));
  return m;
}

/** a modal with one picture and a Download link */
export function imageModal({ title, src, filename }) {
  const body = h(`<div class="pj-imgview"><img src="${esc(src)}" alt="${esc(title || '')}" decoding="async"></div>`);
  const foot = h(`<div style="display:contents"><a class="btn primary" href="${esc(src)}" download="${esc(filename || '')}">${icon('download', 16)}<span>Download</span></a></div>`);
  return ui.modal({ title, body, footer: foot, size: 'xl', className: 'pj-img-modal' });
}

/** click a temporary <a download> (downloads from this computer's Frontier — same origin) */
export function download(url, filename = '') {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.rel = 'noopener';
  document.body.append(a);
  a.click();
  a.remove();
}

/** a file name a computer accepts, from a title */
export function fileSafe(s, fallback = 'video') {
  const t = String(s || '').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 120);
  return t || fallback;
}

// ── Show in Finder / File Explorer / Open folder ─────────────────────────────────────────────
export async function revealJob(slug, btn = null) {
  if (btn) btn.classList.add('loading');
  try {
    await api(`/api/reveal/${enc(slug)}`, { method: 'POST' });
    ui.toast(platform.isMac ? 'Opened in Finder' : platform.isWindows ? 'Opened in File Explorer' : 'Opened the folder',
      { kind: 'ok', timeout: 1800, description: 'With the video selected.' });
  } catch (e) {
    ui.toast('Could not open the folder', { kind: 'err', description: e.message });
  } finally {
    if (btn) btn.classList.remove('loading');
  }
}

// ── "Make another like this": the style and the title into the composer, then home ──────────────
function _afterHome(fn) {
  if (router.current().name === 'home' && document.querySelector('.view[data-page="home"]')) { setTimeout(fn, 0); return; }
  let done = false;
  const off = bus.on('route', r => {
    if (r.name !== 'home' || done) return;
    done = true; off(); clearTimeout(t);
    setTimeout(fn, 40);
  });
  const t = setTimeout(() => { if (!done) off(); }, 8000);
  router.go('/');
}
/** a ✨ AI Style look made for one title (autostyle.py names them "auto-<look>-<hash>"; style.txt keeps that name) */
export const isAutoLook = style => /^auto-/.test(String(style || ''));
/**
 * The installed channel a library row was made in. style.txt holds the look the video got: the channel itself, or
 * a ✨ AI Style look / a variant, which the channel list never shows (they carry variant_of). Then the base channel
 * the server names (base_style), else — for an AI look — the one channel that offers ✨ AI Style, when there is
 * exactly one. → {row, name, auto} | null
 */
export function channelOf(job, ch) {
  const by = (ch && ch.byName) || {};
  if (!job) return null;
  if (by[job.style]) return { row: by[job.style], name: job.style, auto: !!job.auto_look };
  const auto = isAutoLook(job.style) || !!job.auto_look;
  const base = String(job.base_style || '');
  if (base && by[base]) return { row: by[base], name: base, auto };
  if (auto) {
    const offer = ((ch && ch.channels) || []).filter(c => c && c.auto_style && by[c.name]);
    if (offer.length === 1) return { row: offer[0], name: offer[0].name, auto: true };
  }
  return null;
}
export async function makeAnother(job) {
  if (!job) return;
  let styleOk = false, titleOk = false, chRow = null, chName = '', chAuto = false;
  try {
    const c = channelOf(job, await getChannels());
    if (c) { chRow = c.row; chName = c.name; chAuto = c.auto; }
  } catch { chRow = null; }
  try {
    const m = await import('../draft.js');
    if (chRow && typeof m.setStyle === 'function') {
      m.setStyle(chName, chRow.auto_style ? { auto: chAuto } : {});
      styleOk = true;
    }
    if (typeof m.set === 'function') {
      const key = m.draft && typeof m.draft === 'object' && 'titles' in m.draft && !('title' in m.draft) ? 'titles' : 'title';
      m.set({ [key]: job.title || '' });
      titleOk = true;
    }
  } catch { /* the composer model is not there: fall back to the bus + clipboard */ }
  _afterHome(async () => {
    if (!styleOk && chRow) bus.emit('pick-style', chRow.auto_style ? { style: chName, auto: chAuto } : chName);
    bus.emit('focus-composer');
    if (!titleOk) {
      const ok = await copyText(job.title || '');
      if (ok) ui.toast('Title copied — paste it into the composer', { kind: 'info', timeout: 3500 });
    } else {
      ui.toast(chRow ? `Same style: ${shortLabel(chRow.label) || chName}${chAuto && chRow.auto_style ? ' · ✨ AI Style' : ''}` : 'Title is in the composer',
        { kind: 'ok', timeout: 2400, description: chRow ? 'The title is in the composer — change it and send.' : `The style “${job.style_label || job.style}” isn’t installed any more — pick one.` });
    }
  });
}
