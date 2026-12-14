// xedit/js/skills_intel_d.js — INTEL pack d: the createwadnan teaser devices of r04 (2034864654846218658: a portrait that
// fractures, a newspaper that flies in and is marked, stained and decoded) and r05 (2033784228912239108: the evidence desk).
// Studies: frontier_refs/xedit/study/r04 + r05 (STUDY.md, skills.json). Samples: replicas/r04_sikorski, replicas/r05_wallenberg.
//
// Runs on the WAD clock of skills_intel_c.js (wad_finish: 15 poses/s, the cadence restarts on every cut, scanlines, grain,
// vignette) — specs list "packs": ["intel_c", "intel_d"]. Every id here is new (no other pack defines it), so nothing is
// overridden; with another pack's specs every hook below is a pass-through (nothing registered = nothing drawn).
// What it adds without touching core.js:
//  • dynamic canvases (gen 'wd_dyn'): a procedural layer whose canvas is redrawn in XC.HOOK.pre when its discrete state
//    key changes (the curling page, the label box, the decode field, the brush stroke) — still a pure function of t.
//  • screen passes (XC.HOOK.post, before intel_c's finish): radial zoom blur, glitch blocks, glitch cuts, film scratches.
//  • decoded copies of spec images for the dyn canvases: S.wd = {decode: [image ids]}.
// The whole file is guarded: an error at load time is reported in window.__err_intel_d and never breaks a page that
// bundles every pack.
(function () {
'use strict';
try {
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, HOOK = XC.HOOK;
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr } = U;
const ease = U.ease, EASE = XC.EASE;
const TAU = Math.PI * 2, DEG = Math.PI / 180, OFPS = 30;
const clone = o => JSON.parse(JSON.stringify(o == null ? {} : o));
const wx = u => (u - 0.5) * W, wy = v => (v - 0.5) * H;            // frame fractions at camera identity → world px
const H3 = (i, k, s) => hash(i | 0, (k | 0) + 11, (s | 0) + 4049);
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const rst = x => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none';
  x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; x.shadowOffsetX = 0; x.shadowOffsetY = 0; x.imageSmoothingEnabled = true; };
const smooth = x => x * x * (3 - 2 * x);
const strSeed = s => U.strHash(String(s)) % 100003;
const PAL = { red: '#C8102E', red_hot: '#FF2030', red_txt: '#AA000E', cyan: '#3EE0D0', cyan_lo: '#34B0A5', orange: '#FF8A3A', ink: '#F2F2F2' };

// ── per-page registry (expand() fills it once per page build; selftest expands into a throw-away one) ─────────────────
const newReg = () => ({ dyn: [], defs: {}, passes: [], IMG: {}, seq: 0 });
let RG = newReg(), SB = null;
const R = E => (E && E.sandbox) ? (SB || (SB = newReg())) : RG;
const uid = (r, p) => `${p}_${++r.seq}`;
const IMG = id => RG.IMG[id] || null;

// ── decoded images for the dyn canvases (S.wd.decode), ready before XC.build ──────────────────────────────────────────
const _build = XC.build;
XC.build = function () {
  let ids = [], fonts = {};
  try { ids = (typeof S !== 'undefined' && S && S.wd && S.wd.decode) || []; fonts = (typeof S !== 'undefined' && S && S.wd && S.wd.fonts) || {}; } catch (e) { ids = []; fonts = {}; }
  if ((!ids.length && !Object.keys(fonts).length) || typeof Image === 'undefined') return _build ? _build() : undefined;
  const jobs = ids.map(id => new Promise(res => {
    const uri = (S.images || {})[id]; if (!uri || RG.IMG[id]) { res(); return; }
    const im = new Image();
    im.onload = () => { RG.IMG[id] = im; (im.decode ? im.decode() : Promise.resolve()).then(() => res(), () => res()); };
    im.onerror = () => res(); im.src = uri; }));
  // variable faces with their weight range (S.wd.fonts = {family: {uri, weight: '200 700'}}): a plain FontFace would be one weight
  for (const fam of Object.keys(fonts)) {
    try { const fd = fonts[fam], f = new FontFace(fam, `url(${fd.uri || fd})`, { weight: fd.weight || '100 900', style: 'normal' });
      document.fonts.add(f); jobs.push(f.load().catch(() => null)); } catch (e) { /* the family falls back */ } }
  let mine = null;
  mine = Promise.all(jobs).then(() => { if (_build) _build(); const w = window.__wait; return (w && w !== mine) ? w : undefined; });
  window.__wait = mine;
};

// ── dynamic canvases: gen 'wd_dyn' + XC.HOOK.pre ────────────────────────────────────────────────────────────────────────
// def: {key(t) → discrete state (string | number), draw(ctx, w, h, k, t), cw (max canvas px)}; drawn in layer-local WORLD px
// (the ctx is pre-scaled by k). Keep blur 0 / dof false on dyn layers (cached blur levels would go stale).
GEN.wd_dyn = (p, pw, ph) => {
  const def = RG.defs[p.dyn] || (SB && SB.defs[p.dyn]);
  const cw = def && def.cw ? Math.min(pw, def.cw) : pw, c = canvas(cw, cw * ph / pw), x = c.getContext('2d');
  x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high';
  const rec = { c, x, k: c.width / p.w, w: p.w, h: p.h, def, t0: fin(p.in, 0), t1: p.out, last: null, id: p.id };
  if (def && RG.defs[p.dyn] === def) {
    RG.dyn.push(rec);
    rec.run = t => { const key = def.key ? def.key(t) : 0; if (rec.last === key) return; rec.last = key;
      rst(x); x.clearRect(0, 0, c.width, c.height); x.setTransform(rec.k, 0, 0, rec.k, 0, 0); def.draw(x, rec.w, rec.h, rec.k, t, rec); rst(x); };
    rec.run(Math.max(0, fin(p.in, 0)) + 1e-4);
  }
  return c;
};
HOOK.pre.push(function (t) { for (const d of RG.dyn) { if (t < d.t0 - 1e-6 || (isFinite(d.t1) && t > d.t1 + 1e-6)) continue; d.run(t); } });
// a dyn layer spec: {id, x, y (world px of the anchor), w, h (world px), anchor, in, out, order, blend, keys, space, tags}
function dynLayer(E, o, def) {
  const r = R(E), id = o.dynid || uid(r, 'wdyn'); r.defs[id] = def;
  return Object.assign({ kind: 'procedural', gen: 'wd_dyn', dyn: id, dof: false, blur: 0, anchor: [0.5, 0.5], z: 1, opaque: false, tags: ['fx'] }, o, { id: o.id || id });
}

// ── screen passes: XC.HOOK.post (t = the clock's pose time, X = the visible canvas) ───────────────────────────────────────
function addPass(E, t0, t1, run) { if (!E.sandbox) R(E).passes.push({ t0, t1, run }); }
HOOK.post.push(function (t, X) {
  if (!RG.passes.length || !X) return;
  for (const p of RG.passes) if (t >= p.t0 - 1e-6 && t < p.t1 - 1e-6) { rst(X); p.run(X, t); rst(X); }
});
let SNAP = null, HALF = null, HALF2 = null, BAND = null, MOS = null, DOTP = null;
function snap(X) { if (!SNAP) SNAP = canvas(W, H); const s = SNAP.getContext('2d'); rst(s); s.globalCompositeOperation = 'copy'; s.drawImage(X.canvas, 0, 0); rst(s); return SNAP; }
// radial (zoom) blur about (cx, cy): n copies scaled 1 … 1+k, running mean at half resolution (scales ≥ 1 never show a rim)
function zoomBlur(X, k, n, cx, cy) {
  if (k < 0.003) return;
  const hw = W / 2, hh = H / 2; if (!HALF) { HALF = canvas(hw, hh); HALF2 = canvas(hw, hh); }
  const a = HALF.getContext('2d'), b = HALF2.getContext('2d'); rst(a); a.globalCompositeOperation = 'copy'; a.drawImage(X.canvas, 0, 0, hw, hh); rst(a);
  rst(b); const px = (cx == null ? 0.5 : cx) * hw, py = (cy == null ? 0.5 : cy) * hh;
  for (let i = 0; i < n; i++) { const s = 1 + k * (n > 1 ? i / (n - 1) : 0); b.globalAlpha = 1 / (i + 1); b.globalCompositeOperation = i ? 'source-over' : 'copy';
    b.drawImage(HALF, px - px * s, py - py * s, hw * s, hh * s); }
  // a weak blur is blended over the sharp frame (no half-resolution pop when the blur fades out)
  rst(b); rst(X); X.globalAlpha = cl(k / 0.03); X.drawImage(HALF2, 0, 0, W, H); rst(X);
}
// a fine dot screen (2-px dots) as a pattern
function dotPattern(X) { if (!DOTP) { const c = canvas(4, 4), x = c.getContext('2d'); x.fillStyle = 'rgba(0,0,0,0.55)'; x.fillRect(0, 0, 2, 2); x.fillRect(2, 2, 2, 2); DOTP = X.createPattern(c, 'repeat'); } return DOTP; }
// a tinted copy of a frame region drawn with 'screen' at (dx, dy) — one chroma fringe
function fringe(X, src, sx, sy, sw, sh, dx, dy, col, a) {
  if (!BAND) BAND = canvas(W, H); const b = BAND.getContext('2d'); rst(b); b.clearRect(0, 0, sw + 2, sh + 2);
  b.globalCompositeOperation = 'copy'; b.drawImage(src, sx, sy, sw, sh, 0, 0, sw, sh); b.globalCompositeOperation = 'multiply'; b.fillStyle = col; b.fillRect(0, 0, sw, sh);
  b.globalCompositeOperation = 'destination-in'; b.drawImage(src, sx, sy, sw, sh, 0, 0, sw, sh); rst(b);
  X.globalCompositeOperation = 'screen'; X.globalAlpha = a; X.drawImage(BAND, 0, 0, sw, sh, sx + dx, sy + dy, sw, sh); rst(X);
}
// a mosaic (pixelated) copy of a frame region: down by m, up with nearest neighbour
function mosaic(X, src, sx, sy, sw, sh, dx, dy, m) {
  const mw = Math.max(1, Math.round(sw / m)), mh = Math.max(1, Math.round(sh / m)); if (!MOS) MOS = canvas(W / 4, H / 4);
  const q = MOS.getContext('2d'); rst(q); q.clearRect(0, 0, mw + 1, mh + 1); q.drawImage(src, sx, sy, sw, sh, 0, 0, mw, mh);
  X.imageSmoothingEnabled = false; X.drawImage(MOS, 0, 0, mw, mh, sx + dx, sy + dy, sw, sh); X.imageSmoothingEnabled = true;
}
// 1-D value noise (cosine between knots every `scale` samples)
function vnoise(n, seed, scale) {
  const r = U.rng(seed), knots = []; for (let i = 0; i < n / scale + 3; i++) knots.push(r() * 2 - 1);
  const out = new Float32Array(n); for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), t = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = knots[k] * (1 - t) + knots[k + 1] * t; }
  return out;
}
const poseIdx = t => Math.round(t * OFPS);                         // the clock shows pose times k/30 (k even after each cut)

// ══ r04 · the portrait: mirror-tile reveal, glitch blocks / glitch cut, film scratches, fracture, negative window, giant
//    letters behind, word label box ════════════════════════════════════════════════════════════════════════════════════
// World convention (as intel_a / intel_c): camera x, y = the world point at the frame centre, zoom = scale; a photo is placed
// by its world box [x0, y0, w, h] (px at zoom 1). Fraction rects r = [u0, v0, u1, v1] are fractions of that photo.
const boxRect = (box, r) => [box[0] + r[0] * box[2], box[1] + r[1] * box[3], (r[2] - r[0]) * box[2], (r[3] - r[1]) * box[3]];

SK.mirror_tile_reveal = {
  family: 'intro', dur: 1.95, inputs: ['photo:portrait', 'point:detail (photo fractions)', 'point:end framing (world)'],
  doc: 'The film opens INSIDE a photo: an extreme, radially blurred close-up of a detail (a medal, a tie knot) rushes out and up until the face is revealed (log-scale zoom-out + tilt, exponential ease-out: 90 % of the travel in ~0.8 s, then a creep). Beyond the photo\'s edges the frame is filled with MIRRORED copies (AE Motion Tile, mirror edges), so the seam shows as a reflection. The radial blur follows the real zoom speed (strong in the first frames, gone by ~0.6 s).',
  params: { src: 'portrait', box: [-960, -540, 1920, 2370], mirror: ['r', 'b', 'br'], detail: [0.686, 0.778], zoom_from: 3.6, to: [0, 0], zoom_to: 0.92,
    tau: 0.35, tau_pan: 0.45, blur_gain: 1.0, blur_max: 0.14, order: 0, out: null, cut: true },
  example: { skill: 'mirror_tile_reveal', t: 0, dur: 1.95, src: 'portrait' },
  expand(n, E) {
    const t0 = n.t, t1 = t0 + n.dur, out = n.out != null ? +n.out : t1, b = n.box, L = [];
    const base = { kind: 'image', src: n.src, w: b[2], h: b[3], z: 1, dof: false, in: t0, out, order: n.order, tags: ['plate', 'photo', 'portrait'] };
    L.push(Object.assign({ id: n.id }, base, { x: b[0] + b[2] / 2, y: b[1] + b[3] / 2 }));
    const MIR = { r: [1, 0, true, 0], l: [-1, 0, true, 0], b: [0, 1, true, 180], t: [0, -1, true, 180], br: [1, 1, false, 180], bl: [-1, 1, false, 180], tr: [1, -1, false, 180], tl: [-1, -1, false, 180] };
    for (const m of n.mirror || []) { const q = MIR[m]; if (!q) continue;
      L.push(Object.assign({ id: `${n.id}_m${m}` }, base, { x: b[0] + b[2] / 2 + q[0] * (b[2] - 0.5), y: b[1] + b[3] / 2 + q[1] * (b[3] - 0.5), flip: q[2], rot: q[3], order: n.order - 0.01 })); }
    // the camera: log-scale zoom + the centre path, both exponential ease-outs normalised to land at t1
    const P0 = [b[0] + n.detail[0] * b[2], b[1] + n.detail[1] * b[3]], P1 = n.to, lz0 = Math.log(n.zoom_from), lz1 = Math.log(n.zoom_to);
    const prof = (s, tau) => (1 - Math.exp(-s / tau)) / (1 - Math.exp(-n.dur / tau));
    const cam = [], f0 = Math.round(t0 * OFPS), f1 = Math.round(t1 * OFPS);
    for (let f = f0; f <= f1; f++) { const s = Math.min(n.dur, f / OFPS - t0), pz = prof(s, n.tau), pp = prof(s, n.tau_pan);
      cam.push({ t: f / OFPS, x: mix(P0[0], P1[0], pp), y: mix(P0[1], P1[1], pp), zoom: Math.exp(mix(lz0, lz1, pz)), rot: 0, d: 0, sx: 0, sy: 0, ease: f === f0 && n.cut ? 'hold' : 'linear' }); }
    // radial blur from the zoom speed (relative scale change per output frame)
    const rate = s => Math.abs(lz1 - lz0) * Math.exp(-s / n.tau) / n.tau / (1 - Math.exp(-n.dur / n.tau));
    addPass(E, t0, t1, (X, t) => { const k = Math.min(n.blur_max, n.blur_gain * rate(t - t0) / OFPS); zoomBlur(X, k, Math.max(3, Math.min(10, Math.ceil(k * 80))), 0.5, 0.5); });
    return { layers: L, camera: cam, post: {}, sfx: [{ t: t0, sound: 'wind', db: -14 }] };
  },
};

SK.glitch_blocks = {
  family: 'atmosphere', dur: 0.35, inputs: ['frame'],
  doc: 'A warning tremor: small horizontal slivers of the picture jump sideways with cyan / orange colour fringes for one pose at a time, a few bursts (mostly around the face), before a glitch cut.',
  params: { times: null, bursts: 3, frames_each: 2, blocks: [4, 9], area: [0.25, 0.12, 0.75, 0.62], block_h: [0.008, 0.03], block_w: [0.05, 0.3], shift_w: [0.01, 0.06],
    colors: ['#3EE0D0', '#FF8A3A'], fringe_px: 3, seed: 7 },
  example: { skill: 'glitch_blocks', t: 1.6, dur: 0.35 },
  expand(n, E) {
    const times = n.times || Array.from({ length: n.bursts }, (_, i) => n.t + (n.dur * i) / Math.max(1, n.bursts));
    times.forEach((tb, bi) => addPass(E, tb, tb + n.frames_each / OFPS, (X, t) => {
      const S = snap(X), r = U.rng(strSeed(n.seed + ':' + bi) + poseIdx(t)), nb = Math.round(mix(n.blocks[0], n.blocks[1], r()));
      for (let i = 0; i < nb; i++) {
        const bw = W * mix(n.block_w[0], n.block_w[1], r()), bh = Math.max(2, H * mix(n.block_h[0], n.block_h[1], r()));
        const bx = W * mix(n.area[0], n.area[2], r()) - bw / 2, by = H * mix(n.area[1], n.area[3], r()), sh = W * mix(n.shift_w[0], n.shift_w[1], r()) * (r() < 0.5 ? -1 : 1);
        X.drawImage(S, bx, by, bw, bh, bx + sh, by, bw, bh);
        fringe(X, S, Math.max(0, bx), by, Math.min(bw, W - Math.max(0, bx)), bh, sh - n.fringe_px, 0, n.colors[0], 0.75);
        fringe(X, S, Math.max(0, bx), by, Math.min(bw, W - Math.max(0, bx)), bh, sh + n.fringe_px, 0, n.colors[1], 0.6);
      }
    }));
    return { layers: [], camera: [], post: {}, sfx: times.map(tb => ({ t: tb, sound: 'glitch', db: -18 })) };
  },
};

SK.glitch_cut = {
  family: 'transition', dur: 0.134, inputs: ['shot:A', 'shot:B'],
  doc: 'For two poses the picture tears around a cut: a wide horizontal band is displaced and mosaic-pixelated under a dot screen, red / cyan chroma smears inside it, a thinner band slips the other way, dark blocks at the edges (option: vertical datamosh streaks). Changes framing on the same asset with a "corrupted file" feel.',
  params: { frames: 4, band_h: 0.3, band_y: [0.22, 0.62], shift: [0.04, 0.15], mosaic_px: 12, dark_blocks: 2, chroma_px: 6, streak: false, streak_x: [0.35, 0.95], seed: 3, sound: true },
  example: { skill: 'glitch_cut', t: 2.0, frames: 4 },
  expand(n, E) {
    addPass(E, n.t, n.t + n.frames / OFPS, (X, t) => {
      const S = snap(X), r = U.rng(strSeed(n.seed + ':gc') + poseIdx(t) * 13);
      const y0 = H * mix(n.band_y[0], n.band_y[1], r()), bh = H * n.band_h * mix(0.8, 1.2, r()), dx = -W * mix(n.shift[0], n.shift[1], r());
      mosaic(X, S, 0, y0, W, bh, dx, 0, n.mosaic_px); mosaic(X, S, 0, y0, -dx + 2, bh, W + dx, 0, n.mosaic_px);       // the band + its wrap
      X.fillStyle = dotPattern(X); X.globalAlpha = 0.3; X.fillRect(0, y0, W, bh); rst(X);
      fringe(X, S, 0, y0, W, bh, dx + n.chroma_px, 0, '#FF2020', 0.55); fringe(X, S, 0, y0, W, bh, dx - n.chroma_px, 0, '#20E0FF', 0.45);
      const y1 = H * mix(0.05, 0.9, r()), bh2 = H * mix(0.03, 0.07, r()), dx2 = W * mix(0.02, 0.07, r());
      X.drawImage(S, 0, y1, W, bh2, dx2, y1, W, bh2);
      for (let i = 0; i < n.dark_blocks; i++) { const w = W * mix(0.12, 0.3, r()), h = H * mix(0.08, 0.2, r()), left = r() < 0.5;
        X.fillStyle = 'rgba(0,0,0,0.6)'; X.fillRect(left ? 0 : W - w, H * mix(0.1, 0.8, r()), w, h); }
      if (n.streak) { const sy = H * mix(0.2, 0.7, r()), xa = W * n.streak_x[0], xb = W * n.streak_x[1];
        X.globalAlpha = 0.85; X.drawImage(S, xa, sy, xb - xa, 3, xa, 0, xb - xa, H); rst(X);
        fringe(X, S, xa, sy, xb - xa, 3, 4, 0, '#20E0FF', 0.3); }
    });
    return { layers: [], camera: [], post: {}, sfx: n.sound ? [{ t: n.t, sound: 'glitch', db: -14 }] : [] };
  },
};

SK.film_scratches = {
  family: 'grade', dur: 10, inputs: ['frame'],
  doc: 'Thin vertical film scratches: 1-2 px light lines at random x, alive 1-3 poses, a few per second, plus rare dust specks (the r04 variant of vertical_scanlines; the grille itself comes from wad_finish).',
  params: { rate: 1.5, alpha: [0.25, 0.55], life: [1, 3], specks: 0.6, seed: 9 },
  example: { skill: 'film_scratches', t: 0, dur: 14 },
  expand(n, E) {
    const r = U.rng(strSeed(n.seed + ':sc')), ev = []; let t = n.t;
    while (t < n.t + n.dur) { t += -Math.log(1 - r() * 0.999) / Math.max(0.05, n.rate);
      ev.push({ t: Math.round(t * 15) / 15, life: Math.round(mix(n.life[0], n.life[1] + 0.99, r())) / 15, x: r() * W, a: mix(n.alpha[0], n.alpha[1], r()), w: r() < 0.7 ? 1 : 2,
        slant: (r() - 0.5) * 6, y0: r() < 0.6 ? 0 : r() * H * 0.5, y1: r() < 0.6 ? H : H * (0.5 + r() * 0.5), speck: r() < n.specks, sx: r() * W, sy: r() * H }); }
    addPass(E, n.t, n.t + n.dur, (X, tt) => {
      for (const e of ev) { if (tt < e.t - 1e-6 || tt >= e.t + e.life - 1e-6) continue;
        X.globalAlpha = e.a; X.strokeStyle = '#E8E8E8'; X.lineWidth = e.w; X.beginPath(); X.moveTo(e.x, e.y0); X.lineTo(e.x + e.slant, e.y1); X.stroke();
        if (e.speck) { X.globalAlpha = e.a * 0.8; X.fillStyle = '#E0E0E0'; X.beginPath(); X.arc(e.sx, e.sy, 1.6, 0, TAU); X.fill(); } }
      rst(X);
    });
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};

SK.portrait_fracture = {
  family: 'person', dur: 2.6, inputs: ['photo:cyan gradient-map copy', 'photo:red gradient-map copy (same photo, same size)', 'rect:photo box', 'rects:strips'],
  doc: 'The face FRACTURES: rectangular strips cut from the same portrait reappear slightly enlarged and offset over it, each split-toned cyan on one side and red on the other (a hard split), no shadow, no border; they cut on in waves (hair, then mouth / chin / collar) and jump to new offsets every 2-4 frames. The contested person: the victim, the defector, the purged official.',
  params: { cyan: 'portrait_cyan', red: 'portrait_red', box: [-960, -540, 1920, 2370],
    strips: [{ r: [0.36, 0.04, 0.56, 0.17], at: 0, scale: 1.15, split: 0.5 }, { r: [0.45, 0.31, 0.66, 0.40], at: 0.8, scale: 1.2, split: 0.55, left: 'red' }],
    jump: [2, 4], offset: [0.01, 0.05], up: [0.004, 0.02], seed: 3, order: 3, out: null },
  example: { skill: 'portrait_fracture', t: 2.4, dur: 2.6 },
  expand(n, E) {
    const out = n.out != null ? +n.out : n.t + n.dur, b = n.box, L = [];
    n.strips.forEach((s, i) => {
      const ts = n.t + fin(s.at, 0); if (ts >= out) return;
      const r = s.r, k = 1 / fin(s.scale, 1.15), cx = (r[0] + r[2]) / 2, cy = (r[1] + r[3]) / 2, hw = (r[2] - r[0]) / 2 * k, hh = (r[3] - r[1]) / 2 * k;
      const cr = [cx - hw, cy - hh, cx + hw, cy + hh], sp = cl(fin(s.split, 0.5), 0.1, 0.9), cs = cr[0] + (cr[2] - cr[0]) * sp;
      const [X0, Y0, Rw, Rh] = boxRect(b, r), Xs = X0 + Rw * sp;
      const rr = U.rng(strSeed(n.seed + ':strip' + i)), kx = [[ts - 1e-3, 0, 'hold']], ky = [[ts - 1e-3, 0, 'hold']];
      for (let tj = ts; tj < out - 1e-6;) {
        const dx = -W * mix(n.offset[0], n.offset[1], rr()) * (rr() < 0.72 ? 1 : -1), dy = -H * mix(n.up[0], n.up[1], rr()) * (rr() < 0.7 ? 1 : -1);
        kx.push([tj, dx, 'hold']); ky.push([tj, dy, 'hold']); tj += Math.round(mix(n.jump[0], n.jump[1] + 0.99, rr())) / OFPS; }
      const leftSrc = s.left === 'red' ? n.red : n.cyan, rightSrc = s.left === 'red' ? n.cyan : n.red;
      const base = { kind: 'image', z: 1, dof: false, in: ts, out, h: Rh, y: Y0 + Rh / 2, order: n.order + i * 0.01, keys: { dx: kx, dy: ky }, tags: ['fx', 'fracture'] };
      L.push(Object.assign({ id: `${n.id}_${i}a`, src: leftSrc, crop: [cr[0], cr[1], cs, cr[3]], w: Xs - X0, x: (X0 + Xs) / 2 }, clone(base)));
      L.push(Object.assign({ id: `${n.id}_${i}b`, src: rightSrc, crop: [cs, cr[1], cr[2], cr[3]], w: X0 + Rw - Xs, x: (Xs + X0 + Rw) / 2 }, clone(base)));
    });
    const waves = [...new Set(n.strips.map(s => +(n.t + fin(s.at, 0)).toFixed(3)))];
    return { layers: L, camera: [], post: {}, sfx: waves.map((t, i) => ({ t, sound: i ? 'glitch' : 'sub_drop', db: i ? -16 : -10 })) };
  },
};

SK.negative_window = {
  family: 'photo', dur: 2.1, inputs: ['photo:negative copy (same photo, same size)', 'rect:photo box', 'rect:window'],
  doc: 'A flat grey rectangle covers the eye area, flickers, then becomes a window onto the face in photographic NEGATIVE (inverted luminance, faintly cyan, slightly enlarged and offset), with a thin light edge on its left; it jumps with the fracture strips. The hidden side of a person: double life, secret files, the official version vs the truth.',
  params: { neg: 'portrait_neg', box: [-960, -540, 1920, 2370], r: [0.43, 0.17, 0.62, 0.36], scale: 1.15, shift: [-0.02, 0], seq: ['grey', 'grey', 'neg', 'grey', 'off', 'neg'],
    grey: '#7A7A7A', grey_alpha: 0.85, edge: '#DCE8E8', jump: [2, 4], offset: [0.004, 0.018], seed: 5, order: 3.5, out: null },
  example: { skill: 'negative_window', t: 2.88, dur: 2.1 },
  expand(n, E) {
    const out = n.out != null ? +n.out : n.t + n.dur, b = n.box, r = n.r, [X0, Y0, Rw, Rh] = boxRect(b, r);
    const k = 1 / n.scale, cx = (r[0] + r[2]) / 2 - n.shift[0] * W / b[2], cy = (r[1] + r[3]) / 2 - n.shift[1] * H / b[3], hw = (r[2] - r[0]) / 2 * k, hh = (r[3] - r[1]) / 2 * k;
    const p = 1 / 15, gk = [[n.t - 1e-3, 0, 'hold']], nk = [[n.t - 1e-3, 0, 'hold']];
    n.seq.forEach((s, i) => { gk.push([n.t + i * p, s === 'grey' ? n.grey_alpha : 0, 'hold']); nk.push([n.t + i * p, s === 'neg' ? 1 : 0, 'hold']); });
    nk.push([n.t + n.seq.length * p, 1, 'hold']); gk.push([n.t + n.seq.length * p, 0, 'hold']);
    const rr = U.rng(strSeed(n.seed + ':nw')), kx = [[n.t - 1e-3, 0, 'hold']], ky = [[n.t - 1e-3, 0, 'hold']];
    for (let tj = n.t; tj < out - 1e-6;) { kx.push([tj, W * mix(n.offset[0], n.offset[1], rr()) * (rr() < 0.5 ? -1 : 1), 'hold']); ky.push([tj, H * mix(0, n.offset[1], rr()) * (rr() < 0.5 ? -1 : 1), 'hold']);
      tj += Math.round(mix(n.jump[0], n.jump[1] + 0.99, rr())) / OFPS; }
    const base = { z: 1, dof: false, in: n.t, out, x: X0 + Rw / 2, y: Y0 + Rh / 2, tags: ['fx', 'negative'] };
    return { layers: [
      Object.assign({ id: n.id + '_neg', kind: 'image', src: n.neg, crop: [cx - hw, cy - hh, cx + hw, cy + hh], w: Rw, h: Rh, order: n.order, keys: { op: nk, dx: kx, dy: ky } }, base),
      Object.assign({ id: n.id + '_edge', kind: 'rect', w: 2.2, h: Rh, fill: n.edge, order: n.order + 0.01, keys: { op: nk, dx: kx, dy: ky } }, base, { x: X0 + 1.1 }),
      Object.assign({ id: n.id + '_grey', kind: 'rect', w: Rw, h: Rh, fill: n.grey, order: n.order + 0.02, keys: { op: gk, dx: kx, dy: ky } }, base)],
      camera: [], post: {}, sfx: [{ t: n.t, sound: 'impact', db: -16 }] };
  },
};

// a single glyph (heavy condensed face, optionally squeezed horizontally) — the giant letters behind
GEN.wd_glyph = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400);
  x.font = `${p.weight || 400} ${fin(p.size, 600) * k}px "${p.font || 'Bebas Neue'}", "Anton", sans-serif`; x.textAlign = 'center'; x.textBaseline = 'alphabetic';
  x.save(); x.translate(pw / 2, ph / 2 + fin(p.cap_px, 400) * k / 2); x.scale(fin(p.xscale, 1), 1); x.fillStyle = p.color || '#A0A0A0'; x.fillText(String(p.ch || 'A'), 0, 0); x.restore();
  return c;
};
let _mx = null;
const mctx = () => { if (!_mx) _mx = canvas(8, 8).getContext('2d'); return _mx; };
function fontMetrics(font, weight, size) {
  const m = mctx(); m.font = `${weight || 400} ${size}px "${font}"`; m.letterSpacing = '0px';
  const a = m.measureText('H'), d = m.measureText('0');
  return { cap: a.actualBoundingBoxAscent || size * 0.7, digit: d.actualBoundingBoxAscent || size * 0.7 };
}
SK.giant_letters_behind = {
  family: 'text', dur: 2.2, inputs: ['text:initials or year'],
  doc: 'Huge grey condensed letters (the subject\'s initials, a year, a code name) pop on one by one in random order beside the face — one pose each, no fade — semi-transparent in SCREEN blend so the photo shows through; one letter may flicker off once. The name as background texture while the hook sits on top.',
  params: { text: '1943', font: 'Bebas Neue', weight: 400, x0: 0.56, x1: 0.93, cy: 0.5, cap: 0.56, xscale: 0.62, color: '#A0A0A0', alpha: 0.6, blend: 'screen', per: 0.0667, flick: true, seed: 5, order: 2.5, out: null },
  example: { skill: 'giant_letters_behind', t: 2.8, text: 'JFK' },
  expand(n, E) {
    const out = n.out != null ? +n.out : n.t + n.dur, chars = [...String(n.text)], m = mctx();
    const fm = fontMetrics(n.font, n.weight, 200), capPx = n.cap * H, size = 200 * capPx / (/^\d+$/.test(n.text) ? fm.digit : fm.cap);
    m.font = `${n.weight} ${size}px "${n.font}"`; m.letterSpacing = '0px';
    let adv = chars.map(c => m.measureText(c).width * n.xscale), tot = adv.reduce((a, v) => a + v, 0), xs = n.xscale;
    const want = (n.x1 - n.x0) * W; if (tot > want) { const f = want / tot; adv = adv.map(a => a * f); xs *= f; tot = want; }
    const rnd = U.rng(strSeed(n.seed + ':' + n.text)), order = chars.map((_, i) => i).sort(() => rnd() - 0.5), L = [], sfx = [];
    let X = wx(n.x0) + (want - tot) / 2;
    chars.forEach((ch, i) => {
      const w = adv[i], cx = X + w / 2; X += w; if (ch === ' ') return;
      const ts = n.t + order.indexOf(i) * n.per, ops = [[ts - 1e-3, 0, 'hold'], [ts, 1, 'hold']];
      if (n.flick && order.indexOf(i) === 1) ops.push([ts + 4 * n.per, 0, 'hold'], [ts + 5 * n.per, 1, 'hold']);
      L.push({ id: `${n.id}_${i}`, kind: 'procedural', gen: 'wd_glyph', ch, font: n.font, weight: n.weight, size, cap_px: capPx, xscale: xs, color: n.color, w: w * 1.3 + 20, h: capPx * 1.5,
        x: cx, y: wy(n.cy), z: 1, dof: false, in: ts - 0.01, out, op: n.alpha, blend: n.blend, order: n.order, keys: { op: ops }, tags: ['text', 'giant'] });
      sfx.push({ t: ts, sound: 'impact', db: -20 });
    });
    return { layers: L, camera: [], post: {}, sfx };
  },
};

SK.word_label_box = {
  family: 'text', dur: 1.2, inputs: ['text:words[]', 'audio:hit_times'],
  doc: 'The hook question on a red label: a thin red sliver opens into a box and white words appear in it one at a time on the music hits (each fades in from a 6 px blur over one pose), the box growing to fit (ease-out over 3 frames), a pink-red glow spilling over the photo under it. Left-anchored at (x, y) in frame fractions; lives in the world (moves with the camera).',
  params: { words: ['Who', 'Killed', 'Him?'], times: null, x: 0.52, y: 0.505, font: 'InterVar', weight: 400, cap_h: 0.045, color: '#F2F2F2', box: '#C8102E', box_alpha: 0.9,
    glow: '#FF2030', glow_px: 38, glow_alpha: 0.75, pad_em: 0.35, open: 0.08, grow: 0.1, word_dur: 0.067, word_blur: 6, order: 6, out: null },
  example: { skill: 'word_label_box', t: 3.28, words: ['Who', 'Killed', 'Him?'], times: [3.36, 3.6, 3.92] },
  expand(n, E) {
    const out = n.out != null ? +n.out : n.t + n.dur, words = n.words.map(String), times = n.times || words.map((_, i) => n.t + n.open + i * 0.25);
    const fm = fontMetrics(n.font, n.weight, 200), fs = 200 * n.cap_h * H / fm.cap, m = mctx(); m.font = `${n.weight} ${fs}px "${n.font}"`; m.letterSpacing = '0px';
    const ww = words.map(w => m.measureText(w).width), sp = m.measureText(' ').width, pad = n.pad_em * fs, bh = fs * 1.32;
    const widths = words.map((_, i) => pad * 2 + ww.slice(0, i + 1).reduce((a, v) => a + v, 0) + sp * i), wmax = widths[widths.length - 1];
    const G = n.glow_px * 2.2, cw = wmax + 2 * G, ch = bh + 2 * G;
    // the box starts growing a moment before each hit and the word is already 60 % there ON the hit (the pose that shows the hit)
    const lead = Math.min(0.03, n.grow * 0.3), g0 = i => times[i] - lead;
    const boxW = t => { let w = 6; if (t < n.t) return 0; for (let i = 0; i < words.length; i++) { if (t < g0(i)) break; const prev = i ? widths[i - 1] : 6;
      w = mix(prev, widths[i], EASE.outCubic(cl((t - g0(i)) / Math.max(1e-3, n.grow)))); } return w; };
    const wordA = (t, i) => t < times[i] - 1e-6 ? 0 : cl(0.6 + 0.4 * (t - times[i]) / Math.max(1e-3, n.word_dur));
    const def = { cw: 2400,
      key: t => Math.round((t - n.t) * OFPS),
      draw(x, w, h, k, t) {
        const bw = boxW(t); if (bw <= 0) return;
        x.fillStyle = rgba(n.box, n.box_alpha); x.shadowColor = rgba(n.glow, n.glow_alpha); x.shadowBlur = n.glow_px * k;
        x.fillRect(G, G, bw, bh); x.fillRect(G, G, bw, bh); x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)';
        x.font = `${n.weight} ${fs}px "${n.font}"`; x.textBaseline = 'middle'; x.fillStyle = n.color;
        let X = G + pad;
        words.forEach((wd, i) => { const a = wordA(t, i); if (a > 0) { const bl = n.word_blur * (1 - a); x.globalAlpha = a; x.filter = bl > 0.2 ? `blur(${(bl * k).toFixed(2)}px)` : 'none';
          x.fillText(wd, X, G + bh / 2 + fs * 0.04); x.filter = 'none'; x.globalAlpha = 1; } X += ww[i] + sp; });
      } };
    const L = dynLayer(E, { id: n.id, x: wx(n.x) - G, y: wy(n.y), w: cw, h: ch, anchor: [0, 0.5], in: n.t, out, order: n.order, tags: ['text', 'label'] }, def);
    return { layers: [L], camera: [], post: {}, sfx: times.map(t => ({ t, sound: 'impact', db: -14 })) };
  },
};

// ══ r04 · the document: newspaper fly-in (page curl), red flush, dry-brush stroke, marker ellipse + slash, decode field ═══════
// the page curl (AE CC Page Turn feel): the sheet is flat up to the fold at xf = (1 - curl)·pw; past it the paper wraps a
// vertical cylinder of radius r toward the viewer (front side foreshortened and shaded), turns over (its BACK shows: paper
// tone + the print seen through, mirrored) and lies flat on top beyond half a turn. Slices are drawn from the fold outward
// (height grows with arc length → the painter's order is right).
function drawCurledPage(x, im, M, pw, ph, curl, o, k) {
  const iw = im.naturalWidth || im.width, ih = im.naturalHeight || im.height, sx = iw / pw, xf = (1 - cl(curl)) * pw;
  const r = Math.max(6, o.radius * pw * (0.55 + 0.45 * cl(curl))), stot = pw - xf;
  // one turn and a half is visible (the rest of a long curl is rolled up inside the tube): θ ≤ π/2 front, π/2 … 3π/2 back
  const proj = s => { const th = s / r; if (th > 1.5 * Math.PI) return null;
    return { x: xf + r * Math.sin(th), back: th > Math.PI / 2, shade: th > Math.PI / 2 ? 0.7 - 0.27 * Math.cos(th) : 1 - 0.42 * Math.sin(th) }; };
  const thm = stot / r, xmax = stot <= 0 ? pw : (thm < Math.PI / 2 ? xf + r * Math.sin(thm) : xf + r);
  const xmin = Math.min(0, thm > Math.PI ? xf + r * Math.sin(Math.min(thm, 1.5 * Math.PI)) : 0);
  if (o.shadow > 0) {                                                // the drop shadow of the page's footprint on the scene
    x.save(); x.shadowColor = `rgba(0,0,0,${o.shadow})`; x.shadowBlur = o.shadow_px * k; x.shadowOffsetX = o.shadow_dx * k; x.shadowOffsetY = o.shadow_dy * k;
    x.fillStyle = o.paper_back; x.fillRect(M + xmin, M, xmax - xmin, ph); x.restore(); }
  if (xf > 0.5) x.drawImage(im, 0, 0, xf * sx, ih, M, M, xf, ph);
  if (stot <= 0.5) return;
  const cast = Math.min(1, curl * 3) * 0.35;                         // the lifted paper darkens the sheet next to the fold
  const xe = Math.min(xf, thm > Math.PI ? xf + r * Math.sin(Math.min(thm, 1.5 * Math.PI)) : xf);
  if (xe > 1) { const g = x.createLinearGradient(M + xe - 0.8 * r, 0, M + xe, 0); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(0,0,0,${cast})`); x.fillStyle = g; x.fillRect(M + Math.max(0, xe - 0.8 * r), M, Math.min(0.8 * r, xe), ph); }
  const N = Math.max(8, Math.min(90, Math.ceil(stot / 6))), ds = stot / N;
  for (let i = 0; i < N; i++) {
    const s0 = i * ds, s1 = (i + 1) * ds, a = proj(s0), b = proj(s1); if (!a || !b) break;
    const back = a.back && b.back, sh = (a.shade + b.shade) / 2;
    const x0 = Math.min(a.x, b.x), wd = Math.abs(b.x - a.x) + 0.7, srcX = (xf + s0) * sx, srcW = Math.max(1, ds * sx);
    if (!back) { x.drawImage(im, srcX, 0, srcW, ih, M + x0, M, wd, ph); }
    else { x.fillStyle = o.paper_back; x.fillRect(M + x0, M, wd, ph);
      x.save(); x.globalAlpha = o.back_alpha; x.translate(M + Math.max(a.x, b.x), 0); x.scale(-1, 1); x.drawImage(im, srcX, 0, srcW, ih, 0, M, wd, ph); x.restore(); }
    if (sh < 0.995) { x.fillStyle = `rgba(0,0,0,${(1 - sh).toFixed(3)})`; x.fillRect(M + x0, M, wd, ph); }
  }
}
SK.newspaper_fly_in = {
  family: 'document', dur: 0.64, inputs: ['scan:newspaper page (decoded: S.wd.decode)', 'scan:clipping (optional)', 'layer:background to dim'],
  doc: 'The moment the news broke: a REAL newspaper page tumbles in from the top-left corner, curled through 3D (page-turn curl, its back with the print showing through mirrored), unrolling as it travels and rotating from -40 degrees to flat, lands centred over the dimmed photo with a 1 % settle and a drop shadow; a second clipping slides in under its bottom-right corner on the last frames.',
  params: { page: 'page', land: [0, 0, 1272], from: [-1450, -980], rot_from: -40, scale_from: 0.8, curl_from: 0.8, radius: 0.085, settle: 0.07, overshoot: 0.012,
    pos_ease: 'outQuad', rot_ease: 'outCubic', curl_pow: 1.3, back_alpha: 0.5, paper_back: '#D3D0C8', shadow: 0.55, shadow_px: 26, shadow_dx: 8, shadow_dy: 18, clip: null, clip_rect: [380, 300, 420], clip_rot: -6, clip_from: [160, 120], clip_at: 0.6,
    clip_shadow: 0.5, dim_to: 0.7, order: 5, out: null },
  example: { skill: 'newspaper_fly_in', t: 5.52, page: 'page' },
  expand(n, E) {
    const info = E.img(n.page), asp = info ? info.aspect : 1.39, pw = n.land[2], ph = pw / asp, M = Math.ceil(n.shadow_px * 2.6 + Math.max(n.shadow_dx, n.shadow_dy));
    const t0 = n.t, t1 = t0 + n.dur, ts = t1 + n.settle, out = n.out != null ? +n.out : Infinity, L = [];
    const lin = t => cl((t - t0) / n.dur), pos = t => ease(n.pos_ease, lin(t)), rotp = t => ease(n.rot_ease, lin(t)), curlAt = t => n.curl_from * Math.pow(1 - lin(t), n.curl_pow);
    const kx = [], ky = [], kr = [], ks = [];
    for (let f = Math.round(t0 * OFPS); f <= Math.round(t1 * OFPS); f++) { const t = f / OFPS, p = pos(t);
      kx.push([t, mix(n.from[0], n.land[0], p), 'linear']); ky.push([t, mix(n.from[1], n.land[1], p), 'linear']); kr.push([t, n.rot_from * (1 - rotp(t)), 'linear']);
      ks.push([t, mix(n.scale_from, 1, p), 'linear']); }
    ks.push([t1 + n.settle * 0.5, 1 + n.overshoot, 'smooth'], [ts, 1, 'smooth']);
    const o = { radius: n.radius, back_alpha: n.back_alpha, paper_back: n.paper_back, shadow: n.shadow, shadow_px: n.shadow_px, shadow_dx: n.shadow_dx, shadow_dy: n.shadow_dy };
    const def = { cw: 3000, key: t => Math.round(curlAt(t) * 400),
      draw(x, w, h, k, t) { const im = IMG(n.page); if (!im) { x.fillStyle = '#ddd'; x.fillRect(M, M, pw, ph); return; } drawCurledPage(x, im, M, pw, ph, curlAt(t), o, k); } };
    L.push(dynLayer(E, { id: n.id, x: n.land[0], y: n.land[1], w: pw + 2 * M, h: ph + 2 * M, anchor: [0.5, 0.5], in: t0, out, order: n.order, keys: { x: kx, y: ky, rot: kr, scale: ks }, tags: ['doc', 'page'] }, def));
    if (n.clip && E.img(n.clip)) {
      const ci = E.img(n.clip), cw = n.clip_rect[2], tc = t0 + n.dur * n.clip_at;
      L.push({ id: n.id + '_clip', kind: 'image', src: n.clip, x: n.clip_rect[0], y: n.clip_rect[1], w: cw, h: cw / ci.aspect, rot: n.clip_rot, z: 1, dof: false, in: tc, out, order: n.order - 0.1,
        shadow: { blur: 16, dx: 4, dy: 10, alpha: n.clip_shadow }, keys: { dx: [[tc, n.clip_from[0]], [t1, 0, 'outCubic']], dy: [[tc, n.clip_from[1]], [t1, 0, 'outCubic']] }, tags: ['doc', 'clip'] });
    }
    if (n.dim_to < 1) L.push({ id: n.id + '_dim', kind: 'fill', color: '#000000', z: 1, in: t0, out, order: n.order - 0.5, op: 1, alpha: 1,
      keys: { op: [[t0, 0], [t1, 1 - n.dim_to, 'smooth']] }, tags: ['fx', 'dim'] });
    return { layers: L, camera: [], post: {}, sfx: [{ t: t0 - 0.1, sound: 'paper_whoosh', db: -12 }, { t: t1, sound: 'page_flip', db: -14 }] };
  },
};

SK.red_flush = {
  family: 'grade', dur: 0.24, inputs: ['rect:document'],
  doc: 'The white newsprint turns pink and then red while the black type stays black: a red fill multiplied over the document rect, ramping 0 → amount linearly. Blood / violence implied on a document without showing anything graphic.',
  params: { rect: [0, 0, 1272, 914], rot: 0, color: '#E0102A', amount: 0.35, blend: 'multiply', order: 7, out: null },
  example: { skill: 'red_flush', t: 7.36, rect: [0, 0, 1000, 720] },
  expand(n, E) {
    const r = n.rect, out = n.out != null ? +n.out : Infinity;
    return { layers: [{ id: n.id, kind: 'rect', x: r[0], y: r[1], w: r[2], h: r[3], rot: n.rot, fill: n.color, blend: n.blend, z: 1, dof: false, in: n.t, out, order: n.order,
      keys: { op: [[n.t - 1e-3, 0, 'hold'], [n.t, 0], [n.t + n.dur, n.amount, 'linear']] }, tags: ['fx', 'flush'] }], camera: [], post: {}, sfx: [{ t: n.t, sound: 'impact', db: -12 }] };
  },
};

// the dry brush: a ragged band + bristle streaks + dry gaps, drawn once per skill instance (cached by seed and size)
const BRUSH = {};
function brushTexture(cw, ch, seed, col) {
  const key = `${cw}x${ch}|${seed}|${col}`; if (BRUSH[key]) return BRUSH[key];
  const c = canvas(cw, ch), x = c.getContext('2d'), r = U.rng(strSeed(seed)), mid = ch / 2, half = ch * 0.4;
  const nT = vnoise(cw + 2, seed + 'a', 70), nB = vnoise(cw + 2, seed + 'b', 70);
  // the solid body: its edges undulate slowly (the bristle zone beyond them is drawn as streaks)
  const top = i => mid - half * (0.74 + 0.1 * nT[i]), bot = i => mid + half * (0.74 + 0.1 * nB[i]);
  x.fillStyle = col; x.beginPath(); x.moveTo(0, top(0));
  for (let i = 0; i <= cw; i += 3) x.lineTo(i, top(i)); for (let i = cw; i >= 0; i -= 3) x.lineTo(i, bot(i)); x.closePath(); x.fill();
  // the dry-brush bristle zones: horizontal streaks 1-3 px tall, densest at the body edge, thinning outward (streak length ~ exp)
  const zone = half * 0.42;
  for (let side = -1; side <= 1; side += 2) {
    const n = Math.round(cw * ch / 900);
    for (let k = 0; k < n; k++) {
      const d = Math.pow(r(), 1.7) * zone, x0 = r() * cw, L = Math.min(cw - x0, -Math.log(1 - r() * 0.995) * cw * 0.09 * (1 - d / zone * 0.6));
      const i0 = Math.min(cw, Math.max(0, Math.round(x0))), yb = side < 0 ? top(i0) - d : bot(i0) + d;
      x.fillStyle = rgba(col, 0.55 + 0.45 * r()); x.fillRect(x0, yb - 1, L, 1 + r() * 2.4);
    }
  }
  // a few dry streaks inside the body (lighter, not holes) + darker paint ridges
  for (let i = 0; i < 70; i++) { x.fillStyle = `rgba(255,255,255,${(0.06 + 0.12 * r()).toFixed(3)})`; x.fillRect(r() * cw, mid + (r() * 2 - 1) * half * 0.7, cw * (0.03 + 0.2 * r()), 0.8 + 1.5 * r()); }
  for (let i = 0; i < 50; i++) { x.fillStyle = `rgba(60,0,8,${(0.08 + 0.12 * r()).toFixed(3)})`; x.fillRect(r() * cw, mid + (r() * 2 - 1) * half * 0.7, cw * (0.05 + 0.25 * r()), 1 + 2 * r()); }
  return (BRUSH[key] = c);
}
SK.brush_stroke_wipe = {
  family: 'transition', dur: 0.13, inputs: ['rect:stroke band', 'rect:document'],
  doc: 'A wide horizontal DRY-BRUSH stroke of red paint sweeps left to right in a few frames (ragged bristle edges top and bottom, dry gaps, a ragged leading edge): MULTIPLIED on the document (the type stays black) and spilling at half strength onto the background beside it. The violent turn of a story; "blood on it". Procedural, no texture file.',
  params: { rect: [0, 0, 2100, 800], page: [0, 0, 1272, 914], page_rot: 0, color: '#D0101E', alpha_in: 1, alpha_out: 0.5, edge_amp: 0.07, ease: 'linear', seed: 4, order: 8, out: null },
  example: { skill: 'brush_stroke_wipe', t: 7.84, rect: [0, 0, 2100, 800], page: [0, 0, 1000, 720] },
  expand(n, E) {
    const R_ = n.rect, out = n.out != null ? +n.out : Infinity, t0 = n.t, t1 = n.t + n.dur, P = n.page;
    const tw = Math.round(Math.min(2400, R_[2])), th = Math.round(tw * R_[3] / R_[2]), prog = t => ease(n.ease, cl((t - t0) / Math.max(1e-3, n.dur)));
    const lead = vnoise(th + 2, n.seed + 'lead', 18);
    const mk = inside => ({ cw: 2400, key: t => Math.round(prog(t) * 48),
      draw(x, w, h, k, t) {
        const p = prog(t); if (p <= 0) return; const tex = brushTexture(tw, th, n.seed, n.color), amp = n.edge_amp * w;
        // reveal: x < p·(w + amp) − amp + noise(y)·amp (a ragged leading edge)
        x.save(); x.beginPath(); x.moveTo(-10, -10); const ex = p * (w + 2 * amp) - amp;
        for (let i = 0; i <= th; i += 4) x.lineTo(ex + lead[i] * amp, i * h / th); x.lineTo(-10, h + 10); x.closePath(); x.clip();
        // page rect in local px (the stroke layer is centred on rect; the page centre relative to it)
        const px = P[0] - (R_[0] - w / 2), py = P[1] - (R_[1] - h / 2);
        x.beginPath(); x.save(); x.translate(px, py); x.rotate((n.page_rot || 0) * DEG); x.rect(-P[2] / 2, -P[3] / 2, P[2], P[3]); x.restore();
        if (!inside) x.rect(w + 50, -50, -(w + 100), h + 100);             // the complement (even-odd)
        x.clip(inside ? 'nonzero' : 'evenodd');
        x.globalAlpha = inside ? n.alpha_in : n.alpha_out; x.drawImage(tex, 0, 0, w, h); x.restore();
      } });
    const base = { x: R_[0], y: R_[1], w: R_[2], h: R_[3], anchor: [0.5, 0.5], in: t0, out, tags: ['fx', 'paint'] };
    return { layers: [dynLayer(E, Object.assign({ id: n.id + '_in', order: n.order, blend: 'multiply' }, base), mk(true)),
      dynLayer(E, Object.assign({ id: n.id + '_out', order: n.order - 0.05 }, base), mk(false))], camera: [], post: {}, sfx: [{ t: t0, sound: 'swoosh', db: -12 }] };
  },
};

SK.marker_ellipse_slash = {
  family: 'annotation', dur: 0.45, inputs: ['rect:headline', 'point:slash end'],
  doc: 'A red marker ellipse is drawn around a two-line headline (starts at 1 o\'clock, runs round with a hand wobble and overshoots) and the same stroke continues as a SLASH down across one word (DEATH, KILLED): pointing at the key line of a document, then striking it. Study id marker_circle_face (r04 headline variant).',
  params: { x: 0, y: 0, rx: 330, ry: 120, tilt: -2, start_deg: -45, sweep_deg: 368, noise: 0.035, slash: [[150, -40], [360, 70]], color: '#C8102E', px: 6, glow: 0.16, glow_px: 3, blend: 'multiply',
    draw: 0.27, tail_draw: 0.1, seed: 2, order: 9, out: null },
  example: { skill: 'marker_ellipse_slash', t: 6.88, x: 0, y: 0 },
  expand(n, E) {
    const t0 = n.t, out = n.out != null ? +n.out : Infinity, N = 120, wob = vnoise(N + 2, n.seed + 'mk', 11), tl = n.tilt * DEG, pts = [];
    for (let i = 0; i <= N; i++) { const f = i / N, a = (n.start_deg - f * n.sweep_deg) * DEG, g = 1 + n.noise * wob[i] + (f > 0.92 ? (f - 0.92) * 0.5 : 0);
      const ex = Math.cos(a) * n.rx * g, ey = Math.sin(a) * n.ry * g; pts.push([ex * Math.cos(tl) - ey * Math.sin(tl), ex * Math.sin(tl) + ey * Math.cos(tl)]); }
    let le = 0; for (let i = 1; i < pts.length; i++) le += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    const A = pts[pts.length - 1], B = n.slash[0], C = n.slash[1]; let lt = 0, prev = A;
    for (let i = 1; i <= 24; i++) { const u = i / 24, q = [(1 - u) * (1 - u) * A[0] + 2 * (1 - u) * u * B[0] + u * u * C[0], (1 - u) * (1 - u) * A[1] + 2 * (1 - u) * u * B[1] + u * u * C[1]];
      lt += Math.hypot(q[0] - prev[0], q[1] - prev[1]); pts.push(q); prev = q; }
    const fe = le / (le + lt);
    let x0 = 1e9, y0 = 1e9; for (const p of pts) { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); }
    const loc = pts.map(p => [p[0] - x0, p[1] - y0]), keys = { progress: [[t0 - 1e-3, 0, 'hold'], [t0, 0], [t0 + n.draw, fe, 'inOutSine'], [t0 + n.draw + n.tail_draw, 1, 'linear']] };
    const base = { kind: 'line', anchor: [0, 0], x: n.x + x0, y: n.y + y0, z: 1, dof: false, in: t0, out, w: 4, h: 0, pts: loc, tags: ['fx', 'marker'] };
    return { layers: [Object.assign({ id: n.id + '_g', stroke: rgba(n.color, n.glow), lw: n.px + 2 * n.glow_px, order: n.order, blend: n.blend, keys: clone(keys) }, base),
      Object.assign({ id: n.id, stroke: n.color, lw: n.px, order: n.order + 0.01, blend: n.blend, keys: clone(keys) }, base)],
      camera: [], post: {}, sfx: [{ t: t0, sound: 'marker', db: -12 }] };
  },
};

SK.decode_text_field = {
  family: 'text', dur: 5.0, inputs: ['text:key phrase (row `key`)', 'text:context rows', 'image:dark plate (optional)'],
  doc: 'Rows of red sans text DECODE (stack: {rect, lines, lock_times, font, …} = the r05 variant: stacked words in condensed caps locking line by line inside a frame window): every character cycles random glyphs (a new one every pose, the previous one ghosting) and locks into the real text over time; the key row resolves first, glows (bloom) and says the mystery, the rows around it lock only partly; the field fades up and zooms in slowly about the key row. The closing line of a mystery teaser — on the film\'s own dark plate (`plate`, dimmed), never on plain black.',
  params: { rows: ['context row one', 'the key phrase', 'context row three'], key: 1, font: 'InterVar', weight: 400, cap: 0.052, pitch: 0.14, cy: 0.52, color: '#B0000C', key_color: '#FF2030',
    row_alpha: [0.55, 0.8], bloom: 12, resolve: 3.8, key_delay: 0.2, rows_lock: 0.6, row_delay: [0.6, 2.2], fade_in: 3.0, alpha0: 0.15, zoom: 1.25, rate: 15, ghost: 0.35,
    glyphs: 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789[]{}^_<>?%&', offsets: null, plate: null, plate_bright: 0.6, glow: '#3A070A', glow_alpha: 0.9, seed: 4, order: 20, out: null,
    stack: null },
  example: { skill: 'decode_text_field', t: 9.04, dur: 5, rows: ['with his wife Jacqueline', 'killer is a secret', 'Parkland Hospital'], key: 1 },
  expand(n, E) {
    if (n.stack) return decodeStack(n, E);                            // r05: stacked words inside a frame window (p4)
    const t0 = n.t, out = n.out != null ? +n.out : t0 + n.dur, rows = n.rows.map(String), fm = fontMetrics(n.font, n.weight, 200), fs = 200 * n.cap * H / fm.cap, m = mctx();
    m.font = `${n.weight} ${fs}px "${n.font}"`; m.letterSpacing = '0px';
    const rnd = U.rng(strSeed(n.seed + ':dec')), gl = [...n.glyphs];
    const R2 = rows.map((s, ri) => {
      const chars = [...s], wsum = m.measureText(s).width, isKey = ri === n.key;
      const x0 = isKey ? (W - wsum) / 2 : (n.offsets && n.offsets[ri] != null ? n.offsets[ri] * W : -rnd() * Math.max(0, wsum - W) * 0.8 - W * 0.05);
      let acc = 0; const slots = chars.map(c => { const w = m.measureText(c).width, sl = { c, x: x0 + acc, w }; acc += w; return sl; });
      const delay = isKey ? n.key_delay : mix(n.row_delay[0], n.row_delay[1], rnd());
      slots.forEach((sl, i) => { const lockable = isKey || rnd() < n.rows_lock;
        sl.lock = lockable ? t0 + delay + (i / Math.max(1, slots.length - 1)) * n.resolve * mix(0.6, 1.4, rnd()) * (isKey ? 1 : 1.2) : Infinity; });
      if (isKey) { const last = Math.max(...slots.map(s => s.lock)); const k2 = (t0 + n.key_delay + n.resolve - (t0 + n.key_delay)) / Math.max(1e-3, last - (t0 + n.key_delay));
        slots.forEach(s => { s.lock = t0 + n.key_delay + (s.lock - t0 - n.key_delay) * k2; }); }      // the key row is fully locked exactly at key_delay + resolve
      return { slots, isKey, a: isKey ? 1 : mix(n.row_alpha[0], n.row_alpha[1], rnd()), y: n.cy * H + (ri - n.key) * n.pitch * H };
    });
    const glyph = (step, ri, ci) => gl[Math.floor(H3(step, ri * 997 + ci, strSeed(n.seed)) * gl.length) % gl.length];
    const def = { key: t => Math.floor((t - t0) * n.rate + 1e-6),
      draw(x, w, h, k, t) {
        const s = t - t0, A = mix(n.alpha0, 1, EASE.inQuad(cl(s / n.fade_in))), z = mix(1, n.zoom, cl(s / Math.max(1e-3, out - t0))), step = Math.floor(s * n.rate + 1e-6), cyp = n.cy * H;
        x.save(); x.translate(W / 2, cyp); x.scale(z, z); x.translate(-W / 2, -cyp);
        x.font = `${n.weight} ${fs}px "${n.font}"`; x.textBaseline = 'middle'; x.textAlign = 'center';
        const visible = sl => { const X1 = W / 2 + (sl.x - W / 2) * z, X2 = W / 2 + (sl.x + sl.w - W / 2) * z; return X2 > -20 && X1 < W + 20; };
        R2.forEach((row, ri) => {
          const free = [], lockd = [];
          row.slots.forEach((sl, ci) => { if (sl.c === ' ' || !visible(sl)) return; if (t >= sl.lock) lockd.push(sl); else free.push([sl, ci]); });
          const col = row.isKey ? n.key_color : n.color;
          x.fillStyle = col;
          for (const [sl, ci] of free) {                                      // cycling glyphs + the ghost of the previous one
            x.globalAlpha = A * row.a * 0.42 * n.ghost / 0.35; x.fillText(glyph(step - 1, ri, ci), sl.x + sl.w / 2 + fs * 0.06, row.y);
            x.globalAlpha = A * row.a * 0.92; x.fillText(glyph(step, ri, ci), sl.x + sl.w / 2, row.y); }
          if (row.isKey && lockd.length) { x.shadowColor = rgba(n.key_color, 0.9); x.shadowBlur = n.bloom * z * k; x.globalAlpha = A;
            for (const sl of lockd) x.fillText(sl.c, sl.x + sl.w / 2, row.y); x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; }
          x.globalAlpha = A * row.a; for (const sl of lockd) x.fillText(sl.c, sl.x + sl.w / 2, row.y);
          x.globalAlpha = 1;
        });
        x.restore();
      } };
    const L = [];
    if (n.plate && E.img(n.plate)) {
      L.push({ id: n.id + '_plate', kind: 'image', src: n.plate, fit: 'cover', z: 1, dof: false, in: t0, out, order: n.order - 1, at: [0.5, 0.5], at_t: t0, tags: ['plate'] });
      if (n.plate_bright < 1) L.push({ id: n.id + '_dim', kind: 'fill', color: '#000000', alpha: 1 - n.plate_bright, z: 1, in: t0, out, order: n.order - 0.9, tags: ['fx'] });
    }
    if (n.glow) L.push({ id: n.id + '_glow', kind: 'leak', space: 'screen', x: W / 2, y: n.cy * H, r: 0.42 * W, color: n.glow, alpha: n.glow_alpha, blend: 'screen', squash: 0.6, in: t0, out, order: n.order - 0.5, tags: ['fx'] });
    L.push(dynLayer(E, { id: n.id, space: 'screen', x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t0, out, order: n.order, tags: ['text', 'decode'] }, def));
    return { layers: L, camera: [], post: {}, sfx: [{ t: t0, sound: 'impact', db: -12 }, { t: t0 + 0.3, sound: 'scan', db: -20, dur: n.dur }] };
  },
};

// ══ r05 · the evidence desk: labelled cards, the central frame, red strobe, tear reveal, ink → map, empty-frame vanish,
//    entry whip blur (the stacked decode is decode_text_field's `stack` mode) ═══════════════════════════════════════════
// cover-fit an element into a box (crop = source fractions, focus = [fx, fy])
function drawCover(x, el, dx, dy, dw, dh, crop, focus) {
  const nw = el.naturalWidth || el.width, nh = el.naturalHeight || el.height, c = crop || [0, 0, 1, 1];
  const sx = c[0] * nw, sy = c[1] * nh, sw = (c[2] - c[0]) * nw, sh = (c[3] - c[1]) * nh, k = Math.max(dw / sw, dh / sh), vw = dw / k, vh = dh / k, f = focus || [0.5, 0.5];
  x.drawImage(el, sx + cl((sw - vw) * f[0], 0, sw - vw), sy + cl((sh - vh) * f[1], 0, sh - vh), vw, vh, dx, dy, dw, dh);
}
function paperSpeck(x, w, h, seed, k) {
  const r = U.rng(strSeed(seed)); for (let i = 0; i < w * h / 220; i++) { x.fillStyle = `rgba(90,80,64,${(0.02 + 0.06 * r()).toFixed(3)})`; const s = (0.6 + r()) * k; x.fillRect(r() * w, r() * h, s, s); }
}
// a labelled polaroid: warm mat, the print (desaturated / sepia), a bold condensed label in the bottom margin, faint ink texture
GEN.wd_card = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400), w = fin(p.w, 400), h = fin(p.h, 470);
  x.scale(k, k);
  x.fillStyle = p.mat || '#E6E3DC'; x.fillRect(0, 0, w, h);
  const g = x.createLinearGradient(0, 0, w, h); g.addColorStop(0, 'rgba(255,255,255,0.10)'); g.addColorStop(1, 'rgba(60,50,40,0.14)'); x.fillStyle = g; x.fillRect(0, 0, w, h);
  paperSpeck(x, w, h, p.seed || p.label || 'card', 1 / k);
  const side = fin(p.side, 0.05) * w, bot = fin(p.bottom, 0.3) * h, im = p.src ? IMG(p.src) : null, iw = w - 2 * side, ih = h - side - bot;
  if (im) { x.save(); x.filter = p.css || 'grayscale(0.55) sepia(0.35) contrast(1.05) brightness(0.92)'; drawCover(x, im, side, side, iw, ih, p.crop, p.focus); x.restore();
    x.strokeStyle = 'rgba(0,0,0,0.25)'; x.lineWidth = 1.2; x.strokeRect(side, side, iw, ih); }
  else { x.fillStyle = '#555'; x.fillRect(side, side, iw, ih); }
  if (p.label) {
    const fs = fin(p.label_size, bot * 0.5), font = p.font || 'Oswald VF', wt = p.weight || 600;
    x.font = `${wt} ${fs}px "${font}", "Oswald", "Bebas Neue", sans-serif`; x.letterSpacing = `${(fin(p.tracking, 0.02) * fs).toFixed(2)}px`; x.textAlign = 'center'; x.textBaseline = 'middle';
    x.fillStyle = p.ink || '#1A1A1A'; const tw = x.measureText(p.label).width, maxw = iw * 0.98, sx = tw > maxw ? maxw / tw : 1;
    x.save(); x.translate(w / 2, h - bot / 2 + fs * 0.04); x.scale(sx, 1); x.fillText(String(p.label), 0, 0); x.restore();
    x.globalCompositeOperation = 'destination-out'; const r = U.rng(strSeed((p.label || '') + 'ink'));      // worn ink
    for (let i = 0; i < w * bot / 90; i++) { x.fillStyle = `rgba(0,0,0,${(0.15 + 0.35 * r()).toFixed(2)})`; x.fillRect(side + r() * iw, h - bot + r() * bot, 0.8 + r() * 1.4, 0.8 + r() * 1.2); }
    x.globalCompositeOperation = 'source-over';
  }
  return c;
};
SK.polaroid_drop = {
  family: 'photo', dur: 0, inputs: ['photo', 'text:label'],
  doc: 'A polaroid-style print lying on the desk: warm white mat, the photo desaturated / sepia, a short label in bold condensed black caps in the wide bottom margin ("SMUGGLERS", "THEIR FLAG", "HIS PASSES"), rotated a few degrees, a soft drop shadow. drop > 0: it falls onto the desk (scale 1.15 → 1 with a small bounce) instead of lying there already (the r05 cards are static and enter through the camera move).',
  params: { src: 'photo', label: 'LABEL', at: [0, 0], w: 560, h: 650, rot: -4, crop: null, focus: [0.5, 0.45], css: null, font: 'Oswald VF', weight: 600, label_size: null, side: 0.05, bottom: 0.3,
    mat: '#E6E3DC', ink: '#1A1A1A', shadow: [0, 8, 16, 0.55], drop: 0, order: 4, out: null },
  example: { skill: 'polaroid_drop', t: 0, src: 'photo', label: 'THEIR FLAG', at: [300, 100] },
  expand(n, E) {
    const out = n.out != null ? +n.out : Infinity, sh = n.shadow, L = { id: n.id, kind: 'procedural', gen: 'wd_card', src: n.src, label: n.label, crop: n.crop, focus: n.focus, css: n.css,
      font: n.font, weight: n.weight, label_size: n.label_size, side: n.side, bottom: n.bottom, mat: n.mat, ink: n.ink, seed: n.id, w: n.w, h: n.h, x: n.at[0], y: n.at[1], rot: n.rot,
      z: 1, dof: false, in: n.t, out, order: n.order, shadow: { dx: sh[0], dy: sh[1], blur: sh[2], alpha: sh[3] }, tags: ['card', 'photo'] };
    if (n.drop > 0) L.keys = { scale: [[n.t, 1.15], [n.t + n.drop * 0.75, 0.98, 'inQuad'], [n.t + n.drop, 1, 'smooth']], op: [[n.t, 0], [n.t + 0.05, 1]] };
    return { layers: [L], camera: [], post: {}, sfx: n.drop > 0 ? [{ t: n.t + n.drop * 0.75, sound: 'paper_whoosh', db: -18 }] : [] };
  },
};

// the central frame: a light mat with an empty window (the content lives in layers UNDER it, sized to the window)
GEN.wd_frame_mat = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400), w = fin(p.w, 400), h = fin(p.h, 500), b = fin(p.border, 0.11) * w;
  x.scale(k, k);
  x.fillStyle = p.mat || '#DCD8D0'; x.fillRect(0, 0, w, h);
  const g = x.createLinearGradient(0, 0, w, h); g.addColorStop(0, 'rgba(255,255,255,0.16)'); g.addColorStop(1, 'rgba(40,30,20,0.18)'); x.fillStyle = g; x.fillRect(0, 0, w, h);
  paperSpeck(x, w, h, 'frame' + (p.seed || ''), 1 / k);
  x.strokeStyle = p.edge || 'rgba(70,64,58,0.55)'; x.lineWidth = 2; x.strokeRect(1, 1, w - 2, h - 2);
  // bevel of the window: a darker inner line and a soft inner shadow, then the window is cut out
  x.strokeStyle = 'rgba(40,36,30,0.6)'; x.lineWidth = 3; x.strokeRect(b - 1.5, b - 1.5, w - 2 * b + 3, h - 2 * b + 3);
  x.globalCompositeOperation = 'destination-out'; x.fillStyle = '#000'; x.fillRect(b, b, w - 2 * b, h - 2 * b); x.globalCompositeOperation = 'source-over';
  const s = x.createLinearGradient(b, b, b, b + 18); s.addColorStop(0, 'rgba(0,0,0,0.45)'); s.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = s; x.fillRect(b, b, w - 2 * b, 18);
  const s2 = x.createLinearGradient(b, b, b + 14, b); s2.addColorStop(0, 'rgba(0,0,0,0.35)'); s2.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = s2; x.fillRect(b, b, 14, h - 2 * b);
  return c;
};
SK.photo_frame_mat = {
  family: 'photo', dur: 0, inputs: ['rect:frame'],
  doc: 'The protagonist\'s slot: a light mat frame with an empty window, lying on the desk / map, that never moves while its content strobes, tears, swaps and vanishes (photo_red_strobe, tear_reveal_swap, empty_frame_vanish, decode_text_field stack). window() of the frame = the rect the other skills fill.',
  params: { rect: [0, -60, 440, 560], border: 0.11, mat: '#DCD8D0', shadow: [0, 8, 18, 0.6], order: 8, out: null },
  example: { skill: 'photo_frame_mat', t: 0, rect: [0, -60, 440, 560] },
  expand(n, E) {
    const r = n.rect, sh = n.shadow;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'wd_frame_mat', w: r[2], h: r[3], x: r[0], y: r[1], border: n.border, mat: n.mat, seed: n.id, z: 1, dof: false, in: n.t,
      out: n.out != null ? +n.out : Infinity, order: n.order, shadow: { dx: sh[0], dy: sh[1], blur: sh[2], alpha: sh[3] }, tags: ['card', 'frame'] }], camera: [], post: {}, sfx: [] };
  },
};
const frameWindow = (rect, border) => { const b = border * rect[2]; return [rect[0], rect[1], rect[2] - 2 * b, rect[3] - 2 * b]; };   // [cx, cy, w, h]

SK.photo_red_strobe = {
  family: 'photo', dur: 1.3, inputs: ['rect:window'],
  doc: 'The print inside the central frame flashes between solid red, a red-tinted photo and the plain photo in irregular steps of one pose (never a regular blink) — alarm, the target is marked.',
  params: { rect: [0, -60, 440, 560], border: 0.11, pattern: ['red', 'tint', 'red', 'photo', 'photo', 'photo', 'red', 'tint', 'photo', 'red', 'photo', 'tint', 'red', 'red', 'red', 'photo', 'red'],
    step: 0.0667, red: '#E0101E', red_alpha: 0.95, tint_alpha: 0.55, order: 7.5, out: null },
  example: { skill: 'photo_red_strobe', t: 1.04 },
  expand(n, E) {
    const [cx, cy, w, h] = frameWindow(n.rect, n.border), rk = [[n.t - 1e-3, 0, 'hold']], tk = [[n.t - 1e-3, 0, 'hold']];
    // each step switches 0.1 ms before its pose time: a pose sampled at exactly n.t + i·step must already show step i
    n.pattern.forEach((s, i) => { const t = n.t + i * n.step - 1e-4; rk.push([t, s === 'red' ? n.red_alpha : 0, 'hold']); tk.push([t, s === 'tint' ? n.tint_alpha : 0, 'hold']); });
    const te = n.t + n.pattern.length * n.step - 1e-4; rk.push([te, 0, 'hold']); tk.push([te, 0, 'hold']);
    const base = { kind: 'rect', x: cx, y: cy, w: w + 2, h: h + 2, z: 1, dof: false, in: n.t - 0.01, out: n.out != null ? +n.out : te + 0.01, tags: ['fx', 'strobe'] };
    const sfx = []; n.pattern.forEach((s, i) => { if (s === 'red' && n.pattern[i - 1] !== 'red') sfx.push({ t: +(n.t + i * n.step).toFixed(3), sound: 'click_ui', db: -24 }); });
    return { layers: [Object.assign({ id: n.id + '_tint', fill: n.red, blend: 'multiply', order: n.order, keys: { op: tk } }, base),
      Object.assign({ id: n.id + '_red', fill: n.red, order: n.order + 0.01, keys: { op: rk } }, base)], camera: [], post: {}, sfx };
  },
};

SK.tear_reveal_swap = {
  family: 'photo', dur: 0.73, inputs: ['photo:over (torn away)', 'photo:under (revealed)', 'rect:window'],
  doc: 'The print inside a frame is torn away from one side: a ragged vertical tear with a white fibrous paper edge and a soft shadow (the torn print feels lifted) sweeps across, revealing a different photo underneath; a few yellowed scraps stay stuck at the right edge. dir \'ltr\' reveals the left side first, \'rtl\' the right side first (r05: rtl, outCubic — the last strip of the old print lingers at the left). The before / after of a person: the context photo gives way to the face.',
  params: { over: 'over', under: 'under', rect: [0, -60, 440, 560], border: 0.11, over_crop: null, over_focus: [0.5, 0.5], under_crop: null, under_focus: [0.5, 0.35],
    css_over: 'grayscale(0.6) sepia(0.3) contrast(1.05)', css_under: 'grayscale(0.4) sepia(0.25) contrast(1.06)', ease: 'inOutQuad', edge: 0.08, jag: 2.2, fiber: '#F2EEE6', scraps: 3,
    scrap: '#C9B26A', dir: 'ltr', seed: 6, order: 7.4, out: null },
  example: { skill: 'tear_reveal_swap', t: 3.5, dur: 0.73 },
  expand(n, E) {
    const [cx, cy, w, h] = frameWindow(n.rect, n.border), t0 = n.t, t1 = n.t + n.dur, out = n.out != null ? +n.out : Infinity;
    const N = 160, nz = vnoise(N + 2, n.seed + 'tear', 7), nz2 = vnoise(N + 2, n.seed + 'fib', 2), amp = n.edge * w, rr = U.rng(strSeed(n.seed + 'scr'));
    const scraps = Array.from({ length: n.scraps }, (_, i) => ({ y: (0.12 + 0.7 * rr()) * h, hh: (0.05 + 0.08 * rr()) * h, ww: (0.04 + 0.06 * rr()) * w }));
    const prog = t => ease(n.ease, cl((t - t0) / Math.max(1e-3, n.dur)));
    const edgeX = (p, i) => p * (w + 2 * amp) - amp + nz[i] * amp + (i / N - 0.5) * amp * 0.8;       // a slow diagonal tilt + noise
    const MX = n.dir === 'rtl' ? (v => w - v) : (v => v), sgn = n.dir === 'rtl' ? -1 : 1;      // rtl = the same tear mirrored
    const pathRight = (x, p, off) => { x.beginPath(); x.moveTo(MX(w + 10), -10); for (let i = 0; i <= N; i++) x.lineTo(MX(edgeX(p, i) + off + nz2[i] * n.jag), i * h / N); x.lineTo(MX(w + 10), h + 10); x.closePath(); };
    const def = { cw: 1600, key: t => (t < t0 ? -1 : Math.round(prog(t) * 60)),
      draw(x, ww, hh, k, t) {
        const under = IMG(n.under), over = IMG(n.over), p = t < t0 ? 0 : prog(t);
        if (under && p > 0) { x.save(); x.filter = n.css_under; drawCover(x, under, 0, 0, w, h, n.under_crop, n.under_focus); x.restore(); }
        if (p >= 1) { scraps.forEach(s => { x.fillStyle = rgba(n.scrap, 0.75); x.beginPath(); x.moveTo(w, s.y); x.lineTo(w - s.ww, s.y + s.hh * 0.3); x.lineTo(w - s.ww * 0.6, s.y + s.hh); x.lineTo(w, s.y + s.hh * 0.9); x.closePath(); x.fill(); }); return; }
        if (!over) return;
        if (p > 0) { x.save(); pathRight(x, p, -6); x.clip(); x.shadowColor = 'rgba(0,0,0,0.45)'; x.shadowBlur = 8 * k; x.shadowOffsetX = -3 * k * sgn; x.fillStyle = '#000'; pathRight(x, p, 0); x.fill(); x.restore(); }
        x.save(); pathRight(x, p, 0); x.clip(); x.filter = n.css_over; drawCover(x, over, 0, 0, w, h, n.over_crop, n.over_focus); x.restore();
        if (p > 0) { x.save(); x.beginPath(); for (let i = 0; i <= N; i++) x.lineTo(MX(edgeX(p, i) + nz2[i] * n.jag), i * h / N); for (let i = N; i >= 0; i--) x.lineTo(MX(edgeX(p, i) + 5 + nz2[(i * 7) % N] * n.jag * 1.5), i * h / N);
          x.closePath(); x.fillStyle = n.fiber; x.fill(); x.restore(); }                                                                   // the white fibrous torn edge
      } };
    const L = dynLayer(E, { id: n.id, x: cx, y: cy, w, h, anchor: [0.5, 0.5], in: t0 - 0.01, out, order: n.order, tags: ['photo', 'tear'] }, def);
    return { layers: [L], camera: [], post: {}, sfx: [{ t: t0, sound: 'tape_rip', db: -12 }] };
  },
};

// ── the ink → map: a radial blob with fbm edge, bristle spikes and droplets, drawn in SCREEN space from the camera (camAt) ──
SK.ink_morph_map = {
  family: 'map', dur: 1.9, inputs: ['image:dark map (world box)', 'point:origin (under the frame)'],
  doc: 'Black ink with a splattered, bristly edge bursts out from under the central frame and swallows the desk; inside the ink is a dark map with thin light borders (the transition IS the map). It splats in on one pose at ~75 % of its final area, grows to full over ~10 frames and keeps creeping; a dark halo soaks into the desk around it. The frame layer stays on top. cam = [[t, x, y, zoom], …] (the spec camera per frame) makes it a WORLD layer that covers the view 1:1, so it sorts by order between the desk and the frame; without cam it is a screen layer (drawn above every world layer). bristle = {n, clusters, len: [min, max] px, w: [min, max] px, alpha: [min, max], color}: the dry-brush edge — clustered radial ink hairs drawn OVER the desk outside the map (the look of the reel), instead of map-filled spikes.',
  params: { map: 'map', box: [0, 0, 2400, 1750], center: [0, -60], r: 0.75, splat: 0.87, grow: 0.33, creep: 0.04, creep_s: 1.6, spikes: 90, spike_px: [20, 60], spike_w: [2, 6], drops: 16, seed: 3, halo: 0.4, map_bright: 1,
    lobe: [0.12, 0.035], bristle: null, cam: null, order: 6, out: null },
  example: { skill: 'ink_morph_map', t: 7.6, map: 'map' },
  expand(n, E) {
    const t0 = n.t, out = n.out != null ? +n.out : Infinity, Rf = n.r * W, b = n.box, rr = U.rng(strSeed(n.seed + 'ink')), NA = 180;
    const fb = vnoise(NA + 3, n.seed + 'rim', 9), fb2 = vnoise(NA + 3, n.seed + 'rim2', 3);
    const spikes = Array.from({ length: n.spikes }, () => ({ a: rr() * TAU, l: mix(n.spike_px[0], n.spike_px[1], rr() * rr()), wd: mix(n.spike_w[0], n.spike_w[1], rr()) }));
    const drops = Array.from({ length: n.drops }, () => ({ a: rr() * TAU, d: 1.04 + rr() * 0.16, r: 3 + rr() * 9 }));
    const BR = n.bristle, hairs = [];                               // dry-brush hairs in clusters (a cluster = one brush stroke)
    if (BR) { const nc = fin(BR.clusters, 46), rb = U.rng(strSeed(n.seed + 'hair'));
      const cl_ = Array.from({ length: nc }, () => ({ a: rb() * TAU, spread: 0.02 + rb() * 0.07, l: mix(BR.len[0], BR.len[1], rb()) }));
      for (let i = 0; i < fin(BR.n, 520); i++) { const c = cl_[i % nc], a = c.a + (rb() - 0.5) * 2 * c.spread;
        hairs.push({ a, l: c.l * (0.35 + 0.65 * rb()), wd: mix(BR.w[0], BR.w[1], rb()), al: mix(BR.alpha[0], BR.alpha[1], rb()) }); } }
    const Rt = t => { const s = t - t0; if (s < 0) return 0; const g = n.splat + (1 - n.splat) * EASE.outCubic(cl(s / n.grow)); return Rf * g * (1 + n.creep * cl((s - n.grow) / n.creep_s)); };
    const cam = {}, path = (x, R, ox, oy, z, inflate) => { x.beginPath();
      for (let i = 0; i <= NA; i++) { const a = i / NA * TAU, rad = (R * (1 + n.lobe[0] * fb[i % NA] + n.lobe[1] * fb2[i % NA]) + inflate) * z; i ? x.lineTo(ox + Math.cos(a) * rad, oy + Math.sin(a) * rad) : x.moveTo(ox + Math.cos(a) * rad, oy + Math.sin(a) * rad); }
      x.closePath();
      if (!BR) for (const s of spikes) { const ia = Math.round(s.a / TAU * NA) % NA, base = R * (1 + n.lobe[0] * fb[ia]) * z * 0.97, tip = base + s.l * z, ca = Math.cos(s.a), sa = Math.sin(s.a), px = -sa * s.wd * z / 2, py = ca * s.wd * z / 2;
        x.moveTo(ox + ca * base + px, oy + sa * base + py); x.lineTo(ox + ca * tip, oy + sa * tip); x.lineTo(ox + ca * base - px, oy + sa * base - py); x.closePath(); }
      if (!BR) for (const d of drops) { const rad = R * d.d * z; x.moveTo(ox + Math.cos(d.a) * rad + d.r * z, oy + Math.sin(d.a) * rad); x.arc(ox + Math.cos(d.a) * rad, oy + Math.sin(d.a) * rad, d.r * z, 0, TAU); } };
    const def = { key: t => t < t0 ? -1 : t.toFixed(4),
      draw(x, w, h, k, t) {
        const R = Rt(t); if (R <= 0) return; XC.camAt(t, cam); const z = cam.zoom, ox = W / 2 + (n.center[0] - cam.x) * z, oy = H / 2 + (n.center[1] - cam.y) * z;
        if (n.halo > 0) { x.save(); x.filter = `blur(${(20 * z).toFixed(1)}px)`; x.fillStyle = `rgba(0,0,0,${n.halo})`; path(x, R, ox, oy, z, 26); x.fill(); x.restore(); }
        const im = IMG(n.map); x.save(); path(x, R, ox, oy, z, 0); x.clip();
        if (im) { const bx = W / 2 + (b[0] - b[2] / 2 - cam.x) * z, by = H / 2 + (b[1] - b[3] / 2 - cam.y) * z; x.fillStyle = '#060606'; x.fillRect(0, 0, W, H);
          if (n.map_bright !== 1) x.filter = `brightness(${n.map_bright})`; x.drawImage(im, bx, by, b[2] * z, b[3] * z); x.filter = 'none'; }
        else { x.fillStyle = '#080808'; x.fillRect(0, 0, W, H); }
        x.restore();
        if (BR) {                                                   // the hairs: tapered dark strokes from just inside the rim outwards
          const col = BR.color || '#070504';
          for (const s of hairs) { const ia = ((Math.round(s.a / TAU * NA) % NA) + NA) % NA, base = R * (1 + n.lobe[0] * fb[ia] + n.lobe[1] * fb2[ia]) * z, r0 = base - 8 * z, r1 = base + s.l * z;
            const ca = Math.cos(s.a), sa = Math.sin(s.a), px = -sa * s.wd * z / 2, py = ca * s.wd * z / 2;
            x.fillStyle = rgba(col, s.al); x.beginPath(); x.moveTo(ox + ca * r0 + px, oy + sa * r0 + py); x.lineTo(ox + ca * r1, oy + sa * r1); x.lineTo(ox + ca * r0 - px, oy + sa * r0 - py); x.closePath(); x.fill(); }
          for (const d of drops) { const rad = R * d.d * z; x.fillStyle = rgba(col, 0.9); x.beginPath(); x.arc(ox + Math.cos(d.a) * rad, oy + Math.sin(d.a) * rad, d.r * z, 0, TAU); x.fill(); }
        }
      } };
    let L;
    if (Array.isArray(n.cam) && n.cam.length) {                    // a world layer glued to the view: x, y = camera, scale = 1/zoom
      const cs = n.cam.filter(c => c[0] >= t0 - 0.05 && c[0] <= (isFinite(out) ? out : 1e9) + 0.05), kx = [], ky = [], ks = [];
      for (const c of cs) { kx.push([c[0], c[1], 'linear']); ky.push([c[0], c[2], 'linear']); ks.push([c[0], 1 / c[3], 'linear']); }
      def.cw = W;
      L = dynLayer(E, { id: n.id, x: cs[0][1], y: cs[0][2], w: W, h: H, anchor: [0.5, 0.5], in: t0 - 0.01, out, order: n.order, keys: { x: kx, y: ky, scale: ks }, tags: ['map', 'ink'] }, def);
    } else L = dynLayer(E, { id: n.id, space: 'screen', x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t0 - 0.01, out, order: n.order, tags: ['map', 'ink'] }, def);
    return { layers: [L], camera: [], post: {}, sfx: [{ t: t0 - 0.35, sound: 'sub_drop', db: -8 }, { t: t0 + 0.4, sound: 'whoosh_deep', db: -16 }] };
  },
};

// the portrait tints red, then breaks up through a noise threshold (not a uniform fade); the world under the window shows through
const NOISE = {};
function noiseField(w, h, seed) {
  const key = `${w}x${h}|${seed}`; if (NOISE[key]) return NOISE[key];
  const r = U.rng(strSeed(seed)), gw = Math.ceil(w / 6) + 2, gh = Math.ceil(h / 6) + 2, g = new Float32Array(gw * gh), f = new Float32Array(w * h);
  for (let i = 0; i < g.length; i++) g[i] = r();
  for (let y = 0; y < h; y++) for (let x0 = 0; x0 < w; x0++) {
    const gx = x0 / 6, gy = y / 6, ix = Math.floor(gx), iy = Math.floor(gy), fx = gx - ix, fy = gy - iy, sxv = fx * fx * (3 - 2 * fx), syv = fy * fy * (3 - 2 * fy);
    const a = g[iy * gw + ix], b2 = g[iy * gw + ix + 1], c2 = g[(iy + 1) * gw + ix], d = g[(iy + 1) * gw + ix + 1];
    f[y * w + x0] = 0.75 * ((a * (1 - sxv) + b2 * sxv) * (1 - syv) + (c2 * (1 - sxv) + d * sxv) * syv) + 0.25 * r(); }
  return (NOISE[key] = f);
}
SK.empty_frame_vanish = {
  family: 'person', dur: 0.67, inputs: ['photo:portrait', 'rect:window'],
  doc: 'The subject\'s portrait tints red, then dissolves out of its frame through a noise threshold (it breaks up, it does not fade evenly); the frame stays, now an empty window onto the map / world behind — the person is gone, the place remains.',
  params: { src: 'portrait', rect: [0, -60, 440, 560], border: 0.11, crop: null, focus: [0.5, 0.35], css: 'grayscale(0.4) sepia(0.25) contrast(1.06)', tint: '#B0101C', tint_dur: 0.133, tint_amt: 0.6,
    soft: 0.1, seed: 8, order: 7.4, out: null },
  example: { skill: 'empty_frame_vanish', t: 10.2, src: 'portrait' },
  expand(n, E) {
    const [cx, cy, w, h] = frameWindow(n.rect, n.border), t0 = n.t, t1 = n.t + n.dur, ta = t0 + n.tint_dur, out = n.out != null ? +n.out : t1;
    const def = { cw: 900, key: t => Math.round((t - t0) * OFPS),
      draw(x, ww, hh, k, t) {
        const im = IMG(n.src); if (!im) return; const cw = x.canvas.width, ch = x.canvas.height;
        x.save(); x.filter = n.css; drawCover(x, im, 0, 0, w, h, n.crop, n.focus); x.restore();
        const ti = n.tint_amt * cl((t - t0) / Math.max(1e-3, n.tint_dur)); if (ti > 0) { x.globalCompositeOperation = 'multiply'; x.fillStyle = rgba(n.tint, ti); x.fillRect(0, 0, w, h); x.globalCompositeOperation = 'source-over'; }
        const p = cl((t - ta) / Math.max(1e-3, t1 - ta)); if (p <= 0) return;
        const f = noiseField(cw, ch, n.seed), d = x.getImageData(0, 0, cw, ch), a = d.data, th = p * (1 + n.soft) - n.soft;
        for (let i = 0; i < f.length; i++) { const v = (f[i] - th) / n.soft; const al = v >= 1 ? 1 : v <= 0 ? 0 : v; a[i * 4 + 3] = a[i * 4 + 3] * al; }
        x.setTransform(1, 0, 0, 1, 0, 0); x.putImageData(d, 0, 0);
      } };
    return { layers: [dynLayer(E, { id: n.id, x: cx, y: cy, w, h, anchor: [0.5, 0.5], in: t0, out, order: n.order, tags: ['photo', 'vanish'] }, def)], camera: [], post: {},
      sfx: [{ t: t0, sound: 'reverse', db: -18 }] };
  },
};

// a directional blur on the entry of a film that starts mid-whip (length decays with the camera speed) — screen pass
let DB1 = null, DB2 = null;
function dirBlur(X, dx, dy, n) {                                   // n copies spread over (dx, dy) px, half resolution, edges always covered
  const hw = W / 2, hh = H / 2; if (!DB1) { DB1 = canvas(hw, hh); DB2 = canvas(hw, hh); }
  const a = DB1.getContext('2d'), b = DB2.getContext('2d'); rst(a); a.globalCompositeOperation = 'copy'; a.drawImage(X.canvas, 0, 0, hw, hh); rst(a); rst(b);
  const mx = Math.abs(dx) / 4 + 2, my = Math.abs(dy) / 4 + 2, s = Math.max(1 + 2 * mx / hw, 1 + 2 * my / hh);
  for (let i = 0; i < n; i++) { const f = n > 1 ? i / (n - 1) - 0.5 : 0; b.globalAlpha = 1 / (i + 1); b.globalCompositeOperation = i ? 'source-over' : 'copy';
    b.drawImage(DB1, hw / 2 - hw * s / 2 - dx / 2 * f, hh / 2 - hh * s / 2 - dy / 2 * f, hw * s, hh * s); }
  rst(b); rst(X); X.globalCompositeOperation = 'copy'; X.drawImage(DB2, 0, 0, W, H); rst(X);
}
SK.entry_whip_blur = {
  family: 'transition', dur: 0.5, inputs: ['camera:entry direction'],
  doc: 'The film starts mid-whip: the first poses are smeared along the camera\'s direction of travel and the smear decays with the speed (length0 · e^(-t/tau)) — the entry half of whip_blur_cut as a cold open.',
  params: { dir: [0.34, 0.94], px: 70, tau: 0.16, min_px: 2 },
  example: { skill: 'entry_whip_blur', t: 0, dur: 0.5 },
  expand(n, E) {
    const d = Math.hypot(n.dir[0], n.dir[1]) || 1, ux = n.dir[0] / d, uy = n.dir[1] / d;
    addPass(E, n.t, n.t + n.dur, (X, t) => { const L = n.px * Math.exp(-(t - n.t) / n.tau); if (L < n.min_px) return; dirBlur(X, ux * L, uy * L, Math.max(3, Math.min(14, Math.ceil(L / 5)))); });
    return { layers: [], camera: [], post: {}, sfx: [{ t: n.t, sound: 'whoosh_deep', db: -12 }] };
  },
};

// ── decode_text_field `stack` mode (r05): stacked words in condensed caps INSIDE a frame window, line by line ──────────────
function decodeStack(n, E) {
  const st = n.stack, t0 = n.t, out = n.out != null ? +n.out : t0 + n.dur, [cx, cy, w, h] = st.rect, lines = (st.lines || ['HE', 'IS', 'NOT', 'DEAD']).map(String);
  const font = st.font || 'Oswald VF', wt = st.weight || 500, lead = fin(st.leading, 0.95), m = mctx();
  const fm = fontMetrics(font, wt, 200), capR = fm.cap / 200;
  let size = (h * fin(st.fill, 0.8)) / (lines.length * lead) / (capR / 0.72) * 0.9;
  m.font = `${wt} ${size}px "${font}"`; m.letterSpacing = '0px';
  // a line too wide for the window is first squeezed horizontally (down to st.squeeze, condensed caps), then the size drops
  const widest = Math.max(...lines.map(s => m.measureText(s).width)), sqMin = cl(fin(st.squeeze, 1), 0.5, 1);
  let sq = widest > w * 0.88 ? Math.max(sqMin, w * 0.88 / widest) : 1; if (widest * sq > w * 0.88) size *= w * 0.88 / (widest * sq);
  const pitch = size * lead, top = -(lines.length - 1) * pitch / 2, gl = [...(st.glyphs || 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&?')];
  const lockAt = (i, j) => t0 + fin((st.lock_times || [])[i], 0.2 + 0.5 * i) + Math.floor(H3(i * 31 + j, 7, strSeed(n.seed)) * fin(st.jitter, 4)) / OFPS;
  const rate = fin(st.rate, 15), col = st.color || '#C8102E', bloom = rgba(st.bloom_color || '#FF1E2E', 0.9);
  const def = { cw: 1600, key: t => Math.floor((t - t0) * rate + 1e-6),
    draw(x, ww, hh, k, t) {
      if (t < t0) return; const step = Math.floor((t - t0) * rate + 1e-6);
      if (st.interior) { x.fillStyle = st.interior; x.fillRect(0, 0, w, h); }
      x.font = `${wt} ${size}px "${font}", "Oswald", "Bebas Neue", sans-serif`; x.textBaseline = 'middle'; x.textAlign = 'center';
      lines.forEach((s, i) => {
        const y = h / 2 + top + i * pitch + size * 0.04, chars = [...s], tot0 = chars.map(c => x.measureText(c).width).reduce((a, v) => a + v, 0);
        const sx = tot0 * sq > w * 0.88 ? w * 0.88 / tot0 : sq, widths = chars.map(c => x.measureText(c).width * sx), tot = widths.reduce((a, v) => a + v, 0);
        let X0 = (w - tot) / 2;
        chars.forEach((c, j) => { const cxj = X0 + widths[j] / 2; X0 += widths[j]; if (c === ' ') return;
          const locked = t >= lockAt(i, j), g = locked ? c : gl[Math.floor(H3(step, i * 97 + j, strSeed(n.seed) + 5) * gl.length) % gl.length];
          x.fillStyle = col; x.globalAlpha = locked ? 1 : 0.62; x.save(); x.translate(cxj, y); x.scale(sx, 1);
          if (locked) { x.shadowColor = bloom; x.shadowBlur = fin(st.bloom, 10) * k; x.fillText(g, 0, 0); x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; }
          x.fillText(g, 0, 0); x.restore(); });
      });
      x.globalAlpha = 1;
    } };
  const lastLock = Math.max(...lines.map((s, i) => lockAt(i, s.length)));
  return { layers: [dynLayer(E, { id: n.id, x: cx, y: cy, w, h, anchor: [0.5, 0.5], in: t0, out, order: n.order, tags: ['text', 'decode'] }, def)], camera: [], post: {},
    sfx: [{ t: t0, sound: 'scan', db: -20, dur: +(lastLock - t0).toFixed(2) }] };
}

// ── registration + inspection ─────────────────────────────────────────────────────────────────────────────────────────
XC.intel_d = { get RG() { return RG; }, dynLayer, addPass, drawCurledPage, brushTexture, version: '1.0' };
} catch (e) {                                                         // never break a page that bundles every pack
  try { window.__err_intel_d = String(e && e.stack || e); console.error('skills_intel_d:', e); } catch (e2) { /* no window */ }
}
})();
