// TERRA shutter (owner: fix-camtext) — motion blur without strobing (review-eyes S3, 2026-10-10).
// render.py averages SHUTTER (3 on GPU) full-page renders per video frame. That is enough for the map (post.js MOTION
// blurs its rigid camera motion analytically) but every sprite that moves ON ITS OWN (drops, flights, hops, flips) came
// out as 3 discrete copies, and screen-space HUD/cards were accumulated too (the ghosted WHY exit). Two rules fix it:
// 1. SCREEN devices (HUD, cards, headlines, counters, the time-travel kit, the flash) run at the frame-centre time tf in
//    every sub-frame -> identical in all sub-frames -> crisp, like the reference (STYLE_BIBLE 5g; ref hourglass flip
//    13.73-13.93 and WHY exit 41.10-41.27 are sharp every frame). A beat can force it with `space: 'screen' | 'map'`.
// 2. A PROBE (two device passes per video frame at shutter open / close, no rendering, cached per frame) measures how far
//    every GL sticker quad / sprite / mesh and every drawImage on a full-frame map-layer canvas moves on its own over the
//    open shutter (residual after the camera's rigid map motion; raw in 3D). If that is more than STEP px per sample,
//    core renders K temporal samples of the non-map GL layers inside this sub-frame's shutter slice; post.js averages them
//    in a half-float target and composites them over the (once rendered, camera-motion-blurred) map. One soft smear
//    instead of copies (ref trophy 16.43). Most frames: K = 1 = the old single pass.
// 3. MAP-ONLY BLUR (post.p.map_blur_only, set e.g. by tr_crash_zoom_skin): the camera blur + defocus hit the map layer only
//    (STYLE_BIBLE 5g rack-focus variant: hero stickers stay readable); the layers then take their camera motion from
//    the samples (raw motion incl. the camera, over the shutter x post.p.motion_blur, like the map's velocity blur).
import { toW } from './camera.js';
import { WORLD } from './util.js';

export const STEP = 2.0;                 // max px (1080p) between two temporal samples of a moving sprite
export const MAX_SAMPLES = 36;           // per video frame, all sub-frames together (GPU shutter 3 -> 12 per sub-frame)
// devices drawn in screen space (overlay canvas HUD / cards / headlines / counters / screen FX)
export const SCREEN_DEVICES = new Set(['text_why_card', 'text_slam_headline', 'counter_jitter_year', 'hud_inventory', 'ledger_quill',
  'tr_timetravel_ring', 'tr_flash_wash', 'skinwipe']);
// screen unless the beat anchors them on the map (lon/lat or a region)
const SCREEN_UNLESS_ANCHORED = new Set(['text_pill', 'text_numeral_3d', 'text_handwriting']);
const anchored = b => { const a = b.at; return !!(a && typeof a === 'object' && !Array.isArray(a) && (a.lon != null || a.id != null)) || typeof a === 'string'; };
export function isScreen(name, beat, d) {
  const s = beat.space || (d && d.space);
  if (s) return s === 'screen';
  if (SCREEN_DEVICES.has(name)) return true;
  return SCREEN_UNLESS_ANCHORED.has(name) && !anchored(beat);
}
// frame-centre time: render.py samples t +- a fraction of a frame; the frame it belongs to is the nearest fps tick
export function frameTime(t, fps, shutter, opts = {}) {
  if (opts.frame_t != null) return +opts.frame_t;
  return shutter > 1 ? Math.round(t * fps) / fps : t;
}

// ---- drawImage recorder (full-frame layer canvases only; the overlay canvas is never sampled) ----
export const REC = { on: false, dev: -1, list: null, seq: null, vw: 0, vh: 0, px: 1, skip: null };
let patched = false;
function patchCanvas() {
  if (patched || typeof CanvasRenderingContext2D === 'undefined') return;
  patched = true;
  const P = CanvasRenderingContext2D.prototype, orig = P.drawImage;
  P.drawImage = function (img, ...a) {
    if (REC.on) { try { record(this, img, a); } catch (e) { /* recording must never break a draw */ } }
    return orig.call(this, img, ...a);
  };
}
function record(g, img, a) {
  const cv = g.canvas; if (!cv || cv === REC.skip || cv.width !== REC.vw || cv.height !== REC.vh) return;
  let x, y, w, h;
  if (a.length >= 8) [, , , , x, y, w, h] = a; else if (a.length >= 4) [x, y, w, h] = a; else { [x, y] = a; w = img.width; h = img.height; }
  const m = g.getTransform(), k = 1 / REC.px;
  const pts = [[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(([u, v]) => [(m.a * u + m.c * v + m.e) * k, (m.b * u + m.d * v + m.f) * k]);
  const n = (REC.seq[REC.dev] = (REC.seq[REC.dev] || 0) + 1);
  REC.list.set(`c${REC.dev}:${n}`, pts);
}

// ---- GL items: sticker quads (uPos/uSize/uPivot/uRot in logical px) + generic sprites/meshes (projected origin) ----
const isFullscreen = o => !!(o.material && o.material.vertexShader && /position\.xy\s*\*\s*2\./.test(o.material.vertexShader));
function glItems(scene, camera, out) {
  const v = new camera.position.constructor();
  scene.traverseVisible(o => {
    if (o === scene || !(o.isMesh || o.isSprite || o.isPoints) || o.renderOrder <= -10) return;
    const U = o.material && o.material.uniforms;
    if (U && U.uPos && U.uSize) {
      if (U.uAlpha && U.uAlpha.value < 0.02) return;
      const P = U.uPos.value, S = U.uSize.value, pv = U.uPivot ? U.uPivot.value : { x: 0.5, y: 0.5 }, r = U.uRot ? U.uRot.value : 0;
      const c = Math.cos(r), s = Math.sin(r);
      out.set(`g${o.id}`, [[0, 0], [1, 0], [0, 1], [1, 1]].map(([a, b]) => { const px = (a - pv.x) * S.x, py = (b - pv.y) * S.y; return [P.x + c * px - s * py, P.y + s * px + c * py]; }));
    } else if (!isFullscreen(o)) {
      v.setFromMatrixPosition(o.matrixWorld).project(camera);
      if (v.z > -1 && v.z < 1) out.set(`g${o.id}`, [[(v.x + 1) / 2 * 1920, (1 - v.y) / 2 * 1080]]);
    }
  });
}

// logical px (y down) <-> world on the flat map under a camera state (pitch 0)
const deg = Math.PI / 180;
function px2w(s, x, y) {
  const W0 = toW(s), b = s.bearing * deg, u = (x - 960) * W0.w / 1920, v = (540 - y) * W0.w / 1920;
  return { x: W0.x + Math.cos(b) * u + Math.sin(b) * v, y: W0.y - Math.sin(b) * u + Math.cos(b) * v };
}
function w2px(s, X) {
  const W0 = toW(s), b = s.bearing * deg; let dx = X.x - W0.x; const dy = X.y - W0.y;
  if (Math.abs(dx) > WORLD / 2) dx -= Math.sign(dx) * WORLD;
  const u = dx * Math.cos(b) - dy * Math.sin(b), v = dx * Math.sin(b) + dy * Math.cos(b);
  return [960 + u / W0.w * 1920, 540 - v / W0.w * 1920];
}

export class Probe {
  // env: {stage(tt, tf, opts, mode) -> {cs}, scene, camera, post, rig, overlayCanvas, vw, vh, pxScale, fps}
  constructor(env) { this.env = env; this.cache = new Map(); patchCanvas(); }
  snap(tt, tf) {
    const e = this.env, list = new Map();
    Object.assign(REC, { on: true, list, seq: {}, vw: e.vw, vh: e.vh, px: e.pxScale, skip: e.overlayCanvas, dev: -1 });
    let cs;
    try { cs = e.stage(tt, tf, {}, 'probe').cs; } finally { REC.on = false; REC.list = null; }
    e.scene.updateMatrixWorld();
    glItems(e.scene, e.camera, list);
    const pp = e.post.p;
    return { list, cs, sep: !!pp.map_blur_only, mb: pp.motion_blur ?? 1 };
  }
  // own-motion of the fastest moving item over the open shutter of the frame around tf (px, logical 1080p)
  residual(tf, open) {
    const A = this.snap(tf - open / 2, tf), B = this.snap(tf + open / 2, tf);
    const flat = Math.max(A.cs.pitch || 0, B.cs.pitch || 0) < 0.5, sep = A.sep || B.sep, mb = Math.min(A.mb, B.mb);
    let res = 0, raw = 0, who = null;
    for (const [k, pa] of A.list) {
      const pb = B.list.get(k); if (!pb || pb.length !== pa.length) continue;
      for (let i = 0; i < pa.length; i++) {
        const q = flat ? w2px(B.cs, px2w(A.cs, pa[i][0], pa[i][1])) : pa[i];
        const d = Math.hypot(pb[i][0] - q[0], pb[i][1] - q[1]), dr = Math.hypot(pb[i][0] - pa[i][0], pb[i][1] - pa[i][1]);
        if (d > res && d < 1500) { res = d; who = k; }
        if (dr > raw && dr < 1500) raw = dr;
      }
    }
    if (sep) {                                     // layers get no camera pass: sample their raw motion (and the camera's)
      const m = this.env.rig.motionAffine(tf, open * mb, this.env.vw, this.env.vh);
      res = Math.max(raw * mb, m ? m.len / this.env.pxScale : 0); who = who || 'camera';
    }
    return { res, who, sep, mb: sep ? mb : 1 };
  }
  // temporal samples for one render.py sub-frame: {K, sep (layers drawn separately from the map even when K = 1), mb
  // (fraction of the shutter slice the samples span)}
  samples(t, tf, win, shutter) {
    const fps = this.env.fps, key = `${Math.round(tf * fps)}|${shutter}|${win.toFixed(7)}`;
    let r = this.cache.get(key);
    if (!r) {
      r = this.residual(tf, win * shutter);
      this.cache.set(key, r); if (this.cache.size > 400) this.cache.delete(this.cache.keys().next().value);
    }
    this.last = r;
    const per = Math.max(1, Math.floor(MAX_SAMPLES / shutter));
    return { K: Math.max(1, Math.min(per, Math.ceil(r.res / STEP / shutter))), sep: r.sep, mb: r.mb };
  }
}
