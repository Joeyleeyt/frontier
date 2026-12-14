// xedit/js/skills_showcase.js — the SHOWCASE pack ("The Man Who Never Was", 2026-10-15): the devices the other packs
// do not have, in ONE colour system (ink #0E0D0C, paper #E9E1CF, blood #B3121E, neon #E7E324 = the investigator's hand).
// Studies: frontier_refs/xedit/study/r11 (crimson silhouette card, neon loop + neon handwriting, network board with neon
// connectors, torn notes, 12 fps), r14 (tilted page plane, word-locked highlights), r10 (case folder + stamp), r05 (desk).
// Built without touching core.js: everything here is a skill / generator / a wrapper around XC.frame + XC.measure that is
// a pure pass-through unless a sc_* node registered a window (local 12 fps clock, scanlines, edge chroma, shake, iris).
// Ids are prefixed sc_ so nothing collides with r06 / GAMBIT / EMBER. Bundle this file LAST in "packs" (its wrapper is
// then the outermost one: the local step clock quantises t before EMBER / GAMBIT / core see it).
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, PRESET = XC.PRESET, U = XC.U, EASE = XC.EASE;
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr } = U;
const TAU = Math.PI * 2, DEG = Math.PI / 180, FPS = 30;
const COL = { ink: '#0E0D0C', paper: '#E9E1CF', blood: '#B3121E', crimson: '#8A1A22', neon: '#E7E324', neon_core: '#FBF8B4',
  neon_glow: '#C9A10E', amber: '#B6870E', cream: '#F3E3B5', grey: '#776F6A', orange: '#D47E31', rust: '#42241B' };
const clone = o => JSON.parse(JSON.stringify(o || {}));
const last = a => a.length ? a[a.length - 1] : null;
const ft = t => Math.round(t * FPS) / FPS;                                   // a time on the 30 fps frame grid

// ── scene fonts: S.sc_fonts = [{family, src: data-URI, weight, style}] registered before build() (the page waits for
// every face in document.fonts). Caveat = the neon handwriting, Courier Prime 700 = typed tags.
(function scFonts() {
  try {
    if (typeof S === 'undefined' || !S || !Array.isArray(S.sc_fonts) || typeof FontFace === 'undefined') return;
    for (const f of S.sc_fonts) {
      const ff = new FontFace(f.family, `url(${f.src})`, { weight: String(f.weight || '400'), style: f.style || 'normal' });
      document.fonts.add(ff); ff.load().catch(() => null);
    }
  } catch (e) { /* a missing face falls back */ }
})();

// ── grade presets of the one colour system (also usable as a layer's static `grade`) ──────────────────────────────
Object.assign(PRESET, {
  sc_ink: { b: 0.94, c: 1.08, s: 0.62, wash: [['#8E5B3A', 0.30, 'color'], ['#140C08', 0.40, 'lighten']] },          // warm-dark paper/ink
  sc_night: { b: 0.84, c: 1.1, s: 0.55, wash: [['#7A5236', 0.30, 'color'], ['#0E0B0A', 0.45, 'lighten']] },         // moonlit, still warm
  sc_print: { b: 1.0, c: 1.18, s: 0.0, sep: 0.22, wash: [['#2A1A10', 0.12, 'screen']] },                             // archival print
  sc_paper: { b: 0.98, c: 1.06, s: 0.7, sep: 0.25, wash: [['#3A2A12', 0.10, 'screen']] },
});

// ── the pack's registries (filled by expand(), static afterwards → a frame stays a pure function of t) ──────────────
const SC = { steps: [], dyn: [], shakes: [], scans: [], chroma: [], iris: [], flashes: [] };
const inWin = (list, t) => { for (const w of list) if (t >= w.t0 - 1e-6 && t < w.t1 - 1e-6) return w; return null; };
function stepT(t) {                                     // the local on-twos clock (12 fps poses inside a window)
  const w = inWin(SC.steps, t); if (!w) return t;
  const k = Math.floor((t - w.t0) * w.fps + 1e-6); return w.t0 + k / w.fps;
}
const active = () => SC.steps.length || SC.dyn.length || SC.shakes.length || SC.scans.length || SC.chroma.length || SC.iris.length || SC.flashes.length;
let VIS = null, VX = null;
function visCtx() { if (!VX) { VIS = document.querySelector('#scene canvas.full') || document.querySelector('canvas.full'); if (VIS) VX = VIS.getContext('2d'); } return VX; }
function preFrame(t) { for (const d of SC.dyn) { if (t >= d.t0 && t <= d.t1) d.draw(t); else if (!d.blank) d.clear(); } }
const _frame = XC.frame, _measure = XC.measure;
XC.frame = function (t) {
  if (!active()) return _frame(t);
  t = Math.max(0, +t || 0); const tq = stepT(t); preFrame(tq);
  const r = _frame(tq);
  if (r && r.then) return r.then(() => postFx(t, tq));
  postFx(t, tq); return r;
};
XC.measure = function (t) {
  if (!active()) return _measure(t);
  t = Math.max(0, +t || 0); const tq = stepT(t), a = performance.now(); preFrame(tq); const pre = performance.now() - a;
  const r = _measure(tq);
  const done = ms => { const b = performance.now(); postFx(t, tq); const x = visCtx(); if (x) x.getImageData(0, 0, 1, 1); return ms + pre + (performance.now() - b); };
  return r && r.then ? r.then(done) : done(r);
};
// fast-shutter frame key (core XC.frameKey; speed agent 2026-10-15, additive): inside a step window the picture is a pure
// function of the pose time — plus the few passes that read the raw clock (edge chroma / scanline envelopes, a flash,
// the iris), whose values go into the key — so held poses repeat exactly and xedit/fastshutter.py draws each pose once.
// Answered only while this wrapper is the outermost one around the core's own frame (else the previous answer).
const SWRAP = XC.frame, _sfk = XC.frameKey;
if (typeof _sfk === 'function' && typeof XC.clock === 'function') {
  XC.frameKey = function (t) {
    if (XC.frame !== SWRAP || (XC.coreFrame && _frame !== XC.coreFrame)) return _sfk(t);
    t = Math.max(0, +t || 0);
    if (!active()) return XC.clock(t);
    const tq = stepT(t), raw = [], ch = inWin(SC.chroma, t), sc = inWin(SC.scans, t);
    raw.push(ch ? ch.px * envOf(ch, t) : 0, sc ? sc.amp * envOf(sc, t) : 0);
    for (const f of SC.flashes) raw.push(t >= f.t0 && t < f.t1 ? sg(t, f.t0, f.t1) : -1);
    for (const c of SC.iris) raw.push(t >= c.t0 - 1e-6 ? sg(t, c.t0, c.t1) : -1);
    return 'sc' + XC.clock(tq) + '|' + raw.join(',');
  };
  XC.frameKey.stepped = true;
}

// ── post passes on the visible canvas ────────────────────────────────────────────────────────────────────────────
let TMP = null, TX = null, SCP = null, CA_R = null, CA_B = null;
function tmp() { if (!TMP) { TMP = document.createElement('canvas'); TMP.width = W; TMP.height = H; TX = TMP.getContext('2d'); } return TX; }
function resetX(x) { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; }
function postFx(t, tq) {
  const X = visCtx(); if (!X) return;
  resetX(X);
  const ch = inWin(SC.chroma, t); if (ch) edgeChroma(X, ch.px * envOf(ch, t));
  for (const f of SC.flashes) if (t >= f.t0 && t < f.t1) { const p = sg(t, f.t0, f.t1); X.globalCompositeOperation = 'screen';
    X.fillStyle = rgba(f.color || '#FFF4DC', fin(f.a, 0.5) * (1 - EASE.outQuad(p))); X.fillRect(0, 0, W, H); resetX(X); }
  const sh = inWin(SC.shakes, tq); if (sh) shake(X, sh, tq);
  const sc = inWin(SC.scans, t); if (sc) scanlines(X, sc.amp * envOf(sc, t), sc.period);
  for (const c of SC.iris) if (t >= c.t0 - 1e-6) iris(X, c, t);
  resetX(X);
}
const envOf = (w, t) => { const f = fin(w.fade, 0); return f > 0 ? Math.min(sg(t, w.t0, w.t0 + f), 1 - sg(t, w.t1 - f, w.t1)) : 1; };
function shake(X, s, tq) {                              // a 2-3 frame impact shake (stamp, slam)
  const k = Math.floor(tq * FPS + 1e-3), a = s.amp * (1 - 0.5 * sg(tq, s.t0, s.t1));
  const dx = (hash(k, 11, 3) - 0.5) * 2 * a, dy = (hash(k, 12, 3) - 0.5) * 2 * a, x = tmp();
  resetX(x); x.globalCompositeOperation = 'copy'; x.drawImage(X.canvas, 0, 0);
  X.drawImage(TMP, dx - W * 0.012, dy - H * 0.012, W * 1.024, H * 1.024);
}
function scanlines(X, amp, per) {                       // createwadnan's 6 px vertical grille (overlay, ± amp levels)
  if (amp <= 0.001) return;
  if (!SCP) { const p = Math.max(2, Math.round(per || 6)), c = document.createElement('canvas'); c.width = p; c.height = 1; const cx = c.getContext('2d');
    const prof = [-14, -8, 2, 10, 6, -4];
    for (let i = 0; i < p; i++) { const v = Math.round(128 + prof[Math.floor(i * 6 / p)] * 2.1); cx.fillStyle = `rgb(${v},${v},${v})`; cx.fillRect(i, 0, 1, 1); }
    SCP = X.createPattern(c, 'repeat'); }
  X.globalCompositeOperation = 'overlay'; X.globalAlpha = cl(amp); X.fillStyle = SCP; X.fillRect(0, 0, W, H); resetX(X);
}
function edgeChroma(X, px) {                            // R scaled out, B in, outside a central ellipse (the cold-open lens)
  if (px < 0.2) return;
  if (!CA_R) { CA_R = document.createElement('canvas'); CA_R.width = W; CA_R.height = H; CA_B = document.createElement('canvas'); CA_B.width = W; CA_B.height = H; }
  const k = px / Math.hypot(W / 2, H / 2), r = CA_R.getContext('2d'), b = CA_B.getContext('2d');
  for (const [x, s, col] of [[r, 1 + k, '#FF0000'], [b, 1 - k, '#0000FF']]) {
    x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'copy'; x.globalAlpha = 1; x.fillStyle = '#000'; x.fillRect(0, 0, W, H);
    x.globalCompositeOperation = 'source-over'; x.drawImage(X.canvas, W * (1 - s) / 2, H * (1 - s) / 2, W * s, H * s);
    x.globalCompositeOperation = 'multiply'; x.fillStyle = col; x.fillRect(0, 0, W, H);
  }
  X.save(); X.beginPath(); X.rect(0, 0, W, H); X.ellipse(W / 2, H / 2, W * 0.36, H * 0.36, 0, 0, TAU, true); X.clip('evenodd');
  X.globalCompositeOperation = 'multiply'; X.fillStyle = '#00FF00'; X.fillRect(0, 0, W, H);
  X.globalCompositeOperation = 'lighter'; X.drawImage(CA_R, 0, 0); X.drawImage(CA_B, 0, 0); X.restore(); resetX(X);
}
function iris(X, c, t) {                                // the closing vignette: a soft black ring shrinking to the centre
  const p = EASE[c.ease || 'inOutSine'](sg(t, c.t0, c.t1));
  const R0 = Math.hypot(W, H) * 0.62, r = mix(R0, fin(c.r1, 0), p), f = fin(c.feather, 0.42) * Math.hypot(W, H) * 0.5;
  if (p <= 0) return;
  const cx = fin(c.cx, 0.5) * W, cy = fin(c.cy, 0.5) * H, g = X.createRadialGradient(cx, cy, Math.max(0, r - f), cx, cy, Math.max(1, r));
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(0,0,0,${cl(fin(c.amt, 1) * Math.min(1, p * 3)).toFixed(4)})`);
  X.fillStyle = g; X.fillRect(0, 0, W, H);
  const outer = cl((p - 0.86) / 0.14); if (outer > 0) { X.fillStyle = `rgba(0,0,0,${outer.toFixed(4)})`; X.fillRect(0, 0, W, H); }
}

// ── small helpers ────────────────────────────────────────────────────────────────────────────────────────────────
function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }
let _mx = null;
function mctx() { if (!_mx) _mx = canvas(8, 8).getContext('2d'); return _mx; }
const fontCss = (font, weight, size, style) => `${style || 'normal'} ${weight || 400} ${size}px "${font}", "EB Garamond", Georgia, serif`;
function textW(s, font, weight, size, track, style) { const x = mctx(); x.font = fontCss(font, weight, size, style); x.letterSpacing = `${track || 0}px`; const w = x.measureText(String(s)).width; x.letterSpacing = '0px'; return w; }
function speck(x, w, h, n, col, a0, a1, seed, sz) { const r = U.rng(seed); for (let i = 0; i < n; i++) { x.fillStyle = rgba(col, mix(a0, a1, r())); const s = sz * (0.4 + r()); x.fillRect(r() * w, r() * h, s, s); } }
function vnoise(n, seed, scale) {
  const r = U.rng(seed), knots = []; for (let i = 0; i < n / scale + 3; i++) knots.push(r() * 2 - 1);
  const out = new Float32Array(n); for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), q = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = knots[k] * (1 - q) + knots[k + 1] * q; }
  return out;
}
function tornRect(w, h, amp, seed, step = 3) {          // a torn rectangle outline (box px), edges displaced inward only
  const pts = [], sides = [[0, 0, w, 0], [w, 0, w, h], [w, h, 0, h], [0, h, 0, 0]];
  sides.forEach(([x0, y0, x1, y1], si) => {
    const L = Math.hypot(x1 - x0, y1 - y0), n = Math.max(2, Math.ceil(L / step)), a = vnoise(n + 2, seed * 31 + si, 4), b = vnoise(n + 2, seed * 57 + si, 1.3);
    const nx = (y1 - y0) / L, ny = -(x1 - x0) / L;                     // inward normal for a clockwise box
    for (let i = 0; i < n; i++) { const f = i / n, d = amp * (0.5 + 0.36 * a[i] + 0.16 * b[i]); pts.push([x0 + (x1 - x0) * f - nx * d, y0 + (y1 - y0) * f - ny * d]); }
  });
  return pts;
}
function polyPath(x, pts, k = 1) { x.beginPath(); pts.forEach((p, i) => i ? x.lineTo(p[0] * k, p[1] * k) : x.moveTo(p[0] * k, p[1] * k)); x.closePath(); }
function paperFill(x, pw, ph, col, k, seed, noise = 0.05) {
  x.fillStyle = col; x.fillRect(0, 0, pw, ph);
  const r = U.rng(seed);
  for (let i = 0; i < 12; i++) { const X = r() * pw, Y = r() * ph, R = (80 + r() * 320) * k, g = x.createRadialGradient(X, Y, 0, X, Y, R);
    g.addColorStop(0, rgba(r() < 0.5 ? '#000000' : '#FFFFFF', 0.03 + r() * 0.03)); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(X - R, Y - R, 2 * R, 2 * R); }
  speck(x, pw, ph, pw * ph / 30, '#FFFFFF', 0, noise, seed + 1, 1.5 * k);
  speck(x, pw, ph, pw * ph / 30, '#000000', 0, noise * 1.3, seed + 2, 1.5 * k);
}

// ── generators ───────────────────────────────────────────────────────────────────────────────────────────────────
// sc_silhouette: the unknown man — a flat card (crimson or paper) with a black head-and-shoulders silhouette;
// variant 'officer' adds a peaked cap and a uniform collar (the invented Major).
GEN.sc_silhouette = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), w = pw, h = ph, k = pw / fin(p.w, 600);
  const base = p.color || COL.crimson, g = x.createRadialGradient(w * 0.42, h * 0.3, 0, w * 0.5, h * 0.5, Math.max(w, h) * 0.8);
  g.addColorStop(0, colStr(mixCol(base, '#FFFFFF', 0.10))); g.addColorStop(0.6, base); g.addColorStop(1, colStr(mixCol(base, '#000000', 0.35)));
  x.fillStyle = g; x.fillRect(0, 0, w, h);
  speck(x, w, h, w * h / 40, '#000000', 0, 0.10, 3, 1.6 * k); speck(x, w, h, w * h / 60, '#FFFFFF', 0, 0.05, 4, 1.4 * k);
  const ink = p.ink || '#050505', cx = w * 0.5;
  x.fillStyle = ink; x.beginPath();                      // shoulders + neck
  x.moveTo(w * -0.02, h * 1.02); x.lineTo(w * -0.02, h * 0.93);
  x.bezierCurveTo(w * 0.02, h * 0.80, w * 0.16, h * 0.75, w * 0.33, h * 0.715);
  x.bezierCurveTo(w * 0.40, h * 0.70, w * 0.415, h * 0.66, w * 0.42, h * 0.60);
  x.lineTo(w * 0.58, h * 0.60);
  x.bezierCurveTo(w * 0.585, h * 0.66, w * 0.60, h * 0.70, w * 0.67, h * 0.715);
  x.bezierCurveTo(w * 0.84, h * 0.75, w * 0.98, h * 0.80, w * 1.02, h * 0.93); x.lineTo(w * 1.02, h * 1.02); x.closePath(); x.fill();
  x.beginPath(); x.ellipse(cx, h * 0.415, w * 0.152, h * 0.19, 0, 0, TAU); x.fill();            // head
  x.beginPath(); x.ellipse(cx - w * 0.148, h * 0.44, w * 0.025, h * 0.045, 0.2, 0, TAU); x.ellipse(cx + w * 0.148, h * 0.44, w * 0.025, h * 0.045, -0.2, 0, TAU); x.fill();   // ears
  if (p.variant === 'officer') {
    x.beginPath(); x.moveTo(cx - w * 0.20, h * 0.30); x.bezierCurveTo(cx - w * 0.22, h * 0.17, cx + w * 0.22, h * 0.17, cx + w * 0.20, h * 0.30);
    x.lineTo(cx + w * 0.17, h * 0.33); x.lineTo(cx - w * 0.17, h * 0.33); x.closePath(); x.fill();                              // cap crown
    x.beginPath(); x.ellipse(cx, h * 0.335, w * 0.18, h * 0.03, 0, 0, TAU); x.fill();                                         // visor
    x.fillStyle = rgba(p.trim || '#B8975A', 0.9); x.fillRect(cx - w * 0.17, h * 0.300, w * 0.34, h * 0.012);                 // band
    x.beginPath(); x.arc(cx, h * 0.255, w * 0.022, 0, TAU); x.fill();                                                          // badge
    x.fillStyle = rgba(p.trim || '#B8975A', 0.55);                                                                              // collar / lapels
    x.beginPath(); x.moveTo(w * 0.42, h * 0.62); x.lineTo(w * 0.36, h * 0.74); x.lineTo(w * 0.47, h * 0.80); x.closePath(); x.fill();
    x.beginPath(); x.moveTo(w * 0.58, h * 0.62); x.lineTo(w * 0.64, h * 0.74); x.lineTo(w * 0.53, h * 0.80); x.closePath(); x.fill();
  }
  if (p.frame !== false) { x.strokeStyle = 'rgba(0,0,0,0.35)'; x.lineWidth = 2 * k; x.strokeRect(k, k, w - 2 * k, h - 2 * k); }
  return c;
};
// sc_page: a big flat page — charcoal (the investigation page) or rust paper (the org-chart board) or desk ink
GEN.sc_page = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W);
  const col = p.color || COL.ink;
  paperFill(x, pw, ph, col, k, fin(p.seed, 5), fin(p.noise, 0.06));
  if (p.fibres !== false) { const r = U.rng(p.seed || 'fib'); x.lineWidth = 0.8 * k;
    for (let i = 0; i < 420; i++) { const X = r() * pw, Y = r() * ph, a = r() * TAU, l = (6 + r() * 30) * k;
      x.strokeStyle = rgba(r() < 0.6 ? '#FFFFFF' : '#000000', 0.025 + r() * 0.04); x.beginPath(); x.moveTo(X, Y); x.quadraticCurveTo(X + Math.cos(a + 0.6) * l / 2, Y + Math.sin(a + 0.6) * l / 2, X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke(); } }
  if (p.mottle) { const r = U.rng((p.seed || 1) + 'm');
    for (let i = 0; i < 60; i++) { const X = r() * pw, Y = r() * ph, R = (40 + r() * 220) * k, g = x.createRadialGradient(X, Y, 0, X, Y, R);
      g.addColorStop(0, rgba(r() < 0.6 ? '#1A0A06' : '#7A4A30', 0.10 + r() * 0.14)); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(X - R, Y - R, 2 * R, 2 * R); } }
  const v = x.createRadialGradient(pw / 2, ph / 2, Math.min(pw, ph) * 0.25, pw / 2, ph / 2, Math.max(pw, ph) * 0.72);
  v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, rgba('#000000', fin(p.vig, 0.45))); x.fillStyle = v; x.fillRect(0, 0, pw, ph);
  return c;
};
// sc_note: a torn paper slip with a typed word (Courier Prime bold caps), optional red underline stroke
GEN.sc_note = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), w = fin(p.w, 400), h = fin(p.h, 120), k = pw / w;
  const pts = tornRect(w, h, fin(p.amp, 5), fin(p.seed, 3));
  x.save(); polyPath(x, pts, k); x.clip(); paperFill(x, pw, ph, p.paper || '#DCD3C0', k, fin(p.seed, 3) + 7, 0.05);
  const g = x.createLinearGradient(0, 0, pw, ph); g.addColorStop(0, 'rgba(255,255,255,0.08)'); g.addColorStop(1, 'rgba(0,0,0,0.16)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  x.restore();
  x.save(); polyPath(x, pts, k); x.clip(); x.lineJoin = 'round'; x.strokeStyle = 'rgba(255,252,240,0.85)'; x.lineWidth = 2.6 * k; polyPath(x, pts, k); x.stroke(); x.restore();
  const size = fin(p.size, h * 0.42), font = p.font || 'Courier Prime', weight = fin(p.weight, 700);
  x.fillStyle = p.ink || '#1A1716'; x.font = fontCss(font, weight, size * k); x.letterSpacing = `${size * 0.06 * k}px`; x.textBaseline = 'middle'; x.textAlign = 'center';
  x.fillText(String(p.text || '').toUpperCase(), pw / 2, ph * 0.52, pw * 0.9); x.letterSpacing = '0px';
  return c;
};
// sc_board: a perspective checkerboard floor with map shapes projected onto it (the Mediterranean as a chessboard)
//   p.shapes = [{pts: [[lon, lat]…], role}] ; p.view = {lon0, lon1, lat0 (near), lat1 (far)}; p.roles = {role: colour}
//   floor: near = 1 (bottom of the texture), far = p.far; x spans ±p.half of the texture width at the near edge.
function boardProj(p, pw, ph) {
  const near = 1, far = fin(p.far, 3.2), half = fin(p.half, 0.62), v = p.view || { lon0: -8, lon1: 34, lat0: 30, lat1: 46 };
  const yOf = d => ph * (1 / d - 1 / far) / (1 / near - 1 / far);
  return (lon, lat) => { const fx = (lon - (v.lon0 + v.lon1) / 2) / ((v.lon1 - v.lon0) / 2), fz = (lat - v.lat0) / (v.lat1 - v.lat0);
    const d = mix(near, far, cl(fz, -0.2, 1.2)); return [pw / 2 + fx * half * pw * near / d, yOf(d)]; };
}
GEN.sc_board = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W);
  const ca = p.c_a || '#6E0710', cb = p.c_b || '#3D0306', far = fin(p.far, 3.2), near = 1, cols = fin(p.cols, 16), rows = fin(p.rows, 10), half = fin(p.half_board, 1.1);
  const yOf = d => ph * (1 / d - 1 / far) / (1 / near - 1 / far);
  x.fillStyle = cb; x.fillRect(0, 0, pw, ph);
  for (let j = 0; j < rows; j++) { const d0 = mix(far, near, j / rows), d1 = mix(far, near, (j + 1) / rows), y0 = yOf(d0), y1 = yOf(d1);
    for (let i = -cols; i < cols; i++) { if (((i + j) % 2 + 2) % 2) continue; const X0 = i / cols * half, X1 = (i + 1) / cols * half, px = (X, d) => pw / 2 + X * pw * near / d;
      x.beginPath(); x.moveTo(px(X0, d0), y0); x.lineTo(px(X1, d0), y0); x.lineTo(px(X1, d1), y1); x.lineTo(px(X0, d1), y1); x.closePath(); x.fillStyle = ca; x.fill(); } }
  speck(x, pw, ph, pw * ph / 40, '#000000', 0, 0.12, 9, 1.6 * k);
  const P = boardProj(p, pw, ph), roles = p.roles || {};
  const shapes = (p.shapes || []).filter(s => !p.only || p.only.includes(s.role));
  for (const pass of ['offset', 'fill']) for (const s of shapes) {
    const col = roles[s.role] || roles.land || '#2C2A33', pts = s.pts.map(q => P(q[0], q[1]));
    if (pass === 'offset') { if (s.role === 'neighbour' || p.offset === false) continue; x.save(); x.translate(3 * k, 3 * k); polyPath(x, pts); x.fillStyle = rgba('#0A0A0A', 0.55); x.fill(); x.restore(); continue; }
    x.save(); polyPath(x, pts); x.clip(); paperFill(x, pw, ph, col, k, 5 + (s.seed || 0), 0.06); x.restore();
    x.lineJoin = 'round'; x.strokeStyle = rgba(colStr(mixCol(col, '#FFFFFF', 0.4)), 0.65); x.lineWidth = 1.4 * k; polyPath(x, pts); x.stroke();
  }
  const g = x.createLinearGradient(0, 0, 0, ph); g.addColorStop(0, 'rgba(10,0,2,0.70)'); g.addColorStop(0.25, 'rgba(10,0,2,0.25)'); g.addColorStop(0.6, 'rgba(10,0,2,0.0)'); g.addColorStop(1, 'rgba(10,0,2,0.22)');
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  return c;
};
// sc_shape: one map region (lon/lat polygon projected like sc_board) as a torn Klein-blue paper cut-out (its own layer,
// so it can slap in / be tinted); same canvas size as the board so it registers exactly
GEN.sc_shape = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W), P = boardProj(p, pw, ph), col = p.color || '#0A14B8';
  for (const s of p.shapes || []) { const pts = s.pts.map(q => P(q[0], q[1]));
    x.save(); x.translate(3 * k, 3.5 * k); polyPath(x, pts); x.fillStyle = rgba('#0A0A0A', 0.6); x.fill(); x.restore();
    x.save(); polyPath(x, pts); x.clip(); paperFill(x, pw, ph, col, k, 31, 0.07); x.restore();
    x.lineJoin = 'round'; x.strokeStyle = rgba(colStr(mixCol(col, '#FFFFFF', 0.45)), 0.85); x.lineWidth = 1.8 * k; polyPath(x, pts); x.stroke(); }
  return c;
};

// ════ skills ════════════════════════════════════════════════════════════════════════════════════════════════════
// Position conventions: `wpos: [x, y]` = world px at depth z (with the camera at rest — x 0, y 0, zoom 1 — this is
// screen px minus the frame centre), `pos: [u, v]` + `pos_t` = screen fractions at that time (the engine's `at`).
function place(L, n, dx = 0, dy = 0) {
  if (Array.isArray(n.wpos)) { L.x = n.wpos[0] + dx; L.y = n.wpos[1] + dy; }
  else { L.at = n.pos || [0.5, 0.5]; L.at_t = fin(n.pos_t, n.t); if (dx || dy) L.shift = [dx, dy]; }
  return L;
}
const flickerOn = (t, a = [0.6, 0.15, 1]) => [[t - 1e-3, 0], [t, a[0], 'hold'], [t + 1 / 30, a[1], 'hold'], [t + 2 / 30, a[2], 'hold']];
function flickerOff(keys, t, dur = 0.2) { const n = Math.max(2, Math.round(dur * 30)), r = U.rng(Math.round(t * 1000));
  for (let i = 1; i <= n; i++) keys.push([t + i / 30, i === n ? 0 : (i % 2 ? 0.15 + r() * 0.2 : 0.7 - i / n * 0.4), 'hold']); return keys; }

// ── 1. the look windows (all pure functions of t) ────────────────────────────────────────────────────────────────
SK.sc_step_window = {
  family: 'grade', dur: 5, inputs: ['composition'],
  doc: 'Inside [t, t+dur] the whole frame (camera, typing, grain) updates only `fps` times a second — the createwadnan on-twos look for one section, smooth everywhere else.',
  params: { fps: 12 }, example: { skill: 'sc_step_window', t: 2, dur: 6 },
  expand(n) { SC.steps.push({ t0: n.t, t1: n.t + n.dur, fps: cl(fin(n.fps, 12), 4, 30) }); return {}; },
};
SK.sc_scanlines = {
  family: 'atmosphere', dur: 5, inputs: ['composition'],
  doc: '6 px vertical CRT/aperture-grille lines over the frame (overlay), only inside the window — the INTEL / GAMBIT texture.',
  params: { amp: 0.6, period: 6, fade: 0.2 }, example: { skill: 'sc_scanlines', t: 0, dur: 8 },
  expand(n) { SC.scans.push({ t0: n.t, t1: n.t + n.dur, amp: fin(n.amp, 0.6), period: fin(n.period, 6), fade: fin(n.fade, 0.2) }); return {}; },
};
SK.sc_chroma = {
  family: 'atmosphere', dur: 5, inputs: ['composition'],
  doc: 'Lateral chromatic fringe growing toward the frame edges (R out, B in) inside the window — the cold-open lens.',
  params: { px: 2.6, fade: 0.3 }, example: { skill: 'sc_chroma', t: 0, dur: 6 },
  expand(n) { SC.chroma.push({ t0: n.t, t1: n.t + n.dur, px: fin(n.px, 2.6), fade: fin(n.fade, 0.3) }); return {}; },
};
SK.sc_shake = {
  family: 'action', dur: 0.1, inputs: ['impact'],
  doc: 'A 2-3 frame impact shake of the whole frame (stamp, slam).',
  params: { amp: 10 }, example: { skill: 'sc_shake', t: 3, dur: 0.1 },
  expand(n) { SC.shakes.push({ t0: n.t, t1: n.t + n.dur, amp: fin(n.amp, 10) }); return {}; },
};
SK.sc_flash = {
  family: 'action', dur: 0.2, inputs: ['impact'],
  doc: 'A short warm screen flash that decays (a slam, a camera flash).',
  params: { a: 0.45, color: '#FFF4DC' }, example: { skill: 'sc_flash', t: 3, dur: 0.2 },
  expand(n) { SC.flashes.push({ t0: n.t, t1: n.t + n.dur, a: fin(n.a, 0.45), color: n.color }); return {}; },
};
SK.sc_iris = {
  family: 'transition', dur: 3, inputs: ['composition'],
  doc: 'The vignette closes: a soft black ring shrinks to the centre until the frame is black (the last note).',
  params: { r1: 0, feather: 0.42, ease: 'inOutSine', cx: 0.5, cy: 0.5, amt: 1 }, example: { skill: 'sc_iris', t: 4, dur: 3 },
  expand(n) { SC.iris.push({ t0: n.t, t1: n.t + n.dur, r1: n.r1, feather: n.feather, ease: n.ease, cx: n.cx, cy: n.cy, amt: n.amt }); return {}; },
};

SK.sc_camera = {
  family: 'camera', dur: 0, inputs: [],
  doc: 'Absolute camera keys and moves for a hand-built world ({t, x, y, zoom, d, rot, sx, sy, ease} keys; {t, dur, …} moves) — a later node wins over earlier ones inside its span.',
  params: { keys: [] }, example: { skill: 'sc_camera', t: 0, keys: [{ t: 0, x: 0, y: 0, zoom: 1, d: 0, ease: 'hold' }] },
  expand(n) { return { camera: clone(n.keys) }; },
};
SK.sc_cut = {
  family: 'transition', dur: 0, inputs: ['composition'],
  doc: 'A hard cut: every layer alive at t ends there (the next world starts at t); tags in keep_tags survive.',
  params: { keep_tags: [] }, example: { skill: 'sc_cut', t: 5 },
  expand(n, E) { E.endAll(n.t - 0.002, 0, L => (n.keep_tags || []).some(k => L.tags.includes(k))); return {}; },
};

SK.sc_end = {
  family: 'transition', dur: 0.4, inputs: ['layer ids / tags'],
  doc: 'Ends chosen layers (ids or tags) at t + dur with a fade of dur — a card leaves, a tag goes.',
  params: { ids: [], tags: [] }, example: { skill: 'sc_end', t: 2, dur: 0.4, tags: ['card'] },
  expand(n, E) { const t1 = n.t + n.dur;
    for (const L of E.find(null, n.t)) if ((n.ids || []).some(i => L.id === i || L.id.startsWith(i + '_')) || (n.tags || []).some(k => L.tags.includes(k))) E.end(L, t1, n.dur);
    return {}; },
};
// ── 2. the unknown man: crimson silhouette card (r11) ────────────────────────────────────────────────────────────
SK.sc_silhouette_card = {
  family: 'person', dur: 6, inputs: ['none (no photo of the person exists)'],
  doc: 'The unknown man: a flat crimson square with a black head-and-shoulders silhouette SLAMS in at full opacity (no fade); variant officer = cream card with a peaked-cap silhouette (the invented officer).',
  params: { wpos: null, pos: [0.375, 0.444], w: 470, h: 540, z: 1, color: '#8A1A22', variant: null, slam: true, shadow: 0.5, order: 0 },
  example: { skill: 'sc_silhouette_card', t: 0.07, dur: 6 },
  expand(n, E) {
    const L = place({ id: n.id, kind: 'procedural', gen: 'sc_silhouette', w: n.w, h: n.h, z: n.z, color: n.color, variant: n.variant, trim: n.trim,
      anchor: [0.5, 0.5], in: n.t, out: n.t + n.dur, dof: false, order: n.order, tags: ['card', 'subject', 'sc_card'],
      shadow: n.shadow ? { blur: 16, dx: 0, dy: 8, alpha: n.shadow } : undefined, keys: n.keys || {} }, n);
    if (!n.slam) L.fade_in = 0.25;
    return { layers: [L], sfx: n.slam ? [{ t: n.t, sound: 'sub_boom', db: -9 }] : [] };
  },
};

// ── 3. neon: the investigator's hand (loop + handwriting), r11 ───────────────────────────────────────────────────
function loopPts(rx, ry, turns, a0, seed, wob) {          // an irregular hand-drawn loop, box px centred on (rx·1.35, ry·1.35)
  const r = U.rng(seed), n = Math.max(40, Math.round(turns * 90)), pts = [], cx = rx * 1.35, cy = ry * 1.35;
  const k1 = r() * TAU, k2 = r() * TAU, w = fin(wob, 0.07);
  for (let i = 0; i <= n; i++) { const f = i / n, a = a0 + f * turns * TAU;
    const rr = 1 + w * Math.sin(a * 2 + k1) + w * 0.6 * Math.sin(a * 3 + k2) + 0.05 * f;
    pts.push([cx + Math.cos(a) * rx * rr, cy + Math.sin(a) * ry * rr]); }
  return { pts, w: cx * 2, h: cy * 2 };
}
const NEON = [[30, '#B6870E', 0.12], [16, '#D8D215', 0.22], [7.5, '#E7E324', 0.55], [3.2, '#FBF8B4', 1]];   // [lw, colour, alpha]
function neonStack(id, base, n, opKeys, kinds) {          // 4 stacked strokes: amber halo → yellow core (additive)
  return NEON.map(([lw, col, a], i) => Object.assign(clone(base), { id: `${id}_n${i}`, stroke: col, lw: lw * fin(n.thick, 1), op: a * fin(n.alpha, 1),
    blend: i < 3 ? 'lighter' : 'source-over', keys: { op: clone(opKeys) }, order: fin(n.order, 3) + i * 0.001, dof: false, tags: ['fx', 'neon'].concat(kinds || []) }));
}
SK.sc_neon_loop = {
  family: 'annotation', dur: 0.65, inputs: ['a point to circle (a head, a photo area)'],
  doc: 'The investigator\'s hand: one irregular neon-yellow loop is drawn around a head (trim path, ease-in-out, amber glow, additive), flickers on returns and powers down before the cut.',
  params: { wpos: null, rx: 120, ry: 140, turns: 1.08, a0: -1.75, z: 1, seed: 7, wob: 0.07, thick: 1, flicker_at: [], off_at: null, off_dur: 0.2, until: null, ease: 'inOutSine', alpha: 1, order: 3 },
  example: { skill: 'sc_neon_loop', t: 0.6, dur: 0.65 },
  expand(n, E) {
    const g = loopPts(n.rx, n.ry, n.turns, n.a0, n.seed, n.wob), out = n.until != null ? +n.until : (n.off_at != null ? +n.off_at + n.off_dur + 0.05 : undefined);
    const op = [[n.t - 1e-3, 1]]; for (const f of n.flicker_at || []) op.push([f, 0.2, 'hold'], [f + 1 / 30, 1, 'hold'], [f + 2 / 30, 0.35, 'hold'], [f + 3 / 30, 1, 'hold']);
    if (n.off_at != null) flickerOff(op, +n.off_at, n.off_dur);
    const base = place({ kind: 'path', pts: g.pts, w: g.w, h: g.h, anchor: [0.5, 0.5], z: n.z, in: n.t, out, draw: { t0: n.t, dur: n.dur, ease: n.ease }, cap: 'round' }, n);
    if (n.style === 'marker') return { layers: [Object.assign(base, { id: n.id, stroke: n.color || '#B3121E', lw: 9 * fin(n.thick, 1), marker: true, rough: 0.6, dof: false,
      keys: { op: op }, order: fin(n.order, 3), tags: ['fx', 'marker'] })], sfx: [{ t: n.t, sound: 'marker', db: -14 }] };
    return { layers: neonStack(n.id, base, n, op), sfx: [{ t: n.t, sound: 'marker', db: -16 }, { t: n.t, sound: 'neon_buzz', db: -24, dur: n.dur }] };
  },
};
SK.sc_neon_text = {
  family: 'annotation', dur: 1, inputs: ['text:label (a name, 1-3 words)'],
  doc: 'Neon handwriting (Caveat): the letters power on in RANDOM order, each with a 2-3 step flicker, yellow core + amber glow, additive; flickers on returns, powers down before the cut.',
  params: { text: 'the killer', wpos: null, size: 92, z: 1, rot: -4, per: 0.06, font: 'Caveat', weight: 700, color: '#FBF8B4', glow: '#C9A10E', glow_px: 16,
    flicker_at: [], off_at: null, off_dur: 0.2, until: null, order: 3.1, seed: 5 },
  example: { skill: 'sc_neon_text', t: 0.8, text: 'the killer' },
  expand(n, E) {
    const s = String(n.text), r = U.rng(n.seed || s), glyphs = [];
    let x = 0; const adv = ch => textW(ch, n.font, n.weight, n.size, 0);
    for (let i = 0; i < s.length; i++) { const ch = s[i]; if (ch !== ' ') glyphs.push({ ch, x }); x += textW(s.slice(0, i + 1), n.font, n.weight, n.size, 0) - x; }
    const total = x, order = glyphs.map((g, i) => [r(), i]).sort((a, b) => a[0] - b[0]).map(q => q[1]);
    const rank = new Array(glyphs.length); order.forEach((gi, k) => { rank[gi] = k; });
    const out = n.until != null ? +n.until : (n.off_at != null ? +n.off_at + n.off_dur + 0.05 : undefined), c = Math.cos(n.rot * DEG), sn = Math.sin(n.rot * DEG);
    const layers = glyphs.map((g, i) => {
      const ts = n.t + rank[i] * n.per, op = flickerOn(ts, [0.65, 0.12, 1]);
      for (const f of n.flicker_at || []) op.push([f + (i % 3) / 30, 0.15, 'hold'], [f + (i % 3 + 1) / 30, 1, 'hold']);
      if (n.off_at != null) flickerOff(op, +n.off_at + (i % 4) / 60, n.off_dur);
      const lx = g.x - total / 2, dx = lx * c, dy = lx * sn;
      return place({ id: `${n.id}_g${i}`, kind: 'text', text: g.ch, font: n.font, weight: n.weight, size: n.size, color: n.color,
        glow: { color: n.glow, px: n.glow_px, alpha: 0.95 }, anchor: [0, 0.6], rot: n.rot, z: n.z, in: ts - 1e-3, out, blend: 'lighter',
        keys: { op }, dof: false, order: n.order, tags: ['fx', 'neon', 'text'] }, n, dx, dy);
    });
    const sfx = [{ t: n.t, sound: 'neon_buzz', db: -22, dur: glyphs.length * n.per + 0.2 }];
    return { layers, sfx };
  },
};

// ── 4. typed facts + torn notes (r11 page texture, r10 fact blocks) ─────────────────────────────────────────────
SK.sc_type_lines = {
  family: 'text', dur: 3, inputs: ['text:lines (real facts)'],
  doc: 'Typewriter fact lines (Courier Prime) type on at ~40 chars/s, one line after another, warm grey on the page; optional defocus for background blocks.',
  params: { lines: ['Line one.'], wpos: null, size: 30, color: '#9A918A', cps: 40, gap: 1.45, z: 1, blur: 0, font: 'Courier Prime', weight: 400, align: 'left',
    order: 1, cursor: true, glow: 0, until: null, shadow: 0 },
  example: { skill: 'sc_type_lines', t: 0.1, lines: ['bank robbery in Australia', 'On 14 September 1828'] },
  expand(n, E) {
    const layers = []; let t = n.t;
    n.lines.forEach((s, i) => {
      const per = 1 / n.cps, nG = String(s).replace(/\s/g, '').length;
      const L = place({ id: `${n.id}_l${i}`, kind: 'text', text: s, font: n.font, weight: n.weight, size: n.size, color: n.color, align: n.align, anchor: [n.align === 'center' ? 0.5 : 0, 0],
        z: n.z, in: t - 1e-3, out: n.until != null ? +n.until : undefined, blur: n.blur, dof: false, order: n.order, tags: ['text', 'typed'],
        glow: n.glow ? { color: n.color, px: 10, alpha: n.glow } : undefined, shadow: n.shadow ? { alpha: n.shadow, blur: 6, dy: 2 } : undefined,
        reveal: { mode: 'typewriter', t0: t, per, cursor: n.cursor && i === n.lines.length - 1 } }, n, 0, i * n.size * n.gap);
      layers.push(L); t += nG * per + 0.12;
    });
    return { layers, sfx: [{ t: n.t, sound: 'typing', db: -21, dur: +(t - n.t).toFixed(2) }] };
  },
};
SK.sc_note_slap = {
  family: 'document', dur: 3, inputs: ['text:one word'],
  doc: 'A torn paper slip with one typed word SLAPS onto the page (scale 1.3 → 1 in 2 steps, a small rotation, a hard shadow); optional red marker underline drawn under it.',
  params: { text: 'HOMELESS', wpos: null, w: 330, h: 92, rot: -5, z: 1, paper: '#DCD3C0', underline: false, under_at: 0.25, seed: 3, order: 2, until: null },
  example: { skill: 'sc_note_slap', t: 1, text: 'HOMELESS' },
  expand(n, E) {
    const t = n.t, out = n.until != null ? +n.until : undefined;
    const L = place({ id: n.id, kind: 'procedural', gen: 'sc_note', text: n.text, w: n.w, h: n.h, paper: n.paper, seed: n.seed, rot: n.rot, z: n.z, anchor: [0.5, 0.5],
      in: t - 1e-3, out, dof: false, order: n.order, tags: ['doc', 'note'], shadow: { blur: 6, dx: 6, dy: 9, alpha: 0.55 },
      keys: { scale: [[t, 1.32], [t + 0.12, 1, 'outCubic']], op: [[t, 0.25], [t + 0.05, 1]], rot: [[t, n.rot > 0 ? 7 : -7], [t + 0.15, 0, 'outCubic']] } }, n);
    const layers = [L], sfx = [{ t, sound: 'paper_slap', db: -13 }];
    if (n.underline) { const tu = t + n.under_at, w = n.w * 0.82;
      layers.push(place({ id: n.id + '_ul', kind: 'path', pts: [[0, 6], [w * 0.3, 2], [w * 0.62, 7], [w, 3]], w, h: 10, anchor: [0.5, 0.5], stroke: '#B3121E', lw: 7, rough: 1,
        z: n.z, rot: n.rot, in: tu, out, draw: { t0: tu, dur: 0.28, ease: 'inOutSine' }, dof: false, order: n.order + 0.01, tags: ['fx'] }, n, 0, n.h * 0.5));
      sfx.push({ t: tu, sound: 'marker', db: -15 }); }
    return { layers, sfx };
  },
};

// ── 5. the rising-edge card swap (COBRA swap_wipe for flat cards) ────────────────────────────────────────────────
SK.sc_card_swap = {
  family: 'transition', dur: 0.45, inputs: ['the old card layer(s) (tag)', 'the new card layer spec'],
  doc: 'A glowing horizontal edge rises through the frame; below it the new card (same place) has replaced the old one — the unknown man becomes Major Martin.',
  params: { old_tag: 'sc_card', layer: null, feather: 6, edge: 0.7, ease: 'smooth', dir: 'up', sfx: true, clear_tags: [], clear_fade: 0.3 },
  example: { skill: 'sc_card_swap', t: 6.9, layer: { kind: 'procedural', gen: 'sc_silhouette', variant: 'officer', w: 470, h: 540, x: -240, y: -60 } },
  expand(n, E) {
    const t = n.t, d = n.dur, olds = E.find(n.old_tag, t), layers = [];
    const m = { type: 'wipe', dir: n.dir, t0: t, dur: d, ease: n.ease, feather: n.feather };
    if (n.layer) { const B = Object.assign({ id: n.id + '_b', in: t, dof: false }, clone(n.layer));
      B.mask = Object.assign({}, m, { edge: n.edge ? { alpha: n.edge, px: 3, glow: 34, color: '#FFE7A8' } : undefined }); layers.push(B); }
    for (const L of olds) { if (!L.mask) L.mask = Object.assign({}, m, { invert: true }); E.end(L, t + d + 0.02); }
    for (const tg of n.clear_tags || []) for (const L of E.find(tg, t)) if (!olds.includes(L)) E.end(L, t + d + n.clear_fade, n.clear_fade);
    return { layers, sfx: n.sfx ? [{ t, sound: 'swoosh', db: -12 }, { t: +(t + d).toFixed(3), sound: 'low_hit', db: -11 }] : [] };
  },
};

// ── 6. light accents: a glint on metal, ripple rings on water ────────────────────────────────────────────────────
SK.sc_glint = {
  family: 'fx', dur: 0.6, inputs: ['a point on the set (screen fraction at t, or world)'],
  doc: 'A brief anamorphic glint + star sparkle on a metal detail (the briefcase chain on "secrets").',
  params: { wpos: null, pos: [0.5, 0.5], z: 1, w: 520, h: 46, color: '#FFE9C4', alpha: 0.95, order: 0.46 },
  example: { skill: 'sc_glint', t: 2.0, pos: [0.7, 0.6] },
  expand(n, E) {
    const t = n.t, d = n.dur, bell = [[t, 0], [t + d * 0.35, 1, 'outQuad'], [t + d, 0, 'inQuad']];
    const a = place({ id: n.id + '_s', kind: 'streak', w: n.w, h: n.h, color: n.color, alpha: n.alpha, z: n.z, in: t, out: t + d, dof: false, order: n.order, keys: { op: clone(bell) }, tags: ['fx'] }, n);
    const b = place({ id: n.id + '_v', kind: 'streak', w: n.w * 0.32, h: n.h * 0.8, rot: 90, color: n.color, alpha: n.alpha * 0.7, z: n.z, in: t, out: t + d, dof: false, order: n.order, keys: { op: clone(bell) }, tags: ['fx'] }, n);
    const c = place({ id: n.id + '_l', kind: 'leak', r: n.h * 2.2, color: '#FFD8A0', alpha: 0.5, squash: 1, z: n.z, in: t, out: t + d, order: n.order, keys: { op: clone(bell) }, tags: ['fx'] }, n);
    return { layers: [a, b, c], sfx: [{ t: t + d * 0.25, sound: 'shimmer', db: -17 }] };
  },
};
SK.sc_ripple = {
  family: 'fx', dur: 2.2, inputs: ['a point on the water (screen fraction at t)'],
  doc: 'Something slips into dark water: a small splash and concentric moonlit ripple rings spread and fade (flattened ellipses in perspective).',
  params: { pos: [0.5, 0.7], wpos: null, z: 1, n: 4, r0: 12, r1: 260, squash: 0.22, stagger: 0.28, color: '#F3DDB0', lw: 3, order: 0.55 },
  example: { skill: 'sc_ripple', t: 1, pos: [0.52, 0.72] },
  expand(n, E) {
    const layers = [];
    for (let i = 0; i < n.n; i++) { const ts = n.t + i * n.stagger, te = ts + n.dur, R1 = n.r1 * (1 - i * 0.12);
      layers.push(place({ id: `${n.id}_r${i}`, kind: 'circle', w: R1 * 2, h: R1 * 2 * n.squash, stroke: n.color, lw: n.lw * (1 - i * 0.15), anchor: [0.5, 0.5], z: n.z,
        in: ts, out: te, blend: 'screen', dof: false, order: n.order, tags: ['fx'],
        keys: { scale: [[ts, n.r0 / R1], [te, 1, 'outCubic']], op: [[ts, 0], [ts + 0.12, 0.85], [te, 0, 'inQuad']] } }, n));
    }
    layers.push(place({ id: n.id + '_glow', kind: 'leak', r: n.r1 * 0.7, color: n.color, alpha: 0.35, squash: n.squash * 1.6, z: n.z, in: n.t, out: n.t + 1.2, blend: 'screen',
      order: n.order, keys: { op: [[n.t, 0], [n.t + 0.08, 1], [n.t + 1.2, 0, 'inQuad']] }, tags: ['fx'] }, n));
    const rr = U.rng(n.id);                                 // a few droplets thrown up and falling back
    for (let i = 0; i < 7; i++) { const a = -Math.PI / 2 + (rr() - 0.5) * 1.6, v = 140 + rr() * 160, ts = n.t, te = ts + 0.45 + rr() * 0.25, dx = Math.cos(a) * v * 0.5, dy = Math.sin(a) * v * 0.55;
      layers.push(place({ id: `${n.id}_d${i}`, kind: 'circle', w: 5 + rr() * 5, h: 5 + rr() * 5, fill: n.color, anchor: [0.5, 0.5], z: n.z, in: ts, out: te, blend: 'screen', dof: false, order: n.order,
        keys: { dx: [[ts, 0], [te, dx * 2, 'linear']], dy: [[ts, 0], [ts + (te - ts) * 0.45, dy, 'outQuad'], [te, dy * 0.2, 'inQuad']], op: [[ts, 0.9], [te, 0, 'inQuad']] }, tags: ['fx'] }, n)); }
    return { layers, sfx: [{ t: n.t, sound: 'splash', db: -12 }] };
  },
};

// ── 7. text in an EMBER world (EB Garamond behind the people) and typed tags ─────────────────────────────────────
// sc_world_text: a text layer placed at a SCREEN point at ref_t inside the current EMBER shot (between the back wall and
// the table strip: z 0.95, order shot+0.1), so heads/tables overlap it and it rides with the plate; words by reveal.
SK.sc_world_text = {
  family: 'text', dur: 3, inputs: ['text', 'the EMBER shot it lives in'],
  doc: 'A glowing serif line hung INSIDE a painted set (behind the subject strip, riding with the plate): the date / the kicker of a scene.',
  params: { text: 'April 1943', screen: [0.5, 0.3], ref_t: null, z: 0.95, sub: 0.1, font: 'EB Garamond', weight: 500, size: 120, color: '#F3E3B5', glow: 0.45, glow_px: 22,
    align: 'center', reveal: { mode: 'word_blur', per: 0.36, dur: 0.4, blur: 14, dx: 30 }, exit: null, out: null, tracking: 1, shadow: 0.4 },
  example: { skill: 'sc_world_text', t: 1, text: 'April 1943' },
  expand(n, E) {
    const EM = XC.EMBER, ref = fin(n.ref_t, n.t + 0.3), c = EM ? EM.camAt(ref) : { x: 0, y: 0, zoom: 1 };
    let sh = null; if (EM) for (const s of EM.EM.shots) if (s.t0 <= n.t + 1e-6 && (!sh || s.t0 >= sh.t0)) sh = s;
    const z = n.z, X = c.x + (n.screen[0] * W - W / 2) * z / c.zoom, Y = c.y + (n.screen[1] * H - H / 2) * z / c.zoom, k = z / c.zoom;
    const rv = Object.assign({ t0: n.t }, n.reveal || {});
    const L = { id: n.id, kind: 'text', text: n.text, lines: n.lines, font: n.font, weight: n.weight, size: n.size * k, color: n.color, align: n.align, tracking: n.tracking * k,
      glow: { color: n.color, px: n.glow_px * k, alpha: n.glow }, shadow: n.shadow ? { alpha: n.shadow, blur: 18 * k, dy: 5 * k } : undefined,
      anchor: [n.align === 'center' ? 0.5 : 0, 0.5], x: X, y: Y, z, in: n.t, out: n.out != null ? +n.out : undefined, dof: false, reveal: rv, exit: n.exit || undefined,
      order: (sh ? sh.order : 0) + n.sub, tags: ['text', 'title'].concat(sh ? [sh.id] : []) };
    return { layers: [L], sfx: [{ t: n.t, sound: 'shimmer', db: -18 }] };
  },
};
SK.sc_type_tag = {
  family: 'text', dur: 3, inputs: ['text:label'],
  doc: 'A small typed label (Courier Prime bold caps, cream) with a thin leader line that draws to the thing it names — names under people, places on maps.',
  params: { text: 'EWEN MONTAGU', wpos: null, size: 26, color: '#EDE3CC', cps: 30, z: 1, line: null, line_dur: 0.3, box: 0.55, order: 2.5, until: null, align: 'left', sub: null },
  example: { skill: 'sc_type_tag', t: 1, text: 'EWEN MONTAGU' },
  expand(n, E) {
    const t = n.t, out = n.until != null ? +n.until : undefined, layers = [], per = 1 / n.cps, s = String(n.text);
    const tw = textW(s, 'Courier Prime', 700, n.size, n.size * 0.06), pad = n.size * 0.32, ax = n.align === 'center' ? 0.5 : n.align === 'right' ? 1 : 0;
    if (n.box) layers.push(place({ id: n.id + '_box', kind: 'redact', w: tw + 2 * pad, h: n.size * 1.45, fill: `rgba(8,7,6,${n.box})`, anchor: [ax, 0.5], z: n.z, in: t - 1e-3, out, dof: false, order: n.order - 0.01,
      keys: { progress: [[t - 1e-3, 0.04], [t + s.length * per + 0.05, 1, 'linear']] }, tags: ['text', 'tag'] }, n, -pad * (1 - 2 * ax), 0));
    layers.push(place({ id: n.id, kind: 'text', text: s, font: 'Courier Prime', weight: 700, size: n.size, color: n.color, tracking: n.size * 0.06, align: 'left', anchor: [ax, 0.5],
      z: n.z, in: t - 1e-3, out, dof: false, order: n.order, tags: ['text', 'tag'], shadow: { alpha: 0.6, blur: 4, dy: 2 }, reveal: { mode: 'typewriter', t0: t, per, cursor: false } }, n));
    if (n.sub) layers.push(place({ id: n.id + '_sub', kind: 'text', text: n.sub, font: 'Courier Prime', weight: 400, size: n.size * 0.72, color: '#B9AE98', align: 'left', anchor: [ax, 0.5],
      z: n.z, in: t + s.length * per, out, dof: false, order: n.order, tags: ['text', 'tag'], reveal: { mode: 'typewriter', t0: t + s.length * per + 0.05, per: per * 0.8, cursor: false } }, n, 0, n.size * 1.25));
    if (Array.isArray(n.line)) { const [dx, dy] = n.line, L = Math.hypot(dx, dy);
      layers.push(place({ id: n.id + '_ln', kind: 'line', pts: [[0, 0], [dx, dy]], w: Math.abs(dx) + 1, h: Math.abs(dy) + 1, anchor: [0, 0], stroke: n.color, lw: 2, z: n.z, in: t - 1e-3, out, dof: false,
        order: n.order, draw: { t0: t, dur: n.line_dur, ease: 'outCubic' }, tags: ['fx'] }, n, 0, n.size * 0.7)); }
    return { layers, sfx: [{ t, sound: 'typing', db: -22, dur: +(s.length * per).toFixed(2) }] };
  },
};

// ── 8. the evidence desk: props land one by one on their words (r06 flat-lay + r05 desk) ─────────────────────────
SK.sc_flatlay = {
  family: 'collage', dur: 10, inputs: ['ground (top-down desk / map)', 'prop cut-outs with a landing time each'],
  doc: 'Top-down evidence desk: each prop (cut-out or photo card) drops onto the desk exactly on its word (scale 1.18 → 1, a small turn, the hard shadow lands), the camera drifts across; optional tilt-in = the camera tilts down from the previous scene onto the desk.',
  params: { ground: 'desk', ground_z: 1.15, grade: null, props: [], drift: [140, -90], push: 0.012, ease: 'linear', tilt_in: null, replace: true, shadow: 0.5, order: 0 },
  example: { skill: 'sc_flatlay', t: 0, dur: 6, props: [{ src: 'wallet', t: 0.4, pos: [0.4, 0.5], w: 520, rot: -8 }] },
  expand(n, E) {
    const t = n.t, ti = n.tilt_in, te = ti ? fin(ti.t, t) + fin(ti.dur, 0.5) : t, layers = [], sfx = [], camera = [];
    if (ti) { camera.push({ t: ti.t, dur: ti.dur, ease: ti.ease || 'smooth', sy: H }, { t: te + 0.001, sy: 0, ease: 'hold' }); E.endAll(te + 0.0005, 0); sfx.push({ t: +(ti.t + ti.dur / 2).toFixed(3), sound: 'whoosh', db: -12 }); }
    else if (n.replace) E.endAll(t + 0.02, 0);
    const g = E.img(n.ground) ? E.plate(n.ground, { z: n.ground_z, grade: n.grade }) : { kind: 'procedural', gen: 'sc_page', color: '#2A1E16', fit: 'cover', z: n.ground_z, at: [0.5, 0.5], tags: ['plate'], opaque: true };
    Object.assign(g, { id: n.id + '_ground', in: ti ? ti.t : t, at_t: te + 0.01, cover_from: te + 0.01, dof_k: 0.25, order: n.order });
    layers.push(g);
    n.props.forEach((p, i) => {
      const tp = fin(p.t, t), z = fin(p.z, 0.9), im = E.img(p.src), w = fin(p.w, 420) * z, card = im && !im.alpha && p.border !== false;
      const L = { id: `${n.id}_p${i}`, kind: p.gen ? 'procedural' : 'image', gen: p.gen, src: p.src, w, z, rot: fin(p.rot, 0), at: p.pos || [0.5, 0.5], at_t: Math.max(tp, te + 0.01),
        in: Math.max(tp - 1e-3, ti ? ti.t : t), dof_k: 0.6, order: n.order + 0.01 * (i + 1), tags: ['prop'], grade: p.grade,
        border: card ? { px: fin(p.border_px, 10), color: p.border_color || '#EFE8DA', radius: 2 } : undefined,
        shadow: { blur: 18, dx: 14, dy: 20, alpha: fin(p.shadow, n.shadow) },
        keys: tp > te + 0.02 ? { scale: [[tp, fin(p.from, 1.18)], [tp + 0.24, 1, 'outCubic']], op: [[tp, 0], [tp + 0.06, 1]], rot: [[tp, fin(p.spin, 7)], [tp + 0.3, 0, 'outCubic']],
          shadow_a: [[tp, 0.2], [tp + 0.24, 1, 'outCubic']] } : {} };
      Object.assign(L, p.extra || {});
      layers.push(L);
      if (tp > te + 0.02) sfx.push({ t: +(tp + 0.18).toFixed(3), sound: p.sound || 'paper_slap', db: fin(p.db, -14) });
    });
    if (ti) for (const L of layers) if (L.in < te) { L.shift = [0, -H]; L.keys = Object.assign(L.keys || {}, { shy: [[te, -H], [te + 0.001, 0, 'hold']] }); }
    camera.push({ t: te + 0.002, dur: Math.max(0.5, t + n.dur - te), ease: n.ease, dx: n.drift[0], dy: n.drift[1], dd: 1000 * (1 - 1 / (1 + fin(n.push, 0) * n.dur)) });
    return { layers, camera, sfx };
  },
};

// ── 9. occluder reveal: a near object crosses the lens, the next world is behind it (r06 occluder_pan, any world) ──
SK.sc_occluder_reveal = {
  family: 'transition', dur: 0.8, inputs: ['occluder cut-out (full height: a boat bow, a column)', 'next: layer specs of the next world'],
  doc: 'The camera trucks sideways and a near object (a fishing boat\'s bow) crosses the lens; the next world appears exactly behind its moving edge; the old world disappears behind the same seam.',
  params: { occluder: 'occ', oz: 0.45, oh: 1.55, dx: 1900, ease: 'smooth', feather: 120, next: [], grade_occ: null, blur_occ: 3, settle: null },
  example: { skill: 'sc_occluder_reveal', t: 3, dur: 0.8, occluder: 'boat_bow', next: [] },
  expand(n, E) {
    const t = n.t, d = n.dur, tm = t + d / 2, te = t + d, layers = [], oz = n.oz;
    const occ = { id: n.id + '_occ', kind: 'image', src: n.occluder, h: H * n.oh * oz, z: oz, at: [0.5, 0.52], at_t: tm, in: t - 0.05, out: te + 0.05, tags: ['occluder', 'fx'],
      dof: false, blur: n.blur_occ, grade: n.grade_occ || undefined, order: 50, shadow: { blur: 40, dx: -30, dy: 0, alpha: 0.5 } };
    for (const L of E.find(null, t)) if (!L.mask && L.kind !== 'group' && !L.tags.includes('grade') && L.space !== 'screen') {
      L.mask = { type: 'wipe', dir: 'left', follow: occ.id, t0: t, dur: d, ease: n.ease, invert: true, hard: true }; }
    E.endAll(te + 0.02, 0, L => L === occ || L.space === 'screen');
    const m = { type: 'wipe', dir: 'left', follow: occ.id, t0: t, dur: d, ease: n.ease, feather: n.feather, hard: true };
    for (const s of n.next || []) { const L = Object.assign({ in: t, at_t: te }, clone(s)); if (L.space !== 'screen' && !L.mask) L.mask = clone(m); layers.push(L); }
    layers.push(occ);
    const camera = [{ t, dur: d, ease: n.ease, dx: n.dx }];
    if (n.settle) camera.push(Object.assign({ t: te + 0.001, ease: 'linear' }, n.settle));
    return { layers, camera, sfx: [{ t: +(tm - 0.12).toFixed(3), sound: 'whoosh_deep', db: -10 }] };
  },
};

// ── 10. the network board: cards on a board, red neon connectors draw from node to node (r11 org chart) ───────────
const RED_NEON = [[30, '#6A0008', 0.30], [15, '#C4000E', 0.42], [7, '#D8101C', 0.95], [2.6, '#FF6A6A', 1]];
SK.sc_neon_connector = {
  family: 'annotation', dur: 0.8, inputs: ['two points (screen fractions at ref_t)'],
  doc: 'A red neon connector draws from one card to the next along an elbow route (trim path, glow, slight flicker) — information flowing through a network.',
  params: { from: [0.3, 0.5], to: [0.6, 0.5], ref_t: null, scale_at: 1, route: 'h', z: 1, ease: 'inOutSine', thick: 1, flicker: true, order: 2.2, until: null, color: null },
  example: { skill: 'sc_neon_connector', t: 1, from: [0.3, 0.5], to: [0.6, 0.4] },
  expand(n, E) {
    const ref = fin(n.ref_t, n.t), k = 1 / fin(n.scale_at, 1), x0 = n.from[0] * W, y0 = n.from[1] * H, x1 = n.to[0] * W, y1 = n.to[1] * H;
    let pts = n.route === 'h' ? [[x0, y0], [(x0 + x1) / 2, y0], [(x0 + x1) / 2, y1], [x1, y1]] : n.route === 'v' ? [[x0, y0], [x0, (y0 + y1) / 2], [x1, (y0 + y1) / 2], [x1, y1]] : [[x0, y0], [x1, y1]];
    pts = pts.map(p => [(p[0] - x0) * k, (p[1] - y0) * k]);
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), mx = Math.min(...xs), my = Math.min(...ys);
    const box = pts.map(p => [p[0] - mx, p[1] - my]), bw = Math.max(1, Math.max(...xs) - mx), bh = Math.max(1, Math.max(...ys) - my);
    const op = [[n.t - 1e-3, 1]]; if (n.flicker) { const r = U.rng(n.id); for (let i = 0; i < 4; i++) { const f = n.t + n.dur + 0.15 + r() * 1.2; op.push([f, 0.55, 'hold'], [f + 1 / 30, 1, 'hold']); } }
    const out = n.until != null ? +n.until : undefined;
    const layers = RED_NEON.map(([lw, col, a], i) => ({ id: `${n.id}_n${i}`, kind: 'path', pts: box, w: bw, h: bh, anchor: [-mx / bw, -my / bh], at: n.from, at_t: ref, z: n.z,
      stroke: i === 3 && n.color ? n.color : col, lw: lw * fin(n.thick, 1) * k, op: a, blend: i < 2 ? 'lighter' : 'source-over', in: n.t, out, draw: { t0: n.t, dur: n.dur, ease: n.ease },
      keys: { op: clone(op) }, dof: false, order: n.order + i * 0.001, tags: ['fx', 'neon'] }));
    return { layers, sfx: [{ t: n.t, sound: 'neon_buzz', db: -18, dur: n.dur }, { t: +(n.t + n.dur).toFixed(3), sound: 'click_ui', db: -18 }] };
  },
};
SK.sc_card_pin = {
  family: 'document', dur: 5, inputs: ['photo or procedural card', 'text:label'],
  doc: 'A card (photo with a paper border, or a typed index card) pops onto the board with a hard shadow; a typed label under it; optional faceless silhouette for unknown agents.',
  params: { src: null, gen: null, pos: [0.5, 0.5], ref_t: null, scale_at: 1, w: 300, z: 1, rot: -2, border: 9, label: null, label_size: 24, label_at: 0.12, pop: true, order: 1.5, until: null, grade: null, card: null },
  example: { skill: 'sc_card_pin', t: 1, gen: 'sc_silhouette', label: 'AGENT' },
  expand(n, E) {
    const t = n.t, ref = fin(n.ref_t, t), k = 1 / fin(n.scale_at, 1), out = n.until != null ? +n.until : undefined, layers = [], sfx = [];
    const im = n.src && E.img(n.src), w = n.w * k;
    const L = { id: n.id, kind: im ? 'image' : 'procedural', src: im ? n.src : undefined, gen: im ? undefined : (n.gen || 'sc_silhouette'), w, h: im ? undefined : w * fin(n.aspect_h, 1.15),
      color: (n.card || {}).color || '#3A3532', variant: (n.card || {}).variant, frame: false, z: n.z, rot: n.rot, at: n.pos, at_t: ref, anchor: [0.5, 0.5], in: t - 1e-3, out, dof: false,
      grade: n.grade || undefined, order: n.order, tags: ['card', 'node'], border: im && n.border ? { px: n.border * k, color: '#E9E1CF', radius: 2 * k } : undefined,
      shadow: { blur: 12, dx: 8, dy: 12, alpha: 0.6 },
      keys: n.pop ? { scale: [[t, 1.25], [t + 0.16, 1, 'outCubic']], op: [[t, 0.2], [t + 0.05, 1]] } : {} };
    layers.push(L); sfx.push({ t, sound: 'paper_slap', db: -15 });
    if (n.label) { const hh = im ? w / im.aspect : w * fin(n.aspect_h, 1.15), tl = t + n.label_at;
      layers.push({ id: n.id + '_lbl', kind: 'text', text: n.label, font: 'Courier Prime', weight: 700, size: n.label_size * k, color: '#EDE3CC', tracking: n.label_size * 0.06 * k, align: 'center',
        anchor: [0.5, 0], z: n.z, at: n.pos, at_t: ref, shift: [0, 0], in: tl - 1e-3, out, dof: false, order: n.order + 0.01, tags: ['text', 'tag'], shadow: { alpha: 0.8, blur: 4, dy: 2 },
        reveal: { mode: 'typewriter', t0: tl, per: 1 / 34, cursor: false }, keys: { dy: [[tl, hh * 0.5 + 18 * k]] } }); }
    return { layers, sfx };
  },
};

// ── 11. red ink that judges (EMBER ink fields, any region — not only an EMBER shot) ─────────────────────────────────
SK.sc_ink_tint = {
  family: 'grade', dur: 1.2, inputs: ['the region to dye (world box)', 'seeds (fractions of the box)'],
  doc: 'Blood-red ink blooms from a point and floods a region (dry-brush edge, satellite specks), dyeing it red in colour blend (luminance kept) — Greece goes red when the troops arrive.',
  params: { wpos: null, w: 800, h: 600, z: 1, seeds: [[0.5, 0.5, 0]], R: 0.45, tau: 0.45, rough: 0.38, hair: 0.25, specks: 160, color: '#B3121E', alpha: 0.95, deep: 0.3, res: 700,
    region: null, order: 9, blend: 'color', space: 'world' },
  example: { skill: 'sc_ink_tint', t: 1, w: 600, h: 500 },
  expand(n, E) {
    const EM = XC.EMBER; if (!EM) return {};
    const fid = n.id + '_f', asp = n.w / n.h, fw = Math.max(64, Math.min(n.res, Math.round(n.w))), fh = Math.max(36, Math.round(fw / asp));
    EM.EM.fields[fid] = { fw, fh, asp, seed: U.strHash(fid) % 9973 + 1, region: n.region || undefined, specks: n.specks, hf: 0.03, speck_px: 2.4, speck_lead: 0.3,
      seeds: n.seeds.map(s => ({ u: s[0], v: s[1], t0: n.t + fin(s[2], 0), R: fin(s[3], n.R), tau: fin(s[4], n.tau), rough: n.rough, hair: n.hair })) };
    const base = { kind: 'procedural', gen: 'ember_ink', w: n.w, h: n.h, z: n.z, anchor: [0.5, 0.5], in: n.t, dof: false, space: n.space, tags: ['ink'] };
    const L = place(Object.assign({ id: n.id, ink: { mode: 'tint', fields: [fid], color: n.color, soft: 0.05 }, blend: n.blend, op: n.alpha, order: n.order }, clone(base)), n);
    const out = [L];
    if (n.deep > 0) out.push(place(Object.assign({ id: n.id + '_deep', ink: { mode: 'tint', fields: [fid], color: '#5A0008', soft: 0.05 }, blend: 'multiply', op: n.deep, order: n.order + 0.001 }, clone(base)), n));
    return { layers: out, sfx: [{ t: n.t, sound: 'ink_swell', db: -13 }] };
  },
};

// ── 12. the GAMBIT board: the Mediterranean as a red chessboard (map shapes projected onto the floor) ─────────────
SK.sc_med_board = {
  family: 'map', dur: 5.6, inputs: ['map polygons (lon/lat)', 'roles: land / neighbour colours'],
  doc: 'The strategy board: a perspective red checkerboard under the blue stage, the Mediterranean coastlines lying on it as torn paper; named regions slap in as Klein-blue torn shapes; arrows (solid = the real target, dashed = the decoy) draw across the board.',
  params: { horizon: 0.30, far: 3.0, half: 0.66, view: { lon0: -7, lon1: 33, lat0: 31.5, lat1: 45.5 }, shapes: [], roles: { land: '#3B3540', neighbour: '#3B3540' }, highlights: [], arrows: [],
    zoom0: 1.06, push: 0.03, order: 1 },
  example: { skill: 'sc_med_board', t: 0, dur: 5 },
  expand(n, E) {
    const t0 = n.t, t1 = n.t + n.dur, hz = n.horizon, bw = W * 1.0, bh = H * (1.02 - hz), bx = -W / 2, by = hz * H - H / 2, layers = [], sfx = [];
    const P = boardProj({ far: n.far, half: n.half, view: n.view }, bw, bh), common = { far: n.far, half: n.half, view: n.view };
    layers.push({ id: n.id + '_stage', kind: 'procedural', gen: GEN.gb_stage ? 'gb_stage' : 'gradient', colors: ['#2B40C0', '#0E1A6A'], w: W * 1.3, h: H * 1.3, x: 0, y: 0, z: 1, anchor: [0.5, 0.5], opaque: true,
      in: t0, out: t1, order: n.order, dof: false, tags: ['plate'], seed: n.id });
    layers.push(Object.assign({ id: n.id + '_board', kind: 'procedural', gen: 'sc_board', shapes: n.shapes, roles: n.roles, w: bw, h: bh, x: bx, y: by, z: 1, anchor: [0, 0], in: t0, out: t1,
      order: n.order + 0.01, dof: false, tags: ['plate'] }, common));
    (n.highlights || []).forEach((hl, i) => {
      const sh = n.shapes.filter(s => (hl.parts || []).includes(s.part) || (hl.ids || []).includes(s.id + (s.part === 'main' ? '' : ':' + s.part)));
      if (!sh.length) return;
      const all = [].concat(...sh.map(s => s.pts.map(q => P(q[0], q[1])))), cx = all.reduce((a, q) => a + q[0], 0) / all.length, cy = all.reduce((a, q) => a + q[1], 0) / all.length;
      const ta = fin(hl.t, t0);
      layers.push(Object.assign({ id: `${n.id}_hl${i}`, kind: 'procedural', gen: 'sc_shape', shapes: sh, color: hl.color || '#0A14B8', w: bw, h: bh, anchor: [cx / bw, cy / bh], x: bx + cx, y: by + cy, z: 1,
        in: ta - 1e-3, out: t1, order: n.order + 0.02 + i * 0.001, dof: false, tags: ['map', 'hl_' + (hl.name || i)],
        keys: { scale: [[ta, 1.22], [ta + 2 / 12, 1, 'outCubic']], op: [[ta, 0], [ta + 1 / 12, 1, 'hold']] } }, common));
      if (hl.label) layers.push({ id: `${n.id}_hlt${i}`, kind: 'text', text: hl.label, font: 'Courier Prime', weight: 700, size: fin(hl.size, 30), color: '#F2EEE6', tracking: 2,
        anchor: [0.5, 0.5], x: bx + cx + fin((hl.label_off || [])[0], 0), y: by + cy + fin((hl.label_off || [])[1], -60), z: 1, in: ta + 0.12, out: t1, dof: false, order: n.order + 0.05,
        shadow: { color: '#000000', alpha: 0.8, blur: 0, dx: 3, dy: 3 }, reveal: { mode: 'typewriter', t0: ta + 0.12, per: 1 / 30, cursor: false }, tags: ['text'] });
      sfx.push({ t: +ta.toFixed(3), sound: 'paper_slap', db: -13 });
    });
    (n.arrows || []).forEach((a, i) => {
      const A = P(a.from[0], a.from[1]), B = P(a.to[0], a.to[1]), bend = fin(a.bend, 0.18), N = 24, pts = [];
      const mx = (A[0] + B[0]) / 2 - (B[1] - A[1]) * bend, my = (A[1] + B[1]) / 2 + (B[0] - A[0]) * bend;
      for (let k = 0; k <= N; k++) { const f = k / N, x = (1 - f) * (1 - f) * A[0] + 2 * f * (1 - f) * mx + f * f * B[0], y = (1 - f) * (1 - f) * A[1] + 2 * f * (1 - f) * my + f * f * B[1]; pts.push([x, y]); }
      const ta = fin(a.t, t0), dur = fin(a.dur, 0.6), col = a.color || '#B3121E', lw = fin(a.lw, 9);
      const base = { pts, w: bw, h: bh, anchor: [0, 0], z: 1, in: ta - 1e-3, out: t1, dof: false, draw: { t0: ta, dur, ease: a.ease || 'linear' }, tags: ['fx', 'arrow'] };
      if (a.dash) {
        layers.push(Object.assign(clone(base), { id: `${n.id}_ar${i}s`, kind: 'route', stroke: '#14020A', lw, dash: [lw * 2.2, lw * 1.6], x: bx + 4, y: by + 5, order: n.order + 0.06 }));
        layers.push(Object.assign(clone(base), { id: `${n.id}_ar${i}`, kind: 'route', stroke: col, lw, dash: [lw * 2.2, lw * 1.6], x: bx, y: by, order: n.order + 0.061 }));
        const ang = Math.atan2(B[1] - pts[N - 2][1], B[0] - pts[N - 2][0]) / DEG, hs = lw * 4.2, tb = ta + dur;
        layers.push({ id: `${n.id}_ah${i}`, kind: 'path', pts: [[0, 0], [hs, hs * 0.55], [0, hs * 1.1], [hs * 0.22, hs * 0.55]], w: hs, h: hs * 1.1, anchor: [0.75, 0.5], fill: col, x: bx + B[0], y: by + B[1],
          rot: ang, z: 1, in: tb - 1e-3, out: t1, dof: false, order: n.order + 0.062, tags: ['fx'], keys: { scale: [[tb, 1.6], [tb + 2 / 12, 1, 'outCubic']] } });
      } else {
        layers.push(Object.assign(clone(base), { id: `${n.id}_ar${i}s`, kind: 'arrow', stroke: '#14020A', lw, head: lw * 4.4, x: bx + 4, y: by + 5, order: n.order + 0.06 }));
        layers.push(Object.assign(clone(base), { id: `${n.id}_ar${i}`, kind: 'arrow', stroke: col, lw, head: lw * 4.4, x: bx, y: by, order: n.order + 0.061 }));
      }
      sfx.push({ t: +ta.toFixed(3), sound: 'marker', db: -14 });
    });
    const camera = [{ t: t0, x: 0, y: 0, sx: 0, sy: 0, zoom: n.zoom0, d: 0, rot: 0, ease: 'hold' }, { t: t0 + 1e-4, dur: n.dur - 4e-4, zmul: 1 + n.push * n.dur, ease: 'linear' }];
    return { layers, camera, sfx };
  },
};

// ── 13. a cascade of torn photo cards slamming onto paper on the beat while the camera pulls back ──────────────────
SK.sc_photo_cascade = {
  family: 'collage', dur: 7, inputs: ['photo cards (torn, toned — baked)', 'a landing time per card'],
  doc: 'Archival photos as torn cards slam onto grey paper one per beat (scale 1.35 → 1 in two steps, a hard shadow, a shutter click) while the camera pulls back to reveal the whole wall.',
  params: { ground: null, cards: [], z0: 1.45, z1: 1.0, c0: [0, 0], c1: [0, 0], ease: 'outCubic', order: 0, paper: '#9C9C9C' },
  example: { skill: 'sc_photo_cascade', t: 0, dur: 6, cards: [] },
  expand(n, E) {
    const t0 = n.t, t1 = n.t + n.dur, layers = [], sfx = [];
    layers.push(E.img(n.ground) ? Object.assign(E.plate(n.ground, { z: 1 }), { id: n.id + '_bg', in: t0, out: t1, at_t: t0, order: n.order })
      : { id: n.id + '_bg', kind: 'procedural', gen: GEN.gb_paper ? 'gb_paper' : 'sc_page', color: n.paper, w: W * 1.6, h: H * 1.6, x: 0, y: 0, z: 1, anchor: [0.5, 0.5], opaque: true, in: t0, out: t1, order: n.order, dof: false, tags: ['plate'] });
    n.cards.forEach((c, i) => {
      const tc = fin(c.t, t0 + i * 0.4), im = E.img(c.src), w = fin(c.w, 600), h = im ? w / im.aspect : w * 0.7;
      layers.push({ id: `${n.id}_c${i}`, kind: 'image', src: c.src, w, h, x: c.wpos[0], y: c.wpos[1], z: 1, rot: fin(c.rot, 0), anchor: [0.5, 0.5], in: tc - 1e-3, out: fin(c.out, t1), dof: false,
        order: n.order + 0.1 + i * 0.01, tags: ['card'], shadow: { blur: 8, dx: 10, dy: 14, alpha: 0.6 },
        keys: { scale: [[tc, fin(c.from, 1.35)], [tc + 2 / 12, 1, 'outCubic']], op: [[tc, 0.3], [tc + 1 / 12, 1, 'hold']], rot: [[tc, fin(c.spin, 6)], [tc + 2 / 12, 0, 'outCubic']] } });
      sfx.push({ t: +tc.toFixed(3), sound: i % 2 ? 'shutter' : 'paper_slap', db: -13 });
    });
    const camera = [{ t: t0, x: n.c0[0], y: n.c0[1], sx: 0, sy: 0, zoom: n.z0, d: 0, rot: 0, ease: 'hold' }, { t: t0 + 1e-4, dur: n.dur - 4e-4, zoom: n.z1, x: n.c1[0], y: n.c1[1], ease: n.ease }];
    return { layers, camera, sfx };
  },
};

// ── 14. the tilted page plane with word-locked highlights (r14 screen_plane_3d + highlighter_swipe) ─────────────────
// A flat page (typeset: paper + lines of text) is drawn per frame into a screen-size canvas as a pitched 3D plane
// (exact per-row perspective, ~90 strips), rolled a little, filmed by a camera that travels along it; rows far from the
// focus band take a pre-blurred copy (depth of field). Highlight bars grow behind each word so that the front reaches
// the word `lead` s before it is spoken. All per-frame work is a pure function of t (redrawn by the pre-frame hook).
function pageCanvases(P) {
  const PW = P.w, PH = P.h, paper = canvas(PW, PH), px = paper.getContext('2d');
  paperFill(px, PW, PH, P.paper || '#E4DAC4', 1, 17, 0.05);
  const g = px.createRadialGradient(PW * 0.5, PH * 0.45, PH * 0.2, PW * 0.5, PH * 0.5, PW * 0.75); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(60,40,20,0.30)');
  px.fillStyle = g; px.fillRect(0, 0, PW, PH);
  for (const r of P.rules || []) { px.fillStyle = r.color || 'rgba(40,30,20,0.55)'; px.fillRect(r.x, r.y, r.w, r.h || 3); }
  for (const s of P.strips || []) {                                                   // pasted tape strips (telegram)
    px.save(); px.translate(s.x, s.y); px.rotate(fin(s.rot, 0) * DEG); px.fillStyle = s.color || '#F1EBDD'; px.shadowColor = 'rgba(0,0,0,0.25)'; px.shadowBlur = 6; px.shadowOffsetY = 2;
    px.fillRect(0, 0, s.w, s.h); px.restore(); }
  const text = canvas(PW, PH), tx = text.getContext('2d'), words = [];
  (P.lines || []).forEach((l, li) => {
    tx.font = fontCss(l.font || 'Courier Prime', l.weight || 400, l.size || 40, l.style); tx.letterSpacing = `${fin(l.tracking, 0)}px`; tx.textBaseline = 'alphabetic';
    tx.fillStyle = l.color || '#1C1714'; const w = tx.measureText(l.text).width, x0 = l.align === 'center' ? l.x - w / 2 : l.align === 'right' ? l.x - w : l.x;
    tx.fillText(l.text, x0, l.y);
    const re = /\S+/g; let m; while ((m = re.exec(l.text))) { const wx = x0 + tx.measureText(l.text.slice(0, m.index)).width, ww = tx.measureText(m[0]).width;
      words.push({ li, s: m[0], x: wx, w: ww, y: l.y, size: l.size || 40 }); }
    tx.letterSpacing = '0px';
  });
  if (P.tag) { tx.font = fontCss('Courier Prime', 700, P.tag.size || 22); tx.letterSpacing = '3px'; const w = tx.measureText(P.tag.text).width + 24;
    tx.strokeStyle = P.tag.color || '#B3121E'; tx.lineWidth = 2.5; tx.strokeRect(P.tag.x - w, P.tag.y - (P.tag.size || 22) * 1.15, w, (P.tag.size || 22) * 1.6);
    tx.fillStyle = P.tag.color || '#B3121E'; tx.fillText(P.tag.text, P.tag.x - w + 12, P.tag.y); tx.letterSpacing = '0px'; }
  const both = canvas(PW, PH), bx = both.getContext('2d'); bx.drawImage(paper, 0, 0); bx.drawImage(text, 0, 0);
  const blur = canvas(PW / 2, PH / 2), blx = blur.getContext('2d'); blx.filter = `blur(${fin(P.dof_px, 5)}px)`; blx.drawImage(both, -4, -4, PW / 2 + 8, PH / 2 + 8); blx.filter = 'none';
  return { paper, text, both, blur, words };
}
GEN.sc_plane = (L, pw, ph) => {
  const P = L.page || {}, C = pageCanvases(P), PW = P.w, PH = P.h, out = canvas(W, H), ox = out.getContext('2d');
  const flat = canvas(PW, PH), fx = flat.getContext('2d');
  const camK = { x: U.normKeys(L.cam_x), y: U.normKeys(L.cam_y), dist: U.normKeys(L.cam_dist), pitch: U.normKeys(L.cam_pitch), roll: U.normKeys(L.cam_roll), zoom: U.normKeys(L.cam_zoom) };
  const hl = (L.highlights || []).map(h => ({ color: h.color || '#B3121E', alpha: fin(h.alpha, 0.9), lead: fin(h.lead, 0.08), words: (h.words || []).map(([wi, t0, dur]) => ({ w: C.words[wi], t0, dur })) }));
  const rr = U.rng('hl');
  for (const h of hl) for (const q of h.words) q.j = [rr() * 6 - 3, rr() * 6 - 3, rr() * 4 - 2];
  const d = { t0: fin(L.in, 0) - 0.05, t1: (isFinite(L.out) ? L.out : 1e9) + 0.05, blank: true,
    clear() { ox.setTransform(1, 0, 0, 1, 0, 0); ox.clearRect(0, 0, W, H); this.blank = true; },
    draw(t) {
      this.blank = false;
      fx.globalAlpha = 1; fx.globalCompositeOperation = 'copy'; fx.drawImage(C.paper, 0, 0); fx.globalCompositeOperation = 'source-over';
      for (const h of hl) for (const q of h.words) { if (!q.w) continue; const p = EASE.outQuad(sg(t, q.t0 - h.lead, q.t0 - h.lead + Math.max(0.12, q.dur))); if (p <= 0) continue;
        const x0 = q.w.x - 8 + q.j[0], y0 = q.w.y - q.w.size * 0.86 + q.j[1], ww = (q.w.w + 16) * p, hh = q.w.size * 1.12 + q.j[2];
        fx.globalAlpha = h.alpha; fx.fillStyle = h.color; fx.beginPath(); fx.moveTo(x0 + 3, y0); fx.lineTo(x0 + ww, y0 + 2); fx.lineTo(x0 + ww - 2, y0 + hh); fx.lineTo(x0, y0 + hh - 1); fx.closePath(); fx.fill(); }
      fx.globalAlpha = 1; fx.drawImage(C.text, 0, 0);
      const cx = U.kv(camK.x, t, PW / 2), cy = U.kv(camK.y, t, PH / 2), dist = U.kv(camK.dist, t, 1400), th = U.kv(camK.pitch, t, 12) * DEG, ro = U.kv(camK.roll, t, -2) * DEG, zm = U.kv(camK.zoom, t, 1);
      const F = dist * zm, cs = Math.cos(th), sn = Math.sin(th), fy = fin(L.focus_y, 0.5) * H, band = fin(L.focus_band, 0.16) * H;
      ox.setTransform(1, 0, 0, 1, 0, 0); ox.clearRect(0, 0, W, H);
      ox.setTransform(Math.cos(ro), Math.sin(ro), -Math.sin(ro), Math.cos(ro), W / 2 - W / 2 * Math.cos(ro) + H / 2 * Math.sin(ro), H / 2 - W / 2 * Math.sin(ro) - H / 2 * Math.cos(ro));
      const sy = Y => H / 2 + Y * cs * F / (dist - Y * sn), sc = Y => F / (dist - Y * sn);
      // the page's drop shadow on the ground
      const c0 = sy(-cy), c1 = sy(PH - cy), s0 = sc(-cy), s1 = sc(PH - cy);
      ox.save(); ox.shadowColor = 'rgba(0,0,0,0.75)'; ox.shadowBlur = 50; ox.shadowOffsetY = 18; ox.fillStyle = 'rgba(0,0,0,0.9)'; ox.beginPath();
      ox.moveTo(W / 2 - cx * s0, c0); ox.lineTo(W / 2 + (PW - cx) * s0, c0); ox.lineTo(W / 2 + (PW - cx) * s1, c1); ox.lineTo(W / 2 - cx * s1, c1); ox.closePath(); ox.fill(); ox.restore();
      const N = 96, step = PH / N;
      for (let i = 0; i < N; i++) {
        const v0 = i * step, v1 = v0 + step, Y0 = v0 - cy, Y1 = v1 - cy, y0 = sy(Y0), y1 = sy(Y1); if (y1 < -60 || y0 > H + 60) continue;
        const s = sc((Y0 + Y1) / 2), xl = W / 2 - cx * s, ww = PW * s, hgt = y1 - y0 + 0.75;
        ox.globalAlpha = 1; ox.drawImage(flat, 0, v0, PW, step, xl, y0, ww, hgt);
        const b = cl((Math.abs((y0 + y1) / 2 - fy) - band) / (H * 0.32));
        if (b > 0.04) { ox.globalAlpha = b; ox.drawImage(C.blur, 0, v0 / 2, PW / 2, step / 2, xl, y0, ww, hgt); }
      }
      ox.globalAlpha = 1; ox.setTransform(1, 0, 0, 1, 0, 0);
    } };
  SC.dyn.push(d); d.clear();
  return out;
};
SK.sc_page_plane = {
  family: 'document', dur: 6, inputs: ['a page (typeset reconstruction or a real document scan)', 'word times for the highlights'],
  doc: 'A page on a tilted 3D plane (shallow depth of field, the camera travelling along it) — the spoken line highlights word by word ON the words (red marker bars grow behind them).',
  params: { page: { w: 1600, h: 1100, lines: [] }, highlights: [], cam_x: null, cam_y: null, cam_dist: [[0, 1500]], cam_pitch: [[0, 14]], cam_roll: [[0, -2.5]], cam_zoom: [[0, 1]],
    focus_y: 0.52, focus_band: 0.14, ground: ['#1C1A17', '#050404'], order: 1 },
  example: { skill: 'sc_page_plane', t: 0, dur: 5, page: { w: 1600, h: 1100, lines: [{ text: 'MINCEMEAT SWALLOWED', x: 200, y: 500, size: 70 }] } },
  expand(n, E) {
    const t0 = n.t, t1 = n.t + n.dur, layers = [];
    layers.push({ id: n.id + '_ground', kind: 'procedural', gen: 'gradient', radial: true, colors: n.ground, w: W, h: H, space: 'screen', x: W / 2, y: H / 2, anchor: [0.5, 0.5], in: t0, out: t1,
      opaque: true, dof: false, order: n.order, tags: ['plate'] });
    layers.push({ id: n.id, kind: 'procedural', gen: 'sc_plane', page: n.page, highlights: n.highlights, cam_x: n.cam_x || [[0, n.page.w / 2]], cam_y: n.cam_y || [[0, n.page.h / 2]],
      cam_dist: n.cam_dist, cam_pitch: n.cam_pitch, cam_roll: n.cam_roll, cam_zoom: n.cam_zoom, focus_y: n.focus_y, focus_band: n.focus_band,
      w: W, h: H, space: 'screen', x: W / 2, y: H / 2, anchor: [0.5, 0.5], in: t0, out: t1, dof: false, order: n.order + 0.1, tags: ['doc', 'plane'] });
    const sfx = [];
    for (const h of n.highlights || []) for (const [wi, tw] of h.words || []) sfx.push({ t: +(tw - fin(h.lead, 0.08)).toFixed(3), sound: 'marker', db: -19 });
    return { layers, sfx };
  },
};

// ── 15. the Frontier moment: the case folder closes on the film (r10 case_folder_title + stamp) ────────────────────
function manila(w, h, side, seed) {                      // a manila folder panel: 'back' (inside + tab) | 'out' (cover outside) | 'in' (cover inside)
  const c = canvas(w, h + 70), x = c.getContext('2d'), tabW = w * 0.3, tabX = side === 'back' ? w * 0.62 : w * 0.08;
  x.save(); x.beginPath(); x.moveTo(6, 70); x.lineTo(tabX, 70); x.lineTo(tabX + 22, 8); x.lineTo(tabX + tabW - 22, 8); x.lineTo(tabX + tabW, 70); x.lineTo(w - 6, 70);
  x.quadraticCurveTo(w, 70, w, 76); x.lineTo(w, h + 64); x.quadraticCurveTo(w, h + 70, w - 6, h + 70); x.lineTo(6, h + 70); x.quadraticCurveTo(0, h + 70, 0, h + 64); x.lineTo(0, 76); x.quadraticCurveTo(0, 70, 6, 70); x.closePath(); x.clip();
  paperFill(x, w, h + 70, side === 'in' ? '#C99A5B' : '#C8914E', 1, seed, 0.06);
  const g = x.createLinearGradient(0, 0, w, h); g.addColorStop(0, 'rgba(255,240,210,0.10)'); g.addColorStop(1, 'rgba(60,30,10,0.22)'); x.fillStyle = g; x.fillRect(0, 0, w, h + 70);
  if (side === 'back') { x.fillStyle = 'rgba(60,35,12,0.18)'; x.fillRect(0, 70, 14, h); }
  x.restore();
  x.strokeStyle = 'rgba(70,40,15,0.45)'; x.lineWidth = 2; x.strokeRect(1, 71, w - 2, h - 2);
  if (side === 'out') { x.fillStyle = 'rgba(245,238,222,0.9)'; x.fillRect(w * 0.12, 70 + h * 0.36, w * 0.76, h * 0.22); x.strokeStyle = 'rgba(70,40,15,0.6)'; x.lineWidth = 2; x.strokeRect(w * 0.12, 70 + h * 0.36, w * 0.76, h * 0.22); }
  return c;
}
GEN.sc_flipcover = (L, pw, ph) => {                        // the cover turning over the spine (scaleX −1 open-left → +1 closed)
  const fw = L.fw, fh = L.fh, cin = manila(fw, fh, 'in', 41), cout = manila(fw, fh, 'out', 42), out = canvas(pw, ph), ox = out.getContext('2d'), k = pw / (2 * fw);
  const t0 = fin(L.close_at, 0), dur = fin(L.close_dur, 0.5);
  const d = { t0: fin(L.in, 0) - 0.05, t1: (isFinite(L.out) ? L.out : 1e9) + 0.05, blank: true,
    clear() { ox.setTransform(1, 0, 0, 1, 0, 0); ox.clearRect(0, 0, pw, ph); this.blank = true; },
    draw(t) {
      this.blank = false; ox.setTransform(1, 0, 0, 1, 0, 0); ox.clearRect(0, 0, pw, ph);
      const p = EASE.inOutSine(sg(t, t0, t0 + dur)), s = -Math.cos(p * Math.PI), mid = pw / 2, a = Math.abs(s);
      if (a < 0.015) return;
      const src = s < 0 ? cin : cout, wv = fw * k * a, hgt = (fh + 70) * k, lift = Math.sin(p * Math.PI) * 26 * k;
      ox.save(); ox.translate(mid, ph - hgt - lift * 0.3); if (s < 0) { ox.scale(-a, 1); } else ox.scale(a, 1);
      ox.drawImage(src, 0, 0, fw * k, hgt); ox.restore();
      const shade = (1 - a) * 0.65; if (shade > 0.01) { ox.fillStyle = `rgba(20,10,4,${shade.toFixed(3)})`; ox.fillRect(s < 0 ? mid - wv : mid, ph - hgt - lift * 0.3, wv, hgt); }
    } };
  SC.dyn.push(d); d.clear();
  return out;
};
GEN.sc_folder_back = (L, pw, ph) => { const c = manila(L.fw, L.fh, 'back', 40), o = canvas(pw, ph); o.getContext('2d').drawImage(c, 0, 0, pw, ph); return o; };
SK.sc_case_folder = {
  family: 'outro', dur: 11, inputs: ['desk plate', 'cards of the film (images)', 'text: file label', 'text: stamp'],
  doc: 'The Frontier moment: a manila case folder slides onto the desk, the film\'s photos and cards drop into it (fast recap on twos), the cover closes over them, the file label types on, a red stamp hits with a 2-frame shake; the vignette closes on the last note.',
  params: { desk: 'desk', fw: 860, fh: 600, wpos: [120, 40], slide_at: 0.0, slide_dur: 0.7, cards: [], close_at: 3.2, close_dur: 0.55, label: 'FILE No. 001', label2: null, label_at: 3.9,
    stamp: 'MADE WITH FRONTIER', stamp_at: 4.9, stamp_w: 640, stamp_rot: -7, stamp_color: '#B3121E', push: 0.012, recenter_at: 3.0, recenter: [0, 0], iris_at: 7.0, iris_dur: 3.8 },
  example: { skill: 'sc_case_folder', t: 0, dur: 11 },
  expand(n, E) {
    const t0 = n.t, t1 = t0 + n.dur, layers = [], sfx = [], camera = [];
    E.endAll(t0 + 0.001, 0);
    const [fx0, fy0] = n.wpos, fw = n.fw, fh = n.fh, spine = fx0 - fw / 2, ts = t0 + n.slide_at, slide = { dy: [[ts, H * 1.1], [ts + n.slide_dur, 0, 'outCubic']], rot: [[ts, 6], [ts + n.slide_dur, 0, 'outCubic']] };
    const plate = E.img(n.desk) ? E.plate(n.desk, { z: 1.12 }) : { kind: 'procedural', gen: 'sc_page', color: '#2A1E16', fit: 'cover', z: 1.12, at: [0.5, 0.5], opaque: true };
    layers.push(Object.assign(plate, { id: n.id + '_desk', in: t0, at_t: t0, cover_from: t0, dof: false, order: 0, fade_in: 0.35 }));
    layers.push({ id: n.id + '_back', kind: 'procedural', gen: 'sc_folder_back', fw, fh, w: fw, h: fh + 70, x: fx0, y: fy0 - 35, z: 1, anchor: [0.5, 0.5], in: t0, dof: false, order: 1,
      shadow: { blur: 30, dx: 16, dy: 24, alpha: 0.6 }, keys: clone(slide), tags: ['prop'] });
    layers.push({ id: n.id + '_sheet', kind: 'procedural', gen: 'sc_page', color: '#E8E1D0', noise: 0.03, fibres: false, vig: 0.12, w: fw * 0.9, h: fh * 0.86, x: fx0 + 6, y: fy0 + 14, z: 1, anchor: [0.5, 0.5],
      rot: 1.2, in: t0, dof: false, order: 1.1, shadow: { blur: 8, dx: 4, dy: 6, alpha: 0.35 }, keys: clone(slide), tags: ['prop'] });
    sfx.push({ t: +(ts + 0.1).toFixed(3), sound: 'paper_whoosh', db: -12 }, { t: +(ts + n.slide_dur - 0.05).toFixed(3), sound: 'paper_slap', db: -12 });
    n.cards.forEach((c, i) => {
      const tc = t0 + fin(c.t, 0.8 + i * 0.2), im = E.img(c.src), w = fin(c.w, 360), off = c.off || [0, 0];
      layers.push({ id: `${n.id}_c${i}`, kind: im ? 'image' : 'procedural', src: im ? c.src : undefined, gen: im ? undefined : (c.gen || 'sc_silhouette'), color: c.color, variant: c.variant,
        w, h: im ? undefined : w * 1.15, x: fx0 + off[0], y: fy0 + off[1], z: 1, rot: fin(c.rot, 0), anchor: [0.5, 0.5], in: tc - 1e-3, dof: false, order: 1.2 + i * 0.01,
        border: im && !im.alpha && c.border !== false ? { px: 8, color: '#EFE8DA', radius: 2 } : undefined, shadow: { blur: 10, dx: 8, dy: 12, alpha: 0.5 },
        keys: { scale: [[tc, 1.3], [tc + 2 / 12, 1, 'outCubic']], op: [[tc, 0.2], [tc + 1 / 12, 1, 'hold']], rot: [[tc, fin(c.spin, 8)], [tc + 2 / 12, 0, 'outCubic']] }, tags: ['card'] });
      sfx.push({ t: +tc.toFixed(3), sound: i % 3 === 2 ? 'shutter' : 'paper_slap', db: -16 });
    });
    const tcl = t0 + n.close_at;
    layers.push({ id: n.id + '_cover', kind: 'procedural', gen: 'sc_flipcover', fw, fh, close_at: tcl, close_dur: n.close_dur, w: fw * 2, h: fh + 70, x: spine, y: fy0 - 35, z: 1,
      anchor: [0.5, 0.5], in: t0, dof: false, order: 2, keys: clone(slide), tags: ['prop'] });
    sfx.push({ t: +(tcl + 0.05).toFixed(3), sound: 'paper_whoosh', db: -11 }, { t: +(tcl + n.close_dur).toFixed(3), sound: 'book_close', db: -8 });
    const tl = t0 + n.label_at, lx = fx0 - fw * 0.38 + 10, ly = fy0 - fh / 2 + fh * 0.47;
    layers.push({ id: n.id + '_label', kind: 'text', text: n.label, font: 'Courier Prime', weight: 700, size: 40, color: '#231A12', tracking: 2.5, anchor: [0, 0.5], x: lx + 18, y: ly - 18, z: 1,
      in: tl - 1e-3, dof: false, order: 3, reveal: { mode: 'typewriter', t0: tl, per: 1 / 26, cursor: false }, tags: ['text'] });
    if (n.label2) layers.push({ id: n.id + '_label2', kind: 'text', text: n.label2, font: 'Courier Prime', weight: 700, size: 34, color: '#231A12', tracking: 2, anchor: [0, 0.5], x: lx + 18, y: ly + 36, z: 1,
      in: tl + 0.5, dof: false, order: 3, reveal: { mode: 'typewriter', t0: tl + 0.5, per: 1 / 30, cursor: false }, tags: ['text'] });
    sfx.push({ t: +tl.toFixed(3), sound: 'typing', db: -15, dur: +((n.label.length + (n.label2 || '').length) / 28 + 0.5).toFixed(2) });
    const tst = t0 + n.stamp_at, sw = n.stamp_w;
    layers.push({ id: n.id + '_stamp', kind: 'procedural', gen: 'stamp', text: n.stamp, color: n.stamp_color, font: 'Courier Prime', w: sw, h: sw * 0.24, x: fx0 + fw * 0.06, y: fy0 + fh * 0.30, z: 1,
      rot: n.stamp_rot, anchor: [0.5, 0.5], in: tst - 1e-3, dof: false, order: 3.2, blend: 'multiply', op: 0.95, tags: ['fx', 'stamp'],
      keys: { scale: [[tst, 2.3], [tst + 0.1, 1, 'outQuart']], op: [[tst, 0.2], [tst + 0.04, 1]] } });
    SC.shakes.push({ t0: tst + 0.1, t1: tst + 0.1 + 2 / 30, amp: 11 }); SC.flashes.push({ t0: tst + 0.1, t1: tst + 0.35, a: 0.18, color: '#FFE6D0' });
    sfx.push({ t: +(tst + 0.08).toFixed(3), sound: 'stamp', db: -5 }, { t: +(tst + 0.1).toFixed(3), sound: 'sub_boom', db: -12 });
    SC.iris.push({ t0: t0 + n.iris_at, t1: t0 + n.iris_at + n.iris_dur, r1: 0, feather: 0.5, ease: 'inOutSine', amt: 1 });
    camera.push({ t: t0, x: 0, y: 0, sx: 0, sy: 0, zoom: 1, d: 0, rot: 0, ease: 'hold' },
      { t: t0 + 1e-4, dur: n.recenter_at, ease: 'linear', zmul: 1 + n.push * n.recenter_at },
      { t: t0 + n.recenter_at, dur: n.dur - n.recenter_at, ease: 'smooth', x: n.recenter[0], y: n.recenter[1], zmul: 1 + n.push * (n.dur - n.recenter_at) * 1.6 });
    return { layers, camera, sfx };
  },
};

// ── 16. black ink: a title inside the ink that tears open WITH it; the ink portrait card with a long push ──────────
// Both reuse EMBER's arrival-time ink fields (GEN.ember_ink, registered in XC.EMBER.EM.fields) — the EMBER pack must be
// in the bundle. Fields are pure functions of t, built once.
function emberField(id, spec, w, h, maxw) {
  const EM = XC.EMBER; if (!EM) return null;
  const asp = w / h, fw = Math.max(64, Math.min(fin(maxw, 960), Math.round(w))), fh = Math.max(36, Math.round(fw / asp));
  EM.EM.fields[id] = Object.assign({ fw, fh, asp, seed: U.strHash(id) % 9973 + 1 }, spec);
  return id;
}
function blackInkSpec(t, o, k = 1) {                      // the hairy white-rimmed black ink that swallows the frame
  return { seeds: [{ u: o[0], v: o[1], t0: t, R: 1.95, tau: 0.85 * k, rough: 0.42, rf: 3.2, hair: 0.55, hair_n: 44, hair_r0: 0.07, hair_r1: 0.3 },
    { u: cl(o[0] + 0.2, 0, 1), v: cl(o[1] - 0.3, 0, 1), t0: t + 0.16 * k, R: 0.9, tau: 0.6 * k, rough: 0.4, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 },
    { u: cl(o[0] - 0.28, 0, 1), v: cl(o[1] + 0.12, 0, 1), t0: t + 0.26 * k, R: 0.9, tau: 0.6 * k, rough: 0.4, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 }],
    warp: 0.055, hf: 0.007, hff: 70, specks: 36, speck_px: 4, speck_lead: 0.14, hairs: 280, hair_len: 0.07, hair_w: 3.2, hair_white: 0.12 };
}
SK.sc_ink_tear = {
  family: 'transition', dur: 0.6, inputs: ['the black ink that covers the frame (EMBER ink, screen)', 'optional title shown inside the ink'],
  doc: 'The black ink that swallowed the frame tears open left to right (ragged holes, a white rim, hairs) onto the next world underneath; a title living inside the ink tears away with it.',
  params: { tear_dur: 0.6, angle: 8, clean_at: 0.92, ink_field: null, title: null, holes: 7, end_tag: null },
  example: { skill: 'sc_ink_tear', t: 4, tear_dur: 0.6 },
  expand(n, E) {
    const t = n.t, fid = n.id + '_tear', hr = E.rng(n.id + 'holes'), holes = [], layers = [];
    for (let k = 0; k < n.holes; k++) { const u = 0.12 + 0.8 * k / Math.max(1, n.holes - 1) + (hr() - 0.5) * 0.08, v = 0.15 + hr() * 0.7;
      holes.push({ u, v, t0: t + n.tear_dur * (u * 0.92 + 0.12 * (v - 0.5)) - 0.06, R: 0.12 + hr() * 0.1, tau: 0.16, rough: 0.5, rf: 4, hair: 0.35 }); }
    if (!emberField(fid, { sweep: { t0: t, dur: n.tear_dur, angle: n.angle, wobble: 0.15, bias_v: 0.12 }, seeds: holes, warp: 0.07, hf: 0.01, hff: 60, specks: 24, speck_px: 5,
      speck_lead: 0.06, hairs: 130, hair_len: 0.035, hair_w: 2.2, hair_white: 0.1 }, W, H, 960)) return {};
    const tc = ft(t + n.tear_dur * n.clean_at);
    for (const L of E.find('ink', t)) if (L.ink && L.space === 'screen') { L.ink.tear = fid; E.end(L, tc - 2e-4); }
    if (n.end_tag) for (const L of E.find(n.end_tag, t)) E.end(L, t + 0.02);
    if (n.title && n.ink_field) {
      const T = Object.assign({ id: n.id + '_title', kind: 'text', space: 'screen', x: W / 2, y: H / 2, anchor: [0.5, 0.5], align: 'center', dof: false, order: 1 }, clone(n.title));
      const matte = { id: n.id + '_tm', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'matte', fields: [n.ink_field], tear: fid, soft: 0.05 }, space: 'screen', x: W / 2, y: H / 2,
        w: W, h: H, anchor: [0.5, 0.5], in: fin(T.in, t - 4), out: tc, blend: 'destination-in', dof: false, order: 5 };
      layers.push({ id: n.id + '_tg', kind: 'group', isolate: true, space: 'screen', children: [T, matte], in: fin(T.in, t - 4), out: tc, order: 130, z: 1, tags: ['title'] });
    }
    return { layers, sfx: [{ t, sound: 'paper_tear', db: -9 }, { t: t + 0.05, sound: 'whoosh_deep', db: -12 }] };
  },
};
SK.sc_ink_portrait = {
  family: 'person', dur: 10, inputs: ['photo (a real portrait / the real place)', 'title lines (EB Garamond) + payoff line'],
  doc: 'Black ink bursts over the scene; the real photo appears inside the ink on the right (scale 1.25 → 1, blur 10 → 0) and keeps pushing slowly for the whole hold; the left third stays ink with a dark pool for the glowing serif title and an orange payoff line, word by word.',
  params: { photo: 'portrait', focus: [0.5, 0.5], photo_x: 0.69, photo_h: 1.05, origin: [0.66, 0.62], gate: [0.36, 0.47], lag: 0.18, tone: 'ember', push: 0.06,
    title: null, payoff: null, flicker: 0.1, order: 100 },
  example: { skill: 'sc_ink_portrait', t: 0, dur: 8, photo: 'grave' },
  expand(n, E) {
    const t = n.t, t1 = t + n.dur, layers = [], sfx = [], fid = emberField(n.id + '_f', blackInkSpec(t, n.origin), W, H, 960);
    if (!fid) return {};
    layers.push({ id: n.id + '_ink', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'ink', fields: [fid], full: true, rim_alpha: 0.42 }, space: 'screen', x: W / 2, y: H / 2, w: W, h: H,
      anchor: [0.5, 0.5], in: t, out: t1, order: n.order, dof: false, tags: ['ink', 'card'] });
    const ph = n.photo_h * H, pk = [[t, 1.25], [t + 0.9, 1.0, 'outCubic'], [t1, 1 + n.push, 'linear']];
    const photo = { id: n.id + '_photo', kind: 'image', src: n.photo, space: 'screen', x: n.photo_x * W, y: H / 2, h: ph, anchor: [0.5, 0.5], focus: n.focus, grade: n.tone || undefined,
      in: t, out: t1, dof: false, keys: { scale: pk, blur: [[t, 10], [t + 0.9, 0, 'outCubic']] }, order: 0 };
    const lights = [];
    if (n.flicker > 0) { const r = U.rng(n.id + 'fl'), op = []; for (let tt = t; tt <= t1; tt += 1 / 12) op.push([+tt.toFixed(4), 1 - n.flicker * (0.5 + 0.5 * Math.sin(tt * 5.3) * Math.sin(tt * 2.1 + 1)) - 0.06 * r(), 'smooth']);
      lights.push({ id: n.id + '_lamp', kind: 'leak', space: 'screen', x: n.photo_x * W - 0.1 * W, y: H * 0.22, r: H * 0.75, color: '#FFB25E', alpha: 0.32, squash: 0.9, blend: 'screen', in: t, out: t1, order: 0.5, keys: { op } }); }
    const matte = { id: n.id + '_matte', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'matte', fields: [fid], lag: n.lag, gate: n.gate, soft: 0.06 }, space: 'screen', x: W / 2, y: H / 2,
      w: W, h: H, anchor: [0.5, 0.5], in: t, blend: 'destination-in', dof: false, order: 1 };
    layers.push({ id: n.id + '_portrait', kind: 'group', isolate: true, space: 'screen', children: [photo].concat(lights, [matte]), in: t, out: t1, order: n.order + 1, z: 1, tags: ['card'] });
    layers.push({ id: n.id + '_pool', kind: 'procedural', gen: GEN.ember_scrim ? 'ember_scrim' : 'gradient', strength: 0.62, space: 'screen', x: 0.27 * W, y: 0.5 * H, w: 1.05 * W, h: 1.25 * H,
      anchor: [0.5, 0.5], in: t + 0.3, out: t1, fade_in: 0.6, dof: false, order: n.order + 1.5, tags: ['card'] });
    for (const T of [n.title, n.payoff]) if (T) layers.push(Object.assign({ kind: 'text', space: 'screen', dof: false, order: n.order + 2, out: t1, tags: ['text', 'card'] }, clone(T)));
    sfx.push({ t: t - 1.0, sound: 'riser', db: -14 }, { t, sound: 'whoosh_deep', db: -10 });
    return { layers, sfx };
  },
};
SK.sc_ink_out = {
  family: 'transition', dur: 0.8, inputs: ['composition'],
  doc: 'Black hairy ink regrows over the whole frame from a corner until it is black (the end of a chapter).',
  params: { origin: [0.92, 0.1], until: null, order: 140 },
  example: { skill: 'sc_ink_out', t: 3, dur: 0.8 },
  expand(n, E) {
    const t = n.t, d = n.dur, o = n.origin, fid = emberField(n.id + '_f', Object.assign(blackInkSpec(t, o), { seeds: [
      { u: o[0], v: o[1], t0: t, R: 2.0, tau: d * 0.42, rough: 0.4, hair: 0.9 }, { u: 0.98, v: 0.7, t0: t + d * 0.15, R: 1.4, tau: d * 0.4, rough: 0.4, hair: 0.8 },
      { u: 0.45, v: -0.02, t0: t + d * 0.2, R: 1.3, tau: d * 0.4, rough: 0.4, hair: 0.8 }, { u: 0.05, v: 0.95, t0: t + d * 0.32, R: 1.2, tau: d * 0.4, rough: 0.45, hair: 0.7 }] }), W, H, 960);
    if (!fid) return {};
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'ember_ink', ink: { mode: 'ink', fields: [fid], full: true, rim_alpha: 0.38 }, space: 'screen', x: W / 2, y: H / 2, w: W, h: H,
      anchor: [0.5, 0.5], in: t, out: n.until != null ? +n.until : t + d + 8, order: n.order, dof: false, tags: ['ink', 'ink_cover'] }], sfx: [{ t: t - 0.6, sound: 'riser', db: -14 }, { t, sound: 'ink_swell', db: -12 }] };
  },
};

// XC.selftest() expands every skill with its defaults in a sandbox (node ids selftest_*): its registry side effects
// (step windows, iris, shakes …) must not leak into that page's clock — snapshot and restore around those nodes.
for (const id of Object.keys(SK)) {
  if (!id.startsWith('sc_') || SK[id]._scWrapped) continue;
  const ex = SK[id].expand; SK[id]._scWrapped = true;
  SK[id].expand = function (n, E) {
    if (!String(n.id || '').startsWith('selftest_')) return ex.call(this, n, E);
    const snap = {}; for (const k in SC) snap[k] = SC[k].slice();
    try { return ex.call(this, n, E); } finally { for (const k in SC) SC[k] = snap[k]; }
  };
}

XC.showcase = { SC, stepT, version: '1.0' };
})();
