// xedit/js/skills_sam.js — SAM pack (2026-10-15): the devices of s01, sam__vfx's "Documentary editing highlights" (a MrBeast
// business documentary, 39.8 s, 60 fps): a polaroid line on a red cord over a defocused wall, rising cut-outs with an LED-screen
// glitch look, defocus dips, a 3D phone that rises and spins to its screen, a glowing counter with per-digit motion blur, a green
// neon scramble-decode, a B&W money explosion, VHS tracking streaks, a slice/noise glitch cut, a cold "screen" portrait with
// blur-in Trajan words, and a neon icon-flow diagram the camera trucks along.
// Study: frontier_refs/xedit/sam15/study/s01/STUDY.md + skills.json. Specs select the pack with "packs": ["sam"].
//
// Without touching core.js the pack adds (all of it inert unless a spec uses a sm_ skill):
//  • decoded copies of S.images and the spec fonts (S.fonts {family: data-uri}) loaded before XC.build;
//  • dynamic canvases: gen 'sm_dyn' — a procedural layer whose canvas is redrawn in XC.HOOK.pre by its draw(t, x, pw, ph, d)
//    whenever its state key changes (phone, counter, neon text, money, words, face looks). Keep blur 0 / dof false on them;
//  • frame passes in XC.HOOK.post (defocus dips, VHS streaks, glitch cuts) that the skills register with time windows.
(function () {
'use strict';
if (typeof XC === 'undefined') return;
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, HOOK = XC.HOOK;
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr } = U;
const ease = U.ease, EASE = U.EASE;
const TAU = Math.PI * 2, DEG = Math.PI / 180, OFPS = 30;
const clone = o => JSON.parse(JSON.stringify(o == null ? {} : o));
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const cx2 = c => { const x = c.getContext('2d'); x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; return x; };
const rst = x => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none';
  x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; x.shadowOffsetX = 0; x.shadowOffsetY = 0; if (x.setLineDash) x.setLineDash([]); };
const Hs = (i, k, s = 0) => hash(i | 0, k | 0, 9311 + (s | 0));
const K = keys => U.normKeys(keys);                               // compile once, evaluate with U.kv(k, t, def)
const kv = (k, t, d) => k ? U.kv(k, t, d) : d;
const frameOf = t => Math.floor(t * OFPS + 1e-4);
const MINE = new Set();                                          // the pack's skill ids (filled at the bottom)
const FONT = { title: 'Cinzel', sans: 'Poppins', heavy: 'Montserrat', ui: 'Inter' };
const fontCss = (fam, wt, px, style) => `${style || 'normal'} ${wt || 700} ${px}px "${fam}", "Inter", "Helvetica Neue", Arial, sans-serif`;

// ── per-page registry (expand() fills it once per page build; selftest expands into a throw-away one) ─────────────────────
const newReg = () => ({ post: [], seq: 0 });
let REG = newReg(), SB = null;
const R = E => (E && E.sandbox) ? (SB || (SB = newReg())) : REG;

// ── images + fonts the pack draws itself (dynamic canvases, textures) ──────────────────────────────────────────────────────
const IMG = {};                                                   // id → {el, w, h}
const img = id => (id && IMG[id]) ? IMG[id] : null;
function loadAll() {
  const imgs = (typeof S !== 'undefined' && S && S.images) || {}, jobs = [];
  for (const id of Object.keys(imgs)) jobs.push(new Promise(res => {
    const im = new Image();
    im.onload = () => { const done = () => { IMG[id] = { el: im, w: im.naturalWidth, h: im.naturalHeight }; res(); };
      (im.decode ? im.decode() : Promise.resolve()).then(done, done); };
    im.onerror = () => res(); im.src = imgs[id]; }));
  for (const fam of Object.keys((S && S.fonts) || {})) {
    const f = S.fonts[fam], list = Array.isArray(f) ? f : [{ src: f }];
    for (const v of list) { try { const ff = new FontFace(fam, `url(${v.src})`, { weight: v.weight || 'normal', style: v.style || 'normal' });
      document.fonts.add(ff); jobs.push(ff.load().catch(() => null)); } catch (e) { /* the family falls back */ } }
  }
  return Promise.all(jobs);
}
const _build = XC.build;
XC.build = function () {
  let uses = false;
  try { uses = (S.timeline || []).some(n => MINE.has(n.skill)); } catch (e) { uses = false; }
  if (!uses) return _build();
  REG = newReg(); DYN.length = 0;
  window.__wait = loadAll().then(() => { _build(); return window.__wait; });
};

// ── dynamic canvases ───────────────────────────────────────────────────────────────────────────────────────────────────────
// {kind: 'procedural', gen: 'sm_dyn', w, h (world px box), draw(t, x, pw, ph, d), key(t) (optional: redraw only when it
// changes), dyn_t0, dyn_t1}. d = {L, c, x, pw, ph, k (canvas px per world px), cache {}}.
const DYN = [];
GEN.sm_dyn = (p, pw, ph) => {
  const c = canvas(pw, ph), x = cx2(c);
  const d = { L: p, c, x, pw, ph, k: pw / Math.max(1, fin(p.w, pw)), t0: fin(p.dyn_t0, p.in), t1: fin(p.dyn_t1, isFinite(p.out) ? p.out : 1e9),
    draw: p.draw, key: p.key, last: null, cache: {} };
  d.run = t => { const kk = d.key ? d.key(t, d) : t; if (kk === d.last) return; rst(x); x.clearRect(0, 0, pw, ph);
    try { if (d.draw) d.draw(t, x, pw, ph, d); } catch (e) { window.__err = window.__err || `sm_dyn ${p.id}: ${e && e.stack || e}`; }
    rst(x); d.last = kk; };
  DYN.push(d); d.run(Math.max(d.t0, 0));
  return c;
};
function dynPre(t) { for (const d of DYN) if (t >= d.t0 - 0.05 && t <= d.t1 + 0.05) d.run(t); }
const dynLayer = o => Object.assign({ kind: 'procedural', gen: 'sm_dyn', dof: false, blur: 0, tags: ['fx'] }, o);

// ── frame passes (XC.HOOK.post): {t0, t1, order, run(t, X)} ──────────────────────────────────────────────────────────────
let SCR = null, SCX = null, QC = null, QX = null;
function scratch() { if (!SCR) { SCR = canvas(W, H); SCX = cx2(SCR); } rst(SCX); return [SCR, SCX]; }
function quarter() { if (!QC) { QC = canvas(W / 4, H / 4); QX = cx2(QC); } rst(QX); return [QC, QX]; }
function postAll(t, X) {
  const list = REG.post; if (!list.length) return;
  for (const p of list) if (t >= p.t0 - 1e-6 && t <= p.t1 + 1e-6) { rst(X); try { p.run(t, X); } catch (e) { window.__err = window.__err || `sm post: ${e && e.stack || e}`; } }
  rst(X);
}
HOOK.pre.push(dynPre);
HOOK.post.push(postAll);
function addPost(E, p) { const r = R(E); p.order = fin(p.order, 0); p.i = r.post.length; r.post.push(p); r.post.sort((a, b) => a.order - b.order || a.i - b.i); }

// ── small drawing helpers ────────────────────────────────────────────────────────────────────────────────────────────────
function rrect(x, X, Y, w, h, r) { r = Math.max(0, Math.min(r, w / 2, h / 2)); x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r);
  x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); }
function speck(x, w, h, n, col, a0, a1, seed, sz = 1.6) { const r = U.rng(seed); for (let i = 0; i < n; i++) { x.fillStyle = rgba(col, mix(a0, a1, r()));
  const s = sz * (0.5 + r()); x.fillRect(r() * w, r() * h, s, s); } }
function contain(sw, sh, bw, bh, k = 1) { const s = Math.min(bw / sw, bh / sh) * k; return [(bw - sw * s) / 2, (bh - sh * s) / 2, sw * s, sh * s]; }
function cover(sw, sh, bw, bh, fx = 0.5, fy = 0.5) { const s = Math.max(bw / sw, bh / sh), w = bw / s, h = bh / s; return [(sw - w) * fx, (sh - h) * fy, w, h]; }
// an SVG icon {d | ds[], vb: [x0, y0, w, h]} → Path2D list
const PATHS = {};
function iconDef(id) { return ((typeof S !== 'undefined' && S && S.sam_icons) || {})[id] || BUILTIN_ICONS[id] || null; }
function icon(id) {                                               // Path2D only exists in the page (not in node tests)
  if (PATHS[id]) return PATHS[id];
  const def = iconDef(id); if (!def) return null;
  const vb = def.vb || [0, 0, 24, 24], ds = def.ds || [def.d];
  return (PATHS[id] = { vb, paths: ds.map(d => new Path2D(d)), fills: def.fills || null });
}
// a few icons the pack draws without the spec (Simple Icons CC0 / simple shapes)
const BUILTIN_ICONS = {
  circle: { d: 'M12 0a12 12 0 1 0 0 24a12 12 0 1 0 0-24z', vb: [0, 0, 24, 24] },
  users: { d: 'M144 0a80 80 0 1 1 0 160A80 80 0 1 1 144 0zM512 0a80 80 0 1 1 0 160A80 80 0 1 1 512 0zM0 298.7C0 239.8 47.8 192 106.7 192l42.7 0c15.9 0 31 3.5 44.6 9.7c-1.3 7.2-1.9 14.7-1.9 22.3c0 38.2 16.8 72.5 43.3 96c-.2 0-.4 0-.7 0L21.3 320C9.6 320 0 310.4 0 298.7zM405.3 320c-.2 0-.4 0-.7 0c26.6-23.5 43.3-57.8 43.3-96c0-7.6-.7-15-1.9-22.3c13.6-6.3 28.7-9.7 44.6-9.7l42.7 0C592.2 192 640 239.8 640 298.7c0 11.8-9.6 21.3-21.3 21.3l-213.3 0zM224 224a96 96 0 1 1 192 0 96 96 0 1 1 -192 0zM128 485.3C128 411.7 187.7 352 261.3 352l117.3 0C452.3 352 512 411.7 512 485.3c0 14.7-11.9 26.7-26.7 26.7l-330.7 0c-14.7 0-26.7-11.9-26.7-26.7z', vb: [0, 0, 640, 512] },
};
// draw an icon centred in a box with a fill (colour or vertical gradient [top, bottom]) — returns nothing
function drawIcon(x, id, X, Y, w, h, fill, opts = {}) {
  const ic = icon(id); if (!ic) return;
  const [vx, vy, vw, vh] = ic.vb, s = Math.min(w / vw, h / vh), ox = X + (w - vw * s) / 2 - vx * s, oy = Y + (h - vh * s) / 2 - vy * s;
  x.save(); x.translate(ox, oy); x.scale(s, s);
  ic.paths.forEach((P, i) => {
    let f = (ic.fills && ic.fills[i]) || fill;
    if (Array.isArray(f)) { const g = x.createLinearGradient(0, vy, 0, vy + vh); f.forEach((c, j) => g.addColorStop(j / Math.max(1, f.length - 1), c)); f = g; }
    x.fillStyle = f; x.fill(P, opts.rule || 'nonzero');
  });
  x.restore();
}

// ── textures (procedural, drawn once) ──────────────────────────────────────────────────────────────────────────────────────
// the defocused "previous scene" wall behind the polaroid line: cork + a huge portrait + paper notes + a red banner word,
// blurred and darkened once (the layer itself needs no blur)
GEN.sm_wallbg = (p, pw, ph) => {
  const c = canvas(pw, ph), x = cx2(c), k = pw / 1920, r = U.rng('wall' + fin(p.seed, 3));
  const raw = canvas(pw, ph), y = cx2(raw);
  const cork = img(p.cork);
  if (cork) { const [sx, sy, sw, sh] = cover(cork.w, cork.h, pw, ph); y.drawImage(cork.el, sx, sy, sw, sh, 0, 0, pw, ph); }
  else { y.fillStyle = '#6b4a30'; y.fillRect(0, 0, pw, ph); speck(y, pw, ph, pw * ph / 90, '#2a170c', 0.15, 0.5, 5, 3 * k); speck(y, pw, ph, pw * ph / 160, '#c89a6a', 0.1, 0.35, 6, 2.5 * k); }
  y.fillStyle = 'rgba(20,10,4,0.35)'; y.fillRect(0, 0, pw, ph);
  // two pale notes (illegible scribble lines)
  for (const [nx, ny, nw, nh, rot] of [[0.02, 0.06, 0.2, 0.26, -4], [0.8, 0.1, 0.18, 0.22, 5]]) {
    y.save(); y.translate((nx + nw / 2) * pw, (ny + nh / 2) * ph); y.rotate(rot * DEG);
    y.fillStyle = '#D9D2B8'; y.fillRect(-nw * pw / 2, -nh * ph / 2, nw * pw, nh * ph);
    y.fillStyle = 'rgba(30,30,40,0.7)'; for (let i = 0; i < 4; i++) y.fillRect(-nw * pw * 0.38, -nh * ph * 0.3 + i * nh * ph * 0.17, nw * pw * (0.4 + r() * 0.35), 7 * k);
    y.restore();
  }
  const face = img(p.face);
  if (face) { const fw = pw * fin(p.face_w, 0.62), fh = fw * face.h / face.w, fx = pw * fin(p.face_x, 0.5) - fw / 2, fy = ph * fin(p.face_y, -0.12);
    y.filter = 'saturate(0.7) contrast(1.05)'; y.drawImage(face.el, fx, fy, fw, fh); y.filter = 'none'; }
  if (p.banner) {                                                // the red banner word (bottom centre)
    const bw = pw * fin(p.banner_w, 0.32), bh = ph * fin(p.banner_h, 0.18), bx = pw * fin(p.banner_x, 0.5) - bw / 2, by = ph * fin(p.banner_y, 0.8);
    y.fillStyle = p.banner_color || '#D21A1A'; y.fillRect(bx, by, bw, bh);
    y.fillStyle = '#F4F1EC'; y.font = fontCss(FONT.heavy, 900, bh * 0.62); y.textAlign = 'center'; y.textBaseline = 'middle';
    y.fillText(String(p.banner).toUpperCase(), pw * 0.5, by + bh * 0.53, bw * 0.9);
  }
  // blur + darken + vignette, once
  x.filter = `blur(${(fin(p.bake_blur, 22) * k).toFixed(1)}px)`; x.drawImage(raw, -40 * k, -40 * k, pw + 80 * k, ph + 80 * k); x.filter = 'none';
  x.fillStyle = `rgba(0,0,0,${fin(p.dark, 0.38)})`; x.fillRect(0, 0, pw, ph);
  const v = x.createRadialGradient(pw / 2, ph * 0.45, Math.min(pw, ph) * 0.25, pw / 2, ph * 0.45, Math.max(pw, ph) * 0.7);
  v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.6)'); x.fillStyle = v; x.fillRect(0, 0, pw, ph);
  return c;
};
// an app icon tile (iOS-like squircle, brand gradient, white glyph, gloss) drawn into a box
const TILES = {
  instagram: { bg: { radial: ['#FFDC80', '#FCAF45', '#F77737', '#F56040', '#FD1D1D', '#E1306C', '#C13584', '#833AB4', '#5851DB', '#405DE6'] }, glyph: 'instagram', fg: '#FFFFFF', k: 0.62 },
  whatsapp: { bg: ['#5CF77A', '#25D366', '#1DAA52'], glyph: 'whatsapp', fg: '#FFFFFF', k: 0.64 },
  messenger: { bg: { diag: ['#00B2FF', '#5C5CFF', '#A033FF', '#FF5280', '#FF7061'] }, glyph: 'messenger', fg: '#FFFFFF', k: 0.62 },
  threads: { bg: ['#262626', '#0E0E0E'], glyph: 'threads', fg: '#FFFFFF', k: 0.6, rim: 'rgba(255,255,255,0.22)' },
  facebook: { bg: ['#2D88FF', '#1877F2', '#0A5FD4'], glyph: 'facebook', fg: '#FFFFFF', k: 0.66 },
};
function drawTile(x, id, X, Y, s, opts = {}) {
  const T = TILES[id] || TILES.facebook, r = s * 0.225;
  x.save();
  if (opts.glow !== false) {                                     // the product glow behind it (a soft brand-coloured halo)
    const gc = Array.isArray(T.bg) ? T.bg[1] : (T.bg.radial || T.bg.diag)[4];
    x.shadowColor = rgba(gc, 0.55); x.shadowBlur = s * 0.35; rrect(x, X, Y, s, s, r); x.fillStyle = '#000'; x.fill(); x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)';
  }
  rrect(x, X, Y, s, s, r); x.save(); x.clip();
  let g;
  if (Array.isArray(T.bg)) { g = x.createLinearGradient(X, Y, X, Y + s); T.bg.forEach((c, i) => g.addColorStop(i / (T.bg.length - 1), c)); }
  else if (T.bg.radial) { g = x.createRadialGradient(X + s * 0.3, Y + s * 1.07, 0, X + s * 0.3, Y + s * 1.07, s * 1.5); T.bg.radial.forEach((c, i, a) => g.addColorStop(i / (a.length - 1), c)); }
  else { g = x.createLinearGradient(X, Y + s, X + s, Y); T.bg.diag.forEach((c, i, a) => g.addColorStop(i / (a.length - 1), c)); }
  x.fillStyle = g; x.fillRect(X, Y, s, s);
  const gs = s * T.k; drawIcon(x, T.glyph, X + (s - gs) / 2, Y + (s - gs) / 2, gs, gs, T.fg);
  const gl = x.createLinearGradient(X, Y, X, Y + s * 0.55); gl.addColorStop(0, 'rgba(255,255,255,0.28)'); gl.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = gl; x.fillRect(X, Y, s, s * 0.55);
  x.restore();
  if (T.rim) { rrect(x, X, Y, s, s, r); x.strokeStyle = T.rim; x.lineWidth = Math.max(1, s * 0.012); x.stroke(); }
  x.restore();
}
// a polaroid on a binder clip (study: outer 0.82 aspect, window ≈ square; borders side 6.8 % of w, top 5.9 % / bottom 20.7 %
// of h; paper #DCDCDC → #CDCDCD; black jaw 0.25 w × 0.12 h centred 0.03 h above the top edge, silver handles 0.17 h above it).
// texture = card + the clip above it: p.w = card width (world px), p.h = card height × (1 + clip_top)
GEN.sm_polaroid = (p, pw, ph) => {
  const c = canvas(pw, ph), x = cx2(c), top = fin(p.clip_top, 0.24), ch = ph / (1 + top), cy = ph - ch, cw = pw, k = cw / 333;
  const g = x.createLinearGradient(0, cy, 0, cy + ch); g.addColorStop(0, p.paper0 || '#E2E2E0'); g.addColorStop(1, p.paper1 || '#C9C9C7');
  x.fillStyle = g; x.fillRect(0, cy, cw, ch);
  const g2 = x.createLinearGradient(0, 0, cw, 0); g2.addColorStop(0, 'rgba(255,255,255,0.06)'); g2.addColorStop(1, 'rgba(0,0,0,0.07)'); x.fillStyle = g2; x.fillRect(0, cy, cw, ch);
  x.save(); x.translate(0, cy); speck(x, cw, ch, cw * ch / 40, '#5d5d58', 0.02, 0.06, 'pg' + p.id, 1.3 * k); speck(x, cw, ch, cw * ch / 60, '#ffffff', 0.03, 0.1, 'pw' + p.id, 1.1 * k); x.restore();
  x.strokeStyle = 'rgba(0,0,0,0.22)'; x.lineWidth = 1.6 * k; x.strokeRect(0.8 * k, cy + 0.8 * k, cw - 1.6 * k, ch - 1.6 * k);
  const bx = cw * fin(p.side, 0.068), by = cy + ch * fin(p.top_b, 0.059), bw = cw - 2 * bx, bh = ch * (1 - fin(p.top_b, 0.059) - fin(p.bot_b, 0.207));
  x.fillStyle = p.photo_bg || '#000000'; x.fillRect(bx, by, bw, bh);
  x.save(); x.beginPath(); x.rect(bx, by, bw, bh); x.clip();
  const im = img(p.photo);
  if (im) {
    if (p.photo_fit === 'contain') { const [dx, dy, dw, dh] = contain(im.w, im.h, bw, bh, fin(p.photo_k, 0.9)); x.drawImage(im.el, bx + dx, by + dy, dw, dh); }
    else { const f = p.focus || [0.5, 0.5], [sx, sy, sw, sh] = cover(im.w, im.h, bw, bh, f[0], f[1]); x.filter = p.photo_filter || 'none'; x.drawImage(im.el, sx, sy, sw, sh, bx, by, bw, bh); x.filter = 'none'; }
  } else if (p.tile) { const s = Math.min(bw, bh) * fin(p.tile_k, 0.62); drawTile(x, p.tile, bx + (bw - s) / 2, by + (bh - s) / 2, s); }
  const ish = x.createLinearGradient(0, by, 0, by + bh * 0.06); ish.addColorStop(0, 'rgba(0,0,0,0.5)'); ish.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = ish; x.fillRect(bx, by, bw, bh * 0.06);
  x.restore();
  x.strokeStyle = 'rgba(0,0,0,0.55)'; x.lineWidth = 1.2 * k; x.strokeRect(bx, by, bw, bh);
  const ci = img(p.clip_img);
  if (p.clip !== false && ci) {                                   // a real binder-clip photo: jaw (lower 40 % of the cut-out) on the top edge
    const iw = cw * fin(p.clip_w, 0.35), ih = iw * ci.h / ci.w, iy = cy + ch * 0.06 - ih;
    x.save(); x.shadowColor = 'rgba(0,0,0,0.55)'; x.shadowBlur = 6 * k; x.shadowOffsetY = 3 * k; x.drawImage(ci.el, cw / 2 - iw / 2 + cw * fin(p.clip_dx, 0.02), iy, iw, ih); x.restore();
  } else if (p.clip !== false) {                                  // the binder clip (procedural)
    const kw = cw * 0.25, kh = ch * 0.12, kx = cw / 2 - kw / 2, ky = cy - ch * 0.03 - kh / 2, hh = ch * 0.17;
    x.lineCap = 'round'; x.lineJoin = 'round';
    for (const [col, lw] of [['rgba(10,10,10,0.95)', 6.4 * k], ['#AEB2B7', 4.0 * k], ['rgba(255,255,255,0.8)', 1.3 * k]]) {
      x.strokeStyle = col; x.lineWidth = lw;
      for (const sd of [-1, 1]) { x.beginPath(); x.moveTo(cw / 2 + sd * kw * 0.36, ky + kh * 0.25); x.lineTo(cw / 2 + sd * kw * 0.2, ky - hh * 0.92);
        x.quadraticCurveTo(cw / 2 + sd * kw * 0.17, ky - hh, cw / 2 + sd * kw * 0.08, ky - hh); x.stroke(); }
    }
    x.save(); x.shadowColor = 'rgba(0,0,0,0.55)'; x.shadowBlur = 5 * k; x.shadowOffsetY = 2 * k;
    const jg = x.createLinearGradient(0, ky, 0, ky + kh); jg.addColorStop(0, '#2E2B2F'); jg.addColorStop(0.3, '#141214'); jg.addColorStop(1, '#030303');
    x.fillStyle = jg; x.beginPath(); x.moveTo(kx + kw * 0.07, ky); x.lineTo(kx + kw * 0.93, ky); x.lineTo(kx + kw, ky + kh); x.lineTo(kx, ky + kh); x.closePath(); x.fill(); x.restore();
    x.fillStyle = 'rgba(255,255,255,0.2)'; x.fillRect(kx + kw * 0.1, ky + kh * 0.1, kw * 0.8, Math.max(1, kh * 0.07));
  }
  return c;
};
// the phone's two faces (front: titanium rim + bezel + screen content + island; back: frosted glass + camera plateau)
const PHONE = { w: 70.6, h: 146.6, d: 8.25, r: 11.6 };            // mm (a 6.1" flagship); r = corner radius
function phoneFront(pw, ph, screen, rimc) {
  const c = canvas(pw, ph), x = cx2(c), s = pw / PHONE.w, r = PHONE.r * s, rc = rimc || ['#DCE2E8', '#8D959E', '#CCD3DA'];
  rrect(x, 0, 0, pw, ph, r); const rim = x.createLinearGradient(0, 0, pw, ph); rim.addColorStop(0, rc[0]); rim.addColorStop(0.5, rc[1]); rim.addColorStop(1, rc[2]);
  x.fillStyle = rim; x.fill();
  const b = 1.05 * s; rrect(x, b, b, pw - 2 * b, ph - 2 * b, r - b); x.fillStyle = '#030303'; x.fill();
  const m = 3.0 * s, sx = m, sy = m, sw = pw - 2 * m, sh = ph - 2 * m, sr = r - m * 0.8;
  x.save(); rrect(x, sx, sy, sw, sh, sr); x.clip();
  drawScreen(x, screen, sx, sy, sw, sh);
  x.restore();
  x.fillStyle = '#000'; rrect(x, pw / 2 - 12.6 * s, sy + 1.6 * s, 25.2 * s, 7.4 * s, 3.7 * s); x.fill();            // the island
  const gl = x.createLinearGradient(0, 0, pw, ph * 0.7); gl.addColorStop(0, 'rgba(255,255,255,0.10)'); gl.addColorStop(0.45, 'rgba(255,255,255,0.0)');
  gl.addColorStop(0.62, 'rgba(255,255,255,0.05)'); gl.addColorStop(1, 'rgba(255,255,255,0)');
  x.save(); rrect(x, sx, sy, sw, sh, sr); x.clip(); x.fillStyle = gl; x.fillRect(0, 0, pw, ph); x.restore();
  return c;
}
function drawScreen(x, screen, X, Y, w, h) {
  const sc = typeof screen === 'string' ? { style: screen } : (screen || {}), im = img(sc.src);
  if (im) { const [a, b, cw, ch] = cover(im.w, im.h, w, h); x.drawImage(im.el, a, b, cw, ch, X, Y, w, h); return; }
  if (sc.style === 'facebook') {
    x.fillStyle = '#1877F2'; x.fillRect(X, Y, w, h);
    const s = w * 0.42; drawIcon(x, 'facebook', X + (w - s) / 2, Y + h * 0.36 - s / 2, s, s, '#FFFFFF');
    x.fillStyle = 'rgba(255,255,255,0.92)'; x.font = fontCss(FONT.ui, 800, w * 0.09); x.textAlign = 'center'; x.textBaseline = 'middle';
    x.fillText(sc.label || 'facebook', X + w / 2, Y + h * 0.62); return;
  }
  // instagram-like: the brand gradient, a white glyph, a fine grid like the reference's app screen
  const g = x.createLinearGradient(X + w, Y, X, Y + h);
  (sc.colors || ['#5851DB', '#833AB4', '#C13584', '#E1306C', '#FD1D1D', '#F77737', '#FCAF45', '#FFDC80']).forEach((c, i, a) => g.addColorStop(i / (a.length - 1), c));
  x.fillStyle = g; x.fillRect(X, Y, w, h);
  if (sc.grid !== false) { x.strokeStyle = 'rgba(255,255,255,0.10)'; x.lineWidth = Math.max(1, w * 0.004); const step = w / 9;
    x.beginPath(); for (let gx = X + step; gx < X + w; gx += step) { x.moveTo(gx, Y); x.lineTo(gx, Y + h); } for (let gy = Y + step; gy < Y + h; gy += step) { x.moveTo(X, gy); x.lineTo(X + w, gy); } x.stroke(); }
  const s = w * 0.46; drawIcon(x, sc.glyph || 'instagram', X + (w - s) / 2, Y + h * fin(sc.glyph_y, 0.3) - s / 2, s, s, '#FFFFFF');
  if (sc.label) { x.fillStyle = '#FFFFFF'; x.font = fontCss(sc.font || FONT.heavy, 800, w * 0.12); x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(sc.label, X + w / 2, Y + h * 0.52); }
}
function phoneBack(pw, ph, backId) {
  const bi = img(backId);
  if (bi) {                                                        // a real photo of a phone's back (cut-out), fitted to the body
    const c = canvas(pw, ph), x = cx2(c), s = pw / PHONE.w, r = PHONE.r * s;
    rrect(x, 0, 0, pw, ph, r); x.save(); x.clip(); x.drawImage(bi.el, 0, 0, pw, ph); x.restore(); return c; }
  const c = canvas(pw, ph), x = cx2(c), s = pw / PHONE.w, r = PHONE.r * s;
  rrect(x, 0, 0, pw, ph, r); const rim = x.createLinearGradient(0, 0, pw, 0); rim.addColorStop(0, '#CFCBC3'); rim.addColorStop(0.5, '#8F8A82'); rim.addColorStop(1, '#C6C1B8');
  x.fillStyle = rim; x.fill();
  const b = 1.1 * s; rrect(x, b, b, pw - 2 * b, ph - 2 * b, r - b);
  const gg = x.createLinearGradient(0, 0, pw, ph); gg.addColorStop(0, '#4A4C50'); gg.addColorStop(0.5, '#3A3C40'); gg.addColorStop(1, '#2C2E31'); x.fillStyle = gg; x.fill();
  x.save(); rrect(x, b, b, pw - 2 * b, ph - 2 * b, r - b); x.clip(); speck(x, pw, ph, pw * ph / 30, '#ffffff', 0.0, 0.035, 'back', 1.2); x.restore();
  // camera plateau (top left as seen from the back) + three lenses + flash
  const px = 4.2 * s, py = 4.2 * s, pz = 33 * s, pr = 9 * s;
  x.save(); x.shadowColor = 'rgba(0,0,0,0.6)'; x.shadowBlur = 3 * s; x.shadowOffsetY = 1 * s;
  rrect(x, px, py, pz, pz, pr); const pg = x.createLinearGradient(px, py, px + pz, py + pz); pg.addColorStop(0, '#5A5C60'); pg.addColorStop(1, '#2F3134'); x.fillStyle = pg; x.fill(); x.restore();
  const lens = (cx, cy, rr) => { x.fillStyle = '#9A968F'; x.beginPath(); x.arc(cx, cy, rr, 0, TAU); x.fill();
    x.fillStyle = '#0A0B0D'; x.beginPath(); x.arc(cx, cy, rr * 0.84, 0, TAU); x.fill();
    const lg = x.createRadialGradient(cx - rr * 0.25, cy - rr * 0.3, rr * 0.05, cx, cy, rr * 0.8); lg.addColorStop(0, 'rgba(120,140,190,0.9)'); lg.addColorStop(0.35, 'rgba(30,40,70,0.9)'); lg.addColorStop(1, 'rgba(0,0,0,1)');
    x.fillStyle = lg; x.beginPath(); x.arc(cx, cy, rr * 0.62, 0, TAU); x.fill();
    x.fillStyle = 'rgba(255,255,255,0.7)'; x.beginPath(); x.arc(cx - rr * 0.22, cy - rr * 0.25, rr * 0.1, 0, TAU); x.fill(); };
  lens(px + 9.3 * s, py + 9.3 * s, 7.3 * s); lens(px + 9.3 * s, py + 23.7 * s, 7.3 * s); lens(px + 23.7 * s, py + 16.5 * s, 7.3 * s);
  x.fillStyle = '#E8E2C8'; x.beginPath(); x.arc(px + 24.5 * s, py + 5.6 * s, 2.3 * s, 0, TAU); x.fill();
  x.fillStyle = '#111'; x.beginPath(); x.arc(px + 24.5 * s, py + 27.6 * s, 2.3 * s, 0, TAU); x.fill();
  return c;
}


// ── eases measured on the reference ──────────────────────────────────────────────────────────────────────────────────────────
// sm_exp: exponential approach y = 1 − e^(−t/τ) normalised over the move (dur = 4.4 τ: polaroid rise τ 0.27 s over 1.2 s)
EASE.sm_exp = x => (1 - Math.exp(-4.4 * x)) / (1 - Math.exp(-4.4));
// sm_flip: the phone's measured spin, angle/180 vs time/0.65 s (fast start ≈ 900°/s, long settle)
const FLIP = [[0, 0], [0.05, 46], [0.10, 72], [0.167, 90], [0.20, 105], [0.267, 117], [0.30, 124], [0.40, 134], [0.467, 143], [0.533, 155], [0.60, 170], [0.65, 180]];
EASE.sm_flip = x => { const t = x * 0.65; let i = 1; while (i < FLIP.length - 1 && FLIP[i][0] < t) i++;
  const a = FLIP[i - 1], b = FLIP[i], f = cl((t - a[0]) / (b[0] - a[0])); return (a[1] + (b[1] - a[1]) * EASE.inOutSine(f)) / 180; };
// pop: 0 → 125 % in 0.45 s (nearly linear, eased at the top), settle to 100 % by 0.95 s
const popKeys = (t, over = 1.25, up = 0.45, settle = 0.5) => [[t, 0.0], [t + up, over, 'outQuad'], [t + up + settle, 1, 'inOutSine']];

// ── the 3D phone (Canvas2D): yaw about the vertical axis, perspective strips, a titanium side band, moving specular ──────────
// d.cache keeps the two faces at the canvas resolution. theta in degrees: 0 = screen to camera, 180 = back to camera.
function drawPhone(x, pw, ph, d, theta, o) {
  const fill = fin(o.fill, 0.9), hP = ph * fill, wP = hP * PHONE.w / PHONE.h, dP = hP * PHONE.d / PHONE.h, rP = hP * PHONE.r / PHONE.h;
  const C = d.cache;
  if (!C.front) { C.front = phoneFront(Math.round(wP), Math.round(hP), o.screen, o.rim); C.back = phoneBack(Math.round(wP), Math.round(hP), o.back_img); }
  const th = theta * DEG, ct = Math.cos(th), st = Math.sin(th), Dc = hP * fin(o.persp, 3.4), cx = pw / 2, cy = ph / 2;
  const P = (u, v, z) => { const xr = u * ct + z * st, zr = -u * st + z * ct, s = Dc / Math.max(1, Dc + zr); return [cx + xr * s, cy + v * s, s]; };
  const front = ct >= 0, zf = front ? -dP / 2 : dP / 2, tex = front ? C.front : C.back, tw = tex.width, thh = tex.height;
  if (Math.abs(st) > 0.02) {                                       // the metal edge: the hidden face's rounded outline + the side band
    const zh = front ? dP / 2 : -dP / 2, H0 = P(-wP / 2, 0, zh), H1 = P(wP / 2, 0, zh), hs = (H0[2] + H1[2]) / 2, hx0 = Math.min(H0[0], H1[0]), hx1 = Math.max(H0[0], H1[0]);
    const us = st > 0 ? wP / 2 : -wP / 2;
    const a = P(us, 0, -dP / 2), b = P(us, 0, dP / 2), x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]), sAvg = (a[2] + b[2]) / 2;
    const bw = Math.max(1, x1 - x0), bh = hP * sAvg - 2 * rP * sAvg * 0.75, rr = Math.min(bw / 2, rP * sAvg), lit = 0.6 + 0.4 * Math.abs(st);
    const g = x.createLinearGradient(Math.min(x0, hx0), 0, Math.max(x1, hx1), 0);
    g.addColorStop(0, colStr(mixCol('#5E656D', '#000000', 1 - lit))); g.addColorStop(0.35, colStr(mixCol('#D5DCE3', '#000000', 1 - lit)));
    g.addColorStop(0.55, colStr(mixCol('#EEF2F6', '#000000', 1 - lit))); g.addColorStop(1, colStr(mixCol('#6C737B', '#000000', 1 - lit)));
    x.fillStyle = g; rrect(x, hx0, cy - hP * hs / 2, hx1 - hx0, hP * hs, rP * hs); x.fill();
    rrect(x, x0 - 0.5, cy - bh / 2, bw + 1, bh, rr); x.fill();
    x.fillStyle = 'rgba(0,0,0,0.3)'; if (st > 0 && bw > 4) for (const f of [-0.31, -0.2, 0.06]) x.fillRect(x0 + bw * 0.42, cy + f * hP * sAvg, bw * 0.16, hP * sAvg * 0.045);
  }
  if (Math.abs(ct) > 0.012) {                                      // the visible face as vertical perspective strips
    const N = Math.max(24, Math.min(110, Math.round(wP * Math.abs(ct) / 5)));
    x.save();
    for (let i = 0; i < N; i++) {
      const u0 = -wP / 2 + wP * i / N, u1 = u0 + wP / N, A = P(u0, 0, zf), B = P(u1, 0, zf), sm = (A[2] + B[2]) / 2;
      const s0 = front ? i / N : 1 - (i + 1) / N, dx0 = Math.min(A[0], B[0]), dw = Math.abs(B[0] - A[0]) + 0.6, hh = hP * sm;
      x.drawImage(tex, s0 * tw, 0, tw / N, thh, dx0, cy - hh / 2, dw, hh);
    }
    x.globalCompositeOperation = 'source-atop';                    // shading + a specular sweep travelling with the angle
    const L0 = P(-wP / 2, 0, zf), L1 = P(wP / 2, 0, zf), fx0 = Math.min(L0[0], L1[0]), fx1 = Math.max(L0[0], L1[0]);
    const shade = 1 - (0.3 + 0.7 * Math.abs(ct));
    if (shade > 0.01) { x.fillStyle = `rgba(0,0,0,${(shade * 0.8).toFixed(3)})`; x.fillRect(fx0 - 2, 0, fx1 - fx0 + 4, ph); }
    const sp = cl(0.5 + st * 0.9 * (front ? 1 : -1)), sxp = mix(fx0, fx1, sp), sg_ = x.createLinearGradient(sxp - wP * 0.5, 0, sxp + wP * 0.5, ph * 0.4);
    const spa = fin(o.spec, 0.2) * (0.35 + 0.65 * Math.abs(st));
    sg_.addColorStop(0, 'rgba(255,255,255,0)'); sg_.addColorStop(0.5, `rgba(255,255,255,${spa.toFixed(3)})`); sg_.addColorStop(1, 'rgba(255,255,255,0)');
    x.fillStyle = sg_; x.fillRect(fx0 - 2, 0, fx1 - fx0 + 4, ph);
    x.restore();
  }
}

// ── the "screen" texture: vertical RGB sub-pixel stripes + scanlines (every second one darker) ─────────────────────────────
const TILES_ = {};
function stripeTile(px, scan) {                                  // px = stripe period, scan = scanline period (canvas px)
  const key = `${px.toFixed(1)}|${scan.toFixed(1)}`; if (TILES_[key]) return TILES_[key];
  const p = Math.max(3, Math.round(px)), s = Math.max(3, Math.round(scan)), w = p, h = s * 2, c = canvas(w, h), x = cx2(c);
  const cols = ['#FF4FD8', '#4DFF7A', '#5A7BFF'];
  for (let i = 0; i < 3; i++) { x.fillStyle = cols[i]; x.fillRect(Math.round(i * p / 3), 0, Math.ceil(p / 3), h); }
  x.fillStyle = 'rgba(0,0,0,0.45)'; x.fillRect(0, s - Math.max(1, s * 0.28), w, Math.max(1, s * 0.28));
  x.fillStyle = 'rgba(0,0,0,0.75)'; x.fillRect(0, 2 * s - Math.max(1, s * 0.32), w, Math.max(1, s * 0.32));
  return (TILES_[key] = c);
}

// ── the person drawer: a cut-out + the cold "screen" look (stripes + scanlines, grade, chroma fringe, 30 Hz flicker, tearing) ─
// look {t0, t1, ramp, stripe, scan (px at 1080p), strength, filter, tint, tint_a, chroma, flicker, tears: [[t, dur, amp, y0, y1, n]],
// jitter, jitter_p}. Redrawn only when the look's state changes (a still face costs nothing).
function lookAmt(lk, t) { if (!lk) return 0; const r = fin(lk.ramp, 0.12); return Math.min(sg(t, lk.t0 - 1e-6, lk.t0 + r), 1 - sg(t, fin(lk.t1, 1e9) - r, fin(lk.t1, 1e9))); }
function tearsAt(lk, t) { return (lk && lk.tears || []).filter(q => t >= q[0] && t < q[0] + q[1]); }
function slip(x, C, pw, y0, bh, dx) {                              // move a horizontal band sideways (no double image)
  if (bh < 1 || Math.abs(dx) < 0.3) return;
  const T = C.tmp || (C.tmp = canvas(pw, 8)); if (T.height < bh + 2) T.height = Math.ceil(bh + 2);
  const tx = T.getContext('2d'); tx.clearRect(0, 0, T.width, T.height); tx.drawImage(x.canvas, 0, y0, pw, bh, 0, 0, pw, bh);
  x.clearRect(0, y0, pw, bh); x.drawImage(T, 0, 0, pw, bh, dx, y0, pw, bh);
}
function personDraw(n) {
  const lkOf = d => (d && d.L.look) || n.look || null;
  return {
    key: (t, d) => { const lk = lkOf(d), a = lookAmt(lk, t); if (a <= 0.001) return 'plain';
      return `${a.toFixed(3)}|${(lk.flicker || tearsAt(lk, t).length || lk.jitter) ? frameOf(t) : 0}`; },
    draw: (t, x, pw, ph, d) => {
      const lk = lkOf(d), im = img(n.subject); if (!im) return;
      const C = d.cache, a = lookAmt(lk, t), kpx = ph / (H * (n._screen_h_frac || 1));
      if (!C.base) { C.base = canvas(pw, ph); const bx = cx2(C.base); bx.drawImage(im.el, 0, 0, pw, ph);
        const bb = n._bbox || [0, 0, 1, 1]; bx.globalCompositeOperation = 'destination-out';                    // guard the photo's crop lines
        for (const [side, on, f] of [['left', bb[0] <= 0.01, 0.08], ['right', bb[2] >= 0.99, 0.08], ['top', bb[1] <= 0.01, 0.06], ['bottom', bb[3] >= 0.99, 0.12]]) {
          if (!on) continue; const L_ = side === 'left' ? [pw * f, 0, 0, 0] : side === 'right' ? [pw * (1 - f), 0, pw, 0] : side === 'top' ? [0, ph * f, 0, 0] : [0, ph * (1 - f), 0, ph];
          const g = bx.createLinearGradient(...L_); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,1)'); bx.fillStyle = g;
          if (side === 'left') bx.fillRect(0, 0, pw * f + 1, ph); else if (side === 'right') bx.fillRect(pw * (1 - f) - 1, 0, pw * f + 1, ph);
          else if (side === 'top') bx.fillRect(0, 0, pw, ph * f + 1); else bx.fillRect(0, ph * (1 - f) - 1, pw, ph * f + 1); }
        bx.globalCompositeOperation = 'source-over'; }
      if (lk && !C.grade) {
        C.grade = canvas(pw, ph); const gx = cx2(C.grade);
        gx.filter = lk.filter || 'saturate(0.35) brightness(1.22) contrast(1.18)'; gx.drawImage(C.base, 0, 0); gx.filter = 'none';
        gx.globalCompositeOperation = 'source-atop';
        gx.fillStyle = rgba(lk.tint || '#8E9CFF', fin(lk.tint_a, 0.28)); gx.globalCompositeOperation = 'soft-light'; gx.fillRect(0, 0, pw, ph);
        gx.globalCompositeOperation = 'destination-in'; gx.drawImage(C.base, 0, 0);
        const tile = stripeTile(fin(lk.stripe, 6) * kpx, fin(lk.scan, 17) * kpx);
        const pat = canvas(pw, ph), px_ = cx2(pat); px_.fillStyle = px_.createPattern(tile, 'repeat'); px_.fillRect(0, 0, pw, ph);
        gx.globalCompositeOperation = 'source-atop'; gx.globalAlpha = 1; gx.globalCompositeOperation = 'multiply'; gx.globalAlpha = fin(lk.strength, 0.42); gx.drawImage(pat, 0, 0);
        gx.globalAlpha = 1; gx.globalCompositeOperation = 'destination-in'; gx.drawImage(C.base, 0, 0); gx.globalCompositeOperation = 'source-over';
        const ch = col => { const c = canvas(pw, ph), y = cx2(c); y.drawImage(C.grade, 0, 0); y.globalCompositeOperation = 'multiply'; y.fillStyle = col; y.fillRect(0, 0, pw, ph);
          y.globalCompositeOperation = 'destination-in'; y.drawImage(C.base, 0, 0); return c; };
        C.red = ch('#FF2020'); C.cyan = ch('#20E0FF');
      }
      if (a <= 0.001 || !lk) { x.drawImage(C.base, 0, 0); return; }
      const f = frameOf(t);
      x.globalAlpha = 1 - a; x.drawImage(C.base, 0, 0); x.globalAlpha = a; x.drawImage(C.grade, 0, 0); x.globalAlpha = 1;
      const chr = fin(lk.chroma, 3) * kpx * a;
      if (chr > 0.3) { x.globalCompositeOperation = 'lighter'; x.globalAlpha = 0.22 * a; x.drawImage(C.red, -chr, 0); x.drawImage(C.cyan, chr, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; }
      if (lk.flicker && f % 2) { x.globalCompositeOperation = 'source-atop'; x.fillStyle = `rgba(0,0,0,${fin(lk.flicker, 0.07) * a})`; x.fillRect(0, 0, pw, ph); x.globalCompositeOperation = 'source-over'; }
      if (lk.jitter && Hs(f, 3) < fin(lk.jitter_p, 0.25)) slip(x, C, pw, Hs(f, 4) * ph, ph * (0.008 + Hs(f, 5) * 0.025), (Hs(f, 6) - 0.5) * 2 * fin(lk.jitter, 6) * kpx);
      for (const q of tearsAt(lk, t)) { const n_ = fin(q[5], 5), y0 = fin(q[3], 0.25) * ph, y1 = fin(q[4], 0.85) * ph;
        for (let i = 0; i < n_; i++) slip(x, C, pw, mix(y0, y1, Hs(f, 20 + i)), ph * (0.008 + Hs(f, 40 + i) * 0.04), (Hs(f, 60 + i) - 0.5) * 2 * fin(q[2], 24) * kpx); }
    },
  };
}
// a person layer for the drawer: framed by the face like E.person, as a dynamic canvas
function personLayer(n, E, extra) {
  const L = E.person(n.subject, { x: n.x, face_y: n.face_y, face_h: n.face_h, by: n.by, h_frac: n.h_frac, bottom: n.bottom, z: n.z, shadow: false });
  const im = E.img(n.subject); const asp = im ? im.aspect : 0.8;
  n._bbox = im ? im.bbox : null;
  const h = fin(L.h, H * 0.9), w = h * asp, pd = personDraw(n);
  n._screen_h_frac = h / (fin(n.z, 1) * H);
  return dynLayer(Object.assign({ id: n.id + '_person', w, h, aspect: asp, anchor: L.anchor, at: L.at, z: L.z, tags: ['subject'], draw: pd.draw, key: pd.key, order: fin(n.order, 0) }, extra || {}));
}

// ── frame passes ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function blurFrame(X, r, dark) {                                  // defocus by r px (1080p) + darken (quarter-res blur, crossfaded)
  r = r * H / 1080;
  if (r > 0.35) { const [q, qx] = quarter(), m = Math.min(40, r * 0.6);
    qx.filter = `blur(${(r / 4).toFixed(2)}px)`; qx.drawImage(X.canvas, -m, -m, W / 4 + 2 * m, H / 4 + 2 * m); qx.filter = 'none';
    X.globalAlpha = cl(r / 3); X.drawImage(q, 0, 0, W, H); X.globalAlpha = 1; }
  if (dark > 0.002) { X.fillStyle = `rgba(0,0,0,${cl(dark).toFixed(4)})`; X.fillRect(0, 0, W, H); }
}

// ══ A · POLAROID LINE ══════════════════════════════════════════════════════════════════════════════════════════════════════
// World = the reference's wide shot (6.2 s, camera scale 1) at 1080p, origin at the frame centre: clip jaws at x −750 … +766,
// y −180 … −156 (the cord is tilted +1.4°, right side lower); cards 333 × 405; the background plate sits behind (z 1.7).
SK.sm_polaroid_line = {
  family: 'collage', dur: 9.75, inputs: ['photos / app tiles (5)', 'wall: face + cork + banner word'],
  doc: 'Polaroids (product shots on black) hang by black binder clips on a taut red cord in front of a defocused dark wall (huge blurred face, cork, red banner word). The cord draws left→right, each card rises from below the frame (exponential ease-out, no overshoot) and then keeps swinging gently about its clip; the camera trucks right with the cards, then pulls back to the whole line (camera keys in the spec).',
  params: { items: [{ tile: 'facebook' }, { tile: 'instagram' }, { tile: 'whatsapp' }, { tile: 'messenger' }, { tile: 'threads' }],
    jaws: [[-750, -180], [-387, -171], [8, -162], [352, -158], [766, -156]], card_w: 333, card_h: 405, clip_top: 0.24,
    rots: [3.0, -2.4, 2.6, -3.2, 3.4], sway: [4.2, 3.4, 4.8, 3.0, 4.0], sway_hz: 0.6, sway_ph: [0.3, 2.1, 4.0, 1.2, 5.3],
    rises: [0.17, 0.7, 1.18, 1.72, 2.17], rise: 1.2, rise_from: 560, rise_rot: -2.5, persp: 0.035,
    cord: { color: '#5C0407', edge: '#3A0204', lw: 11, x0: -1400, x1: 1450, t0: 0.38, t1: 1.7, tilt: 1.4, y: -180 },
    shadow: { dx: 4, dy: 6, blur: 9, alpha: 0.72 }, z: 1, out: null,
    wall: { face: null, cork: null, banner: 'PRIVACY', bake_blur: 22, dark: 0.36, face_w: 0.62, face_x: 0.5, face_y: -0.1 }, wall_z: 1.7 },
  example: { skill: 'sm_polaroid_line', t: 0 },
  expand(n, E) {
    const t = n.t, L = [], top = n.clip_top, cw = n.card_w, chh = n.card_h, tilt = Math.tan(n.cord.tilt * DEG), out = fin(n.out, t + n.dur);
    L.push(Object.assign({ id: n.id + '_wall', kind: 'procedural', gen: 'sm_wallbg', fit: 'cover', z: n.wall_z, at: [0.5, 0.5], at_t: t, in: t,
      dof: false, tags: ['plate'], opaque: true, cover_from: t, out }, n.wall || {}));
    const cd = n.cord, len = cd.x1 - cd.x0;
    for (const [col, lw, dy] of [[cd.edge, cd.lw, 0], [cd.color, cd.lw * 0.62, -cd.lw * 0.06], ['rgba(190,60,60,0.55)', cd.lw * 0.14, -cd.lw * 0.22]]) {
      L.push({ id: `${n.id}_cord${L.length}`, kind: 'line', w: len, pts: [[0, 0], [len, len * tilt]], x: cd.x0, y: cd.y + (cd.x0 - n.jaws[0][0]) * tilt + dy, anchor: [0, 0],
        z: n.z + 0.006, stroke: col, lw, in: t, out, cap: 'butt', keys: { progress: [[t + cd.t0, 0], [t + cd.t1, 1, 'linear']] }, tags: ['prop'], dof: false });
    }
    n.items.forEach((it, i) => {
      const ti = t + fin(n.rises[i], 0.2 + i * 0.5), [jx, jy] = n.jaws[i % n.jaws.length], z = n.z * (1 + n.persp * jx / 750);
      const card = Object.assign({ id: `${n.id}_card${i}`, kind: 'procedural', gen: 'sm_polaroid', w: cw, h: chh * (1 + top), clip_top: top,
        anchor: [0.5, (top - 0.03) / (1 + top)], x: jx, y: jy, z, rot: n.rots[i % n.rots.length], in: ti, out, tags: ['card'], dof: false,
        shadow: { type: 'drop', dx: n.shadow.dx, dy: n.shadow.dy, blur: n.shadow.blur, alpha: n.shadow.alpha },
        wobble: { rot: n.sway[i % n.sway.length], hz: n.sway_hz * (0.9 + 0.2 * Hs(i, 1)), ph: n.sway_ph[i % n.sway_ph.length] },
        keys: { dy: [[ti, n.rise_from], [ti + n.rise, 0, 'sm_exp']], rot: [[ti, n.rise_rot * (i % 2 ? -1 : 1)], [ti + n.rise, 0, 'sm_exp']] } }, it);
      L.push(card);
    });
    const sfx = n.items.map((_, i) => ({ t: t + fin(n.rises[i], 0) - 0.03, sound: 'paper_whoosh', db: -21 }));
    return { layers: L, sfx };
  },
};

// ══ A/C · RISING PERSON ════════════════════════════════════════════════════════════════════════════════════════════════════
// mode 'rise' (A): straight up from below, easeOutQuad 1.1 s, travel 0.79 H. mode 'arrive' (C): big and tilted from the lower
// left (scale 1.46, +7.4°, offset −0.155 W / +0.41 H) → rest, outExpo 0.85 s, then a slow linear drift (−3.5 %/s, −0.7°/s).
SK.sm_face_rise = {
  family: 'person', dur: 1.1, inputs: ['cutout_person'],
  doc: 'A big colour cut-out of the person enters in front of everything — straight up from below (rise) or big and tilted from the lower left settling into place (arrive) — on a nearer depth layer than the background, so camera pushes grow it faster.',
  params: { subject: 'subject', mode: 'rise', x: 0.5, face_y: 0.3, face_h: 0.3, by: 'face', z: 0.7, from: 0.79, ease: 'outQuad',
    from_scale: 1.46, from_rot: 7.4, from_dx: -0.155, from_dy: 0.41, drift_scale: -0.035, drift_rot: -0.7, look: null, end: null, fade_out: 0.0, order: 1 },
  example: { skill: 'sm_face_rise', t: 6.45, subject: 'z1' },
  expand(n, E) {
    const t = n.t, end = fin(n.end, t + n.dur + 3), keys = {};
    if (n.mode === 'arrive') {
      const ta = t + n.dur, dd = end - ta;
      keys.scale = [[t, n.from_scale], [ta, 1, 'outExpo'], [end, 1 + n.drift_scale * dd, 'linear']];
      keys.rot = [[t, n.from_rot], [ta, 0, 'outExpo'], [end, n.drift_rot * dd, 'linear']];
      keys.shx = [[t, n.from_dx * W], [ta, 0, 'outExpo']]; keys.shy = [[t, n.from_dy * H], [ta, 0, 'outExpo']];
    } else keys.shy = [[t, n.from * H], [t + n.dur, 0, n.ease]];
    const Lp = personLayer(n, E, { in: t, at_t: t + n.dur, keys, out: end, fade_out: n.fade_out });
    return { layers: [Lp], sfx: [{ t: t - 0.05, sound: 'whoosh_deep', db: -15 }] };
  },
};

// ══ A · LED-SCREEN GLITCH over the finished frame (stripes + scanlines, cold grade, 30 Hz flicker, tearing slices) ═════════
SK.sm_screen_glitch = {
  family: 'fx', dur: 1.1, inputs: [],
  doc: 'The whole picture turns into a monitor: vertical RGB sub-pixel stripes and scanlines (every second darker), a cooler desaturated contrasty grade, a 30 Hz flicker, then horizontal slices tearing sideways on single frames — right before a defocus dip.',
  params: { stripe: 9, scan: 9, strength: 0.34, filter: 'saturate(0.55) contrast(1.16) brightness(1.08)', tint: '#6F8CFF', tint_a: 0.28, flicker: 0.06, ramp: 0.12,
    tears: [[0.28, 0.1, 14, 0.25, 0.6, 3], [0.75, 0.25, 28, 0.15, 0.75, 6]] },
  example: { skill: 'sm_screen_glitch', t: 8.3, dur: 1.1 },
  expand(n, E) {
    const t0 = n.t, t1 = n.t + n.dur;
    addPost(E, { t0, t1, order: 30, run: (tt, X) => {
      const a = sg(tt, t0, t0 + n.ramp), f = frameOf(tt), [s, sx] = scratch();
      sx.clearRect(0, 0, W, H); sx.filter = n.filter; sx.drawImage(X.canvas, 0, 0); sx.filter = 'none';
      X.globalAlpha = a; X.drawImage(s, 0, 0); X.globalAlpha = 1;
      X.globalCompositeOperation = 'soft-light'; X.globalAlpha = n.tint_a * a; X.fillStyle = n.tint; X.fillRect(0, 0, W, H);
      X.globalCompositeOperation = 'multiply'; X.globalAlpha = n.strength * a; X.fillStyle = X.createPattern(stripeTile(n.stripe * H / 1080, n.scan * H / 1080), 'repeat'); X.fillRect(0, 0, W, H);
      X.globalCompositeOperation = 'source-over'; X.globalAlpha = 1;
      if (f % 2) { X.fillStyle = `rgba(0,0,0,${(n.flicker * a).toFixed(3)})`; X.fillRect(0, 0, W, H); }
      for (const q of n.tears || []) { if (tt < t0 + q[0] || tt >= t0 + q[0] + q[1]) continue;
        sx.clearRect(0, 0, W, H); sx.drawImage(X.canvas, 0, 0);
        for (let i = 0; i < fin(q[5], 4); i++) { const y = mix(q[3], q[4], Hs(f, 20 + i, 5)) * H, bh = H * (0.01 + Hs(f, 40 + i, 5) * 0.035), dx = (Hs(f, 60 + i, 5) - 0.5) * 2 * q[2] * H / 1080;
          X.fillStyle = '#000'; X.fillRect(0, y, W, bh); X.drawImage(s, 0, y, W, bh, dx, y, W, bh); } }
    } });
    return { layers: [], sfx: [{ t: t0, sound: 'glitch', db: -20 }].concat((n.tears || []).map(q => ({ t: t0 + q[0], sound: 'glitch', db: -18 }))) };
  },
};

// ══ transitions: defocus dip to / from black (blur leads the light out; light leads the focus in) ═════════════════════════
SK.sm_blur_dip = {
  family: 'transition', dur: 0.45, inputs: [],
  doc: 'Out: the frame loses focus first (≈ 0.1 s), then sinks to black (inQuad). In: the light comes back first (outQuad 0.25 s) while it stays soft, the focus resolves later.',
  params: { mode: 'out', blur: 36, blur_t: 0.12, light_t: 0.25, focus_t0: 0.3, focus_t1: 0.8 },
  example: { skill: 'sm_blur_dip', t: 9.3, dur: 0.45 },
  expand(n, E) {
    const t0 = n.t, out = n.mode !== 'in', t1 = out ? t0 + n.dur : t0 + Math.max(n.focus_t1, n.light_t);
    addPost(E, { t0, t1: out ? t1 + 0.05 : t1, order: 60, run: (t, X) => {
      const r = t - t0;
      if (out) { const b = n.blur * EASE.outQuad(sg(r, 0, n.blur_t)), dk = EASE.inQuad(sg(r, n.blur_t * 0.4, n.dur)); blurFrame(X, b, dk); }
      else { const dk = 1 - EASE.outQuad(sg(r, 0, n.light_t)), b = n.blur * (1 - EASE.inOutSine(sg(r, n.focus_t0, n.focus_t1))); blurFrame(X, b, dk); }
    } });
    return { layers: [], sfx: [{ t: t0, sound: out ? 'whoosh_deep' : 'swoosh', db: -22 }] };
  },
};

// a black fill at a depth (everything behind it dims) — B card under the phone, C phone/counter under face 2, D portrait under the phone
SK.sm_dim = {
  family: 'grade', dur: 0.4, inputs: [],
  doc: 'Everything behind a depth sinks toward black over a short ramp (the new subject takes the front).',
  params: { to: 0.6, z: 0.95, out: null, ease: 'smooth' },
  example: { skill: 'sm_dim', t: 17.4, to: 0.6, z: 0.8 },
  expand(n, E) { const L = { id: n.id + '_dim', kind: 'fill', color: '#000000', z: n.z, in: n.t, tags: ['grade'], keys: { op: [[n.t, 0], [n.t + n.dur, n.to, n.ease]] } };
    if (n.out != null) L.out = n.out; return { layers: [L] }; },
};

// ══ B · WEB CARD (a darkened screenshot/photo with the narration line in big soft grey-white caps over it) ════════════════
GEN.sm_card = (p, pw, ph) => {
  const c = canvas(pw, ph), x = cx2(c), r = pw * fin(p.radius, 0.03), im = img(p.photo);
  rrect(x, 0, 0, pw, ph, r); x.save(); x.clip();
  if (im) { const f = p.focus || [0.5, 0.5], [sx, sy, sw, sh] = cover(im.w, im.h, pw, ph, f[0], f[1]); x.filter = p.photo_filter || 'none'; x.drawImage(im.el, sx, sy, sw, sh, 0, 0, pw, ph); x.filter = 'none'; }
  else { x.fillStyle = '#333'; x.fillRect(0, 0, pw, ph); }
  x.restore(); return c;
};
SK.sm_web_card = {
  family: 'card', dur: 2.6, inputs: ['photo / screenshot', 'text:narration line'],
  doc: 'A darkened photo/screenshot card nearly fills the frame (a small grey caption above it); the narration line sits over it in big soft grey-white caps (≈ 65 % opacity, dark shadow). It dims as the next subject rises and fades to black.',
  params: { photo: 'photo', at: [0.5, 0.53], w: 0.9, aspect: 1.78, radius: 0.025, bright: 0.42, sat: 0.9, z: 1.3, focus: [0.5, 0.4],
    lines: ['IN 2010, TWO STANFORD', 'GRADUATES LAUNCHED', 'INSTAGRAM'], font: 'Poppins', weight: 600, cap: 0.064, pitch: 0.094, color: '#D2D2D2', alpha: 0.68,
    glow: 0.25, text_at: [0.5, 0.52], text_z: 1.25, caption: null, caption_size: 0.026, dim_t: null, dim_to: 0.8, out: null, fade_out: 0.35 },
  example: { skill: 'sm_web_card', t: 9.75, photo: 'founders' },
  expand(n, E) {
    const t = n.t, out = fin(n.out, t + n.dur), z = n.z, L = [], w = n.w * W * z, h = w / n.aspect;
    const ck = { id: n.id + '_card', kind: 'procedural', gen: 'sm_card', photo: n.photo, focus: n.focus, radius: n.radius, w, h, aspect: n.aspect, at: n.at, at_t: t, z,
      in: t, out, fade_out: n.fade_out, filter: { bright: n.bright, sat: n.sat }, dof: false, tags: ['card'] };
    if (n.dim_t != null) ck.keys = { bright: [[n.dim_t, n.bright], [out - n.fade_out, n.bright * n.dim_to, 'linear']] };
    L.push(ck);
    if (n.caption) L.push({ id: n.id + '_cap', kind: 'text', text: n.caption, font: 'Inter', weight: 500, size: n.caption_size * H * z, color: '#8C8C8C',
      at: [n.at[0] - n.w / 2 + 0.008, n.at[1] - n.w / n.aspect * W / H / 2 - 0.03], anchor: [0, 0.5], at_t: t, z, in: t, out, fade_out: n.fade_out, tags: ['text'], dof: false });
    const tz = n.text_z, fs = n.cap * H * tz / 0.7;
    L.push({ id: n.id + '_txt', kind: 'text', lines: n.lines, font: n.font, weight: n.weight, size: fs, color: n.color, op: n.alpha, align: 'center', leading: n.pitch / n.cap * 0.7,
      glow: { color: '#FFFFFF', px: 18, alpha: n.glow }, shadow: { color: '#000', blur: 16, alpha: 0.7, dy: 4 }, blur: 1.0, at: n.text_at, at_t: t, z: tz, in: t, out, fade_out: n.fade_out,
      tags: ['text'], dof: false });
    return { layers: L, sfx: [] };
  },
};

// ══ B/D · THE 3D PHONE: rises from below with its back to us and spins 180° (measured curve) to its screen ═════════════════
SK.sm_phone_flip = {
  family: 'prop', dur: 1.1, inputs: ['screen (image id or style instagram|facebook)'],
  doc: 'A realistic phone (titanium rim, camera plateau) rises from below the frame back-first (outCubic 0.4 s), then spins 180° about its vertical axis on a fast-start ease-out (edge-on silver bar 0.17 s in, settled after 0.65 s) to show its screen.',
  params: { screen: { style: 'instagram' }, at: [0.5, 0.6], h: 0.8, z: 0.9, rise: 0.42, from: 0.85, rise_ease: 'outCubic', flip_at: 0.4, flip: 0.65, yaw_end: 0,
    slide: -0.03, persp: 3.4, spec: 0.2, back_img: null, rim: null, exposure: 1 / 60, space: 'world', out: null, fade_out: 0.3, order: 0.6 },
  example: { skill: 'sm_phone_flip', t: 10.3 },
  expand(n, E) {
    const t = n.t, scr = n.space === 'screen', z = scr ? 1 : n.z, hW = n.h * H * z, fill = 0.9, boxH = hW / fill, boxW = boxH * fill * PHONE.w / PHONE.h * 1.7;
    const tf = t + n.flip_at, yk = K([[t, 180], [tf, 180], [tf + n.flip, n.yaw_end, 'sm_flip']]);
    const o = { fill, screen: n.screen, persp: n.persp, spec: n.spec, back_img: n.back_img, rim: n.rim };
    const L = dynLayer({ id: n.id + '_phone', w: boxW, h: boxH, aspect: boxW / boxH, at: n.at, at_t: t + n.rise, z, in: t, order: n.order, tags: ['prop'],
      keys: { shy: [[t, n.from * H], [t + n.rise, 0, n.rise_ease]], shx: [[t, n.slide * W], [tf, n.slide * W], [tf + n.flip, 0, 'smooth']] },
      // rotational motion blur: the spin starts at ≈ 900°/s, so a 1/60 s exposure is drawn as k poses averaged ('lighter' at 1/k)
      draw: (tt, x, pw, ph, d) => {
        const ex = n.exposure, a0 = kv(yk, tt - ex / 2, 0), a1 = kv(yk, tt + ex / 2, 0), k = Math.max(1, Math.min(8, Math.ceil(Math.abs(a1 - a0) / 3)));
        if (k === 1) { drawPhone(x, pw, ph, d, kv(yk, tt, 0), o); return; }
        const C = d.cache, T = C.mb || (C.mb = canvas(pw, ph)), tx = T.getContext('2d');
        x.globalCompositeOperation = 'lighter';
        for (let j = 0; j < k; j++) { rst(tx); tx.clearRect(0, 0, pw, ph); drawPhone(tx, pw, ph, d, kv(yk, tt + (j / (k - 1) - 0.5) * ex, 0), o);
          x.globalAlpha = 1 / k; x.drawImage(T, 0, 0); }
        x.globalAlpha = 1; x.globalCompositeOperation = 'source-over';
      },
      key: tt => `${Math.round(kv(yk, tt - n.exposure / 2, 0) * 20)}|${Math.round(kv(yk, tt + n.exposure / 2, 0) * 20)}` });
    if (scr) L.space = 'screen';
    if (n.out != null) { L.out = n.out; L.fade_out = n.fade_out; }
    return { layers: [L], sfx: [{ t: t - 0.03, sound: 'whoosh_deep', db: -16 }, { t: tf, sound: 'swoosh', db: -19 }] };
  },
};

// ══ B · THE COUNTER: linear, every frame; the fast digits smear sideways; three red "users" silhouettes pop in behind ════════
SK.sm_counter = {
  family: 'data', dur: 6.6, inputs: ['the value line (rate + one known point)'],
  doc: 'A big white rounded-geometric number with a soft glow ticks up linearly every frame (≈ 21,000/s); digits that change faster than ≈ 6×/s smear sideways, the leading ones stay sharp; three red head-and-shoulders silhouettes pop up behind it.',
  params: { rate: 20940, at_value: 1000000, at_time: 1.2, at: [0.5, 0.63], z: 0.86, cap: 0.1, font: 'Montserrat', weight: 800, color: '#FBFBFB',
    glow: 0.5, glow_px: 18, shadow: 0.6, icon: 'user', icon_color: '#E60107', icon_t: 0.63, icon_size: 0.2, icon_dy: -0.06, icon_glow: 18,
    blur_px: 22, out: null, fade_out: 0.4, fade_in: 0.1, order: 0.8 },
  example: { skill: 'sm_counter', t: 11.17 },
  expand(n, E) {
    const t = n.t, z = n.z, cap = n.cap * H * z, boxW = W * 0.8 * z, boxH = cap * 3.6, tk = t + n.at_time;
    const vAt = tt => n.at_value + n.rate * (tt - tk);
    const L = dynLayer({ id: n.id + '_count', w: boxW, h: boxH, aspect: boxW / boxH, at: n.at, at_t: t, z, in: t, order: n.order, tags: ['text'], fade_in: n.fade_in,
      key: tt => `${Math.floor(vAt(tt))}|${tt < t + n.icon_t + 0.6 ? frameOf(tt) : 0}`,
      draw: (tt, x, pw, ph, d) => {
        const C = d.cache, dh = ph / 3.6, fpx = dh / 0.7, k = pw / boxW;
        if (!C.glyph) {                                                           // glyph sprites with glow + shadow (once)
          C.glyph = {}; const pad = Math.ceil(fpx * 0.45);
          for (const ch of '0123456789,') { const m = cx2(canvas(4, 4)); m.font = fontCss(n.font, n.weight, fpx); const w = m.measureText(ch).width;
            const c = canvas(w + 2 * pad, fpx * 1.3 + 2 * pad), y = cx2(c); y.font = fontCss(n.font, n.weight, fpx); y.textBaseline = 'alphabetic';
            const bx = pad, by = pad + fpx;
            y.fillStyle = n.color; y.shadowColor = `rgba(0,0,0,${n.shadow})`; y.shadowBlur = fpx * 0.14; y.shadowOffsetY = fpx * 0.05; y.fillText(ch, bx, by);
            y.shadowOffsetY = 0; y.shadowColor = rgba('#FFFFFF', n.glow); y.shadowBlur = n.glow_px * k; y.fillText(ch, bx, by);
            y.shadowColor = 'rgba(0,0,0,0)'; y.shadowBlur = 0; y.fillText(ch, bx, by);
            C.glyph[ch] = { c, w, pad, by }; }
          const isz = n.icon_size * H * z * k, ic = canvas(isz * 3.4, isz * 1.6), iy = cx2(ic);   // three silhouettes, the middle one in front
          iy.shadowColor = rgba(n.icon_color, 0.75); iy.shadowBlur = n.icon_glow * k;
          const fillG = [colStr(mixCol(n.icon_color, '#ff6a6a', 0.25)), n.icon_color];
          drawIcon(iy, n.icon, isz * 0.12, isz * 0.38, isz * 1.15, isz * 1.15, fillG); drawIcon(iy, n.icon, isz * 2.13, isz * 0.38, isz * 1.15, isz * 1.15, fillG);
          drawIcon(iy, n.icon, isz * 1.05, isz * 0.18, isz * 1.3, isz * 1.3, fillG);
          C.icon = ic;
        }
        const ti = t + n.icon_t;
        if (tt >= ti) { const p = sg(tt, ti, ti + 0.5), s = p < 1 ? EASE.outBack(p) : 1;
          const iw = C.icon.width * s, ihh = C.icon.height * s; x.globalAlpha = cl(p * 4); x.drawImage(C.icon, pw / 2 - iw / 2, ph / 2 - ihh / 2 + n.icon_dy * ph + (1 - s) * ihh * 0.3, iw, ihh); x.globalAlpha = 1; }
        const v = Math.max(0, vAt(tt)), str = Math.floor(v).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ','), adv = ch => ch === ',' ? C.glyph[','].w * 0.92 : C.glyph['0'].w * 1.02;
        let total = 0; for (const ch of str) total += adv(ch);
        let X = pw / 2 - total / 2, p10 = str.replace(/,/g, '').length - 1;
        for (const ch of str) {
          const g = C.glyph[ch], w = adv(ch), gx = X + (w - g.w) / 2 - g.pad, gy = ph / 2 + dh / 2 - g.by;
          if (ch === ',') { x.drawImage(g.c, gx, gy); X += w; continue; }
          const perS = n.rate / Math.pow(10, p10), sm = cl((perS - 6) / 60) * n.blur_px * k;
          if (sm < 0.6) x.drawImage(g.c, gx, gy);
          else { const wts = [0.12, 0.2, 0.36, 0.2, 0.12]; for (let j = 0; j < 5; j++) { x.globalAlpha = wts[j] * 1.2; x.drawImage(g.c, gx + (j - 2) / 2 * sm, gy); } x.globalAlpha = 1; }
          X += w; p10--;
        }
      } });
    if (n.out != null) { L.out = n.out; L.fade_out = n.fade_out; }
    return { layers: [L], sfx: [{ t, sound: 'click_ui', db: -24 }, { t: t + n.icon_t, sound: 'pop', db: -21 }] };
  },
};

// ══ B/C · NEON SCRAMBLE → AMOUNT (green neon OUTLINE italic, glow) ═════════════════════════════════════════════════════════
SK.sm_neon_scramble = {
  family: 'text', dur: 4.2, inputs: ['text: the amount'],
  doc: 'Green neon OUTLINE italic glyphs fade in dim, scramble through random digits and symbols every frame (30 fps), lock on the amount two frames before the hit and glow; later they dim behind the next subject.',
  params: { text: '$1 BILLION', fade: 0.13, resolve: 0.75, at: [0.5, 0.42], z: 0.84, cap: 0.17, font: 'Montserrat', weight: 700, style: 'italic', skew: 0,
    band: 7, color: '#21FF0D', dim_color: '#5AC929', core: '#C8FFBC', glow: 0.6, glow_px: 26, set: '0123456789:-*<(%?V>)#', max_w: 0.86,
    dim_t: null, dim_to: 0.3, zrel: false, out: null, fade_out: 0.5, order: 0.9 },
  example: { skill: 'sm_neon_scramble', t: 14.62 },
  expand(n, E) {
    const t = n.t, z = n.z, ts = t + n.fade, tr = t + n.resolve, cap = n.cap * H * z, boxW = W * z * 1.04, boxH = cap * 2.8, txt = String(n.text);
    const dk = n.dim_t != null ? K([[n.dim_t, 1], [n.dim_t + 0.5, n.dim_to, 'smooth']]) : null;
    const L = dynLayer({ id: n.id + '_neon', w: boxW, h: boxH, aspect: boxW / boxH, at: n.at, at_t: t, z, zrel: n.zrel, in: t, order: n.order, tags: ['text'],
      key: tt => tt < tr ? `s${frameOf(tt)}` : `f${dk ? kv(dk, tt, 1).toFixed(3) : 1}|${frameOf(tt) % 6 === 0 ? 0 : 1}`,
      draw: (tt, x, pw, ph, d) => {
        const C = d.cache, k = pw / boxW, fpx0 = (n.cap * H * z * k) / 0.7;
        if (!C.fpx) { const m = cx2(canvas(4, 4)); m.font = fontCss(n.font, n.weight, fpx0, n.style); const w = m.measureText(txt).width; C.fpx = Math.min(fpx0, fpx0 * pw * n.max_w / Math.max(1, w)); }
        const fpx = C.fpx; let str = txt, a = 1, col = n.color;
        if (tt < tr) { str = txt.split('').map((ch, i) => ch === ' ' ? ' ' : n.set[Math.floor(Hs(frameOf(tt), i, 7) * n.set.length)]).join(''); a = cl((tt - t) / n.fade) * 0.95; col = n.dim_color; }
        if (dk) a *= kv(dk, tt, 1);
        x.save(); x.translate(pw / 2, ph / 2); if (n.skew) x.transform(1, 0, Math.tan(n.skew * DEG), 1, 0, 0);
        x.font = fontCss(n.font, n.weight, fpx, n.style); x.textAlign = 'center'; x.textBaseline = 'middle'; x.lineJoin = 'round'; x.globalAlpha = a;
        const bw = n.band * H / 1080 * k * z;
        x.strokeStyle = col; x.lineWidth = bw * 2.2; x.shadowColor = rgba(col, n.glow); x.shadowBlur = n.glow_px * k; x.strokeText(str, 0, 0); x.strokeText(str, 0, 0);
        x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; x.globalAlpha = a * 0.55; x.strokeStyle = colStr(mixCol(col, '#003300', 0.5)); x.lineWidth = bw * 3.2; x.globalCompositeOperation = 'destination-over'; x.strokeText(str, 0, 0);
        x.globalCompositeOperation = 'source-over'; x.globalAlpha = a; x.strokeStyle = tt < tr ? colStr(mixCol(col, '#ffffff', 0.15)) : n.core; x.lineWidth = bw * 0.7; x.strokeText(str, 0, 0);
        x.restore();
      } });
    if (n.out != null) { L.out = n.out; L.fade_out = n.fade_out; }
    return { layers: [L], sfx: [{ t, sound: 'scan', db: -20 }, { t: tr, sound: 'shimmer', db: -22 }] };
  },
};

// ══ C · MONEY EXPLOSION (B&W bills burst out of the centre toward the camera, 30 fps like stock footage) ════════════════════
function billSprite(id, w, h, n) {
  const c = canvas(w, h), x = cx2(c), im = img(id);
  if (im) { const [sx, sy, sw, sh] = cover(im.w, im.h, w, h); x.filter = `grayscale(1) contrast(${n.contrast}) brightness(${n.bright})`; x.drawImage(im.el, sx, sy, sw, sh, 0, 0, w, h); x.filter = 'none'; }
  else { x.fillStyle = '#B9BBB4'; x.fillRect(0, 0, w, h); x.strokeStyle = '#6E706A'; x.lineWidth = h * 0.06; x.strokeRect(h * 0.08, h * 0.08, w - h * 0.16, h - h * 0.16);
    x.fillStyle = '#8E908A'; x.beginPath(); x.ellipse(w / 2, h / 2, h * 0.3, h * 0.36, 0, 0, TAU); x.fill(); }
  x.strokeStyle = 'rgba(0,0,0,0.3)'; x.lineWidth = 2; x.strokeRect(0, 0, w, h); return c;
}
function burstSprite() {
  const N = 1024, c = canvas(N, N), x = cx2(c), r = U.rng('burst');
  const g = x.createRadialGradient(N / 2, N / 2, 0, N / 2, N / 2, N / 2); g.addColorStop(0, 'rgba(235,235,235,0.95)'); g.addColorStop(0.3, 'rgba(200,200,200,0.6)');
  g.addColorStop(0.75, 'rgba(150,150,150,0.2)'); g.addColorStop(1, 'rgba(120,120,120,0)'); x.fillStyle = g; x.fillRect(0, 0, N, N);
  x.translate(N / 2, N / 2); x.lineCap = 'round';
  for (let i = 0; i < 520; i++) { const a = r() * TAU, r0 = N * (0.03 + r() * 0.14), r1 = r0 + N * (0.1 + r() * 0.34), w = 3 + r() * 18, v = 150 + r() * 105 | 0;
    x.strokeStyle = `rgba(${v},${v},${v},${(0.06 + r() * 0.3).toFixed(3)})`; x.lineWidth = w; x.beginPath(); x.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); x.lineTo(Math.cos(a) * r1, Math.sin(a) * r1); x.stroke(); }
  return c;
}
SK.sm_money_burst = {
  family: 'fx', dur: 2.3, inputs: ['bill images (front/back)'],
  doc: 'On the hit a B&W money explosion bursts from behind the subject: a radial grey-white bloom filling the frame for two frames, radial streaks, then banknotes separating with black gaps, tumbling outward and toward the camera, darkening — stepped at 30 fps like stock footage.',
  params: { n: 150, z: 1.9, speed: [2.8, 9], z0: 2.4, drag: 2.3, gravity: 0.45, size: 0.11, spin: [5, 16], sway: 0.2, bills: ['bill_front', 'bill_back'],
    contrast: 1.25, bright: 0.85, flash: 0.17, streak: 0.35, decay: 0.8, out: null, fade: 0.6, order: 0, center: [0.5, 0.5], seed: 5 },
  example: { skill: 'sm_money_burst', t: 15.4 },
  expand(n, E) {
    const t = n.t, z = n.z, out = fin(n.out, t + n.dur);
    const L = dynLayer({ id: n.id + '_money', w: W * z * 1.04, h: H * z * 1.04, aspect: W / H, at: [0.5, 0.5], at_t: t, z, in: t, out, fade_out: n.fade, order: n.order, tags: ['fx'],
      key: tt => frameOf(tt),
      draw: (tt0, x, pw, ph, d) => {
        const C = d.cache, tt = frameOf(tt0) / OFPS, tau = tt - t; if (tau < 0) return;
        if (!C.sp) { const bw = Math.round(pw * n.size * 1.8), bh = Math.round(bw * 0.425); C.sp = (n.bills.length ? n.bills : ['_']).map(id => billSprite(id, bw, bh, n)); C.burst = burstSprite(); }
        const cx = pw * n.center[0], cy = ph * n.center[1], lum = mix(1, 0.55, sg(tau, 0.1, 1.6)) ;
        if (tau < n.flash) { const p = tau / n.flash, s = mix(0.9, 2.6, EASE.outCubic(p)) * pw; x.globalCompositeOperation = 'lighter'; x.globalAlpha = Math.pow(1 - p * 0.7, 1.2);
          x.drawImage(C.burst, cx - s / 2, cy - s / 2, s, s); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; }
        const pos = (i, ta) => { const h = k => Hs(i, k, n.seed), e = mix(12, 84, h(1)) * DEG, a = h(2) * TAU, v0 = mix(n.speed[0], n.speed[1], Math.pow(h(3), 0.8));
          const S_ = (1 - Math.exp(-n.drag * ta)) / n.drag, sw = n.sway * Math.sin(ta * (1.5 + h(9) * 2) + h(10) * TAU) * sg(ta, 0.4, 1.2);
          return [Math.sin(e) * Math.cos(a) * v0 * S_ + sw, Math.sin(e) * Math.sin(a) * v0 * S_ + 0.5 * n.gravity * ta * ta, n.z0 - Math.cos(e) * v0 * S_]; };
        const list = [];
        for (let i = 0; i < n.n; i++) { const p = pos(i, tau); if (p[2] < 0.42) continue; list.push([i, p]); }
        list.sort((a, b) => b[1][2] - a[1][2]);
        const fade = 1 - sg(tau, n.dur * 0.5, n.dur), sw0 = C.sp[0].width, sh0 = C.sp[0].height;
        for (const [i, p] of list) {
          const h = k => Hs(i, k, n.seed), zz = p[2], u = ph / zz, X = cx + p[0] * u, Y = cy + p[1] * u, bw = n.size * pw / zz * mix(0.8, 1.2, h(4));
          if (X < -bw * 1.5 || X > pw + bw * 1.5 || Y < -bw * 1.5 || Y > ph + bw * 1.5) continue;
          const sp = mix(n.spin[0], n.spin[1], h(5)), f1 = h(6) * TAU + sp * tau * (h(7) < 0.5 ? -1 : 1), f2 = h(8) * TAU + sp * 0.55 * tau, ps = h(11) * TAU + (h(12) - 0.5) * 3 * tau;
          const sx = Math.cos(f1), sy = 0.3 + 0.7 * Math.abs(Math.cos(f2)), spr = C.sp[(sx >= 0 ? 0 : 1) % C.sp.length];
          const a = cl(1.3 - zz / n.z0 * 0.55) * fade * lum, k = bw / sw0, cs = Math.cos(ps), sn = Math.sin(ps);
          const q = pos(i, Math.max(0, tau - 1 / 30)), Xq = cx + q[0] * ph / q[2], Yq = cy + q[1] * ph / q[2], vx = X - Xq, vy = Y - Yq, vl = Math.hypot(vx, vy);
          if (vl > 10 && tau < 0.7) { const m = Math.min(5, Math.ceil(vl / 18)); for (let j = m; j >= 1; j--) { x.globalAlpha = a * n.streak * (1 - j / (m + 1));
            x.setTransform(cs * k * sx, sn * k * sx, -sn * k * sy, cs * k * sy, X - vx * j / m * 0.9, Y - vy * j / m * 0.9); x.drawImage(spr, -sw0 / 2, -sh0 / 2); } }
          x.globalAlpha = a; x.setTransform(cs * k * sx, sn * k * sx, -sn * k * sy, cs * k * sy, X, Y); x.drawImage(spr, -sw0 / 2, -sh0 / 2);
        }
        x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1;
      } });
    return { layers: [L], sfx: [{ t: t - 0.03, sound: 'impact', db: -11 }, { t: t + 0.02, sound: 'cash', db: -15 }, { t: t + 0.04, sound: 'boom_tail', db: -17 }] };
  },
};

// ══ C/D/E · VHS tracking streaks: thin long grey-white lines with tapered ends, each living 1-2 frames, every 0.3-0.8 s ══════
SK.sm_vhs_streaks = {
  family: 'fx', dur: 20, inputs: [],
  doc: 'Old-tape tracking damage over the finished frame: every 0.3-0.8 s one or two thin long horizontal grey-white lines (tapered ends, brighter core) flash for one or two frames.',
  params: { gap: [0.3, 0.8], life: [1, 2], lines: [1, 2], alpha: [0.16, 0.36], len: [0.3, 1.0], h: [1.5, 5], seed: 4 },
  example: { skill: 'sm_vhs_streaks', t: 17.9, dur: 21.9 },
  expand(n, E) {
    const ev = [], r = U.rng('vhs' + n.seed); let tt = n.t + r() * 0.3;
    while (tt < n.t + n.dur) { const life = Math.round(mix(n.life[0], n.life[1], r())), m = Math.round(mix(n.lines[0], n.lines[1], r())), ls = [];
      for (let i = 0; i < m; i++) { const len = mix(n.len[0], n.len[1], r()); ls.push({ y: r(), x0: r() * (1 - len * 0.6) - 0.15, len, h: mix(n.h[0], n.h[1], r()), a: mix(n.alpha[0], n.alpha[1], r()) }); }
      ev.push({ f0: frameOf(tt), f1: frameOf(tt) + life, ls }); tt += mix(n.gap[0], n.gap[1], r()); }
    addPost(E, { t0: n.t, t1: n.t + n.dur, order: 45, run: (t, X) => {
      const f = frameOf(t), k = H / 1080;
      for (const e of ev) { if (f < e.f0 || f >= e.f1) continue;
        for (const l of e.ls) { const x0 = l.x0 * W, len = l.len * W, y = l.y * H, hh = l.h * k;
          const g = X.createLinearGradient(x0, 0, x0 + len, 0); g.addColorStop(0, 'rgba(230,230,235,0)'); g.addColorStop(0.2, `rgba(230,230,235,${l.a})`); g.addColorStop(0.75, `rgba(230,230,235,${l.a * 0.85})`); g.addColorStop(1, 'rgba(230,230,235,0)');
          X.globalCompositeOperation = 'screen'; X.fillStyle = g; X.fillRect(x0, y - hh / 2, len, hh); X.fillRect(x0 + len * 0.1, y - hh * 0.15, len * 0.75, hh * 0.3);
          X.globalCompositeOperation = 'source-over'; X.fillStyle = `rgba(0,0,0,${(l.a * 0.45).toFixed(3)})`; X.fillRect(x0 + len * 0.15, y + hh / 2, len * 0.7, hh * 0.7); } }
    } });
    return { layers: [], sfx: [] };
  },
};

// ══ C→D · GLITCH CUT (the measured 17-frame script at 60 fps, played on 30 fps frames around the cut) ═══════════════════════
function noisePlate() {
  const c = canvas(W, H), x = cx2(c), r = U.rng('noiseplate'), d = x.createImageData(W, H), a = d.data;
  for (let i = 0; i < a.length; i += 4) { const v = r(); const q = Math.min(255, v < 0.6 ? 4 + v * 25 : v < 0.94 ? 20 + (v - 0.6) * 150 : 70 + (v - 0.94) * 2400); a[i] = q * 0.96; a[i + 1] = q; a[i + 2] = q * 1.05; a[i + 3] = 255; }
  x.putImageData(d, 0, 0); x.filter = 'blur(1.2px)'; x.drawImage(c, 0, 0); x.filter = 'none';
  x.lineCap = 'round'; x.lineJoin = 'round';
  for (let k = 0; k < 11; k++) { const y0 = r() * H, amp = 18 + r() * 70, wl = 100 + r() * 280, x0 = r() * W * 0.7 - W * 0.1, len = W * (0.15 + r() * 0.55), lw = 5 + r() * 20;
    x.strokeStyle = `rgba(215,218,222,${(0.4 + r() * 0.5).toFixed(2)})`; x.lineWidth = lw; x.filter = 'blur(2px)'; x.beginPath();
    for (let xx = 0; xx <= len; xx += 8) { const yy = y0 + Math.sin((xx / wl) * TAU + k * 1.7) * amp * Math.sin(xx / len * Math.PI); xx ? x.lineTo(x0 + xx, yy) : x.moveTo(x0 + xx, yy); }
    x.stroke(); x.filter = 'none'; }
  for (let k = 0; k < 16; k++) { x.fillStyle = `rgba(215,215,220,${(0.15 + r() * 0.45).toFixed(2)})`; x.fillRect(r() * W * 0.6, r() * H, W * (0.1 + r() * 0.5), 1 + r() * 2.5); }
  return c;
}
let NOISE = null;
function roll(X, s, dy) { dy = ((dy % H) + H) % H; X.drawImage(s, 0, 0, W, H - dy, 0, dy, W, H - dy); X.drawImage(s, 0, H - dy, W, dy, 0, 0, W, dy); }
SK.sm_glitch_cut = {
  family: 'transition', dur: 0.3, inputs: ['shot_out', 'shot_in'],
  doc: 'The hard cut hides in an analog glitch: dropout bars over the eyes, a vertical roll that wraps, the bottom half lost to static, a full no-signal noise plate, the new shot arriving faint and rolled, settling under black bands, a dark block smear lingering a frame.',
  params: {},
  example: { skill: 'sm_glitch_cut', t: 19.867 },
  expand(n, E) {
    const fc = frameOf(n.t + 1e-4);
    addPost(E, { t0: n.t - 5 / OFPS, t1: n.t + 7 / OFPS, order: 70, run: (t, X) => {
      if (!NOISE) NOISE = noisePlate();
      const k = frameOf(t) - fc, [s, sx] = scratch(); sx.clearRect(0, 0, W, H); sx.drawImage(X.canvas, 0, 0);
      const band = (y0, y1) => { X.fillStyle = '#000'; X.fillRect(0, y0 * H, W, (y1 - y0) * H); };
      const slices = (m, amp, f) => { let y = 0; for (let i = 0; i < m; i++) { const hh = H / m * mix(0.5, 1.5, Hs(f, 10 + i, 9)); X.drawImage(s, 0, y, W, hh, (Hs(f, 30 + i, 9) - 0.5) * 2 * amp * W, y, W, hh); y += hh; } };
      if (k === -4) { band(0.40, 0.47); }
      else if (k === -3) { X.fillStyle = '#000'; X.fillRect(0, 0, W, H); roll(X, s, 0.15 * H); X.fillStyle = 'rgba(235,235,240,0.7)'; X.fillRect(W * 0.1, 0.27 * H, W * 0.6, 2); band(0.52, 0.58); }
      else if (k === -2) { X.drawImage(NOISE, 0, 0); X.drawImage(s, 0, 0, W, H * 0.5, W * 0.02, 0, W, H * 0.5); }
      else if (k === -1) { X.drawImage(NOISE, (Hs(fc, 1, 9) - 0.5) * 60, 0); }
      else if (k === 0) { X.drawImage(NOISE, (Hs(fc, 2, 9) - 0.5) * 80, 0); X.globalAlpha = 0.4; X.drawImage(s, 0, H * 0.18); X.globalAlpha = 1; }
      else if (k === 1) { X.fillStyle = '#000'; X.fillRect(0, 0, W, H); roll(X, s, 0.45 * H); X.globalAlpha = 0.25; X.drawImage(NOISE, 0, 0); X.globalAlpha = 1; }
      else if (k === 2) { slices(6, 0.012, fc + 2); band(0.13, 0.27); }
      else if (k === 3) { slices(8, 0.008, fc + 3); band(0.36, 0.42); }
      else if (k === 4) { slices(5, 0.006, fc + 4); const bx = 0.5 * W, by = 0.6 * H, bw = 0.1 * W, bh = 0.08 * H;
        X.globalAlpha = 0.9; X.drawImage(s, bx + 0.035 * W, by, bw, bh, bx, by, bw, bh); X.fillStyle = 'rgba(20,12,18,0.6)'; X.fillRect(bx, by, bw, bh); X.globalAlpha = 1; }
      else if (k === 5) { slices(4, 0.004, fc + 5); }
    } });
    return { layers: [], sfx: [{ t: n.t - 4 / OFPS, sound: 'glitch', db: -11 }, { t: n.t - 2 / OFPS, sound: 'radio_static', db: -16 }] };
  },
};

// ══ D · the cold "screen" portrait (on black, there on the cut; the camera keys in the spec do the pull-out / pull-back) ═════
SK.sm_screen_portrait = {
  family: 'person', dur: 6.5, inputs: ['cutout_person'],
  doc: 'A cut-out portrait on black in a cold LED-screen look: lavender skin, cyan-white shirt, RGB sub-pixel stripes + scanlines, a 30 Hz flicker, a tear about once a second.',
  params: { subject: 'subject', x: 0.5, face_y: 0.36, face_h: 0.3, by: 'face', z: 1, stripe: 6, scan: 17, strength: 0.45,
    filter: 'saturate(0.3) brightness(1.3) contrast(1.15)', tint: '#A68CFF', tint_a: 0.35, chroma: 2.5, flicker: 0.06, jitter: 5, jitter_p: 0.12,
    tears: [[0.9, 0.07, 18, 0.3, 0.6, 3], [2.1, 0.07, 14, 0.5, 0.8, 3], [3.4, 0.1, 20, 0.2, 0.5, 4], [5.0, 0.07, 16, 0.4, 0.7, 3]], end: null, fade_out: 0, order: 0 },
  example: { skill: 'sm_screen_portrait', t: 19.867, subject: 'z3' },
  expand(n, E) {
    const t = n.t, end = fin(n.end, t + n.dur);
    n.look = { t0: t - 1, t1: end + 1, ramp: 0.01, stripe: n.stripe, scan: n.scan, strength: n.strength, filter: n.filter, tint: n.tint, tint_a: n.tint_a, chroma: n.chroma,
      flicker: n.flicker, jitter: n.jitter, jitter_p: n.jitter_p, tears: (n.tears || []).map(q => [t + q[0], q[1], q[2], q[3], q[4], q[5]]) };
    return { layers: [personLayer(n, E, { in: t, at_t: t, out: end, fade_out: n.fade_out })], sfx: [] };
  },
};

// ══ D · TRAJAN WORDS (one per spoken word: fade + blur 12→0 + scale 1.18→1 in ≈ 0.1 s; red key phrase, silver rest) ═══════
SK.sm_serif_words = {
  family: 'text', dur: 4.5, inputs: ['words with their spoken times'],
  doc: 'A two-line Trajan-style caps sentence builds word by word on the spoken words (each lands in ≈ 0.1 s: fade, blur and a 1.18× scale settle); the key phrase is red with a red glow, the rest silver-white with a soft glow. The text lives in the portrait\'s space (it shrinks with the camera pull-back).',
  params: { words: [{ w: 'A', t: 0, c: 'red', line: 0 }, { w: 'LOT', t: 0.1, c: 'red', line: 0 }], at: [0.5, 0.5], base: [0.535, 0.618], z: 1, cap: 0.063, font: 'Cinzel', weight: 700,
    track: 0.035, red: '#E5021B', red2: '#B80C22', white: '#EDE8EB', white2: '#C9C6C9', red_glow: 0.85, white_glow: 0.45, glow_px: 18, reveal: 0.11, blur: 12, scale: 1.18,
    dim_t: null, dim_to: 0.25, out: null, fade_out: 0.3, order: 1.2 },
  example: { skill: 'sm_serif_words', t: 21.3 },
  expand(n, E) {
    const t = n.t, z = n.z, boxW = W * z * 1.02, boxH = H * z * 0.5, ws = n.words.map(w => Object.assign({}, w, { tt: t + fin(w.t, 0) }));
    const tend = Math.max(...ws.map(w => w.tt)) + n.reveal + 0.05, dk = n.dim_t != null ? K([[n.dim_t, 1], [n.dim_t + 0.8, n.dim_to, 'linear']]) : null;
    const L = dynLayer({ id: n.id + '_words', w: boxW, h: boxH, aspect: boxW / boxH, at: n.at, at_t: t, z, in: t, order: n.order, tags: ['text'],
      key: tt => tt < tend ? frameOf(tt) : `d${dk ? kv(dk, tt, 1).toFixed(3) : 1}`,
      draw: (tt, x, pw, ph, d) => {
        const C = d.cache, k = pw / boxW, fpx = n.cap * H * z * k / 0.7;
        if (!C.sp) {
          C.sp = []; const m = cx2(canvas(4, 4)); m.font = fontCss(n.font, n.weight, fpx); m.letterSpacing = `${n.track * fpx}px`;
          const sp = m.measureText(' ').width * 1.1, pad = Math.ceil(fpx * 0.6), byLine = {};
          ws.forEach((w, i) => { (byLine[fin(w.line, 0)] = byLine[fin(w.line, 0)] || []).push(i); });
          for (const li in byLine) { const idx = byLine[li], widths = idx.map(i => m.measureText(ws[i].w).width), tot = widths.reduce((a, b) => a + b, 0) + sp * (idx.length - 1);
            let X0 = pw / 2 - tot / 2; const Yb = ph / 2 + (n.base[li] - n.at[1]) * H * z * k;
            idx.forEach((i, j) => { const w = ws[i], red = w.c === 'red', ga = red ? n.red_glow : n.white_glow;
              const c = canvas(widths[j] + 2 * pad, fpx * 1.3 + 2 * pad), y = cx2(c); y.font = fontCss(n.font, n.weight, fpx); y.letterSpacing = `${n.track * fpx}px`; y.textBaseline = 'alphabetic';
              const g = y.createLinearGradient(0, pad + fpx * 0.25, 0, pad + fpx); g.addColorStop(0, red ? n.red : n.white); g.addColorStop(1, red ? n.red2 : n.white2);
              y.fillStyle = 'rgba(0,0,0,0.6)'; y.shadowColor = 'rgba(0,0,0,0.7)'; y.shadowBlur = fpx * 0.12; y.shadowOffsetY = fpx * 0.04; y.fillText(w.w, pad, pad + fpx); y.shadowOffsetY = 0;
              y.fillStyle = g; y.shadowColor = rgba(red ? n.red : n.white, ga); y.shadowBlur = n.glow_px * k; y.fillText(w.w, pad, pad + fpx); if (ga > 0.6) y.fillText(w.w, pad, pad + fpx);
              y.shadowBlur = 0; y.shadowColor = 'rgba(0,0,0,0)'; y.fillText(w.w, pad, pad + fpx);
              const b = canvas(c.width, c.height), by = cx2(b); by.filter = `blur(${(n.blur * k).toFixed(1)}px)`; by.drawImage(c, 0, 0); by.filter = 'none';
              C.sp[i] = { c, b, X: X0 - pad, Y: Yb - fpx - pad }; X0 += widths[j] + sp; }); }
        }
        const dm = dk ? kv(dk, tt, 1) : 1;
        ws.forEach((w, i) => { const s = C.sp[i]; if (!s || tt < w.tt) return; const p = sg(tt, w.tt, w.tt + n.reveal), e = EASE.outCubic(p), sc = mix(n.scale, 1, e), cw = s.c.width, ch = s.c.height;
          const dx = s.X - cw * (sc - 1) / 2, dy = s.Y - ch * (sc - 1) / 2;
          if (p < 1) { x.globalAlpha = cl(e * 2) * (1 - e) * dm; x.drawImage(s.b, dx, dy, cw * sc, ch * sc); }
          x.globalAlpha = e * dm; x.drawImage(s.c, dx, dy, cw * sc, ch * sc); x.globalAlpha = 1; });
      } });
    if (n.out != null) { L.out = n.out; L.fade_out = n.fade_out; }
    return { layers: [L], sfx: ws.map(w => ({ t: w.tt + 0.02, sound: 'impact', db: -27 })) };
  },
};

// ══ E · NEON ICON FLOW (glowing flat icons joined by yellow dashed lines that grow; the camera trucks along the chain) ══════
GEN.sm_icon = (p, pw, ph) => {
  const c = canvas(pw, ph), x = cx2(c), f = Array.isArray(p.fill) ? p.fill : [p.fill || '#F2C21B', p.fill || '#F2C21B'];
  drawIcon(x, p.icon, pw * 0.04, ph * 0.04, pw * 0.92, ph * 0.92, f);
  if (p.shade !== false) { x.globalCompositeOperation = 'source-atop'; const g = x.createLinearGradient(0, 0, 0, ph); g.addColorStop(0, 'rgba(255,255,255,0.14)'); g.addColorStop(0.5, 'rgba(255,255,255,0)');
    g.addColorStop(1, 'rgba(0,0,0,0.16)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph); x.globalCompositeOperation = 'source-over'; }
  return c;
};
SK.sm_icon_flow = {
  family: 'diagram', dur: 13.4, inputs: ['icons (svg path ids)', 'a chain: nodes + links'],
  doc: 'A business model as a neon chain on black dust: flat glowing icons blur in (first) or pop 0 → 125 % → 100 % (the rest) on their words; yellow dashed lines grow from node to node and stop just short of the next icon, which pops as the line arrives; the camera trucks along the chain in S-curves (camera keys in the spec).',
  params: { nodes: [{ id: 'a', icon: 'user', fill: ['#FFD84D', '#E5A900'], glow: '#FFC21A', x: 0.26, y: 0.5, size: 0.2, t: 0.2, mode: 'blur' }], links: [],
    z: 1, cam_x: 0, cam_y: 0, dash: [39, 9], lw: 7.5, line_color: '#D9AE12', line_glow: 0.3, gap: 0.03, dust: 70, glow_px: 14, glow_a: 0.55, blur_in: 0.7 },
  example: { skill: 'sm_icon_flow', t: 26.4 },
  expand(n, E) {
    const t = n.t, z = n.z, L = [], P = {}, wx = u => n.cam_x + (u - 0.5) * W * z, wy = v => n.cam_y + (v - 0.5) * H * z;
    for (const nd of n.nodes) {
      const ic = iconDef(nd.icon), vb = ic ? (ic.vb || [0, 0, 24, 24]) : [0, 0, 1, 1], asp = vb[2] / vb[3], h = nd.size * H * z, w = h * asp, X = wx(nd.x), Y = wy(nd.y), tt = t + fin(nd.t, 0);
      P[nd.id] = { X, Y, w, h };
      const lay = { id: `${n.id}_${nd.id}`, kind: 'procedural', gen: 'sm_icon', icon: nd.icon, fill: nd.fill, shade: nd.shade, w, h, aspect: asp, x: X, y: Y, z, in: tt, dof: false, tags: ['icon'],
        glow: nd.glow === false ? undefined : { color: nd.glow || (Array.isArray(nd.fill) ? nd.fill[0] : nd.fill), px: fin(nd.glow_px, n.glow_px), alpha: fin(nd.glow_a, n.glow_a) } };
      if ((nd.mode || 'pop') === 'blur') lay.keys = { op: [[tt, 0], [tt + n.blur_in * 0.5, 1, 'outQuad']], blur: [[tt, 22], [tt + n.blur_in, 0, 'outCubic']], scale: [[tt, 1.12], [tt + n.blur_in, 1, 'outCubic']] };
      else lay.keys = { op: [[tt, 0], [tt + 0.04, 1]], scale: popKeys(tt, fin(nd.over, 1.25)) };
      if (nd.dim) lay.filter = { bright: nd.dim };
      L.push(lay);
    }
    n.links.forEach((lk, i) => {
      const A = P[lk.from], B = P[lk.to]; if (!A || !B) return;
      const dx = B.X - A.X, dy = B.Y - A.Y, len = Math.hypot(dx, dy), ux = dx / len, uy = dy / len;
      const ra = Math.min(A.w, A.h) * 0.5 + fin(lk.gap, n.gap) * H * z, rb = Math.min(B.w, B.h) * 0.5 + fin(lk.gap, n.gap) * H * z;
      const x0 = A.X + ux * ra, y0 = A.Y + uy * ra, x1 = B.X - ux * rb, y1 = B.Y - uy * rb, tl = t + fin(lk.t, 0), dur = fin(lk.dur, 0.8), hid = `${n.id}_tip${i}`;
      L.push({ id: hid, kind: 'rect', w: 2, h: 2, op: 0, x: x0, y: y0, z, in: tl - 0.02, keys: { x: [[tl, x0], [tl + dur, x1, lk.ease || 'linear']], y: [[tl, y0], [tl + dur, y1, lk.ease || 'linear']] } });
      const base = { kind: 'line', w: Math.abs(x1 - x0) || 1, pts: [[0, 0], [x1 - x0, y1 - y0]], x: x0, y: y0, anchor: [0, 0], z: z + 0.002, in: tl, cap: 'butt', dof: false,
        dash: (lk.dash || n.dash).map(v => v * z), mask: { type: 'wipe', dir: x1 >= x0 ? 'right' : 'left', t0: tl, dur, follow: hid, offset: 0, feather: 2, hard: true }, tags: ['link'] };
      if (n.line_glow > 0) L.push(Object.assign({}, base, { id: `${n.id}_lg${i}`, stroke: rgba(lk.color || n.line_color, n.line_glow), lw: n.lw * z * 2.6, z: z + 0.003 }));
      L.push(Object.assign({}, base, { id: `${n.id}_l${i}`, stroke: lk.color || n.line_color, lw: n.lw * z }));
    });
    if (n.dust > 0) L.push({ id: n.id + '_dust', kind: 'particles', type: 'dust', n: n.dust, in: t, size: [1.2, 3.2], alpha_range: [0.08, 0.3], tags: ['fx'], colors: ['#BFBFBF'] });
    const sfx = n.nodes.map(nd => ({ t: t + fin(nd.t, 0), sound: (nd.mode || 'pop') === 'blur' ? 'light_flare' : 'pop', db: (nd.mode || 'pop') === 'blur' ? -21 : -16 }))
      .concat(n.links.map(lk => ({ t: t + fin(lk.t, 0), sound: 'click_ui', db: -27 })));
    return { layers: L, sfx };
  },
};

for (const id of Object.keys(SK)) if (id.startsWith('sm_')) MINE.add(id);
})();
