// xedit/js/skills_intel_a.js — INTEL A: the "intelligence file" skills learned from r02 (KAL map + network board + red title,
// createwadnan 2042467182467223966) and r03 (evidence board, red giant word, manila folder, 2035946279646470179).
// Studies: frontier_refs/xedit/study/r02 + r03 (STUDY.md, skills.json). Samples: replicas/r02_kal858, replicas/r03_jang.
//
// What this pack adds without touching core.js (requests for core: frontier_refs/xedit/CORE_REQUESTS.md):
//  • THE CREATEWADNAN FINISH (shared by r02-r05 / r10 / r11 — call these from any spec; ids below):
//      posterize_motion   the pose clock: every pose held (15 poses/s = 2 frames, 12 = 3-2-3-2). Implemented as an XC.HOOK.time
//                         function (the true frame time stays available to per-frame texture); all node times snap to the pose grid.
//      vertical_scanlines 6 px vertical grille (multiply)   edge_chroma_vignette  radial RGB split (0 in the centre) + vignette
//      whip_blur_cut      directional blur + RGB split from the CAMERA's own screen velocity around a cut (velocity-matched whips)
//      speed_ramp_camera  one shot's camera: fast entry that decays, a slow drift, an accelerating exit; hold-cut at its start
//      ix_punch_in_cut    the same shot builder preset for the "same world, 1.6-2x closer" cut
//      createwadnan_finish  ONE node that switches on clock + grille + chroma + vignette (+ edge softness) for a whole film
//    JS helpers for other packs: XC.intel = { CW (state), part, snap, shotCamera, ... } (read the end of the file).
//    Every registry is empty unless one of these nodes is in the timeline → with another pack's specs the hooks are no-ops.
//  • generators ix_* (neon polygon, pin, grid patch, trail, polaroid, paper strip, folder, …) — each draws once into a texture.
//  • skills for the r02 + r03 devices (map_flight_path, dossier_card, bullet_type, map_pin_callout, neon_emblem_badge, network_board,
//    hand_arrow_draw, wiki_paragraph_type, marker_circle_face, kicker_type, flicker_letter_title, evidence_collage_board,
//    handwrite_on, red_string_connect, giant_word_poster, viewfinder_overlay, page_curl_polaroid, ember_particles, ix_occluder_pan,
//    manila_folder_dossier, casefile_typewriter_title).
//  Ids that another pack already owns carry the ix_ prefix (ix_punch_in_cut: EMBER, ix_occluder_pan: r06). Specs select packs with
//  "packs": ["intel_a"] (a later skills_*.js overrides an earlier id in the all-packs bundle).
//  Spec switches used by the replicas: "shutter": 1 (the pack does its own whip blur), "motion_blur": false, "out_exclusive": true.
// World convention: the layout camera is identity, a layer for frame fraction (u, v) at depth z = 1 sits at world ((u-.5)·W, (v-.5)·H);
// shots own the camera inside their span and CUT it absolutely at their start (a 'hold' key), so worlds can share coordinates.
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, PRESET = XC.PRESET, U = XC.U, EASE = XC.EASE, PRE_IDS = new Set(Object.keys(XC.SKILL));
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr } = U;
const ease = U.ease;
const TAU = Math.PI * 2, DEG = Math.PI / 180, FPS = 30;
const clone = o => JSON.parse(JSON.stringify(o === undefined ? null : o));
const last = a => a.length ? a[a.length - 1] : null;
const WX = (u, z = 1) => (u - 0.5) * W * z, WY = (v, z = 1) => (v - 0.5) * H * z;       // frame fraction → world px (identity camera)
const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
const dflt = (v, d) => (v === undefined || v === null) ? d : v;
const PAL = { ink: '#050505', lime: '#B6E61E', lime_core: '#F6FFB0', neon_red: '#D0141E', red_glow: '#FF1E28', marker: '#E0162B', paper: '#E9E9E6',
  grey_panel: '#BBBBBB', card_fill: '#26080B', card_frame: '#C8C8C8', title_red: '#C80002', text_grey: '#707070', white: '#F0F0F0' };

// ── fonts / text metrics (faces are loaded before build: kits.py PAGE awaits document.fonts) ─────────────────────────
let _mx = null;
function mctx() { if (!_mx) { const c = document.createElement('canvas'); c.width = c.height = 8; _mx = c.getContext('2d'); } return _mx; }
const fontCss = (font, weight, size, style) => `${style || 'normal'} ${weight || 400} ${size}px "${font}", "EB Garamond", Georgia, serif`;
function textW(str, font, weight, size, track, style) {
  const x = mctx(); x.font = fontCss(font, weight, size, style); x.letterSpacing = `${track || 0}px`; return x.measureText(String(str)).width;
}
const _met = {};
function metrics(font, weight, style) {                  // per 1 px of font size: cap height, x height, box ascent/descent
  const k = `${font}|${weight}|${style || ''}`; if (_met[k]) return _met[k];
  const x = mctx(); x.font = fontCss(font, weight, 200, style); x.letterSpacing = '0px';
  const mH = x.measureText('H'), mx = x.measureText('x'), fm = x.measureText('Hg');
  return (_met[k] = { cap: (mH.actualBoundingBoxAscent || 145) / 200, xh: (mx.actualBoundingBoxAscent || 100) / 200,
    asc: (fm.fontBoundingBoxAscent || 170) / 200, desc: (fm.fontBoundingBoxDescent || 45) / 200 });
}
function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }
function c2(w, h) { const c = canvas(w, h); return { c, x: c.getContext('2d') }; }
function reset(x) { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; }
const rr = (x, X, Y, w, h, r) => { r = Math.min(r, w / 2, h / 2); x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r);
  x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); };
function speck(x, w, h, n, col, a0, a1, seed, sz) {
  const r = U.rng(seed); for (let i = 0; i < n; i++) { x.fillStyle = rgba(col, mix(a0, a1, r())); const s = sz * (0.5 + r()); x.fillRect(r() * w, r() * h, s, s); }
}
// 1-D value noise (n samples, cosine between knots every `scale`): hand-drawn wobble, torn edges
function vnoise(n, seed, scale) {
  const r = U.rng(seed), knots = []; for (let i = 0; i < n / scale + 3; i++) knots.push(r() * 2 - 1);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), t = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = knots[k] * (1 - t) + knots[k + 1] * t; }
  return out;
}

// ── spec images as decoded elements (for generators that composite a picture: polaroid prints, seals) ───────────────
// The core keeps its decoded images private. Packs that need pixels in a GEN get their own decode, ready BEFORE the core builds:
// XC.build is wrapped (the page's build() calls XC.build() at call time) and only does anything when an intel node names an image.
const IMGS = {};
const imgEl = id => IMGS[id] && IMGS[id].complete && IMGS[id].naturalWidth ? IMGS[id] : null;
const MINE = new Set();                                    // ids of this pack's skills (filled at the end of the file)
function neededImages() {
  try {
    if (typeof S === 'undefined' || !S || !S.images || typeof Image === 'undefined') return [];
    const nodes = S.timeline || [], ids = new Set(), keys = new Set(Object.keys(S.images));
    if (!nodes.some(n => n && MINE.has(n.skill))) return [];
    const walk = v => { if (typeof v === 'string') { if (keys.has(v)) ids.add(v); } else if (Array.isArray(v)) v.forEach(walk); else if (isObj(v)) Object.keys(v).forEach(k => walk(v[k])); };
    nodes.forEach(walk); (S.layers || []).forEach(walk);
    return [...ids];
  } catch (e) { return []; }
}
const _build = XC.build;
XC.build = function () {
  const ids = neededImages();
  if (!ids.length || !_build) return _build ? _build() : undefined;
  window.__wait = Promise.all(ids.map(id => new Promise(res => {
    const im = new Image(); IMGS[id] = im;
    im.onload = () => { (im.decode ? im.decode() : Promise.resolve()).then(res, res); }; im.onerror = res; im.src = S.images[id]; })))
    .then(() => { _build(); return window.__wait; });
};

// ══ THE CREATEWADNAN FINISH ═════════════════════════════════════════════════════════════════════════════════════════
// CW is filled by expand() (once per page build; static afterwards) → a frame stays a pure function of t. Windows: {t0, t1, …}.
// parts: step (pose clock) · scan · chroma · vig · soft (edge softness) · whips (blur windows around cuts).
const CW = { step: [], scan: [], chroma: [], vig: [], soft: [], whips: [], tTrue: 0, tPose: 0 };
const cwOn = () => CW.step.length || CW.scan.length || CW.chroma.length || CW.vig.length || CW.soft.length || CW.whips.length;
function part(kind, o) { CW[kind].push(Object.assign({ t0: 0, t1: Infinity }, o)); }
const inWin = (list, t) => { for (let i = list.length - 1; i >= 0; i--) { const w = list[i]; if (t >= w.t0 - 1e-6 && t < w.t1 - 1e-6) return w; } return null; };
// a time on the pose grid of fps (tolerates 4-decimal rounding in specs: the first pose time >= t)
const snapFps = (t, fps) => Math.ceil(t * fps - 2e-3) / fps;
function snap(t) { const w = CW.step[0]; return w ? snapFps(t, w.fps) : t; }
function poseFps(t) { const w = inWin(CW.step, t); return w ? w.fps : 0; }
// the first frame time (k/30) at which pose time tp is on screen (for the sound mixer: picture before the sound)
function showT(tp, fps) { return Math.ceil(snapFps(tp, fps) * FPS - 1e-6) / FPS; }

function stepTime(t) {                                        // HOOK.time: output time → pose time (held 2 / 3-2 frames)
  CW.tTrue = t;
  const w = CW.step.length ? inWin(CW.step, t) : null;
  if (!w) return (CW.tPose = t);
  const k = Math.floor(t * FPS + 1e-3), s = Math.floor(k * w.fps / FPS + 1e-6);
  return (CW.tPose = Math.max(w.t0, s / w.fps));
}
// ── camera kinematics shared by the whip blur and the shots ─────────────────────────────────────────────────────────
const _c0 = {}, _c1 = {};
function scr(c, px, py) {                                    // world point (z = 1) → screen px under camera c
  const s = c.zoom * 1000 / Math.max(60, 1000 - c.d), dx = (px - c.x) * s, dy = (py - c.y) * s;
  return [W / 2 + c.sx + c.cr * dx - c.sr * dy, H / 2 + c.sy + c.sr * dx + c.cr * dy, s];
}
// screen velocity (px/s) of world point P and relative zoom rate (1/s) at pose time t, central difference kept inside [lo, hi]
function velAt(P, t, lo, hi) {
  const e = 1 / 90, a = Math.max(lo, t - e), b = Math.min(hi, t + e); if (b - a < 1e-5) return [0, 0, 0];
  const A = scr(XC.camAt(a, _c0), P[0], P[1]), B = scr(XC.camAt(b, _c1), P[0], P[1]), d = b - a;
  return [(B[0] - A[0]) / d, (B[1] - A[1]) / d, (B[2] - A[2]) / (d * Math.max(1e-6, A[2]))];
}

// ── frame passes (on the visible canvas, after the core's own post) ────────────────────────────────────────────────
let TMP = null, SNAP = null, ACCH = null, HP = null, VGC = null, SCP = null;
function tmp() { if (!TMP) { TMP = c2(W, H); SNAP = c2(W, H); } return TMP; }
function snapFrame(X) { tmp(); reset(SNAP.x); SNAP.x.globalCompositeOperation = 'copy'; SNAP.x.drawImage(X.canvas, 0, 0); reset(SNAP.x); return SNAP; }
// a half-resolution copy of the frame with edge-replicated margins M (so a shifted copy never shows a black border)
function halfPadded(X, M) {
  const hw = W / 2, hh = H / 2;
  if (!HP || HP.M !== M) { HP = Object.assign({ M }, c2(hw + 2 * M, hh + 2 * M)); }
  const x = HP.x, C = X.canvas; reset(x); x.globalCompositeOperation = 'copy';
  x.drawImage(C, 0, 0, W, H, M, M, hw, hh); x.globalCompositeOperation = 'source-over';
  x.drawImage(C, 0, 0, W, 1, M, 0, hw, M); x.drawImage(C, 0, H - 1, W, 1, M, M + hh, hw, M);
  x.drawImage(C, 0, 0, 1, H, 0, M, M, hh); x.drawImage(C, W - 1, 0, 1, H, M + hw, M, M, hh);
  x.drawImage(C, 0, 0, 1, 1, 0, 0, M, M); x.drawImage(C, W - 1, 0, 1, 1, M + hw, 0, M, M);
  x.drawImage(C, 0, H - 1, 1, 1, 0, M + hh, M, M); x.drawImage(C, W - 1, H - 1, 1, 1, M + hw, M + hh, M, M);
  return HP;
}
function accReady() { if (!ACCH) ACCH = c2(W / 2, H / 2); reset(ACCH.x); ACCH.x.fillStyle = '#000'; ACCH.x.fillRect(0, 0, W / 2, H / 2); }
function accOut(X) { reset(ACCH.x); reset(X); X.globalCompositeOperation = 'copy'; X.drawImage(ACCH.c, 0, 0, W, H); reset(X); }
// directional blur: n copies of the frame spread over (dx, dy) px, centred; running mean at half resolution (a whip is a smear)
function dirBlur(X, dx, dy, n) {
  const hw = W / 2, hh = H / 2, M = Math.ceil(Math.hypot(dx, dy) / 4) + 4, P = halfPadded(X, M);
  accReady();
  for (let i = 0; i < n; i++) {
    const f = n > 1 ? i / (n - 1) - 0.5 : 0; ACCH.x.globalAlpha = 1 / (i + 1);
    ACCH.x.drawImage(P.c, M - dx * f / 2, M - dy * f / 2, hw, hh, 0, 0, hw, hh);
  }
  accOut(X);
}
// zoom blur: copies scaled about the centre, always >= 1 (no black rim); k = the largest relative scale
function zoomBlur(X, k, n) {
  const hw = W / 2, hh = H / 2, P = halfPadded(X, 2); accReady();
  for (let i = 0; i < n; i++) {
    const s = 1 + k * (n > 1 ? i / (n - 1) : 0); ACCH.x.globalAlpha = 1 / (i + 1);
    ACCH.x.drawImage(P.c, 2, 2, hw, hh, hw / 2 - hw / 2 * s, hh / 2 - hh / 2 * s, hw * s, hh * s);
  }
  accOut(X);
}
// RGB split: R shifted +(sx, sy) and scaled 1 + k, B the opposite, G untouched (k·half-diagonal = the corner shift in px)
function rgbSplit(X, sx, sy, k) {
  if (Math.abs(sx) + Math.abs(sy) + Math.abs(k) * 1000 < 0.02) return;
  const S1 = snapFrame(X), T = TMP;
  reset(X); X.fillStyle = '#000'; X.fillRect(0, 0, W, H);
  const chans = [['#FF0000', sx, sy, 1 + k], ['#00FF00', 0, 0, 1], ['#0000FF', -sx, -sy, 1 - k]];
  for (const [col, ox, oy, sc] of chans) {
    reset(T.x); T.x.globalCompositeOperation = 'copy'; T.x.drawImage(S1.c, 0, 0);
    T.x.globalCompositeOperation = 'multiply'; T.x.fillStyle = col; T.x.fillRect(0, 0, W, H); reset(T.x);
    X.globalCompositeOperation = 'lighter';
    if (sc === 1) X.drawImage(T.c, ox, oy); else X.drawImage(T.c, W / 2 - W / 2 * sc + ox, H / 2 - H / 2 * sc + oy, W * sc, H * sc);
  }
  reset(X);
}
function scanlines(X, w) {                                    // vertical grille: period px, ±amp luminance, multiply
  const per = Math.max(2, Math.round(fin(w.period, 6))), key = per + '|' + fin(w.amp, 0.05);
  if (!SCP || SCP.key !== key) {
    const c = canvas(per, 1), cx = c.getContext('2d'), prof = [1.0, 0.97, 0.93, 0.92, 0.95, 0.99], a = fin(w.amp, 0.05) / 0.05;
    for (let i = 0; i < per; i++) { const v = Math.round(255 * (1 - (1 - prof[Math.floor(i * 6 / per)]) * a)); cx.fillStyle = `rgb(${v},${v},${v})`; cx.fillRect(i, 0, 1, 1); }
    SCP = { key, pat: X.createPattern(c, 'repeat') };
  }
  reset(X); X.globalCompositeOperation = 'multiply'; X.fillStyle = SCP.pat; X.fillRect(0, 0, W, H); reset(X);
}
function vignette(X, w) {
  const key = fin(w.corner, 0.5) + '|' + fin(w.start, 0.45) + '|' + fin(w.lift, 0);
  if (!VGC || VGC.key !== key) {
    const c = canvas(480, 270), g = c.getContext('2d'), cx = 240, cy = 135, rmax = Math.hypot(cx, cy), a = fin(w.corner, 0.5), s0 = fin(w.start, 0.45);
    const gr = g.createRadialGradient(cx, cy, rmax * s0, cx, cy, rmax);
    for (let i = 0; i <= 8; i++) { const p = i / 8, e = p * p * (3 - 2 * p); gr.addColorStop(p, `rgba(0,0,0,${(a * e).toFixed(4)})`); }
    g.fillStyle = gr; g.fillRect(0, 0, 480, 270);
    VGC = { key, c };
  }
  reset(X); X.drawImage(VGC.c, 0, 0, W, H);
  if (fin(w.lift, 0) > 0.001) {                             // a faint lift in the centre (the reference's centre is a little brighter)
    const g = X.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, W * 0.45); g.addColorStop(0, `rgba(255,255,255,${(w.lift * 0.5).toFixed(3)})`); g.addColorStop(1, 'rgba(255,255,255,0)');
    X.globalCompositeOperation = 'soft-light'; X.fillStyle = g; X.fillRect(0, 0, W, H);
  }
  reset(X);
}
function edgeSoft(X, w) {                                   // blur toward the frame border: a blurred half-res copy under a radial matte
  const px = fin(w.px, 3), hw = W / 2, hh = H / 2, P = halfPadded(X, 6);
  if (!ACCH) ACCH = c2(hw, hh);
  reset(ACCH.x); ACCH.x.globalCompositeOperation = 'copy'; ACCH.x.filter = `blur(${(px / 2).toFixed(2)}px)`;
  ACCH.x.drawImage(P.c, 6, 6, hw, hh, 0, 0, hw, hh); reset(ACCH.x);
  ACCH.x.globalCompositeOperation = 'destination-in';
  const g = ACCH.x.createRadialGradient(hw / 2, hh / 2, Math.min(hw, hh) * 0.42, hw / 2, hh / 2, Math.hypot(hw, hh) * 0.5);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(0,0,0,${fin(w.amount, 1)})`); ACCH.x.fillStyle = g; ACCH.x.fillRect(0, 0, hw, hh); reset(ACCH.x);
  reset(X); X.drawImage(ACCH.c, 0, 0, W, H); reset(X);
}
// ── the whip: blur + RGB split from the camera's real screen velocity at the pose time ─────────────────────────────
function whipPass(X, tp, w) {
  const pre = tp < w.cut - 1e-6, lo = pre ? w.t0 : w.cut, hi = pre ? w.cut - 1e-3 : w.t1;
  const v = velAt(w.ref || [0, 0], tp, lo, hi), speed = Math.hypot(v[0], v[1]);
  if (w.kind === 'zoom') {
    const k = Math.min(0.5, Math.abs(v[2]) * fin(w.shutter, 0.075) * fin(w.gain, 1));   // relative scale change per exposure
    if (k > 0.004) zoomBlur(X, k, Math.max(3, Math.min(12, Math.ceil(k * 160))));
    return;
  }
  // blur length ~ speed^2.4 (the reference stays sharp below ~800 px/s and smears hard above ~1400): L = ref px at vref px/s
  const L = Math.min(fin(w.max, 260), fin(w.gain, 1) * fin(w.blur_ref, 100) * Math.pow(speed / fin(w.vref, 1400), fin(w.blur_pow, 2.4)));   // slow frames stay sharp
  if (L < 1.5) return;
  const n = Math.max(3, Math.min(30, Math.ceil(L / 3.2))), ux = v[0] / speed, uy = v[1] / speed;
  dirBlur(X, ux * L, uy * L, n);
  const rg = w.rgb || [4, 10], r = mix(fin(rg[0], 4), fin(rg[1], 10), ease('smooth', cl(L / 140))) * Math.min(1, L / 24);
  if (r > 0.3) rgbSplit(X, ux * r, uy * r, 0);
}
function finish(tp, X) {
  if (!X) return;
  const wh = CW.whips.length ? inWin(CW.whips, tp) : null;
  if (wh) whipPass(X, tp, wh);
  const ch = inWin(CW.chroma, tp);
  if (ch && fin(ch.px, 0) > 0.05) rgbSplit(X, 0, 0, fin(ch.px, 5) / Math.hypot(W / 2, H / 2));
  const so = inWin(CW.soft, tp); if (so) edgeSoft(X, so);
  const sc = inWin(CW.scan, tp); if (sc && fin(sc.amp, 0.05) > 0.001) scanlines(X, sc);
  const vg = inWin(CW.vig, tp); if (vg && fin(vg.corner, 0.5) > 0.001) vignette(X, vg);
}
if (XC.HOOK) {                                               // core ≥ 06:45: time / pre / post hooks (CORE_REQUESTS.md)
  XC.HOOK.time.push(t => cwOn() ? stepTime(t) : t);
  XC.HOOK.post.push((t, X) => { if (cwOn()) finish(t, X); });
} else {                                                     // an older core: wrap the two entry points (pass-through without intel nodes)
  const _frame = XC.frame, _measure = XC.measure;
  const vis = () => { const c = document.querySelector('#scene canvas.full') || document.querySelector('canvas.full'); return c ? c.getContext('2d') : null; };
  XC.frame = function (t) {
    t = Math.max(0, +t || 0); if (!cwOn()) return _frame(t);
    const tp = stepTime(t), r = _frame(tp);
    return r && r.then ? r.then(() => finish(tp, vis())) : (finish(tp, vis()), r);
  };
  XC.measure = function (t) { const t0 = performance.now(), r = XC.frame(t); const d = () => { const x = vis(); if (x) x.getImageData(0, 0, 1, 1); return performance.now() - t0; }; return r && r.then ? r.then(d) : d(); };
}

// ── the finish skills + the shot camera ────────────────────────────────────────────────────────────────────────────
const norm2 = d => { const l = Math.hypot(d[0], d[1]) || 1; return [d[0] / l, d[1] / l]; };
const reg = (E, fn) => { if (!E.sandbox) fn(); };            // XC.selftest() expands skills in a sandbox: never register state there

SK.posterize_motion = {
  family: 'frame', dur: 0, inputs: ['timeline'],
  doc: 'The pose clock of the createwadnan look: every animated pose is held (15 poses/s = 2 frames each, 12 = the 3-2-3-2 of "on twos"). Camera, layers and typing step together; per-frame texture is evaluated at the true time. Node times snap to the pose grid.',
  params: { fps: 15, until: null },
  example: { skill: 'posterize_motion', t: 0, fps: 12 },
  expand(n, E) { reg(E, () => part('step', { t0: n.t, t1: n.until != null ? +n.until : Infinity, fps: n.fps })); return {}; },
};
SK.vertical_scanlines = {
  family: 'grade', dur: 0, inputs: ['frame'],
  doc: 'Fine vertical grille over the whole picture (period 6 px, ±5 % luminance, multiply, static in screen space): the paper / case-file texture of r03-r05.',
  params: { period: 6, amplitude: 0.05, until: null },
  example: { skill: 'vertical_scanlines', t: 0 },
  expand(n, E) { reg(E, () => part('scan', { t0: n.t, t1: n.until != null ? +n.until : Infinity, period: n.period, amp: n.amplitude })); return {}; },
};
SK.edge_chroma_vignette = {
  family: 'grade', dur: 0, inputs: ['frame'],
  doc: 'Dark intelligence-file finish: radial RGB split that is zero in the centre and reaches a few pixels at the frame edges, a heavy vignette, optional blur toward the border.',
  params: { chroma_px: 5, vignette: 0.5, vignette_start: 0.45, lift: 0, soft_px: 0, until: null },
  example: { skill: 'edge_chroma_vignette', t: 0, chroma_px: 6, vignette: 0.55 },
  expand(n, E) {
    reg(E, () => { const t1 = n.until != null ? +n.until : Infinity;
      if (n.chroma_px > 0) part('chroma', { t0: n.t, t1, px: n.chroma_px });
      if (n.vignette > 0) part('vig', { t0: n.t, t1, corner: n.vignette, start: n.vignette_start, lift: n.lift });
      if (n.soft_px > 0) part('soft', { t0: n.t, t1, px: n.soft_px }); });
    return {};
  },
};
SK.createwadnan_finish = {
  family: 'grade', dur: 0, inputs: [],
  doc: 'ONE node = the whole createwadnan finish for a film: pose clock (fps), optional vertical grille, edge chromatic aberration, vignette, edge softness. Spec: "shutter": 1, "motion_blur": false (the whip blur is the pack\'s).',
  params: { fps: 15, scan: 0, scan_period: 6, chroma_px: 5, vignette: 0.5, vignette_start: 0.45, lift: 0, soft_px: 0, until: null },
  example: { skill: 'createwadnan_finish', t: 0, fps: 12, scan: 0.05, chroma_px: 4 },
  expand(n, E) {
    reg(E, () => { const t1 = n.until != null ? +n.until : Infinity;
      if (n.fps > 0) part('step', { t0: n.t, t1, fps: n.fps });
      if (n.scan > 0) part('scan', { t0: n.t, t1, period: n.scan_period, amp: n.scan });
      if (n.chroma_px > 0) part('chroma', { t0: n.t, t1, px: n.chroma_px });
      if (n.vignette > 0) part('vig', { t0: n.t, t1, corner: n.vignette, start: n.vignette_start, lift: n.lift });
      if (n.soft_px > 0) part('soft', { t0: n.t, t1, px: n.soft_px }); });
    return {};
  },
};

// A shot's camera (screen-space offsets sx/sy: a tilt/pan has no parallax; x/y/zoom frame the world). Content offset c(s) at local
// time s: entry (a fast part + a long exponential tail, displaced BEHIND its direction of travel), a constant drift, and an
// accelerating exit (dist·r^power over the last `ramp` seconds). Emitted as 60 Hz linear keys; the first key is a hold-cut.
function shotOffset(n, s, T) {
  let ox = 0, oy = 0;
  const e = n.entry;
  if (e && e.dist) {
    const d = norm2(e.dir || [0, 1]), f = fin(e.fast, 0), tf = Math.max(1e-3, fin(e.tau_fast, 0.06));
    // two profiles: exponential (tau) or a power-law ease-out (T, p: dist·(1 - s/T)^p, the reference's long tail); `fast` = a short extra whip part
    const a = e.T ? (1 - f) * Math.pow(cl(1 - s / e.T), fin(e.p, 2)) + f * Math.exp(-s / tf)
      : (1 - f) * Math.exp(-s / Math.max(1e-3, fin(e.tau, 0.5))) + f * Math.exp(-s / tf);
    ox -= d[0] * e.dist * a; oy -= d[1] * e.dist * a;
  }
  const dr = n.drift; if (dr) { ox += fin(dr[0], 0) * s; oy += fin(dr[1], 0) * s; }
  const x = n.exit;
  if (x && x.dist) { const r = cl((s - (T - fin(x.ramp, 0.5))) / Math.max(1e-3, fin(x.ramp, 0.5))), d = norm2(x.dir || [0, 1]), q = Math.pow(r, fin(x.power, 3));
    ox += d[0] * x.dist * q; oy += d[1] * x.dist * q; }
  return [ox, oy];
}
// zoom (optical) over a shot as a log-scale profile: an entry part (1 - e^(-s/tau)), a creep (linear) and an accelerating exit (r^power)
function zoomAt(n, s, T) {
  const zr = n.zoom_ramp; if (!zr) return n.zoom;
  const ramp = Math.min(T * 0.9, fin(zr.exit_ramp, 0.55)), T0 = Math.max(0.05, T - ramp), tau = Math.max(1e-3, fin(zr.entry_tau, 0.3)), e = fin(zr.entry, 0.35), c = fin(zr.creep, 0.25), x = fin(zr.exit, 0.4), sum = (e + c + x) || 1;
  let g = e * Math.min(1, (1 - Math.exp(-s / tau)) / (1 - Math.exp(-T0 / tau))) + c * Math.min(1, s / T0);
  if (s > T0) g += x * Math.pow(cl((s - T0) / ramp), fin(zr.power, 3));
  return n.zoom * Math.exp(Math.log(fin(zr.to, n.zoom) / n.zoom) * g / sum);
}
function shotCamera(n, E) {
  const t = snap(n.t), T = n.dur, tk = (n.cut !== false && t > 0) ? t - 1e-4 : t, cam = [], N = Math.max(2, Math.round(T * 60)), pans = n.pans || [];
  for (let i = 0; i <= N; i++) {
    const s = T * i / N, o = shotOffset(n, s, T);
    const k = { t: i === 0 ? tk : t + s, sx: fin(n.sx, 0) + o[0], sy: fin(n.sy, 0) + o[1], ease: i === 0 ? (n.cut !== false ? 'hold' : 'smooth') : 'linear' };
    if (i === 0) Object.assign(k, { x: n.x, y: n.y, zoom: n.zoom, rot: fin(n.rot, 0), d: 0 });
    if (pans.length) { let px = 0, py = 0; for (const pn of pans) { const q = ease(pn.ease || 'smooth', cl((s - pn.t0) / Math.max(1e-3, pn.dur))); px += fin(pn.dx, 0) * q; py += fin(pn.dy, 0) * q; } k.x = n.x + px; k.y = n.y + py; }
    if (n.zoom_ramp) k.zoom = zoomAt(n, s, T);
    cam.push(k);
  }
  if (!E.sandbox && n.whip !== false) {
    const sh = fin(n.shutter, 0.075), base = { gain: fin(n.whip_gain, 1), shutter: sh, rgb: n.rgb || [4, 10], ref: [n.x, n.y], kind: 'dir', max: fin(n.whip_max, 260), blur_ref: fin(n.blur_ref, 100), vref: fin(n.vref, 1400), blur_pow: fin(n.blur_pow, 2.4) };
    if (n.entry && n.entry.dist && n.cut !== false) part('whips', Object.assign({ t0: t, t1: t + fin(n.whip_post, 0.5), cut: t }, base));
    if (n.exit && n.exit.dist) part('whips', Object.assign({ t0: t + T - fin(n.exit.ramp, 0.5), t1: t + T, cut: t + T }, base));
    if (n.zoom_ramp && n.zoom_whip !== false) part('whips', Object.assign({}, base, { t0: t + T - fin(n.zoom_ramp.exit_ramp, 0.55), t1: t + T, cut: t + T, kind: 'zoom', gain: fin(n.zoom_gain, 1.2) }));
    for (const w of n.whips || []) part('whips', Object.assign({}, base, { t0: t + w.t0, t1: t + w.t1, cut: t + w.t0, gain: fin(w.gain, base.gain), kind: w.kind || 'dir' }));
  }
  return cam;
}
const SHOT_PARAMS = { x: 0, y: 0, zoom: 1, sx: 0, sy: 0, rot: 0, zoom_ramp: null, pans: [], whips: [], entry: { dir: [0, 1], dist: 450, T: 1.8, p: 2.16, fast: 0.25, tau_fast: 0.07 }, drift: [0, 0],
  exit: { dir: [0, 1], dist: 0, ramp: 0.5, power: 3 }, cut: true, whip: true, whip_gain: 1, whip_post: 0.5, whip_max: 260, shutter: 0.075, blur_ref: 100, vref: 1400, blur_pow: 2.4, rgb: [4, 10] };
SK.speed_ramp_camera = {
  family: 'camera', dur: 2.3, inputs: ['shot:duration', 'vec:entry_dir', 'vec:exit_dir'],
  doc: 'One shot\'s camera, never still: a fast entry that decays (ease-out expo feel), a slow constant drift, and an exit that accelerates into the next cut (cubic). The first frame is a hard cut; whips register their own blur from the real screen velocity. Frame fraction (x,y) = the world point at the screen centre; entry/exit dist in screen px.',
  params: clone(SHOT_PARAMS),
  example: { skill: 'speed_ramp_camera', t: 0, dur: 2.3, drift: [-48, 0], exit: { dir: [0, 1], dist: 280 } },
  expand(n, E) { return { camera: shotCamera(n, E) }; },
};
SK.ix_punch_in_cut = {
  family: 'transition', dur: 1.75, inputs: ['world:same', 'point:hero'],
  doc: 'A hard cut from a wide view of a 2D world to the SAME world 1.6-2x closer on one element, arriving already moving (entry velocity decays) — the second beat on a layout. x,y = the world point that sits at the screen centre.',
  params: Object.assign(clone(SHOT_PARAMS), { zoom: 2, entry: { dir: [1, 0.4], dist: 250, tau: 0.3, fast: 0, tau_fast: 0.06 }, drift: [-12, 0] }),
  example: { skill: 'ix_punch_in_cut', t: 2.2667, dur: 1.75, x: -300, y: 80, zoom: 2 },
  expand(n, E) { return { camera: shotCamera(n, E), sfx: [{ t: n.t, sound: 'swoosh', db: -16 }] }; },
};
SK.whip_blur_cut = {
  family: 'transition', dur: 0.8, inputs: ['shot:A', 'shot:B', 'vec:direction'],
  doc: 'Shot A accelerates into a smeared directional blur with RGB split, hard cut on the fastest frame, shot B arrives moving the same way and settles. Blur and split are read from the camera\'s own screen velocity (use with speed_ramp_camera nodes that carry whip:false, or alone around any fast camera move); t = the cut.',
  params: { pre: 0.5, post: 0.5, gain: 1, shutter: 0.075, blur_ref: 100, vref: 1400, blur_pow: 2.4, rgb: [4, 10], ref: [0, 0], kind: 'dir', max: 260, sound: true },
  example: { skill: 'whip_blur_cut', t: 4.0667 },
  expand(n, E) {
    reg(E, () => { const base = { gain: n.gain, shutter: n.shutter, blur_ref: n.blur_ref, vref: n.vref, blur_pow: n.blur_pow, rgb: n.rgb, ref: n.ref, kind: n.kind, max: n.max, cut: snap(n.t) };
      part('whips', Object.assign({ t0: snap(n.t) - n.pre, t1: snap(n.t) }, base)); part('whips', Object.assign({ t0: snap(n.t), t1: snap(n.t) + n.post }, base)); });
    return { sfx: n.sound ? [{ t: +(n.t - 0.3).toFixed(3), sound: 'riser', db: -14 }, { t: n.t, sound: 'whoosh_deep', db: -12 }] : [] };
  },
};

// ══ r02 · WORLD 1: the map, the plane on its lime trail, the dossier card, the pin, the neon badge ══════════════════════
// ── generators (drawn once; the layer's w × h world px map onto pw × ph) ────────────────────────────────────────────
GEN.ix_trail = (p, pw, ph) => {                           // a straight glowing line P0 → P1 (box px), alpha ramp along it
  const c = canvas(pw, ph), x = c.getContext('2d'), R = pw / fin(p.w, 800), P = p.pts || [[0, 0], [p.w, p.h]];
  const col = rgb(p.color || '#D4F01E'), a0 = fin(p.alpha0, 0.6), a1 = fin(p.alpha1, 1);
  const g = x.createLinearGradient(P[0][0] * R, P[0][1] * R, P[1][0] * R, P[1][1] * R);
  g.addColorStop(0, `rgba(${col[0]},${col[1]},${col[2]},${a0})`); g.addColorStop(1, `rgba(${col[0]},${col[1]},${col[2]},${a1})`);
  x.lineCap = 'round';
  x.shadowColor = rgba(p.color || '#D4F01E', 0.95); x.shadowBlur = fin(p.glow_px, 12) * R; x.strokeStyle = g; x.lineWidth = fin(p.px, 4) * R;
  x.beginPath(); x.moveTo(P[0][0] * R, P[0][1] * R); x.lineTo(P[1][0] * R, P[1][1] * R); x.stroke(); x.stroke();     // two passes: a stronger glow
  x.shadowBlur = 0; x.shadowColor = 'transparent'; x.strokeStyle = rgba(p.core || '#F6FFB0', 0.9); x.lineWidth = fin(p.core_px, 1.6) * R;
  x.beginPath(); x.moveTo(P[0][0] * R, P[0][1] * R); x.lineTo(P[1][0] * R, P[1][1] * R); x.stroke();
  return c;
};
GEN.ix_neon_poly = (p, pw, ph) => {                       // a regular polygon (7 = the heptagon badge) with a neon outline + outer glow
  const c = canvas(pw, ph), x = c.getContext('2d'), R = pw / fin(p.w, 300), n = Math.round(fin(p.sides, 7)), r = fin(p.r, 70) * R, cx = pw / 2, cy = ph / 2 + fin(p.dy, 0) * R;
  const sxs = fin(p.sx, 1), path = () => { x.beginPath(); for (let i = 0; i < n; i++) { const a = -Math.PI / 2 + i / n * TAU + fin(p.rot, 0) * DEG; i ? x.lineTo(cx + Math.cos(a) * r * sxs, cy + Math.sin(a) * r) : x.moveTo(cx + Math.cos(a) * r * sxs, cy + Math.sin(a) * r); } x.closePath(); };
  path(); x.fillStyle = rgba(p.fill || '#1A0508', fin(p.fill_alpha, 0.85)); x.fill();
  x.lineJoin = 'miter'; x.miterLimit = 3; x.strokeStyle = p.stroke || PAL.neon_red; x.lineWidth = fin(p.stroke_px, 3) * R;
  x.shadowColor = p.glow || PAL.red_glow; x.shadowBlur = fin(p.glow_px, 12) * R;
  for (let k = 0; k < fin(p.glow_passes, 2); k++) { path(); x.stroke(); }
  x.shadowBlur = 0; path(); x.stroke();
  return c;
};
GEN.ix_plate = (p, pw, ph) => {                           // a label plate: dark fill, neon border + glow, caps text
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 120), R = pw / w, h = ph / R, g = fin(p.glow_px, 8) * R, bw = fin(p.stroke_px, 2) * R;
  const pad = g * 1.6, X0 = pad, Y0 = pad, bw_ = pw - 2 * pad, bh_ = ph - 2 * pad;
  x.fillStyle = rgba(p.fill || '#120406', fin(p.fill_alpha, 0.9)); x.fillRect(X0, Y0, bw_, bh_);
  x.strokeStyle = p.stroke || PAL.neon_red; x.lineWidth = bw; x.shadowColor = p.glow || PAL.red_glow; x.shadowBlur = g;
  x.strokeRect(X0, Y0, bw_, bh_); x.shadowBlur = 0; x.strokeRect(X0, Y0, bw_, bh_);
  x.fillStyle = p.color || PAL.white; x.textAlign = 'center'; x.textBaseline = 'middle'; x.font = fontCss(p.font || 'InterVar', p.weight || 400, fin(p.size, 20) * R);
  x.letterSpacing = `${fin(p.track, 0) * R}px`; x.fillText(String(p.text || '').toUpperCase(), pw / 2 + fin(p.track, 0) * R / 2, ph / 2 + fin(p.text_dy, 0.5) * R);
  return c;
};
GEN.ix_pin = (p, pw, ph) => {                             // map pin: white disc, red ring, soft drop shadow
  const c = canvas(pw, ph), x = c.getContext('2d'), R = pw / fin(p.w, 60), cx = pw / 2, cy = ph / 2, r = fin(p.r, 13) * R, ring = fin(p.ring_px, 4) * R;
  x.shadowColor = 'rgba(0,0,0,0.55)'; x.shadowBlur = 7 * R; x.shadowOffsetY = 2 * R;
  x.fillStyle = p.ring || '#C8141E'; x.beginPath(); x.arc(cx, cy, r + ring, 0, TAU); x.fill();
  x.shadowBlur = 0; x.shadowOffsetY = 0; x.fillStyle = p.disc || '#EDEDE9'; x.beginPath(); x.arc(cx, cy, r, 0, TAU); x.fill();
  const hl = x.createRadialGradient(cx - r * 0.3, cy - r * 0.35, 0, cx, cy, r); hl.addColorStop(0, 'rgba(255,255,255,0.55)'); hl.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = hl; x.beginPath(); x.arc(cx, cy, r, 0, TAU); x.fill();
  return c;
};

// ── small builders ─────────────────────────────────────────────────────────────────────────────────────────────────
const tpose = (t, fps) => fps ? snapFps(t, fps) : t;
// typed text: one text layer per line, lines typed one after another (cps, gap) — returns {layers, end, chars: [times]} (times for the mixer)
function typedLines(id, lines, o) {
  const L = [], times = []; let ts = o.t0;
  lines.forEach((s, i) => {
    const per = 1 / o.cps, nsp = String(s).replace(/ /g, '').length;
    L.push({ id: `${id}_l${i}`, kind: 'text', text: s, font: o.font, weight: o.weight, size: o.size, color: o.color, align: 'left', anchor: [0, 0], x: o.x, y: o.y + i * o.size * o.pitch,
      z: 1, in: ts, dof: false, order: o.order, tags: o.tags || ['text'], opacity: undefined, tracking: o.tracking || 0, shadow: o.shadow, glow: o.glow,
      reveal: { mode: 'typewriter', t0: ts, per, cursor: false } });
    for (let k = 0; k < nsp; k++) times.push(ts + k * per);
    ts += nsp * per + (o.gap || 0);
  });
  return { layers: L, end: ts, times };
}

SK.bullet_type = {
  family: 'text', dur: 2.2, inputs: ['text:bullets[]'],
  doc: 'Dash-prefixed bullet lines appear character by character, one line after the other, no cursor (22 chars/s): identity, nationality, status.',
  params: { lines: ['Korean Air 858', 'Boeing 707', '115 on board', '29 Nov 1987'], prefix: '- ', cps: 22, gap: 0.067, x: 0, y: 0, size: 22, pitch: 1.6, font: 'InterVar', weight: 400, color: '#111111', order: 5, z: 1 },
  example: { skill: 'bullet_type', t: 0.25, x: -200, y: -40 },
  expand(n, E) {
    const r = typedLines(n.id, n.lines.map(s => n.prefix + s), { t0: snap(n.t), cps: n.cps, gap: n.gap, x: n.x, y: n.y, size: n.size, pitch: n.pitch, font: n.font, weight: n.weight, color: n.color, order: n.order });
    return { layers: r.layers, sfx: [{ t: n.t, sound: 'typing', db: -24, dur: +(r.end - n.t).toFixed(2) }] };
  },
};

SK.neon_emblem_badge = {
  family: 'frame', dur: 0.3, inputs: ['png:emblem', 'text:label'],
  doc: 'An emblem (flag, agency seal, or a big number) inside a red neon heptagon with an outer glow, a dark label plate with white caps under it; it switches on with a stepped flicker (on-off-on), no scale.',
  params: { x: 0, y: 0, r: 70, sx: 1, sides: 7, emblem: null, emblem_k: 1.0, number: null, number_size: 96, number_font: 'Anton', label: 'KAL', label_size: 19, label_track: 0.25, label_dy: 1.38,
    stroke: '#D0141E', stroke_px: 3, glow_px: 12, fill: '#1A0508', flicker: [1, 0, 1], order: 8, hold: null, fps: 0, z: 1 },
  example: { skill: 'neon_emblem_badge', t: 1.2, x: 300, y: 200, number: '115', label: 'ON BOARD' },
  expand(n, E) {
    const fps = n.fps || (CW.step[0] ? CW.step[0].fps : 15), t = tpose(n.t, fps), p = 1 / fps, L = [], pad = n.glow_px * 2.4 + n.stroke_px * 2, out = n.hold != null ? t + n.hold : undefined;
    const fl = [[t - 1e-3, 0, 'hold']]; n.flicker.forEach((v, i) => fl.push([t + i * p, v, 'hold']));
    const mk = (o, id) => Object.assign({ id: `${n.id}_${id}`, z: n.z, x: n.x, y: n.y, in: t - 0.05, out, dof: false, order: n.order, tags: ['fx', 'badge'], keys: { op: fl } }, o);
    L.push(mk({ kind: 'procedural', gen: 'ix_neon_poly', w: 2 * (n.r * n.sx + pad), h: 2 * (n.r + pad), r: n.r, sx: n.sx, sides: n.sides, stroke: n.stroke, stroke_px: n.stroke_px, glow_px: n.glow_px, fill: n.fill }, 'poly'));
    if (n.emblem && E.img(n.emblem)) L.push(mk({ kind: 'image', src: n.emblem, h: n.r * n.emblem_k, tags: ['fx', 'badge'] }, 'emblem'));
    if (n.number != null) L.push(mk({ kind: 'text', text: String(n.number), font: n.number_font, weight: 400, size: n.number_size, color: '#F4F4F2', align: 'center', anchor: [0.5, 0.5], y: n.y + n.r * 0.02,
      glow: { color: '#FF2030', px: 14, alpha: 0.5 }, tags: ['fx', 'badge'] }, 'num'));
    if (n.label) { const lw = Math.max(60, textW(String(n.label).toUpperCase(), 'InterVar', 400, n.label_size, n.label_size * n.label_track) + 24), lh = n.label_size * 1.45, gp = 8 * 1.6;
      L.push(mk({ kind: 'procedural', gen: 'ix_plate', y: n.y + n.r * n.label_dy, w: lw + gp * 2, h: lh + gp * 2, text: n.label, size: n.label_size, track: n.label_size * n.label_track, glow_px: 8, stroke: n.stroke, tags: ['fx', 'badge'] }, 'label')); }
    return { layers: L, sfx: [{ t: showT(t, fps), sound: 'neon_buzz', db: -14 }] };
  },
};

SK.map_pin_callout = {
  family: 'map', dur: 1.0, inputs: ['point:pin', 'badge:neon_emblem_badge'],
  doc: 'A white disc with a red ring pops onto the map (4 poses, overshoot), then a thin white elbow line draws down and then sideways to where an emblem badge flickers on.',
  params: { x: 0, y: 0, r: 13, ring_px: 4, leg1: 76, leg2: 100, dir: 1, line_px: 3, color: '#F4F4F0', pop: 0.15, leg1_s: 0.125, hold_s: 0.083, leg2_s: 0.375, order: 7, z: 1 },
  example: { skill: 'map_pin_callout', t: 0.4, x: 100, y: 120 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 15, t = tpose(n.t, fps), L = [], tl = t + n.pop;
    L.push({ id: n.id + '_pin', kind: 'procedural', gen: 'ix_pin', w: 4 * (n.r + n.ring_px) + 20, h: 4 * (n.r + n.ring_px) + 20, r: n.r, ring_px: n.ring_px, x: n.x, y: n.y, z: n.z, in: t, dof: false, order: n.order, tags: ['fx', 'pin'],
      keys: { scale: [[t - 1e-3, 0.001, 'hold'], [t, 0.001], [t + n.pop, 1, 'outBack']] } });
    const Lt = n.leg1 + n.leg2, p1 = n.leg1 / Lt, t1 = tl + n.leg1_s, t2 = t1 + n.hold_s, t3 = t2 + n.leg2_s, a = n.r + n.ring_px * 0.8;
    L.push({ id: n.id + '_line', kind: 'line', pts: [[0, 0], [0, n.leg1], [n.dir * n.leg2, n.leg1]], stroke: n.color, lw: n.line_px, anchor: [0, 0], x: n.x, y: n.y + a, z: n.z, in: tl, dof: false, order: n.order - 0.5, w: 4, h: 0,
      keys: { progress: [[tl - 1e-3, 0, 'hold'], [tl, 0], [t1, p1, 'linear'], [t2, p1, 'linear'], [t3, 1, 'linear']] }, tags: ['fx', 'leader'] });
    return { layers: L, sfx: [{ t: showT(t, fps), sound: 'pin_push', db: -12 }] };
  },
};

SK.map_flight_path = {
  family: 'map', dur: 4.3, inputs: ['map:plate (opaque, covers the camera path)', 'map:highlight_country (alpha PNG, same box)', 'point:origin', 'point:destination', 'png:plane_cutout'],
  doc: 'A dark charcoal-olive map with dashed borders and one country filled olive-lime; a white airliner cut-out flies in along a straight line from off-frame, leaving a glowing lime trail, and parks over the destination (it arrives in ~0.5 s, then creeps) while a red radial hot-spot glows there. World px coordinates (frame centre = 0,0); the plate box = [cx, cy, w, h].',
  params: { plate: 'plate', fill: 'hi', box: [0, 162, 3264, 2376], plane: 'plane', plane_w: 225, from: [-1000, -330], to: [-181, 161], arrive_tau: 0.17, creep: 20, rot: null,
    hotspot: '#B4141E', hotspot_r: 300, hotspot_alpha: 0.28, hot_at: null, trail: '#D4F01E', trail_px: 4, glow_px: 12, end: null, plate_color: '#171813', z: 1 },
  example: { skill: 'map_flight_path', t: 0, to: [-181, 161] },
  expand(n, E) {
    const t0 = snap(n.t), te = n.end != null ? +n.end : null, out = te != null ? te : undefined, L = [], b = n.box, id = n.id;
    const base = { z: n.z, in: t0, out, dof: false, x: b[0], y: b[1], w: b[2], h: b[3] };
    L.push(E.img(n.plate) ? Object.assign({ id: id + '_plate', kind: 'image', src: n.plate, order: 0, tags: ['plate', 'map'] }, base)
      : Object.assign({ id: id + '_plate', kind: 'procedural', gen: 'gradient', colors: [n.plate_color, '#0D0E06'], order: 0, tags: ['plate', 'map'], opaque: true }, base));
    if (n.fill && E.img(n.fill)) L.push(Object.assign({ id: id + '_fill', kind: 'image', src: n.fill, order: 1, tags: ['map', 'fill'] }, base));
    const hot = n.hot_at || n.to;
    L.push({ id: id + '_hot', kind: 'leak', x: hot[0], y: hot[1], r: n.hotspot_r, color: n.hotspot, alpha: n.hotspot_alpha, blend: 'screen', z: n.z, in: t0, out, dof: false, order: 2, tags: ['map', 'fx'] });
    // the trail: one texture of the whole line; a clip that FOLLOWS the plane's screen x shows exactly the part behind it
    const P0 = n.from, P1 = n.to, pad = n.glow_px * 3 + 8, bx0 = Math.min(P0[0], P1[0]) - pad, bx1 = Math.max(P0[0], P1[0]) + pad, by0 = Math.min(P0[1], P1[1]) - pad, by1 = Math.max(P0[1], P1[1]) + pad;
    const life = (te != null ? te : t0 + n.dur) - t0 + 50, ang = n.rot != null ? n.rot : Math.atan2(P1[1] - P0[1], P1[0] - P0[0]) / DEG, ux = Math.cos(ang * DEG), uy = Math.sin(ang * DEG);
    L.push({ id: id + '_trail', kind: 'procedural', gen: 'ix_trail', w: bx1 - bx0, h: by1 - by0, x: (bx0 + bx1) / 2, y: (by0 + by1) / 2, z: n.z, in: t0, out, dof: false, order: 3, tags: ['map', 'fx', 'trail'],
      pts: [[P0[0] - bx0, P0[1] - by0], [P1[0] - bx0, P1[1] - by0]], color: n.trail, px: n.trail_px, glow_px: n.glow_px,
      mask: { type: 'wipe', dir: P1[0] >= P0[0] ? 'right' : 'left', follow: id + '_plane', hard: true, t0, dur: life, ease: 'linear' } });
    if (E.img(n.plane)) {
      const kx = [], ky = [], N = Math.ceil((life) * 30), len = Math.hypot(P1[0] - P0[0], P1[1] - P0[1]), arr = n.arrive_tau * 3;
      for (let i = 0; i <= N; i++) { const s = i / 30, u = Math.min(1, 1 - Math.exp(-s / n.arrive_tau)), cr = n.creep * Math.max(0, s - arr);
        kx.push([t0 + s, P0[0] + (P1[0] - P0[0]) * u + ux * cr, 'linear']); ky.push([t0 + s, P0[1] + (P1[1] - P0[1]) * u + uy * cr, 'linear']); }
      L.push({ id: id + '_plane', kind: 'image', src: n.plane, w: n.plane_w, x: P0[0], y: P0[1], rot: ang, z: n.z, in: t0, out, order: 6, dof: false, tags: ['map', 'plane'],
        shadow: { blur: 10, dx: 8, dy: 12, alpha: 0.4 }, keys: { x: kx, y: ky } });
    }
    return { layers: L, sfx: [{ t: t0, sound: 'radio_squelch', db: -16 }, { t: t0, sound: 'tension_tone', db: -22 }] };
  },
};

SK.dossier_card = {
  family: 'person', dur: 2.4, inputs: ['png:seal', 'photo:headshot', 'text:label', 'text:bullets[4]'],
  doc: 'A thin light-grey frame around a dark maroon card: a seal inside a red neon heptagon with a small label plate, a small photo, and a light-grey panel whose dash-prefixed bullet lines type in. Introduces a person — or an aircraft / ship — as an intelligence target (name, nationality, role, affiliation). It has no entrance of its own: it is already in the world when the whip lands.',
  params: { x: -420, y: 230, w: 499, h: 221, seal: 'seal', photo: 'photo', label: 'KAL', lines: ['Korean Air 858', 'Boeing 707', '115 on board', '29 Nov 1987'], prefix: '- ',
    cps: 26, text_t: 0.25, gap: 0.067, size: 22, pitch: 1.78, frame: '#C8C8C8', fill: '#26080B', fill_alpha: 0.85, panel: '#BBBBBB', ink: '#111111', order: 4, z: 1, emblem_k: 1.0 },
  example: { skill: 'dossier_card', t: 0, x: -420, y: 230 },
  expand(n, E) {
    const t0 = snap(n.t), cx = n.x, cy = n.y, w = n.w, h = n.h, L = [], ch = h * 0.752, ord = n.order, left = cx - w / 2;
    const base = { z: n.z, in: t0, dof: false, tags: ['card', 'person'] };
    L.push(Object.assign({ id: n.id + '_frame', kind: 'rect', w, h, x: cx, y: cy, fill: n.fill, fill_alpha: n.fill_alpha, stroke: n.frame, lw: 3, order: ord }, base));
    const R = 0.164 * w, hx = left + 0.21 * w, hy = cy - 0.042 * h;                // heptagon centre = the seal's centre; the photo overlaps its right side
    const bd = SK.neon_emblem_badge.expand(Object.assign(clone(SK.neon_emblem_badge.params), { id: n.id + '_bd', t: n.t, x: hx, y: hy, r: R, emblem: n.seal,
      emblem_k: n.emblem_k, label: n.label, label_size: 17, label_dy: 1.0, label_track: 0.45, flicker: [1], order: ord + 0.2, glow_px: 9, stroke_px: 3.2 }), E);
    for (const l of bd.layers) { l.tags = ['card', 'person']; L.push(l); }
    const pw_ = 0.233 * w, px_ = left + 0.322 * w + pw_ / 2;
    if (n.photo && E.img(n.photo)) L.push(Object.assign({ id: n.id + '_photo', kind: 'image', src: n.photo, w: pw_, h: ch, x: px_, y: cy, order: ord + 0.3 }, base));
    L.push(Object.assign({ id: n.id + '_photoline', kind: 'rect', w: pw_, h: ch, x: px_, y: cy, stroke: '#0B0B0B', lw: 2, order: ord + 0.35 }, base));
    const pnw = 0.405 * w, pnx = left + 0.555 * w + pnw / 2;
    L.push(Object.assign({ id: n.id + '_panel', kind: 'rect', w: pnw, h: ch, x: pnx, y: cy, fill: n.panel, order: ord + 0.3 }, base));
    const ty = cy - ch / 2 + 0.03 * ch;
    const tl = typedLines(n.id + '_b', n.lines.map(s => n.prefix + s), { t0: snap(n.text_t), cps: n.cps, gap: n.gap, x: pnx - pnw / 2 + 0.07 * pnw, y: ty, size: n.size, pitch: n.pitch, font: 'InterVar', weight: 400, color: n.ink, order: ord + 0.6, tags: ['card', 'text'] });
    for (const l of tl.layers) L.push(l);
    return { layers: L, sfx: [{ t: n.text_t, sound: 'typing', db: -26, dur: +(tl.end - n.text_t).toFixed(2) }] };
  },
};

// ══ r02 · WORLD 2 (the network board) and the black title card ═══════════════════════════════════════════════════════════
GEN.ix_grid = (p, pw, ph) => {                            // grid paper: hand-ruled light lines, edges dissolve softly (a feathered matte)
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 600), R = pw / w, h = ph / R, cell = fin(p.cell, 57) * R, r = U.rng(p.seed || 'grid');
  const col = p.color || '#D8D8D8', al = fin(p.alpha, 0.7), fe = fin(p.feather, 70) * R, jit = fin(p.jitter, 0.9) * R;
  x.strokeStyle = rgba(col, al); x.lineWidth = fin(p.lw, 1.6) * R; x.lineCap = 'round';
  const ox = (fin(p.phase_x, 0.37) % 1) * cell, oy = (fin(p.phase_y, 0.61) % 1) * cell;
  for (let X = ox; X < pw; X += cell) { x.beginPath(); for (let Y = 0; Y <= ph; Y += cell / 3) { const q = X + (r() - 0.5) * jit; Y ? x.lineTo(q, Y) : x.moveTo(q, Y); } x.stroke(); }
  for (let Y = oy; Y < ph; Y += cell) { x.beginPath(); for (let X = 0; X <= pw; X += cell / 3) { const q = Y + (r() - 0.5) * jit; X ? x.lineTo(X, q) : x.moveTo(X, q); } x.stroke(); }
  const m = c2(pw, ph), mx = m.x, fl = p.fade || { l: 1, r: 1, t: 1, b: 1 };
  const l = fl.l ? fe : -fe * 2, r_ = fl.r ? pw - fe : pw + fe * 2, t_ = fl.t ? fe : -fe * 2, b_ = fl.b ? ph - fe : ph + fe * 2;
  mx.filter = `blur(${(fe / 2).toFixed(1)}px)`; mx.fillStyle = '#000'; mx.fillRect(l, t_, r_ - l, b_ - t_); mx.filter = 'none';
  x.globalCompositeOperation = 'destination-in'; x.drawImage(m.c, 0, 0);
  return c;
};
GEN.ix_wedge_glyph = (p, pw, ph) => {                    // a heavy caps glyph with diagonal wedge cuts (the faux-wedge display face of the r02 title)
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 200), R = pw / w, size = fin(p.size, 190) * R, ch = String(p.ch || 'A'), xs = fin(p.xscale, 1);
  x.font = fontCss(p.font || 'Anton', p.weight || 400, size); x.textBaseline = 'alphabetic'; x.letterSpacing = '0px';
  const m = x.measureText(ch), asc = m.actualBoundingBoxAscent, desc = m.actualBoundingBoxDescent, gw = m.width, X0 = (pw / xs - gw) / 2, Y0 = ph / 2 + (asc - desc) / 2;
  x.scale(xs, 1);                                          // the reference face is wider than Anton: a synthetic extension, cuts included
  const g = x.createLinearGradient(X0, 0, X0 + gw, 0); g.addColorStop(0, p.c0 || '#C50001'); g.addColorStop(1, p.c1 || '#D20002');
  x.fillStyle = g; x.fillText(ch, X0, Y0);
  const k = fin(p.cut, 0.15) * (asc + desc), top = Y0 - asc, bot = Y0 + desc, h = hash(ch.charCodeAt(0), 3, 11);
  x.globalCompositeOperation = 'destination-out'; x.fillStyle = '#000';
  x.beginPath(); x.moveTo(X0 - 2, top - 2); x.lineTo(X0 + k * 1.15, top - 2); x.lineTo(X0 - 2, top + k * 1.15); x.closePath(); x.fill();             // top-left chamfer
  x.beginPath(); x.moveTo(X0 + gw + 2, bot + 2); x.lineTo(X0 + gw - k, bot + 2); x.lineTo(X0 + gw + 2, bot - k); x.closePath(); x.fill();                // bottom-right chamfer
  if (fin(p.slash, 1) > 0) { const a = 0.55 + h * 0.5, sy = top + (asc + desc) * (0.35 + h * 0.3);                                                          // one thin diagonal slash
    x.beginPath(); x.moveTo(X0 - 2, sy); x.lineTo(X0 + gw * (0.4 + h * 0.2), sy - gw * a * 0.4); x.lineTo(X0 + gw * (0.4 + h * 0.2), sy - gw * a * 0.4 - 5 * R); x.lineTo(X0 - 2, sy - 5 * R); x.closePath(); x.fill(); }
  return c;
};

SK.network_board = {
  family: 'collage', dur: 3.1, inputs: ['photo:portrait[4]', 'text:paragraph'],
  doc: 'A black board with grid-paper patches in two opposite corners, four small mono portraits (no name labels) in a diamond, a faint lime light leak from the bottom and a few drifting specks. Arrows (hand_arrow_draw) and a typed paragraph (wiki_paragraph_type) are separate nodes. Takes over the world before it (ends its layers at t).',
  params: { tiles: [], pos: [[0.5, 0.3], [0.78, 0.49], [0.62, 0.79], [0.29, 0.65]], tile_w: 0.15, tile_h: 0.33, gray: 0.85, sepia: 0.1, contrast: 1.1, border: '#E0E0E0', border_px: 3,
    grids: [{ u: 0.865, v: 0.16, w: 0.3, h: 0.42, fade: { l: 1, r: 0, t: 0, b: 1 } }, { u: 0.09, v: 0.86, w: 0.3, h: 0.36, fade: { l: 0, r: 1, t: 1, b: 0 } }], cell: 0.03, grid_color: '#DCDCDC', grid_alpha: 0.85,
    leak: '#B6E61E', leak_alpha: 0.3, specks: 14, replace: true, order: 3, end: null },
  example: { skill: 'network_board', t: 4.2667, tiles: [] },
  expand(n, E) {
    const t0 = snap(n.t), L = [], out = n.end != null ? +n.end : undefined, ord = n.order;
    if (n.replace) E.endAll(t0, 0);
    const base = { z: 1, in: t0, out, dof: false };
    n.grids.forEach((g, i) => L.push(Object.assign({ id: `${n.id}_grid${i}`, kind: 'procedural', gen: 'ix_grid', x: WX(g.u), y: WY(g.v), w: g.w * W, h: g.h * H, cell: n.cell * W, color: n.grid_color, alpha: n.grid_alpha,
      fade: g.fade, seed: n.id + i, phase_x: 0.37 + i * 0.3, phase_y: 0.61 - i * 0.2, order: ord, tags: ['board', 'grid'] }, base)));
    if (n.leak) L.push({ id: n.id + '_leak', kind: 'leak', x: 0, y: H * 0.6, r: W * 0.6, color: n.leak, alpha: n.leak_alpha, blend: 'screen', z: 1, in: t0, out, dof: false, order: ord + 0.1, tags: ['board', 'fx'] });
    n.tiles.forEach((tl, i) => {
      const id = typeof tl === 'string' ? tl : tl.src, p = (tl.u !== undefined ? [tl.u, tl.v] : n.pos[i % n.pos.length]);
      if (!E.img(id)) { L.push(Object.assign({ id: `${n.id}_tile${i}`, kind: 'procedural', gen: 'gradient', colors: ['#6a6a66', '#2a2a28'], x: WX(p[0]), y: WY(p[1]), w: n.tile_w * W, h: n.tile_h * H, order: ord + 0.2, tags: ['board', 'tile'] }, base)); return; }
      L.push(Object.assign({ id: `${n.id}_tile${i}`, kind: 'image', src: id, x: WX(p[0]), y: WY(p[1]), w: (tl.w !== undefined ? tl.w : n.tile_w) * W, h: (tl.h !== undefined ? tl.h : n.tile_h) * H, rot: fin(tl.rot, 0),
        crop: tl.crop, focus: tl.focus, grade: { gray: n.gray, sep: n.sepia, c: n.contrast }, border: { px: n.border_px, color: n.border, radius: 0 }, order: ord + 0.2, tags: ['board', 'tile'] }, base));
    });
    if (n.specks) L.push({ id: n.id + '_dust', kind: 'particles', type: 'dust', n: n.specks, colors: ['#B6E61E', '#FFFFFF'], size: [1.6, 3.2], speed: [4, 14], alpha_range: [0.3, 0.8], in: t0, out, order: ord + 0.4, tags: ['board', 'fx'], z: 1, dof: false });
    return { layers: L, sfx: [{ t: t0, sound: 'static_hiss', db: -26 }] };
  },
};

// a hand-drawn arrow: bezier A → B pushed outward (bulge), wobble along the normal, strokes stacked for the glow, an open head at the end
function handPath(A, B, o) {
  const mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2, dx = B[0] - A[0], dy = B[1] - A[1], d = Math.hypot(dx, dy) || 1;
  let nx = -dy / d, ny = dx / d; const cen = o.centroid || [0, 0];
  if ((mx - cen[0]) * nx + (my - cen[1]) * ny < 0) { nx = -nx; ny = -ny; }              // bulge away from the cluster centre
  const cx = mx + nx * o.bulge * d, cy = my + ny * o.bulge * d, N = 64, wob = vnoise(N + 2, o.seed || 'arrow', 6), pts = [];
  for (let i = 0; i <= N; i++) { const t = i / N, a = (1 - t) * (1 - t), b = 2 * (1 - t) * t, c = t * t, w = Math.sin(t * Math.PI) * wob[i] * o.wobble;
    pts.push([a * A[0] + b * cx + c * B[0] + nx * w, a * A[1] + b * cy + c * B[1] + ny * w]); }
  return pts;
}
SK.hand_arrow_draw = {
  family: 'frame', dur: 0.4, inputs: ['point:from', 'point:to'],
  doc: 'A glowing lime curved arrow with an open, hand-drawn head draws itself from one photo to the next (ease-out, ~10 poses), the head snaps on at the end.',
  params: { from: [0, 0], to: [300, 0], bulge: 0.25, centroid: [0, 0], color: '#B6E61E', px: 3.6, glow_px: 9, head: 16, head_deg: 28, wobble: 1.5, draw: 0.333, order: 9, z: 1, end: null },
  example: { skill: 'hand_arrow_draw', t: 4.3, from: [0, -120], to: [380, 60] },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 15, t0 = tpose(n.t, fps), t1 = t0 + n.draw, pts = handPath(n.from, n.to, { bulge: n.bulge, centroid: n.centroid, wobble: n.wobble, seed: n.id }), out = n.end != null ? +n.end : undefined;
    let x0 = 1e9, y0 = 1e9; for (const p of pts) { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); }
    const loc = pts.map(p => [p[0] - x0, p[1] - y0]), E_ = pts[pts.length - 1], P_ = pts[pts.length - 4], an = Math.atan2(E_[1] - P_[1], E_[0] - P_[0]);
    const hd = n.head, h1 = [E_[0] - Math.cos(an - n.head_deg * DEG) * hd - x0, E_[1] - Math.sin(an - n.head_deg * DEG) * hd - y0], h2 = [E_[0] - Math.cos(an + n.head_deg * DEG) * hd * 0.8 - x0, E_[1] - Math.sin(an + n.head_deg * DEG) * hd * 0.8 - y0];
    const L = [], base = { kind: 'line', anchor: [0, 0], x: x0, y: y0, z: n.z, in: t0, out, dof: false, w: 4, h: 0, tags: ['fx', 'arrow'] };
    const strokes = [[n.px + n.glow_px * 1.2, 0.14], [n.px + n.glow_px * 0.5, 0.3], [n.px, 1]];
    strokes.forEach(([lw, a], i) => {
      L.push(Object.assign({ id: `${n.id}_s${i}`, pts: loc, stroke: rgba(n.color, a), lw, order: n.order + i * 0.01, keys: { progress: [[t0 - 1e-3, 0, 'hold'], [t0, 0], [t1, 1, 'outCubic']] } }, base));
      L.push(Object.assign({}, base, { id: `${n.id}_h${i}`, pts: [h1, [E_[0] - x0, E_[1] - y0], h2], stroke: rgba(n.color, a), lw, in: t1, order: n.order + i * 0.01 + 0.005 }));
    });
    return { layers: L, sfx: [{ t: showT(t0, fps), sound: 'marker', db: -20 }] };
  },
};

SK.wiki_paragraph_type = {
  family: 'text', dur: 2.8, inputs: ['text:paragraph'],
  doc: 'A grey serif encyclopedia paragraph, right-aligned and partly cut by the left frame edge, types in line after line (fast: ~100 chars/s) as texture while the VO says something else; slightly soft.',
  params: { text: '', x: 0, y: 0, width: 0.4, size: 33, pitch: 1.25, font: 'Lora', weight: 400, color: '#868686', tracking: -1.3, align: 'right', cps: 100, blur: 0.6, order: 10, z: 1, end: null },
  example: { skill: 'wiki_paragraph_type', t: 4.3, text: 'Korean Air Flight 858 was a scheduled flight from Baghdad to Seoul.', x: -450, y: -400 },
  expand(n, E) {
    const t0 = snap(n.t), maxw = n.width * W, words = String(n.text).split(/\s+/).filter(Boolean), lines = []; let cur = '';
    for (const w of words) { const tt = cur ? cur + ' ' + w : w; if (cur && textW(tt, n.font, n.weight, n.size, n.tracking) > maxw) { lines.push(cur); cur = w; } else cur = tt; }
    if (cur) lines.push(cur);
    const nch = lines.join('').replace(/ /g, '').length, out = n.end != null ? +n.end : undefined;
    return { layers: [{ id: n.id, kind: 'text', lines, font: n.font, weight: n.weight, size: n.size, color: n.color, leading: n.pitch, tracking: n.tracking, align: n.align, anchor: [n.align === 'right' ? 1 : 0, 0],
      x: n.x, y: n.y, z: n.z, in: t0, out, dof: false, blur: n.blur, order: n.order, tags: ['text', 'wiki'], reveal: { mode: 'typewriter', t0, per: 1 / n.cps, cursor: false } }],
      sfx: [{ t: t0, sound: 'typing', db: -22, dur: +(nch / n.cps).toFixed(2) }] };
  },
};

SK.marker_circle_face = {
  family: 'photo', dur: 0.35, inputs: ['photo:tile', 'rect:face'],
  doc: 'A red marker loop is drawn around one face (the person the narration names): it starts at 1 o\'clock, runs counter-clockwise and overshoots its start with a small tail (8 poses, ease-in-out).',
  params: { x: 0, y: 0, rx: 70, ry: 86, tilt: -8, color: '#E0162B', px: 4, glow_px: 3, start_deg: -60, sweep_deg: 380, noise: 0.04, draw: 0.267, order: 11, z: 1, end: null },
  example: { skill: 'marker_circle_face', t: 5.7, x: 0, y: 0 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 15, t0 = tpose(n.t, fps), t1 = t0 + n.draw, pts = [], N = 90, wob = vnoise(N + 2, n.id, 9), tl = n.tilt * DEG, out = n.end != null ? +n.end : undefined;
    for (let i = 0; i <= N; i++) {
      const f = i / N, a = (n.start_deg - f * n.sweep_deg) * DEG, grow = 1 + n.noise * wob[i] + (f > 0.9 ? (f - 0.9) * 0.6 : 0);
      const ex = Math.cos(a) * n.rx * grow, ey = Math.sin(a) * n.ry * grow;
      pts.push([ex * Math.cos(tl) - ey * Math.sin(tl), ex * Math.sin(tl) + ey * Math.cos(tl)]);
    }
    let x0 = 1e9, y0 = 1e9; for (const p of pts) { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); }
    const loc = pts.map(p => [p[0] - x0, p[1] - y0]), base = { kind: 'line', anchor: [0, 0], x: n.x + x0, y: n.y + y0, z: n.z, in: t0, out, dof: false, w: 4, h: 0, pts: loc, tags: ['fx', 'marker'] };
    const keys = { progress: [[t0 - 1e-3, 0, 'hold'], [t0, 0], [t1, 1, 'inOutSine']] };
    return { layers: [Object.assign({ id: n.id + '_g', stroke: rgba(n.color, 0.3), lw: n.px + n.glow_px * 2, order: n.order, keys }, base), Object.assign({ id: n.id, stroke: n.color, lw: n.px, order: n.order + 0.01, keys }, base)],
      sfx: [{ t: showT(t0, fps), sound: 'marker', db: -14 }] };
  },
};

SK.kicker_type = {
  family: 'text', dur: 1.0, inputs: ['text:kicker'],
  doc: 'A small red serif kicker types in letter by letter on pure black (55 ms per letter, no cursor, no camera), centred at its final position — played in SILENCE before the title hit. Ends every earlier layer at cut_at (a hard cut to black).',
  params: { text: 'The Bombing Of', font: 'EB Garamond', weight: 500, size: 73, color: '#C80002', ms_per_char: 55, x: 0, y: -108, tracking: -1.4, cut_at: null, reset_camera: true, order: 12, z: 1, end: null },
  example: { skill: 'kicker_type', t: 7.2667, text: 'The Secret History Of' },
  expand(n, E) {
    const t0 = snap(n.t), cut = n.cut_at != null ? snap(+n.cut_at) : t0;
    if (!E.sandbox) E.endAll(cut, 0);
    return { layers: [{ id: n.id, kind: 'text', text: n.text, font: n.font, weight: n.weight, size: n.size, color: n.color, tracking: n.tracking, align: 'center', anchor: [0.5, 0.5], x: n.x, y: n.y, z: n.z, in: t0, dof: false,
      order: n.order, out: n.end != null ? +n.end : undefined, tags: ['text', 'title', 'kicker'], reveal: { mode: 'typewriter', t0, per: n.ms_per_char / 1000, cursor: false } }],
      camera: n.reset_camera ? [{ t: cut - 1e-4, x: 0, y: 0, zoom: 1, sx: 0, sy: 0, rot: 0, d: 0, ease: 'hold' }] : [], sfx: [] };
  },
};

SK.flicker_letter_title = {
  family: 'intro', dur: 0.95, inputs: ['text:title', 'audio:hit_times'],
  doc: 'A heavy red display word assembles itself letter by letter in random order, each letter flickering dim - off - on (stepped, 2 poses each), each group 0-1 frame after a sub-bass hit. Letters carry the wedge cuts of the reference face (Anton + chamfers). Pass hits[] to lock the letters to your own hit times.',
  params: { text: 'FLIGHT 858', size: 165, xscale: 1.12, font: 'Anton', x: 0, y: 36, tracking: 8, c0: '#C50001', c1: '#D20002', hits: null, window: 0.9, seq: [0.25, 0, 1], seed: 'title', cut: 0.2, slash: 0, order: 13, z: 1, end: null },
  example: { skill: 'flicker_letter_title', t: 8.6, text: 'AL QAEDA' },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 15, t0 = tpose(n.t, fps), p = 1 / fps, chars = [...String(n.text)], widths = chars.map(ch => textW(ch, n.font, 400, n.size, 0) * n.xscale + n.tracking);
    const total = widths.reduce((a, b) => a + b, 0) - n.tracking; let X = -total / 2; const rnd = E.rng(n.seed + n.id), idx = chars.map((c, i) => c === ' ' ? -1 : i).filter(i => i >= 0);
    const order = idx.slice().sort(() => rnd() - 0.5), hits = n.hits && n.hits.length ? n.hits.map(h => tpose(h, fps)) : idx.map((_, k) => tpose(t0 + n.window * (k / idx.length) + rnd() * n.window / idx.length * 0.7, fps));
    const start = {}; order.forEach((ci, k) => { start[ci] = hits[Math.min(hits.length - 1, Math.floor(k * hits.length / order.length))]; });
    const L = [], sfx = [], out = n.end != null ? +n.end : undefined;
    chars.forEach((ch, i) => {
      const cx = X + widths[i] / 2 - n.tracking / 2; X += widths[i]; if (ch === ' ') return;
      const ts = start[i], ops = [[ts - 1e-3, 0, 'hold']]; n.seq.forEach((v, k) => ops.push([ts + k * p, v, 'hold']));
      L.push({ id: `${n.id}_${i}`, kind: 'procedural', gen: 'ix_wedge_glyph', ch, font: n.font, size: n.size, xscale: n.xscale, c0: n.c0, c1: n.c1, cut: n.cut, slash: n.slash, w: n.size * 1.1 * n.xscale, h: n.size * 1.4, x: n.x + cx, y: n.y, z: n.z, in: ts - 0.05, out, dof: false, order: n.order, tags: ['text', 'title'], keys: { op: ops } });
    });
    [...new Set(Object.values(start))].sort((a, b) => a - b).forEach(h => sfx.push({ t: +(h - 1 / 60).toFixed(3), sound: 'sub_drop', db: -12 }));
    return { layers: L, sfx };
  },
};

// ══ r03 · generators: board, polaroid (+ page curl), paper, torn strip, pins, sheet, manila folder ═══════════════════════
// scene fonts: S.fonts = {family: data-URI} (a handwriting face for handwrite_on) is registered before build() — the page waits for
// every face in document.fonts. Safe next to EMBER's identical registration (a family that already exists is skipped).
(function sceneFonts() {
  try {
    if (typeof S === 'undefined' || !S || !S.fonts || typeof FontFace === 'undefined') return;
    for (const fam of Object.keys(S.fonts)) {
      if ([...document.fonts].some(f => f.family.replace(/["']/g, '') === fam)) continue;
      const f = new FontFace(fam, `url(${S.fonts[fam]})`, { weight: '100 900', style: 'normal' });
      document.fonts.add(f); f.load().catch(() => null);
    }
  } catch (e) { /* a missing face falls back to EB Garamond italic */ }
})();
// cover-fit an element into a box with a crop rectangle (fractions) and a focus point
function drawCover(x, el, dx, dy, dw, dh, crop, focus) {
  const nw = el.naturalWidth || el.width, nh = el.naturalHeight || el.height, c = crop || [0, 0, 1, 1];
  const sx = c[0] * nw, sy = c[1] * nh, sw = (c[2] - c[0]) * nw, sh = (c[3] - c[1]) * nh, k = Math.max(dw / sw, dh / sh), vw = dw / k, vh = dh / k, f = focus || [0.5, 0.5];
  x.drawImage(el, sx + cl((sw - vw) * f[0], 0, sw - vw), sy + cl((sh - vh) * f[1], 0, sh - vh), vw, vh, dx, dy, dw, dh);
}
function paperNoise(x, w, h, seed, k, strength) {            // fibres + specks on a paper rectangle
  speck(x, w, h, w * h / 160, '#6b675e', 0, 0.06 * strength, seed, 1.6 * k); speck(x, w, h, w * h / 600, '#ffffff', 0, 0.12 * strength, seed + 3, 1.4 * k);
}
function tornPoly(w, h, amp, seed, sides) {                  // a rectangle with irregular torn edges (box px, clockwise); sides = 'tblr' subset
  const pts = [], st = 5, nT = Math.ceil(w / st), nV = Math.ceil(h / st), r1 = vnoise(nT + 3, seed + 1, 3.2), r2 = vnoise(nV + 3, seed + 2, 3.2), r3 = vnoise(nT + 3, seed + 3, 3.2), r4 = vnoise(nV + 3, seed + 4, 3.2);
  const on = ch => (sides || 'tblr').includes(ch), d = (v, a) => on(a) ? amp * (0.5 + 0.5 * v) : 0;
  for (let i = 0; i <= nT; i++) pts.push([Math.min(w, i * st), d(r1[i], 't')]);
  for (let i = 0; i <= nV; i++) pts.push([w - d(r2[i], 'r'), Math.min(h, i * st)]);
  for (let i = nT; i >= 0; i--) pts.push([Math.min(w, i * st), h - d(r3[i], 'b')]);
  for (let i = nV; i >= 0; i--) pts.push([d(r4[i], 'l'), Math.min(h, i * st)]);
  return pts;
}
GEN.ix_board = (p, pw, ph) => {                           // dark charcoal board: faint scratches + grey typewriter paragraphs under the photos
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 2000), R = pw / w, h = ph / R, r = U.rng(p.seed || 'board');
  x.fillStyle = p.color || '#161616'; x.fillRect(0, 0, pw, ph);
  const tex = p.texture && imgEl(p.texture);
  if (tex) { x.globalAlpha = fin(p.tex_alpha, 0.5); x.globalCompositeOperation = 'lighten'; drawCover(x, tex, 0, 0, pw, ph); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; }
  for (let i = 0; i < 14; i++) { const X = r() * pw, Y = r() * ph, rad = (200 + r() * 520) * R, g = x.createRadialGradient(X, Y, 0, X, Y, rad);
    g.addColorStop(0, rgba(r() < 0.5 ? '#ffffff' : '#000000', 0.03 + r() * 0.03)); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(X - rad, Y - rad, rad * 2, rad * 2); }
  x.strokeStyle = 'rgba(255,255,255,0.06)'; x.lineWidth = Math.max(1, R);
  for (let i = 0; i < fin(p.scratches, 40); i++) { const X = r() * pw, Y = r() * ph, a = r() * TAU, l = (20 + r() * 160) * R; x.beginPath(); x.moveTo(X, Y); x.lineTo(X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke(); }
  for (const b of p.blocks || []) {                       // {text, u, v (centre, box fractions), w (box fraction), size, rot, align}
    const t = c2(pw, ph), tx = t.x, sz = fin(b.size, 15) * R, lh = sz * fin(b.lead, 1.45), maxw = fin(b.w, 0.3) * pw, words = String(b.text).split(/\s+/), lines = []; let cur = '';
    tx.font = fontCss('Courier Prime', 400, sz);
    for (const wd of words) { const tt = cur ? cur + ' ' + wd : wd; if (cur && tx.measureText(tt).width > maxw) { lines.push(cur); cur = wd; } else cur = tt; } if (cur) lines.push(cur);
    tx.fillStyle = rgba(b.color || '#8E8E8E', fin(b.alpha, 0.35)); tx.textBaseline = 'top'; tx.filter = `blur(${Math.max(0.4, R * 0.7).toFixed(2)}px)`;
    lines.forEach((s, i) => tx.fillText(s, 0, i * lh));
    x.save(); x.translate(b.u * pw, b.v * ph); x.rotate(fin(b.rot, 0) * DEG); const ox = b.align === 'right' ? -maxw : 0; x.drawImage(t.c, 0, 0, maxw + 40, lines.length * lh + 20, ox, 0, maxw + 40, lines.length * lh + 20); x.restore();
  }
  return c;
};
// a paper card: polaroid (a print inset in a white border, thicker at the bottom), a plain note, or a card with a peeling corner
GEN.ix_polaroid = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 400), R = pw / w, h = ph / R, side = fin(p.side, 0.055) * w * R, top = fin(p.top, side / R) * R, bot = fin(p.bottom, 0.18) * h * R;
  const curl = p.curl && p.curl.size ? p.curl : null, a = curl ? curl.size * w * R : 0, paper = p.paper || '#E9E7E2';
  x.save();
  if (curl) { x.beginPath(); x.moveTo(0, 0); x.lineTo(pw, 0); x.lineTo(pw, ph - a); x.lineTo(pw - a, ph); x.lineTo(0, ph); x.closePath(); x.clip(); }   // the corner that peeled away
  x.fillStyle = paper; x.fillRect(0, 0, pw, ph); paperNoise(x, pw, ph, 31, R, fin(p.noise, 1));
  const g = x.createLinearGradient(0, 0, pw, ph); g.addColorStop(0, 'rgba(255,255,255,0.10)'); g.addColorStop(1, 'rgba(0,0,0,0.10)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const px0 = side, py0 = top, pw_ = pw - 2 * side, ph_ = ph - top - bot;
  const el = p.src ? imgEl(p.src) : null;
  if (el && pw_ > 4 && ph_ > 4) {
    const t = c2(pw_, ph_); drawCover(t.x, el, 0, 0, pw_, ph_, p.crop, p.focus);
    if (p.gradeCss) { const t2 = c2(pw_, ph_); t2.x.filter = p.gradeCss; t2.x.drawImage(t.c, 0, 0); t2.x.filter = 'none'; t.x.clearRect(0, 0, pw_, ph_); t.x.drawImage(t2.c, 0, 0); }
    if (p.tint) { t.x.globalCompositeOperation = 'multiply'; t.x.fillStyle = rgba(p.tint, fin(p.tint_alpha, 0.8)); t.x.fillRect(0, 0, pw_, ph_); t.x.globalCompositeOperation = 'source-over'; }
    x.drawImage(t.c, px0, py0);
    const e = x.createLinearGradient(0, py0, 0, py0 + ph_); e.addColorStop(0, 'rgba(0,0,0,0.20)'); e.addColorStop(0.08, 'rgba(0,0,0,0)'); e.addColorStop(0.92, 'rgba(0,0,0,0)'); e.addColorStop(1, 'rgba(0,0,0,0.12)');
    x.fillStyle = e; x.fillRect(px0, py0, pw_, ph_);                                      // print edge shading
    x.strokeStyle = 'rgba(0,0,0,0.28)'; x.lineWidth = Math.max(1, R); x.strokeRect(px0, py0, pw_, ph_);
  } else if (p.print_color) { x.fillStyle = p.print_color; x.fillRect(px0, py0, pw_, ph_); }
  x.restore();
  if (curl) {                                                // the flap: the removed triangle mirrored across the fold line, a shadow under it
    const A = [pw - a, ph], B = [pw, ph - a], Cc = [pw - a, ph - a];
    x.save(); x.shadowColor = 'rgba(0,0,0,0.45)'; x.shadowBlur = 11 * R; x.shadowOffsetX = -2 * R; x.shadowOffsetY = -2 * R; x.fillStyle = '#C9C6C0';
    x.beginPath(); x.moveTo(A[0], A[1]); x.lineTo(B[0], B[1]); x.lineTo(Cc[0], Cc[1]); x.closePath(); x.fill(); x.restore();
    const fg = x.createLinearGradient((A[0] + B[0]) / 2, (A[1] + B[1]) / 2, Cc[0], Cc[1]); fg.addColorStop(0, '#B9B6B0'); fg.addColorStop(0.35, '#DAD8D3'); fg.addColorStop(1, '#F5F3EF');
    x.fillStyle = fg; x.beginPath(); x.moveTo(A[0], A[1]); x.lineTo(B[0], B[1]); x.lineTo(Cc[0], Cc[1]); x.closePath(); x.fill();
    x.strokeStyle = 'rgba(40,40,40,0.35)'; x.lineWidth = Math.max(1, 1.2 * R); x.beginPath(); x.moveTo(A[0], A[1]); x.lineTo(B[0], B[1]); x.stroke();
  }
  return c;
};
GEN.ix_paper = (p, pw, ph) => {                           // a plain paper note / a torn strip (torn > 0: irregular edges), faint rules, soft curl shadow
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 300), R = pw / w, h = ph / R, tear = fin(p.torn, 0) * R;
  const pts = tear > 0 ? tornPoly(pw, ph, tear, U.strHash(String(p.seed || 'paper')) % 1000, p.sides || 'tblr') : [[0, 0], [pw, 0], [pw, ph], [0, ph]];
  x.beginPath(); pts.forEach((q, i) => i ? x.lineTo(q[0], q[1]) : x.moveTo(q[0], q[1])); x.closePath(); x.save(); x.clip();
  x.fillStyle = p.paper || '#E9E9E6'; x.fillRect(0, 0, pw, ph); paperNoise(x, pw, ph, 17, R, fin(p.noise, 1));
  if (p.rule) { x.strokeStyle = 'rgba(60,70,90,0.10)'; x.lineWidth = Math.max(1, R); for (let Y = p.rule * R; Y < ph; Y += p.rule * R) { x.beginPath(); x.moveTo(0, Y); x.lineTo(pw, Y); x.stroke(); } }
  const g = x.createLinearGradient(0, 0, pw, ph); g.addColorStop(0, 'rgba(255,255,255,0.12)'); g.addColorStop(1, 'rgba(0,0,0,0.14)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  x.restore();
  if (tear > 0) { x.strokeStyle = 'rgba(255,255,255,0.35)'; x.lineWidth = Math.max(1, R * 1.2); x.beginPath(); pts.forEach((q, i) => i ? x.lineTo(q[0], q[1]) : x.moveTo(q[0], q[1])); x.closePath(); x.stroke(); }   // fibre rim
  return c;
};
GEN.ix_pin_red = (p, pw, ph) => {                         // a glossy red push pin seen from above: sphere + specular + contact shadow
  const c = canvas(pw, ph), x = c.getContext('2d'), R = pw / fin(p.w, 80), r = fin(p.r, 22) * R, cx = pw / 2 - r * 0.1, cy = ph / 2 - r * 0.1;
  x.fillStyle = 'rgba(0,0,0,0.45)'; x.filter = `blur(${(r * 0.3).toFixed(1)}px)`; x.beginPath(); x.ellipse(cx + r * 0.45, cy + r * 0.62, r * 0.95, r * 0.55, 0.3, 0, TAU); x.fill(); x.filter = 'none';
  const g = x.createRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.05, cx, cy, r); g.addColorStop(0, p.hi || '#E8505E'); g.addColorStop(0.45, p.base || '#9E1A2A'); g.addColorStop(1, p.rim || '#5A0D17');
  x.fillStyle = g; x.beginPath(); x.arc(cx, cy, r, 0, TAU); x.fill();
  x.fillStyle = 'rgba(255,255,255,0.55)'; x.beginPath(); x.ellipse(cx - r * 0.38, cy - r * 0.42, r * 0.2, r * 0.13, -0.7, 0, TAU); x.fill();
  return c;
};
GEN.ix_folder = (p, pw, ph) => {                          // a manila file folder from above: body, a tab on the right edge, a lighter inner edge band, creases, wear
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 800), R = pw / w, h = ph / R, tabw = fin(p.tab_w, 0.07) * w * R, bw = pw - tabw, r = U.rng(p.seed || 'folder');
  const base = p.color || '#C9B49A', dark = p.dark || '#A99474', tabY0 = fin(p.tab_y0, 0.44) * ph, tabY1 = fin(p.tab_y1, 0.57) * ph, rad = 14 * R;
  const path = () => { x.beginPath(); x.moveTo(rad, 0); x.lineTo(bw - rad, 0); x.arcTo(bw, 0, bw, rad, rad); x.lineTo(bw, tabY0 - 10 * R); x.quadraticCurveTo(bw, tabY0, bw + 12 * R, tabY0);
    x.lineTo(pw - 14 * R, tabY0); x.arcTo(pw, tabY0, pw, tabY0 + 14 * R, 14 * R); x.lineTo(pw, tabY1 - 12 * R); x.arcTo(pw, tabY1, pw - 14 * R, tabY1, 14 * R); x.lineTo(bw + 12 * R, tabY1);
    x.quadraticCurveTo(bw, tabY1, bw, tabY1 + 10 * R); x.lineTo(bw, ph - rad); x.arcTo(bw, ph, bw - rad, ph, rad); x.lineTo(rad, ph); x.arcTo(0, ph, 0, ph - rad, rad); x.lineTo(0, rad); x.arcTo(0, 0, rad, 0, rad); x.closePath(); };
  path(); x.save(); x.clip();
  const tex = p.texture && imgEl(p.texture);
  if (tex) drawCover(x, tex, 0, 0, pw, ph, p.tex_crop, [0.5, 0.5]); else { x.fillStyle = base; x.fillRect(0, 0, pw, ph); }
  if (tex) { x.globalCompositeOperation = 'multiply'; x.fillStyle = rgba(base, 0.55); x.fillRect(0, 0, pw, ph); x.globalCompositeOperation = 'source-over'; }
  for (let i = 0; i < 160; i++) { x.strokeStyle = rgba(r() < 0.5 ? '#6a5a40' : '#f2e6cf', 0.05 + r() * 0.07); x.lineWidth = R; const X = r() * pw, Y = r() * ph; x.beginPath(); x.moveTo(X, Y); x.lineTo(X + (r() - 0.5) * 60 * R, Y + (r() - 0.5) * 8 * R); x.stroke(); }
  speck(x, pw, ph, pw * ph / 90, '#5a4a30', 0, 0.09, 5, 1.6 * R);
  const sd = x.createLinearGradient(bw - 0.09 * pw, 0, bw, 0); sd.addColorStop(0, 'rgba(0,0,0,0)'); sd.addColorStop(1, rgba(dark, 0.55)); x.fillStyle = sd; x.fillRect(bw - 0.09 * pw, 0, 0.09 * pw, ph);   // the shadowed right side
  x.fillStyle = 'rgba(255,248,230,0.35)'; x.fillRect(bw - 0.055 * pw, 0.06 * ph, 0.03 * pw, 0.3 * ph);                                                   // the lighter inner panel edge
  x.strokeStyle = 'rgba(70,55,35,0.35)'; x.lineWidth = 2 * R; x.beginPath(); x.moveTo(bw - 0.058 * pw, 0.06 * ph); x.lineTo(bw - 0.058 * pw, ph * 0.9); x.stroke();
  x.strokeStyle = 'rgba(255,255,255,0.12)'; x.lineWidth = 2 * R; x.beginPath(); x.moveTo(0.012 * pw, 0.01 * ph); x.lineTo(0.012 * pw, ph * 0.98); x.stroke();   // worn fold highlight
  const v = x.createRadialGradient(pw / 2, ph / 2, Math.min(pw, ph) * 0.3, pw / 2, ph / 2, Math.max(pw, ph) * 0.7); v.addColorStop(0, 'rgba(60,40,20,0)'); v.addColorStop(1, 'rgba(60,40,20,0.3)'); x.fillStyle = v; x.fillRect(0, 0, pw, ph);
  x.restore();
  x.strokeStyle = 'rgba(80,62,40,0.5)'; x.lineWidth = 2.2 * R; path(); x.stroke();
  return c;
};

GEN.ix_word = (p, pw, ph) => {                           // a word / line in a heavy face, horizontally stretched (the reference's giant words are wider than Anton), optional top-to-bottom darkening
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 800), R = pw / w, size = fin(p.size, 400) * R, xs = fin(p.xscale, 1);
  x.font = fontCss(p.font || 'Anton', p.weight || 400, size); x.letterSpacing = `${fin(p.tracking, 0) * R}px`; x.textBaseline = 'alphabetic';
  const s = String(p.text || ''), m = x.measureText(s), asc = m.actualBoundingBoxAscent, desc = m.actualBoundingBoxDescent;
  x.save(); x.translate(pw / 2, ph / 2 + (asc - desc) / 2); x.scale(xs, 1); x.textAlign = 'center';
  const g = x.createLinearGradient(0, -asc, 0, desc); g.addColorStop(0, p.color || '#C8102E'); g.addColorStop(1, rgba(mixCol(p.color || '#C8102E', '#000000', fin(p.shade, 0.25)), 1));
  x.fillStyle = g; x.fillText(s, 0, 0); x.restore();
  return c;
};

// ══ r03 · skills: evidence board, handwriting, strings, giant-word poster, viewfinder, curl polaroid, embers, occluder, folder, typewriter ══
// wrap a string into lines of at most `cols` characters (monospace) or `maxw` px (measured)
function wrapText(text, o) {
  const words = String(text).split(/\s+/).filter(Boolean), lines = []; let cur = '';
  for (const w of words) { const tt = cur ? cur + ' ' + w : w; const over = o.cols ? tt.length > o.cols : textW(tt, o.font, o.weight, o.size, o.tracking || 0) > o.maxw;
    if (cur && over) { lines.push(cur); cur = w; } else cur = tt; }
  if (cur) lines.push(cur); return lines;
}
const KEEP = (n, k) => n[k] !== undefined && n[k] !== null;

SK.casefile_typewriter_title = {
  family: 'text', dur: 2.9, inputs: ['text:bio', 'text:fields[]'],
  doc: 'Typewriter text that types character by character in a narrow monospace column (red bio with a soft glow, black fields below typing faster); every character is a key click for the sound mixer (times returned in sfx). The kicker variant on black is kicker_type.',
  params: { text: 'Jang Song-thaek (1946-2013) was vice-chairman of the National Defence Commission.', x: 0, y: 0, cols: 18, size: 21, pitch: 1.36, font: 'Courier Prime', weight: 700, color: '#D0142C', glow: 0.5, glow_px: 4, cps: 55,
    anchor: [0, 0], order: 30, z: 1, in_t: null, end: null, tags: ['text', 'typed'], click_every: 2 },
  example: { skill: 'casefile_typewriter_title', t: 5.6, text: 'Benjamin Netanyahu (born October 21, 1949) is an Israeli politician.', x: -200, y: -300 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 0, t0 = fps ? snapFps(n.t, fps) : n.t, lines = wrapText(n.text, { cols: n.cols, font: n.font, weight: n.weight, size: n.size, maxw: n.maxw }), L = [], times = [];
    let ts = t0; const per = 1 / n.cps, out = n.end != null ? +n.end : undefined;
    lines.forEach((s, i) => {
      const nsp = s.replace(/ /g, '').length;
      L.push({ id: `${n.id}_l${i}`, kind: 'text', text: s, font: n.font, weight: n.weight, size: n.size, color: n.color, align: 'left', anchor: n.anchor, x: n.x, y: n.y + i * n.size * n.pitch, z: n.z, in: ts - 0.02, out,
        dof: false, order: n.order, tags: n.tags, glow: n.glow ? { color: n.color, px: n.glow_px, alpha: n.glow } : undefined, reveal: { mode: 'typewriter', t0: ts, per, cursor: false } });
      for (let k = 0; k < nsp; k++) if (k % n.click_every === 0) times.push(+(ts + k * per).toFixed(3));
      ts += nsp * per + per * 2;                           // a line feed: two key-times of carriage return
    });
    return { layers: L, end: ts, times, sfx: times.length ? [{ t: t0, sound: 'type_key', db: -14, dur: +(ts - t0).toFixed(2), times }] : [] };
  },
};

SK.handwrite_on = {
  family: 'text', dur: 0.8, inputs: ['text:word', 'text:note_lines[]'],
  doc: 'Handwriting in ink that writes itself on: a word on a torn strip (letter by letter, a pause between letters) or lines of a note (one line per 0.5 s). A pen layer travels along the baseline and a hard wipe follows it, so the ink is revealed exactly under the pen even while the camera moves (scene font: S.fonts = {Caveat: data-URI}).',
  params: { text: 'pyongyang', lines: null, x: 0, y: 0, size: 110, font: 'Caveat', weight: 500, color: '#D41F35', rot: -8, dur: 0.8, line_s: 0.5, lead: 1.25, alpha: 1, pen: true, pen_color: '#FFB0B8', glow: 0.25, order: 24, z: 1, end: null, anchor_y: 0.5, tracking: 0 },
  example: { skill: 'handwrite_on', t: 0.05, text: 'pyongyang', x: 300, y: 240 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 0, t0 = fps ? snapFps(n.t, fps) : n.t, rows = n.lines && n.lines.length ? n.lines : [n.text], L = [], out = n.end != null ? +n.end : undefined, rot = n.rot * DEG, cr = Math.cos(rot), sr = Math.sin(rot);
    rows.forEach((row, i) => {
      const s = String(row), ts = t0 + (n.lines ? i * n.line_s : 0), dur = n.lines ? n.line_s * 0.92 : n.dur, X0 = n.x - sr * (i * n.size * n.lead), Y0 = n.y + cr * (i * n.size * n.lead), id = `${n.id}_${i}`;
      const tw = textW(s, n.font, n.weight, n.size, n.tracking), nL = Math.max(1, s.length), per = dur / nL, kx = [], ky = [];
      let prev = 0;
      for (let k = 0; k < nL; k++) {                                       // the pen: move across a letter, pause a pose between letters
        const a = textW(s.slice(0, k + 1), n.font, n.weight, n.size, n.tracking), tk = ts + k * per;
        kx.push([tk, X0 + cr * prev, 'linear'], [tk + per * 0.72, X0 + cr * a, 'linear']); ky.push([tk, Y0 + sr * prev, 'linear'], [tk + per * 0.72, Y0 + sr * a, 'linear']); prev = a;
      }
      kx.push([ts + dur + 0.03, X0 + cr * tw, 'linear']); ky.push([ts + dur + 0.03, Y0 + sr * tw, 'linear']);
      L.push({ id: id + '_pen', kind: 'circle', w: 9, h: 9, fill: n.pen_color, x: X0, y: Y0 - n.size * 0.25, z: n.z, in: ts - 0.02, out: ts + dur + 0.05, order: n.order + 0.1, dof: false, tags: ['fx', 'pen'], glow: undefined,
        keys: { x: kx, y: ky.map(q => [q[0], q[1] - n.size * 0.25, q[2]]), op: [[ts - 0.001, 0, 'hold'], [ts, n.pen ? 0.9 : 0, 'hold'], [ts + dur, n.pen ? 0.9 : 0, 'hold'], [ts + dur + 0.03, 0, 'hold']] } });
      L.push({ id, kind: 'text', text: s, font: n.font, weight: n.weight, size: n.size, color: n.color, align: 'left', anchor: [0, n.anchor_y], x: X0, y: Y0, rot: n.rot, z: n.z, in: ts - 0.02, out, op: n.alpha, dof: false, order: n.order,
        tracking: n.tracking, tags: ['text', 'handwriting'], glow: n.glow ? { color: n.color, px: 6, alpha: n.glow } : undefined,
        mask: { type: 'wipe', dir: 'right', follow: id + '_pen', hard: true, t0: ts, dur: dur + 0.04, ease: 'linear' } });
    });
    return { layers: L, sfx: [{ t: t0, sound: 'marker', db: -22 }] };
  },
};

SK.red_string_connect = {
  family: 'frame', dur: 0.9, inputs: ['point:pins[]', 'pairs:connections[]'],
  doc: 'Glossy red push pins grow onto the photos (pop, overshoot, staggered) and red strings draw from pin to pin (ease-out, a faint sag): who links to whom on an investigation board.',
  params: { pins: [{ x: 0, y: 0 }, { x: 300, y: 0 }, { x: 150, y: 260 }], links: [[0, 2], [1, 2]], pin_r: 23, string: '#C0182A', string_hi: '#E85060', string_px: 3.2, pop: 0.2, stagger: 0.1, delay: 0.2, draw: 0.6, sag: 8, order: 26, z: 1, end: null },
  example: { skill: 'red_string_connect', t: 0.8 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 15, t0 = snapFps(n.t, fps), L = [], out = n.end != null ? +n.end : undefined, sfx = [];
    n.pins.forEach((p, i) => {
      const tp = t0 + i * n.stagger, S_ = 4 * n.pin_r + 20;
      L.push({ id: `${n.id}_pin${i}`, kind: 'procedural', gen: 'ix_pin_red', w: S_, h: S_, r: n.pin_r, x: p.x, y: p.y, z: n.z, in: tp, out, dof: false, order: n.order + 0.2, tags: ['fx', 'pin'],
        keys: { scale: [[tp - 1e-3, 0.001, 'hold'], [tp, 0.001], [tp + n.pop, 1, 'outBack']] } });
      sfx.push({ t: showT(tp, fps), sound: 'pin_push', db: -12 });
    });
    const ts = t0 + n.pins.length * n.stagger + n.delay;
    n.links.forEach(([a, b], i) => {
      const A = n.pins[a], B = n.pins[b], mx = (A.x + B.x) / 2, my = (A.y + B.y) / 2 + n.sag, pts = [], N = 28;
      for (let k = 0; k <= N; k++) { const u = k / N; pts.push([(1 - u) * (1 - u) * A.x + 2 * (1 - u) * u * mx + u * u * B.x, (1 - u) * (1 - u) * A.y + 2 * (1 - u) * u * my + u * u * B.y]); }
      let x0 = 1e9, y0 = 1e9; for (const q of pts) { x0 = Math.min(x0, q[0]); y0 = Math.min(y0, q[1]); }
      const loc = pts.map(q => [q[0] - x0, q[1] - y0]), tsi = ts + i * 0.05, keys = { progress: [[tsi - 1e-3, 0, 'hold'], [tsi, 0], [tsi + n.draw, 1, 'outCubic']] };
      const base = { kind: 'line', anchor: [0, 0], z: n.z, in: tsi, out, dof: false, w: 4, h: 0, pts: loc, tags: ['fx', 'string'], keys };
      L.push(Object.assign({ id: `${n.id}_s${i}`, x: x0, y: y0, stroke: n.string, lw: n.string_px, order: n.order }, base));
      L.push(Object.assign({ id: `${n.id}_h${i}`, x: x0 - 1.2, y: y0 - 1.2, stroke: rgba(n.string_hi, 0.75), lw: Math.max(1, n.string_px * 0.32), order: n.order + 0.01 }, base));
    });
    sfx.push({ t: showT(ts, fps), sound: 'click_ui', db: -18 });
    return { layers: L, sfx };
  },
};

SK.page_curl_polaroid = {
  family: 'photo', dur: 0, inputs: ['photo:portrait'],
  doc: 'A white-bordered polaroid whose bottom-right corner is peeling up in a curl: the removed corner triangle is mirrored across the fold into a lighter paper-back flap with a shadow. The hero photo of a poster.',
  params: { src: 'photo', crop: null, focus: [0.5, 0.4], x: 0, y: 0, w: 576, h: 650, rot: 4, curl: 0.22, side: 0.055, bottom: 0.18, grade: 'saturate(0.55) contrast(1.05)', shadow: 0.55, order: 40, z: 1, end: null, op: 1 },
  example: { skill: 'page_curl_polaroid', t: 4.3, src: 'photo', x: 0, y: 0 },
  expand(n, E) {
    const t0 = snap(n.t), out = n.end != null ? +n.end : undefined;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'ix_polaroid', src: n.src, crop: n.crop, focus: n.focus, w: n.w, h: n.h, x: n.x, y: n.y, rot: n.rot, z: n.z, in: t0, out, dof: false, order: n.order, grade: undefined,
      side: n.side, bottom: n.bottom, curl: { size: n.curl }, tint: undefined, print_color: '#555', gradeCss: n.grade, tags: ['photo', 'card'], shadow: { blur: 26, dx: 6, dy: 14, alpha: n.shadow }, op: n.op }], sfx: [] };
  },
};

SK.viewfinder_overlay = {
  family: 'frame', dur: 2.5, inputs: [],
  doc: 'Camera viewfinder UI in world space: L-shaped corner brackets, a battery icon, a stacked HD / 4K / 8K menu with HD highlighted (HDR near the lower bracket), a picture icon, small crosshair ticks. Frames a subject as being watched / recorded.',
  params: { x: 0, y: 0, box_w: 0.645, box_h: 0.65, arm_w: 0.085, arm_h: 0.13, line_px: 3, color: '#F2F2F0', labels: ['HD', '4K', '8K'], label_size: 24, alpha: 0.9, order: 38, z: 1, end: null },
  example: { skill: 'viewfinder_overlay', t: 4.3 },
  expand(n, E) {
    const t0 = snap(n.t), out = n.end != null ? +n.end : undefined, L = [], bw = n.box_w * W, bh = n.box_h * H, aw = n.arm_w * W, ah = n.arm_h * H, cx = n.x, cy = n.y, col = n.color;
    const base = { z: n.z, in: t0, out, dof: false, order: n.order, op: n.alpha, tags: ['fx', 'viewfinder'] };
    const line = (id, pts, ox, oy, lw) => L.push(Object.assign({ id: `${n.id}_${id}`, kind: 'line', anchor: [0, 0], x: ox, y: oy, w: 4, h: 0, pts, stroke: col, lw: lw || n.line_px }, base));
    [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([sx, sy], i) => line('br' + i, [[sx * -aw, 0], [0, 0], [0, sy * -ah]], cx + sx * bw / 2 - (sx < 0 ? 0 : 0), cy + sy * bh / 2));
    const lx = cx - bw / 2 + 0.012 * W;                                          // left menu
    L.push(Object.assign({ id: n.id + '_batt', kind: 'rect', w: 38, h: 20, x: lx + 32, y: cy - bh / 2 + 0.06 * H, stroke: col, lw: 2.4, radius: 4 }, base));
    L.push(Object.assign({ id: n.id + '_battf', kind: 'rect', w: 26, h: 11, x: lx + 29, y: cy - bh / 2 + 0.06 * H, fill: col, fill_alpha: 0.8 }, base));
    L.push(Object.assign({ id: n.id + '_nub', kind: 'rect', w: 4, h: 9, x: lx + 53, y: cy - bh / 2 + 0.06 * H, fill: col }, base));
    n.labels.forEach((s, i) => {
      const y = cy - bh * 0.02 + i * 0.062 * H, hl = i === 0;
      if (hl) L.push(Object.assign({ id: `${n.id}_hlbox`, kind: 'rect', w: 58, h: 38, x: lx + 30, y, fill: '#F4F4F2', radius: 9 }, base));
      L.push(Object.assign({ id: `${n.id}_lb${i}`, kind: 'text', text: s, font: 'InterVar', weight: 500, size: n.label_size, color: hl ? '#222222' : col, align: 'center', anchor: [0.5, 0.5], x: lx + 30, y: y + 1 }, base));
    });
    L.push(Object.assign({ id: n.id + '_hdr', kind: 'text', text: 'HDR', font: 'InterVar', weight: 500, size: 21, color: col, align: 'left', anchor: [0, 0.5], x: cx - bw / 2 + 0.03 * W, y: cy + bh / 2 - 0.045 * H }, base));
    const ix = cx + bw / 2 - 0.035 * W, iy = cy - bh / 2 + 0.05 * H;                // picture icon (rounded square, mountain, sun)
    L.push(Object.assign({ id: n.id + '_pic', kind: 'rect', w: 44, h: 40, x: ix, y: iy, stroke: col, lw: 2.4, radius: 9 }, base));
    line('mt', [[0, 24], [12, 10], [22, 22], [28, 15], [40, 26]], ix - 20, iy - 12, 2.4);
    L.push(Object.assign({ id: n.id + '_sun', kind: 'circle', w: 7, h: 7, x: ix + 8, y: iy - 8, stroke: col, lw: 2 }, base));
    line('t1', [[-9, 0], [9, 0]], cx + bw / 2, cy - 0.12 * H, 2.4); line('t2', [[0, -9], [0, 9]], cx + bw / 2, cy - 0.12 * H, 2.4);
    line('t3', [[0, -8], [0, 8]], cx - bw * 0.2, cy + bh / 2, 2.4);
    return { layers: L, sfx: [] };
  },
};

SK.ember_particles = {
  family: 'atmosphere', dur: 2.5, inputs: [],
  doc: 'Small yellow-orange sparks (short streaks) and a few soft round embers drift up and sideways in front of the poster, flickering; some are out of focus.',
  params: { n: 26, n_soft: 8, colors: ['#FFC34A', '#FF6A1A'], speed: [55, 115], dir: -62, spread: 28, size: [14, 34], alpha: [0.55, 1], order: 50, until: null, fade: 0.3 },
  example: { skill: 'ember_particles', t: 4.3 },
  expand(n, E) {
    const out = n.until != null ? +n.until : undefined, t0 = snap(n.t);
    return { layers: [
      { id: n.id + '_sp', kind: 'particles', type: 'sparks', n: n.n, colors: n.colors, speed: n.speed, dir: n.dir, spread: n.spread, size: n.size, alpha_range: n.alpha, in: t0, out, fade_in: n.fade, fade_out: n.fade, order: n.order, dof: false, tags: ['fx', 'embers'], zr: [0.8, 1.4] },
      { id: n.id + '_so', kind: 'particles', type: 'embers', n: n.n_soft, colors: n.colors, speed: [30, 70], dir: -70, size: [5, 11], alpha_range: [0.4, 0.85], in: t0, out, fade_in: n.fade, fade_out: n.fade, order: n.order + 0.1, tags: ['fx', 'embers'], zr: [0.9, 1.8] }], sfx: [{ t: t0, sound: 'embers', db: -26 }] };
  },
};

SK.ix_occluder_pan = {
  family: 'transition', dur: 0.47, inputs: ['png:occluder_card', 'shot:from', 'shot:to'],
  doc: 'During a fast pan one of the corner photos — now a huge, heavily defocused foreground card — sweeps diagonally across the whole lens and covers the cut between two framings of the same world (screen space: it ignores the camera, so it crosses at its own speed).',
  params: { src: 'photo', crop: null, w: 1900, h: 1560, blur: 24, tint: '#3f63a8', tint_alpha: 0.9, from: [1500, -820], to: [-1500, 840], rot: -35, ease: 'inOutSine', order: 60, op: 0.96, grade: 'saturate(0.7)', end: null },
  example: { skill: 'ix_occluder_pan', t: 4.9167, dur: 0.47, src: 'photo' },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 12, t0 = snapFps(n.t, fps), t1 = t0 + n.dur, kx = [], ky = [], N = Math.max(4, Math.round(n.dur * fps));
    for (let i = 0; i <= N; i++) { const u = ease(n.ease, i / N), t = t0 + n.dur * i / N; kx.push([t, W / 2 + mix(n.from[0], n.to[0], u), 'linear']); ky.push([t, H / 2 + mix(n.from[1], n.to[1], u), 'linear']); }
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'ix_polaroid', src: n.src, crop: n.crop, w: n.w, h: n.h, space: 'screen', x: kx[0][1], y: ky[0][1], rot: n.rot, in: t0 - 0.001, out: t1 + 0.001, blur: n.blur, dof: false, order: n.order,
      tint: n.tint, tint_alpha: n.tint_alpha, gradeCss: n.grade, side: 0.04, bottom: 0.14, print_color: '#40506a', keys: { x: kx, y: ky, op: [[t0 - 0.001, 0, 'hold'], [t0, n.op, 'hold']] }, tags: ['fx', 'occluder'] }],
      sfx: [{ t: +((t0 + t1) / 2 - 0.05).toFixed(3), sound: 'swoosh', db: -10 }] };
  },
};

// ── r03 · the three worlds ───────────────────────────────────────────────────────────────────────────────────────────
const WORLD = (u, v) => [WX(u), WY(v)];
SK.evidence_collage_board = {
  family: 'collage', dur: 4.3, inputs: ['photo:context[3]', 'text:script_word', 'text:note_lines', 'text:background_paragraph'],
  doc: 'A dark charcoal board printed with faint grey typewriter paragraphs, three slightly rotated white-bordered polaroids with soft shadows, a sticky note on which red handwriting writes itself and a torn paper strip with a red script word; then red pins pop onto the photos and red strings draw between them. The opening context beat: the place, the person, the event. Ends the world before it.',
  params: { photos: [], layout: [{ u: 0.34, v: 0.52, w: 0.3, rot: -2 }, { u: 0.7, v: 0.38, w: 0.38, rot: 5 }, { u: 0.5, v: 0.77, w: 0.25, rot: -3 }],
    gradeCss: 'saturate(0.42) sepia(0.15) contrast(1.05)', shadow: { blur: 20, dx: 0, dy: 10, alpha: 0.5 }, texture: null, bg: '#161616', blocks: [],
    note: { u: 0.15, v: 0.25, w: 0.18, h: 0.31, rot: -2, lines: [] }, strip: { u: 0.8, v: 0.66, w: 0.3, h: 0.155, rot: -6, word: '' },
    script_t: 0.05, script_dur: 0.8, note_t: 0.3, pins_t: 0.8, pins: null, links: [[0, 2], [1, 2]], handwriting: 'Caveat', hand_color: '#D41F35', replace: true, order: 10, end: null },
  example: { skill: 'evidence_collage_board', t: 0, photos: [] },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 12, t0 = snapFps(n.t, fps), L = [], out = n.end != null ? +n.end : undefined, ord = n.order, sfx = [];
    if (n.replace && !E.sandbox) E.endAll(t0, 0);
    const base = { z: 1, in: t0, out, dof: false };
    const bw = 1.3 * W, bh = 1.3 * H;
    L.push(Object.assign({ id: n.id + '_board', kind: 'procedural', gen: 'ix_board', w: bw, h: bh, x: 0, y: 0, color: n.bg, texture: n.texture, blocks: n.blocks, seed: n.id, scratches: 60, order: ord, tags: ['plate', 'board'], opaque: true }, base));
    const pins = [];
    n.photos.forEach((ph, i) => {
      const lay = Object.assign({}, n.layout[i % n.layout.length], typeof ph === 'object' ? ph : {}), src = typeof ph === 'string' ? ph : ph.src, w = lay.w * W, ar = E.img(src) ? E.img(src).aspect : 1;
      const h = lay.h !== undefined ? lay.h * H : (w < 0.34 * W ? w * 1.2 : w * 0.9) * (ar > 1.2 ? 1 : 1.03), c = WORLD(lay.u, lay.v);
      L.push(Object.assign({ id: `${n.id}_ph${i}`, kind: 'procedural', gen: 'ix_polaroid', src, crop: lay.crop, focus: lay.focus, w, h, x: c[0], y: c[1], rot: lay.rot, gradeCss: n.gradeCss, shadow: n.shadow, order: ord + 0.2 + i * 0.01, tags: ['card', 'polaroid'] }, base));
      pins.push({ x: c[0] + (lay.pin_dx !== undefined ? lay.pin_dx : 0) * w, y: c[1] - h / 2 + (lay.pin_dy !== undefined ? lay.pin_dy : 0.03) * h });
    });
    const nt = n.note, nc = WORLD(nt.u, nt.v);
    L.push(Object.assign({ id: n.id + '_note', kind: 'procedural', gen: 'ix_paper', w: nt.w * W, h: nt.h * H, x: nc[0], y: nc[1], rot: nt.rot, paper: '#EDEDEA', rule: 26, torn: 0, shadow: { blur: 14, dx: 2, dy: 8, alpha: 0.45 }, order: ord + 0.12, tags: ['card', 'note'] }, base));
    const st = n.strip, sc = WORLD(st.u, st.v);
    L.push(Object.assign({ id: n.id + '_strip', kind: 'procedural', gen: 'ix_paper', w: st.w * W, h: st.h * H, x: sc[0], y: sc[1], rot: st.rot, paper: '#E9E9E5', torn: 11, seed: n.id + 'strip', shadow: { blur: 12, dx: 2, dy: 7, alpha: 0.45 }, order: ord + 0.13, tags: ['card', 'strip'] }, base));
    if (st.word) { const wsz = st.h * H * 0.8, wtw = textW(st.word, n.handwriting, 500, wsz, 0), wr = (st.rot - 2) * DEG;               // the word centred on the strip, along its baseline
      const hw = SK.handwrite_on.expand(Object.assign(clone(SK.handwrite_on.params), { id: n.id + '_word', t: t0 + n.script_t, text: st.word, x: sc[0] - Math.cos(wr) * wtw / 2, y: sc[1] + 4 - Math.sin(wr) * wtw / 2, size: wsz, font: n.handwriting, color: n.hand_color, rot: st.rot - 2, dur: n.script_dur, order: ord + 0.5 }), E);
      for (const l of hw.layers) L.push(l); sfx.push(...hw.sfx); }
    if (nt.lines && nt.lines.length) { const hw = SK.handwrite_on.expand(Object.assign(clone(SK.handwrite_on.params), { id: n.id + '_scribble', t: t0 + n.note_t, lines: nt.lines, x: nc[0] - nt.w * W * 0.43, y: nc[1] - nt.h * H * 0.36, size: Math.min(36, nt.h * H * 0.1), font: n.handwriting,
      color: n.hand_color, rot: nt.rot, line_s: 0.5, alpha: 0.88, lead: 1.35, pen: false, order: ord + 0.5 }), E); for (const l of hw.layers) L.push(l); }
    const pp = n.pins || pins;
    if (pp.length) { const rs = SK.red_string_connect.expand(Object.assign(clone(SK.red_string_connect.params), { id: n.id + '_pins', t: t0 + n.pins_t, pins: pp, links: n.links, order: ord + 0.7, pin_r: 23 }), E); for (const l of rs.layers) L.push(l); sfx.push(...rs.sfx); }
    return { layers: L, sfx: [{ t: t0, sound: 'tension_tone', db: -18 }].concat(sfx) };
  },
};

SK.giant_word_poster = {
  family: 'person', dur: 2.5, inputs: ['photo:portrait', 'text:giant_word', 'text:name', 'photo:corner[2]'],
  doc: 'The verdict beat on a person: a gigantic red word in two stacked lines fills the frame BEHIND the subject\'s curled polaroid portrait; white diagonal name ribbons are cropped by two corners; two defocused tinted prints tilt in the other corners; a camera viewfinder UI frames it; embers drift. The word is the label history / state media gave them (TRAITOR, PURGED, WANTED, MISSING). The portrait is the untouched photograph.',
  params: { lines: ['TRAI', 'TOR'], name: 'JANG SONG-THAEK', portrait: 'portrait', portrait_crop: null, portrait_focus: [0.5, 0.4], corners: ['corner_a', 'corner_b'], bg: '#1E1B1B', word_color: '#C8102E', word_font: 'Anton', cap_h: 0.44, xscale: 1.18, tracking: -10,
    glow: '#B01020', glow_alpha: 0.55, ribbon_h: 0.12, ribbon_deg: -35, ribbon_color: '#E8E8E8', polaroid_w: 0.3, polaroid_h: 0.6, polaroid_rot: 4, curl: 0.22, viewfinder: true, embers: true, order: 10, replace: true, end: null },
  example: { skill: 'giant_word_poster', t: 4.3333 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 12, t0 = snapFps(n.t, fps), L = [], out = n.end != null ? +n.end : undefined, ord = n.order, base = { z: 1, in: t0, out, dof: false };
    if (n.replace && !E.sandbox) E.endAll(t0, 0);
    L.push(Object.assign({ id: n.id + '_bg', kind: 'procedural', gen: 'gradient', colors: ['#2a2424', n.bg, '#120f0f'], radial: true, x: 0, y: 0, w: 2.6 * W, h: 2.6 * H, order: ord, opaque: true, tags: ['plate', 'poster'] }, base));
    n.corners.forEach((src, i) => {                                         // the two corner prints: tilted, defocused, tinted
      if (!E.img(src)) return; const left = i === 0, c = WORLD(left ? 0.10 : 0.885, left ? 0.22 : 0.76);
      L.push(Object.assign({ id: `${n.id}_corner${i}`, kind: 'procedural', gen: 'ix_polaroid', src, w: 0.26 * W, h: 0.27 * W, x: c[0], y: c[1], rot: left ? -22 : 24, blur: 6, tint: left ? '#3f63a8' : '#4a7a4c', tint_alpha: 0.85,
        gradeCss: 'saturate(0.6)', side: 0.045, bottom: 0.14, shadow: { blur: 16, dx: 0, dy: 8, alpha: 0.4 }, order: ord + 0.3, tags: ['card', 'corner'] }, base));
    });
    const capk = metrics(n.word_font, 400).cap || 0.72, size = n.cap_h * H / capk, ys = [0.285, 0.74];                // two stacked lines, each ~44 % of the frame tall
    n.lines.forEach((s, i) => L.push(Object.assign({ id: `${n.id}_w${i}`, kind: 'procedural', gen: 'ix_word', text: s, font: n.word_font, size, color: n.word_color, tracking: n.tracking, xscale: n.xscale,
      w: textW(s, n.word_font, 400, size, n.tracking) * n.xscale + 0.2 * size, h: size * 1.3, x: 0, y: WY(ys[i % 2]), order: ord + 0.4, tags: ['text', 'giant'] }, base)));
    const rs = n.ribbon_h * H / capk;
    [[0.96, 0.06, 180 + n.ribbon_deg], [0.04, 0.94, n.ribbon_deg]].forEach(([u, v, rot], i) => { const c = WORLD(u, v);
      L.push(Object.assign({ id: `${n.id}_rb${i}`, kind: 'text', text: n.name, font: 'Anton', weight: 400, size: rs, color: n.ribbon_color, tracking: 2, align: 'center', anchor: [0.5, 0.5], x: c[0], y: c[1], rot, order: ord + 0.5, shadow: { alpha: 0.5, blur: 16, dy: 6 }, tags: ['text', 'ribbon'] }, base)); });
    L.push(Object.assign({ id: n.id + '_glow', kind: 'leak', x: 0, y: -0.01 * H, r: 0.42 * W, color: n.glow, alpha: n.glow_alpha, blend: 'screen', order: ord + 0.6, tags: ['fx'] }, base));
    const pw = n.polaroid_w * W, ph = n.polaroid_h * H;
    if (n.viewfinder) { const vf = SK.viewfinder_overlay.expand(Object.assign(clone(SK.viewfinder_overlay.params), { id: n.id + '_vf', t: t0, order: ord + 0.65 }), E); for (const l of vf.layers) L.push(l); }
    const pc = SK.page_curl_polaroid.expand(Object.assign(clone(SK.page_curl_polaroid.params), { id: n.id + '_pol', t: t0, src: n.portrait, crop: n.portrait_crop, focus: n.portrait_focus, x: 0, y: 0.02 * H, w: pw, h: ph, rot: n.polaroid_rot, curl: n.curl, order: ord + 0.7 }), E);
    for (const l of pc.layers) L.push(l);
    if (n.embers) { const em = SK.ember_particles.expand(Object.assign(clone(SK.ember_particles.params), { id: n.id + '_em', t: t0, order: ord + 0.9 }), E); for (const l of em.layers) L.push(l); }
    return { layers: L, sfx: [{ t: t0, sound: 'impact', db: -8 }, { t: t0, sound: 'tension_tone', db: -22 }] };
  },
};

SK.manila_folder_dossier = {
  family: 'document', dur: 2.9, inputs: ['photo:portrait', 'text:bio', 'text:fields[]'],
  doc: 'The facts beat: a manila folder with a side tab on a dark slate, a white ruled sheet inside with the portrait clipped top-left, a red typewriter bio typing to the right of the photo and black typed fields typing faster underneath (every character a key click). The personnel / intelligence file of a person.',
  params: { slate: 'slate', texture: null, folder_w: 0.414, folder_h: 0.92, rot: -1.5, sheet_w: 0.314, sheet_h: 0.838, sheet: '#E9E9E6', photo: 'photo', photo_crop: null, photo_focus: [0.5, 0.4], photo_w: 0.15,
    bio: 'Jang Song-thaek (1946-2013) was vice-chairman of the National Defence Commission.', bio_cps: 55, bio_t: 0.08, bio_cols: 18, fields: ['Arrested: 8 December 2013, at a Politburo meeting.'], fields_t: [0.7], fields_cps: 70, field_cols: 46,
    bio_color: '#D0142C', field_color: '#2A2A2A', replace: true, order: 10, end: null },
  example: { skill: 'manila_folder_dossier', t: 6.5 },
  expand(n, E) {
    const fps = CW.step[0] ? CW.step[0].fps : 12, t0 = snapFps(n.t, fps), L = [], out = n.end != null ? +n.end : undefined, ord = n.order, base = { z: 1, in: t0, out, dof: false }, times = [];
    if (n.replace && !E.sandbox) E.endAll(t0, 0);
    L.push(E.img(n.slate) ? Object.assign({ id: n.id + '_slate', kind: 'image', src: n.slate, x: 0, y: 0, w: 1.5 * W, h: 1.5 * W * 1536 / 2752, order: ord, tags: ['plate'], grade: { b: 0.5, c: 1.05 } }, base)
      : Object.assign({ id: n.id + '_slate', kind: 'procedural', gen: 'gradient', colors: ['#2b2b2b', '#161616'], x: 0, y: 0, w: 1.6 * W, h: 1.6 * H, order: ord, opaque: true, tags: ['plate'] }, base));
    const fw = n.folder_w * W, fh = n.folder_h * H, rad = n.rot * DEG, fcx = 0, fcy = 0;                          // the folder (body + tab) is centred on the frame
    L.push(Object.assign({ id: n.id + '_folder', kind: 'procedural', gen: 'ix_folder', w: fw, h: fh, x: fcx, y: fcy, rot: n.rot, texture: n.texture, shadow: { blur: 26, dx: 0, dy: 14, alpha: 0.6 }, order: ord + 0.2, tags: ['card', 'folder'] }, base));
    const rot2 = (px, py) => [fcx + (px - fcx) * Math.cos(rad) - (py - fcy) * Math.sin(rad), fcy + (px - fcx) * Math.sin(rad) + (py - fcy) * Math.cos(rad)];
    const sw = n.sheet_w * W, sh = n.sheet_h * H, sx = fcx + 0.0175 * W, sy = fcy, sl = sx - sw / 2, st = sy - sh / 2, sc = rot2(sx, sy);
    L.push(Object.assign({ id: n.id + '_sheet', kind: 'procedural', gen: 'ix_paper', w: sw, h: sh, x: sc[0], y: sc[1], rot: n.rot, paper: n.sheet, rule: 0.022 * H, shadow: { blur: 8, dx: 0, dy: 4, alpha: 0.25 }, order: ord + 0.3, tags: ['card', 'sheet'] }, base));
    const pcw = (n.photo_w + 0.0087) * W, pch = pcw * 1.226, pl = sl + 0.011 * W, pt = st + 0.034 * H, pcen = rot2(pl + pcw / 2, pt + pch / 2);   // the clipped photo card
    L.push(Object.assign({ id: n.id + '_photo', kind: 'procedural', gen: 'ix_polaroid', src: n.photo, crop: n.photo_crop, focus: n.photo_focus, w: pcw, h: pch, x: pcen[0], y: pcen[1], rot: n.rot, side: 0.03, top: 0.03, bottom: 0.24, paper: '#F2F2EF',
      gradeCss: 'saturate(0.7) contrast(1.05)', shadow: { blur: 6, dx: 0, dy: 3, alpha: 0.3 }, order: ord + 0.4, tags: ['photo', 'card'] }, base));
    const tx = pl + pcw + 0.012 * W, ty = pt + 0.012 * H, ts = t0 + n.bio_t, bsz = 21, bpitch = 1.36;
    const bio = SK.casefile_typewriter_title.expand(Object.assign(clone(SK.casefile_typewriter_title.params), { id: n.id + '_bio', t: ts, text: n.bio, x: 0, y: 0, cols: n.bio_cols, color: n.bio_color, cps: n.bio_cps, size: bsz, pitch: bpitch, order: ord + 0.5 }), E);
    bio.layers.forEach((l, i) => { const p = rot2(tx, ty + i * bsz * bpitch); l.x = p[0]; l.y = p[1]; l.rot = n.rot; L.push(Object.assign(l, base, { in: l.in })); }); times.push(...bio.times);
    const fy = pt + pch + 0.12 * H, fsz = 19, fpitch = 1.48;
    n.fields.forEach((f, k) => {
      const tf = SK.casefile_typewriter_title.expand(Object.assign(clone(SK.casefile_typewriter_title.params), { id: `${n.id}_f${k}`, t: t0 + n.fields_t[k % n.fields_t.length], text: f, cols: n.field_cols, color: n.field_color, cps: n.fields_cps, size: fsz, weight: 400, pitch: fpitch, glow: 0, order: ord + 0.5 }), E);
      tf.layers.forEach((l, i) => { const p = rot2(sl + 0.017 * W, fy + k * 0.1 * H + i * fsz * fpitch); l.x = p[0]; l.y = p[1]; l.rot = n.rot; L.push(Object.assign(l, base, { in: l.in })); }); times.push(...tf.times);
    });
    return { layers: L, sfx: [{ t: ts, sound: 'type_key', db: -14, times }] };
  },
};

// ── registration + inspection ─────────────────────────────────────────────────────────────────────────────────────
for (const id of Object.keys(SK)) if (!PRE_IDS.has(id)) MINE.add(id);
XC.intel = { CW, part, snap, snapFps, showT, shotCamera, shotOffset, velAt, scr, metrics, textW, imgEl, MINE, version: '1.0' };
})();
