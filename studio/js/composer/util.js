// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/util.js (P1)
// Small shared helpers for Home and the composer parts: labels, style posters (reference still → a still
// grabbed from the sample → the name set in type), and the human stage name read off a log line.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { esc } from '../core.js';
import { posterUrl } from '../data.js';

/** "DOSSIER — true crime & internet mysteries" → ["DOSSIER", "true crime & internet mysteries"] (classic splitLabel) */
export function splitLabel(l) {
  l = String(l || '');
  const i = l.indexOf(' — ');
  return i > 0 ? [l.slice(0, i), l.slice(i + 3)] : [l, ''];
}
/** "Jon - Warm & Grounded Storyteller" → ["Jon", "Warm & Grounded Storyteller"] (classic voSplit) */
export function voSplit(name) {
  const m = /^(.+?)\s+[-—–]\s+(.+)$/.exec(String(name || ''));
  return m ? [m[1], m[2]] : [String(name || ''), ''];
}
/** strips ElevenLabs' prefix so an ai33 "elevenlabs_X" id equals ElevenLabs id X (classic voBare) */
export const voBare = id => String(id || '').replace(/^elevenlabs_/, '');
/** the hue a style's typeset placeholder uses (classic hueOf) */
export const hueOf = s => [...String(s)].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) % 360, 7);
/** 252.4 → "4:12" (classic mmss) */
export function mmss(s) {
  s = Math.round(+s || 0);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
/** a tile's price line: the first clause of the style's cost text (classic shortCost) */
export function shortCost(s) {
  s = String(s || '');
  const m = s.search(/[;(]| with | plus /);
  return m > 12 ? s.slice(0, m).trim().replace(/[,—-]$/, '').trim() + '…' : s;
}
/** "anchor" → "Anchor", "old-sailor" → "Old Sailor" */
export function titleCase(id) {
  return String(id || '').replace(/[-_]+/g, ' ').replace(/\b\p{L}/gu, m => m.toUpperCase());
}
/** the words of a text, counted the way the classic estimate counts them */
export function wordCount(text) {
  const t = String(text || '').trim();
  return t ? t.split(/\s+/).length : 0;
}

// ── style pictures ────────────────────────────────────────────────────────────────────────────
const STILLS = new Map();            // sample url → data: JPEG ('' = none), once per page load (classic POSTER)

/** the still we already have for a style (its grabbed frame), or '' */
export function cachedStill(sampleSrc) { return STILLS.get(sampleSrc) || ''; }

/** a placeholder: the style's name set in type on its hue (classic .sl-ph) */
export function placeholderHtml(c, { cls = 'media-ph', small = false } = {}) {
  const [nm] = splitLabel((c && (c.label || c.name)) || '');
  const lang = c && c.language && c.language !== 'English' ? c.language : '';
  return `<div class="${esc(cls)}" style="--h:${hueOf((c && c.name) || '')}" aria-hidden="true">${small ? '' : `<b>${esc(nm)}</b>${lang ? `<small>${esc(lang)}</small>` : ''}`}</div>`;
}

/**
 * the picture of a style for a 16:9 box: its reference still (/ref), else a still taken from its sample,
 * else the name set in type. Images carry data-fallback so wirePosters() can swap a failed one.
 */
export function stylePictureHtml(c, sampleSrc, { cls = '', small = false } = {}) {
  if (!c) return placeholderHtml({ name: '' }, { small });
  if (c.reference) return `<img class="${esc(cls)}" src="${esc(posterUrl(c.name))}" alt="" loading="lazy" decoding="async" data-style="${esc(c.name)}" data-fallback="1">`;
  const still = sampleSrc ? STILLS.get(sampleSrc) : '';
  if (still) return `<img class="${esc(cls)}" src="${esc(still)}" alt="" decoding="async">`;
  return placeholderHtml(c, { small, cls: small ? `${cls} ph` : 'media-ph' });
}

/** a reference still that 404s becomes the typeset placeholder */
export function wirePosters(root, byName, { small = false } = {}) {
  for (const img of root.querySelectorAll('img[data-fallback]')) {
    if (img.dataset.wired) continue;
    img.dataset.wired = '1';
    const fail = () => {
      const c = byName[img.dataset.style] || { name: img.dataset.style };
      const ph = document.createElement('template');
      ph.innerHTML = placeholderHtml(c, small ? { small: true, cls: `${img.className} ph` } : {});
      img.replaceWith(ph.content.firstElementChild);
    };
    img.addEventListener('error', fail, { once: true });
    if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) fail();
  }
}

/*
 * A sample without a still: ONE hidden video at a time seeks in, the frame becomes a small JPEG and the video is
 * let go (classic grabPosters — video elements left on a page hold the browser's few connections to Frontier and
 * starve every picture behind them). A sample that opens on black is looked at 1.5 s in, else 6 s, else 12 s.
 */
const GRAB_T = [1.5, 6, 12];
const _grabQ = [];
let _grabbing = false;
export function grabStill(url) {
  if (!url) return Promise.resolve('');
  if (STILLS.has(url)) return Promise.resolve(STILLS.get(url));
  const existing = _grabQ.find(x => x.url === url);
  if (existing) return existing.p;
  let resolve;
  const p = new Promise(r => { resolve = r; });
  _grabQ.push({ url, p, resolve });
  _nextGrab();
  return p;
}
/** drop every grab that has not started (a page left) */
export function cancelGrabs() {
  while (_grabQ.length) { const x = _grabQ.shift(); x.resolve(''); }
}
function _nextGrab() {
  if (_grabbing || !_grabQ.length) return;
  const job = _grabQ.shift();
  if (STILLS.has(job.url)) { job.resolve(STILLS.get(job.url)); _nextGrab(); return; }
  _grabbing = true;
  const v = document.createElement('video');
  v.muted = true; v.playsInline = true; v.preload = 'auto';
  let k = 0, over = false;
  const finish = url => {
    if (over) return;
    over = true;
    clearTimeout(to);
    v.removeAttribute('src');
    try { v.load(); } catch { /* ignore */ }
    STILLS.set(job.url, url || '');
    job.resolve(url || '');
    _grabbing = false;
    setTimeout(_nextGrab, 0);
  };
  const to = setTimeout(() => finish(''), 10000);
  v.onerror = () => finish('');
  v.onloadedmetadata = () => { v.currentTime = Math.min(GRAB_T[0], (v.duration || 3) / 2); };
  v.onseeked = () => {
    try {
      const cv = document.createElement('canvas');
      cv.width = 384; cv.height = 216;
      const g = cv.getContext('2d');
      g.drawImage(v, 0, 0, 384, 216);
      const d = g.getImageData(0, 0, 384, 216).data;
      let s = 0, m = 0;
      for (let i = 0; i < d.length; i += 4 * 61) { s += d[i] * 0.3 + d[i + 1] * 0.59 + d[i + 2] * 0.11; m++; }
      if (s / m < 28 && k + 1 < GRAB_T.length && GRAB_T[k + 1] < (v.duration || 0)) { v.currentTime = GRAB_T[++k]; return; }
      finish(cv.toDataURL('image/jpeg', 0.82));
    } catch { finish(''); }
  };
  v.src = job.url;
}

// ── the stage a job is in, read off its last log line (the classic drawStages regexes) ──────────
const STAGES = [
  { k: 'script', label: 'Writing the script', on: /Script \(Claude\)|outline|writing full script|tightening/i, done: /^\s*script: \d+ words|cached: script/i },
  { k: 'voice', label: 'Recording the voice', on: /algrow voice|WaveSpeed voice|ai33|ai84|recording \d+ parts|voiceover/i, done: /voiceover: audio|cached: audio\.mp3|voice: [\d.]+s/i },
  { k: 'footage', label: 'Finding real footage', on: /YouTube|usable shots|Pexels|Stock footage \(|real footage each/i, done: /YouTube: \d+ clips|cached: \d+ YouTube|(Pexels|Stock footage \(\w+\)): downloading|footage: .*skipped/i },
  { k: 'edit', label: 'Planning the edit', on: /director/i, done: /director: \d+|  director: .* text labels/i },
  { k: 'scenes', label: 'Maps, pages, photos, collage', on: /maps:|headlines:|photofx:|vox:|collage|WaveSpeed: drawing/i, done: /vox: \d+ collage|vox: no moment|=== 4\// },
  { k: 'graphics', label: 'Drawing the graphics', on: /docgfx|Graphics \(|motion: |designing .*graphics/i, done: /docgfx: \d+ graphics|motion: \d+ scenes|=== 4\// },
  { k: 'render', label: 'Assembling the video', on: /plan: |rendering \d+ segments|segments \d+\/\d+/i, done: /segments (\d+)\/\1\b/ },
  { k: 'sound', label: 'Sound, captions & labels', on: /^\s*sound:|^\s*subtitles:|text labels: \d+ lines/i, done: /^\s*subtitles:/i },
  { k: 'final', label: 'Final render', on: /final render|named copy/i, done: /^=== DONE/ },
];
const STAGES_3D = [
  { k: 'director', label: 'Directing the 3D scenes', on: /\b3D: (moments|director)/ },
  { k: 'previews', label: '3D previews', on: /\b3D: previews/ },
  { k: 'review', label: 'Claude checks the shots', on: /\b3D: review/ },
  { k: 'r3d', label: 'Rendering the 3D scenes', on: /\b3D: final render/ },
  { k: 'render', label: 'Assembling the video', on: /\b3D: assembly|plan: |rendering \d+ segments|segments \d+\/\d+/i },
];
/** {key, label} of the stage a log line belongs to, or null */
export function stageOf(line, threed = false) {
  const l = String(line || '');
  if (!l.trim()) return null;
  if (/^=== DONE/.test(l)) return { key: 'final', label: 'Finishing — final mix' };
  if (threed) for (const s of STAGES_3D) if (s.on.test(l)) return { key: s.k, label: s.label };
  if (/\b3D:/.test(l)) return { key: '3d', label: '3D scenes' };
  for (let i = STAGES.length - 1; i >= 0; i--) {
    const s = STAGES[i];
    if (s.on.test(l) || s.done.test(l)) return { key: s.k, label: s.label };
  }
  return null;
}
