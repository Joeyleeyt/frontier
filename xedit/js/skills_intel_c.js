// xedit/js/skills_intel_c.js — INTEL pack c: the investigation-collage devices of r11 ("createwadnan" 10 s true-crime teaser:
// crimson silhouette card + neon annotation, torn photos, wallpaper paragraphs, beat-locked punch-ins, evidence board,
// neon network board, scramble-decode title) and of r10 (case-folder teaser: manila folder, pulled duotone photo, red paint,
// typed fact block, retro-desktop media windows).  Study: frontier_refs/xedit/study/r11 + r10 (STUDY.md, skills.json).
//
// Ids that other packs own (punch_in_cut, ink_spread_tint, slow_push_hold …) or that intel_a/intel_b may own are NOT reused:
// the bundle order is alphabetical and a later pack silently overrides an earlier one — every device here has its own id
// (the study id is kept in `doc` / registry "variants"). Specs select the pack with "packs": ["intel_c"].
//
// What the pack adds without touching core.js:
//  • the WAD clock (wad_finish): a wrapper around XC.frame / XC.measure that is a pure pass-through unless a wad_finish node is in
//    the timeline. Output frame k shows pose p(k): the 2-3-2-3 (r11, 12 poses/s) or 2-2 (r10, 15 poses/s) cadence RESTARTS on every
//    cut, so a cut always lands on a new pose; inside declared blur windows n sub-poses spread over the previous poses are averaged
//    (camera motion blur that grows with the exit ramps); then the finishing stack: vignette → decode titles (difference blend) →
//    6 px vertical scanlines → live grain.
//  • "dynamic canvases": a procedural layer (gen 'ic_dyn') whose canvas is redrawn in XC.HOOK.pre when its discrete state key
//    changes (typed text, torn-photo reveals, neon draw-on, connector lines) — still a pure function of t.
//  • decoded copies of the spec images (S.ic.decode) and spec fonts (S.fonts {family: data-uri}) are loaded before XC.build.
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, HOOK = XC.HOOK;
const { cl, mix, sg, fin, hash, rgb, rgba, mixCol, colStr, EASE } = U;
const ease = U.ease;
const TAU = Math.PI * 2, DEG = Math.PI / 180, OFPS = 30;
const clone = o => JSON.parse(JSON.stringify(o == null ? {} : o));
const wx = (u, z = 1) => (u - 0.5) * W * z, wy = (v, z = 1) => (v - 0.5) * H * z;       // frame fractions at scale 1 → world px
const H_ = (k, s) => hash(k | 0, (s | 0) + 5, 977);
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const rst = x => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; x.shadowOffsetX = 0; x.shadowOffsetY = 0; };
const smooth = x => x * x * (3 - 2 * x);

// ── per-page registry (filled by expand() once per page build, static afterwards; selftest expands into a throw-away one) ───────────
const newReg = () => ({ on: false, fps: 15, pattern: [2], cuts: [], blur: [], fx: [], titles: [], look: null, vig: [], dyn: [], defs: {}, worlds: {}, IMG: {}, seq: 0 });
let IC = newReg(), SB = null;
const R = E => (E && E.sandbox) ? (SB || (SB = newReg())) : IC;
const uid = (r, p) => `${p}_${++r.seq}`;

// ── the clock: output frame k → pose frame (cadence restarts on every cut) ───────────────────────────────────────────────────────
function poseFrame(k) {
  let c = 0; const cuts = IC.cuts;
  for (let i = 0; i < cuts.length; i++) { if (cuts[i] <= k) c = cuts[i]; else break; }
  const pat = IC.pattern, per = pat.reduce((a, b) => a + b, 0), r = k - c, q = Math.floor(r / per) * per;
  let rem = r - q, acc = 0, start = 0;
  for (let i = 0; i < pat.length; i++) { start = acc; if (rem < acc + pat[i]) break; acc += pat[i]; start = acc; }
  return c + q + start;
}
const cutBefore = tq => { let c = -1e9; for (const x of IC.cuts) if (x / OFPS <= tq + 1e-6 && x / OFPS > c) c = x / OFPS; return c; };
const winOf = (list, k) => { for (const b of list) if (k >= b.k0 && k < b.k1) return b; return null; };

let OUTC = null, ACC = null, SCP = null, GRT = null, GRP = null;
function outCtx() { if (!OUTC) { const c = document.querySelector('#scene canvas.full') || document.querySelector('canvas.full'); if (!c) return null; OUTC = c.getContext('2d'); } return OUTC; }
function seq(fns) { let p = null; for (const f of fns) { if (p) p = p.then(() => f()); else { const r = f(); if (r && typeof r.then === 'function') p = r; } } return p || undefined; }
function accAdd(i) { const x = outCtx(); if (!x) return; if (!ACC) { ACC = canvas(W, H); } const a = ACC.getContext('2d'); rst(a);
  if (i === 0) a.globalCompositeOperation = 'copy'; else a.globalAlpha = 1 / (i + 1); a.drawImage(x.canvas, 0, 0); rst(a); }
function accOut() { const x = outCtx(); if (!x || !ACC) return; rst(x); x.globalCompositeOperation = 'copy'; x.drawImage(ACC, 0, 0); rst(x); }

const _frame = XC.frame, _measure = XC.measure;
XC.frame = function (t) {
  if (!IC.on) return _frame(t);
  t = Math.max(0, +t || 0);
  const k = Math.floor(t * OFPS + 1e-3), pk = poseFrame(k), tq = pk / OFPS, b = winOf(IC.blur, k), steps = [];
  if (b && b.n > 1) {
    const c0 = cutBefore(tq);
    for (let i = 0; i < b.n; i++) { const te = Math.max(c0, tq - b.span * (1 - i / (b.n - 1)));
      steps.push(() => _frame(te)); steps.push(() => accAdd(i)); }
    steps.push(accOut);
  } else steps.push(() => _frame(tq));
  steps.push(() => finish(k, tq));
  return seq(steps);
};
XC.measure = function (t) {
  if (!IC.on) return _measure(t);
  const t0 = performance.now(), r = XC.frame(t);
  const done = () => { const x = outCtx(); if (x) x.getImageData(0, 0, 1, 1); return performance.now() - t0; };
  return r && r.then ? r.then(done) : done();
};
XC.intel_c = { get IC() { return IC; }, poseFrame, version: '1.0' };

// ── the finishing stack (screen space, on the visible canvas) ───────────────────────────────────────────────────────────────────────
function finish(k, tq) {
  const x = outCtx(); if (!x) return; rst(x);
  const L = IC.look, t = k / OFPS;
  for (const f of IC.fx) if (k >= f.k0 && k < f.k1) smear(x, f, k);
  const v = vigAt(tq); if (v) vignette(x, v);
  for (const T of IC.titles) drawTitle(x, T, k, t);
  if (L && t >= L.t0 - 1e-6 && t <= L.t1 + 1e-6) { if (L.scan > 0) scanlines(x, L); if (L.grain > 0) grain(x, L, k); }
  rst(x);
}
let HA = null, HB = null;
function smear(x, f, k) {                                    // directional motion smear on the last frames before a cut (8 copies, half res)
  const p = ease('inQuad', sg(k, f.k0, f.k1)), L = fin(f.px, 40) * (0.25 + 0.75 * p); if (L < 1) return;
  if (!HA) { HA = canvas(W / 2, H / 2); HB = canvas(W / 2, H / 2); }
  const a = HA.getContext('2d'), b = HB.getContext('2d'); rst(a); a.globalCompositeOperation = 'copy'; a.drawImage(x.canvas, 0, 0, W / 2, H / 2); rst(a);
  const d = f.dir || [0, -1], n = 8; rst(b); b.clearRect(0, 0, W / 2, H / 2);
  for (let i = 0; i < n; i++) { b.globalAlpha = i === 0 ? 1 : 1 / (i + 1); const o = L / 2 * (i / (n - 1) - 0.5) * 2; b.drawImage(HA, d[0] * o, d[1] * o); }
  rst(b); x.globalAlpha = 1; x.drawImage(HB, 0, 0, W, H); rst(x);
}
function scanlines(x, L) {                                   // vertical aperture lines every `period` px, a smooth ±amp gain
  if (!SCP) { const per = Math.max(2, Math.round(fin(L.period, 6))), c = canvas(per, 1), cx = c.getContext('2d');
    for (let i = 0; i < per; i++) { const v = Math.round(128 + 255 * fin(L.scan, 0.02) * Math.sin(TAU * (i - 1.0) / per)); cx.fillStyle = `rgb(${v},${v},${v})`; cx.fillRect(i, 0, 1, 1); }
    SCP = x.createPattern(c, 'repeat'); }
  x.globalCompositeOperation = 'overlay'; x.fillStyle = SCP; x.fillRect(0, 0, W, H); rst(x);
}
function grain(x, L, k) {                                    // mono grain, a fresh offset on EVERY output frame (grain is live, motion is posterized)
  // additive grain (a near-black page keeps its grain: an overlay would vanish on dark pixels) + an optional overlay grain for the bright parts
  const ox = Math.floor(H_(k, 11) * 256), oy = Math.floor(H_(k, 12) * 256);
  if (!GRP) { GRT = canvas(256, 256); const g = GRT.getContext('2d'), d = g.createImageData(256, 256); let q = 1234567;
    const m = fin(L.grain_add, 12), sd = fin(L.grain_sd, 6.5);
    for (let i = 0; i < d.data.length; i += 4) { q = (Math.imul(q, 1664525) + 1013904223) >>> 0; const q2 = (Math.imul(q ^ 0x9e3779b9, 2246822519) >>> 0), q3 = (Math.imul(q2 ^ 0x85ebca6b, 3266489917) >>> 0);
      const nz = ((q >>> 24) + (q2 >>> 24) + (q3 >>> 24)) / 3 / 255 - 0.5, v = cl(m + nz * sd * 6.0, 0, 255); d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 255; }
    g.putImageData(d, 0, 0); GRP = x.createPattern(GRT, 'repeat'); }
  x.globalCompositeOperation = 'lighter'; x.globalAlpha = 1; x.fillStyle = GRP;
  const gp = Math.max(1, fin(L.grain_px, 1));                // grain_px > 1: the same tile drawn upscaled (bilinear) = a softer, film-like grain
  if (gp > 1) { x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'low'; x.setTransform(gp, 0, 0, gp, 0, 0); x.translate(-ox, -oy); x.fillRect(ox, oy, W / gp + 2, H / gp + 2); }
  else { x.translate(-ox, -oy); x.fillRect(ox, oy, W, H); }
  rst(x);
}
// vignette keys: [{t, a (0..1 strength), r (inner radius, half-diagonal units), soft}] — linear in time between keys (eased by the next key)
function vigAt(tq) {
  const V = IC.vig; if (!V.length) return null;
  let a = V[0], b = null; for (const q of V) { if (q.t <= tq + 1e-9) a = q; else { b = q; break; } }
  if (!b) return { a: a.a, r: a.r, soft: a.soft };
  const p = ease(b.ease || 'smooth', sg(tq, a.t, b.t));
  return { a: mix(a.a, b.a, p), r: mix(a.r, b.r, p), soft: mix(a.soft, b.soft, p) };
}
function vignette(x, v) {
  if (v.a <= 0.003) return;
  const cx = W * 0.5, cy = H * 0.47, hd = Math.hypot(W, H) / 2, g = x.createRadialGradient(cx, cy, v.r * hd, cx, cy, (v.r + v.soft) * hd);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(2,2,2,${cl(v.a).toFixed(3)})`); x.fillStyle = g; x.fillRect(0, 0, W, H); rst(x);
}

// ── decode titles (scramble → lock, difference blend) ────────────────────────────────────────────────────────────────────────────────
// T: {text, font, weight, cap (fraction of H), x0, x1 (fractions), top (cap-top fraction of H), t0 (first glyphs), tl0, tl1 (lock window),
//     fps (scramble rate), charset, pre (alpha of unlocked glyphs), blend ('difference'|'source-over'), color, seed, tracking}
let _tm = null;
const mctx = () => { if (!_tm) _tm = canvas(8, 8).getContext('2d'); return _tm; };
function titleLayout(T) {
  if (T._lay) return T._lay;
  const m = mctx(), chars = Array.from(String(T.text)), size0 = 200;
  m.font = `${T.weight || 400} ${size0}px "${T.font || 'Anton'}"`; m.letterSpacing = `${(T.tracking || 0) * size0}px`;
  const cap0 = (m.measureText('H').actualBoundingBoxAscent || size0 * 0.73), adv = chars.map(c => m.measureText(c).width), total = adv.reduce((a, b) => a + b, 0);
  const wantW = (T.x1 - T.x0) * W, wantCap = T.cap * H, size = Math.min(size0 * wantCap / cap0, size0 * wantW / total);
  const k = size / size0, w = total * k, x = T.x0 * W + (wantW - w) / 2;
  let acc = x; const slots = chars.map((c, i) => { const s = { c, x: acc, w: adv[i] * k }; acc += adv[i] * k; return s; });
  return (T._lay = { size, cap: cap0 * k, slots, tracking: (T.tracking || 0) * size });
}
function drawTitle(x, T, k, t) {
  if (t < T.t0 - 1e-6) return;
  const lay = titleLayout(T), n = lay.slots.length, step = Math.floor(t * fin(T.fps, 20) + 1e-6);
  const lockT = i => { const idx = T.order ? T.order[i] : i; return mix(T.tl0, T.tl1, n > 1 ? idx / (n - 1) : 1) + (H_(i, T.seed || 3) - 0.5) * fin(T.jitter, 0.12); };
  const cs = Array.from(T.charset || 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789*+:/<>[]()-.');
  const top = T.top * H + lay.cap, grow = cl((t - T.t0) / Math.max(0.01, T.tl0 - T.t0 + 0.3));
  x.textBaseline = 'alphabetic'; x.font = `${T.weight || 400} ${lay.size}px "${T.font || 'Anton'}"`; x.letterSpacing = `${lay.tracking}px`;
  const locked = [], free = [];
  lay.slots.forEach((s, i) => {
    const lt = Math.min(lockT(i), T.tl1);
    if (s.c === ' ') return;
    if (t >= lt) locked.push(s); else free.push({ s, ch: cs[Math.floor(H_(step * 31 + i, (T.seed || 3) + 7) * cs.length)], a: mix(0.15, fin(T.pre, 0.4), grow) * (0.55 + 0.45 * H_(step, i)) });
  });
  x.globalCompositeOperation = 'source-over'; x.fillStyle = '#9A9A9A';
  for (const f of free) { x.globalAlpha = cl(f.a); const w0 = x.measureText(f.ch).width; x.fillText(f.ch, f.s.x + (f.s.w - w0) / 2, top); }
  x.globalAlpha = 1; x.globalCompositeOperation = T.blend || 'difference'; x.fillStyle = T.color || '#FFFFFF';
  for (const s of locked) x.fillText(s.c, s.x, top);
  rst(x);
}

// ── dynamic canvases: gen 'ic_dyn' + XC.HOOK.pre ──────────────────────────────────────────────────────────────────────────────────────
// def: {key(t) → discrete state (string|number), draw(ctx, w, h, k, t, rec)} drawn in layer-local WORLD px (ctx is pre-scaled by k).
GEN.ic_dyn = (p, pw, ph) => {
  const def = IC.defs[p.dyn] || (SB && SB.defs[p.dyn]);
  const c = canvas(def && def.cw ? Math.min(pw, def.cw) : pw, def && def.cw ? Math.min(pw, def.cw) * ph / pw : ph), x = c.getContext('2d');
  x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high';
  const rec = { c, x, k: c.width / p.w, w: p.w, h: p.h, def, t0: fin(p.in, 0), t1: p.out, last: null, id: p.id };
  if (def) { IC.dyn.push(rec);
    rec.run = t => { const key = def.key ? def.key(t) : 0; if (rec.last === key) return; rec.last = key; x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, c.width, c.height);
      x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.setTransform(rec.k, 0, 0, rec.k, 0, 0); def.draw(x, rec.w, rec.h, rec.k, t, rec); rst(x); };
    rec.run(Math.max(0, fin(p.in, 0)) + 1e-4); }
  return c;
};
HOOK.pre.push(function (t) { for (const d of IC.dyn) { if (t < d.t0 - 1e-6 || (isFinite(d.t1) && t > d.t1 + 1e-6)) continue; d.run(t); } });
let DYN_N = 0;
// a dyn layer spec: {id, dyn (def id), x, y (world px of the anchor), w, h (world px), anchor, in, out, order, z, opaque, tags}
function dynLayer(E, o, def) {
  const r = R(E), id = o.dynid || uid(r, 'dyn'); r.defs[id] = def;
  return Object.assign({ kind: 'procedural', gen: 'ic_dyn', dyn: id, dof: false, anchor: [0.5, 0.5], z: 1, opaque: false, tags: ['card'] }, o, { id: o.id || id });
}

// ── load the decoded images + fonts the dynamic canvases need, before XC.build ───────────────────────────────────────────────────────
const _build = XC.build;
XC.build = function () {
  const ids = (S.ic && S.ic.decode) || [], jobs = [];
  for (const id of ids) { const uri = (S.images || {})[id]; if (!uri || IC.IMG[id]) continue;
    jobs.push(new Promise(res => { const im = new Image(); im.onload = () => { IC.IMG[id] = im; (im.decode ? im.decode() : Promise.resolve()).then(() => res(), () => res()); }; im.onerror = () => res(); im.src = uri; })); }
  for (const fam of Object.keys(S.fonts || {})) {
    try { const f = new FontFace(fam, `url(${S.fonts[fam]})`); document.fonts.add(f); jobs.push(f.load().catch(() => null)); } catch (e) { /* the family falls back */ } }
  window.__wait = Promise.all(jobs).then(() => { _build(); return window.__wait; });
};
const IMGOF = id => IC.IMG[id] || null;

// ── drawing helpers shared by the skills ───────────────────────────────────────────────────────────────────────────────────────────────
function vnoise(n, seed, scale) {                              // 1-D value noise (cosine between knots every `scale` samples)
  const r = U.rng(seed), kn = []; for (let i = 0; i < n / scale + 3; i++) kn.push(r() * 2 - 1);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), t = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = kn[k] * (1 - t) + kn[k + 1] * t; }
  return out;
}
// a torn rectangle outline (px): amp = {t, r, b, l} inward displacement per edge (0 = a straight cut edge); the noise is indexed by the
// absolute position along an edge, so a growing mask keeps the same tear
function tornPoly(x0, y0, x1, y1, amp, seed, step = 3) {
  const a = Object.assign({ t: 5, r: 5, b: 5, l: 5 }, amp || {}), w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0), pts = [];
  const nT = Math.max(2, Math.ceil(w / step)), nV = Math.max(2, Math.ceil(h / step));
  const mk = (n, s) => [vnoise(n + 2, seed * 31 + s, 5), vnoise(n + 2, seed * 53 + s + 1, 1.6)];
  const [t1, t2] = mk(nT, 1), [b1, b2] = mk(nT, 3), [l1, l2] = mk(nV, 5), [r1, r2] = mk(nV, 7);
  const d = (A, a1, a2, i) => A > 0 ? A * (1 + 0.72 * a1[i] + 0.38 * a2[i]) * 0.5 + 0.5 : 0;
  for (let i = 0; i <= nT; i++) pts.push([x0 + w * i / nT, y0 + d(a.t, t1, t2, i)]);
  for (let i = 0; i <= nV; i++) pts.push([x1 - d(a.r, r1, r2, i), y0 + h * i / nV]);
  for (let i = nT; i >= 0; i--) pts.push([x0 + w * i / nT, y1 - d(a.b, b1, b2, i)]);
  for (let i = nV; i >= 0; i--) pts.push([x0 + d(a.l, l1, l2, i), y0 + h * i / nV]);
  return pts;
}
function pathPts(x, pts) { x.beginPath(); pts.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.closePath(); }
function coverDraw(x, im, dx, dy, dw, dh, focus) {             // drawImage of `im` cover-fitted into the box, focus = [fx, fy]
  const fx = focus ? focus[0] : 0.5, fy = focus ? focus[1] : 0.5, s = Math.max(dw / im.width, dh / im.height), sw = dw / s, sh = dh / s;
  x.drawImage(im, (im.width - sw) * fx, (im.height - sh) * fy, sw, sh, dx, dy, dw, dh);
}
function speck(x, w, h, n, col, a0, a1, seed, sz) { const r = U.rng(seed); for (let i = 0; i < n; i++) { x.fillStyle = rgba(col, mix(a0, a1, r())); const s = sz * (0.4 + r()); x.fillRect(r() * w, r() * h, s, s); } }

// ══ generators + builders shared by the r11 / r10 skills ═══════════════════════════════════════════════════════════════════════════
const PAL = { page: '#060606', text: '#4B4541', crimson: '#6E1A1E', crimson_lo: '#52100F', sil: '#060505', neon: '#E7E324', neon_glow: '#B6870E', neon_glow2: '#D8D215',
  rust: '#42241B', paper_rim: '#D8D0C4', red_neon: '#BC000C', red_glow: '#FF1020' };
const FONT = { type: 'Courier Prime', hand: 'Caveat', title: 'Anton' };

GEN.ic_page = (p, pw, ph) => {                                   // the charcoal investigation page: dark, faint blotches, dust
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, W);
  x.fillStyle = p.color || PAL.page; x.fillRect(0, 0, pw, ph);
  const g = x.createRadialGradient(pw * 0.3, ph * 0.24, 0, pw * 0.3, ph * 0.24, Math.max(pw, ph) * 0.62);
  g.addColorStop(0, 'rgba(60,54,60,0.07)'); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const r = U.rng(p.seed || 'page');
  for (let i = 0; i < 30; i++) { const X = r() * pw, Y = r() * ph, Rr = (160 + r() * 520) * k, gg = x.createRadialGradient(X, Y, 0, X, Y, Rr);
    gg.addColorStop(0, rgba(r() < 0.5 ? '#000000' : '#8A8088', 0.02 + r() * 0.025)); gg.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = gg; x.fillRect(X - Rr, Y - Rr, 2 * Rr, 2 * Rr); }
  speck(x, pw, ph, (pw * ph) / 1400, '#FFFFFF', 0, 0.05, 5, 1.6 * k);
  speck(x, pw, ph, (pw * ph) / 1400, '#000000', 0, 0.12, 6, 1.6 * k);
  return c;
};

// back-view head-and-shoulders bust in a box (unit coordinates, measured on the reel's card): a bald egg-shaped head right of centre, an ear on the left, a short wide
// neck, sloping shoulders (the right one lower)
function bustPath(x, X, Y, w, h, o) {
  o = o || {}; const hx = fin(o.hx, 0.515), hy = fin(o.hy, 0.32), hrx = fin(o.hrx, 0.18), hry = fin(o.hry, 0.235), sh = fin(o.sh, 0.665), ear = o.ear !== false;
  const P = (a, b) => [X + a * w, Y + b * h];
  const egg = () => { x.beginPath(); for (let i = 0; i <= 64; i++) { const a = i / 64 * TAU, s = Math.sin(a), c = Math.cos(a), narrow = 1 - 0.14 * Math.max(0, s);   // narrower at the jaw
    const px = X + (hx + hrx * c * narrow) * w, py = Y + (hy + hry * s) * h; i ? x.lineTo(px, py) : x.moveTo(px, py); } x.closePath(); x.fill(); };
  egg();
  if (ear) { x.beginPath(); x.ellipse(X + (hx - hrx + 0.006) * w, Y + (hy + 0.045) * h, 0.026 * w, 0.056 * h, 0, 0, TAU); x.fill(); }
  const nw = fin(o.nw, 0.12);
  x.beginPath(); let q = P(hx - nw, hy + 0.15); x.moveTo(q[0], q[1]); q = P(hx + nw, hy + 0.15); x.lineTo(q[0], q[1]); q = P(hx + nw + 0.01, sh + 0.04); x.lineTo(q[0], q[1]); q = P(hx - nw - 0.01, sh + 0.04); x.lineTo(q[0], q[1]); x.closePath(); x.fill();
  const rs = fin(o.rs, 0.93), ls = fin(o.ls, 0.88);
  x.beginPath(); q = P(0, 1.02); x.moveTo(q[0], q[1]); q = P(0, ls); x.lineTo(q[0], q[1]);
  let a = P(0.12, ls - 0.07), b2 = P(0.26, sh + 0.02), d = P(hx - nw - 0.01, sh); x.bezierCurveTo(a[0], a[1], b2[0], b2[1], d[0], d[1]);
  q = P(hx + nw + 0.01, sh); x.lineTo(q[0], q[1]);
  a = P(hx + nw + 0.13, sh + 0.035); b2 = P(0.93, rs - 0.12); d = P(1, rs); x.bezierCurveTo(a[0], a[1], b2[0], b2[1], d[0], d[1]);
  q = P(1, 1.02); x.lineTo(q[0], q[1]); x.closePath(); x.fill();
}
GEN.ic_card = (p, pw, ph) => {                                   // the crimson (or any tone) card with the bust silhouette
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 400);
  const g = x.createLinearGradient(0, 0, pw * 0.25, ph); g.addColorStop(0, p.fill || PAL.crimson); g.addColorStop(1, p.fill_lo || PAL.crimson_lo);
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const g2 = x.createRadialGradient(pw * 0.52, ph * 0.3, 0, pw * 0.52, ph * 0.3, pw * 0.6); g2.addColorStop(0, rgba(p.glow_in || '#C2581E', fin(p.glow_in_a, 0.16))); g2.addColorStop(1, 'rgba(0,0,0,0)');
  x.fillStyle = g2; x.fillRect(0, 0, pw, ph);
  speck(x, pw, ph, pw * ph / 90, '#FFFFFF', 0, 0.05, 21, 1.4 * k); speck(x, pw, ph, pw * ph / 90, '#000000', 0, 0.07, 22, 1.4 * k);
  // the silhouette: soft-edged, not pure black (a photographed shadow), with a faint warm rim light on the shoulders
  const s = canvas(pw, ph), sx = s.getContext('2d'); sx.fillStyle = p.sil || PAL.sil; sx.filter = `blur(${(1.3 * k).toFixed(2)}px)`; bustPath(sx, 0, 0, pw, ph, p.bust); sx.filter = 'none';
  sx.globalCompositeOperation = 'source-atop'; const sg_ = sx.createLinearGradient(0, ph * 0.1, 0, ph); sg_.addColorStop(0, 'rgba(26,18,16,0.55)'); sg_.addColorStop(1, 'rgba(0,0,0,0)'); sx.fillStyle = sg_; sx.fillRect(0, 0, pw, ph);
  x.drawImage(s, 0, 0);
  return c;
};

// ── the world registry: pieces register their rect (frame fractions at camera scale 1) so cameras can aim at them ─────────────────────────
function world(E, id) { const r = R(E); return r.worlds[id] || (r.worlds[id] = { items: {} }); }
const rectOf = (E, wid, id) => { const w = world(E, wid).items[id]; return w || null; };
const ctr = r => [(r[0] + r[2]) / 2, (r[1] + r[3]) / 2];

function addCut(E, t) { const r = R(E), k = Math.round(t * OFPS); if (!r.cuts.includes(k)) { r.cuts.push(k); r.cuts.sort((a, b) => a - b); } }
function addBlur(E, t0, t1, n, span) { R(E).blur.push({ k0: Math.round(t0 * OFPS), k1: Math.round(t1 * OFPS), n, span }); }

// ── typed text: a block of lines typed char by char (a column tile of the lines when c0/c1 are given) ─────────────────────────────────
function wrapText(str, maxChars) {
  const out = []; for (const para of String(str).split('\n')) {
    const words = para.split(/\s+/).filter(Boolean); let line = '';
    for (const w of words) { if (!line) line = w; else if (line.length + 1 + w.length <= maxChars) line += ' ' + w; else { out.push(line); line = w; } }
    if (line) out.push(line); }
  return out;
}
function advOf(font, weight, size) { const m = mctx(); m.font = `${weight || 400} ${size}px "${font}"`; m.letterSpacing = '0px'; return m.measureText('M').width; }
function typedDef(o) {
  const lines = o.lines, nL = lines.length, c0 = o.c0 || 0, c1 = o.c1 == null ? 1e9 : o.c1, t0 = o.t0, cps = o.cps, st = o.stagger || 0;
  const nAt = (i, t) => Math.max(0, Math.floor((t - (t0 + i * st)) * cps + 1e-6));
  return {
    key: t => { let s = 0; for (let i = 0; i < nL; i++) s += Math.min(lines[i].length, nAt(i, t)); return s; },
    draw(x, w, h, k, t) {
      x.font = `${o.weight || 400} ${o.size}px "${o.font || FONT.type}"`; x.fillStyle = o.color || PAL.text; x.textBaseline = 'alphabetic'; x.letterSpacing = '0px';
      if (o.blur) x.filter = `blur(${(o.blur * k).toFixed(2)}px)`;
      if (o.alpha != null) x.globalAlpha = o.alpha;
      for (let i = 0; i < nL; i++) { const n = Math.min(lines[i].length, nAt(i, t)); if (n <= c0) continue;
        const str = lines[i].slice(c0, Math.min(n, c1)); if (!str) continue;
        let X0 = 0; if (o.align === 'center') { const full = lines[i]; X0 = (o.full_w - x.measureText(full).width * (o.xscale || 1)) / 2 + (o.pad || 0); }
        x.save(); x.translate(o.align === 'center' ? X0 + x.measureText(lines[i].slice(0, c0)).width * (o.xscale || 1) : (o.pad || 0), (o.pad || 0) + o.asc + i * o.lh); x.scale(o.xscale || 1, 1); x.fillText(str, 0, 0); x.restore(); }
    } };
}

// wallpaper blocks: o = {id, world, text|lines, at [u,v] (top-left, frame fractions), width (fraction of W), size (px), xscale, lh (px), cps, stagger, t0, tiles, color, alpha, blur,
//   in, out, order, font, weight}. Returns the dyn layers (one per column tile).
function mkWallpaper(E, o) {
  const font = o.font || FONT.type, size = fin(o.size, 41), xs = fin(o.xscale, 0.8), adv = advOf(font, o.weight, size) * xs, lh = fin(o.lh, size * 1.2);
  const maxChars = Math.max(8, Math.floor(fin(o.width, 0.9) * W / adv)), lines = o.lines || wrapText(o.text, maxChars), nL = Math.min(lines.length, fin(o.max_lines, 99));
  const tiles = Math.max(1, Math.round(fin(o.tiles, 2))), per = Math.ceil(maxChars / tiles), out = [], asc = size * 0.82, pad = Math.ceil(fin(o.blur, 0) * 3 + 2);
  const x0 = wx(o.at[0]), y0 = wy(o.at[1]);
  for (let j = 0; j < tiles; j++) {
    const c0 = j * per, c1 = Math.min(maxChars + 4, (j + 1) * per), w = (c1 - c0) * adv + 2 * pad, h = nL * lh + size * 0.5 + 2 * pad;
    const def = typedDef({ lines: lines.slice(0, nL), font, weight: o.weight, size, xscale: xs, lh, cps: fin(o.cps, 170), stagger: fin(o.stagger, 0.13), t0: o.t0, c0, c1,
      color: o.color, alpha: o.alpha, blur: o.blur, asc, pad });
    out.push(dynLayer(E, { id: `${o.id}_t${j}`, x: x0 + c0 * adv - pad, y: y0 - asc - pad, w, h, anchor: [0, 0], in: o.t0, out: o.out == null ? Infinity : o.out, order: fin(o.order, 1),
      tags: ['text', 'wallpaper'] }, def));
  }
  const wld = world(E, o.world || 'collage'); wld.text = wld.text || []; wld.text.push({ id: o.id, lines: nL, adv, lh, x0, y0, maxChars });
  return out;
}

// ── torn photo piece ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
function revealRect(mode, p, w, h) {
  switch (mode) {
    case 'grow_up': return [0, h * (1 - p), w, h];
    case 'grow_down': return [0, 0, w, h * p];
    case 'wipe_left': return [w * (1 - p), 0, w, h];
    case 'wipe_right': return [0, 0, w * p, h];
    case 'corner_tr': return [w * (1 - p), 0, w, h * p];
    case 'corner_tl': return [0, 0, w * p, h * p];
    default: return [0, 0, w, h];
  }
}
function rimStroke(x, poly, sides, col, lw) {                        // the light paper-fibre rim just inside the torn edges
  x.save(); x.lineJoin = 'round'; x.lineCap = 'round'; x.strokeStyle = col; x.lineWidth = lw;
  for (const s of sides) { const r = poly.idx[s]; if (!r) continue; x.beginPath(); for (let i = r[0]; i <= r[1]; i++) i === r[0] ? x.moveTo(poly[i][0], poly[i][1]) : x.lineTo(poly[i][0], poly[i][1]); x.stroke(); }
  x.restore();
}
// tornPoly with edge index ranges (so the rim can be stroked on chosen sides only)
function tornShape(x0, y0, x1, y1, amp, seed) {
  const pts = tornPoly(x0, y0, x1, y1, amp, seed, 3), w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0), nT = Math.max(2, Math.ceil(w / 3)), nV = Math.max(2, Math.ceil(h / 3));
  pts.idx = { t: [0, nT], r: [nT + 1, nT + 1 + nV], b: [nT + nV + 2, 2 * nT + nV + 2], l: [2 * nT + nV + 3, 2 * nT + 2 * nV + 3] };
  return pts;
}
// o = {id, world, rect [u0,v0,u1,v1], photo (image id), focus, t0, dur, reveal, ease, amp {t,r,b,l}, seed, rim ('tr'|'trbl'|…), in, out, order, slide {dx, dy, t0, dur, ease}, keys, shadow}
function mkPiece(E, o) {
  const [u0, v0, u1, v1] = o.rect, pad = 14, cw = (u1 - u0) * W, ch = (v1 - v0) * H, seed = fin(o.seed, 3), amp = Object.assign({ t: 4, r: 4, b: 4, l: 4 }, o.amp || {});
  const t0 = fin(o.t0, 0), dur = fin(o.dur, 0.4), mode = o.reveal || 'none', es = o.ease || 'outCubic', sides = o.rim == null ? 'trbl' : o.rim;
  const def = {
    key: t => mode === 'none' ? 1 : Math.round(ease(es, sg(t, t0, t0 + dur)) * 400),
    draw(x, w, h, k, t) {
      const p = mode === 'none' ? 1 : ease(es, sg(t, t0, t0 + dur)); if (p <= 0.001) return;
      const pw_ = w - 2 * pad, ph_ = h - 2 * pad, [rx0, ry0, rx1, ry1] = revealRect(mode, p, pw_, ph_); if (rx1 - rx0 < 3 || ry1 - ry0 < 3) return;
      const poly = tornShape(pad + rx0, pad + ry0, pad + rx1, pad + ry1, amp, seed);
      if (o.shadow !== false) { x.save(); x.shadowColor = 'rgba(0,0,0,0.5)'; x.shadowBlur = 6 * k; x.shadowOffsetY = 4 * k; x.fillStyle = '#000'; pathPts(x, poly); x.fill(); x.restore(); }
      x.save(); pathPts(x, poly); x.clip();
      const im = IMGOF(o.photo); if (im) coverDraw(x, im, pad, pad, pw_, ph_, o.focus); else { x.fillStyle = '#4a4a4a'; x.fillRect(pad, pad, pw_, ph_); }
      if (o.tint) { x.globalCompositeOperation = o.tint.mode || 'multiply'; x.fillStyle = o.tint.color; x.fillRect(pad, pad, pw_, ph_); x.globalCompositeOperation = 'source-over'; }
      x.restore();
      if (sides) rimStroke(x, poly, sides.split(''), rgba(PAL.paper_rim, fin(o.rim_a, 0.55)), fin(o.rim_px, 3.2));
    } };
  const L = dynLayer(E, { id: o.id, x: wx((u0 + u1) / 2), y: wy((v0 + v1) / 2), w: cw + 2 * pad, h: ch + 2 * pad, in: t0, out: o.out == null ? Infinity : o.out, order: fin(o.order, 3),
    tags: ['card', 'piece'], keys: o.keys || {} }, def);
  if (o.slide) { const s = o.slide, e = s.ease || 'outCubic'; L.keys = Object.assign({}, L.keys, { dx: [[fin(s.t0, t0), fin(s.dx, 0)], [fin(s.t0, t0) + fin(s.dur, 0.4), 0, e]], dy: [[fin(s.t0, t0), fin(s.dy, 0)], [fin(s.t0, t0) + fin(s.dur, 0.4), 0, e]] }); }
  if (o.world !== false) world(E, o.world || 'collage').items[o.id] = { rect: o.rect.slice(), c: ctr(o.rect) };
  return L;
}

// ── the crimson silhouette card layer ─────────────────────────────────────────────────────────────────────────────────────────────────────
function mkCard(E, o) {
  const [u0, v0, u1, v1] = o.rect, w = (u1 - u0) * W, h = (v1 - v0) * H;
  const L = { id: o.id, kind: 'procedural', gen: 'ic_card', x: wx((u0 + u1) / 2), y: wy((v0 + v1) / 2), w, h, anchor: [0.5, 0.5], z: fin(o.z, 1), dof: false, opaque: true, in: fin(o.t0, 0), out: o.out == null ? Infinity : o.out,
    order: fin(o.order, 4), tags: ['card', 'hero'], fill: o.fill, fill_lo: o.fill_lo, sil: o.sil, bust: o.bust, glow_in: o.glow_in, glow_in_a: o.glow_in_a, keys: o.keys || {},
    shadow: o.shadow === false ? undefined : { blur: 8, dx: 0, dy: 4, alpha: 0.5 }, rot: fin(o.rot, 0) };
  if (o.world !== false) world(E, o.world || 'collage').items[o.id] = { rect: o.rect.slice(), c: ctr(o.rect), card: true };
  return L;
}

// ── neon: glowing tube strokes + handwritten glyphs ───────────────────────────────────────────────────────────────────────────────────────
// glow = wide strokes blurred with ctx.filter (a thin line blurred by a shadow keeps no energy), core = the tube itself, hot = its bright centre
function neonPoly(x, k, pts, a, o) {
  if (a <= 0.01 || pts.length < 2) return;
  const path = () => { x.beginPath(); pts.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); };
  x.save(); x.lineCap = 'round'; x.lineJoin = 'round';
  x.globalCompositeOperation = 'lighter';
  x.filter = `blur(${(o.glow_px * 0.55 * k).toFixed(2)}px)`; x.strokeStyle = rgba(o.glow, 0.85 * a); x.lineWidth = o.core_px * 5.2; path(); x.stroke();
  x.filter = `blur(${(o.glow_px * 0.2 * k).toFixed(2)}px)`; x.strokeStyle = rgba(o.glow2 || o.core, 0.9 * a); x.lineWidth = o.core_px * 2.2; path(); x.stroke();
  x.filter = 'none'; x.globalCompositeOperation = 'source-over'; x.strokeStyle = rgba(o.core, a); x.lineWidth = o.core_px; path(); x.stroke();
  x.strokeStyle = rgba(o.hot || '#FFF8C0', 0.55 * a); x.lineWidth = o.core_px * 0.42; path(); x.stroke();
  x.restore();
}
// neon lettering from a thin handwriting face: the glyph is filled, then ERODED by stroking its outline in destination-out (stroke width 2t removes t px
// inside the outline), which leaves a tube as thick as the neon core; coloured sprites (core / glow / halo) are cached per glyph and scale
const _stem = {}, _spr = {};
function stemWidth(font, size) {                                  // stem thickness of the face at `size` px (the width of an 'l' at mid height)
  const key = font + '|' + size; if (_stem[key] != null) return _stem[key];
  const c = canvas(size * 1.2, size * 1.6), x = c.getContext('2d'); x.font = font; x.fillStyle = '#fff'; x.textBaseline = 'alphabetic'; x.fillText('l', size * 0.3, size * 1.1);
  const d = x.getImageData(0, Math.floor(size * 0.75), c.width, 1).data; let run = 0, best = 0;
  for (let i = 0; i < c.width; i++) { if (d[i * 4 + 3] > 128) { run++; best = Math.max(best, run); } else run = 0; }
  return (_stem[key] = best);
}
function glyphSprite(font, size, ch, k, o) {
  const key = [font, size, ch, k.toFixed(3), o.core_px].join('|'); if (_spr[key]) return _spr[key];
  const m = mctx(); m.font = font; m.letterSpacing = '0px'; const adv = m.measureText(ch).width, pad = Math.ceil(size * 0.35), wpx = adv + 2 * pad, hpx = size * 1.7 + 2 * pad, base = pad + size * 1.1;
  const c = canvas(wpx * k, hpx * k), x = c.getContext('2d'); x.scale(k, k); x.font = font; x.textBaseline = 'alphabetic'; x.fillStyle = '#fff'; x.fillText(ch, pad, base);
  const t = Math.max(0, (stemWidth(font, size) - o.core_px) / 2);
  if (t > 0.05) { x.globalCompositeOperation = 'destination-out'; x.lineWidth = 2 * t; x.lineJoin = 'round'; x.strokeStyle = '#000'; x.strokeText(ch, pad, base); }
  const tint = col => { const s = canvas(c.width, c.height), sx = s.getContext('2d'); sx.drawImage(c, 0, 0); sx.globalCompositeOperation = 'source-in'; sx.fillStyle = col; sx.fillRect(0, 0, s.width, s.height); return s; };
  return (_spr[key] = { core: tint(o.core), glow: tint(o.glow), glow2: tint(o.glow2 || o.core), hot: tint(o.hot || '#FFF8C0'), pad, base, wpx, hpx });
}
function neonGlyph(x, k, ch, px, py, a, o) {                      // (px, py) = pen position on the baseline, world px
  if (a <= 0.01) return;
  const S = glyphSprite(o.font, o.size, ch, k, o), X = px - S.pad, Y = py - S.base;
  x.save(); x.globalCompositeOperation = 'lighter';
  x.filter = `blur(${(o.glow_px * 0.5 * k).toFixed(2)}px)`; x.globalAlpha = 0.95 * a; x.drawImage(S.glow, X, Y, S.wpx, S.hpx);
  x.filter = `blur(${(o.glow_px * 0.16 * k).toFixed(2)}px)`; x.globalAlpha = 0.9 * a; x.drawImage(S.glow2, X, Y, S.wpx, S.hpx);
  x.filter = 'none'; x.globalCompositeOperation = 'source-over'; x.globalAlpha = a; x.drawImage(S.core, X, Y, S.wpx, S.hpx);
  x.globalAlpha = 0.5 * a; x.drawImage(S.hot, X, Y, S.wpx, S.hpx);
  x.restore();
}
function loopPoints(o, cw) {                                       // card-relative → px: the tail from the label, then one hand-drawn clockwise loop
  const L = o.loop, r = U.rng('loop' + (o.seed || 1)), pts = [], N = 96, a0 = fin(L.start, -100) * DEG, over = fin(L.over, 20) * DEG, tilt = fin(L.tilt, -10) * DEG;
  const ph1 = r() * TAU, ph2 = r() * TAU, w1 = fin(L.wobble, 0.05), w2 = fin(L.wobble, 0.05) * 0.7;
  const P = (th, extra) => { const rr = 1 + w1 * Math.sin(2 * th + ph1) + w2 * Math.sin(3 * th + ph2) + extra, ex = L.rx * rr * Math.cos(th), ey = L.ry * rr * Math.sin(th);
    return [(L.cx + ex * Math.cos(tilt) - ey * Math.sin(tilt)) * cw + (r() - 0.5) * 1.2, (L.cy + ex * Math.sin(tilt) + ey * Math.cos(tilt)) * cw + (r() - 0.5) * 1.2]; };
  const tail = o.tail || [[0.28, 0.115], [0.37, 0.108]];
  for (const q of tail) pts.push([q[0] * cw, q[1] * cw]);
  for (let i = 0; i <= N; i++) { const th = a0 + (TAU + over) * i / N; pts.push(P(th, over > 0 ? 0.035 * sg(i / N, 0.88, 1) : 0)); }
  return pts;
}
function partPoly(pts, f0, f1) {                                   // the part [f0, f1] (0..1 of the length) of a polyline
  const cum = [0]; for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const L = cum[cum.length - 1], a = L * f0, b = L * f1, out = [];
  const at = d => { let i = 1; while (i < cum.length - 1 && cum[i] < d) i++; const f = cl((d - cum[i - 1]) / Math.max(1e-6, cum[i] - cum[i - 1])); return [mix(pts[i - 1][0], pts[i][0], f), mix(pts[i - 1][1], pts[i][1], f)]; };
  out.push(at(a)); for (let i = 1; i < pts.length - 1; i++) if (cum[i] > a && cum[i] < b) out.push(pts[i]); out.push(at(b));
  return out;
}
// the neon state at t: loop progress, per-arc alpha (flicker, power-down), per-glyph alpha
function neonState(o, t, nGlyph, nArc) {
  const st = { p: 0, arcs: new Array(nArc).fill(1), glyphs: new Array(nGlyph).fill(0), off: 0 };
  st.p = ease('inOutSine', sg(t, o.t0, o.t0 + o.draw));
  const step = Math.floor(t * 12 + 1e-6), ord = o.order;
  for (let i = 0; i < nGlyph; i++) { const ton = o.label_t0 + ord[i] / Math.max(1, nGlyph - 1) * (o.label_dur - 0.2), d = t - ton;
    st.glyphs[i] = d < 0 ? 0 : (Math.floor(d * 12 + 1e-6) === 0 ? 0.6 : Math.floor(d * 12 + 1e-6) === 1 ? 0.2 : 1); }
  for (const w of o.flicker || []) if (t >= w[0] - 1e-6 && t < w[1] - 1e-6) {
    for (let i = 0; i < nArc; i++) st.arcs[i] = H_(step * 7 + i, (o.seed || 1) + 40) < fin(o.flick_p, 0.42) ? 0.12 : 1;
    for (let i = 0; i < nGlyph; i++) if (st.glyphs[i] > 0) st.glyphs[i] = H_(step * 5 + i, (o.seed || 1) + 41) < 0.35 ? 0.2 : 1; }
  for (const w of o.off || []) if (t >= w[0] - 1e-6) {
    const f = ease('inOutSine', sg(t, w[0], w[1])); st.off = f;
    for (let i = 0; i < nArc; i++) { const th = (i + 0.5) / nArc * TAU, side = Math.abs(Math.cos(th)), keep = side > 0.82 ? 1 : 0; if (!keep && H_(i, (o.seed || 1) + 42) < f * 1.15) st.arcs[i] = 0; }
    for (let i = 0; i < nGlyph; i++) if (H_(i, (o.seed || 1) + 43) < f * 1.2) st.glyphs[i] = 0; }
  return st;
}
// o = {id, card (card item rect [u0,v0,u1,v1] in frame fractions), t0, draw, loop {cx,cy,rx,ry,tilt,wobble,start,over}, tail, label, label_t0, label_dur, label_size, label_at [x,y] (card-rel), small_ratio,
//      flicker [[t0,t1]…], off [[t0,t1]…], seed, in, out, order, core, glow, glow_px, core_px}
function mkNeon(E, o) {
  const [u0, v0, u1, v1] = o.card, cw = (u1 - u0) * W, Lm = { l: 0.2, t: 0.14, r: 0.06, b: 0.06 };
  const w = cw * (1 + Lm.l + Lm.r), h = (v1 - v0) * H + cw * (Lm.t + Lm.b), ox = cw * Lm.l, oy = cw * Lm.t;
  const label = String(o.label || ''), words = label.split(/\s+/).filter(Boolean), glyphs = [];
  const font = n => `${fin(o.weight, 500)} ${n}px "${o.font || FONT.hand}"`, size = fin(o.label_size, 0.30) * cw, small = fin(o.small_ratio, 0.55);
  // glyph boxes (card-relative px): word 0 small and above-left, word 1 big; slanted by the label's own rotation
  const m = mctx(), la = o.label_at || [-0.13, 0.215], lx = la[0] * cw, ly = la[1] * cw, rot = fin(o.label_rot, -5) * DEG;
  words.forEach((wd, wi) => { const sz = words.length > 1 && wi === 0 ? size * small : size; m.font = font(sz); let acc = 0;
    for (let i = 0; i < wd.length; i++) { const ch = wd[i], adv = m.measureText(ch).width, pre = m.measureText(wd.slice(0, i)).width;
      glyphs.push({ ch, x: (words.length > 1 && wi === 0 ? 0.03 * cw : 0) + pre, y: words.length > 1 && wi === 0 ? -size * 0.8 : 0, sz, w: adv }); acc += adv; } });
  const ord = (() => { const r = U.rng('ord' + (o.seed || 1)), idx = glyphs.map((_, i) => i); for (let i = idx.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [idx[i], idx[j]] = [idx[j], idx[i]]; }
    const inv = new Array(idx.length); idx.forEach((g, p) => { inv[g] = p; }); return inv; })();
  const cfg = { t0: fin(o.t0, 0.6), draw: fin(o.draw, 0.65), label_t0: fin(o.label_t0, 0.8), label_dur: fin(o.label_dur, 0.85), flicker: o.flicker, off: o.off, seed: fin(o.seed, 1), order: ord, flick_p: o.flick_p };
  const sty = { core: o.core || PAL.neon, glow: o.glow || PAL.neon_glow, glow2: o.glow2 || PAL.neon_glow2, glow_px: fin(o.glow_px, 18), core_px: fin(o.core_px, 5.4) };
  const loop = o.loop === false ? null : loopPoints(Object.assign({ loop: { cx: 0.51, cy: 0.367, rx: 0.235, ry: 0.27, tilt: -10, wobble: 0.05, start: -100, over: 20 } }, o, { loop: Object.assign({ cx: 0.51, cy: 0.367, rx: 0.235, ry: 0.27, tilt: -10, wobble: 0.05, start: -100, over: 20 }, o.loop || {}) }), cw);
  const NA = 20;
  const def = {
    key: t => { const s = neonState(cfg, t, glyphs.length, NA); return Math.round(s.p * 90) + '|' + s.arcs.map(a => a > 0.5 ? 1 : a > 0.05 ? 2 : 0).join('') + '|' + s.glyphs.map(a => a > 0.9 ? 1 : a > 0.4 ? 2 : a > 0.05 ? 3 : 0).join(''); },
    draw(x, w_, h_, k, t) {
      const s = neonState(cfg, t, glyphs.length, NA); x.translate(ox, oy);
      if (loop && s.p > 0.002) {
        if (s.arcs.every(v => v > 0.99)) neonPoly(x, k, partPoly(loop, 0, s.p), 1, sty);
        else for (let a = 0; a < NA; a++) { const f0 = a / NA, f1 = (a + 1) / NA; if (f0 >= s.p) break; const al = s.arcs[a]; if (al <= 0.01) continue;
          neonPoly(x, k, partPoly(loop, f0, Math.min(f1, s.p) + (a < NA - 1 ? 0.006 : 0)), al, sty); }
      }
      if (glyphs.length) { x.save(); x.translate(lx, ly); x.rotate(rot);
        glyphs.forEach((g, i) => neonGlyph(x, k, g.ch, g.x, g.y, s.glyphs[i], Object.assign({ font: font(g.sz), size: g.sz }, sty))); x.restore(); }
    } };
  const L = dynLayer(E, { id: o.id, x: wx((u0 + u1) / 2) + (cw * (Lm.r - Lm.l)) / 2, y: wy((v0 + v1) / 2) + (cw * (Lm.b - Lm.t)) / 2, w, h, in: fin(o.in, cfg.t0), out: o.out == null ? Infinity : o.out,
    order: fin(o.order, 5), tags: ['card', 'neon', 'fx'], keys: o.keys || {}, rot: fin(o.rot, 0) }, def);
  return L;
}

// ══ camera: one shot = an anchor world point held at a screen point, zoom / roll / screen offsets as decaying channels ═════════════════════
// channel: number | {v, d: [[amp, tau]…], lin, x: {t0, t1, amp, pow}} evaluated at dt = t - shot.t0
function chan(c, t, t0) {
  if (c == null) return 0; if (typeof c === 'number') return c;
  let v = fin(c.v, 0); const dt = t - t0;
  for (const q of c.d || []) v += q[0] * Math.exp(-dt / Math.max(1e-4, q[1]));
  v += fin(c.lin, 0) * dt;
  if (c.x) { const p = cl((t - c.x.t0) / Math.max(1e-4, c.x.t1 - c.x.t0)); v += c.x.amp * Math.pow(p, fin(c.x.pow, 3)); }
  return v;
}
// sh: {t0, t1, Q [u,v] world anchor (frame fractions), su, sv (screen fractions of the anchor), zoom, rot (deg), dsu, dsv (channels, screen fractions)}
function shotCam(sh, t) {
  const z = Math.max(0.05, chan(sh.zoom, t, sh.t0)), rot = chan(sh.rot, t, sh.t0) * DEG;
  const S0 = fin(sh.su, 0.5) + chan(sh.dsu, t, sh.t0), S1 = fin(sh.sv, 0.5) + chan(sh.dsv, t, sh.t0);
  const qx = (S0 - 0.5) * W, qy = (S1 - 0.5) * H, cr = Math.cos(rot), sr = Math.sin(rot), Qx = wx(sh.Q[0]), Qy = wy(sh.Q[1]);
  return { x: Qx - (cr * qx + sr * qy) / z, y: Qy - (-sr * qx + cr * qy) / z, zoom: z, rot: rot / DEG };
}
function shotKeys(sh) {                                              // a camera key on every frame f0 … f1-1 (the first one a hard cut), linear between
  const out = [], f0 = Math.round(sh.t0 * OFPS), f1 = Math.round(sh.t1 * OFPS);
  for (let f = f0; f < Math.max(f0 + 1, f1); f++) { const t = f / OFPS, c = shotCam(sh, t);
    out.push({ t, x: c.x, y: c.y, zoom: c.zoom, rot: c.rot, d: 0, sx: 0, sy: 0, ease: f === f0 && sh.cut !== false ? 'hold' : 'linear' }); }
  return out;
}
// the anchor of a node: {world, id, aim [fx, fy] of the item size} or an explicit [u, v]
function anchorOf(E, n) {
  if (Array.isArray(n.target)) return n.target;
  const it = rectOf(E, n.world || 'collage', n.target); if (!it) return [0.5, 0.5];
  const aim = n.aim || [0, 0]; return [it.c[0] + aim[0] * (it.rect[2] - it.rect[0]), it.c[1] + aim[1] * (it.rect[3] - it.rect[1])];
}
// the exit ramp (an accelerating zoom-out / drift into the cut) as a channel term
const exitTerm = (x, t1) => x ? { t0: x.t0, t1, amp: x.amp, pow: fin(x.pow, 3) } : null;

// ══ wad_finish — posterize_motion + vertical_scanlines + grain + vignette (the createwadnan finish), global ═════════════════════════════
SK.wad_finish = {
  family: 'frame', dur: 10, inputs: [],
  doc: 'Global finish of the createwadnan look (study ids posterize_motion + vertical_scanlines): the clock steps motion on 2-3-2-3 (12 poses/s) or 2-2 (15/s) and the cadence restarts on every cut; 6 px vertical scanlines (about 4 % gain), live mono grain (grain_px 2 = the softer 2-3 px film grain of the r11 reel), optional vignette; motion-blur windows are declared by the camera skills.',
  params: { pose_fps: 15, scan: 0.035, period: 6, grain_add: 12, grain_sd: 6.5, grain_px: 1, vignette: 0, vig_r: 0.7, vig_soft: 0.35, cuts: [] },
  example: { skill: 'wad_finish', t: 0, pose_fps: 15 },
  expand(n, E) {
    const r = R(E); r.on = true; r.pattern = n.pose_fps >= 14 ? [2] : [2, 3];
    r.look = { t0: n.t, t1: n.t + n.dur, scan: n.scan, period: n.period, grain: 1, grain_add: n.grain_add, grain_sd: n.grain_sd, grain_px: n.grain_px };
    for (const c of n.cuts || []) addCut(E, c);
    if (n.vignette > 0) r.vig.push({ t: n.t, a: n.vignette, r: n.vig_r, soft: n.vig_soft });
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};

// ══ dark_collage_board (study: evidence_collage_board) — the charcoal page with the real source paragraphs typing on it ═════════════════
const LAYOUT = { hero: [0.252, 0.122, 0.481, 0.531], mask: [0.519, 0.125, 0.753, 0.303], eyes: [0.519, 0.328, 0.844, 0.467], profile: [0.160, 0.546, 0.481, 0.842], frontal: [0.518, 0.503, 0.780, 0.883] };
SK.dark_collage_board = {
  family: 'collage', dur: 5.6, inputs: ['text:source_paragraph', 'card:hero', 'photos:4'],
  doc: 'A near-black page covered with grey typewriter paragraphs of the real source article (typed on line by line, the small blocks defocused), laid out so a crimson silhouette card and four torn face crops sit around it (slots hero / mask / eyes / profile / frontal). Registers the world "collage" for the other collage skills.',
  params: { world: 'collage', page: PAL.page, size_w: 3.2, text: '', text_at: [0.045, 0.262], text_width: 0.91, text_size: 37, text_xscale: 0.815, text_lh: 49.5, text_cps: 170, text_stagger: 0.13, text_t0: 0.10,
    text_color: PAL.text, text_soft: 0.5, small_text: '', small_blocks: [], layout: LAYOUT, seed: 'page' },
  example: { skill: 'dark_collage_board', t: 0, dur: 5.6, text: 'The Cambridge Five was a spy ring in the United Kingdom …' },
  expand(n, E) {
    const t = n.t, out = fin(n.out, t + n.dur), layers = [], wld = world(E, n.world); wld.layout = Object.assign({}, LAYOUT, n.layout || {});
    layers.push({ id: n.id + '_page', kind: 'procedural', gen: 'ic_page', w: W * n.size_w, h: H * n.size_w, x: 0, y: 0, anchor: [0.5, 0.5], z: 1, dof: false, opaque: true, color: n.page, seed: n.seed,
      in: t, out, order: 0, tags: ['plate'] });
    if (n.text) layers.push(...mkWallpaper(E, { id: n.id + '_txt', world: n.world, text: n.text, at: n.text_at, width: n.text_width, size: n.text_size, xscale: n.text_xscale, lh: n.text_lh, cps: n.text_cps,
      stagger: n.text_stagger, t0: n.text_t0, color: n.text_color, tiles: 2, blur: n.text_soft, in: t, out, order: 1 }));
    (n.small_blocks || []).forEach((b, i) => layers.push(...mkWallpaper(E, Object.assign({ id: `${n.id}_sm${i}`, world: n.world, text: n.small_text || n.text, size: 20, xscale: 0.8, lh: 26, cps: 220, stagger: 0.04,
      color: n.text_color, alpha: 0.55, blur: 2.4, tiles: 1, order: 1, out }, b))));
    return { layers, camera: [], post: {}, sfx: [] };
  },
};

// ══ silhouette_unknown_card ═════════════════════════════════════════════════════════════════════════════════════════════════════════════
SK.silhouette_unknown_card = {
  family: 'person', dur: 10, inputs: ['colour'],
  doc: 'A flat crimson square with a solid black back-view head-and-shoulders silhouette: the unidentified person (the killer, the mole, the fifth man). Variants: any fill (charcoal = a known person whose portrait is withheld), size/slot, tilt.',
  params: { world: 'collage', slot: 'hero', rect: null, fill: PAL.crimson, fill_lo: PAL.crimson_lo, sil: PAL.sil, bust: null, shadow: true, rot: 0, glow_in: '#C2581E', glow_in_a: 0.16, order: 4 },
  example: { skill: 'silhouette_unknown_card', t: 0.067, slot: 'hero' },
  expand(n, E) {
    const wld = world(E, n.world), rect = n.rect || (wld.layout || LAYOUT)[n.slot] || LAYOUT.hero;
    const L = mkCard(E, { id: n.id, world: n.world, rect, fill: n.fill, fill_lo: n.fill_lo, sil: n.sil, bust: n.bust, t0: n.t, out: n.out == null ? Infinity : n.out, order: n.order, shadow: n.shadow ? undefined : false, rot: n.rot,
      glow_in: n.glow_in, glow_in_a: n.glow_in_a });
    return { layers: [L], camera: [], post: {}, sfx: [] };
  },
};

// ══ paragraph_wallpaper_type (study: wiki_paragraph_type, r11 variant) ═════════════════════════════════════════════════════════════════════
SK.paragraph_wallpaper_type = {
  family: 'text', dur: 1.9, inputs: ['text:source_paragraph'],
  doc: 'The real source paragraph (footnote marks kept) types onto the page in grey typewriter lines, line by line (each line ~170 chars/s, one line every 0.13 s), as wallpaper around and behind the photos, readable in the punch-ins. A condensed typewriter face (Courier Prime x0.8); small blocks are defocused for depth.',
  params: { world: 'collage', text: '', at: [0.045, 0.262], width: 0.91, size: 37, xscale: 0.815, lh: 49.5, cps: 170, stagger: 0.13, color: PAL.text, alpha: null, blur: 0, tiles: 2, max_lines: 99, order: 1, font: FONT.type },
  example: { skill: 'paragraph_wallpaper_type', t: 0.1, text: 'The Cambridge Five was a spy ring …' },
  expand(n, E) {
    const out = n.out == null ? Infinity : n.out;
    return { layers: mkWallpaper(E, { id: n.id, world: n.world, text: n.text, at: n.at, width: n.width, size: n.size, xscale: n.xscale, lh: n.lh, cps: n.cps, stagger: n.stagger, t0: n.t, color: n.color,
      alpha: n.alpha, blur: n.blur, tiles: n.tiles, max_lines: n.max_lines, order: n.order, font: n.font, out }), camera: [], post: {},
      sfx: [{ t: n.t, sound: 'typing', db: -24, dur: Math.min(1.6, n.dur) }] };
  },
};

// ══ torn_photo_piece ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
SK.torn_photo_piece = {
  family: 'photo', dur: 0.5, inputs: ['photo'],
  doc: 'A tightly cropped face photo with torn deckled edges (light paper-fibre rim, soft shadow) revealed by a torn-edge mask that grows across it: from the bottom up (mouth first), right to left (eyes strip), from a corner, or slid in. The photo arrives pre-toned (grayscale / sepia / red duotone, dimmed for the dark collage).',
  params: { world: 'collage', slot: 'eyes', rect: null, photo: '', focus: [0.5, 0.5], reveal: 'wipe_left', ease: 'outCubic', amp: { t: 4, r: 11, b: 4, l: 0 }, rim: 'trb', seed: 3, order: 3, slide: null, tint: null },
  example: { skill: 'torn_photo_piece', t: 0.8, slot: 'eyes', photo: 'eyes_photo', reveal: 'wipe_left' },
  expand(n, E) {
    const wld = world(E, n.world), rect = n.rect || (wld.layout || LAYOUT)[n.slot] || LAYOUT.eyes;
    const L = mkPiece(E, { id: n.id, world: n.world, rect, photo: n.photo, focus: n.focus, t0: n.t, dur: n.dur, reveal: n.reveal, ease: n.ease, amp: n.amp, seed: n.seed, rim: n.rim,
      order: n.order, slide: n.slide, out: n.out == null ? Infinity : n.out, tint: n.tint });
    return { layers: [L], camera: [], post: {}, sfx: [{ t: n.t, sound: 'paper_whoosh', db: -26 }] };
  },
};

// ══ neon_loop_label (study: marker_circle_face r11 variant + flicker_letter_title) ═══════════════════════════════════════════════════════
SK.neon_loop_label = {
  family: 'photo', dur: 0.65, inputs: ['card:hero', 'text:label'],
  doc: 'A hand-drawn yellow NEON loop draws itself round the silhouette\'s head (tail first, one irregular clockwise loop, 5 % overshoot) joined by the same stroke to a handwritten neon label whose letters power on in random order with flicker (0.6 → 0.2 → 1.0 over 3 pose steps); the sign flickers when the camera returns and powers down in segments before a cut.',
  params: { world: 'collage', card: 'card', label: 'the killer', draw: 0.65, label_t0: null, label_dur: 0.85, label_size: 0.23, label_at: [-0.13, 0.2], label_rot: -4, small_ratio: 0.55, font: FONT.hand, weight: 500,
    loop: {}, tail: null, flicker: [], off: [], flick_p: 0.42, core: PAL.neon, glow: PAL.neon_glow, glow2: PAL.neon_glow2, glow_px: 18, core_px: 5.4, seed: 1, order: 5 },
  example: { skill: 'neon_loop_label', t: 0.6, label: 'the killer', card: 'card' },
  expand(n, E) {
    const it = rectOf(E, n.world, n.card), rect = it ? it.rect : LAYOUT.hero;
    const L = mkNeon(E, { id: n.id, card: rect, t0: n.t, draw: n.draw, label: n.label, label_t0: n.label_t0 != null ? n.label_t0 : n.t + 0.2, label_dur: n.label_dur, label_size: n.label_size, label_at: n.label_at, label_rot: n.label_rot,
      small_ratio: n.small_ratio, font: n.font, weight: n.weight, loop: n.loop, tail: n.tail, flicker: n.flicker, off: n.off, flick_p: n.flick_p, core: n.core, glow: n.glow, glow2: n.glow2, glow_px: n.glow_px,
      core_px: n.core_px, seed: n.seed, order: n.order, in: n.t, out: n.out == null ? Infinity : n.out });
    const sfx = [{ t: n.t, sound: 'scan', db: -30 }];
    return { layers: [L], camera: [], post: {}, sfx };
  },
};

// ══ collage_build_pullback ═════════════════════════════════════════════════════════════════════════════════════════════════════════════
SK.collage_build_pullback = {
  family: 'intro', dur: 2.4, inputs: ['card:hero', 'photos:4-5', 'text:source_paragraph'],
  doc: 'The film slams in on a huge corner of the hero card and keeps pulling back (an exponential ease-out, 2.75x → 1x, tau 0.5 s, about the frame centre with a small decaying pan) while torn photos, typewriter text and a neon annotation appear around it, until the whole investigation collage sits in frame. The camera move of the collage; the pieces are their own nodes (or `pieces` here).',
  params: { world: 'collage', t0: 0.067, scale_from: 2.75, tau: 0.5, pivot: [0.5, 0.5], pan0: [0.0226, -0.0295], pan_tau: 0.12, hold_until: 2.467, sfx: true },
  example: { skill: 'collage_build_pullback', t: 0.0, dur: 2.467 },
  expand(n, E) {
    const t0 = n.t0, t1 = n.t + n.dur;
    // the pan transient moves the CAMERA centre (world fractions), so it is added to the anchor, not to the screen position
    const keys = []; const f0 = Math.round(n.t * OFPS), f1 = Math.round(t1 * OFPS);
    for (let f = f0; f < f1; f++) { const t = f / OFPS, tt = Math.max(t, t0), z = 1 + (n.scale_from - 1) * Math.exp(-(tt - t0) / n.tau), pn = Math.exp(-(tt - t0) / n.pan_tau);
      keys.push({ t, x: wx(n.pivot[0] + n.pan0[0] * pn), y: wy(n.pivot[1] + n.pan0[1] * pn), zoom: z, rot: 0, d: 0, sx: 0, sy: 0, ease: f === f0 ? 'hold' : 'linear' }); }
    const sfx = n.sfx ? [{ t: t0 + 0.03, sound: 'impact', db: -10 }, { t: t0 + 0.03, sound: 'sub_drop', db: -14 }, { t: t0 + 0.5, sound: 'wind', db: -20 }] : [];
    return { layers: [], camera: keys, post: {}, sfx };
  },
};

// ══ camera_decay_ramp (study: speed_ramp_camera) — one shot: arrives moving, decays to a creep, optionally ends in an accelerating exit ═════════
SK.camera_decay_ramp = {
  family: 'camera', dur: 1.2, inputs: ['composition'],
  doc: 'Every shot arrives already moving and decays to a creep; each section ends with the camera accelerating (zoom-out / drift, cubic ramp over the last ~0.45 s) into the hard cut. An anchor (a piece, or [u, v]) is held at a screen point; zoom, roll and the entry drift (screen fractions, decay tau ~0.15 s) are channels; motion blur grows with the exit ramp.',
  params: { world: 'collage', target: [0.5, 0.5], aim: [0, 0], at: [0.5, 0.5], zoom: 1, zoom_from: null, zoom_tau: 0.3, roll: 0, entry: [0, 0], tau: 0.15, creep: [0, 0], exit: null, blur: null, cut: true, sfx: [] },
  example: { skill: 'camera_decay_ramp', t: 4.467, dur: 1.166, target: 'card', zoom: 1.65, entry: [0.26, 0] },
  expand(n, E) {
    const t0 = n.t, t1 = n.t + n.dur, ex = n.exit;
    const zoom = n.zoom_from != null ? { v: n.zoom, d: [[n.zoom_from - n.zoom, n.zoom_tau]] } : n.zoom;
    const dsu = { d: [[n.entry[0], n.tau]], lin: n.creep[0] }, dsv = { d: [[n.entry[1], n.tau]], lin: n.creep[1] };
    const sh = { t0, t1, Q: anchorOf(E, n), su: n.at[0], sv: n.at[1], zoom: typeof zoom === 'object' ? Object.assign({}, zoom) : zoom, rot: n.roll, dsu, dsv, cut: n.cut };
    if (ex) { if (ex.zoom) { sh.zoom = typeof sh.zoom === 'object' ? sh.zoom : { v: sh.zoom }; sh.zoom.x = exitTerm({ t0: ex.t0, amp: ex.zoom, pow: ex.pow }, t1); }
      if (ex.du) dsu.x = exitTerm({ t0: ex.t0, amp: ex.du, pow: ex.pow }, t1); if (ex.dv) dsv.x = exitTerm({ t0: ex.t0, amp: ex.dv, pow: ex.pow }, t1); }
    const bl = n.blur; if (bl) addBlur(E, bl.t0 != null ? bl.t0 : t0, bl.t1 != null ? bl.t1 : t1, fin(bl.n, 4), fin(bl.span, 0.1));
    if (n.cut) addCut(E, t0);
    return { layers: [], camera: shotKeys(sh), post: {}, sfx: n.sfx || [] };
  },
};

// ══ punch_beat_series (study: punch_in_cut, r11 variant) — a beat-locked series of inspection cuts ═════════════════════════════════════════
SK.punch_beat_series = {
  family: 'transition', dur: 2.0, inputs: ['collage'],
  doc: 'Four hard cuts exactly 0.5 s apart (15 frames, 120 BPM), each jumping 2.3-3.5x into a different piece of the collage (one with a -13 degree camera roll), every shot entering with a decaying drift (tau 0.15 s, a different direction each time) and creeping on; a double shutter click on every cut; the cadence restarts on each cut.',
  params: { world: 'collage', interval: 0.5, shots: [], tau: 0.15, creep: 0.01, click: true, blur_n: 3, blur_span: 0.05 },
  example: { skill: 'punch_beat_series', t: 2.467, shots: [{ target: 'eyes', zoom: 2.69, roll: 11, entry: [0, -0.098] }] },
  expand(n, E) {
    const cam = [], sfx = [];
    n.shots.forEach((s, i) => {
      const t0 = n.t + i * n.interval, t1 = t0 + n.interval, sh = { t0, t1, Q: anchorOf(E, { world: n.world, target: s.target, aim: s.aim }), su: fin((s.at || [0.5, 0.5])[0], 0.5), sv: fin((s.at || [0.5, 0.5])[1], 0.5),
        zoom: s.zoom, rot: s.roll || 0, dsu: { d: [[(s.entry || [0, 0])[0], fin(s.tau, n.tau)]], lin: fin((s.creep || [n.creep, 0])[0], 0) }, dsv: { d: [[(s.entry || [0, 0])[1], fin(s.tau, n.tau)]], lin: fin((s.creep || [0, n.creep])[1], 0) } };
      cam.push(...shotKeys(sh)); addCut(E, t0); addBlur(E, t0, t0 + 0.12, n.blur_n, n.blur_span);
      if (n.click) { sfx.push({ t: +(t0 + 0.043).toFixed(3), sound: 'shutter', db: -18 }); sfx.push({ t: +(t0 + 0.14).toFixed(3), sound: 'shutter', db: -15 }); }
    });
    return { layers: [], camera: cam, post: {}, sfx };
  },
};

// ══ context_pullback_board — the hero card pinned on a bigger evidence board (cork + map prints + photos, red strings, notes) ════════════════
GEN.ic_pin = (p, pw, ph) => {                                     // a printed map-pin icon (ring + point), grey-brown on transparent
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 60), cx = pw / 2, r = pw * 0.36;
  x.fillStyle = p.color || '#8E8478'; x.beginPath(); x.arc(cx, r + pw * 0.04, r, 0, TAU); x.fill();
  x.beginPath(); x.moveTo(cx - r * 0.78, r * 1.45); x.lineTo(cx, ph * 0.97); x.lineTo(cx + r * 0.78, r * 1.45); x.closePath(); x.fill();
  x.globalCompositeOperation = 'destination-out'; x.beginPath(); x.arc(cx, r + pw * 0.04, r * 0.42, 0, TAU); x.fill();
  return c;
};
SK.context_pullback_board = {
  family: 'collage', dur: 1.43, inputs: ['card:hero', 'plate:evidence_board', 'text:notes'],
  doc: 'The hero card, still glowing with its neon loop, is suddenly seen pinned at the centre of a big cork evidence board (street-map prints, grey crime photos, sticky notes in marker handwriting, a map-pin icon) with thin red strings radiating from pins to the card; the camera enters pulling back (0.04 s snap, then a slow creep), holds, and ends in an accelerating drift up + zoom-out with motion blur; the neon powers down in the last frames.',
  params: { world: 'board', plate: 'board', plate_w: 1.45, plate_rot: -4, card_rect: [0.3835, 0.293, 0.6165, 0.707], string_color: '#8C2C26', string_px: 2.4,
    pins: [[0.04, 0.05], [0.45, 0.02], [0.66, 0.12], [0.95, 0.07], [0.93, 0.44], [0.67, 0.66], [0.62, 0.85], [0.19, 0.68], [0.15, 0.33], [0.27, 0.42]],
    strings: [[0, 'c'], [1, 'c'], [2, 'c'], [3, 'c'], [4, 'c'], [5, 'c'], [6, 'c'], [7, 'c'], [8, 'c'], [9, 'c'], [8, 7], [3, 5], [0, 9]], card_pin: [0.5, 0.33],
    notes: [{ text: 'who is #5?', at: [0.24, 0.52], rot: -4, size: 52 }, { text: 'Beirut 1963', at: [0.665, 0.77], rot: 2, size: 46 }, { text: 'May 1951', at: [0.9, 0.51], rot: -3, size: 46 }],
    note_color: '#2A2622', pin_icon: [0.5, 0.215], neon: { label: 'the fifth?', card: 'card' }, neon_off: [6.85, 7.03],
    cam: { su: 0.5055, sv: 0.505, zoom: { v: 0.925, d: [[0.08, 0.35], [0.195, 0.04]] }, exit: { t0: 6.4, zoom: -0.125, du: -0.012, dv: -0.13, pow: 2.3 }, blur_from: 6.45 }, card_fill: PAL.crimson, order: 2 },
  example: { skill: 'context_pullback_board', t: 5.633, dur: 1.434 },
  expand(n, E) {
    const t = n.t, t1 = n.t + n.dur, layers = [], im = E.img(n.plate);
    E.endAll(t, 0);
    const pw_ = W * n.plate_w, ph_ = im ? pw_ / im.aspect : pw_ * 0.5625, rot = n.plate_rot * DEG, cr = Math.cos(rot), sr = Math.sin(rot);
    const PXY = (fx, fy) => { const dx = (fx - 0.5) * pw_, dy = (fy - 0.5) * ph_; return [dx * cr - dy * sr, dx * sr + dy * cr]; };
    const [cu0, cv0, cu1, cv1] = n.card_rect, cw = (cu1 - cu0) * W, chh = (cv1 - cv0) * H;
    // the plate is placed so that the card's pin point (plate fractions) sits at the card's top centre
    const pinW = [wx((cu0 + cu1) / 2), wy(cv0) + 0.02 * H], shift = (() => { const p0 = PXY(n.card_pin[0], n.card_pin[1]); return [pinW[0] - p0[0], pinW[1] - p0[1]]; })();
    const P = (fx, fy) => { const q = PXY(fx, fy); return [q[0] + shift[0], q[1] + shift[1]]; };
    layers.push({ id: n.id + '_plate', kind: 'image', src: n.plate, x: shift[0], y: shift[1], w: pw_, rot: n.plate_rot, anchor: [0.5, 0.5], z: 1, dof: false, in: t, out: t1, order: 0, tags: ['plate'] });
    const cardC = [wx((cu0 + cu1) / 2), wy((cv0 + cv1) / 2)], pinC = [pinW[0], pinW[1]];
    n.strings.forEach(([a, b], i) => { const pa = P(n.pins[a][0], n.pins[a][1]), pb = b === 'c' ? [cardC[0] + (H_(i, 4) - 0.5) * cw * 0.5, cardC[1] + (H_(i, 5) - 0.3) * chh * 0.6] : P(n.pins[b][0], n.pins[b][1]);
      layers.push({ id: `${n.id}_str${i}`, kind: 'line', pts: [[0, 0], [pb[0] - pa[0], pb[1] - pa[1]]], x: pa[0], y: pa[1], anchor: [0, 0], stroke: n.string_color, lw: n.string_px, z: 1, dof: false, in: t, out: t1, order: 1.2 + i * 0.001, tags: ['prop'] });
      layers.push({ id: `${n.id}_pin${i}`, kind: 'circle', w: 9, h: 9, x: pa[0], y: pa[1], anchor: [0.5, 0.5], fill: '#3B2E2A', z: 1, dof: false, in: t, out: t1, order: 1.3, tags: ['prop'] }); });
    (n.notes || []).forEach((nt, i) => { const q = P(nt.at[0], nt.at[1]);
      layers.push({ id: `${n.id}_note${i}`, kind: 'text', text: nt.text, font: FONT.hand, weight: 600, size: nt.size, color: n.note_color, align: 'center', anchor: [0.5, 0.5], x: q[0], y: q[1], rot: nt.rot + n.plate_rot, z: 1, dof: false,
        in: t, out: t1, order: 1.5, tags: ['text', 'prop'] }); });
    const wld = world(E, n.world);
    layers.push(mkCard(E, { id: n.id + '_card', world: n.world, rect: n.card_rect, t0: t, out: t1, order: 3, fill: n.card_fill }));
    layers.push({ id: n.id + '_pinicon', kind: 'procedural', gen: 'ic_pin', w: cw * 0.17, h: cw * 0.2, x: wx((cu0 + cu1) / 2) - cw * 0.04, y: wy(cv0) - cw * 0.19, anchor: [0.5, 0.5], z: 1, dof: false, in: t, out: t1, order: 3.5, tags: ['prop'] });
    const nn = n.neon, off = n.neon_off;
    // optional neon keys (look of the label / tube; absent = the pack defaults, as before): label_size label_at label_rot small_ratio font weight tail core glow glow2 core_px glow_px,
    // seed (the loop's hand-drawn wobble: pass the collage neon's seed so the loop keeps its shape across the cut)
    layers.push(mkNeon(E, { id: n.id + '_neon', card: n.card_rect, t0: t - 5, draw: 0.01, label: nn.label, label_t0: t - 5, label_dur: 0.2, label_size: nn.label_size != null ? nn.label_size : 0.19, off: off ? [off] : [], seed: nn.seed != null ? nn.seed : 3, order: 4, in: t, out: t1, flicker: [[t, t + 0.14]],
      loop: nn.loop, label_at: nn.label_at, label_rot: nn.label_rot, small_ratio: nn.small_ratio, font: nn.font, weight: nn.weight, tail: nn.tail,
      core: nn.core, glow: nn.glow, glow2: nn.glow2, core_px: nn.core_px, glow_px: nn.glow_px }));
    // camera: the card is the anchor, held near the centre
    const c = n.cam, ex = c.exit, zoom = Object.assign({}, c.zoom); zoom.x = exitTerm({ t0: ex.t0, amp: ex.zoom, pow: ex.pow }, t1);
    const sh = { t0: t, t1, Q: [(cu0 + cu1) / 2, (cv0 + cv1) / 2], su: c.su, sv: c.sv, zoom, rot: 0, dsu: { x: exitTerm({ t0: ex.t0, amp: ex.du, pow: ex.pow }, t1) }, dsv: { x: exitTerm({ t0: ex.t0, amp: ex.dv, pow: ex.pow }, t1) } };
    addCut(E, t); addBlur(E, c.blur_from, t1, 5, 0.12); addBlur(E, t, t + 0.12, 4, 0.05);
    return { layers, camera: shotKeys(sh), post: {}, sfx: [{ t, sound: 'whoosh_deep', db: -16 }, { t: ex.t0 - 0.05, sound: 'riser', db: -22 }] };
  },
};

// ══ neon_network_board (study: network_board) — a ring (or tree) of portraits joined by red neon connectors drawn outward ═════════════════
SK.neon_network_board = {
  family: 'collage', dur: 2.9, inputs: ['card:top', 'photos:4', 'plate:paper'],
  doc: 'Network board on rust-brown grunge paper: a crimson silhouette node and four portrait nodes (grayscale mugshot-style, paper rim, soft shadow, optional blurred faces) joined by thin red NEON connectors (core #BC000C, glow #FF1020) that draw outward from the silhouette over ~1 s with a slight flicker. layout "ring" = five equals round a centre (nobody is the boss: a spy ring), layout "tree" = the org chart (boss on top, drops to every photo).',
  params: { world: 'ring', paper: 'rust', paper_scale: 1.25, layout: 'ring', draw_t0: 0.27, draw_dur: 1.0, line_px: 6, glow_px: 20, core: PAL.red_neon, glow: PAL.red_glow, labels: true, label_color: '#B4A79C', label_size: 22,
    nodes: [], edges: [], card_fill: '#64111B', cam: { zoom: { v: 1, d: [[0.1, 0.25]] }, su: 0.5, sv: 0.5 }, shadow: true, order: 1 },
  example: { skill: 'neon_network_board', t: 7.067, dur: 2.93, nodes: [] },
  expand(n, E) {
    const t = n.t, t1 = n.t + n.dur, layers = [], wld = world(E, n.world), im = E.img(n.paper);
    E.endAll(t, 0);
    const pw_ = W * n.paper_scale, ph_ = im ? pw_ / im.aspect : pw_ * 0.5625;
    layers.push(im ? { id: n.id + '_paper', kind: 'image', src: n.paper, x: 0, y: 0, w: pw_, anchor: [0.5, 0.5], z: 1, dof: false, in: t, out: t1, order: 0, tags: ['plate'] }
      : { id: n.id + '_paper', kind: 'procedural', gen: 'ic_page', color: PAL.rust, w: pw_, h: ph_, x: 0, y: 0, anchor: [0.5, 0.5], z: 1, dof: false, opaque: true, in: t, out: t1, order: 0, tags: ['plate'] });
    const items = {};
    n.nodes.forEach((nd, i) => { const r = nd.rect, id = `${n.id}_n${i}`; items[nd.id || id] = { rect: r, c: ctr(r), kind: nd.kind || 'photo' };
      if ((nd.kind || 'photo') === 'card') layers.push(mkCard(E, { id, world: n.world, rect: r, t0: t, out: t1, order: 3, fill: nd.fill || n.card_fill, fill_lo: nd.fill_lo || '#4A0C13', sil: nd.sil, bust: nd.bust, shadow: true, rot: nd.rot || 0, glow_in_a: 0.05 }));
      else layers.push({ id, kind: 'image', src: nd.photo, x: wx((r[0] + r[2]) / 2), y: wy((r[1] + r[3]) / 2), w: (r[2] - r[0]) * W, h: (r[3] - r[1]) * H, rot: nd.rot || 0, anchor: [0.5, 0.5], z: 1, dof: false, in: t, out: t1, order: 3,
        shadow: n.shadow ? { blur: 7, dx: 0, dy: 5, alpha: 0.5 } : undefined, border: nd.border === false ? undefined : { px: 6, color: '#CFC9C2', radius: 0 }, tags: ['card', 'node'], filter: nd.filter, keys: nd.keys });
      if (n.labels && nd.label) layers.push({ id: id + '_lab', kind: 'text', text: nd.label, font: FONT.type, weight: 400, size: n.label_size, color: n.label_color, align: 'center', anchor: [0.5, 0], x: wx((r[0] + r[2]) / 2), y: wy(r[3]) + 16, tracking: 3, z: 1, dof: false, in: t, out: t1, order: 3, tags: ['text'],
        reveal: { mode: 'letter_fade', t0: t + n.draw_t0 + n.draw_dur, per: 0.03, dur: 0.1 } }); });
    Object.assign(wld.items, items);
    // connectors: polylines between node borders, each with its own start offset; trim-path draw-on from the first point
    const edgeLines = n.edges.map((e, i) => { const A = items[e.a], B = items[e.b]; if (!A || !B) return null;
      let pts; if (e.pts) pts = e.pts.map(q => [wx(q[0]), wy(q[1])]);
      else { const a = A.c, b = B.c, d = [b[0] - a[0], b[1] - a[1]], ang = Math.atan2(d[1] * H, d[0] * W), clipA = rectEdge(A.rect, ang, 0.012), clipB = rectEdge(B.rect, ang + Math.PI, 0.012); pts = [clipA, clipB].map(q => [wx(q[0]), wy(q[1])]); }
      return { pts, t0: t + n.draw_t0 + fin(e.at, 0), dur: fin(e.dur, n.draw_dur * 0.5) }; }).filter(Boolean);
    const sty = { core: n.core, glow: n.glow, glow2: n.glow, glow_px: n.glow_px, core_px: n.line_px, hot: '#FF8088' };
    const tEnd = Math.max(...edgeLines.map(l => l.t0 + l.dur), t);
    const def = { key: tt => edgeLines.map(l => Math.round(ease('outCubic', sg(tt, l.t0, l.t0 + l.dur)) * 50)).join(',') + '|' + (Math.floor(tt * 12) % 7 === 3 && tt < tEnd + 0.2 ? 1 : 0),
      draw(x, w_, h_, k, tt) { const fl = Math.floor(tt * 12 + 1e-6); x.translate(w_ / 2, h_ / 2);
        edgeLines.forEach((l, i) => { const p = ease('outCubic', sg(tt, l.t0, l.t0 + l.dur)); if (p <= 0.002) return; const a = p < 1 ? (H_(fl + i * 3, 9) < 0.12 ? 0.7 : 1) : 1;
          neonPoly(x, k, partPoly(l.pts, 0, p), a, sty); }); } };
    layers.push(dynLayer(E, { id: n.id + '_wires', x: 0, y: 0, w: W * 1.1, h: H * 1.1, in: t, out: t1, order: 2, tags: ['fx'], cw: 2200 }, def));
    const c = n.cam, sh = { t0: t, t1, Q: [0.5, 0.5], su: c.su, sv: c.sv, zoom: c.zoom, rot: 0 };
    addCut(E, t); addBlur(E, t, t + 0.2, 3, 0.05);
    const sfx = [{ t: t + n.draw_t0, sound: 'glitch', db: -22 }, { t: t + n.draw_t0 + 0.2, sound: 'scan', db: -24 }];
    return { layers, camera: shotKeys(sh), post: {}, sfx };
  },
};
// the point where a ray from a rect's centre in direction `ang` (px-space angle) leaves the rect (+gap, frame fractions)
function rectEdge(r, ang, gap) {
  const cx = (r[0] + r[2]) / 2, cy = (r[1] + r[3]) / 2, hw = (r[2] - r[0]) / 2, hh = (r[3] - r[1]) / 2, dx = Math.cos(ang), dy = Math.sin(ang);
  const tx = dx !== 0 ? (hw * W) / Math.abs(dx) : 1e9, ty = dy !== 0 ? (hh * H) / Math.abs(dy) : 1e9, d = Math.min(tx, ty) + gap * W;
  return [cx + dx * d / W, cy + dy * d / H];
}

// ══ faceless_blur_portrait ══════════════════════════════════════════════════════════════════════════════════════════════════════════════
GEN.ic_faceless = (p, pw, ph) => {                                 // a portrait whose face oval is smeared into a soft grey blur (hair and clothes stay sharp)
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, 300), im = IMGOF(p.photo);
  if (im) coverDraw(x, im, 0, 0, pw, ph, p.focus); else { x.fillStyle = '#777'; x.fillRect(0, 0, pw, ph); }
  const f = p.face || [0.5, 0.45, 0.17, 0.2];                      // oval centre u, v and radii (fractions of the width / height)
  const b = canvas(pw, ph), bx = b.getContext('2d'); bx.filter = `blur(${fin(p.blur_px, 26) * k}px)`; bx.drawImage(c, 0, 0); bx.filter = 'none';
  bx.globalCompositeOperation = 'destination-in'; const g = bx.createRadialGradient(pw * f[0], ph * f[1], 0, pw * f[0], ph * f[1], pw * f[2] * 1.15);
  g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(0.7, 'rgba(0,0,0,1)'); g.addColorStop(1, 'rgba(0,0,0,0)');
  bx.save(); bx.translate(pw * f[0], ph * f[1]); bx.scale(1, f[3] / f[2] * pw / ph); bx.translate(-pw * f[0], -ph * f[1]); bx.fillStyle = g; bx.fillRect(0, 0, pw, ph * 3); bx.restore();
  x.drawImage(b, 0, 0); return c;
};
SK.faceless_blur_portrait = {
  family: 'person', dur: 3, inputs: ['photo'],
  doc: 'A mugshot-style grayscale portrait whose face oval is smeared into a smooth grey blur (gaussian 26 px at 1080p, feathered 12 px) while hair and clothes stay sharp: unidentified or protected members; legally safer for private individuals. Never for documented people whose face is the point.',
  params: { photo: '', rect: [0.25, 0.53, 0.41, 0.82], face: [0.5, 0.46, 0.17, 0.21], blur_px: 26, rot: 0, shadow: true, focus: [0.5, 0.5] },
  example: { skill: 'faceless_blur_portrait', t: 7.067, photo: 'portrait' },
  expand(n, E) {
    const r = n.rect;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'ic_faceless', photo: n.photo, focus: n.focus, face: n.face, blur_px: n.blur_px, x: wx((r[0] + r[2]) / 2), y: wy((r[1] + r[3]) / 2), w: (r[2] - r[0]) * W, h: (r[3] - r[1]) * H,
      anchor: [0.5, 0.5], rot: n.rot, z: 1, dof: false, opaque: true, in: n.t, out: n.out == null ? Infinity : n.out, order: 3, tags: ['card', 'node'], shadow: n.shadow ? { blur: 7, dx: 0, dy: 5, alpha: 0.5 } : undefined }], camera: [], post: {}, sfx: [] };
  },
};

// ══ scramble_decode_title (study: decode_text_field) + difference_blend_title ═══════════════════════════════════════════════════════════
SK.scramble_decode_title = {
  family: 'text', dur: 1.07, inputs: ['text:title'],
  doc: 'A full-width line of random glyphs (letters, digits, symbols, ~20 changes/s) flickers in faint grey, grows stronger and locks letter by letter, roughly left to right, into one huge Anton title (cap 21 % of the height) drawn in DIFFERENCE blend: pale cyan over brown paper, bright cyan where it crosses a red neon line, white over black. Drawn after every scene layer and the vignette, before scanlines and grain.',
  params: { text: 'THE FIFTH MAN', font: FONT.title, weight: 400, cap: 0.21, x0: 0.10, x1: 0.90, top: 0.40, fps: 20, lock0: 0.6, lock1: 1.07, pre: 0.4, blend: 'difference', color: '#FFFFFF', jitter: 0.12, seed: 3,
    charset: 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789*+:/<>[]()-.', tracking: 0.0 },
  example: { skill: 'scramble_decode_title', t: 8.4, text: 'THE MASTERMIND' },
  expand(n, E) {
    R(E).titles.push({ text: n.text, font: n.font, weight: n.weight, cap: n.cap, x0: n.x0, x1: n.x1, top: n.top, fps: n.fps, t0: n.t, tl0: n.t + n.lock0, tl1: n.t + n.lock1, pre: n.pre, blend: n.blend,
      color: n.color, jitter: n.jitter, seed: n.seed, charset: n.charset, tracking: n.tracking });
    return { layers: [], camera: [], post: {}, sfx: [{ t: n.t + 0.4, sound: 'glitch', db: -22 }, { t: n.t + n.lock1 - 0.27, sound: 'impact', db: -9 }, { t: n.t + n.lock1 - 0.27, sound: 'boom_tail', db: -16 }] };
  },
};
SK.difference_blend_title = {
  family: 'text', dur: 1.1, inputs: ['text:title'],
  doc: 'A huge white title that inverts whatever is behind it (globalCompositeOperation difference): pale cyan over brown paper, bright cyan across red neon, white over black — readable over any busy collage and forensic-looking. Appears at once (no scramble).',
  params: { text: 'THE END', font: FONT.title, weight: 400, cap: 0.21, x0: 0.10, x1: 0.90, top: 0.40, blend: 'difference', color: '#FFFFFF', tracking: 0.0 },
  example: { skill: 'difference_blend_title', t: 9.0, text: 'THE END' },
  expand(n, E) {
    R(E).titles.push({ text: n.text, font: n.font, weight: n.weight, cap: n.cap, x0: n.x0, x1: n.x1, top: n.top, fps: 20, t0: n.t, tl0: n.t, tl1: n.t, pre: 0, blend: n.blend, color: n.color, jitter: 0, seed: 1, tracking: n.tracking });
    return { layers: [], camera: [], post: {}, sfx: [{ t: n.t, sound: 'impact', db: -10 }] };
  },
};

// ══ vignette_close ══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
SK.vignette_close = {
  family: 'grade', dur: 0.7, inputs: ['composition'],
  doc: 'As the title locks, a dark vignette closes in from the corners to near-black (inner radius 0.70 → 0.42 of the half-diagonal over 0.7 s, in-out) and the outer photos dim to ~25 %, leaving only the title, the silhouette and the inner photos lit.',
  params: { r_from: 0.7, r_to: 0.42, soft: 0.35, a: 1, dim: [], dim_to: 0.25, ease: 'smooth' },
  example: { skill: 'vignette_close', t: 9.0, dur: 0.7 },
  expand(n, E) {
    const r = R(E), t0 = n.t, t1 = n.t + n.dur;
    if (!r.vig.length || r.vig[r.vig.length - 1].t < t0 - 1e-6) r.vig.push({ t: t0 - 1e-3, a: 0, r: n.r_from, soft: n.soft });
    r.vig.push({ t: t1, a: n.a, r: n.r_to, soft: n.soft, ease: n.ease });
    for (const id of n.dim || []) for (const L of E.find(id)) E.ramp(L, 'bright', t0, t1, n.dim_to, n.ease);
    return { layers: [], camera: [], post: {}, sfx: [{ t: t0 + 0.3, sound: 'boom_tail', db: -20 }] };
  },
};

// ══ whip_blur_exit (study: whip_blur_cut) ═══════════════════════════════════════════════════════════════════════════════════════════════
SK.whip_blur_exit = {
  family: 'transition', dur: 0.48, inputs: ['shot_out'],
  doc: 'The last ~0.45 s of a shot: sub-pose motion blur grows with the camera exit ramp (the move itself comes from camera_decay_ramp.exit) and a directional smear (up / sideways) peaks on the last frames before the hard cut; a rising whoosh peaks one frame before the cut.',
  params: { n: 5, span: 0.12, dir: [0, 0], smear_px: 0, smear_from: 0.15, sound: 'riser' },
  example: { skill: 'whip_blur_exit', t: 5.15, dur: 0.48 },
  expand(n, E) {
    const r = R(E), t0 = n.t, t1 = n.t + n.dur; addBlur(E, t0, t1, n.n, n.span);
    if (n.smear_px > 0) r.fx.push({ k0: Math.round((t1 - n.smear_from) * OFPS), k1: Math.round(t1 * OFPS), dir: n.dir, px: n.smear_px });
    return { layers: [], camera: [], post: {}, sfx: [{ t: t1 - 0.05, sound: n.sound, db: -16 }] };
  },
};

// ══ r10 (case-file teaser, study r10) — added 2026-10-15 evening by the finishing builder; NEW ids only, nothing above changed ═══════════
// case_folder_title · photo_pull_from_folder · paint_bleed (study ink_spread_tint, paint variant) · red_dot_stamp · typed_fact_lines
// (study wiki_paragraph_type + casefile_typewriter_title) · desktop_windows_media. The art (folder halves, duotone photo, paint time map,
// desktop windows) is baked in Python (replicas/r10_depository/src/prep_r10*.py); these skills place and animate it on the WAD clock.
const rectW = r => ({ x: wx((r[0] + r[2]) / 2), y: wy((r[1] + r[3]) / 2), w: (r[2] - r[0]) * W, h: (r[3] - r[1]) * H });
const motionKeys = (keys, base) => Object.assign({}, base || {}, keys || {});

SK.case_folder_title = {
  family: 'intro', dur: 1.0, inputs: ['image:folder_front', 'image:folder_back'],
  doc: 'A manila case folder rises tilted from the bottom-left of the table and settles centred (ease-out cubic, stepped by the clock): the FRONT panel carries the printed series label (VOL-1 / SECRET CASE / place, year) and a finger notch, the BACK holds loose-leaf sheets that stick out above and to the right. Front and back are separate images so photo_pull_from_folder can pull a picture out between them; optional sink (the folder drops while the evidence comes out).',
  params: { front: 'folder_front', back: 'folder_back', rect: [0.24, 0.17, 0.74, 0.87], back_geom: [0, -0.0794, 1.0833, 1.1058], from: [-0.26, 0.92], tilt_from: 4, rise: 0.95,
    ease: 'outCubic', sink: null, order: 2, order_front: 4, shadow: true },
  example: { skill: 'case_folder_title', t: 0.16, front: 'folder_front', back: 'folder_back' },
  expand(n, E) {
    const R_ = rectW(n.rect), g = n.back_geom, t0 = n.t, t1 = n.t + n.rise, out = n.out == null ? Infinity : n.out;
    const keys = { dx: [[t0, n.from[0] * W], [t1, 0, n.ease]], dy: [[t0, n.from[1] * H], [t1, 0, n.ease]], rot: [[t0, n.tilt_from], [t1, 0, n.ease]] };
    if (n.sink) { const s = n.sink; keys.dy.push([s.t0, 0], [s.t0 + fin(s.dur, 0.6), fin(s.dv, 0.15) * H, s.ease || 'smooth']); }
    const bw = g[2] * R_.w, bh = g[3] * R_.h, ax = (0.5 - g[0]) / g[2], ay = (0.5 - g[1]) / g[3];     // both halves pivot on the front's centre
    const back = { id: n.id + '_back', kind: 'image', src: n.back, x: R_.x, y: R_.y, w: bw, h: bh, anchor: [ax, ay], z: 1, dof: false, in: t0, out, order: n.order, keys: clone(keys), tags: ['card', 'folder'] };
    const front = { id: n.id + '_front', kind: 'image', src: n.front, x: R_.x, y: R_.y, w: R_.w, h: R_.h, anchor: [0.5, 0.5], z: 1, dof: false, in: t0, out, order: n.order_front, keys: clone(keys),
      shadow: n.shadow ? { blur: 10, dx: 0, dy: 6, alpha: 0.35 } : undefined, tags: ['card', 'folder'] };
    return { layers: [back, front], camera: [], post: {}, sfx: [{ t: t0 + 0.05, sound: 'paper_whoosh', db: -18 }] };
  },
};

SK.photo_pull_from_folder = {
  family: 'photo', dur: 0.6, inputs: ['photo', 'image:tape'],
  doc: 'The evidence photo (pre-toned, e.g. a pink-maroon duotone) is pulled straight up out of the folder pocket — it sits between the folder back and the front panel (order between case_folder_title\'s halves), so the front hides its lower part — with a translucent tape strip on its top edge. rect = where it ends, from_dv = how far below it starts (frame heights).',
  params: { photo: 'photo', rect: [0.255, -0.265, 0.724, 0.255], from_dv: 0.435, ease: 'outCubic', tape: 'tape', tape_at: [0.55, 0.0], tape_w: 0.16, tape_rot: -20, order: 3, order_tape: 3.6, shadow: true },
  example: { skill: 'photo_pull_from_folder', t: 1.85, dur: 0.6, photo: 'photo' },
  expand(n, E) {
    const R_ = rectW(n.rect), t0 = n.t, t1 = n.t + n.dur, out = n.out == null ? Infinity : n.out;
    const keys = { dy: [[t0, n.from_dv * H], [t1, 0, n.ease]] };
    const L = [{ id: n.id, kind: 'image', src: n.photo, x: R_.x, y: R_.y, w: R_.w, h: R_.h, anchor: [0.5, 0.5], z: 1, dof: false, in: t0, out, order: n.order, keys: clone(keys),
      shadow: n.shadow ? { blur: 8, dx: 0, dy: 4, alpha: 0.45 } : undefined, tags: ['card', 'photo'] }];
    if (n.tape) { const im = E.img(n.tape), tw = n.tape_w * W, th = im ? tw / im.aspect : tw * 0.23;
      L.push({ id: n.id + '_tape', kind: 'image', src: n.tape, x: R_.x - R_.w / 2 + n.tape_at[0] * R_.w, y: R_.y - R_.h / 2 + n.tape_at[1] * R_.h, w: tw, h: th, rot: n.tape_rot, anchor: [0.5, 0.5],
        z: 1, dof: false, in: t0, out, order: n.order_tape, keys: clone(keys), tags: ['prop'] }); }
    world(E, n.world || 'doc').items[n.id] = { rect: n.rect.slice(), c: ctr(n.rect) };
    return { layers: L, camera: [], post: {}, sfx: [{ t: t0, sound: 'paper_whoosh', db: -16 }] };
  },
};

// paint_bleed: a baked TIME MAP (R = when the pixel is painted 1..255, 0 = never; G = paint density) revealed by a threshold that sweeps 0 → 1;
// the dyn canvas is redrawn only when the stepped progress changes (one getImageData of the map at the first draw, cached)
const PAINT = {};
function paintData(id) {
  if (PAINT[id]) return PAINT[id];
  const im = IMGOF(id); if (!im) return null;
  const c = canvas(im.naturalWidth || im.width, im.naturalHeight || im.height), x = c.getContext('2d'); x.drawImage(im, 0, 0);
  const d = x.getImageData(0, 0, c.width, c.height).data, n = c.width * c.height, T = new Uint8Array(n), G = new Uint8Array(n);
  for (let i = 0; i < n; i++) { T[i] = d[i * 4]; G[i] = d[i * 4 + 1]; }
  const out = canvas(c.width, c.height);
  return (PAINT[id] = { w: c.width, h: c.height, T, G, out, img: out.getContext('2d').createImageData(c.width, c.height) });
}
SK.paint_bleed = {
  family: 'paint', dur: 1.12, inputs: ['image:time_map'],
  doc: 'Red paint (study ink_spread_tint, paint variant) runs down a photo in thin drips, blooms in patches, merges into a dry-brush swatch and keeps running past the photo\'s bottom edge — driven by a baked time map (R = when, G = density) so any shape can be authored in Python; drawn in multiply so the picture stays visible through it. rect = the map\'s world rect (frame fractions), keys = the same motion keys as the photo it sits on.',
  params: { map: 'paint_map', rect: [0.255, -0.265, 0.724, 0.489], color: '#AF0005', alpha: 1, blend: 'multiply', ease: 'linear', soft: 0.035, steps: 160, keys: {}, order: 5 },
  example: { skill: 'paint_bleed', t: 2.48, dur: 1.12, map: 'paint_map' },
  expand(n, E) {
    const R_ = rectW(n.rect), t0 = n.t, t1 = n.t + n.dur, out = n.out == null ? Infinity : n.out, col = rgb(n.color), soft = Math.max(1e-3, n.soft), steps = Math.max(8, n.steps | 0);
    const prog = t => ease(n.ease, sg(t, t0, t1));
    const def = { cw: 1400,
      key: t => Math.round(prog(t) * steps),
      draw(x, w, h, k, t) {
        const P_ = paintData(n.map), p = Math.round(prog(t) * steps) / steps; if (!P_ || p <= 0) return;
        const a = P_.img.data, T = P_.T, G = P_.G, N = P_.w * P_.h, cr = col[0], cg = col[1], cb = col[2], p254 = p * 254 + 1;
        for (let i = 0; i < N; i++) { const tv = T[i]; let al = 0;
          if (tv > 0 && tv <= p254) { const f = (p254 - tv) / (soft * 254); al = (f >= 1 ? 1 : f * f * (3 - 2 * f)) * G[i] / 255; }
          const j = i * 4; a[j] = cr; a[j + 1] = cg; a[j + 2] = cb; a[j + 3] = al * 255; }
        P_.out.getContext('2d').putImageData(P_.img, 0, 0);
        x.globalAlpha = cl(n.alpha); x.drawImage(P_.out, 0, 0, w, h); x.globalAlpha = 1;
      } };
    const L = dynLayer(E, { id: n.id, x: R_.x, y: R_.y, w: R_.w, h: R_.h, anchor: [0.5, 0.5], in: t0, out, order: n.order, blend: n.blend, keys: clone(n.keys || {}), tags: ['fx', 'paint'] }, def);
    return { layers: [L], camera: [], post: {}, sfx: [{ t: t0, sound: 'paper_whoosh', db: -20 }] };
  },
};

SK.red_dot_stamp = {
  family: 'annotation', dur: 0.25, inputs: [],
  doc: 'A dark-red solid dot pops onto the evidence (on its corner like a seal, or ON the detail it marks) with a small overshoot, drawn in multiply so the picture under it still shows.',
  params: { at: [0.82, 0.3], r: 0.06, color: '#460003', alpha: 0.82, blend: 'multiply', pop: 0.25, overshoot: 0.06, from: 0.23, keys: {}, order: 6 },
  example: { skill: 'red_dot_stamp', t: 2.96, at: [0.5, 0.4] },
  expand(n, E) {
    const d = 2 * n.r * H, t0 = n.t, out = n.out == null ? Infinity : n.out;
    const keys = Object.assign(clone(n.keys || {}), { scale: [[t0, n.from], [t0 + n.pop * 0.68, 1 + n.overshoot, 'outCubic'], [t0 + n.pop, 1, 'smooth']] });
    return { layers: [{ id: n.id, kind: 'circle', x: wx(n.at[0]), y: wy(n.at[1]), w: d, h: d, anchor: [0.5, 0.5], fill: n.color, op: n.alpha, blend: n.blend, z: 1, dof: false, in: t0, out, order: n.order, keys, tags: ['fx'] }],
      camera: [], post: {}, sfx: [{ t: t0, sound: 'stamp', db: -16 }] };
  },
};

// typed_fact_lines: typewriter lines, one after another (each from its final start x: left / centre / right aligned), the next `soft`
// letters arriving at half and quarter strength, drop shadow + optional glow; a dyn canvas redrawn once per typed letter
SK.typed_fact_lines = {
  family: 'text', dur: 2.0, inputs: ['text:lines'],
  doc: 'Facts are typed, never animated: typewriter lines (Courier Prime) type one after another at cps letters per second, each from its final aligned start x (centre-aligned fact blocks keep their shape), the next two letters arrive soft, with a dark drop shadow; with `glow` + red it is the event caption over footage. Anchor `at` = the block\'s top-left / top-centre / top-right (frame fractions), `keys` = the motion of the picture it sits on.',
  params: { lines: [], at: [0.5, 0.5], align: 'left', font: 'Courier Prime', weight: 400, size: 30, lh: 1.25, color: '#E3DADC', cps: 30, gap: 0.04, soft: 2, tracking: 0,
    shadow: { color: 'rgba(0,0,0,0.6)', blur: 2, dx: 2, dy: 2 }, glow: null, blur: 0, alpha: 1, keys: {}, order: 7, blend: null },
  example: { skill: 'typed_fact_lines', t: 4.16, lines: ['Seven floors, at 411 Elm Street.'], align: 'center', at: [0.75, 0.7] },
  expand(n, E) {
    const lines = (Array.isArray(n.lines) ? n.lines : String(n.lines || '').split('\n')).map(String), out = n.out == null ? Infinity : n.out;
    const fontStr = `${n.weight} ${n.size}px "${n.font}"`, m = mctx(); m.font = fontStr; m.letterSpacing = `${n.tracking * n.size}px`;
    const widths = lines.map(s => m.measureText(s).width), maxW = Math.max(1, ...widths), lhp = n.size * n.lh;
    const pad = Math.ceil(n.size * 0.6 + (n.glow ? fin(n.glow.px, 3) * 4 : 0) + fin(n.blur, 0) * 3 + 6), cw = maxW + 2 * pad, ch = lines.length * lhp + 2 * pad;
    const starts = []; let acc = n.t; lines.forEach((s, i) => { starts.push(acc); acc += s.length / n.cps + n.gap; });
    const nAt = (i, t) => Math.max(0, Math.min(lines[i].length + n.soft, Math.floor((t - starts[i]) * n.cps + 1e-6)));
    const def = {
      key: t => lines.map((_, i) => nAt(i, t)).join(','),
      draw(x, w, h, k, t) {
        x.font = fontStr; x.letterSpacing = `${n.tracking * n.size}px`; x.textBaseline = 'alphabetic';
        if (n.blur) x.filter = `blur(${(n.blur * k).toFixed(2)}px)`;
        lines.forEach((s, i) => { const nn = nAt(i, t); if (nn <= 0) return;
          const X0 = n.align === 'center' ? pad + (maxW - widths[i]) / 2 : n.align === 'right' ? pad + maxW - widths[i] : pad, Y = pad + n.size * 0.95 + i * lhp;
          for (let j = 0; j < Math.min(s.length, nn); j++) { const soft = nn - j <= n.soft ? (nn - j === 1 ? 0.3 : 0.6) : 1; if (s[j] === ' ') continue;
            const xx = X0 + x.measureText(s.slice(0, j)).width;
            x.globalAlpha = cl(n.alpha * soft);
            if (n.glow) { x.shadowColor = n.glow.color; x.shadowBlur = fin(n.glow.px, 3) * 2 * k; x.shadowOffsetX = 0; x.shadowOffsetY = 0; x.fillStyle = n.color; x.fillText(s[j], xx, Y); }
            if (n.shadow) { x.shadowColor = n.shadow.color; x.shadowBlur = fin(n.shadow.blur, 2) * k; x.shadowOffsetX = fin(n.shadow.dx, 2) * k; x.shadowOffsetY = fin(n.shadow.dy, 2) * k; }
            x.fillStyle = n.color; x.fillText(s[j], xx, Y);
            x.shadowColor = 'rgba(0,0,0,0)'; x.shadowBlur = 0; x.shadowOffsetX = 0; x.shadowOffsetY = 0; } });
        x.globalAlpha = 1; x.filter = 'none';
      } };
    const ax = n.align === 'center' ? 0.5 : n.align === 'right' ? 1 : 0;
    const L = dynLayer(E, { id: n.id, x: wx(n.at[0]) + (ax === 0 ? -pad : ax === 1 ? pad : 0), y: wy(n.at[1]) - pad, w: cw, h: ch,
      anchor: [ax, 0], in: n.t, out, order: n.order, blend: n.blend || undefined, keys: clone(n.keys || {}), tags: ['text'] }, def);
    const sfx = []; lines.forEach((s, i) => { for (let j = 0; j < s.length; j += 3) if (s[j] !== ' ') sfx.push({ t: +(starts[i] + j / n.cps).toFixed(3), sound: 'typing', db: -24 }); });
    return { layers: [L], camera: [], post: {}, sfx: sfx.slice(0, 60) };
  },
};

SK.desktop_windows_media = {
  family: 'footage', dur: 3.5, inputs: ['image:desktop_plate', 'image:player', 'photo:main', 'image:front_windows'],
  doc: 'Footage enters inside a period frame: an early-2000s desktop (blue gradient wallpaper, cascaded media-player and dialog windows with pictures in them — baked art, generic chrome, no logos) with the main player in the centre; windows listed in `front` sit IN FRONT of the player (a caption typed on the main picture hides behind them). Cameras come from camera_decay_ramp / raw keys (arrive moving at 1.3x, punch in, travel into the player).',
  params: { plate: 'desk_back', plate_rect: [-0.075, -0.075, 1.075, 1.075], player: 'desk_player', player_rect: [0.275, 0.095, 0.680, 0.835], picture: 'desk_main',
    display: [0.297, 0.170, 0.658, 0.700], front: [], order: 10, shadow: true },
  example: { skill: 'desktop_windows_media', t: 6.52, dur: 3.48 },
  expand(n, E) {
    const t0 = n.t, out = n.out == null ? n.t + n.dur : n.out, L = [], o = n.order, pr = rectW(n.plate_rect), pl = rectW(n.player_rect), dp = rectW(n.display);
    L.push({ id: n.id + '_plate', kind: 'image', src: n.plate, x: pr.x, y: pr.y, w: pr.w, h: pr.h, anchor: [0.5, 0.5], z: 1, dof: false, opaque: true, in: t0, out, order: o, tags: ['plate'] });
    L.push({ id: n.id + '_player', kind: 'image', src: n.player, x: pl.x, y: pl.y, w: pl.w, h: pl.h, anchor: [0.5, 0.5], z: 1, dof: false, in: t0, out, order: o + 1,
      shadow: n.shadow ? { blur: 16, dx: 6, dy: 10, alpha: 0.45 } : undefined, tags: ['card'] });
    L.push({ id: n.id + '_pic', kind: 'image', src: n.picture, x: dp.x, y: dp.y, w: dp.w, h: dp.h, anchor: [0.5, 0.5], z: 1, dof: false, in: t0, out, order: o + 2, tags: ['photo'] });
    (n.front || []).forEach((f, i) => { const r = rectW(f.rect);
      L.push({ id: `${n.id}_front${i}`, kind: 'image', src: f.img, x: r.x, y: r.y, w: r.w, h: r.h, anchor: [0.5, 0.5], z: 1, dof: false, in: t0, out, order: o + 4 + i * 0.01, tags: ['card'] }); });
    world(E, n.world || 'desk').items[n.id + '_pic'] = { rect: n.display.slice(), c: ctr(n.display) };
    return { layers: L, camera: [], post: {}, sfx: [{ t: t0, sound: 'whoosh_deep', db: -18 }] };
  },
};
})();
