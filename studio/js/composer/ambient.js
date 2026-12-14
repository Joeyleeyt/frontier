// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/ambient.js (P1)
// The room takes on the style: the picked style's poster is sampled once (canvas, same-origin /ref/<style> or a
// still taken from its sample) for its most vivid colour, which tints the page's top glow (--blob-style, ≈ .14
// alpha). Static: the colour only cross-fades (base.css) when the style changes.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { posterUrl } from '../data.js';
import { hueOf, grabStill } from './util.js';

const CACHE = new Map();           // style → 'rgba(…)'
const ALPHA = 0.14;

function rgbToHsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
  if (mx === mn) return [0, 0, l];
  const d = mx - mn, s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
  let hh = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [hh * 60, s, l];
}
const hslCss = (hh, s, l, a = ALPHA) => `hsla(${Math.round(hh)}, ${Math.round(s * 100)}%, ${Math.round(l * 100)}%, ${a})`;

/** the vivid average of a picture: every pixel weighted by its saturation and by how far from black/white it is */
function vivid(img) {
  const w = 40, hgt = 22;
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = hgt;
  const g = cv.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0, w, hgt);
  const d = g.getImageData(0, 0, w, hgt).data;
  let R = 0, G = 0, B = 0, W = 0, r0 = 0, g0 = 0, b0 = 0, n = 0;
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i], gg = d[i + 1], b = d[i + 2];
    r0 += r; g0 += gg; b0 += b; n++;
    const mx = Math.max(r, gg, b), mn = Math.min(r, gg, b), l = (mx + mn) / 510;
    const sat = mx ? (mx - mn) / mx : 0;
    const wgt = sat * sat * (1 - Math.abs(l - 0.5) * 1.6);
    if (wgt <= 0) continue;
    R += r * wgt; G += gg * wgt; B += b * wgt; W += wgt;
  }
  const [hh, s] = W > n * 0.02 ? rgbToHsl(R / W, G / W, B / W) : rgbToHsl(r0 / n, g0 / n, b0 / n);
  return hslCss(hh, Math.min(0.85, Math.max(0.4, s * 1.15)), 0.55);
}

function loadImg(src) {
  return new Promise((res, rej) => {
    const im = new Image();
    im.decoding = 'async';
    im.onload = () => res(im);
    im.onerror = () => rej(new Error('no picture'));
    im.src = src;
  });
}

/** the tint colour of a style (cached): its reference still, else a still from its sample, else its hue */
export async function tintOf(c, sampleSrc) {
  if (!c) return 'transparent';
  if (CACHE.has(c.name)) return CACHE.get(c.name);
  let col = '';
  try {
    if (c.reference) col = vivid(await loadImg(posterUrl(c.name)));
  } catch { col = ''; }
  if (!col && c.sample && sampleSrc) {
    try { const still = await grabStill(sampleSrc); if (still) col = vivid(await loadImg(still)); } catch { col = ''; }
  }
  if (!col) col = hslCss(hueOf(c.name), 0.6, 0.5, ALPHA * 0.85);
  CACHE.set(c.name, col);
  return col;
}

let _want = '';
/** tint the page for this style (the latest call wins) */
export async function tintFor(c, sampleSrc) {
  const key = c ? c.name : '';
  _want = key;
  const col = await tintOf(c, sampleSrc);
  if (_want !== key) return;
  document.documentElement.style.setProperty('--blob-style', col);
}
export function clearTint() {
  _want = '';
  document.documentElement.style.setProperty('--blob-style', 'transparent');
}
