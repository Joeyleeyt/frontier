// xedit/js/skills_pages.js — PAGES pack: commentary documentaries built from REAL page captures (YouTube channel /
// watch / comment pages, X posts) on a tilted 3D page plane — the r14 devices (EditorHumaid's Jake Doolittle edit).
// Study: frontier_refs/xedit/study/r14 (STUDY.md, skills.json). Captures + element boxes: xedit/pagecap.py.
//
// What the pack adds without touching core.js:
//  • a projective PAGE PLANE. Canvas2D has no perspective, so each surface is drawn through a homography as a triangle
//    mesh (every triangle the exact affine of its 3 projected corners, clip grown 0.7 px → no cracks, edges shared).
//    Camera per surface: look-at point (x, y in page px), zoom (screen px per page px there), rx (top recedes) /
//    ry (right side recedes) / rz (roll) in degrees, sx / sy (screen px), persp (focal px), op.
//  • everything a surface shows (captures, typed date, isolated avatar, highlights, brush, colorize, typed title,
//    progress race, selection, censor blur) is composited in PAGE space first (a window canvas at the needed
//    resolution), so a highlight can never slip off its words when the plane tilts.
//  • own depth of field (quarter-res blur through a depth-gradient mask, a sharp band around the focus line) and own
//    motion smear along the camera's screen motion (core's adaptive blur cannot see inside a canvas).
//  • ONE screen-space procedural layer (gen 'pg_dyn') redrawn in XC.HOOK.pre — every frame a pure function of t.
//  • screen texture: fine horizontal scanlines (XC.HOOK.post); grade presets pg_teal / pg_white; the slow end dim.
// Spec data: S.pages = {id: {img, w, h, theme, bg, boxes {k: [x,y,w,h]}, words {k: [[x,y,w,h,word]…]}, chars {…},
// lines {…}}} (pagecap JSON, PNG px). Ids r06 owns (type_date, dip_black) are not reused: type_date_follow, pg_dim_end.
// A page may be drawn smaller than its image (w < image width): a hi-res scan registered over the picture of it inside
// a captured page (pages: [{page: 'article'}, {page: 'scan', x, y}], kcap ≥ image px per page px for close-ups).
// WW2 additions (ww2_pages): marker X / strike on page words (red_x_strike with surface + box), marker_circle, photo
// cards (icon_card_pop img), number_race (an integer counter in the page's own glyphs), ui_isolate_reveal keep / with.
// Template use (xedit/library/pages.json): cameras may name a BOX instead of page px — {at: 'hl', fit: 0.6 (box width =
// 0.6 frame) | fit_h | zoom, ax / ay (point inside the box, 0..1), fdx / fdy (where it sits: frame fractions from the
// centre)} in screen_plane_3d cam keys, pg_camera, s_curve_travel / ui_isolate_reveal `to`, icon_card_pop from_page /
// follow, focus ('box' or [[t, 'box'], …]); type_date_follow {at, screens}. A page missing from S.pages falls back to
// its image (w, h from S.image_info; no boxes). Grounds are a list (one per pg_ground node: composed templates).
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, HOOK = XC.HOOK, PRESET = XC.PRESET, EASE = XC.EASE;
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr } = U;
const ease = U.ease, kv = U.kv, normKeys = U.normKeys, splice = U.splice;
const TAU = Math.PI * 2, DEG = Math.PI / 180, FPS = 30;
const clone = o => JSON.parse(JSON.stringify(o == null ? {} : o));
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const ctx2 = c => { const x = c.getContext('2d'); x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; return x; };
const rst = x => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; x.shadowOffsetX = 0; x.shadowOffsetY = 0; };
const flush = c => { try { c.getContext('2d').getImageData(0, 0, 1, 1); } catch (e) { /* 0-size */ } return c; };

// ── registry (filled by expand() once per page build; selftest expands into a throw-away one) ───────────────────
const newReg = () => ({ on: false, surf: {}, order: [], items: [], screen: [], back: [], moves: [], seq: 0, dyn: false,
  IMG: {}, ready: false, scan: null, post: [] });
let PG = newReg(), SB = null;
const R = E => (E && E.sandbox) ? (SB || (SB = newReg())) : PG;
const uid = (r, p) => `${p}_${++r.seq}`;
const PAGES = () => (typeof S !== 'undefined' && S && S.pages) || {};
function pageOf(id) {
  const p = PAGES()[id]; if (p) return p;
  const S_ = (typeof S !== 'undefined' && S) || null, info = S_ && S_.image_info && S_.image_info[id];
  if (!S_ || !info || !(S_.images && S_.images[id])) return null;            // a picture without its pagecap sidecar: the plane only
  const rec = { img: id, w: info.w, h: info.h, theme: 'light', boxes: {}, words: {}, chars: {}, lines: {}, _synth: true };
  (S_.pages = S_.pages || {})[id] = rec; warnPG(`page ${id}: no pagecap record (spec.pages) — drawn without boxes`); return rec;
}
function pbox(page, key) { const p = pageOf(page); if (!p) return null; if (Array.isArray(key)) return key; return (p.boxes || {})[key] || null; }
function pwords(page, key) { const p = pageOf(page); if (!p) return null; if (Array.isArray(key)) return key; return (p.words || {})[key] || null; }
function pchars(page, key) { const p = pageOf(page); if (!p) return null; if (Array.isArray(key)) return key; return (p.chars || {})[key] || null; }

// ── images (decoded before core's build, like intel_c) + fonts ─────────────────────────────────────────────────
const MINE = new Set(['screen_plane_3d', 's_curve_travel', 'ui_isolate_reveal', 'type_date_follow', 'highlighter_swipe', 'brush_marker',
  'colorize_on_name', 'type_on_page_text', 'progress_race', 'counter_scrub', 'icon_card_pop', 'red_x_strike', 'selection_highlight',
  'censor_blur', 'pg_dim_end', 'pg_look', 'pg_ground', 'pg_camera', 'pg_hold', 'marker_circle', 'number_race']);
const _build = XC.build;
XC.build = function () {
  const tl = (typeof S !== 'undefined' && S && S.timeline) || [];
  if (!tl.some(n => n && MINE.has(n.skill))) return _build();          // not a PAGES spec: core as is
  const ids = new Set(), imgs = (typeof S !== 'undefined' && S && S.images) || {};
  const want = v => { if (typeof v === 'string' && imgs[v]) ids.add(v); };
  for (const p of Object.values(PAGES())) { want(p.img); if (p.parts) { want(p.parts.plate_img); want(p.parts.atlas_img); } }   // + a counter's plate / glyph atlas
  for (const n of ((typeof S !== 'undefined' && S && S.timeline) || [])) {
    if (!n || !MINE.has(n.skill)) continue;
    for (const v of Object.values(n)) { want(v); if (v && typeof v === 'object' && !Array.isArray(v)) for (const w of Object.values(v)) want(w); }
  }
  const jobs = [];
  for (const id of ids) {
    if (PG.IMG[id]) continue;
    jobs.push(new Promise(res => { const im = new Image();
      im.onload = () => { PG.IMG[id] = im; (im.decode ? im.decode() : Promise.resolve()).then(() => res(), () => res()); };
      im.onerror = () => res(); im.src = imgs[id]; }));
  }
  const fams = ((typeof S !== 'undefined' && S && S.pg_fonts) || ['700 120px "Lora"', '600 120px "Lora"']);
  if (document.fonts && document.fonts.load) for (const f of fams) jobs.push(document.fonts.load(f).catch(() => null));
  window.__wait = Promise.all(jobs).then(() => { _build(); return window.__wait; });
};
const IMGOF = id => PG.IMG[id] || null;

// ── numbers ────────────────────────────────────────────────────────────────────────────────────────────────────
function vnoise(n, seed, scale) {                              // 1-D value noise, cosine between knots
  const r = U.rng(seed), kn = []; for (let i = 0; i < n / scale + 3; i++) kn.push(r() * 2 - 1);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), q = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = kn[k] * (1 - q) + kn[k + 1] * q; }
  return out;
}
// asymmetric S-curve (s_curve_travel): power-n ease-in up to a, power-m ease-out after, velocity matched at a
function sCurve(a, n, m) {
  a = cl(a, 0.05, 0.95); const v = 1 / (a / n + (1 - a) / m), A = v / (n * Math.pow(a, n - 1)), B = v / (m * Math.pow(1 - a, m - 1));
  return x => x <= 0 ? 0 : x >= 1 ? 1 : x < a ? A * Math.pow(x, n) : 1 - B * Math.pow(1 - x, m);
}
function sCurveName(a, n, m) { const k = `pgs_${(+a).toFixed(3)}_${(+n).toFixed(2)}_${(+m).toFixed(2)}`; if (!EASE[k]) EASE[k] = sCurve(+a, +n, +m); return k; }

// ── the camera of a surface ────────────────────────────────────────────────────────────────────────────────────
const CF = ['x', 'y', 'zoom', 'rx', 'ry', 'rz', 'sx', 'sy', 'op'];
const CDEF = { x: 0, y: 0, zoom: 1, rx: 0, ry: 0, rz: 0, sx: 0, sy: 0, op: 1 };
const REL = { dx: 'x', dy: 'y', drx: 'rx', dry: 'ry', drz: 'rz', dsx: 'sx', dsy: 'sy' };
function compileSurface(sf) {
  const K = {}; for (const f of CF) K[f] = null;
  const base = (sf.cam || []).map(k => Array.isArray(k) ? { t: +k[0], v: k[1] || {}, e: k[2] } : { t: +k.t, v: k, e: k.ease });
  for (const k of base) for (const f of CF) if (k.v[f] !== undefined) K[f] = splice(K[f], [[k.t, k.v[f], k.e || 'smooth']], CDEF[f]);
  for (const e of sf.moves) {
    const t = fin(e.t, 0), dur = fin(e.dur, 0);
    for (const f of CF) {
      let v = e[f];
      for (const r in REL) if (REL[r] === f && e[r] !== undefined && e[r] !== null) v = { rel: +e[r] };
      if (f === 'zoom' && e.zmul !== undefined) v = { mul: +e.zmul };
      if (v === undefined) continue;
      if (dur > 0) K[f] = splice(K[f], [[t, null], [t + dur, v, e.ease || 'smooth']], CDEF[f]);
      else K[f] = splice(K[f], [[t, v, e.ease || 'hold']], CDEF[f]);
    }
  }
  sf.K = K;
}
function camOf(sf, t, o) {
  o = o || {}; const K = sf.K || {};
  for (const f of CF) o[f] = K[f] ? kv(K[f], t, CDEF[f]) : CDEF[f];
  const d = sf.drift, dt = t - sf.t0;
  if (d) { o.x += fin(d.x, 0) * dt; o.y += fin(d.y, 0) * dt; o.zoom *= Math.exp(fin(d.zoom, 0) * dt); o.rz += fin(d.rz, 0) * dt; }
  o.t = t; return o;
}
// homography plane (u, v) → screen. Rotation: yaw ry (right side recedes), pitch rx (top recedes), roll rz.
function homog(c, focal, P) {
  P = P || {};
  const f = focal, Zc = f / Math.max(1e-4, c.zoom);
  const cx = Math.cos(c.rx * DEG), sx = Math.sin(c.rx * DEG), cy = Math.cos(c.ry * DEG), sy = Math.sin(c.ry * DEG);
  const cz = Math.cos(c.rz * DEG), sz = Math.sin(c.rz * DEG);
  P.a = cy * cz - sy * sx * sz; P.b = -cx * sz; P.c = cy * sz + sy * sx * cz; P.d = cx * cz; P.e = sy * cx; P.g = -sx;
  P.f = f; P.Zc = Zc; P.ox = W / 2 + c.sx; P.oy = H / 2 + c.sy; P.x0 = c.x; P.y0 = c.y; P.zoom = c.zoom;
  // H (plane rel. look-at → homogeneous screen) and its inverse
  const h = [P.ox * P.e + f * P.a, P.ox * P.g + f * P.b, P.ox * Zc, P.oy * P.e + f * P.c, P.oy * P.g + f * P.d, P.oy * Zc, P.e, P.g, Zc];
  const A = h[4] * h[8] - h[5] * h[7], B = -(h[3] * h[8] - h[5] * h[6]), C = h[3] * h[7] - h[4] * h[6];
  const det = h[0] * A + h[1] * B + h[2] * C || 1e-12;
  P.Hi = [A / det, -(h[1] * h[8] - h[2] * h[7]) / det, (h[1] * h[5] - h[2] * h[4]) / det,
          B / det, (h[0] * h[8] - h[2] * h[6]) / det, -(h[0] * h[5] - h[2] * h[3]) / det,
          C / det, -(h[0] * h[7] - h[1] * h[6]) / det, (h[0] * h[4] - h[1] * h[3]) / det];
  P.flat = Math.abs(c.rx) < 0.02 && Math.abs(c.ry) < 0.02;
  return P;
}
function toScreen(P, u, v, o) {
  const X0 = u - P.x0, Y0 = v - P.y0, Z = P.e * X0 + P.g * Y0 + P.Zc;
  const z = Math.max(Z, P.Zc * 0.05);
  o.x = P.ox + P.f * (P.a * X0 + P.b * Y0) / z; o.y = P.oy + P.f * (P.c * X0 + P.d * Y0) / z; o.z = Z; return o;
}
function toPlane(P, px, py, o) {
  const h = P.Hi, X = h[0] * px + h[1] * py + h[2], Y = h[3] * px + h[4] * py + h[5], w = h[6] * px + h[7] * py + h[8];
  const ww = Math.abs(w) < 1e-9 ? 1e-9 : w; o.u = X / ww + P.x0; o.v = Y / ww + P.y0; o.ok = w > 0; return o;
}
const depthAt = (P, u, v) => P.e * (u - P.x0) + P.g * (v - P.y0) + P.Zc;

// ── drawing a window canvas through the homography (triangle mesh) ──────────────────────────────────────────────
// src = window canvas; srcK = window px per plane px; the window covers plane [u0, u0 + uw] × [v0, v0 + vh]
let MESHMODE = 'clip';
const _q = { x: 0, y: 0, z: 0 }, MESH = { xs: new Float32Array(600), ys: new Float32Array(600), ok: new Uint8Array(600) };
function tri(ctx, src, s0x, s0y, s1x, s1y, s2x, s2y, d0x, d0y, d1x, d1y, d2x, d2y) {
  const den = s0x * (s1y - s2y) + s1x * (s2y - s0y) + s2x * (s0y - s1y); if (Math.abs(den) < 1e-9) return;
  const a = (d0x * (s1y - s2y) + d1x * (s2y - s0y) + d2x * (s0y - s1y)) / den;
  const b = (d0y * (s1y - s2y) + d1y * (s2y - s0y) + d2y * (s0y - s1y)) / den;
  const c = (d0x * (s2x - s1x) + d1x * (s0x - s2x) + d2x * (s1x - s0x)) / den;
  const d = (d0y * (s2x - s1x) + d1y * (s0x - s2x) + d2y * (s1x - s0x)) / den;
  const e = (d0x * (s1x * s2y - s2x * s1y) + d1x * (s2x * s0y - s0x * s2y) + d2x * (s0x * s1y - s1x * s0y)) / den;
  const f = (d0y * (s1x * s2y - s2x * s1y) + d1y * (s2x * s0y - s0x * s2y) + d2y * (s0x * s1y - s1x * s0y)) / den;
  const mx = (d0x + d1x + d2x) / 3, my = (d0y + d1y + d2y) / 3, grow = (x, y) => { const dx = x - mx, dy = y - my, l = Math.hypot(dx, dy) || 1; return [x + dx / l * 0.75, y + dy / l * 0.75]; };
  const p0 = grow(d0x, d0y), p1 = grow(d1x, d1y), p2 = grow(d2x, d2y);
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]); ctx.lineTo(p2[0], p2[1]); ctx.closePath(); ctx.clip();
  ctx.setTransform(a, b, c, d, e, f); ctx.drawImage(src, 0, 0); ctx.restore();
}
let PAT = null, PATSRC = null;
const _dm = (typeof DOMMatrix !== 'undefined') ? new DOMMatrix() : null;
function triPat(ctx, s0x, s0y, s1x, s1y, s2x, s2y, d0x, d0y, d1x, d1y, d2x, d2y) {     // fill the triangle with the window texture
  const den = s0x * (s1y - s2y) + s1x * (s2y - s0y) + s2x * (s0y - s1y); if (Math.abs(den) < 1e-9) return;
  _dm.a = (d0x * (s1y - s2y) + d1x * (s2y - s0y) + d2x * (s0y - s1y)) / den;
  _dm.b = (d0y * (s1y - s2y) + d1y * (s2y - s0y) + d2y * (s0y - s1y)) / den;
  _dm.c = (d0x * (s2x - s1x) + d1x * (s0x - s2x) + d2x * (s1x - s0x)) / den;
  _dm.d = (d0y * (s2x - s1x) + d1y * (s0x - s2x) + d2y * (s1x - s0x)) / den;
  _dm.e = (d0x * (s1x * s2y - s2x * s1y) + d1x * (s2x * s0y - s0x * s2y) + d2x * (s0x * s1y - s1x * s0y)) / den;
  _dm.f = (d0y * (s1x * s2y - s2x * s1y) + d1y * (s2x * s0y - s0x * s2y) + d2y * (s0x * s1y - s1x * s0y)) / den;
  PAT.setTransform(_dm); ctx.fillStyle = PAT;
  const mx = (d0x + d1x + d2x) / 3, my = (d0y + d1y + d2y) / 3, g = 0.7;
  const e0 = Math.hypot(d0x - mx, d0y - my) || 1, e1 = Math.hypot(d1x - mx, d1y - my) || 1, e2 = Math.hypot(d2x - mx, d2y - my) || 1;
  ctx.beginPath(); ctx.moveTo(d0x + (d0x - mx) / e0 * g, d0y + (d0y - my) / e0 * g); ctx.lineTo(d1x + (d1x - mx) / e1 * g, d1y + (d1y - my) / e1 * g);
  ctx.lineTo(d2x + (d2x - mx) / e2 * g, d2y + (d2y - my) / e2 * g); ctx.closePath(); ctx.fill();
}
function drawPlane(ctx, P, src, srcK, u0, v0, uw, vh, cellPx) {
  if (P.flat) {                                    // no tilt: one exact affine (rotation + scale)
    const k = P.f / P.Zc / srcK, cz = P.a, sz = P.c;   // a = cos rz, c = sin rz when flat
    toScreen(P, u0, v0, _q); ctx.setTransform(cz * k, sz * k, -sz * k, cz * k, _q.x, _q.y);
    ctx.drawImage(src, 0, 0); ctx.setTransform(1, 0, 0, 1, 0, 0); return 1;
  }
  // grid size from the projected extent
  const pts = [[u0, v0], [u0 + uw, v0], [u0, v0 + vh], [u0 + uw, v0 + vh]].map(([u, v]) => { toScreen(P, u, v, _q); return [_q.x, _q.y]; });
  const ext = Math.max(Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]), Math.hypot(pts[3][0] - pts[2][0], pts[3][1] - pts[2][1]));
  const exty = Math.max(Math.hypot(pts[2][0] - pts[0][0], pts[2][1] - pts[0][1]), Math.hypot(pts[3][0] - pts[1][0], pts[3][1] - pts[1][1]));
  const nx = Math.max(1, Math.min(20, Math.ceil(ext / cellPx))), ny = Math.max(1, Math.min(20, Math.ceil(exty / cellPx)));
  const xs = MESH.xs, ys = MESH.ys, ok = MESH.ok;
  PAT = (_dm && MESHMODE !== 'clip') ? ctx.createPattern(src, 'no-repeat') : null;
  for (let j = 0; j <= ny; j++) for (let i = 0; i <= nx; i++) {
    const k = j * (nx + 1) + i; toScreen(P, u0 + uw * i / nx, v0 + vh * j / ny, _q); xs[k] = _q.x; ys[k] = _q.y; ok[k] = _q.z > P.Zc * 0.06 ? 1 : 0; }
  let n = 0;
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const k00 = j * (nx + 1) + i, k10 = k00 + 1, k01 = k00 + nx + 1, k11 = k01 + 1;
    if (!(ok[k00] && ok[k10] && ok[k01] && ok[k11])) continue;
    const bx0 = Math.min(xs[k00], xs[k10], xs[k01], xs[k11]), bx1 = Math.max(xs[k00], xs[k10], xs[k01], xs[k11]);
    const by0 = Math.min(ys[k00], ys[k10], ys[k01], ys[k11]), by1 = Math.max(ys[k00], ys[k10], ys[k01], ys[k11]);
    if (bx1 < -2 || by1 < -2 || bx0 > W + 2 || by0 > H + 2) continue;
    const s0x = uw * i / nx * srcK, s1x = uw * (i + 1) / nx * srcK, s0y = vh * j / ny * srcK, s1y = vh * (j + 1) / ny * srcK;
    if (PAT) { triPat(ctx, s0x, s0y, s1x, s0y, s1x, s1y, xs[k00], ys[k00], xs[k10], ys[k10], xs[k11], ys[k11]);
      triPat(ctx, s0x, s0y, s1x, s1y, s0x, s1y, xs[k00], ys[k00], xs[k11], ys[k11], xs[k01], ys[k01]); }
    else { tri(ctx, src, s0x, s0y, s1x, s0y, s1x, s1y, xs[k00], ys[k00], xs[k10], ys[k10], xs[k11], ys[k11]);
      tri(ctx, src, s0x, s0y, s1x, s1y, s0x, s1y, xs[k00], ys[k00], xs[k11], ys[k11], xs[k01], ys[k01]); }
    n += 2;
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  return n;
}

// ── shared canvases ────────────────────────────────────────────────────────────────────────────────────────────
let F = null, FX = null, SMALL = null, SMX = null, TMP = null, TMX = null, HALF = null, HAX = null, ACC = null, ACX = null, GROUND = null, SCAN = null;
function canvases() {
  if (F) return;
  F = canvas(W, H); FX = ctx2(F);
  SMALL = canvas(W / 4, H / 4); SMX = ctx2(SMALL);
  TMP = canvas(W, H); TMX = ctx2(TMP);
  HALF = canvas(W / 2, H / 2); HAX = ctx2(HALF);
  ACC = canvas(W, H); ACX = ctx2(ACC);
}
function groundCanvas(g) {                                  // dark teal-black radial ground (+ a fine dither)
  const c = canvas(W, H), x = ctx2(c), cols = (g && g.colors) || ['#181C1B', '#0D1110', '#050908'];
  const gr = x.createRadialGradient(W / 2, H * 0.5, 0, W / 2, H * 0.5, Math.hypot(W, H) * 0.55);
  cols.forEach((col, i) => gr.addColorStop(i / Math.max(1, cols.length - 1), col)); x.fillStyle = gr; x.fillRect(0, 0, W, H);
  const r = U.rng(77); for (let i = 0; i < 9000; i++) { x.fillStyle = `rgba(255,255,255,${(r() * 0.018).toFixed(4)})`; x.fillRect(r() * W, r() * H, 2, 2); }
  return flush(c);
}

// ── depth of field: a quarter-res blur through a mask that is clear in a band around the focus line ────────────────
function dofPass(c, x, P, dof, focus) {
  const px = fin(dof.px, 0); if (px <= 0.4 || P.flat) return;
  const q0 = toPlane(P, W / 2, H / 2, {}), q1 = toPlane(P, W / 2 + 100, H / 2, {}), q2 = toPlane(P, W / 2, H / 2 + 100, {});
  const z0 = depthAt(P, q0.u, q0.v), gx = (depthAt(P, q1.u, q1.v) - z0) / 100, gy = (depthAt(P, q2.u, q2.v) - z0) / 100;
  const gl = Math.hypot(gx, gy); if (gl < 1e-6) return;
  const nx = gx / gl, ny = gy / gl;
  let fx = W / 2, fy = H / 2;
  if (focus) { toScreen(P, focus[0], focus[1], _q); fx = _q.x; fy = _q.y; }
  const band = fin(dof.band, 0.3) * H, ramp = Math.max(8, fin(dof.ramp, 0.35) * H), far = fin(dof.far, 1), near = fin(dof.near, 1);
  // quarter-res: blur, then the depth mask on the small canvas, then ONE upscaled draw over the sharp surface
  SMX.setTransform(1, 0, 0, 1, 0, 0); SMX.globalAlpha = 1; SMX.globalCompositeOperation = 'copy';
  SMX.filter = `blur(${Math.max(0.5, px / 4).toFixed(2)}px)`; SMX.drawImage(c, 0, 0, W / 4, H / 4); SMX.filter = 'none';
  const ext = Math.abs(nx) * W + Math.abs(ny) * H, k = 0.25, sx0 = (fx - nx * ext) * k, sy0 = (fy - ny * ext) * k, sx1 = (fx + nx * ext) * k, sy1 = (fy + ny * ext) * k;
  const gr = SMX.createLinearGradient(sx0, sy0, sx1, sy1), L2 = 2 * ext, st = d => cl(0.5 + d / L2, 0, 1);
  gr.addColorStop(0, `rgba(0,0,0,${cl(near).toFixed(3)})`);
  gr.addColorStop(st(-band / 2 - ramp), `rgba(0,0,0,${cl(near).toFixed(3)})`);
  gr.addColorStop(st(-band / 2), 'rgba(0,0,0,0)'); gr.addColorStop(st(band / 2), 'rgba(0,0,0,0)');
  gr.addColorStop(st(band / 2 + ramp), `rgba(0,0,0,${cl(far).toFixed(3)})`); gr.addColorStop(1, `rgba(0,0,0,${cl(far).toFixed(3)})`);
  SMX.globalCompositeOperation = 'destination-in'; SMX.fillStyle = gr; SMX.fillRect(0, 0, W / 4, H / 4); SMX.globalCompositeOperation = 'source-over'; flush(SMALL);
  rst(x); x.drawImage(SMALL, 0, 0, W, H);
}
// a uniform soft blur over the whole surface (a camera that racks focus / a background plane)
function blurAll(c, x, px) {
  if (px <= 0.3) return;
  SMX.setTransform(1, 0, 0, 1, 0, 0); SMX.globalCompositeOperation = 'copy'; SMX.filter = `blur(${Math.max(0.5, px / 4).toFixed(2)}px)`;
  SMX.drawImage(c, 0, 0, W / 4, H / 4); SMX.filter = 'none'; SMX.globalCompositeOperation = 'source-over';
  const a = cl(px / 3);                                       // crossfade small blurs, replace big ones
  rst(x); if (a < 1) { x.globalAlpha = a; } else { x.globalCompositeOperation = 'copy'; }
  x.drawImage(SMALL, 0, 0, W, H); rst(x);
}

// ── motion smear along the camera's screen motion over the shutter: progressive doubling — pass j blends the image with
// itself moved by 1/2^j of the motion (an affine fitted on the frame corners), so k passes = 2^k evenly spaced copies.
const _c2 = {}, _P2 = {};
let HB = null, HBX = null;
function smearPass(c, x, sf, t, P) {
  const T = fin(sf.shutter, 1 / 45); if (T <= 0 || sf.smear === false) return 0;
  const cs = [[0, 0], [W, 0], [0, H], [W, H], [W / 2, H / 2]], q = cs.map(([a, b]) => toPlane(P, a, b, {}));
  const P2 = homog(camOf(sf, t + T, _c2), sf.persp, _P2);
  const d = q.map((p, i) => { toScreen(P2, p.u, p.v, _q); return [_q.x - cs[i][0], _q.y - cs[i][1]]; });
  let disp = 0; for (const v of d) disp = Math.max(disp, Math.hypot(v[0], v[1]));
  if (disp < 2.0) return 0;
  const passes = Math.min(fin(sf.smear_passes, 6), Math.max(1, Math.ceil(Math.log2(disp / 1.5))));
  const ax = (d[1][0] - d[0][0]) / W, bx = (d[2][0] - d[0][0]) / H, ay = (d[1][1] - d[0][1]) / W, by = (d[2][1] - d[0][1]) / H, ex = d[0][0], ey = d[0][1];
  // ping-pong between two buffers (half resolution for big moves): dst = ½ src + ½ src moved by 1/2^j of the motion
  const half = disp > 8, s = half ? 0.5 : 1;
  if (!HB) { HB = canvas(W / 2, H / 2); HBX = ctx2(HB); }
  let src, dst, dx;
  if (half) { rst(HAX); HAX.globalCompositeOperation = 'copy'; HAX.drawImage(c, 0, 0, W / 2, H / 2); src = HALF; dst = HB; dx = HBX; }
  else { src = c; dst = ACC; dx = ACX; }
  let other = half ? HALF : c, otherX = half ? HAX : x;
  for (let j = 1; j <= passes; j++) {
    const k = 1 / Math.pow(2, j);
    rst(dx); dx.globalCompositeOperation = 'copy'; dx.drawImage(src, 0, 0); dx.globalCompositeOperation = 'source-over';
    // the motion affine in this buffer's pixels: p' = p + k·D(p), D affine (screen px), conjugated by the scale s
    dx.setTransform(1 + ax * k, ay * k, bx * k, 1 + by * k, ex * k * s, ey * k * s); dx.globalAlpha = 0.5; dx.drawImage(src, 0, 0); rst(dx);
    const ns = dst, nd = src, ndx = (nd === c) ? x : (nd === HALF ? HAX : (nd === HB ? HBX : ACX));
    src = ns; dst = nd; dx = ndx;
  }
  rst(x); x.globalCompositeOperation = 'copy'; x.drawImage(src, 0, 0, W, H); rst(x);
  return passes;
}

// ══ items: drawn in PAGE space into the surface's window canvas (transform: plane px → window px) ═══════════════
const KCAP = 2.2, WCMAX = 2600, CELL = 230;
const opAt = (o, t, d = 1) => o === undefined || o === null ? d : (typeof o === 'number' ? o : kv(o._k || (o._k = normKeys(o)), t, d));
const lum = (r, g, b) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
function mipsOf(im, levels) {                                 // half-res chain (a page seen small stays crisp)
  const out = [im]; let c = im;
  for (let i = 1; i < levels; i++) { const w = Math.max(1, Math.round(c.width / 2)), h = Math.max(1, Math.round(c.height / 2));
    if (w < 64 || h < 64) break; const n = canvas(w, h); ctx2(n).drawImage(c, 0, 0, w, h); out.push(flush(n)); c = n; }
  return out;
}
function pageImg(it) { const im = IMGOF(it.img); if (!im) return null; it.im = im; it.sp = fin(it.pw, im.naturalWidth) / im.naturalWidth; it.ox = fin(it.ox, 0); it.oy = fin(it.oy, 0); return im; }
const toImg = (it, b) => [(b[0] - it.ox) / it.sp, (b[1] - it.oy) / it.sp, b[2] / it.sp, b[3] / it.sp];
function cropOf(im, x, y, w, h, scale = 1) {                    // a crop of an image (image px) at a scale
  const c = canvas(w * scale, h * scale), x2 = ctx2(c); x2.drawImage(im, x, y, w, h, 0, 0, c.width, c.height); return c;
}
function inkSprite(im, box, mode, k) {   // text pixels of a crop as a sprite: mode 'light' (light text on dark) | 'dark' (dark on light)
  const [x, y, w, h] = box, c = cropOf(im, Math.round(x), Math.round(y), Math.round(w), Math.round(h)), xc = c.getContext('2d');
  const d = xc.getImageData(0, 0, c.width, c.height), a = d.data;
  let bg = 0, n = 0; for (let i = 0; i < a.length; i += 4 * 7) { bg += lum(a[i], a[i + 1], a[i + 2]); n++; }
  // the background is the most common luminance: take the median of a sparse sample
  const sm = []; for (let i = 0; i < a.length; i += 4 * 13) sm.push(lum(a[i], a[i + 1], a[i + 2])); sm.sort((p, q) => p - q);
  const bgl = sm[Math.floor(sm.length * (mode === 'light' ? 0.25 : 0.75))] || (bg / Math.max(1, n));
  for (let i = 0; i < a.length; i += 4) { const L = lum(a[i], a[i + 1], a[i + 2]);
    let al = mode === 'light' ? (L - bgl) / Math.max(30, 255 - bgl) : (bgl - L) / Math.max(30, bgl);
    al = cl(al * 1.15); a[i] = a[i + 1] = a[i + 2] = 255; a[i + 3] = Math.round(al * 255); }
  xc.putImageData(d, 0, 0); return flush(c);
}
// highlight / brush / selection shapes (full length, revealed by a clip)
function hlShape(w, h, edge, color, seed, k) {
  const W2 = Math.ceil(w * k), H2 = Math.ceil(h * k), c = canvas(W2, H2), x = ctx2(c); x.fillStyle = color;
  if (edge === 'clean') { x.fillRect(0, 0, W2, H2); return flush(c); }
  if (edge === 'brush') {                                     // dry brush: ragged ends, streaks, uneven density
    const n = Math.max(8, Math.ceil(W2 / 3)), top = vnoise(n + 2, seed, 9), bot = vnoise(n + 2, seed + 3, 9), r = U.rng(seed + 11);
    x.beginPath();
    for (let i = 0; i <= n; i++) { const px = W2 * i / n, end = Math.min(i, n - i) / n; const rag = end < 0.06 ? (0.06 - end) / 0.06 : 0;
      x.lineTo(px, H2 * (0.1 + 0.06 * top[i] + rag * 0.35 * (0.5 + 0.5 * top[(i * 7) % n]))); }
    for (let i = n; i >= 0; i--) { const px = W2 * i / n, end = Math.min(i, n - i) / n; const rag = end < 0.06 ? (0.06 - end) / 0.06 : 0;
      x.lineTo(px, H2 * (0.92 + 0.06 * bot[i] - rag * 0.35 * (0.5 + 0.5 * bot[(i * 5) % n]))); }
    x.closePath(); x.fill();
    x.globalCompositeOperation = 'destination-out';            // bristle streaks + dry specks
    for (let s = 0; s < 14; s++) { const yy = H2 * (0.12 + r() * 0.76), a0 = r() * W2 * 0.7, len = W2 * (0.08 + r() * 0.35);
      x.globalAlpha = 0.18 + r() * 0.35; x.fillRect(a0, yy, len, Math.max(1, H2 * (0.012 + r() * 0.02))); }
    for (let s = 0; s < W2 * 0.6; s++) { x.globalAlpha = 0.3 + r() * 0.6; const ex = r() < 0.5 ? r() * W2 * 0.07 : W2 - r() * W2 * 0.07; x.fillRect(ex, r() * H2, 1 + r() * 3, 1 + r() * 2); }
    x.globalAlpha = 1; x.globalCompositeOperation = 'source-over';
    return flush(c);
  }
  // rough marker: noisy top/bottom edges, slightly rounded ends
  const n = Math.max(6, Math.ceil(W2 / 4)), top = vnoise(n + 2, seed, 7), bot = vnoise(n + 2, seed + 5, 7), amp = Math.max(1, H2 * 0.045);
  x.beginPath(); x.moveTo(H2 * 0.18, amp + top[0] * amp);
  for (let i = 0; i <= n; i++) x.lineTo(H2 * 0.18 + (W2 - H2 * 0.36) * i / n, amp + top[i] * amp);
  x.quadraticCurveTo(W2, H2 * 0.05, W2 - H2 * 0.04, H2 * 0.5); x.quadraticCurveTo(W2, H2 * 0.95, W2 - H2 * 0.18, H2 - amp + bot[n] * amp);
  for (let i = n; i >= 0; i--) x.lineTo(H2 * 0.18 + (W2 - H2 * 0.36) * i / n, H2 - amp + bot[i] * amp);
  x.quadraticCurveTo(0, H2 * 0.95, H2 * 0.04, H2 * 0.5); x.quadraticCurveTo(0, H2 * 0.05, H2 * 0.18, amp + top[0] * amp); x.closePath(); x.fill();
  return flush(c);
}
function groupLines(words) {                                  // words [[x,y,w,h,word]…] → lines [{x0,y0,x1,y1,words:[i…]}]
  const lines = [];
  words.forEach((q, i) => { const cy = q[1] + q[3] / 2; let L = lines.find(l => Math.abs(l.cy - cy) < q[3] * 0.5);
    if (!L) { L = { cy, x0: q[0], y0: q[1], x1: q[0] + q[2], y1: q[1] + q[3], words: [] }; lines.push(L); }
    L.x0 = Math.min(L.x0, q[0]); L.y0 = Math.min(L.y0, q[1]); L.x1 = Math.max(L.x1, q[0] + q[2]); L.y1 = Math.max(L.y1, q[1] + q[3]); L.words.push(i); });
  lines.sort((a, b) => a.cy - b.cy);
  return lines;
}
// front of a word-locked swipe on one line at t: word k runs from its left (or the line start) to its right edge
function frontX(L, words, times, t, lead, lag, padL, padR, tail) {
  let fx = null;
  for (let j = 0; j < L.words.length; j++) {
    const i = L.words[j], q = words[i], tm = times[i] || times[times.length - 1] || [0, 0.3];
    const a = tm[0] - lead + lag, b = Math.max(a + 0.06, tm[1] + lag), x0 = j === 0 ? L.x0 - padL : q[0], x1 = q[0] + q[2];
    if (t < a) return fx;                                     // null = nothing on this line yet
    if (t < b) return mix(x0, x1, (t - a) / (b - a));
    fx = x1;
    if (j === L.words.length - 1) { const e = b; return mix(x1, L.x1 + padR, cl((t - e) / Math.max(0.01, tail))); }
  }
  return fx;
}

const ITEM = {};
ITEM.page = {
  prep(it) { const im = IMGOF(it.img); if (!im) { it.dead = true; return; } it.im = im; it.mips = mipsOf(im, 5);
    it.sp = it.w / im.naturalWidth; },
  bounds: it => [it.x, it.y, it.w, it.h],
  draw(x, it, t, V) {
    const a = opAt(it.op, t); if (a <= 0.003) return;
    const ix0 = Math.max(V.u0, it.x), iy0 = Math.max(V.v0, it.y), ix1 = Math.min(V.u0 + V.uw, it.x + it.w), iy1 = Math.min(V.v0 + V.vh, it.y + it.h);
    if (ix1 <= ix0 || iy1 <= iy0) return;
    const sc = V.k * it.sp; let lv = 0; while (lv < it.mips.length - 1 && sc <= 0.5 / Math.pow(2, lv)) lv++;
    const m = it.mips[lv], f = m.width / it.im.naturalWidth / it.sp;   // mip px per plane px
    x.globalAlpha = a;
    x.drawImage(m, (ix0 - it.x) * f, (iy0 - it.y) * f, (ix1 - ix0) * f, (iy1 - iy0) * f, ix0, iy0, ix1 - ix0, iy1 - iy0);
    x.globalAlpha = 1;
  } };
ITEM.avatar = {                                               // the isolated round picture (+ soft glow in its own colour)
  prep(it) { const im = IMGOF(it.img); if (!im) { it.dead = true; return; }
    const k = KCAP, r = it.r, g = it.glow || {}, pad = Math.ceil(fin(g.px, 40) * 2.2 + 4), D = Math.ceil((2 * r + 2 * pad) * k);
    const c = canvas(D, D), x = ctx2(c), cx = D / 2, R = r * k;
    const crop = it.crop || [0, 0, im.naturalWidth, im.naturalHeight];
    if (g.alpha > 0) { x.save(); x.shadowColor = rgba(g.color || '#3FE0F0', 1); x.shadowBlur = fin(g.px, 40) * k; x.beginPath(); x.arc(cx, cx, R * 0.985, 0, TAU);
      x.fillStyle = rgba(g.color || '#3FE0F0', 1); x.fill(); x.restore(); }
    const gl = flush(c); it.glowSpr = gl;
    const c2 = canvas(D, D), y = ctx2(c2); y.save(); y.beginPath(); y.arc(cx, cx, R - 0.6 * k, 0, TAU); y.clip();
    y.drawImage(im, crop[0], crop[1], crop[2], crop[3], cx - R, cx - R, 2 * R, 2 * R); y.restore();
    it.spr = flush(c2); it.pad = pad; },
  bounds: it => [it.cx - it.r - it.pad, it.cy - it.r - it.pad, 2 * (it.r + it.pad), 2 * (it.r + it.pad)],
  draw(x, it, t) {
    const a = opAt(it.op, t); if (a <= 0.003) return; const s = 2 * (it.r + it.pad), x0 = it.cx - it.r - it.pad, y0 = it.cy - it.r - it.pad;
    const ga = a * opAt(it.glow_op, t) * fin((it.glow || {}).alpha, 0); if (ga > 0.003) { x.globalAlpha = cl(ga); x.globalCompositeOperation = 'screen'; x.drawImage(it.glowSpr, x0, y0, s, s); x.globalCompositeOperation = 'source-over'; }
    x.globalAlpha = a; x.drawImage(it.spr, x0, y0, s, s); x.globalAlpha = 1; } };
ITEM.date = {                                                 // typed soft-serif date: per-glyph sprites, grey → white
  prep(it) {
    const k = KCAP, f = `${it.weight || 700} ${it.size}px "${it.font || 'Lora'}", Georgia, serif`, mx = ctx2(canvas(4, 4)); mx.font = f;
    const txt = String(it.text), g = it.glow || { px: 14, alpha: 0.5 }, sh = it.shadow || { dx: 0, dy: 3, blur: 8, alpha: 0.6 };
    const m = mx.measureText('Hg'), asc = m.fontBoundingBoxAscent || it.size * 0.9, desc = m.fontBoundingBoxDescent || it.size * 0.3, pad = Math.ceil(fin(g.px, 14) * 2.2 + 10);
    it.glyphs = []; let lastW = 0;
    for (let i = 0; i < txt.length; i++) {
      const pre = mx.measureText(txt.slice(0, i)).width, ch = txt[i], cw = mx.measureText(ch).width; lastW = mx.measureText(txt).width;
      if (ch === ' ') continue;
      const mk = (col, glow) => { const c = canvas((cw + 2 * pad) * k, (asc + desc + 2 * pad) * k), x = ctx2(c); x.scale(k, k); x.font = f; x.textBaseline = 'alphabetic';
        x.fillStyle = col;
        if (glow) { x.shadowColor = rgba(sh.color || '#000', fin(sh.alpha, 0.6)); x.shadowBlur = fin(sh.blur, 8) * k; x.shadowOffsetX = fin(sh.dx, 0) * k; x.shadowOffsetY = fin(sh.dy, 3) * k; x.fillText(ch, pad, pad + asc);
          x.shadowOffsetX = 0; x.shadowOffsetY = 0; x.shadowColor = rgba(g.color || '#FFFFFF', fin(g.alpha, 0.5)); x.shadowBlur = fin(g.px, 14) * k; x.fillText(ch, pad, pad + asc); x.shadowColor = 'rgba(0,0,0,0)'; x.shadowBlur = 0; }
        x.fillText(ch, pad, pad + asc); return flush(c); };
      it.glyphs.push({ i, x: pre, w: cw, white: mk(it.color || '#F2F2F2', true), grey: mk(it.from_color || '#707070', false) });
    }
    it.asc = asc; it.desc = desc; it.pad = pad; it.width = lastW;
    const per = 1 / fin(it.cps, 11); it.times = it.glyphs.map(q => fin(it.t0, 0) + q.i * per);
    if (Array.isArray(it.char_times)) it.times = it.glyphs.map((q, j) => fin(it.char_times[q.i], it.times[j]));
  },
  bounds: it => [it.x - it.pad, it.y - it.asc - it.pad, it.width + 2 * it.pad, it.asc + it.desc + 2 * it.pad],
  draw(x, it, t) {
    const a = opAt(it.op, t); if (a <= 0.003) return; const fd = fin(it.fade, 0.1);
    for (let j = 0; j < it.glyphs.length; j++) { const q = it.glyphs[j], ts = it.times[j]; if (t < ts) break;
      const p = cl((t - ts) / fd), app = cl((t - ts) * FPS + 0.35), w = q.w + 2 * it.pad, h = it.asc + it.desc + 2 * it.pad, X0 = it.x + q.x - it.pad, Y0 = it.y - it.asc - it.pad;
      if (p < 1) { x.globalAlpha = a * app * (1 - p); x.drawImage(q.grey, X0, Y0, w, h); }
      if (p > 0) { x.globalAlpha = a * app * p; x.drawImage(q.white, X0, Y0, w, h); } }
    x.globalAlpha = 1; } };
ITEM.hl = {                                                   // word-locked highlighter (red rough / yellow clean / brush)
  prep(it) {
    it.lines = groupLines(it.words); const im = it.img ? pageImg(it) : null, k = Math.min(KCAP, fin(it.res, 1.6));
    it.lines.forEach((L, li) => { const h = L.y1 - L.y0, py = h * fin(it.pad_y, 0.15), px = fin(it.pad_x, h * 0.18);
      L.box = [L.x0 - px, L.y0 - py, (L.x1 - L.x0) + 2 * px, h + 2 * py]; L.px = px;
      L.shape = hlShape(L.box[2], L.box[3], it.edge || 'rough', it.color || '#ED0C2A', 101 + li * 17 + strHashN(it.id), k);
      if (it.mode === 'under' && im) L.ink = inkSprite(im, toImg(it, L.box), 'light', 1); });
  },
  bounds: it => { const b = it.lines.map(L => L.box); let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; for (const q of b) { x0 = Math.min(x0, q[0]); y0 = Math.min(y0, q[1]); x1 = Math.max(x1, q[0] + q[2]); y1 = Math.max(y1, q[1] + q[3]); } return [x0, y0, x1 - x0, y1 - y0]; },
  draw(x, it, t) {
    const a = opAt(it.op, t) * fin(it.alpha, 0.92); if (a <= 0.003) return;
    for (const L of it.lines) {
      const fx = frontX(L, it.words, it.times, t, fin(it.lead, 0.1), 0, L.px, L.px, 0.08); if (fx === null) continue;
      const w = fx - L.box[0]; if (w <= 0.5) continue;
      x.save(); x.beginPath(); x.rect(L.box[0], L.box[1] - 2, w, L.box[3] + 4); x.clip();
      x.globalAlpha = a; x.globalCompositeOperation = it.mode === 'multiply' ? 'multiply' : 'source-over';
      x.drawImage(L.shape, L.box[0], L.box[1], L.box[2], L.box[3]); x.globalCompositeOperation = 'source-over';
      if (L.ink) { x.globalAlpha = 1; x.drawImage(L.ink, L.box[0], L.box[1], L.box[2], L.box[3]); }
      x.restore(); }
    x.globalAlpha = 1; } };
function strHashN(s) { let h = 7; s = String(s || ''); for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return h % 997; }
ITEM.brush = {                                                // dry-brush marker wiping left → right behind a line
  prep(it) { const [bx, by, bw, bh] = it.box, px = bh * fin(it.pad_x, 0.25), py = bh * fin(it.pad_y, 0.32);
    it.rb = [bx - px, by - py, bw + 2 * px, bh + 2 * py]; it.shape = hlShape(it.rb[2], it.rb[3], 'brush', it.color || '#E2000D', 333 + strHashN(it.id), 1.6); },
  bounds: it => it.rb,
  draw(x, it, t) {
    const p = ease(it.ease || 'inOutSine', sg(t, it.t0, it.t0 + it.dur)); if (p <= 0) return; const a = opAt(it.op, t) * fin(it.alpha, 0.95);
    x.save(); x.beginPath(); x.rect(it.rb[0], it.rb[1] - 4, it.rb[2] * p, it.rb[3] + 8); x.clip();
    x.globalAlpha = a; x.globalCompositeOperation = it.mode || 'multiply'; x.drawImage(it.shape, it.rb[0], it.rb[1], it.rb[2], it.rb[3]);
    x.restore(); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; } };
ITEM.colorize = {                                             // B&W people in a thumbnail turn colour on their names
  prep(it) {
    const im = pageImg(it), mk = IMGOF(it.mask); if (!im || !mk) { it.dead = true; return; }
    const ib = toImg(it, it.box), c = cropOf(im, ib[0], ib[1], ib[2], ib[3]);
    const g = canvas(c.width, c.height), gx = ctx2(g); gx.filter = `grayscale(1) contrast(${fin(it.contrast, 1.08)}) brightness(${fin(it.bright, 1.02)})`; gx.drawImage(c, 0, 0); gx.filter = 'none';
    it.parts = (it.people || [{ x0: 0, x1: 1 }]).map(pp => { const pc = canvas(c.width, c.height), px = ctx2(pc);
      px.drawImage(mk, 0, 0, pc.width, pc.height); px.globalCompositeOperation = 'source-in'; px.drawImage(g, 0, 0);
      px.globalCompositeOperation = 'destination-in'; px.fillRect(pc.width * fin(pp.x0, 0), 0, pc.width * (fin(pp.x1, 1) - fin(pp.x0, 0)), pc.height);
      return { c: flush(pc), t: fin(pp.t, 1e9), ramp: fin(pp.ramp, fin(it.ramp, 0.55)), lead: fin(pp.lead, fin(it.lead, 0.27)) }; });
  },
  bounds: it => it.box,
  draw(x, it, t) {
    const a0 = opAt(it.op, t); if (a0 <= 0.003) return; const [bx, by, bw, bh] = it.box;
    for (const p of it.parts) { const q = EASE.outCubic(cl((t - (p.t - p.lead)) / p.ramp)), a = a0 * (1 - q); if (a <= 0.003) continue;
      x.globalAlpha = a; x.drawImage(p.c, bx, by, bw, bh); }
    x.globalAlpha = 1; } };
ITEM.typed = {                                                // a title of the page typed in letter by letter (real pixels)
  prep(it) { const im = pageImg(it); if (!im) { it.dead = true; return; } const ch = it.chars;
    const per = 1 / fin(it.cps, 25); it.times = ch.map((q, i) => fin((it.char_times || [])[i], fin(it.tt, 0) + i * per));
    it.cells = ch.map((q, i) => { const n = ch[i + 1], same = n && Math.abs(n[1] - q[1]) < q[3] * 0.5; return [q[0] - (i === 0 ? 2 : 0), q[1] - q[3] * 0.12, (same ? n[0] - q[0] : q[2] + 3), q[3] * 1.24]; });
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; for (const c of it.cells) { x0 = Math.min(x0, c[0]); y0 = Math.min(y0, c[1]); x1 = Math.max(x1, c[0] + c[2]); y1 = Math.max(y1, c[1] + c[3]); }
    it.box = [x0 - 6, y0 - 4, x1 - x0 + 12, y1 - y0 + 8]; it.tend = it.times[it.times.length - 1] + fin(it.fade, 0.12); },
  bounds: it => it.box,
  draw(x, it, t) {
    if (t < fin(it.cover_from, it.times[0] - 0.5) || t > it.tend + 0.04) return;
    x.fillStyle = it.bg || '#FFFFFF'; x.globalAlpha = 1; x.fillRect(it.box[0], it.box[1], it.box[2], it.box[3]);
    const fd = fin(it.fade, 0.12);
    for (let i = 0; i < it.cells.length; i++) { const ts = it.times[i]; if (t < ts) break; const q = it.cells[i];
      const ib = toImg(it, q); x.globalAlpha = cl(0.3 + 0.7 * (t - ts) / fd); x.drawImage(it.im, ib[0], ib[1], ib[2], ib[3], q[0], q[1], q[2], q[3]); }
    x.globalAlpha = 1; } };
ITEM.race = {                                                 // the player's progress bar + duration read-out racing to the length
  prep(it) {
    it.plate = it.plate_img ? IMGOF(it.plate_img) : null; it.atlas = it.atlas_img ? IMGOF(it.atlas_img) : null;
    it.glyph = {}; for (const q of (it.atlas_chars || [])) it.glyph[q[4]] = q;
  },
  bounds: it => { const b = it.bar || it.dur_box, p = it.plate_box || b; const x0 = Math.min(b[0], p[0]) - 20, y0 = Math.min(b[1], p[1]) - 20; return [x0, y0, Math.max(b[0] + b[2], p[0] + p[2]) - x0 + 40 + (it.bar ? 0 : b[2] * 2), Math.max(b[1] + b[3], p[1] + p[3]) - y0 + 40]; },
  fmt: v => { v = Math.max(0, Math.round(v)); const h = Math.floor(v / 3600), m = Math.floor((v % 3600) / 60), s = v % 60;
    return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`; },
  draw(x, it, t) {
    if (t < fin(it.show_from, -1e9)) return; const p = ease(it.ease || 'outCubic', sg(t, it.tr, it.tr + it.dur)), v = mix(fin(it.from, 0), it.total, p), fr = v / it.total;
    const col = it.color || '#FF0033'; x.globalAlpha = 1;
    if (it.bar) { const [bx, by, bw, bh] = it.bar; x.fillStyle = col; x.fillRect(bx, by, bw * fr, bh);
      const kr = fin(it.knob_r, bh * 2.1); x.beginPath(); x.arc(bx + bw * fr, by + bh / 2, kr, 0, TAU); x.fillStyle = it.knob || col; x.fill(); }
    if (it.plate && it.plate_box) { const pb = it.plate_box; x.drawImage(it.plate, pb[0], pb[1], pb[2], pb[3]); }
    if (it.atlas && it.dur_box) { const s = it.fmt === 'int' ? Math.round(v).toLocaleString('en-US') : ITEM.race.fmt(v); let cx = it.dur_box[0]; const k = fin(it.atlas_scale, 1);
      for (const ch of s) { const g = it.glyph[ch]; if (!g) { cx += it.dur_box[3] * 0.3; continue; }
        x.drawImage(it.atlas, g[0], g[1], g[2], g[3], cx, it.dur_box[1] + fin(it.dy, 0), g[2] / k, g[3] / k); cx += g[2] / k; } }
  } };
ITEM.sel = {                                                  // black text selection running over a quote, a beat behind the voice
  prep(it) { it.lines = groupLines(it.words); const im = pageImg(it);
    it.lines.forEach(L => { const h = L.y1 - L.y0; L.box = [L.x0 - 1, L.y0 - h * 0.06, L.x1 - L.x0 + 2, h * 1.12];
      if (im) L.ink = inkSprite(im, toImg(it, L.box), 'dark', 1); }); },
  bounds: it => { let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; for (const L of it.lines) { x0 = Math.min(x0, L.box[0]); y0 = Math.min(y0, L.box[1]); x1 = Math.max(x1, L.box[0] + L.box[2]); y1 = Math.max(y1, L.box[1] + L.box[3]); } return [x0 - 20, y0 - 20, x1 - x0 + 40, y1 - y0 + 40]; },
  draw(x, it, t) {
    const lag = fin(it.lag, 8 / FPS);
    const c0 = fin(it.cursor_t0, (it.times[0] || [0])[0] + lag - 0.4), L0 = it.lines[0];
    if (L0 && t >= c0) { const blink = Math.floor((t - c0) * FPS) % 15 >= 12 && t < (it.times[0] || [0])[0] + lag; const h = (L0.y1 - L0.y0) * 1.18, cxp = L0.x0 - 1;
      if (!blink) { x.globalAlpha = 1; x.fillStyle = it.cursor_color || '#111'; const w = Math.max(1.6, h * 0.075); x.fillRect(cxp - w / 2, L0.y0 - h * 0.09, w, h);
        x.fillRect(cxp - w * 2, L0.y0 - h * 0.09, w * 4, w * 0.8); x.fillRect(cxp - w * 2, L0.y0 - h * 0.09 + h - w * 0.8, w * 4, w * 0.8); } }
    for (const L of it.lines) { const fx = frontX(L, it.words, it.times, t, 0, lag, 1, 1, 0.05); if (fx === null) continue;
      const w = fx - L.box[0]; if (w <= 0.5) continue;
      x.save(); x.beginPath(); x.rect(L.box[0], L.box[1], w, L.box[3]); x.clip();
      x.globalAlpha = 1; x.fillStyle = it.fill || '#1C1E1D'; x.fillRect(L.box[0], L.box[1], L.box[2], L.box[3]);
      if (L.ink) x.drawImage(L.ink, L.box[0], L.box[1], L.box[2], L.box[3]); x.restore(); }
    x.globalAlpha = 1; } };
ITEM.blur = {                                                 // censor patch: a soft blur over a name / avatar (static, on the page)
  prep(it) { const im = pageImg(it); if (!im) { it.dead = true; return; } const [bx, by, bw, bh] = it.box, pad = fin(it.px, 10) * 3, s = 1 / it.sp;
    const ib = toImg(it, [bx - pad, by - pad, bw + 2 * pad, bh + 2 * pad]), big = cropOf(im, ib[0], ib[1], ib[2], ib[3]), c = canvas(bw * s, bh * s), x = ctx2(c);
    x.filter = `blur(${fin(it.px, 10) * s}px)`; x.drawImage(big, -pad * s, -pad * s); x.filter = 'none'; it.spr = flush(c); },
  bounds: it => it.box,
  draw(x, it, t) { const a = opAt(it.op, t); if (a <= 0.003) return; const [bx, by, bw, bh] = it.box, r = Math.min(bw, bh) * fin(it.radius, 0.2);
    x.save(); x.beginPath(); if (x.roundRect) x.roundRect(bx, by, bw, bh, r); else x.rect(bx, by, bw, bh); x.clip(); x.globalAlpha = a; x.drawImage(it.spr, bx, by, bw, bh); x.restore(); x.globalAlpha = 1; } };
ITEM.xmark = {                                                // rough red marker X (or one strike) over words of the page
  prep(it) {
    const [bx, by, bw, bh] = it.box, ov = fin(it.overshoot, 0.04) * bw, py = bh * fin(it.pad_y, 0.25), r = U.rng(907 + strHashN(it.id));
    const j = fin(it.rough, 0.06) * bh;
    const mk = (x0, y0, x1, y1) => { const n = 36, pts = [], nx = -(y1 - y0), ny = x1 - x0, l = Math.hypot(nx, ny) || 1, ph = r() * 6;
      for (let i = 0; i <= n; i++) { const f = i / n, w = (r() - 0.5) * j + Math.sin(f * 5.3 + ph) * j * 0.7; pts.push([mix(x0, x1, f) + nx / l * w, mix(y0, y1, f) + ny / l * w]); } return pts; };
    const X0 = bx - ov, X1 = bx + bw + ov, Y0 = by - py, Y1 = by + bh + py;
    it.strokes = it.mode === 'line' ? [mk(X0, by + bh * 0.6, X1, by + bh * 0.42)] : [mk(X0, Y0, X1, Y1), mk(X1, Y0, X0, Y1)];
    it.lw = fin(it.px, bh * 0.2);
    it.rb = [X0 - it.lw * 2, Y0 - it.lw * 2, X1 - X0 + it.lw * 4, Y1 - Y0 + it.lw * 4];
  },
  bounds: it => it.rb,
  draw(x, it, t) {
    const a = opAt(it.op, t); if (a <= 0.003) return; const fr = fin(it.frames, 8) / FPS;
    x.lineCap = 'round'; x.lineJoin = 'round';
    it.strokes.forEach((pts, si) => { const t0 = it.tx + si * fr * fin(it.gap, 1.0), p = EASE.inOutSine(cl((t - t0) / fr)); if (p <= 0) return;
      const N = pts.length, sP = p * (N - 1), k = Math.floor(sP), f2 = sP - k;
      for (const [wk, col, al] of [[1, it.color || '#D0101E', 0.92], [0.36, '#6E000C', 0.45]]) {
        x.strokeStyle = col; x.globalAlpha = a * al; x.globalCompositeOperation = 'multiply'; x.lineWidth = it.lw * wk; x.beginPath(); x.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i <= k; i++) x.lineTo(pts[i][0], pts[i][1]);
        if (k < N - 1 && f2 > 0) x.lineTo(mix(pts[k][0], pts[k + 1][0], f2), mix(pts[k][1], pts[k + 1][1], f2));
        x.stroke(); } });
    x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; } };
ITEM.ring = {                                                 // a hand-drawn marker ellipse around a word, one stroke
  prep(it) {
    const [bx, by, bw, bh] = it.box, px = bw * fin(it.pad_x, 0.12), py = bh * fin(it.pad_y, 0.35), seed = 611 + strHashN(it.id);
    const cx = bx + bw / 2, cy = by + bh / 2, rx = bw / 2 + px, ry = bh / 2 + py, turns = fin(it.turns, 1.12), a0 = fin(it.start, -2.3), n = 96, j = fin(it.rough, 0.025);
    const wob = vnoise(n + 2, seed, 11);
    it.pts = []; for (let i = 0; i <= n; i++) { const f = i / n, ang = a0 + f * turns * TAU, k = 1 + wob[i] * j + (f - 0.5) * fin(it.spiral, 0.06);
      it.pts.push([cx + Math.cos(ang) * rx * k, cy + Math.sin(ang) * ry * k]); }
    it.lw = fin(it.px, Math.min(rx, ry) * 0.14);
    it.rb = [cx - rx * 1.2 - it.lw * 2, cy - ry * 1.2 - it.lw * 2, rx * 2.4 + it.lw * 4, ry * 2.4 + it.lw * 4];
  },
  bounds: it => it.rb,
  draw(x, it, t) {
    const a = opAt(it.op, t); if (a <= 0.003) return; const p = EASE.inOutSine(cl((t - it.tc) / Math.max(0.05, fin(it.dur, 0.45)))); if (p <= 0) return;
    const N = it.pts.length, sP = p * (N - 1), k = Math.floor(sP), f2 = sP - k; x.lineCap = 'round'; x.lineJoin = 'round';
    for (const [wk, col, al] of [[1, it.color || '#D0101E', 0.92], [0.36, '#6E000C', 0.45]]) {
      x.strokeStyle = col; x.globalAlpha = a * al; x.globalCompositeOperation = 'multiply'; x.lineWidth = it.lw * wk; x.beginPath(); x.moveTo(it.pts[0][0], it.pts[0][1]);
      for (let i = 1; i <= k; i++) x.lineTo(it.pts[i][0], it.pts[i][1]);
      if (k < N - 1 && f2 > 0) x.lineTo(mix(it.pts[k][0], it.pts[k + 1][0], f2), mix(it.pts[k][1], it.pts[k + 1][1], f2));
      x.stroke(); }
    x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; } };
ITEM.fillrect = {                                             // plain fill (page-coloured margins beyond a capture's edge)
  prep() {}, bounds: it => it.box,
  draw(x, it, t) { const a = opAt(it.op, t); if (a <= 0.003) return; x.globalAlpha = a; x.fillStyle = it.color || '#fff'; x.fillRect(...it.box); x.globalAlpha = 1; } };

// ══ screen-space items: backdrop, icon card, red X ═════════════════════════════════════════════════════════════
const ICONS = {
  // a vertical phone playing a short clip (play button + a short progress line) — flat, 3 colours
  phone_short(x, w, h, P) {
    const ph = h * 0.82, pw = ph * 0.52, x0 = (w - pw) / 2, y0 = (h - ph) / 2, r = pw * 0.16;
    x.fillStyle = P.body; rr(x, x0, y0, pw, ph, r); x.fill();
    x.fillStyle = P.screen; rr(x, x0 + pw * 0.08, y0 + ph * 0.07, pw * 0.84, ph * 0.86, r * 0.6); x.fill();
    x.fillStyle = P.accent; const cx = w / 2, cy = y0 + ph * 0.45, s = pw * 0.24;
    x.beginPath(); x.moveTo(cx - s * 0.45, cy - s * 0.6); x.lineTo(cx + s * 0.65, cy); x.lineTo(cx - s * 0.45, cy + s * 0.6); x.closePath(); x.fill();
    x.fillStyle = P.light; rr(x, x0 + pw * 0.2, y0 + ph * 0.78, pw * 0.6, ph * 0.035, ph * 0.02); x.fill();
    x.fillStyle = P.accent; rr(x, x0 + pw * 0.2, y0 + ph * 0.78, pw * 0.22, ph * 0.035, ph * 0.02); x.fill();
    x.fillStyle = P.body2; rr(x, x0 + pw * 0.38, y0 + ph * 0.025, pw * 0.24, ph * 0.022, ph * 0.011); x.fill();
  },
  // a person with a sad face between thumbs-down signs (the reference's pictogram)
  sad_thumbs(x, w, h, P) {
    const cx = w / 2, cy = h * 0.46, r = h * 0.2;
    x.fillStyle = P.screen; x.beginPath(); x.ellipse(cx, h * 0.92, r * 1.45, r * 0.9, 0, Math.PI, 0); x.fill();
    x.fillStyle = P.body; x.beginPath(); x.arc(cx, cy, r, 0, TAU); x.fill();
    x.fillStyle = '#2b2b2b'; x.beginPath(); x.arc(cx - r * 0.35, cy - r * 0.1, r * 0.09, 0, TAU); x.arc(cx + r * 0.35, cy - r * 0.1, r * 0.09, 0, TAU); x.fill();
    x.strokeStyle = '#2b2b2b'; x.lineWidth = r * 0.09; x.beginPath(); x.arc(cx, cy + r * 0.55, r * 0.32, 1.15 * Math.PI, 1.85 * Math.PI); x.stroke();
    x.fillStyle = P.accent; for (const [dx, dy, s] of [[-1.9, -0.2, 1], [1.9, 0.1, 1], [-1.2, -1.15, 0.8]]) { const px = cx + dx * r, py = cy + dy * r, q = r * 0.42 * s;
      rr(x, px - q * 0.5, py - q * 0.9, q, q * 1.2, q * 0.15); x.fill(); rr(x, px - q * 0.95, py + q * 0.1, q * 1.9, q * 0.6, q * 0.18); x.fill(); }
  },
};
function rr(x, X, Y, w, h, r) { r = Math.min(r, w / 2, h / 2); x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r); x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); }
const SITEM = {};
SITEM.backdrop = {                                            // a real capture, far out of focus, under the date (no empty ground)
  prep(it) { const im = IMGOF(it.img); if (!im) { it.dead = true; return; } const c = canvas(W / 4, H / 4), x = ctx2(c);
    const s = Math.max(c.width / im.naturalWidth, c.height / im.naturalHeight) * fin(it.scale, 1.15), dw = im.naturalWidth * s, dh = im.naturalHeight * s;
    x.filter = `blur(${fin(it.blur, 28) / 4}px) saturate(${fin(it.sat, 1.1)})`; x.drawImage(im, (c.width - dw) * fin(it.fx, 0.5), (c.height - dh) * fin(it.fy, 0.5), dw, dh); x.filter = 'none';
    it.spr = flush(c); },
  draw(x, it, t) { const a = opAt(it.op, t); if (a <= 0.003) return; const dt = t - it.t0, s = 1 + fin(it.zoom, 0.02) * dt, dx = fin(it.dx, -12) * dt, dy = fin(it.dy, -30) * dt;
    x.globalAlpha = a; x.drawImage(it.spr, W / 2 - W * s / 2 + dx, H / 2 - H * s / 2 + dy, W * s, H * s); x.globalAlpha = 1; } };
SITEM.card = {                                                // dark rounded card, thick white border, flat pictogram
  prep(it) {
    const w = W * fin(it.w, 0.25), h = w / fin(it.aspect, 1.7), b = fin(it.border, 6) * (w / 480), pad = Math.ceil(w * 0.12), c = canvas(w + 2 * pad, h + 2 * pad), x = ctx2(c);
    x.save(); x.shadowColor = 'rgba(0,0,0,0.5)'; x.shadowBlur = 24; x.shadowOffsetY = 10; x.fillStyle = it.border_color || '#FFFFFA'; rr(x, pad, pad, w, h, w * fin(it.radius, 0.08)); x.fill(); x.restore();
    x.fillStyle = it.fill || '#2E2A27'; rr(x, pad + b, pad + b, w - 2 * b, h - 2 * b, w * fin(it.radius, 0.08) - b); x.fill();
    const ic = canvas(w - 2 * b, h - 2 * b), ix = ctx2(ic), pim = it.img ? IMGOF(it.img) : null;
    if (pim) {                                                // a REAL photo in the card (documentary look) instead of a pictogram
      const cr = it.img_crop || [0, 0, pim.naturalWidth, pim.naturalHeight], k = Math.max(ic.width / cr[2], ic.height / cr[3]), dw = cr[2] * k, dh = cr[3] * k;
      ix.save(); rr(ix, 0, 0, ic.width, ic.height, Math.max(0, w * fin(it.radius, 0.08) - b)); ix.clip(); if (it.img_filter) ix.filter = it.img_filter;
      ix.drawImage(pim, cr[0], cr[1], cr[2], cr[3], (ic.width - dw) / 2, (ic.height - dh) / 2, dw, dh); ix.restore();
    } else (ICONS[it.icon] || ICONS.phone_short)(ix, ic.width, ic.height,
      Object.assign({ body: '#F4C542', body2: '#C99A1F', screen: '#5B4B8A', accent: '#E8463C', light: '#F7F1E3' }, it.colors || {}));
    x.drawImage(ic, pad + b, pad + b); it.spr = flush(c); it.cw = w; it.ch = h; it.pad = pad;
    // red X strokes (local px, card centre = 0,0): rough polylines, each revealed along its length
    const ov = fin((it.x || {}).overshoot, 0.04), mk = (x0, y0, x1, y1, seed) => { const n = 40, r = U.rng(seed), pts = [], nx = -(y1 - y0), ny = x1 - x0, l = Math.hypot(nx, ny);
      for (let i = 0; i <= n; i++) { const f = i / n, j = (r() - 0.5) * 2 * fin((it.x || {}).rough, 2.2) * (w / 480); pts.push([mix(x0, x1, f) + nx / l * j, mix(y0, y1, f) + ny / l * j, 0.75 + 0.25 * Math.sin(f * 7 + seed)]); } return pts; };
    it.strokes = [mk(-w / 2 - w * ov, -h / 2, w / 2 + w * ov, h / 2, 11), mk(w / 2 + w * ov, -h / 2, -w / 2 - w * ov, h / 2, 23)];
  },
  pose(it, t) {                                               // → [cx, cy, scale, alpha]
    const p = EASE.outExpo(cl((t - it.t0) / fin(it.dur, 1.0))), s = mix(fin(it.s0, 0.05), 1, p);
    let fx = mix(it.from[0], it.to[0] * W, p), fy = mix(it.from[1], it.to[1] * H, p);
    if (it.follow && t > it.t0 + fin(it.dur, 1.0)) { const sf = PG.surf[it.follow.surface]; if (sf) {
      const P0 = homog(camOf(sf, it.t0 + fin(it.dur, 1.0), {}), sf.persp, {}), P1 = homog(camOf(sf, t, {}), sf.persp, {});
      const a = toScreen(P0, it.follow.u, it.follow.v, {}), b = toScreen(P1, it.follow.u, it.follow.v, {}); fx += b.x - a.x; fy += b.y - a.y; } }
    return [fx, fy, s, cl((t - it.t0) * FPS / 2)];
  },
  draw(x, it, t) {
    if (t < it.t0) return; const [cx, cy, s, a0] = SITEM.card.pose(it, t), a = a0 * opAt(it.op, t); if (a <= 0.003) return;
    // card + X composed at scale 1 (local px, card centre = sprite centre), then drawn at the pose — smeared when it moves fast
    if (!it.cc) { it.cc = canvas(it.spr.width, it.spr.height); it.ccx = ctx2(it.cc); }
    const c = it.ccx, X = it.x, hw = it.spr.width / 2, hh = it.spr.height / 2; rst(c); c.clearRect(0, 0, it.cc.width, it.cc.height); c.drawImage(it.spr, 0, 0);
    if (X) { const fr = fin(X.frames, 10) / FPS, col = X.color || '#C8102E', lw = fin(X.px, 9) * (it.cw / 480);
      it.strokes.forEach((pts, si) => { const t0 = fin(X.t0, 1e9) + si * fr * fin(X.gap, 1.0), p = EASE.inOutSine(cl((t - t0) / fr)); if (p <= 0) return;
        const N = pts.length, sP = p * (N - 1), k = Math.floor(sP), f2 = sP - k; c.lineCap = 'round'; c.lineJoin = 'round';
        for (const [wk, colr, al] of [[1, col, 1], [0.35, '#7A0010', 0.55]]) { c.strokeStyle = colr; c.globalAlpha = al; c.lineWidth = lw * wk; c.beginPath();
          c.moveTo(hw + pts[0][0], hh + pts[0][1]); for (let i = 1; i <= k; i++) c.lineTo(hw + pts[i][0], hh + pts[i][1]);
          if (k < N - 1 && f2 > 0) c.lineTo(hw + mix(pts[k][0], pts[k + 1][0], f2), hh + mix(pts[k][1], pts[k + 1][1], f2));
          c.stroke(); } });
      c.globalAlpha = 1; }
    const q = SITEM.card.pose(it, t + 0.024), d = Math.hypot(q[0] - cx, q[1] - cy) + Math.abs(q[2] - s) * it.spr.width;
    const n = d > 3 ? Math.min(10, Math.ceil(d / 3)) : 1, al = n > 1 ? 1 - Math.pow(0.06, 1 / n) : 1;
    for (let i = 0; i < n; i++) { const f = n > 1 ? i / (n - 1) : 0, X0 = mix(cx, q[0], f), Y0 = mix(cy, q[1], f), S0 = mix(s, q[2], f);
      const w = it.spr.width * S0, h = it.spr.height * S0; x.globalAlpha = a * al; x.drawImage(it.cc, X0 - w / 2, Y0 - h / 2, w, h); }
    x.globalAlpha = 1; } };

// ══ surfaces + the frame ═══════════════════════════════════════════════════════════════════════════════════════
function newSurface(r, id, o) {
  const sf = Object.assign({ id, t0: 0, t1: 1e9, order: 0, cam: [], moves: [], persp: 1600, dof: null, focus: null, drift: null, bg: null,
    smear: true, shutter: 1 / 45, items: [], pages: {}, blur: null, dim: null }, o);
  r.surf[id] = sf; r.order.push(id); return sf;
}
function surf(r, id) { return r.surf[id] || null; }
let ITN = 0;
function addItem(r, sf, it) { it.id = it.id || uid(r, it.kind); it.z = fin(it.z, 1); it._n = ++ITN; it.t0 = fin(it.t0, -1e9); it.t1 = fin(it.t1, 1e9); sf.items.push(it); r.items.push(it); return it; }
function warnPG(m) { try { (XC.stats().warn || []).push('pages: ' + m); } catch (e) { /* stats unavailable */ } }
function prepAll() {
  if (PG.ready) return; PG.ready = true; canvases();
  for (const id of PG.order) { const sf = PG.surf[id]; compileSurface(sf);
    sf.items.sort((a, b) => a.z - b.z || a._n - b._n);
    for (const it of sf.items) { try { ITEM[it.kind].prep(it); } catch (e) { it.dead = true; warnPG(`${it.kind} ${it.id}: ${e}`); } }
    sf.items = sf.items.filter(it => !it.dead);
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const it of sf.items) { const b = ITEM[it.kind].bounds(it); if (!b) continue; it._b = b; x0 = Math.min(x0, b[0]); y0 = Math.min(y0, b[1]); x1 = Math.max(x1, b[0] + b[2]); y1 = Math.max(y1, b[1] + b[3]); }
    sf.bounds = x0 < x1 ? [x0, y0, x1, y1] : [0, 0, W, H];
    sf.WC = canvas(WCMAX, WCMAX); sf.WX = ctx2(sf.WC); sf.SC = canvas(W, H); sf.SX = ctx2(sf.SC);
  }
  for (const it of PG.screen.concat(PG.back)) { try { SITEM[it.kind].prep(it); } catch (e) { it.dead = true; warnPG(`${it.kind}: ${e}`); } }
  PG.screen = PG.screen.filter(it => !it.dead); PG.back = PG.back.filter(it => !it.dead);
  const gc = {}; for (const g of (PG.grounds || [])) { const k = JSON.stringify(g.colors || null); g.cv = gc[k] || (gc[k] = groundCanvas(g)); }
  if (PG.scan) { const per = Math.max(2, Math.round(fin(PG.scan.period, 14))), c = canvas(1, per), x = c.getContext('2d'), d = x.createImageData(1, per);
    for (let i = 0; i < per; i++) { const v = Math.round(255 * (1 - fin(PG.scan.amp, 0.025) * (0.5 - 0.5 * Math.cos(TAU * i / per)))); d.data[i * 4] = d.data[i * 4 + 1] = d.data[i * 4 + 2] = v; d.data[i * 4 + 3] = 255; }
    x.putImageData(d, 0, 0); SCAN = c; }
}
const _cam = {}, _P = {}, _pl = {};
const PROFON = () => typeof window !== 'undefined' && window.__pgprof_on;
let PT = 0; const pmark = (k, x) => { if (!PROFON()) return; try { x.getImageData(0, 0, 1, 1); } catch (e) { /* */ } const n = performance.now(); (window.__pgprof = window.__pgprof || {})[k] = ((window.__pgprof || {})[k] || 0) + (n - PT); PT = n; };
function renderSurface(sf, t) {
  const c = camOf(sf, t, _cam); if (c.op <= 0.003) return;
  if (PROFON()) PT = performance.now();
  const P = homog(c, sf.persp, _P), m = 0.06;
  let u0 = 1e9, v0 = 1e9, u1 = -1e9, v1 = -1e9, ok = true;
  for (const [a, b] of [[-m * W, -m * H], [W * (1 + m), -m * H], [-m * W, H * (1 + m)], [W * (1 + m), H * (1 + m)], [W / 2, -m * H], [W / 2, H * (1 + m)]]) {
    const q = toPlane(P, a, b, _pl); if (!q.ok) { ok = false; break; } u0 = Math.min(u0, q.u); v0 = Math.min(v0, q.v); u1 = Math.max(u1, q.u); v1 = Math.max(v1, q.v); }
  const B = sf.bounds, M = sf.bg ? 4000 : 2;
  if (!ok) { u0 = B[0] - M; v0 = B[1] - M; u1 = B[2] + M; v1 = B[3] + M; }
  u0 = Math.max(u0, B[0] - M); v0 = Math.max(v0, B[1] - M); u1 = Math.min(u1, B[2] + M); v1 = Math.min(v1, B[3] + M);
  if (u1 - u0 < 1 || v1 - v0 < 1) return;
  let kw = 0; for (const [a, b] of [[u0, v0], [u1, v0], [u0, v1], [u1, v1], [(u0 + u1) / 2, (v0 + v1) / 2]]) kw = Math.max(kw, P.f / Math.max(P.Zc * 0.05, depthAt(P, a, b)));
  let need = 0.5; for (const it of sf.items) { if (t < it.t0 || t > it.t1 || opAt(it.op, t) <= 0.003) continue; const b = it._b;   // the finest detail on view decides the window scale
    if (b && (b[0] > u1 || b[1] > v1 || b[0] + b[2] < u0 || b[1] + b[3] < v0)) continue; need = Math.max(need, it.kind === 'page' ? 1 / Math.max(0.05, it.sp || 1) : (it.kind === 'date' ? KCAP : (it.kind === 'avatar' ? 2.0 : 1))); }
  kw = Math.max(0.03, Math.min(fin(sf.kcap, KCAP), need, kw * fin(sf.res, 1), (WCMAX - 4) / (u1 - u0), (WCMAX - 4) / (v1 - v0)));
  const ww = Math.ceil((u1 - u0) * kw), wh = Math.ceil((v1 - v0) * kw), x = sf.WX;
  rst(x); x.clearRect(0, 0, Math.min(WCMAX, ww + 4), Math.min(WCMAX, wh + 4));
  if (sf.bg) { x.fillStyle = sf.bg; x.fillRect(0, 0, ww + 2, wh + 2); }
  x.setTransform(kw, 0, 0, kw, -u0 * kw, -v0 * kw);
  const V = { u0, v0, uw: u1 - u0, vh: v1 - v0, k: kw };
  for (const it of sf.items) { if (t < it.t0 || t > it.t1) continue; const b = it._b;
    if (b && (b[0] > u1 || b[1] > v1 || b[0] + b[2] < u0 || b[1] + b[3] < v0)) continue;
    ITEM[it.kind].draw(x, it, t, V); x.setTransform(kw, 0, 0, kw, -u0 * kw, -v0 * kw); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; }
  rst(x); pmark('composite', x);
  const s = sf.SX; rst(s); s.clearRect(0, 0, W, H);
  if (P.flat) { const k = P.f / P.Zc / kw, cz = P.a, sz = P.c; toScreen(P, u0, v0, _q); s.setTransform(cz * k, sz * k, -sz * k, cz * k, _q.x, _q.y); s.drawImage(sf.WC, 0, 0, ww, wh, 0, 0, ww, wh); rst(s); }
  else drawPlane(s, P, sf.WC, kw, u0, v0, ww / kw, wh / kw, fin(sf.cell, CELL));
  pmark('mesh', s);
  const bl = opAt(sf.blur, t, 0); if (bl > 0.3) blurAll(sf.SC, s, bl);
  if (sf.dof) { const d = sf.dof, px = opAt(d.px, t, 0); if (px > 0.3) dofPass(sf.SC, s, P, { px, band: opAt(d.band, t, 0.3), ramp: opAt(d.ramp, t, 0.35), far: fin(d.far, 1), near: fin(d.near, 0.8) }, sf.focus ? [opAt(sf.focus[0], t, 0), opAt(sf.focus[1], t, 0)] : null); }
  pmark('dof', s);
  const nsm = smearPass(sf.SC, s, sf, t, P); pmark('smear', s); if (PROFON()) window.__pgprof.nsmear = nsm;
  const dm = opAt(sf.dim, t, 0); if (dm > 0.003) { s.globalCompositeOperation = 'source-atop'; s.fillStyle = `rgba(0,0,0,${cl(dm).toFixed(3)})`; s.fillRect(0, 0, W, H); rst(s); }
  FX.globalAlpha = cl(c.op); FX.drawImage(sf.SC, 0, 0); FX.globalAlpha = 1; pmark('final', FX);
  if (PROFON()) window.__pgprof.win = [Math.round(ww), Math.round(wh), +kw.toFixed(2)];
}
XC.PG = { setMesh: m => { MESHMODE = m; }, state: () => ({ surfaces: PG.order.length, items: PG.items.length, screen: PG.screen.length }),
  cam: (id, t) => { prepAll(); const sf = PG.surf[id]; return sf ? camOf(sf, t, {}) : null; },
  keys: id => { prepAll(); const sf = PG.surf[id]; return sf ? JSON.parse(JSON.stringify({ K: sf.K, cam: sf.cam, moves: sf.moves, t0: sf.t0, t1: sf.t1, bounds: sf.bounds })) : null; } };
function renderAt(t) {
  prepAll(); rst(FX); FX.fillStyle = '#000'; FX.fillRect(0, 0, W, H);
  for (const g of (PG.grounds || [])) { if (t < fin(g.t0, 0) || t > fin(g.t1, 1e9)) continue; const a = opAt(g.op, t); if (a > 0.003 && g.cv) { FX.globalAlpha = a; FX.drawImage(g.cv, 0, 0); FX.globalAlpha = 1; break; } }
  for (const it of PG.back) if (t >= it.t0 && t <= it.t1) SITEM[it.kind].draw(FX, it, t);
  const list = PG.order.map(id => PG.surf[id]).filter(sf => t >= sf.t0 && t < sf.t1).sort((a, b) => a.order - b.order);
  for (const sf of list) renderSurface(sf, t);
  for (const it of PG.screen) if (t >= it.t0 - 0.01 && t <= it.t1) SITEM[it.kind].draw(FX, it, t);
  rst(FX);
}
GEN.pg_dyn = (p, pw, ph) => { prepAll(); return F; };
HOOK.pre.push(t => { if (PG.on) renderAt(t); });
HOOK.post.push((t, X) => { if (!PG.on || !SCAN) return; const s = PG.scan; if (t < fin(s.t0, 0) || t > fin(s.t1, 1e9)) return;
  rst(X); X.globalCompositeOperation = 'multiply'; X.fillStyle = X.createPattern(SCAN, 'repeat'); X.fillRect(0, 0, W, H); rst(X); });
// the surface camera as a screen point (for cards that rise out of a page point)
function screenOf(sfId, u, v, t) { const sf = PG.surf[sfId]; if (!sf || !sf.K) return [W / 2, H / 2]; const P = homog(camOf(sf, t, {}), sf.persp, {}), q = toScreen(P, u, v, {}); return [q.x, q.y]; }

// ── grade presets ─────────────────────────────────────────────────────────────────────────────────────────────
PRESET.pg_teal = { b: 1.0, c: 1.05, s: 0.9, wash: [['#0d3d38', 0.26, 'screen'], ['#1c6b62', 0.14, 'soft-light']] };
PRESET.pg_white = { b: 0.97, c: 1.04, s: 0.96, wash: [['#dfe9ee', 0.12, 'multiply']] };
PRESET.pg_dark = { b: 0.92, c: 1.06, s: 0.88, wash: [['#0b2a27', 0.22, 'screen']] };

// ══ skills ═════════════════════════════════════════════════════════════════════════════════════════════════════
function dynLayer(r, E) {
  if (r.dyn) return []; r.dyn = true;
  return [{ id: 'pg_dyn', kind: 'procedural', gen: 'pg_dyn', space: 'screen', x: W / 2, y: H / 2, w: W, h: H, dof: false, opaque: true, in: 0, out: (E && E.D || D) + 1, tags: ['plate'] }];
}
function begin(n, E) { const r = R(E); if (!(E && E.sandbox)) r.on = true; return r; }
function sfOf(r, n) { const s = surf(r, n.surface); if (!s) warnPG(`${n.skill || 'node'} ${n.id}: no surface ${n.surface}`); return s; }
const off = (sf, page) => (sf && sf.pages[page]) || { x: 0, y: 0, s: 1 };
// a page drawn on a surface at (x, y) and scale s (a hi-res scan registered over the figure box of another page: s = box w / scan w)
const tr = (o, q) => { const s = fin(o.s, 1); return [q[0] * s + o.x, q[1] * s + o.y, q[2] * s, q[3] * s]; };
function boxIn(sf, page, key) { const b = pbox(page, key); if (!b) return null; return tr(off(sf, page), b); }
function wordsIn(sf, page, key) { const w = pwords(page, key); if (!w) return null; const o = off(sf, page); return w.map(q => tr(o, q).concat([q[4]])); }
function charsIn(sf, page, key) { const w = pchars(page, key); if (!w) return null; const o = off(sf, page); return w.map(q => tr(o, q).concat([q[4]])); }
function pageFields(sf, page) { const p = pageOf(page) || {}, o = off(sf, page); return { img: p.img, pw: p.w * fin(o.s, 1), ox: o.x, oy: o.y }; }
// a camera value that names a box: {at, page?, fit | fit_h | zoom, ax, ay, fdx, fdy, …rest} → {x, y, zoom?, …rest}
const AKEYS = ['at', 'page', 'fit', 'fit_h', 'ax', 'ay', 'fdx', 'fdy'];
function anchorOf(sf, v, zAt) {
  if (!v || typeof v !== 'object' || Array.isArray(v) || v.at === undefined || v.at === null) return v;
  const pid = v.page || (sf && Object.keys(sf.pages)[0]);
  const o = {}; for (const k in v) if (!AKEYS.includes(k)) o[k] = v[k];
  const b = sf ? boxIn(sf, pid, v.at) : null;
  if (!b) { warnPG(`anchor: no box ${JSON.stringify(v.at)} on ${pid}`); return o; }
  let z = v.zoom; if (v.fit) z = v.fit * W / Math.max(1, b[2]); else if (v.fit_h) z = v.fit_h * H / Math.max(1, b[3]);
  if (z !== undefined) o.zoom = z;
  const zz = z !== undefined ? z : (zAt ? zAt() : 1);
  o.x = b[0] + b[2] * fin(v.ax, 0.5) - fin(v.fdx, 0) * W / zz;
  o.y = b[1] + b[3] * fin(v.ay, 0.5) - fin(v.fdy, 0) * H / zz;
  return o;
}
function boxPoint(sf, page, at, ax, ay) { const b = boxIn(sf, page || (sf && Object.keys(sf.pages)[0]), at); return b ? [b[0] + b[2] * fin(ax, 0.5), b[1] + b[3] * fin(ay, 0.5)] : null; }
function focusOf(sf, f) {                                    // 'box' | [[t, 'box', page?], …] | the r14 forms ([x, y] / [[keys x], [keys y]])
  if (typeof f === 'string') return boxPoint(sf, null, f) || null;
  if (Array.isArray(f) && f.length && Array.isArray(f[0]) && f[0].length === 2 && typeof f[0][1] === 'string') {
    const kx = [], ky = []; for (const [t, k, pg] of f) { const p = boxPoint(sf, pg || null, k); if (p) { kx.push([t, p[0]]); ky.push([t, p[1]]); } }
    return kx.length ? [kx, ky] : null; }
  return f;
}
const sfx = (t, sound, db, extra) => Object.assign({ t: +(+t).toFixed(3), sound, db }, extra || {});

SK.screen_plane_3d = {
  family: 'camera', dur: 10, inputs: ['capture:page_png', 'path:camera_keys'],
  doc: 'A real page capture on a tilted 3D plane: a virtual camera scrolls / pans / pushes along it (homography mesh), the far side defocuses, motion smears, scanlines.',
  params: { surface: 'A', page: 'demo', pages: null, x: 0, y: 0, cam: [[0, { x: 800, y: 450, zoom: 1, rx: 8, ry: -10, rz: -2 }]], persp: 1600,
    dof: { px: 6, band: 0.3, ramp: 0.35, far: 1, near: 0.75 }, focus: null, drift: { x: 0, y: 0, zoom: 0.004 }, bg: null, order: 0,
    shutter: 0.022, smear: true, op: null, blur: null, dim: null, page_op: null, res: 1, kcap: null },
  example: { skill: 'screen_plane_3d', t: 0, dur: 8, surface: 'A', page: 'channel', cam: [[0, { x: 900, y: 700, zoom: 1.2, rx: 8, ry: -10, rz: -2 }], [8, { y: 1500 }]] },
  expand(n, E) {
    const r = begin(n, E);
    const cam = (n.cam || []).map(k => Array.isArray(k) ? [k[0], k[1], k[2]] : [k.t, k, k.ease]);
    if (n.op) cam.push(...normKeys(n.op).map(k => [k.t, { op: k.v }, k.e]));
    const sf = newSurface(r, n.surface, { t0: n.t, t1: n.t + n.dur, order: fin(n.order, 0), cam, persp: fin(n.persp, 1600), dof: n.dof, focus: n.focus,
      drift: n.drift, bg: n.bg, smear: n.smear, shutter: fin(n.shutter, 0.022), blur: n.blur, dim: n.dim, res: n.res, kcap: n.kcap });
    const pl = n.pages || (n.page ? [{ page: n.page, x: n.x, y: n.y, op: n.page_op }] : []);
    for (const q of pl) { const p = pageOf(q.page); let x = fin(q.x, 0), y = fin(q.y, 0), sc = fin(q.s, 1);
      if (q.on && q.at !== undefined && p) {                // registered over a box of another page on this surface (its figure): fill the box width
        const b = boxIn(sf, q.on, q.at); if (b) { sc = b[2] / Math.max(1, p.w); x = b[0]; y = b[1] + fin(q.dy, 0) * b[3]; } else warnPG(`page ${q.page}: no box ${q.at} on ${q.on}`); }
      sf.pages[q.page] = { x, y, s: sc };
      if (!p) { if (!(E && E.sandbox)) warnPG(`no page ${q.page} in S.pages`); continue; }
      addItem(r, sf, { kind: 'page', page: q.page, img: p.img, x, y, w: p.w * sc, h: p.h * sc, op: q.op || null, z: fin(q.z, 0) }); }
    sf.cam = sf.cam.map(k => [k[0], anchorOf(sf, k[1]), k[2]]);
    sf.focus = focusOf(sf, sf.focus);
    return { layers: dynLayer(r, E), sfx: [] };
  } };
SK.pg_camera = {
  family: 'camera', dur: 1, inputs: ['surface'],
  doc: 'One camera move of a page surface (absolute x / y / zoom / rx / ry / rz / sx / sy / op, or dx / dy / zmul …), spliced like core moves.',
  params: { surface: 'A', ease: 'smooth' },
  example: { skill: 'pg_camera', t: 3, dur: 2, surface: 'A', y: 1400, zoom: 1.1, ease: 'inOutSine' },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const mv = { t: n.t, dur: n.dur, ease: n.ease }; for (const k of CF.concat(Object.keys(REL), ['zmul'])) if (n[k] !== undefined) mv[k] = n[k];
    if (n.at !== undefined && n.at !== null) { const a = {}; for (const k of AKEYS.concat(['zoom'])) if (n[k] !== undefined) a[k] = n[k];
      Object.assign(mv, anchorOf(sf, a, () => { compileSurface(sf); return camOf(sf, n.t, {}).zoom; })); }
    sf.moves.push(mv); return { layers: dynLayer(r, E), sfx: n.whoosh ? [sfx(n.t + n.dur * 0.45, n.whoosh, fin(n.db, -16))] : [] }; } };
SK.s_curve_travel = {
  family: 'camera', dur: 3.1, inputs: ['element:from', 'element:to'],
  doc: 'One continuous camera travel between two elements a screen apart: the first accelerates out of frame, the second decelerates into place (asymmetric S-curve, ~3x average speed at the peak), smeared at the midpoint.',
  params: { surface: 'A', to: {}, accel: 0.39, pin: 4, pout: 3, whoosh: 'whoosh_deep', db: -14 },             // to: only the fields it names (core merges defaults one level deep)
  example: { skill: 's_curve_travel', t: 1.6, dur: 3.1, surface: 'A', to: { y: 520 } },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n), name = sCurveName(n.accel, n.pin, n.pout);
    if (sf) { const mv = Object.assign({ t: n.t, dur: n.dur, ease: name }, anchorOf(sf, n.to || {}, () => { compileSurface(sf); return camOf(sf, n.t, {}).zoom; })); sf.moves.push(mv); }
    return { layers: dynLayer(r, E), sfx: n.whoosh ? [sfx(n.t + n.dur * fin(n.accel, 0.39) - 0.05, n.whoosh, fin(n.db, -14), { peak: true })] : [] }; } };
SK.ui_isolate_reveal = {
  family: 'person', dur: 1.8, inputs: ['capture:page', 'capture:avatar_hi', 'rect:avatar_in_page'],
  doc: 'The round profile picture alone on the dark ground; as the camera pans/pulls back, the rest of the page (banner, name, buttons, tabs) fades up around it — the avatar was part of the page all along.',
  params: { surface: 'A', page: 'demo', avatar: 'demo_avatar', avatar_crop: null, box: 'avatar', reveal: 0.67, to: null, glow: { color: '#3FE0F0', px: 46, alpha: 0.55 },
    glow_out: 0.8, keep: false, with: null, whoosh: 'whoosh_deep', db: -17, ease: 'inOutSine' },
  example: { skill: 'ui_isolate_reveal', t: 4.6, dur: 1.7, surface: 'A', page: 'channel', avatar: 'avatar_hi', box: 'avatar', to: { x: 1300, zoom: 1.3 } },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const b = boxIn(sf, n.page, n.box);
    if (b) addItem(r, sf, { kind: 'avatar', img: n.avatar, crop: n.avatar_crop || null, cx: b[0] + b[2] / 2, cy: b[1] + b[3] / 2, r: Math.min(b[2], b[3]) / 2, glow: n.glow,
      glow_op: [[n.t, 1], [n.t + fin(n.glow_out, 0.8), 0]], op: n.keep ? null : [[n.t + fin(n.reveal, 0.67) + 0.4, 1], [n.t + fin(n.reveal, 0.67) + 0.9, 0]], z: 5 });
    // keep: the picture stays on the page as an annotation (it is not the page's own avatar); with: more page ids that
    // reveal together with this one (a hi-res scan registered over a picture of the page)
    const ids = [n.page].concat(Array.isArray(n.with) ? n.with : (n.with ? [n.with] : []));
    for (const pg of sf.items.filter(it => it.kind === 'page' && ids.includes(it.page))) pg.op = [[0, 0], [n.t, 0], [n.t + fin(n.reveal, 0.67), 1, 'smooth']];
    if (n.to) sf.moves.push(Object.assign({ t: n.t, dur: n.dur, ease: n.ease }, anchorOf(sf, n.to, () => { compileSurface(sf); return camOf(sf, n.t, {}).zoom; })));
    return { layers: dynLayer(r, E), sfx: n.whoosh ? [sfx(n.t + n.dur * 0.45, n.whoosh, fin(n.db, -17))] : [] }; } };
SK.type_date_follow = {
  family: 'text', dur: 2.0, inputs: ['text:date'],
  doc: 'A big glowing soft-serif date types in letter by letter (each letter grey → white), the camera follows the cursor (line start drifts right → left of frame).',
  params: { surface: 'A', text: '15th of October, 2026', x: 0, y: -900, size: 0, width: 0.86, zoom_ref: 0, font: 'Lora', weight: 700, cps: 11, char_times: null,
    color: '#F2F2F2', from_color: '#707070', fade: 0.1, glow: { px: 14, alpha: 0.5 }, shadow: { dx: 0, dy: 3, blur: 8, alpha: 0.6 },
    follow: { from: 0.27, to: 0.07, tau: 0.5 }, keys_hz: 30, click: 'click_ui', db: -30, at: null, screens: 1.0 },
  example: { skill: 'type_date_follow', t: 0, dur: 2.2, surface: 'A', text: '15th of October, 2026', x: 0, y: -980 },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    compileSurface(sf);                                     // the zoom the date is seen at (for its size)
    const z0 = fin(n.zoom_ref, 0) || camOf(sf, n.t + n.dur, {}).zoom;
    let size = fin(n.size, 0);
    const mx = ctx2(canvas(4, 4)); mx.font = `${n.weight} 100px "${n.font}", Georgia, serif`; const w100 = mx.measureText(String(n.text)).width || 1000;
    if (!size) size = n.width * W / z0 / w100 * 100;
    if (n.at) { const b = boxIn(sf, n.page || Object.keys(sf.pages)[0], n.at);      // the date sits `screens` frames above the box, at its left edge
      if (b) { n.x = b[0]; n.y = b[1] + b[3] / 2 - fin(n.screens, 1) * H / z0 + 30; } else warnPG(`date ${n.id}: no box ${n.at}`); }
    const it = addItem(r, sf, { kind: 'date', text: n.text, x: n.x, y: n.y, size, font: n.font, weight: n.weight, cps: n.cps, char_times: n.char_times,
      color: n.color, from_color: n.from_color, fade: n.fade, glow: n.glow, shadow: n.shadow, t0: n.t, z: 3, op: n.op || null });
    const fl = n.follow; if (fl) { const nk = Math.max(2, Math.round(n.dur * fin(n.keys_hz, 30))), keys = [];
      for (let i = 0; i <= nk; i++) { const t = n.t + n.dur * i / nk, zz = camOf(sf, t, {}).zoom, fx = mix(fl.from, fl.to, 1 - Math.exp(-(t - n.t) / fin(fl.tau, 0.5)));
        keys.push({ t, dur: 0, x: n.x - (fx * W - W / 2) / zz, ease: 'linear' }); }
      // as linear keys: one move per segment
      for (let i = 1; i < keys.length; i++) sf.moves.push({ t: keys[i - 1].t, dur: keys[i].t - keys[i - 1].t, x: keys[i].x, ease: 'linear' });
      sf.cam.push([n.t, { x: keys[0].x }, 'hold']); }
    const per = 1 / fin(n.cps, 11), cues = [];
    if (n.click) for (let i = 0; i < String(n.text).length; i += 2) if (String(n.text)[i] !== ' ') cues.push(sfx(n.t + i * per, n.click, fin(n.db, -30)));
    return { layers: dynLayer(r, E), sfx: cues }; } };
SK.highlighter_swipe = {
  family: 'text', dur: 1.8, inputs: ['rects:words[]', 'audio:word_times[]'],
  doc: 'A highlight grows behind real words on a captured page exactly as the narrator reads them (red rough marker / yellow clean / dry brush); dark pages keep their white text on top.',
  params: { surface: 'A', page: 'demo', words: 'title', times: [], color: '#ED0C2A', edge: 'rough', mode: 'auto', lead: 0.1, pad_y: 0.16, pad_x: null, alpha: 0.92,
    sound: 'marker', db: -26 },
  example: { skill: 'highlighter_swipe', t: 10.6, dur: 1.8, surface: 'A', page: 'channel', words: 'v1_title', times: [[10.9, 11.0], [11.04, 11.4]] },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const words = wordsIn(sf, n.page, n.words), p = pageOf(n.page) || {};
    if (!words || !words.length) { warnPG(`highlighter ${n.id}: no words ${n.words}`); return { layers: dynLayer(r, E) }; }
    const times = (n.times && n.times.length ? n.times : words.map((q, i) => [n.t + i * n.dur / words.length, n.t + (i + 1) * n.dur / words.length]));
    const mode = n.mode === 'auto' ? (p.theme === 'dark' ? 'under' : 'multiply') : n.mode;
    addItem(r, sf, Object.assign(pageFields(sf, n.page), { kind: 'hl', words, times, color: n.color, edge: n.edge, mode, lead: n.lead, pad_y: n.pad_y, pad_x: n.pad_x == null ? undefined : n.pad_x,
      alpha: n.alpha, z: 6, op: n.op || null }));
    return { layers: dynLayer(r, E), sfx: n.sound ? [sfx(times[0][0] - n.lead, n.sound, fin(n.db, -26), { dur: Math.min(1.2, times[times.length - 1][1] - times[0][0]) })] : [] }; } };
SK.brush_marker = {
  family: 'text', dur: 1.0, inputs: ['rect:line'],
  doc: 'A red dry-brush marker wipes left → right behind a line of a captured page (views · date), multiplied so the text stays readable.',
  params: { surface: 'A', page: 'demo', box: 'views_date', color: '#E2000D', ease: 'inOutSine', pad_x: 0.25, pad_y: 0.32, sound: 'marker', db: -22 },
  example: { skill: 'brush_marker', t: 15.8, dur: 1.0, surface: 'C', page: 'watch', box: 'views_date' },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const b = boxIn(sf, n.page, n.box); if (!b) { warnPG(`brush ${n.id}: no box ${n.box}`); return { layers: dynLayer(r, E) }; }
    addItem(r, sf, { kind: 'brush', box: b, t0: n.t, dur: n.dur, color: n.color, ease: n.ease, pad_x: n.pad_x, pad_y: n.pad_y, z: 6 });
    return { layers: dynLayer(r, E), sfx: n.sound ? [sfx(n.t, n.sound, fin(n.db, -22), { dur: n.dur })] : [] }; } };
SK.colorize_on_name = {
  family: 'photo', dur: 1.5, inputs: ['capture:thumbnail', 'mask:people', 'audio:name_times[]'],
  doc: 'In a captured thumbnail the people are black-and-white; each turns to full colour as the narrator names them (colour original + person masks, never AI colour).',
  params: { surface: 'A', page: 'demo', box: 'thumb', mask: 'demo_mask', people: [{ x0: 0, x1: 1, t: 1 }], ramp: 0.55, lead: 0.27, contrast: 1.08 },
  example: { skill: 'colorize_on_name', t: 12, surface: 'A', page: 'channel', box: 'v1_thumb', mask: 'thumb_mask', people: [{ x0: 0, x1: 1, t: 13.8 }] },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const b = boxIn(sf, n.page, n.box); if (!b) { warnPG(`colorize ${n.id}: no box`); return { layers: dynLayer(r, E) }; }
    addItem(r, sf, Object.assign(pageFields(sf, n.page), { kind: 'colorize', box: b, mask: n.mask, people: n.people, ramp: n.ramp, lead: n.lead, contrast: n.contrast, z: 4, op: n.op || null }));
    return { layers: dynLayer(r, E), sfx: (n.people || []).map(p => sfx(fin(p.t, n.t) - fin(n.lead, 0.27), 'shimmer', -27)) }; } };
SK.type_on_page_text = {
  family: 'text', dur: 0.9, inputs: ['capture:page', 'rects:chars[]'],
  doc: 'The title of the page types in letter by letter (the real captured glyphs revealed one by one, the newest fading in) while the camera pulls back to where it lives.',
  params: { surface: 'C', page: 'demo', chars: 'title', cps: 25, char_times: null, cover_from: null, bg: '#FFFFFF', fade: 0.12, sound: 'click_ui', db: -30 },
  example: { skill: 'type_on_page_text', t: 18.1, dur: 0.9, surface: 'C', page: 'watch', chars: 'title' },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const ch = charsIn(sf, n.page, n.chars); if (!ch || !ch.length) { warnPG(`typed ${n.id}: no chars`); return { layers: dynLayer(r, E) }; }
    const cps = n.char_times ? n.cps : Math.max(n.cps, ch.length / Math.max(0.2, n.dur));
    addItem(r, sf, Object.assign(pageFields(sf, n.page), { kind: 'typed', chars: ch, tt: n.t, cps, char_times: n.char_times, cover_from: n.cover_from == null ? undefined : n.cover_from, bg: n.bg, fade: n.fade, z: 5 }));
    const cues = []; if (n.sound) for (let i = 0; i < ch.length; i += 3) cues.push(sfx(n.t + i / cps, n.sound, fin(n.db, -30)));
    return { layers: dynLayer(r, E), sfx: cues }; } };
SK.progress_race = {
  family: 'number', dur: 3.0, inputs: ['rect:bar', 'rect:readout', 'capture:clean_plate', 'capture:glyph_atlas'],
  doc: "A video player's red progress bar and its duration read-out race to the full length while the narrator says how long it is (glyphs from the player's own font).",
  params: { surface: 'C', page: 'demo', bar: 'bar', dur_box: 'dur', plate_img: null, plate_box: null, atlas_img: null, atlas_chars: null, atlas_scale: 1, dy: 0,
    total: 3479, from: 60, show_from: null, color: '#FF0033', knob: null, knob_r: null, ease: 'outCubic', fmt: 'time', sound: 'click_ui', db: -31 },
  example: { skill: 'progress_race', t: 22.3, dur: 4.0, surface: 'C', page: 'watch', bar: 'bar', dur_box: 'dur', total: 3479 },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const bar = n.bar ? boxIn(sf, n.page, n.bar) : null; if (!bar && n.fmt !== 'int') { warnPG(`race ${n.id}: no bar`); return { layers: dynLayer(r, E) }; }
    const prec = pageOf(n.page) || {}, parts = prec.parts || {};                // pagecap number parts: {plate_img, plate_box, atlas_img, atlas_chars}
    const plateBox = n.plate_box || parts.plate_box, plateImg = n.plate_img || parts.plate_img, atlasImg = n.atlas_img || parts.atlas_img, atlasChars = n.atlas_chars || parts.atlas_chars;
    const db = boxIn(sf, n.page, n.dur_box), pb = plateBox ? (Array.isArray(plateBox) ? (() => { const o = off(sf, n.page); return [plateBox[0] + o.x, plateBox[1] + o.y, plateBox[2], plateBox[3]]; })() : boxIn(sf, n.page, plateBox)) : null;
    addItem(r, sf, { kind: 'race', bar, dur_box: db, plate_img: plateImg, plate_box: pb, atlas_img: atlasImg, atlas_chars: atlasChars, atlas_scale: n.atlas_scale, dy: n.dy,
      tr: n.t, dur: n.dur, total: n.total, from: n.from, show_from: n.show_from == null ? undefined : n.show_from, color: n.color, knob: n.knob, knob_r: n.knob_r == null ? undefined : n.knob_r, ease: n.ease, fmt: n.fmt, z: 7 });
    const step = n.fmt === 'int' ? Math.max(1, (n.total - n.from) / 16) : 60;
    const cues = []; if (n.sound) { let last = -1; for (let i = 0; i <= 40; i++) { const tt = n.t + n.dur * i / 40, v = Math.floor(mix(n.from, n.total, ease(n.ease, i / 40)) / step);
      if (v !== last && cues.length < 26) { cues.push(sfx(tt, n.sound, fin(n.db, -31) - i * 0.15)); last = v; } } }
    return { layers: dynLayer(r, E), sfx: cues }; } };
SK.counter_scrub = Object.assign({}, SK.progress_race, { doc: 'Alias of progress_race (r14 study id): the progress bar + read-out race to the full length.' });
SK.number_race = Object.assign({}, SK.progress_race, {
  family: 'number', inputs: ['rect:number', 'capture:clean_plate', 'capture:glyph_atlas', 'audio:number_time'],
  doc: "A number printed on a captured page counts up to its real value while the narrator says it — drawn in the page's own glyphs (an atlas captured from the page) over a clean plate of the same pixels (the digits made transparent before the screenshot).",
  params: Object.assign({}, SK.progress_race.params, { bar: null, fmt: 'int', dur_box: 'num', from: 0, total: 2403, color: null }),
  example: { skill: 'number_race', t: 16.2, dur: 1.5, surface: 'C', page: 'wiki', dur_box: 'num', plate_img: 'wiki_plate', plate_box: 'plate', atlas_img: 'wiki_atlas', total: 2403, show_from: 14.5 } });
SK.selection_highlight = {
  family: 'text', dur: 2.6, inputs: ['rects:words[]', 'audio:word_times[]'],
  doc: 'An I-beam cursor appears, then a black text selection (white letters) runs over a real quote word by word, a beat behind the narrator.',
  params: { surface: 'C', page: 'demo', words: 'comment', times: [], lag: 0.27, fill: '#1C1E1D', cursor_t0: null, cursor_color: '#111111' },
  example: { skill: 'selection_highlight', t: 35.4, dur: 2.6, surface: 'C', page: 'watch', words: 'comment', times: [[35.6, 35.8], [35.8, 35.96]] },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const words = wordsIn(sf, n.page, n.words); if (!words || !words.length) { warnPG(`selection ${n.id}: no words`); return { layers: dynLayer(r, E) }; }
    const times = (n.times && n.times.length ? n.times : words.map((q, i) => [n.t + i * n.dur / words.length, n.t + (i + 1) * n.dur / words.length]));
    addItem(r, sf, Object.assign(pageFields(sf, n.page), { kind: 'sel', words, times, lag: n.lag, fill: n.fill, cursor_t0: n.cursor_t0 == null ? undefined : n.cursor_t0, cursor_color: n.cursor_color, z: 7 }));
    return { layers: dynLayer(r, E), sfx: [sfx(fin(n.cursor_t0, times[0][0] + n.lag - 0.4), 'click_ui', -28)] }; } };
SK.censor_blur = {
  family: 'text', dur: 0, inputs: ['rect:word'],
  doc: "A soft blurred patch over a word / a name / an avatar of a captured page (a private person's identity, a slur) — attached to the page.",
  params: { surface: 'C', page: 'demo', box: 'author', px: 9, radius: 0.25 },
  example: { skill: 'censor_blur', t: 0, surface: 'C', page: 'watch', box: 'c_author' },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    let b = Array.isArray(n.box) && Array.isArray(n.box[0]) ? n.box : [n.box];
    if (typeof n.box === 'string' && n.box.endsWith('*')) { const pre = n.box.slice(0, -1), bx = (pageOf(n.page) || {}).boxes || {};   // 'blur*' = every box named blur…
      b = Object.keys(bx).filter(k => k.startsWith(pre)).sort(); }
    for (const k of b) { const bb = Array.isArray(k) ? (() => { const o = off(sf, n.page); return [k[0] + o.x, k[1] + o.y, k[2], k[3]]; })() : boxIn(sf, n.page, k); if (!bb) continue;
      addItem(r, sf, Object.assign(pageFields(sf, n.page), { kind: 'blur', box: bb, px: n.px, radius: n.radius, z: 8 })); }
    return { layers: dynLayer(r, E), sfx: [] }; } };
SK.icon_card_pop = {
  family: 'frame', dur: 1.0, inputs: ['icon', 'point:origin'],
  doc: 'A dark rounded card with a thick white border and a flat pictogram grows out of a point in the picture to centre frame (easeOutExpo); optional red X strike (x: {t0}).',
  params: { card: 'card1', icon: 'phone_short', img: null, img_crop: null, img_filter: null, w: 0.25, aspect: 1.7, from: [960, 700], from_page: null, to: [0.5, 0.42], s0: 0.05,
    follow: null, colors: null, x: null, t1: null, sound: 'pop', db: -16 },
  example: { skill: 'icon_card_pop', t: 28.4, card: 'card1', icon: 'phone_short', from: [1100, 560], to: [0.5, 0.42], x: { t0: 30.05 } },
  expand(n, E) { const r = begin(n, E);
    let from = n.from; if (n.from_page) from = { surface: n.from_page.surface, u: n.from_page.u, v: n.from_page.v, at: n.from_page.at, page: n.from_page.page, ax: n.from_page.ax, ay: n.from_page.ay };
    const it = { kind: 'card', id: n.card, t0: n.t, t1: fin(n.t1, 1e9), dur: n.dur, icon: n.icon, img: n.img, img_crop: n.img_crop, img_filter: n.img_filter, w: n.w, aspect: n.aspect, to: n.to, s0: n.s0,
      follow: n.follow, colors: n.colors, x: n.x, op: n.op || null, from_spec: from };
    it.from = Array.isArray(from) ? from : [W / 2, H / 2];
    const uvOf = q => { if (q && q.at !== undefined && q.at !== null) { const p = boxPoint(PG.surf[q.surface], q.page, q.at, q.ax, q.ay); if (p) { q.u = p[0]; q.v = p[1]; } } return q; };
    if (!Array.isArray(from) && from) r.post.push(() => { uvOf(from); it.from = screenOf(from.surface, from.u, from.v, n.t); });
    if (it.follow && it.follow.at !== undefined) r.post.push(() => { it.follow = uvOf(Object.assign({}, it.follow)); });
    r.screen.push(it);
    const cues = n.sound ? [sfx(n.t, n.sound, fin(n.db, -16))] : [];
    if (n.x && n.x.t0 !== undefined) { const fr = fin(n.x.frames, 10) / FPS; cues.push(sfx(n.x.t0, 'marker', -18, { dur: fr }), sfx(n.x.t0 + fr * fin(n.x.gap, 1), 'marker', -18, { dur: fr })); }
    return { layers: dynLayer(r, E), sfx: cues }; } };
SK.red_x_strike = {
  family: 'frame', dur: 0.8, inputs: ['card'],
  doc: 'Two rough red marker strokes draw a big X across an icon card (first \\ then /), negating it — or, with surface + box, across words of a captured page (mode x | line).',
  params: { card: 'card1', frames: 10, color: '#C8102E', px: 9, gap: 1.0, rough: 2.2, overshoot: 0.04, surface: null, page: null, box: null, mode: 'x', page_px: null, page_rough: 0.06, pad_y: 0.25 },
  example: { skill: 'red_x_strike', t: 30.05, card: 'card1' },
  expand(n, E) { const r = begin(n, E);
    if (n.surface && n.box) { const sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
      const b = boxIn(sf, n.page, n.box); if (!b) { warnPG(`x ${n.id}: no box ${n.box}`); return { layers: dynLayer(r, E) }; }
      addItem(r, sf, { kind: 'xmark', box: b, tx: n.t, frames: n.frames, gap: n.gap, color: n.color, px: n.page_px == null ? undefined : n.page_px, rough: n.page_rough,
        overshoot: n.overshoot, pad_y: n.pad_y, mode: n.mode, z: 8, op: n.op || null });
      const fr0 = fin(n.frames, 10) / FPS, cues = [];
      for (let i = 0; i < (n.mode === 'line' ? 1 : 2); i++) cues.push(sfx(n.t + i * fr0 * fin(n.gap, 1), 'marker', -18, { dur: fr0 }));
      return { layers: dynLayer(r, E), sfx: cues }; }
    const c = r.screen.find(it => it.kind === 'card' && it.id === n.card);
    if (c) c.x = { t0: n.t, frames: n.frames, color: n.color, px: n.px, gap: n.gap, rough: n.rough, overshoot: n.overshoot };
    const fr = fin(n.frames, 10) / FPS;
    return { layers: dynLayer(r, E), sfx: [sfx(n.t, 'marker', -18, { dur: fr }), sfx(n.t + fr * fin(n.gap, 1), 'marker', -18, { dur: fr })] }; } };
SK.marker_circle = {
  family: 'text', dur: 0.45, inputs: ['rect:word', 'audio:word_time'],
  doc: 'A hand-drawn red marker ellipse circles a word on a captured page as the narrator says it (one stroke, ~1.1 turns, ink multiplied so the word stays readable).',
  params: { surface: 'A', page: 'demo', box: 'word', color: '#D0101E', px: null, pad_x: 0.12, pad_y: 0.35, turns: 1.12, start: -2.3, rough: 0.025, spiral: 0.06, sound: 'marker', db: -20 },
  example: { skill: 'marker_circle', t: 13.9, dur: 0.45, surface: 'A', page: 'draft', box: 'infamy' },
  expand(n, E) { const r = begin(n, E), sf = sfOf(r, n); if (!sf) return { layers: dynLayer(r, E) };
    const b = boxIn(sf, n.page, n.box); if (!b) { warnPG(`circle ${n.id}: no box ${n.box}`); return { layers: dynLayer(r, E) }; }
    addItem(r, sf, { kind: 'ring', box: b, tc: n.t, dur: n.dur, color: n.color, px: n.px == null ? undefined : n.px, pad_x: n.pad_x, pad_y: n.pad_y, turns: n.turns, start: n.start,
      rough: n.rough, spiral: n.spiral, z: 8, op: n.op || null });
    return { layers: dynLayer(r, E), sfx: n.sound ? [sfx(n.t, n.sound, fin(n.db, -20), { dur: n.dur })] : [] }; } };
SK.pg_ground = {
  family: 'grade', dur: 10, inputs: ['capture:backdrop?'],
  doc: 'The dark teal-black radial ground of the page beats (+ an optional real capture far out of focus under it, so text never sits on an empty ground).',
  params: { colors: ['#181C1B', '#0D1110', '#050908'], op: null, backdrop: null, backdrop_op: [[0, 0.35]], blur: 28, dx: -10, dy: -26, zoom: 0.02, fx: 0.5, fy: 0.5, scale: 1.15, sat: 1.1 },
  example: { skill: 'pg_ground', t: 0, dur: 6, backdrop: 'grid_capture', backdrop_op: [[0, 0.3], [3, 0.1]] },
  expand(n, E) { const r = begin(n, E); (r.grounds = r.grounds || []).push({ colors: n.colors, op: n.op || null, t0: n.t, t1: n.t + n.dur });
    if (n.backdrop) r.back.push({ kind: 'backdrop', img: n.backdrop, op: n.backdrop_op, blur: n.blur, dx: n.dx, dy: n.dy, zoom: n.zoom, fx: n.fx, fy: n.fy, scale: n.scale, sat: n.sat, t0: n.t, t1: n.t + n.dur });
    return { layers: dynLayer(r, E), sfx: [] }; } };
SK.pg_look = {
  family: 'grade', dur: 0.5, inputs: [],
  doc: 'The page look: grade preset crossfade (pg_teal on dark pages, pg_white on white pages), vignette amount, fine horizontal scanlines.',
  params: { preset: 'pg_teal', amt: 1, vignette: 0.6, scan: { period: 14, amp: 0.026 } },
  example: { skill: 'pg_look', t: 0, dur: 0.4, preset: 'pg_teal', vignette: 0.55 },
  expand(n, E) { const r = begin(n, E); if (n.scan && !r.scan) r.scan = Object.assign({ t0: 0, t1: 1e9 }, n.scan);
    const post = { grade: [{ t: n.t, preset: n.preset, amt: n.amt, dur: n.dur }] };
    if (n.vignette !== null && n.vignette !== undefined) post.vignette = [[n.t, null], [n.t + Math.max(0.01, n.dur), n.vignette, 'smooth']];
    return { layers: dynLayer(r, E), post, sfx: [] }; } };
SK.pg_dim_end = {
  family: 'transition', dur: 2.6, inputs: ['frame'],
  doc: 'Under the final quote the whole frame slowly dims (brightness 1 → 0.35) and the vignette closes in, then black.',
  params: { to: 0.35, vignette_to: 1.25, black_after: 0.04 },
  example: { skill: 'pg_dim_end', t: 26.9, dur: 2.6 },
  expand(n, E) { const r = begin(n, E), t1 = n.t + n.dur;
    return { layers: dynLayer(r, E), post: { black: [[n.t, 0], [t1, 1 - n.to, 'linear'], [t1 + n.black_after, 1, 'linear']],
      vignette: [[n.t, null], [t1, n.vignette_to, 'linear']] }, sfx: [] }; } };

// cards that rise from a page point: resolved once the surfaces' cameras exist (first frame)
const _pre = HOOK.pre[HOOK.pre.length - 1];
HOOK.pre[HOOK.pre.length - 1] = t => { if (PG.on && PG.post.length) { prepAll(); for (const f of PG.post.splice(0)) f(); } _pre(t); };

// ── fast-shutter motion report (core XC.MOTION; speed agent 2026-10-15, additive) ─────────────────────────────────
// What PAGES draws that really MOVES while kits' shutter is open: the page planes under their cameras (homography
// travel of the visible frame), a card's flight (and its follow of a page point), a backdrop's drift. What changes IN
// PLACE on a page — typing, counters / number races, highlighter / brush / selection swipes, colorize, red X and ring
// strokes, censor, dims, grades, focus pulls — is blur-free by declaration: averaging sub-frames would only cross-fade
// glyphs and stroke ends. A surface, ground, backdrop or card that comes or goes between two sub-frames is a cut (that
// side of the shutter is drawn, as before). xedit/fastshutter.py then draws a frame's sides only where seg ≥ 0.75 px.
const PG_PRE = HOOK.pre[HOOK.pre.length - 1], PG_POST = HOOK.post[HOOK.post.length - 1];
const _mq = {}, _mp = {};
function pgMotion(ts) {
  if (!PG.on) return null;
  prepAll(); if (PG.post.length) for (const f of PG.post.splice(0)) f();
  const n = ts.length, seg = new Array(Math.max(0, n - 1)).fill(0), cutseg = new Array(Math.max(0, n - 1)).fill(false);
  const flip = on => { for (let i = 0; i < n - 1; i++) if (on[i] !== on[i + 1]) cutseg[i] = true; };
  const put = (i, d) => { seg[i] = Math.max(seg[i], isFinite(d) ? d : 1e3); };
  for (const id of PG.order) {                                     // the page planes
    const sf = PG.surf[id], on = ts.map(t => t >= sf.t0 && t < sf.t1);
    if (!on.some(Boolean)) continue;
    const cams = ts.map(t => camOf(sf, t, {})), vis = on.map((v, i) => v && cams[i].op > 0.003); flip(vis);
    const Ps = cams.map(c => homog(c, sf.persp, {})), B = sf.bounds || [0, 0, W, H], M = sf.bg ? 1e9 : 2;
    for (let i = 0; i < n - 1; i++) {
      if (!vis[i] && !vis[i + 1]) continue;
      if (!on[i] || !on[i + 1]) continue;
      let d = 0;
      for (let gy = 0; gy <= 4; gy++) for (let gx = 0; gx <= 6; gx++) {
        const px = W * gx / 6, py = H * gy / 4, q = toPlane(Ps[i], px, py, _mq); if (!q.ok) continue;
        if (q.u < B[0] - M || q.v < B[1] - M || q.u > B[2] + M || q.v > B[3] + M) continue;
        const r = toScreen(Ps[i + 1], q.u, q.v, _mp); d = Math.max(d, r.z > 0 ? Math.hypot(r.x - px, r.y - py) : 1e3);
      }
      for (const c of [[B[0], B[1]], [B[2], B[1]], [B[0], B[3]], [B[2], B[3]]]) {   // the plane's own corners: a plane
        const a = toScreen(Ps[i], c[0], c[1], _mq), ax = a.x, ay = a.y, az = a.z;  // smaller than the grid's spacing
        if (!(az > 0) || ax < -2 || ay < -2 || ax > W + 2 || ay > H + 2) continue;
        const b = toScreen(Ps[i + 1], c[0], c[1], _mp); d = Math.max(d, b.z > 0 ? Math.hypot(b.x - ax, b.y - ay) : 1e3);
      }
      put(i, d);
    }
  }
  const gIdx = t => { const gs = PG.grounds || []; for (let j = 0; j < gs.length; j++) { const g = gs[j];
    if (t < fin(g.t0, 0) || t > fin(g.t1, 1e9)) continue; if (opAt(g.op, t) > 0.003 && g.cv) return j; } return -1; };
  flip(ts.map(gIdx));                                              // a ground that takes over between two sub-frames
  for (const it of PG.back) {                                      // backdrops drift (dx, dy px/s, zoom /s)
    if (it.dead || it.kind !== 'backdrop') continue;
    const vis = ts.map(t => t >= it.t0 && t <= it.t1); flip(vis);
    const v = Math.hypot(fin(it.dx, -12), fin(it.dy, -30)) + Math.abs(fin(it.zoom, 0.02)) * Math.hypot(W, H) / 2;
    for (let i = 0; i < n - 1; i++) if (vis[i] && vis[i + 1]) put(i, v * Math.abs(ts[i + 1] - ts[i]));
  }
  for (const it of PG.screen) {                                    // cards fly (and follow a page point)
    if (it.dead || it.kind !== 'card') continue;
    const vis = ts.map(t => t >= it.t0 && t <= it.t1); flip(vis);
    const half = it.spr ? Math.max(it.spr.width, it.spr.height) / 2 : W / 4;
    for (let i = 0; i < n - 1; i++) { if (!vis[i] || !vis[i + 1]) continue;
      const a = SITEM.card.pose(it, ts[i]), b = SITEM.card.pose(it, ts[i + 1]);
      put(i, Math.hypot(b[0] - a[0], b[1] - a[1]) + Math.abs(b[2] - a[2]) * half); }
  }
  return { seg, cutseg };
}
if (XC.MOTION && PG_PRE && PG_POST) XC.MOTION.push({ name: 'pages', covers: [PG_PRE, PG_POST], need: pgMotion });
XC.PG.motion = ts => pgMotion(ts);                                // inspection
})();
