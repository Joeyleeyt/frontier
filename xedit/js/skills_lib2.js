// xedit/js/skills_lib2.js — library builder 4's adapters (xedit/library: dossier · gallery · meta · casefile · faces · heads
// families and the `parts` combos of expand.py). Same contract as skills_lib.js: no per-video code, only what a slot cannot
// express with the skills of the other packs. Every id here is new; with a spec that names none of them this file draws nothing.
// The whole file is guarded: an error at load time lands in window.__err_lib2 and never breaks a page.
//  • lib2_part_cut   the seam between two parts of a combo template: every layer still alive ends there and the camera is
//                    reset to the identity on that exact frame (the next part was designed for a fresh camera).
//  • lib2_cam        a camera move in template data: absolute keys relative to the node ({t, x, y, d, zoom, rot, ease}…),
//                    plus an optional slow creep to the end (the camera never rests).
(function () {
'use strict';
try {
const SK = XC.SKILL, U = XC.U, fin = U.fin;
const CAMF = ['x', 'y', 'd', 'zoom', 'rot', 'sx', 'sy'];
const IDENT = { x: 0, y: 0, d: 0, zoom: 1, rot: 0, sx: 0, sy: 0 };

// ── lib2_part_cut ─────────────────────────────────────────────────────────────────────────────────────────────────────
// A camera MOVE of 0.1 ms that ends exactly on the seam with ease 'hold': the part before keeps its own camera up to the
// seam (its last key is re-sampled 0.1 ms earlier, so a 2-key move is not frozen), the frame ON the seam is the identity.
// Placed in the timeline after the nodes of the part before and before the nodes of the part after, so the part before
// cannot overwrite it and the part after's own camera keys win from the seam on.
SK.lib2_part_cut = {
  family: 'transition', dur: 0, inputs: [],
  doc: 'The seam of a combo template: ends every layer still alive at t and resets the camera to the identity exactly at t.',
  params: { reset: true, end: true },
  example: { skill: 'lib2_part_cut', t: 3 },
  expand(n, E) {
    const t = fin(n.t, 0);
    // a pack's SHARED full-length layer (the PAGES dynamic canvas pg_dyn: in 0 → out D + 1, it draws every surface; each
    // surface ends by itself) is not part content: it stays, or the next part draws nothing (pages.x_day_of was black)
    const D = fin(E.D, 1e9), shared = L => (L.in <= 1e-3 && (L.out === undefined || L.out === null || L.out > D + 1e-3)) || L.gen === 'pg_dyn';
    if (n.end !== false && !E.sandbox && E.endAll) E.endAll(t, 0, shared);
    if (n.reset === false) return {};
    // spec.camera_drift (core DRIFT: + drift·t from the SPEC start, x / y / d) keeps growing across the parts of a combo — the
    // second part would start 72 px dollied in (ember.x_date_person cut its caption): the reset key cancels what has
    // accumulated so the drift starts again from 0 on the seam (a part that sets x / y / d itself overrides this anyway)
    const dr = (typeof S !== 'undefined' && S && S.camera_drift) || null, k = Object.assign({}, IDENT);
    if (dr) { k.x = -fin(dr.x, 0) * t; k.y = -fin(dr.y, 0) * t; k.d = -fin(dr.d, 0) * t; }
    return { camera: [Object.assign({ t: Math.max(0, t - 1e-4), dur: 1e-4, ease: 'hold' }, k)] };
  },
};

// ── lib2_cam ──────────────────────────────────────────────────────────────────────────────────────────────────────────
// keys: [{t (relative to the node), x?, y?, d?, zoom?, rot?, ease?}] → absolute camera keys; creep: {zoom: per second,
// x: px per second, y: …} added after the last key up to the node's end (a hold that still moves).
SK.lib2_cam = {
  family: 'camera', dur: 2, inputs: [],
  doc: 'A camera path in template data: keys relative to the node start, then an optional creep to the end so a hold never stops.',
  params: { keys: [], creep: null },
  example: { skill: 'lib2_cam', t: 0, dur: 2, keys: [{ t: 0, zoom: 1.1 }, { t: 1.2, zoom: 1, ease: 'outCubic' }], creep: { zoom: 0.02 } },
  expand(n, E) {
    // a key that lands ON the node's end is pulled 3 ms earlier: the next section's first key at that same instant would
    // replace it and turn the whole last segment into a hold (dossier.x_page_turn sat still 2.3 s, gallery.leak_montage too)
    const t0 = fin(n.t, 0), t1 = t0 + Math.max(0, fin(n.dur, 0)), tEnd = t1 > t0 + 0.01 ? t1 - 0.003 : t1, out = [];
    let last = null;
    for (const k of n.keys || []) {
      const e = { t: Math.min(t0 + fin(k.t, 0), tEnd), ease: k.ease || 'smooth' };
      for (const f of CAMF) if (k[f] !== undefined && k[f] !== null) e[f] = +k[f];
      out.push(e); last = e;
    }
    const cr = n.creep;
    if (cr && last && tEnd > last.t + 0.05) {
      const dt = tEnd - last.t, e = { t: tEnd, ease: 'linear' };
      for (const f of CAMF) {
        if (cr[f] === undefined || last[f] === undefined) continue;
        e[f] = f === 'zoom' ? last.zoom * (1 + cr.zoom * dt) : last[f] + cr[f] * dt;
      }
      out.push(e);
    }
    return { camera: out };
  },
};

// ── lib2_layer ────────────────────────────────────────────────────────────────────────────────────────────────────────
// A raw XCOMP layer as a timeline node, so a template can make one layer PER ITEM of a list slot (for_each): image cards,
// plaques, captions, dots. `layer` is the layer object (any core kind); in / out default to the node's t / t + dur.
// An image layer with w and h different from the picture's aspect is cover-fitted by the core (focus = its centre).
SK.lib2_layer = {
  family: 'photo', dur: 2, inputs: ['layer: a raw core layer'],
  doc: 'One raw layer from template data (for_each friendly): any core kind (image, text, rect, circle, line …) with keys, filters, masks; in / out default to the node window.',
  params: { layer: null },
  example: { skill: 'lib2_layer', t: 0, dur: 2, layer: { kind: 'rect', w: 200, h: 120, fill: '#C8102E' } },
  expand(n, E) {
    if (!n.layer || typeof n.layer !== 'object') return {};
    const L = JSON.parse(JSON.stringify(n.layer));
    L.id = L.id || n.id;
    if (L.in === undefined || L.in === null) L.in = fin(n.t, 0);
    if (L.out === undefined || L.out === null) L.out = fin(n.t, 0) + Math.max(0, fin(n.dur, 0));
    if (L.dof === undefined) L.dof = false;
    return { layers: [L], camera: [], post: {}, sfx: [] };
  },
};

// ── lib2_focus ────────────────────────────────────────────────────────────────────────────────────────────────────────
// A defocus in or out of the whole finished frame WITHOUT black (the library never fades from / to black): mode 'in' starts
// soft and racks into focus (inOutSine), 'out' loses focus (outQuad). Quarter-resolution blur, cross-faded in by its
// strength (no pop when it reaches 0). A screen pass (XC.HOOK.post), a pure function of t.
const PASSES = [];
let QB = null;
function softFrame(X, r) {
  if (!(r > 0.35)) return;
  const w = Math.ceil(X.canvas.width / 4), h = Math.ceil(X.canvas.height / 4);
  if (!QB) { QB = document.createElement('canvas'); QB.width = w; QB.height = h; }
  const q = QB.getContext('2d'), m = Math.min(40, r * 0.6);
  q.setTransform(1, 0, 0, 1, 0, 0); q.globalCompositeOperation = 'copy'; q.filter = `blur(${(r / 4).toFixed(2)}px)`;
  q.drawImage(X.canvas, -m, -m, w + 2 * m, h + 2 * m); q.filter = 'none'; q.globalCompositeOperation = 'source-over';
  X.save(); X.setTransform(1, 0, 0, 1, 0, 0); X.globalCompositeOperation = 'source-over'; X.globalAlpha = Math.min(1, r / 3);
  X.drawImage(QB, 0, 0, X.canvas.width, X.canvas.height); X.restore();
}
XC.HOOK.post.push(function (t, X) {
  if (!PASSES.length || !X) return;
  for (const p of PASSES) if (t >= p.t0 - 1e-6 && t < p.t1 - 1e-6) p.run(X, t);
});
SK.lib2_focus = {
  family: 'transition', dur: 0.6, inputs: [],
  doc: 'A defocus of the whole frame without black: in = starts soft (blur px) and racks into focus; out = loses focus. The library\'s replacement for a dip through black.',
  params: { mode: 'in', blur: 28, ease: 'inOutSine' },
  example: { skill: 'lib2_focus', t: 0, dur: 0.6, mode: 'in' },
  expand(n, E) {
    const t0 = fin(n.t, 0), d = Math.max(0.05, fin(n.dur, 0.6)), b = fin(n.blur, 28), inn = n.mode !== 'out';
    if (!E.sandbox) PASSES.push({ t0, t1: t0 + d + (inn ? 0 : 0.05), run: (X, t) => {
      const p = Math.max(0, Math.min(1, (t - t0) / d)), e = U.ease ? U.ease(n.ease || (inn ? 'inOutSine' : 'outQuad'), p) : p;
      softFrame(X, inn ? b * (1 - e) : b * e); } });
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};

// ── lib2_edge_soft ────────────────────────────────────────────────────────────────────────────────────────────────────
// A close-up on one line of a real page cuts the line's neighbouring words at the frame edges ("natically", ENGINE_FEEDBACK
// 10-16): the outer `width` of the frame on both sides (axis 'x') or top / bottom ('y') goes out of focus and a little darker,
// like a macro lens, so a cut word reads as depth, not as a broken crop. Quarter-resolution blur through a gradient mask.
// Ramps in / out over `ramp` s; a pure function of t (XC.HOOK.post).
let EB = null, EM = null;
function edgeSoft(X, a, o) {
  if (!(a > 0.01)) return;
  const W = X.canvas.width, H = X.canvas.height, w = Math.ceil(W / 4), h = Math.ceil(H / 4);
  if (!EB) { EB = document.createElement('canvas'); EB.width = w; EB.height = h; EM = document.createElement('canvas'); EM.width = w; EM.height = h; }
  const q = EB.getContext('2d'), m = EM.getContext('2d'), ax = o.axis !== 'y', L = ax ? w : h, e = Math.max(0.02, Math.min(0.45, o.width));
  q.setTransform(1, 0, 0, 1, 0, 0); q.globalCompositeOperation = 'copy'; q.filter = `blur(${(o.blur / 4).toFixed(2)}px)`;
  q.drawImage(X.canvas, 0, 0, w, h); q.filter = 'none';
  const g = ax ? m.createLinearGradient(0, 0, L, 0) : m.createLinearGradient(0, 0, 0, L);
  g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(e * 0.45, 'rgba(0,0,0,0.85)'); g.addColorStop(e, 'rgba(0,0,0,0)');
  g.addColorStop(1 - e, 'rgba(0,0,0,0)'); g.addColorStop(1 - e * 0.45, 'rgba(0,0,0,0.85)'); g.addColorStop(1, 'rgba(0,0,0,1)');
  m.setTransform(1, 0, 0, 1, 0, 0); m.globalCompositeOperation = 'copy'; m.drawImage(EB, 0, 0);
  m.globalCompositeOperation = 'destination-in'; m.fillStyle = g; m.fillRect(0, 0, w, h); m.globalCompositeOperation = 'source-over';
  X.save(); X.setTransform(1, 0, 0, 1, 0, 0); X.globalCompositeOperation = 'source-over'; X.globalAlpha = Math.min(1, a);
  X.drawImage(EM, 0, 0, W, H);
  if (o.dark > 0.005) {
    const d = ax ? X.createLinearGradient(0, 0, W, 0) : X.createLinearGradient(0, 0, 0, H), k = o.dark;
    d.addColorStop(0, `rgba(0,0,0,${k})`); d.addColorStop(e, 'rgba(0,0,0,0)'); d.addColorStop(1 - e, 'rgba(0,0,0,0)'); d.addColorStop(1, `rgba(0,0,0,${k})`);
    X.fillStyle = d; X.fillRect(0, 0, W, H);
  }
  X.restore();
}
SK.lib2_edge_soft = {
  family: 'grade', dur: 3, inputs: [],
  doc: 'The outer edges of the frame (left + right, or top + bottom) out of focus and a little darker, like a macro lens: words a close-up cuts at the frame edge read as depth, not as a broken crop.',
  params: { axis: 'x', width: 0.15, blur: 12, dark: 0.28, ramp: 0.25, ramp_in: null, ramp_out: null },
  example: { skill: 'lib2_edge_soft', t: 0, dur: 3, width: 0.15 },
  expand(n, E) {
    const t0 = fin(n.t, 0), t1 = t0 + Math.max(0.05, fin(n.dur, 3)), r = fin(n.ramp, 0.25);
    const ri = Math.max(1e-3, fin(n.ramp_in, r)), ro = Math.max(1e-3, fin(n.ramp_out, r));   // 0 = already there on the first / last frame
    const o = { axis: n.axis === 'y' ? 'y' : 'x', width: fin(n.width, 0.15), blur: fin(n.blur, 12), dark: fin(n.dark, 0.28) };
    const pin = t => (ri <= 1e-3 ? 1 : (t - t0) / ri), pout = t => (ro <= 1e-3 ? 1 : (t1 - t) / ro);
    if (!E.sandbox) PASSES.push({ t0, t1, run: (X, t) => edgeSoft(X, Math.min(1, pin(t), pout(t)), o) });
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};

XC.lib2 = { version: '1.6' };
} catch (e) {
  try { window.__err_lib2 = String((e && e.stack) || e); } catch (e2) { /* no window */ }
}
})();
