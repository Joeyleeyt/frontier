// xedit/js/skills_gambit.js — GAMBIT (r07, createwadnan 2038861878332723352): power politics as a paper collage — blue
// stage, red board, grayscale offset-print cut-outs, torn Klein-blue paper, typewriter captions, CRT grille, ON TWOS.
// Study: frontier_refs/xedit/study/r07/STUDY.md (§9 = style bible) + skills.json. Look tokens: xedit/styles/gambit.json.
//
// What this pack adds without touching core.js:
//  • a frame wrapper around XC.frame / XC.measure — a pure pass-through unless a GAMBIT skill is in the timeline.
//    on_twos_stepping quantises the clock (output frame k → pose step floor(k·fps/30), so 30 fps holds exactly 2 frames at
//    15 poses/s (12 poses/s gave a 3-2-3-2 judder that reads as stutter — Robin 10-15), camera included); motion blur only inside blur windows the skills declare (n sub-poses spread over
//    the step, never across a cut); the GAMBIT finishing stack is drawn on the final canvas: defocus / smear / shake
//    / tear → 6 px CRT grille → grain held per step → scratches + blueprint lines → vignette → bloom → black.
//    GAMBIT specs set "shutter": 1 (the pack does its own step blur) and leave core post grain/vignette/bloom off.
//  • generators gb_stage, gb_paper, gb_board, gb_torn, gb_rim, gb_numeral, gb_cross, gb_stamp, gb_map, gb_pedestal,
//    gb_ring, gb_calendar, gb_memo — every coloured shape has torn edges and a lighter fibre rim.
// Photos arrive pre-baked by the asset step (grey_cutout_offset_print: grayscale, contrast 1.25, 3 px ink outline,
// 2 px #1A2BE0 offset); the skill of that name re-creates the treatment at build time for unbaked cut-outs.
// World convention here: the layout camera is identity, a layer at depth z placed for screen (u, v) sits at world
// ((u-.5)·W·z, (v-.5)·H·z); posters own the camera inside their span and cut it absolutely at their start.
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, PRE_IDS = new Set(Object.keys(XC.SKILL));
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr, EASE } = U;
const ease = U.ease;
const TAU = Math.PI * 2, DEG = Math.PI / 180, OFPS = 30;
const PAL = {
  stage_blue: '#1A30A6', stage_hot: '#2B40C0', stage_edge: '#0E1A6A', klein: '#0A14B8', print_blue: '#1A2BE0',
  token: '#1D3DAE', token_hi: '#2948C5', crimson: '#B00020', board: '#610009', board_dk: '#3D0005', shadow_red: '#1A0005',
  paper: '#9C9C9C', paper_lt: '#D3D3D3', paper_dk: '#696969', ink: '#131216', ink0: '#0A0A0A', white: '#E8E8E8', ghost: '#6E6E6E',
};
const FONT = { title: 'Anton', tag: 'Courier Prime', caption: 'Courier Prime' };
const WX = (u, z = 1) => (u - 0.5) * W * z, WY = (v, z = 1) => (v - 0.5) * H * z;
const clone = o => JSON.parse(JSON.stringify(o || {}));
const stepT = (t, fps = 15) => Math.ceil(t * fps - 2e-3) / fps;             // the first pose time ≥ t (rounded specs tolerated)
const vis = (L, t0, t1) => Object.assign(L, { in: t0, out: t1 });
const H_ = (k, s) => hash(k | 0, s | 0, 977);

// ── text metrics (fonts are loaded before build: kits.py PAGE awaits document.fonts) ───────────────────────────────
let _mx = null;
function mctx() { if (!_mx) { const c = document.createElement('canvas'); c.width = c.height = 8; _mx = c.getContext('2d'); } return _mx; }
const fontCss = (font, weight, size) => `normal ${weight || 400} ${size}px "${font}", "Courier Prime", Georgia, serif`;
function textW(str, font, weight, size, track) {
  const x = mctx(); x.font = fontCss(font, weight, size); x.letterSpacing = `${track || 0}px`; return x.measureText(String(str)).width;
}
const _met = {};
function metrics(font, weight) {                  // per 1 px of font size: cap height, digit height, box ascent/descent
  const k = `${font}|${weight}`; if (_met[k]) return _met[k];
  const x = mctx(); x.font = fontCss(font, weight, 200); x.letterSpacing = '0px';
  const mH = x.measureText('H'), m0 = x.measureText('0123456789'), fm = x.measureText('Hg');
  return (_met[k] = { cap: (mH.actualBoundingBoxAscent || 145) / 200, digit: (m0.actualBoundingBoxAscent || 145) / 200,
    asc: (fm.fontBoundingBoxAscent || 170) / 200, desc: (fm.fontBoundingBoxDescent || 45) / 200 });
}

// ── deterministic noise ─────────────────────────────────────────────────────────────────────────────────────────
function vnoise(n, seed, scale) {                // 1-D value noise, n samples, cosine between knots every `scale`
  const r = U.rng(seed), knots = []; for (let i = 0; i < n / scale + 3; i++) knots.push(r() * 2 - 1);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), t = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = knots[k] * (1 - t) + knots[k + 1] * t; }
  return out;
}
const edgeN = (n1, n2, i) => 0.72 * n1[i] + 0.38 * n2[i];
// a torn rectangle outline in box px: top/bottom noise is a function of absolute x (states of an unroll share it),
// the right edge has its own seed (a new tear every step); amp px, displacement inward only (stays in the canvas)
function tornRect(w, h, amp, seed, cut, seedR, step = 3) {
  const x1 = cut === undefined ? w : cut, pts = [];
  const nT = Math.max(2, Math.ceil(w / step)), nV = Math.max(2, Math.ceil(h / step));
  const t1 = vnoise(nT + 2, seed * 31 + 1, 4), t2 = vnoise(nT + 2, seed * 53 + 2, 1.4);
  const b1 = vnoise(nT + 2, seed * 31 + 3, 4), b2 = vnoise(nT + 2, seed * 53 + 4, 1.4);
  const l1 = vnoise(nV + 2, seed * 31 + 5, 4), l2 = vnoise(nV + 2, seed * 53 + 6, 1.4);
  const r1 = vnoise(nV + 2, (seedR === undefined ? seed : seedR) * 31 + 7, 4), r2 = vnoise(nV + 2, (seedR === undefined ? seed : seedR) * 53 + 8, 1.4);
  const d = (a, b, i) => amp * (1 + edgeN(a, b, i)) * 0.5 + 0.5;
  const iT = Math.max(1, Math.ceil(x1 / step));
  for (let i = 0; i <= iT; i++) { const x = Math.min(x1, i * step); pts.push([x, d(t1, t2, Math.min(nT, Math.round(x / step)))]); }
  for (let i = 0; i <= nV; i++) { const y = i * h / nV; pts.push([x1 - d(r1, r2, i), y]); }
  for (let i = iT; i >= 0; i--) { const x = Math.min(x1, i * step); pts.push([x, h - d(b1, b2, Math.min(nT, Math.round(x / step)))]); }
  for (let i = nV; i >= 0; i--) { const y = i * h / nV; pts.push([d(l1, l2, i), y]); }
  return pts;
}
function tornCircle(r, amp, seed, cx, cy, n = 220) {
  const a = vnoise(n + 2, seed * 13 + 1, 7), b = vnoise(n + 2, seed * 29 + 2, 2.2), pts = [];
  for (let i = 0; i < n; i++) { const t = i / n * TAU, rr = r - amp * (1 + edgeN(a, b, i)) * 0.5; pts.push([cx + Math.cos(t) * rr, cy + Math.sin(t) * rr]); }
  return pts;
}
function pathOf(x, pts, k = 1) { x.beginPath(); pts.forEach((p, i) => i ? x.lineTo(p[0] * k, p[1] * k) : x.moveTo(p[0] * k, p[1] * k)); x.closePath(); }
function speck(x, w, h, n, col, a0, a1, seed, sz) {
  const r = U.rng(seed); for (let i = 0; i < n; i++) { x.fillStyle = rgba(col, mix(a0, a1, r())); const s = sz * (0.4 + r()); x.fillRect(r() * w, r() * h, s, s); }
}
function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }
function paperFill(x, pw, ph, col, k, seed, noise = 0.06) {    // flat ink colour + printing noise + soft mottling
  x.fillStyle = col; x.fillRect(0, 0, pw, ph);
  const r = U.rng(seed);
  for (let i = 0; i < 10; i++) { const X = r() * pw, Y = r() * ph, R = (80 + r() * 300) * k, g = x.createRadialGradient(X, Y, 0, X, Y, R);
    g.addColorStop(0, rgba(r() < 0.5 ? '#000000' : '#FFFFFF', 0.035 + r() * 0.03)); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(X - R, Y - R, 2 * R, 2 * R); }
  speck(x, pw, ph, pw * ph / 26, '#FFFFFF', 0, noise, seed + 1, 1.6 * k);
  speck(x, pw, ph, pw * ph / 26, '#000000', 0, noise * 1.3, seed + 2, 1.6 * k);
}
function fibreRim(x, pts, k, col, px) {           // a 1-2 px lighter rim just inside a torn edge (paper fibres)
  x.save(); pathOf(x, pts, k); x.clip(); x.lineJoin = 'round'; x.strokeStyle = col; x.lineWidth = px * 2; pathOf(x, pts, k); x.stroke(); x.restore();
}
const lighter = (c, f = 0.35) => colStr(mixCol(c, '#FFFFFF', f));

// ── generators (each draws once into a texture; the layer's w × h world px map onto pw × ph) ────────────────────────
GEN.gb_stage = (p, pw, ph) => {                   // the blue cyclorama: hot spot left of centre, edges fall off
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W);
  const hot = p.hot || [0.38, 0.45], g = x.createRadialGradient(pw * hot[0], ph * hot[1], 0, pw * hot[0], ph * hot[1], Math.max(pw, ph) * 0.78);
  g.addColorStop(0, p.c_hot || PAL.stage_hot); g.addColorStop(0.42, p.c_mid || PAL.stage_blue); g.addColorStop(1, p.c_edge || PAL.stage_edge);
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const r = U.rng(p.seed || 'stage');
  for (let i = 0; i < 14; i++) { const X = r() * pw, Y = r() * ph, R = (120 + r() * 380) * k, gg = x.createRadialGradient(X, Y, 0, X, Y, R);
    gg.addColorStop(0, rgba(r() < 0.5 ? '#000010' : '#4060FF', 0.05 + r() * 0.04)); gg.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = gg; x.fillRect(X - R, Y - R, 2 * R, 2 * R); }
  speck(x, pw, ph, pw * ph / 40, '#FFFFFF', 0, 0.05, 3, 1.5 * k);
  return c;
};
GEN.gb_paper = (p, pw, ph) => {                   // grey paper: left/centre light → dark right edge, corners darker
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W);
  const cols = p.colors || [PAL.paper_lt, '#C4C4C4', PAL.paper, PAL.paper_dk];
  const g = x.createLinearGradient(0, 0, pw, 0); g.addColorStop(0, cols[0]); g.addColorStop(0.45, cols[1]); g.addColorStop(0.8, cols[2]); g.addColorStop(1, cols[3]);
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const v = x.createRadialGradient(pw * 0.42, ph * 0.45, Math.min(pw, ph) * 0.3, pw * 0.42, ph * 0.45, Math.max(pw, ph) * 0.72);
  v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.30)'); x.fillStyle = v; x.fillRect(0, 0, pw, ph);
  speck(x, pw, ph, pw * ph / 30, '#FFFFFF', 0, 0.06, 5, 1.4 * k);
  speck(x, pw, ph, pw * ph / 30, '#000000', 0, 0.05, 6, 1.4 * k);
  const r = U.rng(p.seed || 'fibre'); x.lineWidth = 0.8 * k;
  for (let i = 0; i < 260; i++) { const X = r() * pw, Y = r() * ph, a = r() * TAU, l = (6 + r() * 26) * k;
    x.strokeStyle = rgba(r() < 0.6 ? '#FFFFFF' : '#000000', 0.05 + r() * 0.05); x.beginPath(); x.moveTo(X, Y); x.quadraticCurveTo(X + Math.cos(a + 0.6) * l * 0.5, Y + Math.sin(a + 0.6) * l * 0.5, X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke(); }
  return c;
};
GEN.gb_board = (p, pw, ph) => {                   // perspective checkerboard floor, horizon = the texture's top edge
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W), w = pw, h = ph;
  const ca = p.c_a || PAL.board, cb = p.c_b || PAL.board_dk, cols = fin(p.cols, 14), rows = fin(p.rows, 9);
  const vpx = w * 0.5, near = fin(p.near, 1.0), far = fin(p.far, 9.0);   // depth range of the visible board
  const yOf = d => h * (1 / d - 1 / far) / (1 / near - 1 / far);          // depth → px from the horizon
  const half = fin(p.half, 1.25);                                          // board half width at the near edge (in w)
  x.fillStyle = cb; x.fillRect(0, 0, w, h);
  for (let j = 0; j < rows; j++) {
    const d0 = mix(near, far, Math.pow(j / rows, 1.6)), d1 = mix(near, far, Math.pow((j + 1) / rows, 1.6));
    const y0 = yOf(d0), y1 = yOf(d1);
    for (let i = -cols; i < cols; i++) {
      if (((i + j) % 2 + 2) % 2) continue;
      const X0 = i / cols * half * w, X1 = (i + 1) / cols * half * w;
      const px = (X, d) => vpx + X * near / d;
      x.beginPath(); x.moveTo(px(X0, d0), y0); x.lineTo(px(X1, d0), y0); x.lineTo(px(X1, d1), y1); x.lineTo(px(X0, d1), y1); x.closePath();
      x.fillStyle = ca; x.fill();
    }
  }
  const g = x.createLinearGradient(0, 0, 0, h);                           // far = dark, a light pool in front
  g.addColorStop(0, 'rgba(10,0,2,0.78)'); g.addColorStop(0.18, 'rgba(10,0,2,0.38)'); g.addColorStop(0.55, 'rgba(10,0,2,0.05)'); g.addColorStop(1, 'rgba(10,0,2,0.25)');
  x.fillStyle = g; x.fillRect(0, 0, w, h);
  const lp = x.createRadialGradient(w * 0.5, h * 0.75, 0, w * 0.5, h * 0.75, w * 0.45);
  lp.addColorStop(0, 'rgba(255,60,70,0.16)'); lp.addColorStop(1, 'rgba(255,60,70,0)'); x.globalCompositeOperation = 'screen'; x.fillStyle = lp; x.fillRect(0, 0, w, h);
  x.globalCompositeOperation = 'source-over';
  speck(x, w, h, w * h / 40, '#000000', 0, 0.12, 9, 1.6 * k);
  return c;
};
GEN.gb_torn = (p, pw, ph) => {                    // torn paper rectangle (box w × h), optional cut = visible right edge
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400);
  const pts = tornRect(fin(p.w, 400), fin(p.h, 300), fin(p.amp, 6), fin(p.seed, 1), p.cut, p.seed_r, fin(p.step, 3));
  x.save(); pathOf(x, pts, k); x.clip(); paperFill(x, pw, ph, p.color || PAL.klein, k, fin(p.seed, 1) + 11, fin(p.noise, 0.06)); x.restore();
  if (p.rim !== false) fibreRim(x, pts, k, rgba(lighter(p.color || PAL.klein, 0.45), 0.85), fin(p.rim_px, 1.4) * k);
  return c;
};
GEN.gb_rim = (p, pw, ph) => {                     // only the torn border band of a window (drawn over a masked subject)
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400), w = fin(p.w, 400), h = fin(p.h, 300), b = fin(p.band, 14);
  const pts = tornRect(w, h, fin(p.amp, 6), fin(p.seed, 1), undefined, undefined, 3);
  x.save(); x.beginPath(); pts.forEach((q, i) => i ? x.lineTo(q[0] * k, q[1] * k) : x.moveTo(q[0] * k, q[1] * k)); x.closePath();
  x.rect((b) * k, (b) * k, (w - 2 * b) * k, (h - 2 * b) * k); x.clip('evenodd');
  paperFill(x, pw, ph, p.color || PAL.klein, k, fin(p.seed, 1) + 11, 0.06); x.restore();
  fibreRim(x, pts, k, rgba(lighter(p.color || PAL.klein, 0.45), 0.85), 1.4 * k);
  return c;
};
GEN.gb_numeral = (p, pw, ph) => {                 // Anton numerals/word with ink-stamp roughened edges and mottled ink
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400);
  const size = fin(p.size, 300) * k, pad = fin(p.pad, 20) * k;
  x.font = fontCss(p.font || 'Anton', p.weight || 400, size); x.letterSpacing = `${fin(p.track, 0) * k}px`;
  x.textBaseline = 'alphabetic'; x.fillStyle = '#000000';
  x.fillText(String(p.text), pad, pad + fin(p.base, 0) * k);
  const rough = fin(p.rough, 2.6) * k;
  if (rough > 0.3 && pw * ph < 4.5e6) {
    const b = canvas(pw, ph), bx = b.getContext('2d'); bx.filter = `blur(${(rough * 0.55).toFixed(2)}px)`; bx.drawImage(c, 0, 0); bx.filter = 'none';
    const d = bx.getImageData(0, 0, pw, ph), a = d.data, cell = Math.max(2, Math.round(3 * k)), gw = Math.ceil(pw / cell) + 2;
    const grid = new Float32Array(gw * (Math.ceil(ph / cell) + 2)); const r = U.rng(String(p.text) + (p.seed || 3)); for (let i = 0; i < grid.length; i++) grid[i] = r() - 0.5;
    for (let yy = 0; yy < ph; yy++) for (let xx = 0; xx < pw; xx++) {
      const i = (yy * pw + xx) * 4, av = a[i + 3] / 255; if (av <= 0.02) { a[i + 3] = 0; continue; }
      const gx = xx / cell, gy = yy / cell, ix = gx | 0, iy = gy | 0, fx = gx - ix, fy = gy - iy;
      const n = mix(mix(grid[iy * gw + ix], grid[iy * gw + ix + 1], fx), mix(grid[(iy + 1) * gw + ix], grid[(iy + 1) * gw + ix + 1], fx), fy);
      const v = cl((av - 0.5 + n * 0.55) * 7 + 0.5);
      a[i] = a[i + 1] = a[i + 2] = 0; a[i + 3] = Math.round(v * 255);
    }
    x.clearRect(0, 0, pw, ph); bx.putImageData(d, 0, 0); x.drawImage(b, 0, 0);
  }
  x.globalCompositeOperation = 'source-in'; x.fillStyle = p.color || PAL.ink; x.fillRect(0, 0, pw, ph);
  x.globalCompositeOperation = 'destination-out'; speck(x, pw, ph, pw * ph / 90, '#000000', 0.04, 0.22, 7, 2.2 * k);
  x.globalCompositeOperation = 'source-over';
  return c;
};
GEN.gb_cross = (p, pw, ph) => {                   // red crosshair: ring, 4 ticks, centre dot
  const c = canvas(pw, ph), x = c.getContext('2d'), s = Math.min(pw, ph), lw = fin(p.lw, 5) * pw / fin(p.w, 160), col = p.color || PAL.crimson;
  x.strokeStyle = col; x.fillStyle = col; x.lineWidth = lw; x.lineCap = 'butt';
  const cx = pw / 2, cy = ph / 2, R = s * 0.36;
  x.beginPath(); x.arc(cx, cy, R, 0, TAU); x.stroke();
  x.lineWidth = lw * 0.6; x.beginPath(); x.arc(cx, cy, R * 0.55, 0, TAU); x.stroke();
  x.lineWidth = lw; for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { x.beginPath(); x.moveTo(cx + dx * R * 0.72, cy + dy * R * 0.72); x.lineTo(cx + dx * s * 0.49, cy + dy * s * 0.49); x.stroke(); }
  x.beginPath(); x.arc(cx, cy, lw * 0.9, 0, TAU); x.fill();
  return c;
};
GEN.gb_stamp = (p, pw, ph) => {                   // Anton CAPS in a 4 px crimson frame, worn ink
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 600), h = fin(p.h, 160), k = pw / w, col = p.color || PAL.crimson;
  x.scale(k, k); x.strokeStyle = col; x.fillStyle = col; x.lineWidth = fin(p.frame, 7);
  x.strokeRect(8, 8, w - 16, h - 16); x.lineWidth = 2.5; x.strokeRect(19, 19, w - 38, h - 38);
  const size = (h - 60) / metrics('Anton', 400).cap; x.font = fontCss('Anton', 400, size); x.letterSpacing = `${size * 0.06}px`;
  x.textAlign = 'center'; x.textBaseline = 'alphabetic'; x.fillText(String(p.text || 'STAMP').toUpperCase(), w / 2 + size * 0.03, h / 2 + size * metrics('Anton', 400).cap / 2, w - 60);
  x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'destination-out';
  speck(x, pw, ph, pw * ph / 45, '#000000', 0.25, 0.9, 41, 2.4 * k);
  const r = U.rng('stampwear'); for (let i = 0; i < 6; i++) { x.globalAlpha = 0.25 + r() * 0.3; x.fillRect(r() * pw, r() * ph, (20 + r() * 80) * k, (2 + r() * 5) * k); }
  x.globalAlpha = 1; x.globalCompositeOperation = 'source-over';
  return c;
};
GEN.gb_map = (p, pw, ph) => {                     // map shapes (box px polygons) as flat torn paper cut-outs
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 1000), ox = fin(p.ox, 0), oy = fin(p.oy, 0);
  const shapes = p.shapes || [], col = p.color || PAL.klein;
  x.save(); x.beginPath();
  for (const s of shapes) { s.pts.forEach((q, i) => i ? x.lineTo((q[0] - ox) * k, (q[1] - oy) * k) : x.moveTo((q[0] - ox) * k, (q[1] - oy) * k)); x.closePath(); }
  x.clip(); paperFill(x, pw, ph, col, k, fin(p.seed, 5), 0.07); x.restore();
  x.lineJoin = 'round'; x.strokeStyle = rgba(lighter(col, 0.4), 0.7); x.lineWidth = 1.6 * k;
  for (const s of shapes) { x.beginPath(); s.pts.forEach((q, i) => i ? x.lineTo((q[0] - ox) * k, (q[1] - oy) * k) : x.moveTo((q[0] - ox) * k, (q[1] - oy) * k)); x.closePath(); x.stroke(); }
  if (p.ink !== false) { x.strokeStyle = rgba(PAL.ink0, 0.55); x.lineWidth = 2.2 * k; x.globalCompositeOperation = 'destination-over';
    for (const s of shapes) { x.beginPath(); s.pts.forEach((q, i) => i ? x.lineTo((q[0] - ox + 2.5) * k, (q[1] - oy + 2.5) * k) : x.moveTo((q[0] - ox + 2.5) * k, (q[1] - oy + 2.5) * k)); x.closePath(); x.fillStyle = rgba(PAL.print_blue, p.offset === false ? 0 : 0.9); x.fill(); }
    x.globalCompositeOperation = 'source-over'; }
  return c;
};
GEN.gb_pedestal = (p, pw, ph) => {                // a painted blue cylinder pedestal (token blue), elliptical top
  const c = canvas(pw, ph), x = c.getContext('2d'), w = pw, h = ph, ry = Math.min(h * 0.12, w * 0.16), col = p.color || PAL.token;
  const g = x.createLinearGradient(0, 0, w, 0); g.addColorStop(0, colStr(mixCol(col, '#000010', 0.45))); g.addColorStop(0.35, lighter(col, 0.22));
  g.addColorStop(0.62, col); g.addColorStop(1, colStr(mixCol(col, '#000010', 0.6)));
  x.fillStyle = g; x.beginPath(); x.moveTo(0, ry); x.lineTo(0, h - ry); x.ellipse(w / 2, h - ry, w / 2, ry, 0, Math.PI, 0, true); x.lineTo(w, ry); x.closePath(); x.fill();
  x.fillStyle = lighter(col, 0.3); x.beginPath(); x.ellipse(w / 2, ry, w / 2, ry, 0, 0, TAU); x.fill();
  x.strokeStyle = rgba(PAL.ink0, 0.9); x.lineWidth = Math.max(2, w * 0.008); x.beginPath(); x.ellipse(w / 2, ry, w / 2 - 1, ry - 1, 0, 0, TAU); x.stroke();
  x.beginPath(); x.moveTo(1, ry); x.lineTo(1, h - ry); x.ellipse(w / 2, h - ry, w / 2 - 1, ry - 1, 0, Math.PI, 0, true); x.lineTo(w - 1, ry); x.stroke();
  speck(x, w, h, w * h / 60, '#000000', 0, 0.1, 13, 2);
  return c;
};
GEN.gb_ring = (p, pw, ph) => {                    // boxing-ring floor in perspective: canvas floor + 3 crimson ropes
  const c = canvas(pw, ph), x = c.getContext('2d'), w = pw, h = ph;
  const g = x.createLinearGradient(0, 0, 0, h); g.addColorStop(0, '#2A0004'); g.addColorStop(0.3, '#5A0710'); g.addColorStop(1, '#7A0E18');
  x.fillStyle = g; x.beginPath(); x.moveTo(w * 0.16, 0); x.lineTo(w * 0.84, 0); x.lineTo(w * 1.1, h); x.lineTo(-w * 0.1, h); x.closePath(); x.fill();
  speck(x, w, h, w * h / 50, '#000000', 0, 0.15, 17, 2);
  for (let i = 0; i < 3; i++) {
    const y = h * (0.08 + i * 0.07), sag = h * 0.02;
    x.strokeStyle = i % 2 ? '#E8E8E8' : PAL.crimson; x.lineWidth = h * 0.022;
    x.beginPath(); x.moveTo(w * 0.15, y - h * 0.1); x.quadraticCurveTo(w * 0.5, y - h * 0.1 + sag, w * 0.85, y - h * 0.1); x.stroke();
  }
  x.fillStyle = '#1A1A1A'; for (const fx of [0.15, 0.85]) x.fillRect(w * fx - w * 0.008, 0, w * 0.016, h * 0.22);
  return c;
};
GEN.gb_calendar = (p, pw, ph) => {                // a tear-off calendar page: grey paper, Klein header band, binding holes
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 600), h = fin(p.h, 760), k = pw / w;
  const pts = tornRect(w, h, 4, fin(p.seed, 9), undefined, undefined, 3);
  x.save(); pathOf(x, pts, k); x.clip(); paperFill(x, pw, ph, p.paper || '#D6D6D2', k, 21, 0.05);
  x.fillStyle = PAL.klein; x.fillRect(0, 0, pw, h * 0.24 * k); speck(x, pw, h * 0.24 * k, pw * h * 0.24 * k / 30, '#FFFFFF', 0, 0.06, 22, 1.5 * k);
  x.restore(); fibreRim(x, pts, k, 'rgba(255,255,255,0.6)', 1.2 * k);
  x.fillStyle = 'rgba(10,10,10,0.85)'; for (let i = 0; i < 7; i++) { x.beginPath(); x.arc((w * 0.14 + i * w * 0.12) * k, h * 0.06 * k, 7 * k, 0, TAU); x.fill(); }
  return c;
};
GEN.gb_memo = (p, pw, ph) => {                    // a plain typed sheet (no letterhead, no seal: a graphic, not a record)
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 900), h = fin(p.h, 1100), k = pw / w;
  const pts = tornRect(w, h, 3, fin(p.seed, 4), undefined, undefined, 3);
  x.save(); pathOf(x, pts, k); x.clip(); paperFill(x, pw, ph, p.paper || '#DAD9D4', k, 31, 0.05);
  const g = x.createLinearGradient(0, 0, pw, 0); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,0.10)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  x.restore(); fibreRim(x, pts, k, 'rgba(255,255,255,0.5)', 1 * k);
  return c;
};

// ── the GAMBIT clock + finishing stack: a wrapper around XC.frame / XC.measure ─────────────────────────────────────
// Registries are filled by expand() (once per page build) and are static afterwards, so a frame stays a pure function
// of t. With no GAMBIT node in the timeline every registry is empty and the wrapper calls the core frame unchanged.
const G = { on: false, fps: 15, look: null, fx: [], blur: [], cuts: [], black: [], blueprint: [], tears: [] };
const active = () => !!(G.on || G.look || G.fx.length || G.blur.length || G.tears.length || G.black.length);
function poseOf(t) {                                // output time → frame k, pose step s, pose time tq
  const k = Math.floor(t * OFPS + 1e-3);
  if (!G.on) return { k, s: k, tq: t };
  const s = Math.floor(k * G.fps / OFPS + 1e-6);
  return { k, s, tq: s / G.fps };
}
const inWin = (list, tq) => { for (const b of list) if (tq >= b.t0 - 1e-6 && tq < b.t1 - 1e-6) return b; return null; };
function cutBefore(tq) { let c = -1e9; for (const x of G.cuts) if (x <= tq + 1e-6 && x > c) c = x; return c; }
let OUT = null, ACC = null, TMP = null, TMP2 = null, HA = null, HB = null, BL1 = null, BL2 = null, VG = null, GRP = null, GLP = null, GRT = null;
function outCtx() {
  if (!OUT) { const c = document.querySelector('#scene canvas.full') || document.querySelector('canvas.full'); if (!c) return null; OUT = c.getContext('2d'); }
  return OUT;
}
function c2(w, h) { const c = canvas(w, h); return { c, x: c.getContext('2d') }; }
function reset(x) { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; }
function seq(fns) {                                 // run steps in order; a step may return a promise (video seeks)
  let p = null;
  for (const f of fns) { if (p) p = p.then(() => f()); else { const r = f(); if (r && typeof r.then === 'function') p = r; } }
  return p || undefined;
}
function snapTo(dst) { const x = outCtx(); if (!x) return; reset(dst.x); dst.x.globalCompositeOperation = 'copy'; dst.x.drawImage(x.canvas, 0, 0); reset(dst.x); }
function accAdd(i) { const x = outCtx(); if (!x) return; if (!ACC) ACC = c2(W, H); reset(ACC.x);
  if (i === 0) ACC.x.globalCompositeOperation = 'copy'; else ACC.x.globalAlpha = 1 / (i + 1);
  ACC.x.drawImage(x.canvas, 0, 0); reset(ACC.x); }
function accOut() { const x = outCtx(); if (!x || !ACC) return; reset(x); x.globalCompositeOperation = 'copy'; x.drawImage(ACC.c, 0, 0); reset(x); }

const _frame = XC.frame, _measure = XC.measure;
XC.frame = function (t) {
  if (!active()) return _frame(t);
  const P = poseOf(Math.max(0, +t || 0)), tq = P.tq, b = inWin(G.blur, tq), tr = inWin(G.tears, tq), steps = [];
  if (tr) { if (!TMP) TMP = c2(W, H); steps.push(() => _frame(tr.t_out)); steps.push(() => snapTo(TMP)); }
  if (b && b.n > 1) {
    const c0 = cutBefore(tq);
    for (let i = 0; i < b.n; i++) { const te = Math.max(c0, tq - b.span / G.fps * (1 - i / (b.n - 1)));
      steps.push(() => _frame(te)); steps.push(() => accAdd(i)); }
    steps.push(accOut);
  } else steps.push(() => _frame(tq));
  steps.push(() => finish(tq, P.s, tr));
  return seq(steps);
};
XC.measure = function (t) {
  if (!active()) return _measure(t);
  const t0 = performance.now(), r = XC.frame(t);
  const done = () => { const x = outCtx(); if (x) x.getImageData(0, 0, 1, 1); return performance.now() - t0; };
  return r && r.then ? r.then(done) : done();
};
XC.gambit = { G, poseOf, version: '1.0' };          // inspection (stills/debug); not part of the page contract
// fast-shutter frame key (core XC.frameKey; speed agent 2026-10-15, additive): with the pose clock on, a GAMBIT frame is a
// pure function of its pose step (camera, blur windows, tears, the finish — grain and shake are held per step), so held
// poses repeat exactly and xedit/fastshutter.py draws each pose once. Answered only while this wrapper is the outermost
// one around the core's own frame; otherwise the previous answer (null for a wrapped frame: every frame is drawn).
const GWRAP = XC.frame, _gfk = XC.frameKey;
if (typeof _gfk === 'function' && typeof XC.clock === 'function') {
  XC.frameKey = function (t) {
    if (XC.frame !== GWRAP || (XC.coreFrame && _frame !== XC.coreFrame)) return _gfk(t);
    t = Math.max(0, +t || 0);
    if (!active()) return XC.clock(t);                      // a pass-through: the core's own clock
    if (!G.on) return null;                                  // the finish without the pose clock: every frame its own
    const P = poseOf(t);
    return 'g' + P.s + '|' + XC.clock(P.tq);
  };
  XC.frameKey.stepped = true;
}

function finish(tq, s, tr) {
  const x = outCtx(); if (!x) return; reset(x);
  if (tr) drawTear(x, tr, tq);
  for (const f of G.fx) if (tq >= f.t0 - 1e-6 && tq < f.t1 - 1e-6) applyFx(x, f, tq, s);       // end-exclusive: the cut frame is clean
  const L = G.look;
  if (L && tq >= L.t0 - 1e-6 && tq <= L.t1 + 1e-6) {
    if (L.grille > 0) grille(x, L);
    if (L.grain > 0) grain(x, L, s);
    scratches(x, L, s, tq);
    if (L.vignette > 0) vignette(x, L);
    if (L.bloom > 0) bloom(x, L);
  }
  let bk = 0; for (const k of G.black) bk = Math.max(bk, mix(k.a0, k.a1, ease(k.ease || 'smooth', sg(tq, k.t0, k.t1))) * (tq >= k.t0 - 1e-6 && (k.hold || tq <= k.t1 + 1e-6) ? 1 : 0));
  if (bk > 0.002) { x.fillStyle = `rgba(0,0,0,${cl(bk).toFixed(4)})`; x.fillRect(0, 0, W, H); }
  reset(x);
}
function fxP(f, tq) { return ease(f.ease || 'inQuad', sg(tq, f.t0, fin(f.pend, f.t1))); }   // pend: full strength on the last pose before the cut
function applyFx(x, f, tq, s) {
  const p = fxP(f, tq);
  if (f.type === 'defocus') {                       // whole-frame defocus at half resolution, drawn over the sharp frame
    const r = mix(fin(f.px0, 0), fin(f.px1, 12), p); if (r < 0.4) return;
    if (!HA) HA = c2(W / 2, H / 2); reset(HA.x); HA.x.clearRect(0, 0, W / 2, H / 2);
    HA.x.filter = `blur(${(r / 2).toFixed(2)}px)`; HA.x.drawImage(x.canvas, -8, -8, W / 2 + 16, H / 2 + 16); HA.x.filter = 'none';
    x.globalAlpha = cl(fin(f.alpha, 1) * Math.min(1, r / 2)); x.drawImage(HA.c, 0, 0, W, H); reset(x);
  } else if (f.type === 'smear') {                  // directional motion smear (8 copies, half res)
    const L = fin(f.px1, 40) * p; if (L < 1) return;
    if (!HA) HA = c2(W / 2, H / 2); if (!HB) HB = c2(W / 2, H / 2);
    reset(HA.x); HA.x.globalCompositeOperation = 'copy'; HA.x.drawImage(x.canvas, 0, 0, W / 2, H / 2); reset(HA.x);
    const d = f.dir || [1, 0], n = 8; reset(HB.x); HB.x.clearRect(0, 0, W / 2, H / 2);
    for (let i = 0; i < n; i++) { HB.x.globalAlpha = i === 0 ? 1 : 1 / (i + 1); const o = L / 2 * i / (n - 1);
      HB.x.drawImage(HA.c, d[0] * o - (d[0] > 0 ? 0 : 0), d[1] * o); }
    reset(HB.x); x.globalAlpha = cl(fin(f.alpha, 1)); x.drawImage(HB.c, 0, 0, W, H); reset(x);
  } else if (f.type === 'shake') {                  // 2-step shake on an impact (stamp, slam)
    if (!TMP2) TMP2 = c2(W, H); snapTo(TMP2);
    const a = fin(f.amp, 9) * (1 - p * 0.5), dx = (H_(s, 1) - 0.5) * 2 * a, dy = (H_(s, 2) - 0.5) * 2 * a;
    x.drawImage(TMP2.c, dx - W * 0.012, dy - H * 0.012, W * 1.024, H * 1.024);
  } else if (f.type === 'dim') {
    x.fillStyle = `rgba(0,0,0,${(fin(f.a, 0.3) * p).toFixed(4)})`; x.fillRect(0, 0, W, H);
  } else if (f.type === 'flash') {
    x.globalCompositeOperation = 'screen'; x.fillStyle = `rgba(255,255,255,${(fin(f.a, 0.4) * (1 - p)).toFixed(4)})`; x.fillRect(0, 0, W, H); reset(x);
  }
}
function tearLine(seed) {                           // a jagged near-vertical tear across the frame (diagonal lean)
  const r = U.rng(seed), pts = []; const n = 28;
  for (let i = 0; i <= n; i++) { const v = i / n; pts.push([W * (0.5 + (v - 0.5) * 0.18) + (r() - 0.5) * 34 + (i % 2 ? 9 : -9), v * (H + 40) - 20]); }
  return pts;
}
function drawTear(x, tr, tq) {
  const p = ease('inQuad', sg(tq, tr.t0, tr.t1)), line = tr._line || (tr._line = tearLine(tr.seed || 7));
  for (const side of [-1, 1]) {
    x.save();
    const off = side * p * W * 0.7, rot = side * p * 7 * DEG;
    x.translate(W / 2 + off, H / 2 + p * H * 0.08); x.rotate(rot); x.translate(-W / 2, -H / 2);
    x.beginPath();
    if (side < 0) { x.moveTo(-60, -60); line.forEach(q => x.lineTo(q[0], q[1])); x.lineTo(-60, H + 60); }
    else { x.moveTo(W + 60, -60); line.forEach(q => x.lineTo(q[0], q[1])); x.lineTo(W + 60, H + 60); }
    x.closePath(); x.save(); x.clip(); x.drawImage(TMP.c, 0, 0);
    x.strokeStyle = 'rgba(236,236,232,0.9)'; x.lineWidth = 7; x.beginPath(); line.forEach((q, i) => i ? x.lineTo(q[0], q[1]) : x.moveTo(q[0], q[1])); x.stroke();
    x.restore(); x.restore();
  }
}
function grille(x, L) {                             // vertical aperture-grille lines, period 6 px, ± L.grille levels
  if (!GLP) { const per = Math.max(2, Math.round(fin(L.period, 6))), c = canvas(per, 1), cx = c.getContext('2d'), prof = [-14, -8, 2, 10, 6, -4];
    for (let i = 0; i < per; i++) { const v = Math.round(128 + prof[Math.floor(i * 6 / per)] * fin(L.grille, 12) / 12 * 2.1); cx.fillStyle = `rgb(${v},${v},${v})`; cx.fillRect(i, 0, 1, 1); }
    GLP = x.createPattern(c, 'repeat'); }
  x.globalCompositeOperation = 'overlay'; x.fillStyle = GLP; x.fillRect(0, 0, W, H); reset(x);
}
function grain(x, L, s) {                           // mono grain, re-seeded per POSE step (held on twos)
  if (!GRP) { GRT = canvas(256, 256); const gx = GRT.getContext('2d'), d = gx.createImageData(256, 256); let q = 1234567;
    for (let i = 0; i < d.data.length; i += 4) { q = (Math.imul(q, 1664525) + 1013904223) >>> 0; const q2 = (Math.imul(q ^ 0x9e3779b9, 2246822519) >>> 0);
      const v = 128 + ((((q >>> 24) + (q2 >>> 24)) / 2) - 128) * 1.6; d.data[i] = d.data[i + 1] = d.data[i + 2] = cl(v, 0, 255); d.data[i + 3] = 255; }
    gx.putImageData(d, 0, 0); GRP = x.createPattern(GRT, 'repeat'); }
  const ox = Math.floor(H_(s, 11) * 256), oy = Math.floor(H_(s, 12) * 256);
  x.globalCompositeOperation = 'overlay'; x.globalAlpha = cl(L.grain * 2.2); x.fillStyle = GRP;
  x.translate(-ox, -oy); x.fillRect(ox, oy, W, H); reset(x);
}
function scratches(x, L, s, tq) {                   // white hairlines (top-left biased) + dust, new set every pose step
  const r = U.rng(9001 + s * 131), n = Math.round(fin(L.scratches, 4));
  x.lineCap = 'round';
  for (let i = 0; i < n; i++) {
    const X = Math.pow(r(), 1.6) * W * 0.8, Y = Math.pow(r(), 1.5) * H * 0.62, l = 40 + r() * 360, a = r() * TAU, bend = (r() - 0.5) * l * 0.5;
    x.strokeStyle = `rgba(255,255,255,${(0.12 + r() * 0.2) * fin(L.scratch_alpha, 1)})`; x.lineWidth = r() < 0.3 ? 1.6 : 1;
    x.beginPath(); x.moveTo(X, Y); x.quadraticCurveTo(X + Math.cos(a) * l / 2 - Math.sin(a) * bend, Y + Math.sin(a) * l / 2 + Math.cos(a) * bend, X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke();
  }
  for (let i = 0; i < 7; i++) { x.fillStyle = r() < 0.6 ? 'rgba(255,255,255,0.35)' : 'rgba(0,0,0,0.4)'; const sz = 1 + r() * 2.5; x.fillRect(r() * W, r() * H, sz, sz); }
  if (inWin(G.blueprint, tq)) {                     // faint blueprint lines on the blue stage: a rule with ticks + arcs
    const jx = (H_(s, 21) - 0.5) * 3, jy = (H_(s, 22) - 0.5) * 3, yy = H * 0.028 + jy;
    x.strokeStyle = 'rgba(210,225,255,0.20)'; x.lineWidth = 1.2;
    x.beginPath(); x.moveTo(W * 0.0 + jx, yy); x.lineTo(W * 0.97 + jx, yy); x.stroke();
    for (let i = 0; i < 9; i++) { const tx = W * (0.06 + i * 0.11) + jx; x.beginPath(); x.moveTo(tx, yy - 6); x.lineTo(tx, yy + (i % 3 ? 6 : 14)); x.stroke(); }
    x.strokeStyle = 'rgba(210,225,255,0.14)'; x.beginPath(); x.arc(W * 0.11 + jx, H * 0.26 + jy, H * 0.2, -1.9, 0.25); x.stroke();
    x.beginPath(); x.moveTo(W * 0.105 + jx, H * 0.03); x.lineTo(W * 0.105 + jx, H * 0.36); x.stroke();
    x.beginPath(); x.arc(W * 0.33 + jx, H * 0.2 + jy, H * 0.11, 2.2, 5.2); x.stroke();
  }
  reset(x);
}
function vignette(x, L) {
  if (!VG) { VG = canvas(480, 270); const g2 = VG.getContext('2d'), gg = g2.createRadialGradient(480 * 0.45, 270 * 0.45, 480 * 0.30, 480 * 0.45, 270 * 0.45, 480 * 0.78);
    gg.addColorStop(0, 'rgba(0,0,0,0)'); gg.addColorStop(1, 'rgba(0,0,0,1)'); g2.fillStyle = gg; g2.fillRect(0, 0, 480, 270); }
  x.globalAlpha = cl(L.vignette); x.drawImage(VG, 0, 0, W, H); reset(x);
}
function bloom(x, L) {
  if (!BL1) { BL1 = c2(W / 8, H / 8); BL2 = c2(W / 8, H / 8); }
  reset(BL1.x); BL1.x.globalCompositeOperation = 'copy'; BL1.x.filter = 'brightness(0.62) contrast(3.2)'; BL1.x.drawImage(x.canvas, 0, 0, W / 8, H / 8); BL1.x.filter = 'none';
  reset(BL2.x); BL2.x.globalCompositeOperation = 'copy'; BL2.x.filter = 'blur(3px)'; BL2.x.drawImage(BL1.c, 0, 0); BL2.x.filter = 'none';
  x.globalCompositeOperation = 'screen'; x.globalAlpha = cl(L.bloom); x.drawImage(BL2.c, 0, 0, W, H); reset(x);
}

// ── builders shared by the skills (each returns plain layer specs; skills assemble them) ────────────────────────────
// camera: a poster cuts the camera absolutely at its start (ease 'hold' = jump on the key), pivot = screen (pu, pv)
function camCut(t, zoom, pu = 0.5, pv = 0.5) {
  return { t, x: WX(pu), y: WY(pv), sx: (pu - 0.5) * W, sy: (pv - 0.5) * H, zoom, d: 0, rot: 0, ease: 'hold' };
}
// a move never sits exactly on a cut key (core splices keys by time: a key at the cut time would lose its 'hold')
const camMove = (t, dur, o) => Object.assign({ t: t + 1e-4, dur: Math.max(0.001, dur - 4e-4) }, o);
function registerCut(t) { G.cuts.push(t); }
const L0 = { dof: false };                          // every GAMBIT layer is a crisp print: no depth-of-field blur
function lay(o) { return Object.assign({}, L0, o); }

function bgLayer(id, gen, t0, t1, o = {}) {
  if (gen === 'gb_stage') G.blueprint.push({ t0, t1 });
  return lay(Object.assign({ id, kind: 'procedural', gen, w: W, h: H, fit: 'cover', x: 0, y: 0, z: 1, opaque: true, in: t0, out: t1, order: 0,
    tags: ['plate'], seed: id }, o));
}
// the red board: perspective floor (horizon = v) + duotone piece clusters standing on it; returns layers sharing rise keys
function boardLayers(id, t0, t1, o = {}) {
  const hz = fin(o.horizon, 0.65), riseK = o.rise ? { dy: [[o.rise[0], fin(o.rise_h, 0.30) * H], [o.rise[1], 0, 'outCubic']] } : {};
  const L = [lay({ id: id + '_floor', kind: 'procedural', gen: 'gb_board', w: W * 1.7, h: H * 0.62, anchor: [0.5, 0], x: WX(0.5), y: WY(hz),
    in: t0, out: t1, order: 2, keys: clone(riseK), c_a: o.c_a, c_b: o.c_b, half: 1.6 })];
  if (o.pieces !== false && E_.has(o.left || 'pieces_left')) {
    const pl = o.left || 'pieces_left', pr = o.right || 'pieces_right', h = fin(o.piece_h, 0.27) * H, base = WY(hz + fin(o.piece_drop, 0.045));
    const far = fin(o.far, 0.62);
    L.push(lay({ id: id + '_pl_far', kind: 'image', src: pl, h: h * far, anchor: [0, 1], x: WX(0.10), y: base - 0.012 * H, in: t0, out: t1, order: 3, keys: clone(riseK), filter: { bright: 0.62 } }));
    L.push(lay({ id: id + '_pr_far', kind: 'image', src: pr, h: h * far, anchor: [1, 1], x: WX(0.90), y: base - 0.012 * H, in: t0, out: t1, order: 3, keys: clone(riseK), filter: { bright: 0.62 } }));
    L.push(lay({ id: id + '_pl', kind: 'image', src: pl, h, anchor: [0, 1], x: WX(-0.035), y: base, in: t0, out: t1, order: 4, keys: clone(riseK) }));
    L.push(lay({ id: id + '_pr', kind: 'image', src: pr, h, anchor: [1, 1], x: WX(1.035), y: base, in: t0, out: t1, order: 4, keys: clone(riseK) }));
  }
  return L;
}
let E_ = null;                                       // the current expand context (set by every skill's expand)
const IMG = id => E_ && E_.img(id);
// head_on_token: a blue pawn body + a head-only face cut-out sharing ONE pivot (the pawn base), so a lean/rotation keys
// both like a rigid game piece. o: {face, pawn, u (x of the base), v (base y), face_h, pawn_h, face_dx, flip, keys}
function tokenLayers(id, t0, t1, o) {
  const pawn = o.pawn || 'pawn', face = o.face, ip = IMG(pawn), iff = IMG(face);
  const ph = fin(o.pawn_h, 0.235) * H, fh = fin(o.face_h, 0.40) * H, pw = ip ? ph * ip.aspect : ph * 0.8;
  const X = WX(fin(o.u, 0.5)), Y = WY(fin(o.v, 0.92)), keys = o.keys || {};
  const overlap = fin(o.overlap, 0.10) * ph;                                 // chin over the collar
  const L = [lay({ id: id + '_pawn', kind: 'image', src: pawn, h: ph, w: pw, anchor: [0.5, 1], x: X, y: Y, in: t0, out: t1, order: fin(o.order, 10), keys: clone(keys), tags: ['token'] })];
  if (iff) { const fw = fh * iff.aspect, ay = 1 + (ph - overlap) / fh, ax = 0.5 - fin(o.face_dx, 0) / fw;
    L.push(lay({ id: id + '_face', kind: 'image', src: face, h: fh, w: fw, anchor: [ax, ay], x: X, y: Y, in: t0, out: t1, order: fin(o.order, 10) + 1, flip: !!o.flip,
      keys: clone(keys), tags: ['token', 'subject'] })); }
  return L;
}
// the red Anton title (letter_pop_rise): cap height 0.145 H, hard shadow, letters rise 7 % H, 2 letters per pose step
function titleLayer(id, text, t, t1, o = {}) {
  const font = o.font || FONT.title, m = metrics(font, 400), capH = fin(o.cap_h, 0.145) * H;
  let size = capH / m.cap; const maxW = fin(o.max_w, 0.62) * W;
  const w0 = textW(text, font, 400, size, fin(o.tracking, 0.02) * size); if (w0 > maxW) size *= maxW / w0;
  const track = fin(o.tracking, 0.02) * size;
  const capTop = fin(o.cap_top, 0.13) * H, boxTop = capTop - (m.asc - m.cap) * size;
  const per = fin(o.per, 1 / 24);
  return lay({ id, kind: 'text', text, font, weight: 400, size, color: o.color || PAL.crimson, tracking: track,
    align: 'center', anchor: [0.5, 0], x: WX(fin(o.u, 0.5)), y: boxTop - H / 2, z: 1, in: t, out: t1, order: fin(o.order, 30), tags: ['text', 'title'],
    space: o.space, shadow: { color: o.shadow || PAL.shadow_red, alpha: 0.78, blur: 0, dx: 5, dy: 6 },
    reveal: { mode: 'letter_fade', t0: t, per, dur: fin(o.letter_dur, 0.11), rise: fin(o.rise, 0.07) * H, blur: 0 } });
}
// torn_paper_unroll: one texture per pose step (the moving right edge is re-torn every step); the last one stays
function unrollLayers(id, t0, t1, o = {}) {
  const fps = G.fps || 15, u0 = fin(o.u0, 0.055), u1 = fin(o.u1, 0.945), v0 = fin(o.v0, 0.13), v1 = fin(o.v1, 0.76), z = fin(o.z, 1);
  const w = (u1 - u0) * W, h = (v1 - v0) * H, col = o.color || PAL.klein, seed = fin(o.seed, 3), rot = fin(o.tilt, -1.5);
  const fr = [0.012, 0.035].concat([0.105, 0.43, 0.56, 0.69, 0.82, 0.91, 0.96, 1.0].map(f => f));
  const ts = stepT(t0, fps), L = [];
  const base = { kind: 'procedural', gen: 'gb_torn', w: w * z, h: h * z, anchor: [0, 0.5], x: WX(u0, z), y: WY((v0 + v1) / 2, z), z, rot, color: col,
    amp: fin(o.amp, 6), seed, order: fin(o.order, 5) };
  const nSteps = o.instant ? 0 : fr.length - 1;
  for (let i = 0; i <= nSteps; i++) {
    const a = ts + i / fps, b = i === nSteps ? t1 : ts + (i + 1) / fps, cut = (o.instant ? 1 : fr[i]) * w;
    L.push(lay(Object.assign({}, base, { id: `${id}_s${i}`, cut: cut * z, seed_r: seed * 100 + i, in: a, out: b, w: w * z, h: h * z })));
  }
  return { layers: L, end: ts + (nSteps + 1) / fps, rect: { u0, u1, v0, v1, rot } };
}
// digit_focus_in: each glyph a pre-roughened Anton texture; a grey oversized blurred ghost resolves to sharp black
function digitLayers(id, text, t0, t1, o = {}) {
  const font = o.font || FONT.title, m = metrics(font, 400), z = fin(o.z, 1), hgt = fin(o.height, 0.55) * H;
  const size = hgt / m.digit, track = fin(o.tracking, -0.01) * size, pad = Math.round(size * 0.09);
  const chars = String(text).split(''), adv = chars.map(c => textW(c, font, 400, size, 0));
  const total = adv.reduce((a, b) => a + b, 0) + track * (chars.length - 1);
  let x = WX(fin(o.cx, 0.465)) - total / 2; const yTop = WY(fin(o.cy, 0.455)) - hgt / 2;
  const stag = fin(o.stagger, 0.25), dur = fin(o.resolve, 0.25), blur0 = fin(o.blur, 14), sc0 = fin(o.scale, 1.12);
  const L = [], sfx = [];
  chars.forEach((ch, i) => {
    const ti = stepT(t0 + i * stag), w = adv[i] + 2 * pad, h = hgt + 2 * pad + size * 0.04, cx = x + adv[i] / 2;
    const common = { kind: 'procedural', gen: 'gb_numeral', text: ch, font, size: size * z, pad: pad * z, base: hgt * z, w: w * z, h: h * z,
      rough: fin(o.rough, 2.6) * z, anchor: [0.5, 0.5], x: cx * z, y: (yTop + hgt / 2) * z, z, blend: o.blend || 'multiply', seed: i + 3 };
    const sk = [[ti, sc0], [ti + dur, 1, 'outCubic']], bk = [[ti, blur0], [ti + dur, 0, 'outCubic']];
    L.push(lay(Object.assign({}, common, { id: `${id}_g${i}`, color: o.ghost || PAL.ghost, in: ti, out: Math.min(t1, ti + dur + 0.01), order: fin(o.order, 8),
      keys: { scale: clone(sk), blur: clone(bk), op: [[ti, fin(o.ghost_op, 0.5)], [ti + dur, 0, 'outCubic']] } })));
    L.push(lay(Object.assign({}, common, { id: `${id}_d${i}`, color: o.color || PAL.ink, in: ti, out: t1, order: fin(o.order, 8) + 0.5,
      keys: { scale: clone(sk), blur: clone(bk), op: [[ti, 0], [ti + dur, 1, 'outCubic']] } })));
    sfx.push({ t: +ti.toFixed(3), sound: o.sound || 'paper_slap', db: -15 });
    x += adv[i] + track;
  });
  return { layers: L, sfx, size, total, ends: stepT(t0 + (chars.length - 1) * stag) + dur };
}
// typewriter_smear_reveal: sharp glyphs appear at `cps`; the next `smear` glyphs run ahead as a horizontal smear;
// tag variant = a dark label box growing behind the typed letters, fading after the line completes
function typeLayers(id, text, t0, t1, o = {}) {
  const font = o.font || FONT.tag, weight = fin(o.weight, 700), m = metrics(font, weight), size = fin(o.cap_h, 0.033) * H / m.cap;
  const track = fin(o.tracking, 0.04) * size, cps = fin(o.cps, 30), per = 1 / cps, sm = fin(o.smear, 3), space = o.space || 'world';
  const ux = fin(o.u, 0.65), vy = fin(o.v, 0.64);                       // left edge, cap centre (screen fractions)
  const X = o.wx !== undefined ? o.wx : (space === 'screen' ? ux * W : WX(ux));
  const baseline = (o.wy !== undefined ? o.wy : (space === 'screen' ? vy * H : WY(vy))) + m.cap * size / 2;
  const top = baseline - m.asc * size, col = o.color || PAL.white, L = [];
  const sh = o.shadow === false ? undefined : { color: '#000000', alpha: fin(o.shadow_a, 0.72), blur: fin(o.shadow_blur, 0), dx: 3, dy: 3 };
  const common = { kind: 'text', text, font, weight, size, tracking: track, align: 'left', anchor: [0, 0], x: X, y: top, z: 1, space, in: t0 - sm * per - 0.001, out: t1,
    order: fin(o.order, 40), tags: ['text', 'caption'] };
  const nG = String(text).replace(/\s/g, '').length, tEnd = t0 + nG * per;
  if (o.box) {
    const pad = size * 0.28, w = textW(text, font, weight, size, track) + 2 * pad, hh = (m.cap * 1.75) * size, keys = [[t0 - 0.001, 0]];
    let gi = 0; const s = String(text);
    for (let i = 0; i < s.length; i++) { if (s[i] === ' ') continue; const tw_ = textW(s.slice(0, i + 1), font, weight, size, track);
      keys.push([t0 + gi * per, cl((tw_ + pad * 1.4) / w), 'hold']); gi++; }
    const fadeA = tEnd + fin(o.box_hold, 0.25);
    L.push(lay({ id: id + '_box', kind: 'redact', w, h: hh, fill: o.box_fill || 'rgba(0,0,0,0.5)', anchor: [0, 0.5], x: X - pad, y: baseline - m.cap * size / 2,
      z: 1, space, in: t0 - 0.001, out: t1, order: fin(o.order, 40) - 1, keys: { progress: keys, op: [[fadeA, 1], [fadeA + 0.2, o.box_keep ? 1 : 0]] } }));
  }
  L.push(lay(Object.assign({}, common, { id, color: col, shadow: sh, in: t0 - 0.001, reveal: { mode: 'typewriter', t0, per, cursor: false } })));
  if (sm > 0) [[9, 0.34], [18, 0.22], [28, 0.13]].forEach(([dx, a], k) =>
    L.push(lay(Object.assign({}, common, { id: `${id}_sm${k}`, x: X + dx * size / 60, color: col, op: a, blur: 1.6,
      reveal: { mode: 'typewriter', t0: t0 - sm * per, per, cursor: false }, exit: { mode: 'letters', t0, per, dur: 0.001 } }))));
  return { layers: L, end: tEnd, sfx: [{ t: +t0.toFixed(3), sound: 'typewriter', dur: +(tEnd - t0 + 0.12).toFixed(3), db: -19 }] };
}
// rise_in_window: a torn Klein square (fill), the subject masked to its inner rect, the torn rim drawn over the
// subject's cut edge. mode 'rise' | 'sink' | 'hold'. A camera push can be passed so the screen mask follows it.
function windowLayers(id, t0, t1, o = {}) {
  const u0 = fin(o.u0, 0.30), u1 = fin(o.u1, 0.70), v0 = fin(o.v0, 0.23), v1 = fin(o.v1, 0.85), w = (u1 - u0) * W, h = (v1 - v0) * H;
  const seed = fin(o.seed, 21), ord = fin(o.order, 20), L = [], sfx = [];
  const box = { w, h, anchor: [0.5, 0.5], x: WX((u0 + u1) / 2), y: WY((v0 + v1) / 2), z: 1, rot: fin(o.rot, 0) };
  L.push(lay(Object.assign({ id: id + '_fill', kind: 'procedural', gen: 'gb_torn', color: o.color || PAL.klein, amp: 7, seed, in: t0, out: t1, order: ord }, box)));
  const im = IMG(o.subject);
  if (im) {
    const sh = fin(o.subject_h, 0.84) * h, sw = sh * im.aspect, inset = 10;
    const pk = o.push;                                                          // {t0, t1, z0, z1, pu, pv}: keep the mask on the window
    const mrect = (zz) => { const pu = pk ? pk.pu : 0.5, pv = pk ? pk.pv : 0.5;
      return { x: pu + (u0 + inset / W - pu) * zz, y: pv + (v0 + inset / H - pv) * zz, w: (w - 2 * inset) / W * zz, h: (h - 2 * inset) / H * zz }; };
    let mask;
    if (pk) { const a = mrect(pk.z0), b = mrect(pk.z1);
      mask = { type: 'rect', x: [[pk.t0, a.x], [pk.t1, b.x, 'linear']], y: [[pk.t0, a.y], [pk.t1, b.y, 'linear']], w: [[pk.t0, a.w], [pk.t1, b.w, 'linear']], h: [[pk.t0, a.h], [pk.t1, b.h, 'linear']] }; }
    else { const a = mrect(1); mask = { type: 'rect', x: a.x, y: a.y, w: a.w, h: a.h }; }
    const keys = {}, tr = fin(o.t_move, t0), dur = fin(o.move_dur, 0.83), travel = fin(o.travel, 0.62) * H;
    if (o.mode === 'rise') { keys.dy = [[tr, travel], [tr + dur, 0, 'outCubic']]; G.blur.push({ t0: tr, t1: tr + 3 / 12, n: 6, span: 0.9 });
      sfx.push({ t: +stepT(tr).toFixed(3), sound: 'big_boom', db: -9 }); }
    if (o.mode === 'sink') { keys.dy = [[tr, 0], [tr + dur, travel * 1.05, 'inCubic']]; G.blur.push({ t0: tr + dur * 0.45, t1: tr + dur, n: 5, span: 0.85 });
      sfx.push({ t: +stepT(tr).toFixed(3), sound: 'reverse_whoosh', db: -14 }); }
    L.push(lay({ id: id + '_subject', kind: 'image', src: o.subject, h: sh, w: sw, anchor: [0.5, 1], x: WX((u0 + u1) / 2 + fin(o.subject_dx, 0)), y: WY(v1) + 6,
      z: 1, in: t0, out: t1, order: ord + 1, mask, keys, tags: ['subject'] }));
  }
  L.push(lay(Object.assign({ id: id + '_rim', kind: 'procedural', gen: 'gb_rim', color: o.color || PAL.klein, amp: 7, seed, band: 16, in: t0, out: t1, order: ord + 2 }, box)));
  return { layers: L, sfx };
}
// a mirrored prop pair (left copy flipped so both point outward), spreading apart over `dur`
function mirrorPair(id, src, t0, t1, o = {}) {
  const im = IMG(src); if (!im) return [];
  const h = o.w ? fin(o.w, 0.3) * W / im.aspect : fin(o.h, 0.2) * H, w = h * im.aspect, v = fin(o.v, 0.6), nose = fin(o.nose, 0.14);
  const cxL = nose + w / W / 2, keysL = {}, keysR = {};
  if (o.spread) { const [a, b, d] = o.spread; keysL.dx = [[a, 0], [b, -d * W, o.ease || 'outQuad']]; keysR.dx = [[a, 0], [b, d * W, o.ease || 'outQuad']]; }
  if (o.exit) { const [a, b] = o.exit; const base = o.spread ? o.spread[2] : 0;
    keysL.dx = (keysL.dx || [[a, 0]]).concat([[a, -base * W], [b, -(base + 0.75) * W, 'inCubic']]); keysR.dx = (keysR.dx || [[a, 0]]).concat([[a, base * W], [b, (base + 0.75) * W, 'inCubic']]); }
  const flipSrc = !!o.points_left;                   // true when the image itself points left
  return [lay({ id: id + '_L', kind: 'image', src, h, w, anchor: [0.5, 0.5], x: WX(cxL), y: WY(v), rot: fin(o.rot, 0), flip: !flipSrc, in: t0, out: t1, order: fin(o.order, 12), keys: keysL }),
    lay({ id: id + '_R', kind: 'image', src, h, w, anchor: [0.5, 0.5], x: WX(1 - cxL), y: WY(v), rot: -fin(o.rot, 0), flip: flipSrc, in: t0, out: t1, order: fin(o.order, 12), keys: keysR })];
}

// ════ skills ════════════════════════════════════════════════════════════════════════════════════════════════════
// ── global look ─────────────────────────────────────────────────────────────────────────────────────────────────
SK.on_twos_stepping = {
  family: 'grade', dur: 0, inputs: ['composition'],
  doc: 'The whole edit updates only `fps` times per second (camera, grain, typewriters too): a hand-made stop-motion paper collage. Fast moves get a step motion blur.',
  params: { fps: 15 },
  example: { skill: 'on_twos_stepping', t: 0 },
  expand(n, E) { E_ = E; G.on = true; G.fps = cl(fin(n.fps, 15), 4, 30); return {}; },
};
SK.crt_grille_texture = {
  family: 'atmosphere', dur: 0, inputs: ['composition'],
  doc: 'GAMBIT finishing stack on top of everything, screen-fixed: vertical CRT/aperture grille every 6 px (±12 levels), mono grain held per pose step, white hairline scratches (+ blueprint rules on the blue stage), corner vignette, light bloom.',
  params: { period: 6, grille: 12, grain: 0.10, scratches: 4, scratch_alpha: 1, vignette: 0.40, bloom: 0.25, span: 0 },
  example: { skill: 'crt_grille_texture', t: 0 },
  expand(n, E) { E_ = E; G.look = { period: n.period, grille: fin(n.grille, 12), grain: fin(n.grain, 0.1), scratches: fin(n.scratches, 4), scratch_alpha: fin(n.scratch_alpha, 1),
    vignette: fin(n.vignette, 0.4), bloom: fin(n.bloom, 0.25), t0: n.t, t1: n.span > 0 ? n.t + n.span : 1e9 }; return {}; },
};
SK.grey_cutout_offset_print = {
  family: 'photo', dur: 3, inputs: ['cutout_person'],
  doc: 'A photo cut-out as a screen print: grayscale, contrast 1.25, dark ink outline and a blue mis-registration offset at the lower right. (Assets baked by the GAMBIT asset step already carry it; this skill applies it at build time to an unbaked cut-out.)',
  params: { src: '', u: 0.5, v: 0.6, h: 0.6, contrast: 1.25, outline: 3, offset: 3, flip: false, order: 15 },
  example: { skill: 'grey_cutout_offset_print', t: 0, dur: 3, src: 'person_cut', u: 0.5, v: 0.6, h: 0.6 },
  expand(n, E) {
    E_ = E; const im = E.img(n.src); if (!im) return {};
    const h = n.h * H, w = h * im.aspect, base = { kind: 'image', src: n.src, h, w, anchor: [0.5, 0.5], x: WX(n.u), y: WY(n.v), in: n.t, out: n.t + n.dur, flip: !!n.flip };
    return { layers: [
      lay(Object.assign({}, base, { id: n.id + '_off', x: WX(n.u) + n.offset, y: WY(n.v) + n.offset, order: n.order - 0.2,
        filter: { bright: 0, gray: 0 }, glow: { color: PAL.print_blue, px: 2, spread: n.outline, alpha: 1, mode: 'source-over' } })),
      lay(Object.assign({}, base, { id: n.id, order: n.order, filter: { gray: 1, contrast: n.contrast, bright: 1.02 },
        glow: { color: PAL.ink0, px: 1.5, spread: n.outline, alpha: 1, mode: 'source-over' } })) ] };
  },
};

// ── P1 BOARD ────────────────────────────────────────────────────────────────────────────────────────────────────
SK.stage_rise_set_build = {
  family: 'intro', dur: 3.75, inputs: ['backplate:stage_blue', 'plate:checkerboard_floor', 'props:chess_piece_clusters'],
  doc: 'An empty blue cyclorama; a perspective red checkerboard floor and two clusters of dark-red chess pieces rise from the bottom edge in stepped jumps, then the camera pulls back to reveal the board. Opens a rivalry.',
  params: { horizon: 0.65, rise: [0.12, 0.45], pull: [0.55, 1.30], zoom0: 1.25, pivot: [0.5, 0.35], left: 'pieces_left', right: 'pieces_right' },
  example: { skill: 'stage_rise_set_build', t: 0, dur: 3.75 },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur; registerCut(t0);
    const L = [bgLayer(n.id + '_stage', 'gb_stage', t0, t1)].concat(boardLayers(n.id, t0, t1, { horizon: n.horizon, rise: [t0 + n.rise[0], t0 + n.rise[1]], left: n.left, right: n.right }));
    const cam = [camCut(t0, n.zoom0, n.pivot[0], n.pivot[1]), camMove(t0 + n.pull[0], n.pull[1] - n.pull[0], { zoom: 1.0, ease: 'outCubic' })];
    return { layers: L, camera: cam, sfx: [{ t: t0, sound: 'hiss_swell', db: -20 }] };
  },
};
SK.head_on_token = {
  family: 'person', dur: 3.4, inputs: ['cutout_face', 'prop:pawn_body'],
  doc: 'A grayscale head-only cut-out sits on a saturated blue chess pawn like a bobble-head game piece; face and pawn share one pivot (the pawn base).',
  params: { face: '', pawn: 'pawn', u: 0.5, v: 0.92, face_h: 0.40, pawn_h: 0.235, face_dx: 0, order: 10 },
  example: { skill: 'head_on_token', t: 0, dur: 3, face: 'leader_head', u: 0.29 },
  expand(n, E) { E_ = E; return { layers: tokenLayers(n.id, n.t, n.t + n.dur, n) }; },
};
SK.versus_slide_settle = {
  family: 'action', dur: 3.4, inputs: ['token_A', 'token_B'],
  doc: 'Two head-tokens slide in from opposite frame edges leaning outward and straighten as they stop, facing each other; a wooden clack on the landing.',
  params: { a: { face: '', u: 0.29, from: -0.15, tilt: -12, face_dx: 0 }, b: { face: '', u: 0.72, from: 1.15, tilt: 12, face_dx: 0 }, slide: 0.67, delay_b: 0.067, v: 0.92, face_h: 0.40 },
  example: { skill: 'versus_slide_settle', t: 0.5, dur: 3.2, a: { face: 'rival_a' }, b: { face: 'rival_b' } },
  expand(n, E) {
    E_ = E; const t1 = n.t + n.dur, L = [];
    [[n.a, 0, 'A'], [n.b, n.delay_b, 'B']].forEach(([s, d, k]) => {
      const ta = n.t + d, keys = { dx: [[ta, (fin(s.from, k === 'A' ? -0.15 : 1.15) - fin(s.u, 0.5)) * W], [ta + n.slide, 0, 'outCubic']],
        rot: [[ta, fin(s.tilt, k === 'A' ? -12 : 12)], [ta + 0.2, fin(s.tilt, k === 'A' ? -12 : 12)], [ta + n.slide, 0, 'outQuad']] };
      L.push(...tokenLayers(`${n.id}_${k}`, n.t, t1, Object.assign({ v: n.v, face_h: n.face_h, keys }, s)));
      G.blur.push({ t0: ta, t1: ta + 2 / G.fps, n: 6, span: 0.6 });
    });
    return { layers: L, sfx: [{ t: +(n.t + n.slide * 0.75).toFixed(3), sound: 'clack', db: -11 }] };
  },
};
SK.letter_pop_rise = {
  family: 'text', dur: 1.3, inputs: ['text:title'],
  doc: 'A heavy crimson condensed title appears letter by letter, two letters per pose step, each rising a short distance and snapping in with a hard dark-red shadow.',
  params: { text: 'THE RIVALRY', cap_h: 0.145, cap_top: 0.13, u: 0.5, per: 0.0417, color: '#B00020', max_w: 0.62, space: 'world', order: 30 },
  example: { skill: 'letter_pop_rise', t: 2.4, dur: 1.3, text: 'THE STANDOFF' },
  expand(n, E) {
    E_ = E; const t0 = stepT(n.t), L = titleLayer(n.id, n.text, t0, n.t + n.dur, n), letters = String(n.text).replace(/\s/g, '').length, sfx = [];
    for (let i = 0; i < letters; i += 2) sfx.push({ t: +(t0 + i * n.per + 1 / 30).toFixed(3), sound: 'pop', db: -21 });
    return { layers: [L], sfx };
  },
};
SK.slow_push_hold = {
  family: 'camera', dur: 2.4, inputs: ['composition'],
  doc: 'While a poster holds, the camera keeps pushing in (or pulls back) by a few percent, stepped on twos; keeps a static collage alive.',
  params: { rate: 0.02, mode: 'push', from: 1.25, to: 1.0, pivot: null },
  example: { skill: 'slow_push_hold', t: 1.3, dur: 2.4, rate: 0.02 },
  expand(n, E) {
    E_ = E;
    if (n.mode === 'pull') return { camera: [camMove(n.t, n.dur, { zoom: n.to, ease: 'outCubic' })] };
    const c = { zmul: 1 + n.rate * n.dur, ease: 'linear' };
    if (n.pivot) { c.x = WX(n.pivot[0]); c.y = WY(n.pivot[1]); }
    return { camera: [camMove(n.t, n.dur, c)] };
  },
};

// ── P2 SANDWICH ─────────────────────────────────────────────────────────────────────────────────────────────────
SK.torn_paper_unroll = {
  family: 'frame', dur: 2, inputs: ['colour:#0A14B8'],
  doc: 'A torn-edged Klein-blue paper strip appears at the left and unrolls into a wide, slightly tilted banner, a new tear on the moving edge every pose step. Lays the colour field for a year, a number or a title.',
  params: { u0: 0.055, u1: 0.945, v0: 0.13, v1: 0.76, tilt: -1.5, color: '#0A14B8', seed: 3, order: 5 },
  example: { skill: 'torn_paper_unroll', t: 0.1, dur: 2 },
  expand(n, E) { E_ = E; const r = unrollLayers(n.id, n.t, n.t + n.dur, n);
    return { layers: r.layers, sfx: [{ t: +stepT(n.t).toFixed(3), sound: 'paper_slap', db: -13 }, { t: +(stepT(n.t) + 3 / 12).toFixed(3), sound: 'paper_tear', db: -15 }] }; },
};
SK.digit_focus_in = {
  family: 'number', dur: 2, inputs: ['text:year'],
  doc: 'A year or big number in huge black Anton numerals arrives digit by digit, each pulling focus from a blurred oversized grey ghost into a sharp inky print (multiplied over the paper).',
  params: { text: '1962', cx: 0.465, cy: 0.455, height: 0.55, stagger: 0.25, resolve: 0.25, color: '#131216', blend: 'multiply', order: 8 },
  example: { skill: 'digit_focus_in', t: 0.2, dur: 2, text: '1962' },
  expand(n, E) { E_ = E; const r = digitLayers(n.id, n.text, n.t, n.t + n.dur, n); return { layers: r.layers, sfx: r.sfx }; },
};
SK.typewriter_smear_reveal = {
  family: 'text', dur: 2, inputs: ['text:caption'],
  doc: 'Typewriter text appears left to right while the next three letters run ahead as horizontal smears. Tag variant: Courier Prime Bold CAPS on a growing dark label box; caption variant: 1-2 Title Case lines in the left third.',
  params: { text: 'WASHINGTON D.C.', lines: null, u: 0.65, v: 0.64, cap_h: 0.033, cps: 30, box: true, line_gap: 0.13, weight: 700, font: 'Courier Prime', space: 'world', shadow_blur: 0, order: 40 },
  example: { skill: 'typewriter_smear_reveal', t: 0.5, dur: 2, text: 'WASHINGTON D.C.' },
  expand(n, E) {
    E_ = E; const lines = n.lines || [n.text], L = [], sfx = []; let t = n.t;
    lines.forEach((s, i) => { const r = typeLayers(`${n.id}_l${i}`, s, t, n.t + n.dur, Object.assign({}, n, { v: n.v + i * n.line_gap }));
      L.push(...r.layers); sfx.push(...r.sfx); t = t + (r.end - t) * 0.7; });
    return { layers: L, sfx };
  },
};
SK.year_landmark_card = {
  family: 'collage', dur: 4.4, inputs: ['text:year', 'text:location', 'cutout_landmark_base', 'cutout_landmark_top'],
  doc: 'The when-and-where card: grey paper, a torn Klein banner unrolls, a giant black year focuses in digit by digit BEHIND a grayscale landmark cut-out whose top part rises into place, then a typewriter location tag; slow push.',
  params: { year: '1962', location: 'WASHINGTON D.C.', base: '', top: '', top_off: [0.3743, -0.3469], base_w: 0.86, base_top: 0.565, base_u: 0.5, z_landmark: 0.91,
    banner: { u0: 0.055, u1: 0.945, v0: 0.13, v1: 0.76, tilt: -1.5 }, digits: { cx: 0.465, cy: 0.455, height: 0.55, stagger: 0.25, resolve: 0.25 },
    tag: { u: 0.655, v: 0.555, cps: 30 }, tag_until: 0, t_banner: 0.10, t_digits: 0.20, t_tag: 0.60, push: 0.04, push_at: 1.1, push_until: 2.2, top_rise: 0.10 },
  example: { skill: 'year_landmark_card', t: 3.75, dur: 4.4, year: '1962', location: 'WASHINGTON D.C.', base: 'landmark_base', top: 'landmark_top' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = [], z = n.z_landmark; registerCut(t0);
    L.push(bgLayer(n.id + '_paper', 'gb_paper', t0, t1));
    const ur = unrollLayers(n.id + '_banner', t0 + n.t_banner, t1, n.banner); L.push(...ur.layers);
    sfx.push({ t: +stepT(t0 + n.t_banner).toFixed(3), sound: 'paper_slap', db: -12 }, { t: +(stepT(t0 + n.t_banner) + 3 / 12).toFixed(3), sound: 'paper_tear', db: -15 });
    const dg = digitLayers(n.id + '_year', n.year, t0 + n.t_digits, t1, n.digits); L.push(...dg.layers); sfx.push(...dg.sfx);
    const ib = IMG(n.base);
    if (ib) {
      const bw = n.base_w * W, bh = bw / ib.aspect, left = n.base_u - n.base_w / 2;
      L.push(lay({ id: n.id + '_base', kind: 'image', src: n.base, w: bw * z, h: bh * z, anchor: [0, 0], x: WX(left, z), y: WY(n.base_top, z), z, in: t0, out: t1, order: 12, tags: ['landmark'] }));
      const it = IMG(n.top);
      if (it) { const tw_ = bw * (it.w / ib.w), th = tw_ / it.aspect, tt = stepT(t0 + n.t_digits + fin(n.digits.stagger, 0.25));
        L.push(lay({ id: n.id + '_top', kind: 'image', src: n.top, w: tw_ * z, h: th * z, anchor: [0, 0], x: WX(left + n.top_off[0] * n.base_w, z), y: WY(n.base_top + n.top_off[1] * bh / H, z), z,
          in: tt, out: t1, order: 11, keys: { dy: [[tt, n.top_rise * H * z], [tt + 0.4, 0, 'outCubic']], op: [[tt, 0.3], [tt + 0.4, 1, 'outCubic']] } })); }
    }
    const tg = typeLayers(n.id + '_tag', n.location, stepT(t0 + n.t_tag), n.tag_until > 0 ? t0 + n.tag_until : t1, Object.assign({ box: true }, n.tag)); L.push(...tg.layers); sfx.push(...tg.sfx);
    const cam = [camCut(t0, 1.0, 0.5, 0.5)];
    if (n.push > 0) cam.push(camMove(t0 + n.push_at, n.push_until - n.push_at, { zmul: 1 + n.push * (n.push_until - n.push_at) / 1.0, ease: 'linear' }));
    return { layers: L, camera: cam, sfx };
  },
};
SK.punch_in_tilt_up = {
  family: 'camera', dur: 2.2, inputs: ['composition'],
  doc: 'A jump cut to the same poster at ~1.8x, immediately a fast tilt up the landmark that smears and decelerates (expo), then a slow drift; layers at different depths give a slight parallax.',
  params: { zoom: 1.8, zoom_end: 1.9, u: 0.5, from_v: 0.86, to_v: 0.56, tilt_dur: 0.93, drift: [-0.006, -0.008] },
  example: { skill: 'punch_in_tilt_up', t: 5.95, dur: 2.2 },
  expand(n, E) {
    E_ = E; const t0 = stepT(n.t); registerCut(t0);
    const cam = [{ t: t0, x: WX(n.u), y: WY(n.from_v), sx: 0, sy: 0, zoom: n.zoom, d: 0, rot: 0, ease: 'hold' },
      camMove(t0, n.tilt_dur, { y: WY(n.to_v), zoom: n.zoom_end, ease: n.ease || 'outCubic' })];
    const rest = n.t + n.dur - (t0 + n.tilt_dur);
    if (rest > 0.05) cam.push(camMove(t0 + n.tilt_dur, rest, { x: WX(n.u + n.drift[0] * rest), y: WY(n.to_v + n.drift[1] * rest), ease: 'linear' }));
    G.blur.push({ t0, t1: t0 + 0.42, n: 7, span: 0.7 });
    return { camera: cam, sfx: [{ t: t0, sound: 'whoosh_up', db: -14 }] };
  },
};

// ── P3 SHRINE ───────────────────────────────────────────────────────────────────────────────────────────────────
SK.rise_in_window = {
  family: 'person', dur: 2.3, inputs: ['cutout_person'],
  doc: 'A waist-up grayscale cut-out rises out of the bottom edge of a torn blue square (masked by it, the torn rim over its cut) and settles inside — the decision-maker appears. mode sink = he goes down out of it.',
  params: { subject: '', u0: 0.30, u1: 0.70, v0: 0.23, v1: 0.85, subject_h: 0.84, mode: 'rise', at: 0.0, move_dur: 0.83, travel: 0.62, color: '#0A14B8', order: 20 },
  example: { skill: 'rise_in_window', t: 8.2, dur: 2.3, subject: 'leader_waist' },
  expand(n, E) { E_ = E; const r = windowLayers(n.id, n.t, n.t + n.dur, Object.assign({}, n, { t_move: n.t + n.at })); return { layers: r.layers, sfx: r.sfx }; },
};
SK.mirror_arsenal_spread = {
  family: 'collage', dur: 2.35, inputs: ['cutout_prop_A', 'cutout_prop_B', 'cutout_person'],
  doc: 'Symmetric war-machine shrine on grey paper: mirrored props at the sides (pointing outward) and mirrored aircraft on top flank a central torn Klein window and slowly spread apart; the person rises in the window. exit_at slides the props out of frame, sink_at lowers the person.',
  params: { props: [{ src: 'r12', h: 0.19, v: 0.63, nose: 0.12 }, { src: 'u2', w: 0.21, v: 0.15, nose: 0.16 }], spread: 0.12, spread_dur: 2.0, spread_at: 0.03,
    window: { u0: 0.30, u1: 0.70, v0: 0.23, v1: 0.85 }, subject: '', subject_h: 0.86, rise_at: 0.30, mode: 'rise', exit_at: -1, exit_dur: 0.7, sink_at: -1,
    push: 0.0, hold_drift: 0.035, tag: null, tag_at: 0.2, tag_pos: [0.055, 0.93] },
  example: { skill: 'mirror_arsenal_spread', t: 8.15, dur: 2.35, subject: 'leader_waist' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = []; registerCut(t0);
    L.push(bgLayer(n.id + '_paper', 'gb_paper', t0, t1));
    const spread = n.spread > 0 ? [t0 + n.spread_at, t0 + n.spread_at + n.spread_dur, n.spread] : null;
    const pre = n.mode === 'hold' || n.mode === 'sink';            // a revisit: everything already in place
    (n.props || []).forEach((p, i) => {
      const o = Object.assign({ order: 12 + i }, p);
      if (pre && n.spread > 0) { o.nose = fin(p.nose, 0.14) - n.spread;            // already spread: keep drifting slowly
        if (n.hold_drift > 0) { o.spread = [t0, n.exit_at >= 0 ? t0 + n.exit_at : t1, n.hold_drift]; o.ease = 'linear'; } }
      else if (spread) o.spread = spread;
      if (n.exit_at >= 0) o.exit = [t0 + n.exit_at, t0 + n.exit_at + n.exit_dur];
      L.push(...mirrorPair(`${n.id}_p${i}`, p.src, t0, t1, o));
    });
    let push = null;
    const cam = [camCut(t0, 1.0, 0.5, 0.5)];
    if (n.push > 0) { push = { t0, t1, z0: 1, z1: 1 + n.push * n.dur, pu: 0.5, pv: 0.5 }; cam.push(camMove(t0, n.dur, { zmul: push.z1, ease: 'linear' })); }
    const mode = n.sink_at >= 0 ? 'sink' : n.mode, tm = mode === 'sink' ? t0 + n.sink_at : t0 + n.rise_at;
    const wr = windowLayers(n.id + '_win', t0, t1, Object.assign({}, n.window, { subject: n.subject, subject_h: n.subject_h, mode, t_move: tm, push }));
    L.push(...wr.layers); sfx.push(...wr.sfx);
    if (!pre) sfx.push({ t: t0 + 0.02, sound: 'impact', db: -15 });
    sfx.push({ t: t0 + 0.4, sound: 'rumble', dur: Math.max(0.5, n.dur - 0.4), db: -21 });
    if (n.exit_at >= 0) sfx.push({ t: t0 + n.exit_at, sound: 'whoosh', db: -15 });
    if (n.tag) { const tg = typeLayers(n.id + '_tag', n.tag, stepT(t0 + n.tag_at), t1, { u: n.tag_pos[0], v: n.tag_pos[1], box: true, box_keep: true, cap_h: 0.036, order: 45 });
      L.push(...tg.layers); sfx.push(...tg.sfx); }
    return { layers: L, camera: cam, sfx };
  },
};

// ── transitions ─────────────────────────────────────────────────────────────────────────────────────────────────
SK.blur_out_cut = {
  family: 'transition', dur: 0.13, inputs: ['shot_out', 'shot_in'],
  doc: 'The finished poster defocuses and grows ~3 % over 2-3 pose steps, then hard-cuts to the next poster under a sub boom.',
  params: { px: 12, zoom: 0.03 },
  example: { skill: 'blur_out_cut', t: 3.62, dur: 0.13 },
  expand(n, E) { E_ = E; const a = n.t, b = n.t + n.dur; G.fx.push({ type: 'defocus', t0: a, t1: b, pend: b - 1 / G.fps, px0: 0, px1: n.px, ease: 'inQuad' }); registerCut(b);
    return { camera: [camMove(a, n.dur, { zmul: 1 + n.zoom, ease: 'inQuad' })],
      sfx: [{ t: +(b - 0.5).toFixed(3), sound: 'riser', db: -20 }, { t: +(b + 0.1).toFixed(3), sound: 'sub_boom', db: -12 }] }; },
};
SK.smear_exit_cut = {
  family: 'transition', dur: 0.2, inputs: ['shot_out', 'shot_in'],
  doc: 'The poster streaks sideways (directional smear, slight shift and zoom) for 2-3 pose steps, then hard-cuts to a static new poster on a rising whoosh.',
  params: { px: 40, shift: 0.04, zoom: 0.03, dir: [1, 0] },
  example: { skill: 'smear_exit_cut', t: 7.95, dur: 0.2 },
  expand(n, E) { E_ = E; const a = n.t, b = n.t + n.dur; G.fx.push({ type: 'smear', t0: a, t1: b, pend: b - 1 / G.fps, px1: n.px, dir: n.dir, ease: 'inCubic' }); registerCut(b);
    return { camera: [camMove(a, n.dur, { dx: n.shift * W, zmul: 1 + n.zoom, ease: 'inCubic' })], sfx: [{ t: +(b - 0.25).toFixed(3), sound: 'whoosh', db: -14 }] }; },
};
SK.paper_slam = {
  family: 'transition', dur: 2.4, inputs: ['colour:#0A14B8'],
  doc: 'A full-frame torn Klein-blue sheet slams in over two pose steps (big, tilted → flat), shakes the frame on impact and becomes the next background.',
  params: { color: '#0A14B8', seed: 41, order: 50 },
  example: { skill: 'paper_slam', t: 16.8, dur: 2.4 },
  expand(n, E) { E_ = E; const r = slamLayers(n.id, n.t, n.t + n.dur, n); return { layers: r.layers, sfx: r.sfx }; },
};
// the slam's two flying poses + the landed pose: {scale, rot (deg), dx, dy} about the sheet centre (world 0, 0)
const SLAM_POSE = [{ scale: 1.22, rot: -11, dx: -0.62, dy: 0.10 }, { scale: 1.08, rot: -4, dx: -0.16, dy: 0.03 }, { scale: 1, rot: 0, dx: 0, dy: 0 }];
function slamLayers(id, t0, t1, o = {}) {
  const fps = G.fps || 15, a = stepT(t0), b = a + 2 / fps, P = SLAM_POSE, tk = k => a + k / fps;
  const L = [lay({ id, kind: 'procedural', gen: 'gb_torn', w: W * 1.16, h: H * 1.22, amp: 12, seed: fin(o.seed, 41), color: o.color || PAL.klein, anchor: [0.5, 0.5],
    x: 0, y: 0, z: 1, rot: -1.2, in: a, out: t1, order: fin(o.order, 50), tags: ['plate'],
    keys: { scale: P.map((q, k) => [tk(k), q.scale]), rot: P.map((q, k) => [tk(k), q.rot]), dx: P.map((q, k) => [tk(k), q.dx * W]), dy: P.map((q, k) => [tk(k), q.dy * H]) } })];
  G.fx.push({ type: 'shake', t0: b, t1: b + 2 / fps, amp: 9 });
  registerCut(a);
  return { layers: L, end: b, sfx: [{ t: +b.toFixed(3), sound: 'slam', db: -11 }, { t: +(b + 0.03).toFixed(3), sound: 'sub_boom', db: -15 }] };
}
SK.tear_away = {
  family: 'transition', dur: 0.25, inputs: ['shot_out', 'shot_in'],
  doc: 'The finished poster rips along a jagged near-vertical tear; the halves slide off left and right revealing the next poster underneath.',
  params: { seed: 7 },
  example: { skill: 'tear_away', t: 27.4, dur: 0.25 },
  expand(n, E) { E_ = E; const a = stepT(n.t); G.tears.push({ t0: a, t1: a + n.dur, t_out: a - 0.005, seed: n.seed }); registerCut(a);
    return { sfx: [{ t: +a.toFixed(3), sound: 'paper_tear', db: -10 }] }; },
};
// rotate a set of world layers rigidly about a point (each layer: anchor position rotated, own rotation added)
function rigid(layers, cx, cy, deg) {
  const r = deg * DEG, c = Math.cos(r), s = Math.sin(r);
  for (const L of layers) { const dx = L.x - cx, dy = L.y - cy; L.x = cx + dx * c - dy * s; L.y = cy + dx * s + dy * c; L.rot = fin(L.rot, 0) + deg; }
  return layers;
}
function centredU(text, font, weight, capH, track, cu) { const m = metrics(font, weight), size = capH * H / m.cap; return cu - textW(text, font, weight, size, track * size) / 2 / W; }

// ── new compositions (study §9.9) used by the GAMBIT sample ──────────────────────────────────────────────────────
SK.surveillance_crosshairs = {
  family: 'collage', dur: 2.5, inputs: ['photo:recon', 'cutout_prop:aircraft'],
  doc: 'Surveillance: a grayscale aerial/recon photo in a torn Klein-rimmed window on grey paper; red crosshair circles pop on the targets on twos, Courier tags type the place and date; a spy plane cut-out crosses the top edge.',
  params: { photo: '', u: 0.5, v: 0.565, w: 0.80, rot: -2, targets: [[0.25, 0.75], [0.12, 0.72], [0.82, 0.58]], target_at: [1.5, 1.68, 1.84],
    tags: ['SAN CRISTÓBAL', '14 OCT 1962'], tag_at: 1.75, tag_pos: [0.125, 0.255], plane: 'u2', plane_at: [0.05, 1.45], plane_v: 0.105, plane_w: 0.19, push: 0.025 },
  example: { skill: 'surveillance_crosshairs', t: 10.5, dur: 2.5, photo: 'recon_window' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = []; registerCut(t0);
    L.push(bgLayer(n.id + '_paper', 'gb_paper', t0, t1));
    const im = IMG(n.photo), w = n.w * W, h = im ? w / im.aspect : w * 0.52, cx = WX(n.u), cy = WY(n.v), r = n.rot * DEG;
    if (im) L.push(lay({ id: n.id + '_photo', kind: 'image', src: n.photo, w, h, anchor: [0.5, 0.5], x: cx, y: cy, rot: n.rot, in: t0, out: t1, order: 10 }));
    (n.targets || []).forEach((p, i) => {
      const lx = (p[0] - 0.5) * w, ly = (p[1] - 0.5) * h, X = cx + lx * Math.cos(r) - ly * Math.sin(r), Y = cy + lx * Math.sin(r) + ly * Math.cos(r);
      const ti = stepT(t0 + fin(n.target_at[i], 1.5 + i * 0.17)), s0 = 0.115 * H;
      L.push(lay({ id: `${n.id}_x${i}`, kind: 'procedural', gen: 'gb_cross', w: s0, h: s0, lw: 6, anchor: [0.5, 0.5], x: X, y: Y, in: ti, out: t1, order: 20,
        keys: { scale: [[ti, 1.8], [ti + 2 / 12, 1, 'outCubic']], op: [[ti, 0.2], [ti + 1 / 12, 1]] } }));
      sfx.push({ t: +ti.toFixed(3), sound: 'shutter', db: -15 });
    });
    const ip = IMG(n.plane);
    if (ip) { const pw = n.plane_w * W, ph = pw / ip.aspect, a = t0 + n.plane_at[0], b = t0 + n.plane_at[1];
      L.push(lay({ id: n.id + '_plane', kind: 'image', src: n.plane, w: pw, h: ph, anchor: [0.5, 0.5], x: WX(-0.14), y: WY(n.plane_v), rot: -4, in: t0, out: t1, order: 30,
        keys: { dx: [[a, 0], [b, 1.28 * W, 'linear']] } }));
      sfx.push({ t: +(a + 0.25).toFixed(3), sound: 'whoosh', db: -17 }); }
    let tt = stepT(t0 + n.tag_at);
    // 10-22: the tag lines (box ±0.0315, 0.062 apart) stay inside the 90 % title-safe area under the push — a library
    // example at v 0.88 had '14 OCT 1962' cut by the bottom edge once the camera grew it ×1.09
    const zp = 1 + Math.max(0, fin(n.push, 0)) * n.dur, nT = (n.tags || []).length, hb = 0.0315;
    const vLo = 0.5 - 0.45 / zp + hb, tv = cl(n.tag_pos[1], vLo, Math.max(vLo, 0.5 + 0.45 / zp - hb - Math.max(0, nT - 1) * 0.062));
    (n.tags || []).forEach((s, i) => { const tg = typeLayers(`${n.id}_tag${i}`, s, tt, t1, { u: n.tag_pos[0], v: tv + i * 0.062, box: true, box_keep: true, cap_h: 0.036, cps: 32, order: 45 });
      L.push(...tg.layers); sfx.push(...tg.sfx); tt = stepT(tg.end + 0.04); });
    const cam = [camCut(t0, 1.0, 0.5, 0.5)]; if (n.push > 0) cam.push(camMove(t0, n.dur, { zmul: 1 + n.push * n.dur, ease: 'linear' }));
    return { layers: L, camera: cam, sfx };
  },
};
SK.map_torn_shapes = {
  family: 'map', dur: 1.8, inputs: ['map:polygons'],
  doc: 'Map in the paper world: countries/states as flat torn Klein-blue paper shapes (neighbours in dark grey) with a blue offset print; red pins pop, a red route draws on twos, a typewriter place tag.',
  params: { shapes: [], box: [60, 40, 1180, 1050], roles: { neighbour: '#696969', a: '#0A14B8', b: '#0A14B8' }, slap_b_at: 0.17,
    route: null, route_at: 0.25, route_dur: 0.42, label: null, label_at: 0.2, push: 0.03, pivot: [0.3, 0.62] },
  example: { skill: 'map_torn_shapes', t: 13.0, dur: 1.8, shapes: [{ role: 'a', pts: [[100, 100], [400, 120], [380, 500], [120, 460]] }] },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = []; registerCut(t0);
    L.push(bgLayer(n.id + '_paper', 'gb_paper', t0, t1));
    const [x0, y0, x1, y1] = n.box, w = x1 - x0, h = y1 - y0;
    const groups = {}; for (const s of n.shapes || []) (groups[s.role] = groups[s.role] || []).push(s);
    Object.keys(groups).forEach((role, gi) => {
      const ord = role === 'neighbour' ? 4 : 6 + gi, col = (n.roles || {})[role] || (role === 'neighbour' ? PAL.paper_dk : PAL.klein);
      const slap = role === 'b' ? stepT(t0 + n.slap_b_at) : null;
      const keys = slap !== null ? { scale: [[slap, 1.09], [slap + 2 / 12, 1, 'outCubic']], op: [[slap, 0], [slap + 1 / 12, 1]] } : {};
      L.push(lay({ id: `${n.id}_${role}`, kind: 'procedural', gen: 'gb_map', shapes: groups[role], ox: x0, oy: y0, w, h, color: col, offset: role !== 'neighbour', ink: role !== 'neighbour',
        anchor: [0, 0], x: x0 - W / 2, y: y0 - H / 2, in: slap !== null ? slap : t0, out: t1, order: ord, keys, seed: 5 + gi }));
      if (slap !== null) sfx.push({ t: +slap.toFixed(3), sound: 'paper_slap', db: -14 });
    });
    if (n.route) {
      const [a, b] = n.route, ta = stepT(t0 + n.route_at);
      for (const [p, k] of [[a, 0], [b, 1]]) L.push(lay({ id: `${n.id}_pin${k}`, kind: 'circle', w: 26, h: 26, fill: PAL.crimson, stroke: PAL.ink0, lw: 3, anchor: [0.5, 0.5],
        x: p[0] - W / 2, y: p[1] - H / 2, in: k ? ta + n.route_dur : ta, out: t1, order: 21, keys: { scale: [[k ? ta + n.route_dur : ta, 1.9], [(k ? ta + n.route_dur : ta) + 2 / 12, 1, 'outCubic']] } }));
      L.push(lay({ id: n.id + '_route', kind: 'arrow', w: 1, h: 1, pts: [[0, 0], [b[0] - a[0], b[1] - a[1]]], stroke: PAL.crimson, lw: 7, head: 26, anchor: [0, 0],
        x: a[0] - W / 2, y: a[1] - H / 2, in: ta, out: t1, order: 20, draw: { t0: ta, dur: n.route_dur, ease: 'linear' } }));
      sfx.push({ t: +ta.toFixed(3), sound: 'marker', db: -16 });
    }
    if (n.label) { const lb = n.label, tg = typeLayers(n.id + '_lbl', lb.text, stepT(t0 + n.label_at), t1, { u: lb.u, v: lb.v, box: true, box_keep: true, cap_h: lb.cap_h || 0.028, cps: 34, order: 45 });
      L.push(...tg.layers); sfx.push(...tg.sfx); }
    const cam = [camCut(t0, 1.0, n.pivot[0], n.pivot[1])]; if (n.push > 0) cam.push(camMove(t0, n.dur, { zmul: 1 + n.push * n.dur, ease: 'linear' }));
    return { layers: L, camera: cam, sfx };
  },
};
SK.number_sandwich = {
  family: 'number', dur: 1.8, inputs: ['text:number', 'text:unit', 'cutout_prop'],
  doc: 'A big stat: a torn red banner unrolls, giant black numerals focus in on it, a grayscale cut-out object slides in front of the digits (sandwich) and the unit types in Courier Prime.',
  params: { text: '90', unit: 'MILES', banner: { u0: 0.62, u1: 0.95, v0: 0.17, v1: 0.71, tilt: 1.5, color: '#B00020', seed: 7, order: 14 },
    digits: { cx: 0.785, cy: 0.425, height: 0.40, stagger: 0.17, resolve: 0.25, order: 16 }, banner_at: 0.0, digits_at: 0.12, unit_at: 0.45, unit_pos: [0.69, 0.635],
    object: '', object_w: 0.24, object_pos: [0.79, 0.575], object_at: 0.55 },
  example: { skill: 'number_sandwich', t: 13.0, dur: 1.8, text: '90', unit: 'MILES' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = [];
    const ur = unrollLayers(n.id + '_banner', t0 + n.banner_at, t1, Object.assign({}, n.banner)); L.push(...ur.layers);
    sfx.push({ t: +stepT(t0 + n.banner_at).toFixed(3), sound: 'paper_slap', db: -13 });
    const dg = digitLayers(n.id + '_num', n.text, t0 + n.digits_at, t1, Object.assign({}, n.digits)); L.push(...dg.layers); sfx.push(...dg.sfx);
    const io = IMG(n.object);
    if (io) { const ow = n.object_w * W, oh = ow / io.aspect, ta = stepT(t0 + n.object_at);
      L.push(lay({ id: n.id + '_obj', kind: 'image', src: n.object, w: ow, h: oh, anchor: [0.5, 0.5], x: WX(n.object_pos[0]), y: WY(n.object_pos[1]), in: ta, out: t1, order: 18,
        keys: { dx: [[ta, 0.30 * W], [ta + 0.42, 0, 'outCubic']] } })); G.blur.push({ t0: ta, t1: ta + 2 / 12, n: 5, span: 0.9 }); }
    const tg = typeLayers(n.id + '_unit', n.unit, stepT(t0 + n.unit_at), t1, { u: n.unit_pos[0], v: n.unit_pos[1], box: true, box_keep: true, cap_h: 0.045, cps: 26, order: 45 });
    L.push(...tg.layers); sfx.push(...tg.sfx);
    return { layers: L, sfx };
  },
};
SK.tv_broadcast = {
  family: 'footage', dur: 2.0, inputs: ['cutout_prop:tv_set', 'footage:frames', 'cutout_prop:microphone'],
  doc: 'TV broadcast: a grayscale 1960s TV set centred on the blue stage plays real footage on its screen at 12 fps (pre-graded: grayscale, contrast, barrel, scanlines), mirrored microphones on stands flank it, a red stamp hits below on the key word with a 2-step shake.',
  params: { tv: 'tv', hole: [0.1817, 0.1189, 0.8145, 0.6551], tv_h: 0.66, tv_pos: [0.5, 0.445], frames: [], fps: 15, mic: 'mic', mic_h: 0.74, mic_u: 0.17,
    stamp: 'QUARANTINE', stamp_at: 1.1, stamp_pos: [0.5, 0.875], stamp_w: 0.40, push: 0.025 },
  example: { skill: 'tv_broadcast', t: 14.8, dur: 2.0, frames: ['tv_f01', 'tv_f02'] },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = []; registerCut(t0);
    L.push(bgLayer(n.id + '_stage', 'gb_stage', t0, t1));
    L.push(lay({ id: n.id + '_floor', kind: 'procedural', gen: 'gradient', colors: ['rgba(5,10,40,0)', 'rgba(5,10,40,0.55)'], speck: false, w: W * 1.4, h: H * 0.3,
      anchor: [0.5, 0], x: 0, y: WY(0.74), in: t0, out: t1, order: 1 }));
    const it = IMG(n.tv);
    if (it) {
      const th = n.tv_h * H, tw_ = th * it.aspect, tx = WX(n.tv_pos[0]) - tw_ / 2, ty = WY(n.tv_pos[1]) - th / 2;
      L.push(lay({ id: n.id + '_shadow', kind: 'circle', w: tw_ * 0.95, h: th * 0.07, fill: 'rgba(0,0,20,0.55)', anchor: [0.5, 0.5], x: tx + tw_ / 2, y: ty + th * 0.985, in: t0, out: t1, order: 3 }));
      const hx0 = tx + n.hole[0] * tw_, hy0 = ty + n.hole[1] * th, hw = (n.hole[2] - n.hole[0]) * tw_, hh = (n.hole[3] - n.hole[1]) * th;
      const fr = (n.frames || []).filter(id => E.has(id)), fs = stepT(t0);
      fr.forEach((id, i) => { const a = fs + i / n.fps, b = i === fr.length - 1 ? t1 : fs + (i + 1) / n.fps; if (a >= t1) return;
        L.push(lay({ id: `${n.id}_f${i}`, kind: 'image', src: id, w: hw * 1.06, h: hh * 1.08, anchor: [0.5, 0.5], x: hx0 + hw / 2, y: hy0 + hh / 2, in: i ? a : t0, out: Math.min(b, t1), order: 5 })); });
      L.push(lay({ id: n.id + '_tv', kind: 'image', src: n.tv, w: tw_, h: th, anchor: [0, 0], x: tx, y: ty, in: t0, out: t1, order: 6 }));
    }
    const im = IMG(n.mic);
    if (im) L.push(...mirrorPair(n.id + '_mic', n.mic, t0, t1, { h: n.mic_h, v: 0.985 - n.mic_h / 2, nose: n.mic_u - n.mic_h * H * im.aspect / W / 2, order: 8 }));
    if (n.stamp) { const ts = stepT(t0 + n.stamp_at), sw = n.stamp_w * W, sh = sw * 0.24;
      L.push(lay({ id: n.id + '_stamp', kind: 'procedural', gen: 'gb_stamp', text: n.stamp, w: sw, h: sh, anchor: [0.5, 0.5], x: WX(n.stamp_pos[0]), y: WY(n.stamp_pos[1]), rot: -6,
        in: ts, out: t1, order: 30, shadow: { blur: 0, dx: 5, dy: 6, alpha: 0.7 }, keys: { scale: [[ts, 2.3], [ts + 2 / 12, 1, 'outQuart']], op: [[ts, 0.3], [ts + 1 / 12, 1]] } }));
      G.fx.push({ type: 'shake', t0: ts + 2 / 12, t1: ts + 4 / 12, amp: 10 }); sfx.push({ t: +(ts + 2 / 12).toFixed(3), sound: 'stamp', db: -9 }); }
    sfx.push({ t: t0, sound: 'tv_hum', dur: n.dur, db: -27 });
    const cam = [camCut(t0, 1.0, 0.5, 0.45)]; if (n.push > 0) cam.push(camMove(t0, n.dur, { zmul: 1 + n.push * n.dur, ease: 'linear' }));
    return { layers: L, camera: cam, sfx };
  },
};
SK.countdown_digits = {
  family: 'number', dur: 2.4, inputs: ['text:digits', 'text:dates'],
  doc: 'Countdown on a slammed Klein sheet: the first digit flies in printed on the sheet, then every digit is replaced on its slot — a blurred oversized ghost resolves to a sharp near-black numeral within 3 poses and HOLDS — while typewriter dates change below; ticks and a heartbeat.',
  params: { digits: ['6', '5', '4', '3', '2', '1'], dates: [], first_at: 0.0833, per: 0.3333, resolve_steps: 2, slam: true, ride: true, cx: 0.5, cy: 0.42, height: 0.60,
    date_v: 0.865, color: '#131216', blend: 'source-over', push: 0.02 },
  example: { skill: 'countdown_digits', t: 16.8333, dur: 2.4167, dates: ['OCT 22', 'OCT 23', 'OCT 24', 'OCT 25', 'OCT 26', 'OCT 27'] },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, fps = G.fps || 15, L = [], sfx = []; let camT = t0, slamA = null, slamB = null;
    if (n.slam) { const sl = slamLayers(n.id + '_slam', t0, t1, { seed: 43 }); L.push(...sl.layers); sfx.push(...sl.sfx); camT = sl.end; slamA = stepT(t0); slamB = sl.end; }
    else { registerCut(t0); L.push(lay({ id: n.id + '_sheet', kind: 'procedural', gen: 'gb_torn', w: W * 1.16, h: H * 1.22, amp: 12, seed: 43, color: PAL.klein, anchor: [0.5, 0.5], x: 0, y: 0, rot: -1.2, in: t0, out: t1, order: 50 })); }
    const font = FONT.title, m = metrics(font, 400), hgt = n.height * H, size = hgt / m.digit, pad = Math.round(size * 0.09);
    const cxW = WX(n.cx), cyW = WY(n.cy), R = Math.max(1, Math.round(n.resolve_steps)), ds = n.digits || [];
    const slots = ds.map((d, i) => stepT(t0 + n.first_at + i * n.per));
    ds.forEach((d, i) => {
      const a = slots[i], b = i === ds.length - 1 ? t1 : slots[i + 1], w = textW(d, font, 400, size, 0) + 2 * pad, h = hgt + 2 * pad + size * 0.04;
      const base = { kind: 'procedural', gen: 'gb_numeral', text: d, font, size, pad, base: hgt, w, h, rough: 2.6, anchor: [0.5, 0.5], x: cxW, y: cyW, z: 1, blend: n.blend, seed: i + 3 };
      const K = { blur: [], scale: [], op: [], dx: [], dy: [], rot: [] }, KG = { blur: [], scale: [], op: [], dx: [], dy: [], rot: [] };
      for (let j = 0; j <= R; j++) {
        const tj = a + j / fps, e = EASE.outSine(j / R), bl = 14 * (1 - e), sc = 1 + 0.12 * (1 - e);
        let ss = 1, rr = 0, ox = 0, oy = 0;
        if (i === 0 && n.ride && slamA !== null && tj < slamB - 1e-6) {          // printed on the flying sheet
          const q = SLAM_POSE[Math.min(2, Math.round((tj - slamA) * fps))], c = Math.cos(q.rot * DEG), s_ = Math.sin(q.rot * DEG);
          ss = q.scale; rr = q.rot; ox = (cxW * c - cyW * s_) * ss + q.dx * W - cxW; oy = (cxW * s_ + cyW * c) * ss + q.dy * H - cyW;
        }
        for (const [k, v] of [['blur', bl], ['scale', sc * ss], ['dx', ox], ['dy', oy], ['rot', rr]]) { K[k].push([tj, v]); KG[k].push([tj, v]); }
        K.op.push([tj, 0.35 + 0.65 * e]); KG.op.push([tj, 0.6 * (1 - e)]);
      }
      L.push(lay(Object.assign({}, base, { id: `${n.id}_g${i}`, color: PAL.ghost, in: a, out: Math.min(b, a + R / fps), order: 60, keys: KG })));
      L.push(lay(Object.assign({}, base, { id: `${n.id}_n${i}`, color: n.color, in: a, out: b, order: 60.5, keys: K })));
      sfx.push({ t: +a.toFixed(3), sound: 'tick', db: -15 });
      const dt = (n.dates || [])[i];
      if (dt) { const ta = stepT(Math.max(a + 1 / fps, slamB !== null && i === 0 ? slamB : 0));
        const tg = typeLayers(`${n.id}_d${i}`, dt, ta, b, { u: centredU(dt, FONT.tag, 700, 0.05, 0.04, n.cx), v: n.date_v, box: true, box_keep: true, cap_h: 0.05, cps: 40, order: 70 });
        L.push(...tg.layers); }
    });
    sfx.push({ t: +(slots[0] || t0).toFixed(3), sound: 'heartbeat', dur: Math.max(0.5, t1 - (slots[0] || t0)), db: -18 });
    const cam = [camCut(camT, 1.0, 0.5, 0.5)]; if (n.push > 0) cam.push(camMove(camT, t1 - camT, { zmul: 1 + n.push * (t1 - camT), ease: 'linear' }));
    return { layers: L, camera: cam, sfx };
  },
};
SK.redaction_memo = {
  family: 'document', dur: 3.4, inputs: ['text:lines', 'cutout_face_circle'],
  doc: 'Classified / redaction: a plain typed sheet on grey paper (typeset factual lines, no letterhead or seal — a graphic, not a record); black redaction bars wipe across words step by step, one word stays and turns red; the speaker sits in a small torn blue circle.',
  params: { lines: ['JUPITER MISSILES - TURKEY', 'TO BE WITHDRAWN', 'APRIL 1963'], line_pos: [0.115, 0.335], line_gap: 0.13, cap_h: 0.045, type_at: 0.12, cps: 26,
    redact: [], keep: null, keep_at: 2.9, sheet: { u: 0.37, v: 0.52, w: 0.64, h: 0.80, rot: -1.2 }, circle: '', circle_at: 1.05, circle_pos: [0.815, 0.42], circle_h: 0.50, push: 0.02 },
  example: { skill: 'redaction_memo', t: 22.8, dur: 3.4, redact: [[0, 0, 16, 1.6], [1, 0, 15, 1.85], [2, 0, 10, 2.1]], keep: [0, 19, 25] },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [], sfx = []; registerCut(t0);
    L.push(bgLayer(n.id + '_paper', 'gb_paper', t0, t1));
    const sh = n.sheet, scx = WX(sh.u), scy = WY(sh.v);
    L.push(lay({ id: n.id + '_sheet', kind: 'procedural', gen: 'gb_memo', w: sh.w * W, h: sh.h * H, anchor: [0.5, 0.5], x: scx, y: scy, rot: sh.rot, in: t0, out: t1, order: 4,
      shadow: { blur: 10, dx: 8, dy: 12, alpha: 0.35 } }));
    const font = FONT.tag, weight = 700, m = metrics(font, weight), size = n.cap_h * H / m.cap, track = 0.04 * size, ink = [];
    let tt = stepT(t0 + n.type_at);
    const lineX = WX(n.line_pos[0]), lineY = i => WY(n.line_pos[1] + i * n.line_gap);
    n.lines.forEach((s, i) => { const tg = typeLayers(`${n.id}_l${i}`, s, tt, t1, { wx: lineX, wy: lineY(i), cap_h: n.cap_h, cps: n.cps, color: PAL.ink, shadow: false, order: 10 });
      ink.push(...tg.layers); sfx.push(...tg.sfx); tt = stepT(tg.end + 0.05); });
    const wOf = s => textW(s, font, weight, size, track);
    (n.redact || []).forEach(([li, a, b, at], k) => {
      const s = n.lines[li], x0 = lineX + wOf(s.slice(0, a)) - size * 0.08, bw = wOf(s.slice(a, b)) + size * 0.16, ta = stepT(t0 + at);
      ink.push(lay({ id: `${n.id}_r${k}`, kind: 'redact', w: bw, h: m.cap * size * 1.5, fill: '#0B0B0B', anchor: [0, 0.5], x: x0, y: lineY(li), in: ta, out: t1, order: 12,
        keys: { progress: [[ta, 0.08], [ta + 0.30, 1, 'linear']] } }));
      sfx.push({ t: +ta.toFixed(3), sound: 'marker', db: -15 });
    });
    if (n.keep) { const [li, a, b] = n.keep, s = n.lines[li], word = s.slice(a, b), xw = lineX + wOf(s.slice(0, a)) + wOf(word) / 2, ta = stepT(t0 + n.keep_at);
      ink.push(lay({ id: n.id + '_keep', kind: 'text', text: word, font, weight, size, tracking: track, color: PAL.crimson, anchor: [0.5, 0.5], x: xw, y: lineY(li) + ((m.asc + m.desc) / 2 - (m.asc - m.cap / 2)) * size,
        in: ta, out: t1, order: 14, keys: { scale: [[ta, 1.35], [ta + 2 / 12, 1, 'outCubic']] } }));
      sfx.push({ t: +ta.toFixed(3), sound: 'pop', db: -14 }); }
    L.push(...rigid(ink, scx, scy, sh.rot));
    const ic = IMG(n.circle);
    if (ic) { const ch = n.circle_h * H, ta = stepT(t0 + n.circle_at);
      L.push(lay({ id: n.id + '_circle', kind: 'image', src: n.circle, h: ch, w: ch * ic.aspect, anchor: [0.5, 0.5], x: WX(n.circle_pos[0]), y: WY(n.circle_pos[1]), in: ta, out: t1, order: 20,
        keys: { dy: [[ta, 0.75 * H], [ta + 0.5, 0, 'outCubic']], rot: [[ta, 8], [ta + 0.5, 0, 'outQuad']] } }));
      G.blur.push({ t0: ta, t1: ta + 2 / 12, n: 5, span: 0.9 }); sfx.push({ t: +ta.toFixed(3), sound: 'paper_whoosh', db: -16 }); }
    const cam = [camCut(t0, 1.0, 0.5, 0.5)]; if (n.push > 0) cam.push(camMove(t0, n.dur, { zmul: 1 + n.push * n.dur, ease: 'linear' }));
    return { layers: L, camera: cam, sfx };
  },
};
SK.ending_board = {
  family: 'outro', dur: 3.4, inputs: ['token_A', 'token_B', 'text:title'],
  doc: 'Ending / cliff-hanger back on the board: the two tokens stand facing (or one alone), the red title pops again, the camera pushes slowly, then the whole frame defocuses into black.',
  params: { a: { face: '', u: 0.29 }, b: { face: '', u: 0.72 }, title: 'THE STANDOFF', title_at: 0.5, push: 0.025, out_px: 18, out_dur: 0.5, horizon: 0.65, dim_at: -1, dim: 0.3 },
  example: { skill: 'ending_board', t: 27.4, dur: 3.4, a: { face: 'rival_a' }, b: { face: 'rival_b' } },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = n.t + n.dur, L = [bgLayer(n.id + '_stage', 'gb_stage', t0, t1)].concat(boardLayers(n.id, t0, t1, { horizon: n.horizon }));
    registerCut(t0);
    if (n.a && n.a.face) L.push(...tokenLayers(n.id + '_A', t0, t1, Object.assign({ v: 0.92 }, n.a)));
    if (n.b && n.b.face) L.push(...tokenLayers(n.id + '_B', t0, t1, Object.assign({ v: 0.92 }, n.b)));
    const sfx = [];
    if (n.title) { const ta = stepT(t0 + n.title_at); L.push(titleLayer(n.id + '_title', n.title, ta, t1, {}));
      for (let i = 0; i < n.title.replace(/\s/g, '').length; i += 2) sfx.push({ t: +(ta + i / 24 + 1 / 30).toFixed(3), sound: 'pop', db: -22 }); }
    if (n.dim_at >= 0) { G.fx.push({ type: 'dim', t0: t0 + n.dim_at, t1: t1 + 1, pend: t0 + n.dim_at + 0.5, a: n.dim, ease: 'smooth' }); sfx.push({ t: +(t0 + n.dim_at).toFixed(3), sound: 'sub_boom', db: -17 }); }
    G.fx.push({ type: 'defocus', t0: t1 - n.out_dur, t1: t1 + 1, pend: t1 - 1 / G.fps, px0: 0, px1: n.out_px, ease: 'inQuad' });
    G.black.push({ t0: t1 - n.out_dur, t1: t1 - 1 / G.fps, a0: 0, a1: 1, ease: 'inQuad', hold: true });
    sfx.push({ t: t0, sound: 'drone', dur: n.dur, db: -20 });
    return { layers: L, camera: [camCut(t0, 1.0, 0.5, 0.35), camMove(t0, n.dur, { zmul: 1 + n.push * n.dur, ease: 'linear' })], sfx };
  },
};

// ── the GAMBIT composition library (study §9.9) — parameterised posters for the director ─────────────────────────
function pushCam(t0, dur, rate, pu = 0.5, pv = 0.5) { const c = [camCut(t0, 1.0, pu, pv)]; if (rate > 0) c.push(camMove(t0, dur, { zmul: 1 + rate * dur, ease: 'linear' })); return c; }
SK.gb_title_card = {
  family: 'title', dur: 3, inputs: ['cutout_prop', 'text:title'],
  doc: 'Title card: blue stage, one grayscale object rises onto a blue pedestal, the red Anton title letter-pops above; slow push.',
  params: { object: '', object_h: 0.30, object_w: 0, title: 'THE MISSILES', pedestal: [0.5, 0.86, 0.30, 0.25], rise_at: 0.15, title_at: 0.75, push: 0.025 },
  example: { skill: 'gb_title_card', t: 0, dur: 3, object: 'prop_cut', title: 'THE ARSENAL' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, [pu, pv, pw, ph] = n.pedestal, L = [bgLayer(n.id + '_stage', 'gb_stage', t0, t1)], sfx = []; registerCut(t0);
    L.push(lay({ id: n.id + '_ped', kind: 'procedural', gen: 'gb_pedestal', w: pw * W, h: ph * H, anchor: [0.5, 0.5], x: WX(pu), y: WY(pv), in: t0, out: t1, order: 5 }));
    const io = IMG(n.object);
    if (io) { const h = n.object_w ? n.object_w * W / io.aspect : n.object_h * H, w = h * io.aspect, ta = stepT(t0 + n.rise_at), top = pv - ph / 2 + 0.03;
      L.push(lay({ id: n.id + '_obj', kind: 'image', src: n.object, w, h, anchor: [0.5, 1], x: WX(pu), y: WY(top), in: t0, out: t1, order: 6,
        keys: { dy: [[ta, 0.55 * H], [ta + 0.5, 0, 'outCubic']] }, mask: { type: 'rect', x: 0, y: 0, w: 1, h: top + 0.004 } }));
      G.blur.push({ t0: ta, t1: ta + 2 / 12, n: 5, span: 0.9 }); sfx.push({ t: ta, sound: 'whoosh_up', db: -15 }); }
    const ta = stepT(t0 + n.title_at); L.push(titleLayer(n.id + '_title', n.title, ta, t1, {}));
    for (let i = 0; i < n.title.replace(/\s/g, '').length; i += 2) sfx.push({ t: +(ta + i / 24).toFixed(3), sound: 'pop', db: -21 });
    return { layers: L, camera: pushCam(t0, n.dur, n.push, 0.5, 0.45), sfx };
  },
};
SK.gb_date_card = {
  family: 'date', dur: 3, inputs: ['text:month', 'text:day'],
  doc: 'Date card: a torn tear-off calendar page on grey paper (Klein header), the month types in Courier, the day number focuses in; the page tears away to the next day.',
  params: { month: 'OCTOBER 1962', day: '16', day2: '28', tear_at: 1.7, pos: [0.5, 0.5], size: [0.36, 0.78] },
  example: { skill: 'gb_date_card', t: 0, dur: 3, month: 'OCTOBER 1962', day: '16', day2: '28' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, [pu, pv] = n.pos, [sw, shh] = n.size, L = [bgLayer(n.id + '_paper', 'gb_paper', t0, t1)], sfx = []; registerCut(t0);
    const tear = stepT(t0 + n.tear_at), off = { dy: [[tear, 0], [tear + 0.42, -1.25 * H, 'inCubic']], rot: [[tear, 0], [tear + 0.42, -14, 'inCubic']] };
    const page = (k, day, t_in, out, keys, ord) => {
      const x = [lay({ id: `${n.id}_pg${k}`, kind: 'procedural', gen: 'gb_calendar', w: sw * W, h: shh * H, seed: 9 + k, anchor: [0.5, 0.5], x: WX(pu), y: WY(pv), in: t0, out, order: ord,
        keys: clone(keys), shadow: { blur: 12, dx: 8, dy: 12, alpha: 0.35 } })];
      const dg = digitLayers(`${n.id}_day${k}`, day, t_in, out, { cx: pu, cy: pv + 0.1, height: 0.40, stagger: 0.16, resolve: 0.25, order: ord + 1 });
      dg.layers.forEach(L2 => { L2.keys = Object.assign(L2.keys || {}, clone(keys)); }); x.push(...dg.layers); sfx.push(...dg.sfx);
      const tg = typeLayers(`${n.id}_m${k}`, n.month, stepT(t_in + 0.1), out, { u: centredU(n.month, FONT.tag, 700, 0.034, 0.04, pu), v: pv - shh / 2 + 0.105, cap_h: 0.034, cps: 34, order: ord + 2, shadow: false });
      tg.layers.forEach(L2 => { L2.keys = Object.assign(L2.keys || {}, clone(keys)); }); x.push(...tg.layers);
      return x;
    };
    L.push(...page(2, n.day2, tear + 0.1, t1, {}, 10), ...page(1, n.day, t0 + 0.12, Math.min(t1, tear + 0.45), off, 20));
    sfx.push({ t: tear, sound: 'paper_tear', db: -12 });
    return { layers: L, camera: pushCam(t0, n.dur, 0.02), sfx };
  },
};
SK.gb_person_intro = {
  family: 'person', dur: 3, inputs: ['cutout_person', 'text:name', 'cutout_prop'],
  doc: 'Person intro: a head-and-shoulders cut-out rises in the central torn Klein window, two mirrored attribute props flank it, the name tag types bottom-left on the dark label box.',
  params: { subject: '', name: 'NAME SURNAME', role: '', prop: '', prop_h: 0.72, window: { u0: 0.31, u1: 0.69, v0: 0.18, v1: 0.84 }, subject_h: 0.9, rise_at: 0.2, push: 0.02 },
  example: { skill: 'gb_person_intro', t: 0, dur: 3, subject: 'person_cut', name: 'JOHN F. KENNEDY' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [bgLayer(n.id + '_paper', 'gb_paper', t0, t1)], sfx = []; registerCut(t0);
    const ip = IMG(n.prop); if (ip) L.push(...mirrorPair(n.id + '_props', n.prop, t0, t1, { h: n.prop_h, v: 0.985 - n.prop_h / 2, nose: 0.14 - n.prop_h * H * ip.aspect / W / 2 + 0.06, order: 8 }));
    const wr = windowLayers(n.id + '_win', t0, t1, Object.assign({}, n.window, { subject: n.subject, subject_h: n.subject_h, mode: 'rise', t_move: t0 + n.rise_at })); L.push(...wr.layers); sfx.push(...wr.sfx);
    const tg = typeLayers(n.id + '_name', n.name, stepT(t0 + 1.0), t1, { u: 0.055, v: 0.885, box: true, box_keep: true, cap_h: 0.04, order: 45 }); L.push(...tg.layers); sfx.push(...tg.sfx);
    if (n.role) { const t2 = typeLayers(n.id + '_role', n.role, stepT(tg.end + 0.05), t1, { u: 0.055, v: 0.94, box: true, box_keep: true, cap_h: 0.026, weight: 400, order: 45 }); L.push(...t2.layers); }
    return { layers: L, sfx };
  },
};
SK.gb_quote = {
  family: 'quote', dur: 3, inputs: ['text:quote', 'cutout_face_circle'],
  doc: 'Quote: typewriter lines on a torn Klein banner in the left part, the speaker in a small torn blue circle on the right, the key words re-set big in red Anton, the source typed small.',
  params: { lines: [], key: '', source: '', circle: '', banner: { u0: 0.035, u1: 0.70, v0: 0.12, v1: 0.70, tilt: -1.2, seed: 13 }, line_pos: [0.07, 0.24], line_gap: 0.105, cps: 46, key_at: 2.0 },
  example: { skill: 'gb_quote', t: 0, dur: 3, lines: ['We will not prematurely', 'or unnecessarily risk', 'the costs of worldwide', 'nuclear war'], key: 'NUCLEAR WAR', source: 'JFK - 22 OCT 1962' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [bgLayer(n.id + '_paper', 'gb_paper', t0, t1)], sfx = []; registerCut(t0);
    L.push(...unrollLayers(n.id + '_ban', t0 + 0.02, t1, Object.assign({ instant: true }, n.banner)).layers);
    let tt = stepT(t0 + 0.15);
    n.lines.forEach((s, i) => { const r = typeLayers(`${n.id}_q${i}`, s, tt, t1, { u: n.line_pos[0], v: n.line_pos[1] + i * n.line_gap, font: FONT.caption, weight: 400, cap_h: 0.042, cps: n.cps, smear: 3, tracking: 0.02, shadow_blur: 3, shadow_a: 0.8, order: 40 });
      L.push(...r.layers); sfx.push(...r.sfx); tt = tt + (r.end - tt) * 0.75; });
    const ic = IMG(n.circle); if (ic) { const ch = 0.44 * H; L.push(lay({ id: n.id + '_c', kind: 'image', src: n.circle, h: ch, w: ch * ic.aspect, anchor: [0.5, 0.5], x: WX(0.855), y: WY(0.38), in: t0, out: t1, order: 20 })); }
    if (n.key) { const ta = stepT(t0 + n.key_at); L.push(titleLayer(n.id + '_key', n.key, ta, t1, { cap_top: 0.76, cap_h: 0.13, u: 0.36, max_w: 0.6 })); sfx.push({ t: ta, sound: 'pop', db: -16 }); }
    if (n.source) { const r = typeLayers(n.id + '_src', n.source, stepT(t0 + 1.4), t1, { u: 0.70, v: 0.72, box: true, box_keep: true, cap_h: 0.026, order: 45 }); L.push(...r.layers); }
    return { layers: L, camera: pushCam(t0, n.dur, 0.02), sfx };
  },
};
SK.gb_ranking = {
  family: 'list', dur: 3, inputs: ['cutout_prop ×3', 'text:ranks'],
  doc: 'List / ranking: three blue pedestals in a row with grayscale cut-outs; red Anton numerals pop above each in sequence (3, 2, 1) and the camera pushes on the winner.',
  params: { items: [], title: '', order_at: [0.5, 0.85, 1.2], push_at: 1.5 },
  example: { skill: 'gb_ranking', t: 0, dur: 3, items: [{ src: 'a', h: 0.2 }, { src: 'b', h: 0.24 }, { src: 'c', h: 0.18 }] },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [bgLayer(n.id + '_stage', 'gb_stage', t0, t1)], sfx = []; registerCut(t0);
    const slots = [[0.5, 0.80, 0.24, 0.34, '1'], [0.2, 0.86, 0.22, 0.22, '2'], [0.8, 0.89, 0.22, 0.16, '3']];
    slots.forEach(([u, v, pw, ph, rank], i) => {
      L.push(lay({ id: `${n.id}_ped${i}`, kind: 'procedural', gen: 'gb_pedestal', w: pw * W, h: ph * H, anchor: [0.5, 0.5], x: WX(u), y: WY(v), in: t0, out: t1, order: 5 }));
      const it = (n.items || [])[i] || {}, im = IMG(it.src), top = v - ph / 2 + 0.03;
      if (im) { const h = it.w ? it.w * W / im.aspect : fin(it.h, 0.2) * H; L.push(lay({ id: `${n.id}_obj${i}`, kind: 'image', src: it.src, h, w: h * im.aspect, anchor: [0.5, 1], x: WX(u), y: WY(top), in: t0, out: t1, order: 6 })); }
      const ta = stepT(t0 + n.order_at[2 - i]);
      L.push(titleLayer(`${n.id}_rank${i}`, rank, ta, t1, { cap_h: 0.12, cap_top: top - (im ? fin(it.h, 0.2) : 0) - 0.19, u, per: 0.04 }));
      sfx.push({ t: ta, sound: 'pop', db: -16 });
    });
    if (n.title) L.push(titleLayer(n.id + '_title', n.title, stepT(t0 + 0.1), t1, { cap_h: 0.09, cap_top: 0.05 }));
    const cam = [camCut(t0, 1.0, 0.5, 0.6), camMove(t0 + n.push_at, n.dur - n.push_at, { zoom: 1.22, ease: 'outCubic' })];
    return { layers: L, camera: cam, sfx };
  },
};
SK.gb_versus_ring = {
  family: 'versus', dur: 3, inputs: ['token_A', 'token_B', 'text:title'],
  doc: 'Versus 2.0: a boxing-ring floor with red ropes instead of the chessboard; two head-tokens slide in and settle, a red ROUND title pops.',
  params: { a: { face: '', u: 0.27 }, b: { face: '', u: 0.73 }, title: 'ROUND 1', slide_at: 0.15 },
  example: { skill: 'gb_versus_ring', t: 0, dur: 3, a: { face: 'rival_a' }, b: { face: 'rival_b' } },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [bgLayer(n.id + '_stage', 'gb_stage', t0, t1)], sfx = []; registerCut(t0);
    L.push(lay({ id: n.id + '_ring', kind: 'procedural', gen: 'gb_ring', w: W * 1.5, h: H * 0.5, anchor: [0.5, 0], x: 0, y: WY(0.58), in: t0, out: t1, order: 2 }));
    const vs = SK.versus_slide_settle.expand(Object.assign(clone(SK.versus_slide_settle.params), { id: n.id + '_vs', t: t0 + n.slide_at, dur: n.dur - n.slide_at,
      a: Object.assign({ u: 0.27, from: -0.15, tilt: -12 }, n.a), b: Object.assign({ u: 0.73, from: 1.15, tilt: 12 }, n.b), v: 0.9 }), E);
    vs.layers.forEach(L2 => { L2.in = t0; }); L.push(...vs.layers); sfx.push(...vs.sfx);
    const ta = stepT(t0 + 1.2); L.push(titleLayer(n.id + '_t', n.title, ta, t1, {}));
    return { layers: L, camera: pushCam(t0, n.dur, 0.02, 0.5, 0.35), sfx };
  },
};
SK.gb_power_pyramid = {
  family: 'hierarchy', dur: 3, inputs: ['cutout_face', 'props:chess_piece_clusters'],
  doc: 'Power hierarchy: chess pieces as a pyramid — piece clusters (the ranks) at the bottom, the leader as a tall head-token on a pedestal at the top; the camera tilts up from the pawns to the king, red title on arrival.',
  params: { face: '', title: 'WHO DECIDES', tilt_at: 0.3, tilt_dur: 1.3 },
  example: { skill: 'gb_power_pyramid', t: 0, dur: 3, face: 'leader_head' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [bgLayer(n.id + '_stage', 'gb_stage', t0, t1)], sfx = []; registerCut(t0);
    L.push(...boardLayers(n.id, t0, t1, { horizon: 1.12, piece_h: 0.36, piece_drop: 0.06 }));
    L.push(lay({ id: n.id + '_ped', kind: 'procedural', gen: 'gb_pedestal', w: 0.30 * W, h: 0.5 * H, anchor: [0.5, 0], x: 0, y: WY(0.80), in: t0, out: t1, order: 6 }));
    L.push(...tokenLayers(n.id + '_king', t0, t1, { face: n.face, u: 0.5, v: 0.835, face_h: 0.42, pawn_h: 0.28, order: 8 }));
    const ta = stepT(t0 + n.tilt_at + n.tilt_dur);
    L.push(titleLayer(n.id + '_t', n.title, ta, t1, { cap_top: 0.02, cap_h: 0.12 }));
    const cam = [{ t: t0, x: 0, y: WY(1.05), sx: 0, sy: 0, zoom: 1.15, d: 0, rot: 0, ease: 'hold' }, camMove(t0 + n.tilt_at, n.tilt_dur, { y: WY(0.47), zoom: 1.0, ease: 'smooth' })];
    G.blur.push({ t0: t0 + n.tilt_at + n.tilt_dur * 0.25, t1: t0 + n.tilt_at + n.tilt_dur * 0.7, n: 5, span: 0.8 });
    sfx.push({ t: t0 + n.tilt_at, sound: 'whoosh_up', db: -15 });
    return { layers: L, camera: cam, sfx };
  },
};
SK.gb_timeline_chips = {
  family: 'timeline', dur: 3, inputs: ['text:dates', 'photos'],
  doc: 'Timeline: a row of torn Klein chips with Anton dates and grayscale photos pinned above; the camera slides along on twos and each chip punches in as it reaches the centre.',
  params: { items: [], spacing: 0.42, slide_at: 0.25 },
  example: { skill: 'gb_timeline_chips', t: 0, dur: 3, items: [{ date: 'OCT 14', photo: 'a' }, { date: 'OCT 16', photo: 'b' }, { date: 'OCT 22', photo: 'c' }] },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, items = n.items || [], N = items.length, L = [bgLayer(n.id + '_paper', 'gb_paper', t0, t1)], sfx = []; registerCut(t0);
    const sp = n.spacing * W, x0 = -((N - 1) * sp) / 2, ts = t0 + n.slide_at, travel = (N - 1) * sp, slideDur = n.dur - n.slide_at - 0.25;
    L.push(lay({ id: n.id + '_rule', kind: 'line', w: travel + W, h: 0, pts: [[0, 0], [travel + W, 0]], stroke: PAL.ink, lw: 5, anchor: [0, 0], x: x0 - W / 2, y: WY(0.72), in: t0, out: t1, order: 3 }));
    items.forEach((it, i) => {
      const cx = x0 + i * sp, tc = ts + slideDur * (N > 1 ? i / (N - 1) : 0), sk = { scale: [[tc - 0.25, 1], [tc, 1.14, 'outCubic'], [tc + 0.35, 1.04, 'smooth']] };
      L.push(lay({ id: `${n.id}_chip${i}`, kind: 'procedural', gen: 'gb_torn', w: 0.24 * W, h: 0.15 * H, color: PAL.klein, seed: 30 + i, anchor: [0.5, 0.5], x: cx, y: WY(0.72), rot: i % 2 ? 1.5 : -1.5, in: t0, out: t1, order: 6, keys: clone(sk) }));
      L.push(lay({ id: `${n.id}_date${i}`, kind: 'text', text: it.date, font: 'Anton', size: 0.105 * H / metrics('Anton', 400).cap, color: PAL.white, align: 'center', anchor: [0.5, 0.5], x: cx, y: WY(0.72) + 0.01 * H,
        rot: i % 2 ? 1.5 : -1.5, in: t0, out: t1, order: 7, keys: clone(sk), shadow: { blur: 0, dx: 4, dy: 4, alpha: 0.6 } }));
      const ip = IMG(it.photo); if (ip) { const ph = 0.34 * H; L.push(lay({ id: `${n.id}_ph${i}`, kind: 'image', src: it.photo, h: ph, w: ph * ip.aspect, anchor: [0.5, 1], x: cx, y: WY(0.62), rot: i % 2 ? -3 : 3,
        in: t0, out: t1, order: 5, keys: clone(sk) })); }
      sfx.push({ t: +stepT(tc).toFixed(3), sound: 'pop', db: -18 });
    });
    const cam = [{ t: t0, x: x0, y: WY(0.55), sx: 0, sy: 0, zoom: 1.0, d: 0, rot: 0, ease: 'hold' }, camMove(ts, slideDur, { x: x0 + travel, ease: 'smooth' })];
    return { layers: L, camera: cam, sfx };
  },
};
SK.gb_two_worlds = {
  family: 'versus', dur: 3, inputs: ['cutout_person ×2', 'text:places'],
  doc: 'Two worlds split: left half blue stage, right half grey paper, a torn white seam between; each leader rises on his side, typewriter place tags.',
  params: { left: '', right: '', left_tag: 'MOSCOW', right_tag: 'WASHINGTON', h: 0.78, rise_at: [0.2, 0.45] },
  example: { skill: 'gb_two_worlds', t: 0, dur: 3, left: 'leader_a', right: 'leader_b' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [], sfx = []; registerCut(t0);
    L.push(lay({ id: n.id + '_l', kind: 'procedural', gen: 'gb_stage', w: W * 0.56, h: H * 1.12, hot: [0.6, 0.45], anchor: [1, 0.5], x: 0.02 * W, y: 0, in: t0, out: t1, order: 0, opaque: true }));
    L.push(lay({ id: n.id + '_r', kind: 'procedural', gen: 'gb_paper', w: W * 0.56, h: H * 1.12, anchor: [0, 0.5], x: -0.02 * W, y: 0, in: t0, out: t1, order: 0.5, opaque: true }));
    L.push(lay({ id: n.id + '_seam', kind: 'procedural', gen: 'gb_torn', w: 0.035 * W, h: H * 1.2, amp: 9, color: '#E6E6E2', seed: 51, anchor: [0.5, 0.5], x: 0, y: 0, rot: 1.5, in: t0, out: t1, order: 30 }));
    [[n.left, 0.25, n.rise_at[0], n.left_tag, 0.05], [n.right, 0.75, n.rise_at[1], n.right_tag, 0.56]].forEach(([src, u, ra, tag, tu], i) => {
      const im = IMG(src); if (!im) return; const h = n.h * H, ta = stepT(t0 + ra);
      L.push(lay({ id: `${n.id}_p${i}`, kind: 'image', src, h, w: h * im.aspect, anchor: [0.5, 1], x: WX(u), y: WY(1.02), in: t0, out: t1, order: 10 + i, keys: { dy: [[ta, 0.8 * H], [ta + 0.75, 0, 'outCubic']] } }));
      G.blur.push({ t0: ta, t1: ta + 3 / 12, n: 5, span: 0.9 }); sfx.push({ t: ta, sound: 'big_boom', db: -14 });
      const tg = typeLayers(`${n.id}_tag${i}`, tag, stepT(t0 + 1.4 + i * 0.3), t1, { u: tu, v: 0.13, box: true, box_keep: true, cap_h: 0.042, order: 45 }); L.push(...tg.layers);
    });
    return { layers: L, camera: pushCam(t0, n.dur, 0.015), sfx };
  },
};
SK.gb_escalation_meter = {
  family: 'meter', dur: 3, inputs: ['cutout_person', 'text:levels'],
  doc: 'Escalation meter: a vertical torn Klein strip grows upward behind the leader like a thermometer, a red tick label pops at each level it passes.',
  params: { subject: '', levels: [['DEFCON 3', 0.52], ['DEFCON 2', 0.26]], grow_at: 0.2, grow_dur: 1.6, strip: [0.5, 0.20], top: 0.12 },
  example: { skill: 'gb_escalation_meter', t: 0, dur: 3, subject: 'leader_cut' },
  expand(n, E) {
    E_ = E; const t0 = n.t, t1 = t0 + n.dur, L = [bgLayer(n.id + '_paper', 'gb_paper', t0, t1)], sfx = []; registerCut(t0);
    const [su, sw] = n.strip, K = 9, ta = stepT(t0 + n.grow_at), full = (1.0 - n.top) * H;
    for (let k = 0; k < K; k++) { const a = ta + k * n.grow_dur / K, b = k === K - 1 ? t1 : ta + (k + 1) * n.grow_dur / K, hk = full * EASE.outCubic((k + 1) / K);
      L.push(lay({ id: `${n.id}_s${k}`, kind: 'procedural', gen: 'gb_torn', w: sw * W, h: hk, amp: 7, seed: 60 + k, color: PAL.klein, anchor: [0.5, 1], x: WX(su), y: WY(1.0), rot: -1, in: k ? a : t0, out: b, order: 4 })); }
    const im = IMG(n.subject); if (im) { const h = 0.62 * H; L.push(lay({ id: n.id + '_p', kind: 'image', src: n.subject, h, w: h * im.aspect, anchor: [0.5, 1], x: WX(su), y: WY(1.02), in: t0, out: t1, order: 8 })); }
    (n.levels || []).forEach(([txt, v], i) => {
      const frac = (1.0 - v) * H / full, tl = stepT(ta + n.grow_dur * Math.min(1, Math.pow(Math.max(0, frac), 1.3)));
      L.push(lay({ id: `${n.id}_tick${i}`, kind: 'line', w: 0.06 * W, h: 0, pts: [[0, 0], [0.06 * W, 0]], stroke: PAL.crimson, lw: 6, anchor: [0, 0], x: WX(su + sw / 2 + 0.01), y: WY(v), in: tl, out: t1, order: 12 }));
      L.push(titleLayer(`${n.id}_lv${i}`, txt, tl, t1, { u: su + sw / 2 + 0.17, cap_top: v - 0.035, cap_h: 0.07, per: 0.03 }));
      sfx.push({ t: tl, sound: 'tick', db: -14 });
    });
    return { layers: L, camera: pushCam(t0, n.dur, 0.02), sfx };
  },
};

XC.gambit.PAL = PAL;
// Every GAMBIT layer ends 2 ms before its `out`: core draws a layer while t <= out, and the on-twos clock lands a pose
// exactly on a cut — without this both posters would draw on the cut pose.
for (const id of Object.keys(SK)) {
  if (PRE_IDS.has(id) || SK[id]._gbWrapped) continue;
  const ex = SK[id].expand; SK[id]._gbWrapped = true;
  const defs = SK[id].params || {};
  SK[id].expand = function (n, E) {
    for (const k in defs) {                                       // nested param objects: a partial node object keeps the defaults
      const d = defs[k], v = n[k];
      if (d && v && typeof d === 'object' && typeof v === 'object' && !Array.isArray(d) && !Array.isArray(v)) n[k] = Object.assign({}, d, v);
    }
    const f = G.fps || 15, g0 = Math.round(n.t * f) / f, e = n.t + n.dur, ge = Math.round(e * f) / f;   // times on the pose grid
    if (Math.abs(g0 - n.t) < 2e-3) n.t = g0;
    if (n.dur > 0 && Math.abs(ge - e) < 2e-3) n.dur = ge - n.t;
    // XC.selftest() expands every skill in a sandbox: its registry side effects must not leak into the page's clock
    const sandbox = String(n.id || '').startsWith('selftest_');
    const snap = sandbox ? { on: G.on, fps: G.fps, look: G.look, fx: G.fx.slice(), blur: G.blur.slice(), cuts: G.cuts.slice(), black: G.black.slice(),
      blueprint: G.blueprint.slice(), tears: G.tears.slice() } : null;
    let r;
    try { r = ex.call(this, n, E) || {}; }
    finally { if (snap) { G.on = snap.on; G.fps = snap.fps; G.look = snap.look; for (const k of ['fx', 'blur', 'cuts', 'black', 'blueprint', 'tears']) G[k] = snap[k]; } }
    const trim = L => { if (isFinite(L.out) && !L._gbTrim) { L.out -= 0.002; L._gbTrim = true; } (L.children || []).forEach(trim); };
    (r.layers || []).forEach(trim);
    return r;
  };
}
})();
