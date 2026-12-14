// MERIDIAN page: timeline JSON -> deterministic frames. Contract (same as every Frontier Chromium renderer):
//   window.__ready === true once fonts, images and the first tiles are loaded (or window.__error is set);
//   await window.renderFrame(t) draws absolute time t (s); no timers, no Math.random, no CSS animation;
//   window.__sfx = [{t, name, db}] sound cues logged by the devices; window.__info() describes the page.
import { Track, projector } from './camera.js';
import { Basemap } from './basemap.js';
import { E, ease, env, rng, clamp, lerp } from './ease.js';
import * as D from './draw.js';
import { DEVICES } from './devices/index.js';

const cv = document.getElementById('c');
const g = cv.getContext('2d', { alpha: false });
const W = cv.width, H = cv.height;

function qs(k) { return new URLSearchParams(location.search).get(k); }

async function loadImage(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`image ${url}: HTTP ${r.status}`);
  return await createImageBitmap(await r.blob());
}

async function boot() {
  const tlUrl = qs('timeline');
  const tl = await (await fetch(tlUrl)).json();
  // scale: the engine is authored at 1920x1080; other sizes scale the whole canvas
  const scale = Number(qs('scale') || tl.scale || 1);
  if (scale !== 1) { cv.width = Math.round(1920 * scale); cv.height = Math.round(1080 * scale); }

  // fonts
  for (const f of tl.fonts || []) {
    const ff = new FontFace(f.family, `url(${f.src})`, { weight: f.weight || 'normal', style: f.style || 'normal' });
    await ff.load(); document.fonts.add(ff);
  }
  await document.fonts.ready;

  // images (icons, photos, emoji, textures)
  const images = {};
  await Promise.all(Object.entries(tl.images || {}).map(async ([k, u]) => {
    try { images[k] = await loadImage(u); } catch (e) { console.warn('image failed', k, e.message); images[k] = null; }
  }));

  const sfx = [];
  const feats = tl.features || {};
  const track = new Track(tl.camera || {}, 1920, 1080);
  const base = tl.basemap ? new Basemap(tl.basemap) : null;
  const ctx = {
    W: 1920, H: 1080, tl, feats, images, E, ease, env, clamp, lerp, D, track,
    fonts: tl.fontmap || {}, pal: tl.palette || {},
    rnd: rng(tl.seed || 7),
    sfx: (name, t, db = -12, extra = {}) => sfx.push({ t: Math.round(t * 1000) / 1000, name, db, ...extra }),
    base,
    // map-anchored layers (labels, badges, chips) grow and shrink with the camera like the reference's map-space layers:
    // scale = 2^(zoom now - zoom when the layer appeared), clamped
    zAt: (t) => track.at(t).z,
    mapScale: (b, P, lo = 0.6, hi = 1.8) => {
      if (b.map_scale === false) return 1;
      const z0 = b._z0 ?? (b._z0 = (b.z0 != null ? b.z0 : track.at(b.t + (b.in ?? 0.3)).z));
      return Math.max(lo, Math.min(hi, 2 ** (P.s.z - z0)));
    },
  };
  // devices
  const layers = [];
  for (const [i, b] of (tl.beats || []).entries()) {
    const mod = DEVICES[b.device];
    if (!mod) { console.warn('unknown device', b.device); continue; }
    const inst = mod.create(b, ctx);
    if (!inst) continue;
    layers.push({ z: b.z ?? inst.z ?? mod.z ?? 50, i, t: b.t, inst, b, prepare: inst.prepare });
  }
  layers.sort((a, b) => a.z - b.z || a.t - b.t || a.i - b.i);
  ctx.layers = layers;

  window.__sfx = sfx;
  window.__info = () => ({ engine: 'meridian', beats: layers.length, size: [cv.width, cv.height], scale,
    tiles_missing: base ? base.misses : 0, renderer: 'canvas2d' });

  window.renderFrame = async (t, opts = {}) => {
    const s = track.at(t);
    if (opts.jitter) { s.ox += opts.jitter[0]; s.oy += opts.jitter[1]; }
    const P = projector(s, 1920, 1080);
    ctx.P = P; ctx.t = t;
    if (base) { await base.prepareCoarse(P); await base.prepare(P); }
    // devices that need async work for this frame (e.g. an inset map's tiles)
    for (const L of layers) if (L.inst.prepare) await L.inst.prepare(t, P);
    g.setTransform(scale, 0, 0, scale, 0, 0);
    g.globalAlpha = 1; g.globalCompositeOperation = 'source-over';
    if (base) base.draw(g, P); else { g.fillStyle = '#0b1015'; g.fillRect(0, 0, 1920, 1080); }
    // map layers, then the imagery credit, then full-frame cards (z >= 150) that hide the map and its credit
    let credited = false;
    for (const L of layers) {
      if (!credited && L.z >= 150) { if (tl.credit && tl.credit.text) drawCredit(g, tl.credit, t); credited = true; }
      if (L.inst.draw) {
        g.save();
        try { L.inst.draw(g, t, P); } catch (e) { console.error(`device ${L.b.device} @${L.b.t}: ${e.stack || e}`); throw e; }
        g.restore();
      }
    }
    if (!credited && tl.credit && tl.credit.text) drawCredit(g, tl.credit, t);
    if (tl.post) drawPost(g, tl.post, t);
    return true;
  };
  // warm the first frame (tiles)
  await window.renderFrame(0);
  window.__ready = true;
}

function drawCredit(g, c, t) {
  const a = (c.alpha ?? 0.55) * env(t, c.from ?? 0, 0.3, c.to ?? null, 0.3);
  if (a <= 0) return;
  g.save();
  g.globalAlpha = a;
  g.font = `italic ${c.size || 15}px ${c.family || 'sans-serif'}`;
  g.fillStyle = c.color || '#ffffff';
  g.textBaseline = 'alphabetic';
  g.fillText(c.text, c.x ?? 68, c.y ?? 1038);
  g.restore();
}

function drawPost(g, p, t) {
  if (p.vignette) {
    const v = typeof p.vignette === 'number' ? { amount: p.vignette } : p.vignette;
    const gr = g.createRadialGradient(960, 540, (v.inner ?? 0.45) * 1100, 960, 540, (v.outer ?? 1.05) * 1100);
    gr.addColorStop(0, 'rgba(0,0,0,0)');
    gr.addColorStop(1, `rgba(0,0,0,${v.amount})`);
    g.fillStyle = gr; g.fillRect(0, 0, 1920, 1080);
  }
  if (p.fade) {                                        // [{t0, t1, from, to, color}] full-frame fades
    for (const f of p.fade) {
      if (t < f.t0 || t > f.t1 + 1e-6) continue;
      const k = clamp((t - f.t0) / Math.max(1e-6, f.t1 - f.t0));
      const a = lerp(f.from ?? 0, f.to ?? 1, ease(f.ease || 'linear', k));
      g.fillStyle = D.hexA(f.color || '#000000', a); g.fillRect(0, 0, 1920, 1080);
    }
  }
}

boot().catch((e) => { console.error(e); window.__error = String(e && e.stack || e); });
