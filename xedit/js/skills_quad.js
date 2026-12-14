// xedit/js/skills_quad.js — QUAD / BLUEPRINT: the 2x2 split-screen pack (heyharzz / Pointshift reference, replicated on North Korea) + the same style FULL-SCREEN.
// 2026-10-15 (builder 3): bp_* skills = the composable stage (bp_stage: several worlds - blueprint BP, relief map MAP - composited full-frame; bp_reveal circle iris / wipe; bp_camera with pinned zoom;
// bp_hero / bp_plant / bp_arch flat-vector heroes, bp_clip real footage from sprite sheets, bp_map kit maps, bp_cards ...). Film: replicas/q23_chernobyl; library family: library/blueprint.json (LOG_blueprint.md).
// Parts: js/q00_core … q99_end (assembled by tools/assemble.py in replicas/q23_chernobyl/tools). Every bp_* time is relative to the node's t.
//
// Four DIFFERENT animations play side by side in thin-gapped panels (blueprint landmark · grey relief map with tags + zoom-out ·
// dark relief map with one country highlighted + photo inset · blueprint icon row + card stack), one identity: ultramarine
// blueprint ground, gold tags, white Montserrat numbers, Oswald captions. Spec: frontier_refs/xedit/refs2/BRIEF_heyharzz.md.
//
// How it works (pattern of skills_intel_c "ic_dyn"): the pack owns ONE full-frame 1920x1080 dynamic canvas (procedural layer, gen
// "quad_stage", redrawn in XC.HOOK.pre — every frame a pure function of t). Each skill's expand() only registers "ops" (little draw
// closures with a time window) on a panel; the stage draws panel by panel (clip + translate + scale: a panel is designed in a
// 960x540 space, so the same code fills a 955x535 grid cell or the whole 1920x1080 frame). Panel cameras are keyed (blueprint:
// x, y, zoom; map: lon, lat, zoom level) and ops live either in "world" space (move with the camera) or in "screen" space.
// Motion blur: when anything moves fast the stage averages k sub-draws across a 1/60 s shutter (spec shutter: 1).
//
// Spec extras (all optional; a spec without them just has no QUAD nodes): S.fonts {QDAnton, QDOswald, QDMontBlack, QDMontXB: data-URI};
// S.quad {assets: {id: data-URI} (photos, relief/mask maps), maps: {level: {z, size, proj{x0, y0}, bbox}}, geo: {nk rings, dmz polyline, cities}}.
// Skills (family "quad"): quad_grid (layout grid | single) · panel_camera · blueprint_ground · blueprint_landmark · waffle_fill · dimension_line ·
//   count_up_number · relief_map_tags · highlight_country_map · photo_inset_leader · photo_card_zoom · panel_wash · icon_row_reveal · card_stack.
// Spec switches: "packs": ["quad"], "shutter": 1, "motion_blur": false (the stage does its own shutter), "quad_blur": false (turn that off).
// Data + builders: frontier_refs/xedit/replicas/q21_quad (tools/mkmaps.py relief + masks, tools/build_spec.py the North Korea specs, LOG.md).
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, HOOK = XC.HOOK, EASE = XC.EASE;
const { cl, mix, sg, fin, kv, normKeys } = U;
const TAU = Math.PI * 2, DEG = Math.PI / 180;
const clone = o => (o === undefined ? undefined : JSON.parse(JSON.stringify(o)));
const ease = (n, x) => U.ease(n, x);
const sstep = x => { x = cl(x); return x * x * (3 - 2 * x); };
const smoother = x => { x = cl(x); return x * x * x * (x * (x * 6 - 15) + 10); };
const bell = x => Math.sin(Math.PI * cl(x));
const lerpA = (a, b, p) => a.map((v, i) => v + (b[i] - v) * p);
const hexRgb = h => { h = String(h).replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join(''); return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16) || 0); };
const rgbHex = c => '#' + c.map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('');
const shadeHex = (h, k) => rgbHex(hexRgb(h).map(v => k >= 0 ? v + (255 - v) * k : v * (1 + k)));       // k > 0 lighter, k < 0 darker

// ── tokens (sampled from the reference) ─────────────────────────────────────────────────────────────────────────────
const T = {
  bg0: '#1F1B9A', bg1: '#0F0C4A', grid: '#6F7BFF', gold: '#DDB03E', goldHi: '#EDC655', goldLo: '#C69A2A', goldRim: '#8F6A12',
  teal: '#31A2AD', tealHi: '#58C4CE', white: '#EEEFF4', ink: '#22247C', navy: '#0F1033', lav: '#D9DCEC', lav2: '#AEB4D0', lav3: '#8E95B8',
  sea: [18, 19, 26], hi: '#5450E6', gap: '#D9DCE2', ship: '#F4F5FA', red: '#E5484D', g0: '#221EA3', g1: '#1B1793', g2: '#0F0C48', gridc: '110,122,255',
};
const FONT = { title: 'QDAnton', cap: 'QDOswald', num: 'QDMontBlack', tag: 'QDMontXB' };
const LOOK = {                                   // relief looks composed in JS from the data layers (R relief, G NK mask, B borders)
  grey: { lo: [52, 58, 80], hi: [186, 190, 206], hlo: [34, 30, 118], hhi: [102, 98, 244], bd: 0.55, rim: 0.50, hblur: 2.6, hc: 1.6, hoff: 0.06 },
  dark: { lo: [26, 28, 40], hi: [112, 118, 140], hlo: [34, 30, 118], hhi: [98, 94, 240], bd: 0.45, rim: 0.42, hblur: 5.5, hc: 1.9, hoff: 0.07 },
  zone: { lo: [30, 32, 46], hi: [118, 124, 146], hlo: [38, 34, 128], hhi: [108, 104, 246], bd: 0.45, rim: 0.42, hblur: 1.1, hc: 3.6, hoff: 0.05 },
};

// ── state ────────────────────────────────────────────────────────────────────────────────────────────────────────────
const QA = { img: {} };                          // decoded S.quad.assets
const Q = { panels: {}, layout: null, stage: null, cv: null, cx: null, built: false, seq: 0, maps: {} };
const CUR = { s: 1 };                            // effective scale of the current ctx (shadow blur is not transformed)
const has = k => typeof S !== 'undefined' && S && S.quad && S.quad.assets && S.quad.assets[k];

// ── asset + font loading before XC.build (the page waits on window.__wait) ───────────────────────────────────────────
const _build = XC.build;
XC.build = function () {
  const jobs = [], cfg = (typeof S !== 'undefined' && S && S.quad) || null;
  if (cfg && typeof FontFace !== 'undefined' && typeof document !== 'undefined') {
    const fonts = S.fonts || {};
    for (const fam of Object.keys(fonts)) {
      if (!/^QD/.test(fam) || [...document.fonts].some(f => f.family.replace(/["']/g, '') === fam)) continue;
      try { const f = new FontFace(fam, `url(${fonts[fam]})`, { weight: '100 900', style: 'normal' }); document.fonts.add(f); jobs.push(f.load().catch(() => null)); }
      catch (e) { /* the family falls back */ }
    }
  }
  const loadImg = (k, src, lazy) => jobs.push(new Promise(res => { const im = new Image(); im.onload = () => { QA.img[k] = im; (im.decode && !lazy && !/^clip_/.test(k) ? im.decode() : Promise.resolve()).then(() => res(), () => res()); };
    im.onerror = () => res(); im.src = src; }));
  if (cfg && cfg.assets) for (const k of Object.keys(cfg.assets)) loadImg(k, cfg.assets[k], false);
  const si = (typeof S !== 'undefined' && S && S.images) || null;                       // library slots: pictures arrive as S.images (data URIs) under their slot ids
  if (si && typeof document !== 'undefined') for (const k of Object.keys(si)) if (!(cfg && cfg.assets && cfg.assets[k]) && typeof si[k] === 'string') loadImg(k, si[k], true);
  window.__wait = Promise.all(jobs).then(() => { _build(); return Promise.resolve(window.__wait).then(() => roleFontsReady()); });
};
function roleFontsReady() {                                                  // the brand faces named by bp_stage (kit fonts or lib_fonts): loaded before the first frame, text metrics re-measured
  if (typeof document === 'undefined' || !document.fonts || !document.fonts.load) return Promise.resolve();
  const fams = [...new Set(Object.values(FONT))], jobs = [];
  for (const f of fams) for (const w of [400, 700, 800, 900]) jobs.push(document.fonts.load(`${w} 40px "${f}"`, 'Ag0').catch(() => null));
  return Promise.all(jobs).then(() => { MEAS = null; });
}

// ── small canvas helpers ─────────────────────────────────────────────────────────────────────────────────────────────
function mkc(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }
function rrect(ctx, x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}
function shadow(ctx, col, blur, dx, dy) { ctx.shadowColor = col; ctx.shadowBlur = blur * CUR.s; ctx.shadowOffsetX = dx * CUR.s; ctx.shadowOffsetY = dy * CUR.s; }
function noShadow(ctx) { ctx.shadowColor = 'rgba(0,0,0,0)'; ctx.shadowBlur = 0; ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0; }
function fontOf(face, px) { return `${face === FONT.title ? 400 : face === FONT.cap ? 700 : face === FONT.num ? 900 : 800} ${px}px "${face}", "Arial Narrow", Arial, sans-serif`; }
let MEAS = null;
function measure(face, px, str, track) {
  if (!MEAS) MEAS = mkc(4, 4).getContext('2d');
  MEAS.font = fontOf(face, px); MEAS.letterSpacing = (track || 0) + 'px';
  return MEAS.measureText(str).width;
}
// text with tracking / skew / gradient / shadow / alpha. o: {face, size, color | grad:[[0,c],[1,c]] (over the cap height), align, track, skew, shadow:[col, blur, dx, dy], a}
function txt(ctx, s, x, y, o) {
  ctx.save();
  ctx.font = fontOf(o.face, o.size); ctx.letterSpacing = (o.track || 0) + 'px'; ctx.textBaseline = 'alphabetic';
  ctx.textAlign = o.align || 'left'; ctx.globalAlpha *= fin(o.a, 1);
  ctx.translate(x, y); if (o.skew) ctx.transform(1, 0, o.skew, 1, 0, 0);
  if (o.shadow) shadow(ctx, o.shadow[0], o.shadow[1], o.shadow[2], o.shadow[3]);
  if (o.grad) { const g = ctx.createLinearGradient(0, -o.size * (o.capH || 0.74), 0, 0); for (const [p, c] of o.grad) g.addColorStop(p, c); ctx.fillStyle = g; }
  else ctx.fillStyle = o.color || '#fff';
  if (o.stroke) { ctx.lineJoin = 'round'; ctx.strokeStyle = o.stroke[0]; ctx.lineWidth = o.stroke[1]; ctx.strokeText(s, 0, 0); }
  ctx.fillText(s, 0, 0);
  ctx.restore();
}
// a number with fixed digit advance (count-ups never jitter); returns the drawn width
function numW(str, size) { let w = 0; const dmax = measure(FONT.num, size, '0', 0) * 1.0; for (const ch of String(str)) w += /\d/.test(ch) ? dmax : measure(FONT.num, size, ch, 0); return w; }
function drawNum(ctx, str, x, y, size, o) {
  o = o || {}; str = String(str); const dmax = measure(FONT.num, size, '0', 0), tr = fin(o.track, -size * 0.02);
  let w = 0; const adv = [];
  for (const ch of str) { const a = (/\d/.test(ch) ? dmax : measure(FONT.num, size, ch, 0)) + tr; adv.push(a); w += a; }
  w -= tr;
  let px = o.align === 'center' ? x - w / 2 : o.align === 'right' ? x - w : x;
  const col = o.color; let i = 0;
  for (const ch of str) {
    const k = i, a = adv[i++], gw = measure(FONT.num, size, ch, 0), cx = px + (a - tr - gw) / 2, ga = o.alphas ? o.alphas[k] : 1;
    if (ga > 0.003) txt(ctx, ch, cx, y + (o.dys ? o.dys[k] : 0), { face: FONT.num, size, grad: o.flat ? null : [[0, shadeHex(T.white, 0.6)], [0.55, T.white], [1, shadeHex(T.white, -0.2)]], color: col || '#fff', capH: 0.72,
      shadow: o.noshadow ? null : ['rgba(5,4,40,0.55)', size * 0.09, 0, size * 0.045], a: fin(o.a, 1) * ga });
    px += a;
  }
  return w;
}
function caption(ctx, s, x, y, size, o) {
  o = o || {};
  txt(ctx, String(s).toUpperCase(), x, y, { face: FONT.cap, size, color: o.color || '#E8EAF6', align: o.align || 'center', track: fin(o.track, size * 0.05), a: o.a,
    shadow: o.noshadow ? null : ['rgba(5,4,40,0.5)', size * 0.18, 0, size * 0.08] });
}
// the one tag shape of the whole film: gold plate, tiny pointer, navy italic caps, soft shadow. (x, y) = the pointer tip.
function tagBox(text, size) {
  const tw = measure(FONT.tag, size, text, size * 0.02), padX = size * 0.62, h = size * 1.58, w = tw + padX * 2;
  return { w, h, padX, tw, ptrH: size * 0.36 };
}
function drawTag(ctx, text, x, y, o) {
  o = o || {}; const size = o.size || 22, B = tagBox(text, size), sc = fin(o.scale, 1), a = fin(o.a, 1);
  if (a <= 0.003 || sc <= 0.003) return B;
  const ptr = o.ptr != null ? o.ptr : 0.22, bx = x - B.w * ptr, by = o.below ? y + B.ptrH : y - B.ptrH - B.h;
  ctx.save(); ctx.globalAlpha *= cl(a);
  ctx.translate(x, y); ctx.scale(sc, sc); ctx.translate(-x, -y);
  CUR.s *= sc;
  const g = ctx.createLinearGradient(0, by, 0, by + B.h); g.addColorStop(0, T.goldHi); g.addColorStop(1, T.goldLo);
  ctx.beginPath(); rrect(ctx, bx, by, B.w, B.h, size * 0.26);
  const px = x, pw = size * 0.28;
  if (o.below) { ctx.moveTo(px - pw, by + 1); ctx.lineTo(px + pw * 0.3, by + 1); ctx.lineTo(px, y); ctx.closePath(); } else { ctx.moveTo(px - pw, by + B.h - 1); ctx.lineTo(px + pw * 0.3, by + B.h - 1); ctx.lineTo(px, y); ctx.closePath(); }
  shadow(ctx, 'rgba(2,2,30,0.5)', size * 0.45, 0, size * 0.2); ctx.fillStyle = g; ctx.fill(); noShadow(ctx);
  ctx.lineWidth = 1.1; ctx.strokeStyle = 'rgba(120,84,10,0.85)'; ctx.stroke();
  ctx.save(); ctx.clip(); ctx.fillStyle = 'rgba(255,245,200,0.5)'; ctx.fillRect(bx, by, B.w, 1.6); ctx.fillStyle = 'rgba(120,80,0,0.18)'; ctx.fillRect(bx, by + B.h - 2.2, B.w, 2.2); ctx.restore();
  txt(ctx, text, bx + B.w / 2, by + B.h * 0.5 + size * 0.34, { face: FONT.tag, size, color: T.ink, align: 'center', track: size * 0.02, skew: -0.13 });
  CUR.s /= sc; ctx.restore();
  return B;
}
function tagPop(t, t0, dur) {                         // scale + alpha of a tag popping at t0 (overshoot) — null before
  const p = (t - t0) / (dur || 0.28); if (p < 0) return null;
  return { scale: p >= 1 ? 1 : EASE.outBack(cl(p)) * 1.0, a: cl(p * 5) };
}
// dashed polyline drawn on up to progress p (0..1) of its length; returns {x, y, ang} of the head
function polyLen(pts) { const c = [0]; for (let i = 1; i < pts.length; i++) c.push(c[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])); return c; }
function polyAt(pts, c, d) {
  const L = c[c.length - 1]; d = cl(d, 0, L); let i = 1; while (i < c.length - 1 && c[i] < d) i++;
  const a = pts[i - 1], b = pts[i], f = (d - c[i - 1]) / Math.max(1e-6, c[i] - c[i - 1]);
  return { x: mix(a[0], b[0], f), y: mix(a[1], b[1], f), ang: Math.atan2(b[1] - a[1], b[0] - a[0]), i };
}
function strokePoly(ctx, pts, c, d0, d1) {            // stroke the part of the polyline between arc lengths d0 and d1
  const L = c[c.length - 1]; d0 = cl(d0, 0, L); d1 = cl(d1, 0, L); if (d1 - d0 < 0.01) return;
  const a = polyAt(pts, c, d0); ctx.beginPath(); ctx.moveTo(a.x, a.y);
  for (let i = a.i; i < pts.length && c[i] < d1; i++) if (c[i] > d0) ctx.lineTo(pts[i][0], pts[i][1]);
  const b = polyAt(pts, c, d1); ctx.lineTo(b.x, b.y); ctx.stroke();
}
function arrowHead(ctx, x, y, ang, size) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(ang); ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(-size, -size * 0.5); ctx.lineTo(-size, size * 0.5); ctx.closePath(); ctx.fill(); ctx.restore();
}
// a keyed value on an op: o.k[field] = normKeys([[t, v, ease], …])
function KV(o, f, t, d) { const k = o.k && o.k[f]; return k ? kv(k, t, d) : d; }
function compileK(keys) { const k = {}; for (const f of Object.keys(keys || {})) k[f] = normKeys(keys[f]); return k; }
function loopT(t, t0, period) { return ((t - t0) % period + period) % period / period; }

// white-framed photo card (the reference's inset): frame, soft shadow, slight tilt. (x, y) = centre.
function drawPhoto(ctx, img, x, y, w, h, o) {
  o = o || {}; if (!img) return;
  const fr = fin(o.frame, 6), rot = fin(o.rot, 0) * DEG, sc = fin(o.scale, 1), a = fin(o.a, 1);
  if (a <= 0.003) return;
  ctx.save(); ctx.globalAlpha *= cl(a); ctx.translate(x, y); ctx.rotate(rot); if (o.skew) ctx.transform(1, 0, o.skew, 1, 0, 0); ctx.scale(sc, sc); CUR.s *= sc;
  shadow(ctx, 'rgba(0,0,0,0.55)', 16, 0, 7);
  ctx.fillStyle = '#F5F6FA'; ctx.beginPath(); rrect(ctx, -w / 2, -h / 2, w, h, 3); ctx.fill(); noShadow(ctx);
  const B = o.src || { ox: 0, oy: 0, w: img.width, h: img.height };                    // the source rectangle (the whole image, or one frame of a sprite sheet)
  const iw = w - fr * 2, ih = h - fr * 2, f = o.focus || [0.5, 0.5], s = Math.max(iw / B.w, ih / B.h), sw = iw / s, sh = ih / s;
  const sx = (B.w - sw) * f[0] + fin(o.pan_x, 0) * B.w, sy = (B.h - sh) * f[1] + fin(o.pan_y, 0) * B.h;
  const z = fin(o.zoom, 1), zw = sw / z, zh = sh / z;
  ctx.save(); ctx.beginPath(); ctx.rect(-iw / 2, -ih / 2, iw, ih); ctx.clip();
  ctx.drawImage(img, B.ox + cl(sx + (sw - zw) * fin(o.zx, 0.5), 0, B.w - zw), B.oy + cl(sy + (sh - zh) * fin(o.zy, 0.5), 0, B.h - zh), zw, zh, -iw / 2, -ih / 2, iw, ih);
  ctx.restore();
  ctx.strokeStyle = 'rgba(20,20,60,0.22)'; ctx.lineWidth = 1; ctx.strokeRect(-iw / 2, -ih / 2, iw, ih);
  CUR.s /= sc; ctx.restore();
}

// ── panels, ops, the stage ────────────────────────────────────────────────────────────────────────────────────────────
// op = {id, t0, t1, z, space: 'screen' | 'world', draw(ctx, t, F), mv(t, dt, F) → px moved (motion blur hint), tags[]}
function panelOf(id) { return Q.panels[id] || (Q.panels[id] = { id, ops: [], camKeys: null, kind: 'bp', sorted: null, maps: null }); }
function addOp(panelId, op) {
  const P = panelOf(panelId); op.panel = panelId; op.seq = ++Q.seq; op.z = fin(op.z, 1); op.space = op.space || 'screen'; P.ops.push(op); P.sorted = null; return op;
}
// the panel camera: blueprint {x, y, z} (world px, zoom) | map {lon, lat, z (web-mercator zoom level, fractional)}
function setCam(panelId, kind, keys) {
  const P = panelOf(panelId); P.kind = kind;
  const f = kind === 'map' ? ['lon', 'lat', 'z'] : ['x', 'y', 'z'], K = {};
  for (const n of f) K[n] = normKeys(keys.map(k => [k.t, k[n], k.ease || k.e || 'smooth']).filter(k => k[1] !== undefined && k[1] !== null));
  P.camKeys = K; P.camSrc = keys;
}
function camAt(P, t) {
  const K = P.camKeys; if (!K) return P.kind === 'map' ? { lon: 127.5, lat: 38, z: 8 } : { x: 480, y: 270, z: 1 };
  const o = {}; for (const f of Object.keys(K)) o[f] = kv(K[f], t, f === 'z' ? (P.kind === 'map' ? 8 : 1) : 0);
  return o;
}
const mercY = lat => (1 - Math.log(Math.tan(lat * DEG) + 1 / Math.cos(lat * DEG)) / Math.PI) / 2;
const lonX = lon => (lon + 180) / 360;
// the per-frame context handed to every op
function frameCtx(P, t, R) {
  const cam = camAt(P, t), F = { id: P.id, t, w: 960, h: 540, u: R.u, cam, kind: P.kind, P, R };
  if (P.kind === 'map') {
    const s = 256 * Math.pow(2, cam.z), cux = lonX(cam.lon), cuy = mercY(cam.lat);
    F.s = s; F.cux = cux; F.cuy = cuy;
    F.geo = (lon, lat) => [480 + (lonX(lon) - cux) * s, 270 + (mercY(lat) - cuy) * s];
    F.kmPx = lat => (s / 360) / (111.32 * Math.cos(lat * DEG));          // design px per km along a parallel
  } else {
    F.wx = x => 480 + (x - cam.x) * cam.z; F.wy = y => 270 + (y - cam.y) * cam.z;
  }
  return F;
}
function applyWorld(ctx, F) {
  const c = F.cam; ctx.translate(480, 270); ctx.scale(c.z, c.z); ctx.translate(-c.x, -c.y); CUR.s = F.u * c.z;
}
// reveal masks (stack layout): a panel is visible only through a keyed shape - circle iris | rounded window | wipe | none | full. keys [{t, shape, numbers…, ease}]:
// numbers are interpolated between two keys of the SAME shape (ease of the later key), a different shape steps at the later key; before the first key the panel is hidden
function revealAt(P, t) {
  const K = P.reveal; if (!K || !K.keys.length) return null;
  const ks = K.keys; if (t < ks[0].t - 1e-9) return K.before === 'full' ? null : { shape: 'none' };
  let i = 0; while (i + 1 < ks.length && ks[i + 1].t <= t + 1e-9) i++;
  const a = ks[i], b = ks[i + 1];
  if (a.shape === 'full') return null;
  if (!b || b.shape !== a.shape || a.shape === 'none') return a;
  const p = ease(b.ease || 'smooth', cl((t - a.t) / Math.max(1e-6, b.t - a.t))), o = {};
  for (const k of Object.keys(a)) o[k] = typeof a[k] === 'number' && k !== 't' ? mix(a[k], fin(b[k], a[k]), p) : a[k];
  return o;
}
function revealPath(ctx, rv, R) {                   // builds the clip path in device space (design coords 960x540 x R.u)
  const u = R.u, ox = R.x + R.ox, oy = R.y + R.oy, X = x => ox + x * u, Y = y => oy + y * u;
  ctx.beginPath();
  if (rv.shape === 'circle') ctx.arc(X(rv.cx), Y(rv.cy), Math.max(0.01, rv.r) * u, 0, TAU);
  else if (rv.shape === 'rrect') { ctx.save(); ctx.translate(X(rv.x + rv.w / 2), Y(rv.y + rv.h / 2)); ctx.rotate(fin(rv.rot, 0) * DEG); rrect(ctx, -rv.w * u / 2, -rv.h * u / 2, rv.w * u, rv.h * u, fin(rv.rad, 10) * u); ctx.restore(); }
  else if (rv.shape === 'wipe') {
    const ang = fin(rv.ang, 0) * DEG, dx = Math.cos(ang), dy = Math.sin(ang), cs = [[0, 0], [960, 0], [960, 540], [0, 540]].map(c => c[0] * dx + c[1] * dy), lo = Math.min(...cs), hi = Math.max(...cs);
    const lead = mix(lo, hi, cl(rv.p)), ex = lead * dx, ey = lead * dy, px = -dy, py = dx, B = 3000;
    ctx.moveTo(X(ex + px * B), Y(ey + py * B)); ctx.lineTo(X(ex - px * B), Y(ey - py * B)); ctx.lineTo(X(ex - px * B - dx * B), Y(ey - py * B - dy * B)); ctx.lineTo(X(ex + px * B - dx * B), Y(ey + py * B - dy * B)); ctx.closePath();
  }
}
function revealFrame(ctx, rv, R, P) {              // the white photo-frame ring (or the gold wipe edge) on the boundary of the reveal shape
  const fr = P.reveal.frame; if (!fr || !rv || rv.shape === 'none') return;
  const u = R.u, ox = R.x + R.ox, oy = R.y + R.oy;
  if (rv.shape === 'circle' && rv.r * u > 1700) return;
  if (rv.shape === 'wipe' && (rv.p <= 0.002 || rv.p >= 0.998)) return;
  if (rv.shape === 'rrect' && rv.w * u > 2300) return;
  ctx.save(); ctx.lineJoin = 'round'; ctx.lineCap = 'round';
  if (rv.shape === 'wipe') {
    const ang = fin(rv.ang, 0) * DEG, dx = Math.cos(ang), dy = Math.sin(ang), cs = [[0, 0], [960, 0], [960, 540], [0, 540]].map(c => c[0] * dx + c[1] * dy), lo = Math.min(...cs), hi = Math.max(...cs);
    const lead = mix(lo, hi, cl(rv.p)), ex = lead * dx, ey = lead * dy, px = -dy, py = dx, B = 1800;
    ctx.strokeStyle = T.goldHi; ctx.lineWidth = fin(fr.w, 4) * u; shadow(ctx, 'rgba(255,200,70,0.7)', 14, 0, 0);
    ctx.beginPath(); ctx.moveTo(ox + (ex + px * B) * u, oy + (ey + py * B) * u); ctx.lineTo(ox + (ex - px * B) * u, oy + (ey - py * B) * u); ctx.stroke();
  } else {
    revealPath(ctx, rv, R);
    shadow(ctx, 'rgba(2,2,30,0.62)', 18, 0, 7); ctx.strokeStyle = fr.color || '#F4F5FA'; ctx.lineWidth = fin(fr.w, 5) * u; ctx.stroke(); noShadow(ctx);
    ctx.strokeStyle = 'rgba(20,20,60,0.25)'; ctx.lineWidth = 1; ctx.stroke();
  }
  ctx.restore();
}
function drawPanel(ctx, P, R, t) {
  if (!P.sorted) P.sorted = P.ops.slice().sort((a, b) => a.z - b.z || a.seq - b.seq);
  const rv = revealAt(P, t); if (rv && rv.shape === 'none') return;
  ctx.save(); ctx.beginPath(); ctx.rect(R.x, R.y, R.w, R.h); ctx.clip();
  if (rv) { revealPath(ctx, rv, R); ctx.clip(); }
  ctx.translate(R.x + R.ox, R.y + R.oy); ctx.scale(R.u, R.u);
  const F = frameCtx(P, t, R);
  for (const op of P.sorted) {
    if (t < op.t0 - 1e-6 || t > op.t1 + 1e-6) continue;
    ctx.save(); CUR.s = R.u;
    if (op.space === 'world' && P.kind !== 'map') applyWorld(ctx, F);
    try { op.draw(ctx, t, F); } catch (e) { if (!Q.err) { Q.err = `${op.id}@${t.toFixed(2)}: ${e && e.stack || e}`; window.__err = window.__err || `quad op ${Q.err}`; } }
    ctx.restore();
  }
  ctx.restore();
  if (rv && P.reveal.frame) { ctx.save(); ctx.beginPath(); ctx.rect(R.x, R.y, R.w, R.h); ctx.clip(); revealFrame(ctx, rv, R, P); ctx.restore(); }
}
function drawStageAt(ctx, t) {
  const L = Q.layout; if (!L) return;
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over'; ctx.filter = 'none';
  ctx.fillStyle = L.bg; ctx.fillRect(0, 0, 1920, 1080);
  let ord = L.order; if (L.orderKeys) { for (const k of L.orderKeys) if (k.t <= t + 1e-9) ord = k.order; }
  for (const id of ord) drawPanel(ctx, panelOf(id), L.rects[id], t);
  if (L.decor) L.decor(ctx, t);
}
// motion hint: how many px the busiest thing moves during dt (camera + every active op that declares mv)
function motionPx(t, dt) {
  const L = Q.layout; let m = 0;
  for (const id of L.order) {
    const P = panelOf(id), R = L.rects[id], a = camAt(P, t), b = camAt(P, t + dt);
    let d = 0;
    if (P.kind === 'map') { const s = 256 * Math.pow(2, a.z), s1 = 256 * Math.pow(2, b.z);
      d = Math.hypot((lonX(b.lon) - lonX(a.lon)) * s, (mercY(b.lat) - mercY(a.lat)) * s) + Math.abs(Math.log2(s1 / s)) * Math.LN2 * 400; }
    else d = Math.hypot(b.x - a.x, b.y - a.y) * a.z + Math.abs(b.z - a.z) * 400;
    m = Math.max(m, d * R.u);
    if (P.reveal && P.reveal.keys.length) { const r0 = revealAt(P, t), r1 = revealAt(P, t + dt); if (r0 && r1 && r0.shape === r1.shape) { let q = 0; for (const k of ['r', 'p', 'x', 'y', 'w', 'h']) if (typeof r0[k] === 'number') q = Math.max(q, Math.abs(r1[k] - r0[k]) * (k === 'p' ? 900 : 1)); m = Math.max(m, q * R.u); } }
    if (!P.sorted) continue;
    for (const op of P.sorted) { if (!op.mv || t < op.t0 - 0.05 || t > op.t1 + 0.05) continue; m = Math.max(m, op.mv(t, dt, a) * R.u); }
  }
  return m;
}
let ACC = null, ACX = null;
function renderStage(t) {
  const st = Q.stage; if (!st || !Q.layout) return;
  Q.tf = t;                                              // the frame time (counters read it: no ghost digits across the shutter)
  const dt = 1 / 60, px = motionPx(t, dt), k = S.quad_blur === false ? 1 : cl(Math.ceil(px / 2.4), 1, 8);
  if (k <= 1) { drawStageAt(Q.cx, t); return; }
  if (!ACC) { ACC = mkc(1920, 1080); ACX = ACC.getContext('2d'); }
  for (let i = 0; i < k; i++) {
    drawStageAt(Q.cx, t + dt * (i + 0.5) / k);
    ACX.setTransform(1, 0, 0, 1, 0, 0); ACX.globalCompositeOperation = 'source-over'; ACX.globalAlpha = i === 0 ? 1 : 1 / (i + 1);
    ACX.drawImage(Q.cv, 0, 0);
  }
  ACX.globalAlpha = 1;
  const x = Q.cx; x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'copy'; x.drawImage(ACC, 0, 0); x.globalCompositeOperation = 'source-over';
}
HOOK.pre.push(function (t) { const st = Q.stage; if (!st || t < st.t0 - 1e-6 || t > st.t1 + 1e-6) return; renderStage(t); });

GEN.quad_stage = (p, pw, ph) => {                 // the 1920x1080 dynamic canvas (always 1:1, whatever size the core asks for)
  buildAssets();
  Q.cv = mkc(1920, 1080); Q.cx = Q.cv.getContext('2d'); Q.cx.imageSmoothingEnabled = true; Q.cx.imageSmoothingQuality = 'high';
  Q.stage = { t0: fin(p.in, 0), t1: isFinite(p.out) ? p.out : 1e9 };
  renderStage(Q.stage.t0 + 1e-4);
  return Q.cv;
};
let _assetsBuilt = false;
function buildAssets() { if (_assetsBuilt) return; _assetsBuilt = true; if (Q.prep) for (const f of Q.prep) f(); }
Q.prep = [];

// expose for the other parts (same IIFE scope is not shared across files, so the parts are concatenated into one closure)
const QD = { T, FONT, LOOK, QA, Q, CUR, panelOf, addOp, setCam, camAt, frameCtx, applyWorld, mercY, lonX, mkc, rrect, shadow, noShadow, txt, drawNum, numW, caption,
  drawTag, tagBox, tagPop, polyLen, polyAt, strokePoly, arrowHead, KV, compileK, drawPhoto, measure, fontOf, sstep, smoother, bell, lerpA, loopT, has, clone, ease };

// ══ part 2 · relief maps: data layers → looks, level-of-detail stack, geo ops ═══════════════════════════════════════════════════════
// Data per level (S.quad.maps[name] = {z, size, proj{x0,y0}} + assets m_<name>_relief (L: hillshade) / m_<name>_mask (RGB: land, North
// Korea, borders+rim)). The look (sea, land ramp, highlight blue, rim) is composed here from tokens, so every panel shares one identity.
const KITMAPS = {}, KITGEO = {};                                              // baked map kits (q80_kits.js): level meta + geo rings; the pictures come as library kit slots m_<level>_<layer>
const GEOD = () => (typeof S !== 'undefined' && S && S.quad && S.quad.geo) || Q.kitGeo || null;
function greyMasks(bname, variant, M) {                                       // R = land, G = highlight <variant>, B = borders: three grey pictures (JPEG-safe: no chroma) packed into one RGB canvas
  const land = QA.img['m_' + bname + '_land'], bord = QA.img['m_' + bname + '_bord'], hi = variant ? QA.img['m_' + bname + '_hi_' + variant] : null; if (!land || !bord || !M) return null;
  const w = M.size[0], h = M.size[1], out = mkc(w, h), ox = out.getContext('2d', { willReadFrequently: true }), rd = im => { if (!im) return null; const c = mkc(w, h), x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(im, 0, 0, w, h); return x.getImageData(0, 0, w, h).data; };
  const L = rd(land), B = rd(bord), H = rd(hi), od = ox.createImageData(w, h), O = od.data;
  for (let i = 0; i < O.length; i += 4) { O[i] = L[i]; O[i + 1] = H ? H[i] : 0; O[i + 2] = B[i]; O[i + 3] = 255; }
  ox.putImageData(od, 0, 0); return out;
}
function buildLevel(name, look) {
  const key = name + '|' + look; if (Q.maps[key] !== undefined) return Q.maps[key];
  const [bname, variant] = String(name).split('|');                       // 'ua_mid|zone' = the relief of ua_mid with the mask variant 'zone' (G = the highlight)
  const M = (S.quad && S.quad.maps && S.quad.maps[bname]) || KITMAPS[bname], rel = QA.img['m_' + bname + '_relief'], msk = QA.img['m_' + bname + (variant ? '_mask_' + variant : '_mask')] || greyMasks(bname, variant, M);
  if (!M || !rel || !msk) { Q.maps[key] = null; return null; }
  const w = M.size[0], h = M.size[1], LK = LOOK[look] || LOOK.grey;
  const tmp = mkc(w, h), tx = tmp.getContext('2d', { willReadFrequently: true });
  tx.drawImage(rel, 0, 0, w, h); const R = tx.getImageData(0, 0, w, h).data;
  let R2 = R;                                                  // the highlight's own, smoother relief (the reference's soft glossy blue)
  if (LK.hblur > 0) { const kmpx = 156.543 * Math.cos(40 * DEG) / Math.pow(2, M.z), t2 = mkc(w, h), x2 = t2.getContext('2d', { willReadFrequently: true });
    x2.filter = `blur(${(LK.hblur / kmpx).toFixed(2)}px)`; x2.drawImage(rel, 0, 0, w, h); x2.filter = 'none'; R2 = x2.getImageData(0, 0, w, h).data; }
  tx.clearRect(0, 0, w, h); tx.drawImage(msk, 0, 0, w, h); const K = tx.getImageData(0, 0, w, h).data;
  const base = mkc(w, h), bx = base.getContext('2d'), bd = bx.createImageData(w, h), B = bd.data;
  // the highlight overlay is stored only for the bounding box of the highlighted country (a small part of the wide levels)
  let hx0 = w, hy0 = h, hx1 = -1, hy1 = -1;
  for (let y = 0; y < h; y++) { const row = y * w * 4 + 1; for (let x = 0; x < w; x++) { if (K[row + x * 4] > 1) { if (x < hx0) hx0 = x; if (x > hx1) hx1 = x; if (y < hy0) hy0 = y; if (y > hy1) hy1 = y; } } }
  const hasHi = hx1 >= hx0; hx0 = Math.max(0, hx0 - 3); hy0 = Math.max(0, hy0 - 3); hx1 = Math.min(w - 1, hx1 + 3); hy1 = Math.min(h - 1, hy1 + 3);
  const hw = hasHi ? hx1 - hx0 + 1 : 1, hh = hasHi ? hy1 - hy0 + 1 : 1;
  const hic = mkc(hw, hh), hx = hic.getContext('2d'), hd = hx.createImageData(hw, hh), Hh = hd.data;
  const sea = T.sea, lo = LK.lo, hi = LK.hi, hlo = LK.hlo, hhi = LK.hhi, bda = LK.bd, rim = LK.rim;
  for (let i = 0, n = w * h * 4; i < n; i += 4) {
    const r = R[i] / 255, land = K[i] / 255, nk = K[i + 1] / 255, bo = K[i + 2] / 255;
    let cr = lo[0] + (hi[0] - lo[0]) * r, cg = lo[1] + (hi[1] - lo[1]) * r, cb = lo[2] + (hi[2] - lo[2]) * r;
    cr = sea[0] + (cr - sea[0]) * land; cg = sea[1] + (cg - sea[1]) * land; cb = sea[2] + (cb - sea[2]) * land;
    const lb = bo * (bo > 0.02 ? bda : 0);
    B[i] = cr + (236 - cr) * lb; B[i + 1] = cg + (238 - cg) * lb; B[i + 2] = cb + (246 - cb) * lb; B[i + 3] = 255;
    if (hasHi && nk > 0.004) {
      const p = i >> 2, px = p % w, py = (p - px) / w; if (px < hx0 || px > hx1 || py < hy0 || py > hy1) continue;
      const rr = cl(0.5 + (R2[i] / 255 - 0.5) * fin(LK.hc, 1.08) + fin(LK.hoff, 0.04), 0, 1), ar = hlo[0] + (hhi[0] - hlo[0]) * rr, ag = hlo[1] + (hhi[1] - hlo[1]) * rr, ab = hlo[2] + (hhi[2] - hlo[2]) * rr, rl = bo * rim;
      const q = ((py - hy0) * hw + (px - hx0)) * 4;
      Hh[q] = ar + (225 - ar) * rl; Hh[q + 1] = ag + (225 - ag) * rl; Hh[q + 2] = ab + (240 - ab) * rl; Hh[q + 3] = nk * 255;
    }
  }
  bx.putImageData(bd, 0, 0); hx.putImageData(hd, 0, 0);
  const chain = (c, lim) => { const m = [c]; let cw = c.width, ch = c.height;
    while (Math.min(cw, ch) > lim && m.length < 4) { cw = Math.ceil(cw / 2); ch = Math.ceil(ch / 2); const n = mkc(cw, ch), nx = n.getContext('2d'); nx.imageSmoothingQuality = 'high'; nx.drawImage(m[m.length - 1], 0, 0, cw, ch); m.push(n); }
    return m; };
  const lv = { name, look, z: M.z, x0: M.proj.x0, y0: M.proj.y0, w, h, bbox: M.bbox, mb: chain(base, 700), mh: hasHi ? chain(hic, 200) : null, hx0: hx0, hy0: hy0, hw, hh };
  Q.maps[key] = lv; return lv;
}
// draw one level (base or highlight) under camera F with alpha a; mip chosen so the minification is at most 2x
function drawLevelImg(ctx, lv, F, which, a) {
  if (a <= 0.003) return;
  const chain = which === 'h' ? lv.mh : lv.mb; if (!chain) return;
  const ox = which === 'h' ? lv.hx0 : 0, oy = which === 'h' ? lv.hy0 : 0, iw = which === 'h' ? lv.hw : lv.w, ih = which === 'h' ? lv.hh : lv.h;
  const ppu = 256 * Math.pow(2, lv.z), sc = F.s / ppu;
  const cxL = F.cux * ppu - lv.x0, cyL = F.cuy * ppu - lv.y0, hw = 480 / sc, hh = 270 / sc;
  const sx = cxL - hw - ox, sy = cyL - hh - oy, sw = 2 * hw, sh = 2 * hh;                  // view rect in this image's own pixels
  const m = Math.max(0, Math.min(chain.length - 1, Math.floor(-Math.log2(Math.min(1, sc)) + 1e-9))), src = chain[m], f = Math.pow(2, m);
  const cx0 = Math.max(0, sx), cy0 = Math.max(0, sy), cx1 = Math.min(iw, sx + sw), cy1 = Math.min(ih, sy + sh);
  if (cx1 - cx0 < 0.5 || cy1 - cy0 < 0.5) return;
  const k = 960 / sw, dx = (cx0 - sx) * k, dy = (cy0 - sy) * k, dw = (cx1 - cx0) * k, dh = (cy1 - cy0) * k;
  ctx.globalAlpha = a; ctx.drawImage(src, cx0 / f, cy0 / f, Math.max(0.5, (cx1 - cx0) / f), Math.max(0.5, (cy1 - cy0) / f), dx, dy, dw, dh); ctx.globalAlpha = 1;
}
function levelAlpha(lv, F, first) {
  const ppu = 256 * Math.pow(2, lv.z), sc = F.s / ppu;
  if (first) return 1;
  const cxL = F.cux * ppu - lv.x0, cyL = F.cuy * ppu - lv.y0, hw = 480 / sc, hh = 270 / sc;
  const ox = Math.max(0, Math.min(lv.w, cxL + hw) - Math.max(0, cxL - hw)), oy = Math.max(0, Math.min(lv.h, cyL + hh) - Math.max(0, cyL - hh));
  const cov = (ox * oy) / (4 * hw * hh);
  return sstep((cov - 0.80) / 0.20) * sstep((sc - 0.30) / 0.30);
}
// the ground: sea + level stack + highlight overlay. o: {look, levels[], hi: alpha (0..1)}
function drawMapGround(ctx, F, o, hiA) {
  ctx.fillStyle = `rgb(${T.sea[0]},${T.sea[1]},${T.sea[2]})`; ctx.fillRect(0, 0, 960, 540);
  ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
  o._lv = o._lv || o.levels.map(n => buildLevel(n, o.look)).filter(Boolean);
  const al = o._lv.map((lv, i) => levelAlpha(lv, F, i === 0));
  let start = 0; al.forEach((a, i) => { if (a >= 0.999) start = i; });          // nothing under a fully opaque finer level is drawn
  for (let i = start; i < o._lv.length; i++) {
    const lv = o._lv[i], a = i === start ? 1 : al[i]; if (a <= 0.003) continue;
    drawLevelImg(ctx, lv, F, 'b', a);
    if (hiA > 0.003) drawLevelImg(ctx, lv, F, 'h', a * hiA);
  }
}
function mapDefsPrep(panelId, look, levels) {          // remember which looks/levels to build at asset time
  const P = panelOf(panelId); P.mapDef = { look, levels: levels.slice() };
  Q.prep.push(() => { for (const n of levels) buildLevel(n, look); });
}

// ── geo ops ─────────────────────────────────────────────────────────────────────────────────────────────────────────
const OPS = {};
OPS.mapGround = function (n) {
  const op = { id: n.id + '_ground', t0: n.t0, t1: n.t1, z: 0, tags: ['ground'],
    def: { look: n.look, levels: n.levels }, hik: normKeys(n.hi || [[0, 1]]),
    draw(ctx, t, F) { drawMapGround(ctx, F, this.def, kv(this.hik, t, 1)); } };
  return op;
};
// a tag whose pointer sits on a lon/lat (+ screen offset); pops at t0, leaves at t1 (fade)
OPS.geoTag = function (n) {
  const t1 = fin(n.t1, 1e9), size = fin(n.size, 23);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 8), tags: ['tag'], space: n.space,
    mv: (t, dt) => (t < n.t0 + 0.3 ? 7 : 0),
    draw(ctx, t, F) {
      const p = tagPopT(t, n.t0, t1); if (!p) return;
      const g = n.lon !== undefined ? F.geo(n.lon, n.lat) : [n.x, n.y];
      drawTag(ctx, n.text, g[0] + fin(n.dx, 0), g[1] + fin(n.dy, 0), { size, scale: p.scale, a: p.a, ptr: n.ptr, below: n.below });
    } };
};
function tagPopT(t, t0, t1) {
  const p = tagPop(t, t0, 0.3); if (!p) return null;
  const ex = cl((t - t1) / 0.25); if (ex > 0) { p.a *= 1 - ex; p.scale *= 1 - 0.25 * ex; }
  return p.a <= 0.003 ? null : p;
}
// yellow city dots (pop in with a stagger); pts [[lon, lat], …]
OPS.geoDots = function (n) {
  const per = fin(n.per, 0.16), t1 = fin(n.t1, 1e9);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 6), tags: ['dots'],
    draw(ctx, t, F) {
      n.pts.forEach((q, i) => {
        const age = t - (n.t0 + i * per); if (age < 0) return; const ex = cl((t - t1) / 0.3);
        const pop = age < 0.22 ? EASE.outBack(age / 0.22) : 1, g = F.geo(q[0], q[1]), r = fin(n.r, 5.2) * pop * (1 - ex * 0.5);
        ctx.save(); ctx.globalAlpha = (1 - ex); shadow(ctx, 'rgba(255,196,60,0.65)', 9, 0, 0);
        ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(g[0], g[1], r, 0, TAU); ctx.fill(); noShadow(ctx);
        ctx.lineWidth = 1.2; ctx.strokeStyle = 'rgba(40,30,0,0.55)'; ctx.stroke();
        if (age < 0.7) { const rp = age / 0.7; ctx.globalAlpha = (1 - rp) * 0.6 * (1 - ex); ctx.strokeStyle = T.goldHi; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(g[0], g[1], r + rp * 13, 0, TAU); ctx.stroke(); }
        ctx.restore();
      });
    } };
};
// dashed gold ROUTE leaders radiating from a map point (the reference's lines from HSINCHU to the world): n.lines [{to: [x, y] design px (may be off-panel),
// from (optional screen start instead of the point), rev (grow from the target INTO the point), bend (px), dur, delay}], marching dashes + glow, dot on the point
OPS.routes = function (n) {
  const t1 = fin(n.t1, 1e9), pts = (l, o) => {
    const sx = l.from ? l.from[0] : o[0], sy = l.from ? l.from[1] : o[1], ex = l.to[0], ey = l.to[1], L = Math.hypot(ex - sx, ey - sy) || 1;
    const cx = (sx + ex) / 2 - (ey - sy) / L * fin(l.bend, 0), cy = (sy + ey) / 2 + (ex - sx) / L * fin(l.bend, 0), out = [];
    for (let i = 0; i <= 28; i++) { const u = i / 28, v = 1 - u; out.push([v * v * sx + 2 * v * u * cx + u * u * ex, v * v * sy + 2 * v * u * cy + u * u * ey]); }
    return l.rev ? out.reverse() : out;
  };
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 9), tags: ['routes'],
    mv: () => 0,
    draw(ctx, t, F) {
      const fade = 1 - cl((t - t1) / 0.3); if (fade <= 0.003) return;
      const o = n.lon !== undefined ? F.geo(n.lon, n.lat) : [n.x, n.y];
      ctx.save(); ctx.globalAlpha *= fade; ctx.lineJoin = 'round';
      (n.lines || []).forEach((l, i) => {
        const p = EASE.outCubic(cl((t - n.t0 - fin(l.delay, i * 0.18)) / fin(l.dur, 0.9))); if (p <= 0.002) return;
        const P = pts(l, o), c = polyLen(P), Ln = c[c.length - 1];
        ctx.save(); ctx.strokeStyle = T.goldHi; ctx.lineWidth = fin(l.lw, 1.9); ctx.setLineDash([9, 6]); ctx.lineDashOffset = -((t - n.t0) * 30) % 15; shadow(ctx, 'rgba(255,200,70,0.55)', 6, 0, 0);
        strokePoly(ctx, P, c, 0, Ln * p); ctx.setLineDash([]); noShadow(ctx);
        if (p < 0.999 && l.head !== false) { const h = polyAt(P, c, Ln * p); ctx.fillStyle = T.goldHi; ctx.beginPath(); ctx.arc(h.x, h.y, 3.4, 0, TAU); ctx.fill(); }   // the line's tip is a gold dot while it travels
        ctx.restore();
      });
      if (n.dot !== false) { const dp = EASE.outBack(cl((t - n.t0) / 0.3)); if (dp > 0.002) { ctx.fillStyle = T.gold; shadow(ctx, 'rgba(255,196,60,0.7)', 8, 0, 0); ctx.beginPath(); ctx.arc(o[0], o[1], 4.4 * dp, 0, TAU); ctx.fill(); noShadow(ctx); } }
      ctx.restore();
    } };
};

// white outline traced round a ring of lon/lat, then (the ground's `hi` key) the fill follows: n.ring | n.geo_key ('nk' ring index 0)
OPS.outline = function (n) {
  const t1 = fin(n.t1, n.t0 + n.dur + 0.5);
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 4), tags: ['outline'],
    draw(ctx, t, F) {
      const G = GEOD(); if (!G) return; const ring = n.ring || (n.key && G[n.key] && G[n.key][fin(n.idx, 0)]) || (G.nk && G.nk[0]); if (!ring) return;
      const p = ease('inOutSine', cl((t - n.t0) / n.dur)), fade = 1 - sstep((t - (n.t0 + n.dur)) / Math.max(0.2, t1 - n.t0 - n.dur));
      if (p <= 0 || fade <= 0.003) return;
      const pts = ring.map(q => F.geo(q[0], q[1])); const c = polyLen(pts), L = c[c.length - 1];
      ctx.save(); ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.strokeStyle = n.color || '#FFFFFF'; ctx.globalAlpha = 0.95 * fade; ctx.lineWidth = fin(n.lw, 2.2);
      shadow(ctx, 'rgba(255,255,255,0.7)', 8, 0, 0);
      const head = L * p, tail = Math.max(0, head - L * fin(n.tail, 0.45));
      strokePoly(ctx, pts, c, tail, head);
      ctx.restore();
    } };
};
// the DMZ: a dashed gold line drawn on west→east, optionally the 4 km band to scale, a white marker travelling along it
OPS.dmz = function (n) {
  const t1 = fin(n.t1, 1e9);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 5), tags: ['dmz'],
    mv: () => 0,
    draw(ctx, t, F) {
      const G = GEOD(); if (!G || !G.dmz) return;
      const pts = G.dmz.map(q => F.geo(q[0], q[1])), c = polyLen(pts), L = c[c.length - 1];
      const p = ease('inOutSine', cl((t - n.t0) / fin(n.dur, 1.2))), fade = 1 - cl((t - t1) / 0.3); if (p <= 0 || fade <= 0.003) return;
      const lat = 38.3, bandPx = fin(n.band_km, 4) * F.kmPx(lat) * fin(n.band_k, 1);
      ctx.save(); ctx.lineJoin = 'round'; ctx.lineCap = 'butt'; ctx.globalAlpha = fade;
      if (n.band !== false) {                                   // the buffer zone itself, to scale
        const ba = fin(n.band_a, 0.30) * sstep((t - n.t0 - 0.2) / 0.8); ctx.strokeStyle = `rgba(242,193,78,${ba})`; ctx.lineWidth = Math.max(bandPx, 2.2); strokePoly(ctx, pts, c, 0, L * p); }
      shadow(ctx, 'rgba(255,200,70,0.55)', 9, 0, 0);
      ctx.strokeStyle = T.goldHi; ctx.lineWidth = fin(n.lw, 2.2); ctx.setLineDash([9, 6]); ctx.lineDashOffset = -((t - n.t0) * 22);
      strokePoly(ctx, pts, c, 0, L * p); ctx.setLineDash([]); noShadow(ctx);
      if (n.marker !== false) {                                 // the white chevron marker (the reference's ship) running the line, forever
        const mt = fin(n.marker_t0, n.t0 + 0.6), per = fin(n.marker_per, 5.2), u = ((t - mt) / per) % 1, mp = t < mt ? 0 : (u < 0 ? u + 1 : u);
        if (t >= mt) { const q = polyAt(pts, c, (L * p) * mp), s = fin(n.marker_size, 9);
          ctx.save(); ctx.translate(q.x, q.y); ctx.rotate(q.ang); ctx.fillStyle = T.ship; shadow(ctx, 'rgba(0,0,0,0.6)', 5, 0, 2);
          ctx.beginPath(); ctx.moveTo(s * 1.2, 0); ctx.lineTo(-s * 0.9, -s * 0.62); ctx.lineTo(-s * 0.55, 0); ctx.lineTo(-s * 0.9, s * 0.62); ctx.closePath(); ctx.fill(); ctx.restore(); }
      }
      ctx.restore();
    } };
};
// a width dimension across the DMZ band: two ticks + a label that counts up (design px, anchored at the band's mid-point)
OPS.bandDim = function (n) {
  const t1 = fin(n.t1, 1e9);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 7), tags: ['dim'],
    draw(ctx, t, F) {
      const G = GEOD(); if (!G || !G.dmz) return; const p = cl((t - n.t0) / 0.7), fade = 1 - cl((t - t1) / 0.3); if (p <= 0) return;
      const ll = n.at || [127.6, 38.28], g = F.geo(ll[0], ll[1]), half = fin(n.band_km, 4) * F.kmPx(ll[1]) * 0.5 * fin(n.band_k, 1), e = EASE.outCubic(p);
      // perpendicular to the local DMZ direction (west→east slopes up to the north-east): use the segment under `at`
      let best = 1e9, ang = -0.5;
      const pts = G.dmz.map(q => F.geo(q[0], q[1])); for (let i = 1; i < pts.length; i++) { const mx = (pts[i][0] + pts[i - 1][0]) / 2, my = (pts[i][1] + pts[i - 1][1]) / 2, d = Math.hypot(mx - g[0], my - g[1]);
        if (d < best) { best = d; ang = Math.atan2(pts[i][1] - pts[i - 1][1], pts[i][0] - pts[i - 1][0]); } }
      const nx = -Math.sin(ang), ny = Math.cos(ang), ext = fin(n.ext, 40) * e, ax = g[0] + nx * half, ay = g[1] + ny * half, bx = g[0] - nx * half, by = g[1] - ny * half;
      ctx.save(); ctx.globalAlpha = fade; ctx.strokeStyle = T.white; ctx.fillStyle = T.white; ctx.lineWidth = 1.7; shadow(ctx, 'rgba(0,0,0,0.65)', 5, 0, 1);
      const tk = 8, tx = Math.cos(ang) * tk, ty = Math.sin(ang) * tk;
      for (const [px, py, s] of [[ax, ay, 1], [bx, by, -1]]) {            // |→ ←|  : arrows come from outside and meet the band edges
        ctx.beginPath(); ctx.moveTo(px + nx * s * ext, py + ny * s * ext); ctx.lineTo(px, py); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(px - tx, py - ty); ctx.lineTo(px + tx, py + ty); ctx.stroke();
        arrowHead(ctx, px, py, Math.atan2(-ny * s, -nx * s), 7.5); }
      if (n.from) { const lp = EASE.outCubic(cl((t - n.t0 - 0.25) / 0.6)); if (lp > 0) { const tx2 = g[0] - nx * (half + ext + 6), ty2 = g[1] - ny * (half + ext + 6); ctx.beginPath(); ctx.moveTo(n.from[0], n.from[1]); ctx.lineTo(mix(n.from[0], tx2, lp), mix(n.from[1], ty2, lp)); ctx.lineWidth = 1.3; ctx.stroke(); ctx.beginPath(); ctx.arc(n.from[0], n.from[1], 3, 0, TAU); ctx.fill(); } }
      ctx.restore();
    } };
};

// ══ part 3 · shared ops: blueprint ground, big numbers, photo insets + leaders, vignette ═════════════════════════════════════════════
let _weave = null;
function weavePat(ctx) {
  if (!_weave) { const c = mkc(8, 8), x = c.getContext('2d'); x.fillStyle = 'rgba(255,255,255,0.045)'; x.fillRect(0, 0, 8, 1); x.fillRect(0, 0, 1, 8);
    x.fillStyle = 'rgba(0,0,30,0.06)'; x.fillRect(0, 4, 8, 1); x.fillRect(4, 0, 1, 8); _weave = c; }
  return ctx.createPattern(_weave, 'repeat');
}
// the blueprint ground: ultramarine radial gradient + weave + grid (world space: it moves with the camera) + vignette
function bpGround(ctx, F, a, o) {
  o = o || {}; a = fin(a, 1); if (a <= 0.003) return;
  ctx.save(); ctx.globalAlpha *= cl(a);
  const g = ctx.createRadialGradient(480, 235, 0, 480, 250, 640); g.addColorStop(0, T.g0); g.addColorStop(0.5, T.g1); g.addColorStop(1, T.g2);
  ctx.fillStyle = g; ctx.fillRect(0, 0, 960, 540);
  ctx.fillStyle = weavePat(ctx); ctx.fillRect(0, 0, 960, 540);
  if (o.grid !== false && F.cam && F.kind !== 'map') {                // the grid belongs to the world
    const c = F.cam, z = c.z, gs = fin(o.cell, 60);
    const x0 = c.x - 480 / z, x1 = c.x + 480 / z, y0 = c.y - 270 / z, y1 = c.y + 270 / z;
    ctx.lineWidth = 1; const sx = x => 480 + (x - c.x) * z, sy = y => 270 + (y - c.y) * z;
    for (let gx = Math.floor(x0 / gs) * gs; gx <= x1; gx += gs) { const major = ((gx / gs) % 4 + 4) % 4 === 0; ctx.strokeStyle = `rgba(${T.gridc},${major ? 0.17 : 0.085})`;
      ctx.beginPath(); ctx.moveTo(Math.round(sx(gx)) + 0.5, 0); ctx.lineTo(Math.round(sx(gx)) + 0.5, 540); ctx.stroke(); }
    for (let gy = Math.floor(y0 / gs) * gs; gy <= y1; gy += gs) { const major = ((gy / gs) % 4 + 4) % 4 === 0; ctx.strokeStyle = `rgba(${T.gridc},${major ? 0.17 : 0.085})`;
      ctx.beginPath(); ctx.moveTo(0, Math.round(sy(gy)) + 0.5); ctx.lineTo(960, Math.round(sy(gy)) + 0.5); ctx.stroke(); }
  }
  const v = ctx.createRadialGradient(480, 270, 250, 480, 270, 700); v.addColorStop(0, 'rgba(4,2,30,0)'); v.addColorStop(1, 'rgba(4,2,30,0.62)'); ctx.fillStyle = v; ctx.fillRect(0, 0, 960, 540);
  ctx.restore();
}
OPS.bpGround = function (n) {
  const k = normKeys(n.a || [[0, 1]]);
  return { id: n.id || 'bp_ground', t0: n.t0, t1: n.t1, z: fin(n.z, 0), tags: ['ground'], draw(ctx, t, F) { bpGround(ctx, F, kv(k, t, 1), n); } };
};
OPS.vignette = function (n) {
  return { id: n.id || 'vig', t0: n.t0, t1: n.t1, z: 90, draw(ctx, t, F) {
    const v = ctx.createRadialGradient(480, 270, 300, 480, 270, 720); v.addColorStop(0, 'rgba(4,3,24,0)'); v.addColorStop(1, `rgba(4,3,24,${fin(n.a, 0.5)})`); ctx.fillStyle = v; ctx.fillRect(0, 0, 960, 540); } };
};
// a screen-space wash: the blueprint ground over whatever is below, alpha keyed (BL: map → blue ground → map)
OPS.wash = function (n) {
  const k = normKeys(n.a);
  return { id: n.id, t0: n.t0, t1: n.t1, z: fin(n.z, 20), tags: ['wash'], draw(ctx, t, F) { const a = kv(k, t, 0); if (a <= 0.003) return;
    const FF = Object.assign({}, F, { kind: 'bp', cam: { x: 480 + t * 11, y: 270 + t * 4, z: 1 } }); bpGround(ctx, FF, a, { grid: true }); } };
};

// ── big number + caption (count-up / digits), the reference's "23M PEOPLE", "130 KM", "1993" ────────────────────────────────────
function fmtInt(v) { return String(Math.round(v)); }
function fmtNum(v, dec, group) { let s = dec ? v.toFixed(dec) : String(Math.round(v)); if (group) { const [i, d] = s.split('.'); s = i.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (d ? '.' + d : ''); } return s; }
OPS.number = function (n) {
  const t1 = fin(n.t1, 1e9), size = fin(n.size, 104), enter = n.enter || 'left', ed = fin(n.enter_dur, 0.5), xd = fin(n.exit_dur, 0.3);
  const cdur = fin(n.count_dur, 1.1), delay = fin(n.count_delay, 0.12), mode = n.mode || 'count';
  return { id: n.id, t0: n.t0, t1: t1 + xd + 0.05, z: fin(n.z, 30), tags: ['number'],
    mv: (t) => (t < n.t0 + ed ? 40 : 0),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return;
      const pe = EASE.outCubic(cl(age / ed)), px = cl((t1 - t) / xd), a = cl(age / (ed * 0.6)) * cl(px);
      if (a <= 0.003) return;
      const dir = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1], pop: [0, 0] }[enter] || [0, 0], dist = fin(n.enter_dist, 90);
      const ox = dir[0] * dist * (1 - pe) + (px < 1 ? dir[0] * -30 * (1 - px) * 0 : 0), oy = dir[1] * dist * (1 - pe) + (1 - px) * 14;
      const sc = enter === 'pop' ? 0.7 + 0.3 * EASE.outBack(cl(age / ed)) : 1 - 0.04 * (1 - pe);
      let s;
      const tf = Q.tf != null ? Q.tf : t, cage = tf - n.t0, cp = cl((cage - delay) / cdur);          // digits follow the FRAME time (no ghost digits in the shutter blend)
      let alphas = null, dys = null;
      if (mode === 'digits') {                                                                     // all digits are laid out from the first frame (no re-centring); each fades in + rises 10 px
        s = String(n.to); const L = s.length, per = cdur / Math.max(1, L), fd = fin(n.digit_fade, 0.2); alphas = []; dys = [];
        for (let k = 0; k < L; k++) { const q = cl((cage - delay - k * per) / fd), e = EASE.outCubic(q); alphas.push(e); dys.push((1 - e) * size * 0.14); } }
      else { const v = mix(fin(n.from, 0), n.to, ease(n.ease || 'outCubic', cp)); s = (n.prefix || '') + fmtNum(v, n.dec, n.group); }
      if (mode !== 'digits') s += (n.suffix || '');
      ctx.save(); ctx.globalAlpha *= a; ctx.translate(n.x + ox, n.y + oy); ctx.scale(sc, sc); CUR.s *= sc;
      const land = cp >= 1 ? 1 + 0.05 * bell(cl((cage - delay - cdur) / 0.35)) + 0.011 * Math.sin(Math.max(0, cage - delay - cdur) * 2.6) : 1;        // tiny pulse when the count lands, then a slow breath (never a still number)
      ctx.scale(land, land); CUR.s *= land;
      const w = drawNum(ctx, s, 0, 0, size, { align: n.align || 'center', alphas, dys });
      if (n.caption) {                                                                           // the caption is TYPED while the number counts (the reference types "M" → "METRES"), left-aligned to the number
        const full = String(n.caption).toUpperCase(), typed = n.cap_type !== false, dg = mode === 'digits';
        const cc = typed ? cl((cage - (dg ? 0.12 : delay * 0.5)) / (dg ? 0.7 : Math.max(0.3, cdur * 0.85))) : 1, k = typed ? Math.min(full.length, Math.ceil(full.length * cc - 1e-6)) : full.length;
        if (k > 0) { const left = n.cap_align ? n.cap_align === 'left' : typed, x0 = left ? (n.align === 'left' ? 0 : n.align === 'right' ? -w : -w / 2) : (n.align === 'left' ? w / 2 : n.align === 'right' ? -w / 2 : 0);
          caption(ctx, full.slice(0, k), x0 + fin(n.cap_dx, 0), size * fin(n.cap_gap, 0.43), size * fin(n.cap_size, 0.27), { align: left ? 'left' : 'center' }); }
      }
      ctx.restore();
    } };
};

// ── photo inset: white-framed card (+ optional tag, leader, ken-burns) ─────────────────────────────────────────────────────────
// n: {img, t0, t1, x, y (centre) | lon, lat + dx, dy (offset of the centre from the place), w, h, rot, enter: right|left|up|down|pop, enter_dur,
//     kb: slow zoom, tag: text, tag_dx, tag_dy, tag_t0, leader: bool}
OPS.inset = function (n) {
  const t1 = fin(n.t1, 1e9), ed = fin(n.enter_dur, 0.55), xd = 0.35, w = fin(n.w, 190), h = fin(n.h, 130), kb = fin(n.kb, 0.05);
  return { id: n.id, t0: n.t0, t1: t1 + xd + 0.05, z: fin(n.z, 12), tags: ['photo'],
    mv: t => (t < n.t0 + ed ? 30 : 0),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return;
      const pe = EASE.outQuint(cl(age / ed)), px = cl((t1 - t) / xd), a = cl(age / (ed * 0.5)) * px; if (a <= 0.003) return;
      const base = n.lon !== undefined ? F.geo(n.lon, n.lat) : [n.x, n.y];
      const cx = base[0] + fin(n.dx, 0), cy = base[1] + fin(n.dy, 0);
      const dir = { right: [1, 0], left: [-1, 0], up: [0, -1], down: [0, 1], pop: [0, 0] }[n.enter || 'right'];
      const ox = dir[0] * 150 * (1 - pe), oy = dir[1] * 120 * (1 - pe) + (1 - px) * 16;
      const sc = (n.enter === 'pop' ? 0.6 + 0.4 * EASE.outBack(cl(age / ed)) : 1) * (1 - 0.1 * (1 - pe));
      const tilt = fin(n.rot, -3) + (1 - pe) * -5;
      // leader first (under the card)
      if (n.tag && n.leader !== false) {
        const tipx = base[0] + fin(n.tag_dx, 0), tipy = base[1] + fin(n.tag_dy, 0), lp = cl((t - fin(n.tag_t0, n.t0 + 0.25)) / 0.4);
        if (lp > 0) { const ex = cx + ox - w / 2 + 6, ey = cy + oy - h / 2 + 6, lx = mix(tipx, ex, EASE.outCubic(lp)), ly = mix(tipy, ey, EASE.outCubic(lp));
          ctx.save(); ctx.globalAlpha = a * 0.95; ctx.strokeStyle = '#F2F3F8'; ctx.lineWidth = 1.5; shadow(ctx, 'rgba(0,0,0,0.5)', 4, 0, 1);
          ctx.beginPath(); ctx.moveTo(tipx, tipy); ctx.lineTo(lx, ly); ctx.stroke(); ctx.fillStyle = '#F2F3F8'; ctx.beginPath(); ctx.arc(tipx, tipy, 3.2, 0, TAU); ctx.fill(); ctx.restore(); }
      }
      const drift = Math.sin((t - n.t0) * 0.9) * 1.6;
      drawPhoto(ctx, QA.img[n.img], cx + ox, cy + oy + drift, w, h, { rot: tilt, scale: sc, a, frame: fin(n.frame, 6), zoom: 1 + kb * cl(age / 5), focus: n.focus, zx: n.zx, zy: n.zy });
      if (n.tag) { const p = tagPopT(t, fin(n.tag_t0, n.t0 + 0.2), t1); if (p) drawTag(ctx, n.tag, base[0] + fin(n.tag_dx, 0), base[1] + fin(n.tag_dy, 0), { size: fin(n.tag_size, 23), scale: p.scale, a: p.a, ptr: n.ptr }); }
    } };
};

// ══ part 4 · blueprint panel: gold title, flat-vector landmark (Ryugyong pyramid / spire tower), waffle grid, dimension line ═══════════
const mixRgb = (a, b, p) => [a[0] + (b[0] - a[0]) * p, a[1] + (b[1] - a[1]) * p, a[2] + (b[2] - a[2]) * p];
const rgbS = c => `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;
const GOLD = [221, 176, 62], TEAL = [49, 162, 173];

// ── the landmark: a flat-vector pyramid tower (type 'pyramid': truncated pyramid + crown + antenna; 'spire': stepped setbacks) ─────────────────
// (cx, by) = centre of the base / ground y, H = height (px). o: {lights 0..1, shine 0..1|null, solidY (screen y below which it is solid; null = all solid), wire 0..1, a}
function drawLandmark(ctx, cx, by, H, o) {
  o = o || {}; const a = fin(o.a, 1); if (a <= 0.003) return;
  const slabH = 0.030 * H, slabW = 0.34 * H, yb = by - slabH, ridge = cx - 0.012 * H;
  const bodyTop = 0.80 * H, wb = 0.125 * H, wt = 0.028 * H, fl = 0.075 * H, fw = 0.034 * H;            // fl/fw: the flared foot (the three wings)
  const yt = by - bodyTop, yc = by - 0.905 * H, wc = 0.021 * H, ya = by - H, yf = yb - fl;
  const hw = y => y > yf ? wb + fw * ((y - yf) / (yb - yf)) ** 1.6 : wb + (wt - wb) * ((yf - y) / (yf - yt));      // half width at screen y
  const lightsN = 5, tiers = [0.085, 0.24, 0.395, 0.54, 0.675];
  const solidY = o.solidY == null ? -1e9 : o.solidY;
  ctx.save(); ctx.globalAlpha *= a;
  ctx.save(); ctx.fillStyle = 'rgba(2,2,30,0.42)'; ctx.beginPath(); ctx.ellipse(cx, by + 3, slabW * 0.62, 0.014 * H, 0, 0, TAU); ctx.fill(); ctx.restore();
  const faces = () => {
    const L = new Path2D(), R = new Path2D(), N = 14;
    L.moveTo(cx - wb - fw, yb);
    for (let i = 1; i <= N; i++) { const y = yb - fl * i / N; L.lineTo(cx - hw(y), y); }          // flared left edge up to the start of the straight edge
    L.lineTo(cx - wt, yt); L.lineTo(ridge, yt); L.lineTo(ridge, yb); L.closePath();
    R.moveTo(ridge, yb); R.lineTo(ridge, yt); R.lineTo(cx + wt, yt);
    for (let i = N; i >= 0; i--) { const y = yb - fl * i / N; R.lineTo(cx + hw(y), y); }
    R.closePath();
    return [L, R];
  };
  const [FL, FR] = faces();
  const solid = () => {
    const sg = ctx.createLinearGradient(0, yb, 0, by); sg.addColorStop(0, '#E4E7F4'); sg.addColorStop(1, '#B0B7D0'); ctx.fillStyle = sg;
    ctx.beginPath(); rrect(ctx, cx - slabW / 2, yb, slabW, slabH, 2); ctx.fill();
    let g = ctx.createLinearGradient(cx - wb, 0, ridge, 0); g.addColorStop(0, '#CBD0E6'); g.addColorStop(1, '#F4F5FB'); ctx.fillStyle = g; ctx.fill(FL);
    g = ctx.createLinearGradient(ridge, 0, cx + wb, 0); g.addColorStop(0, '#B4BBD8'); g.addColorStop(1, '#8A92BA'); ctx.fillStyle = g; ctx.fill(FR);
    ctx.lineWidth = Math.max(0.6, 0.0019 * H); ctx.strokeStyle = 'rgba(16,17,58,0.22)';
    const nf = fin(o.floor_lines, 35); ctx.beginPath();
    for (let j = 1; j < nf; j++) { const y = yb - (yb - yt) * j / nf, w = hw(y); ctx.moveTo(cx - w, y); ctx.lineTo(cx + w, y); }
    ctx.stroke();
    if (o.shine != null && o.shine > -0.2 && o.shine < 1.2) {                          // a shine band sweeping across the faces
      ctx.save(); const cp = new Path2D(); cp.addPath(FL); cp.addPath(FR); ctx.clip(cp);
      const sx = mix(cx - wb * 1.6, cx + wb * 1.6, o.shine), bw = wb * 0.40;
      const sg2 = ctx.createLinearGradient(sx - bw, 0, sx + bw, 0); sg2.addColorStop(0, 'rgba(255,255,255,0)'); sg2.addColorStop(0.5, 'rgba(255,255,255,0.55)'); sg2.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.transform(1, 0, -0.25, 1, 0.25 * (yb + yt) / 2, 0); ctx.fillStyle = sg2; ctx.fillRect(sx - bw, ya, bw * 2, by - ya); ctx.restore();
    }
    ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(1, 0.0032 * H); ctx.lineJoin = 'round';
    ctx.beginPath(); ctx.moveTo(ridge, yb); ctx.lineTo(ridge, yt); ctx.stroke(); ctx.stroke(FL); ctx.stroke(FR);
    const lit = fin(o.lights, 1) * lightsN;                                             // teal window pairs, lighting from the base upwards
    tiers.forEach((f, j) => {
      const y = yb - (yb - yt) * f, w = hw(y), k = w / wb, ww = 0.0125 * H * (0.6 + 0.4 * k), hh = 0.05 * H * (0.7 + 0.3 * k), mx = (cx - w + ridge) / 2;
      const on = cl(lit - j), col = mixRgb([40, 118, 130], [88, 200, 210], on);
      ctx.save(); if (on > 0.05) shadow(ctx, 'rgba(88,200,210,0.85)', 9 * on, 0, 0);
      ctx.fillStyle = rgbS(col); ctx.fillRect(mx - ww * 1.35, y - hh / 2, ww, hh); ctx.fillRect(mx + ww * 0.35, y - hh / 2, ww, hh); ctx.restore();
    });
    const cg = ctx.createLinearGradient(cx - wt, 0, cx + wt, 0); cg.addColorStop(0, '#F1F2F9'); cg.addColorStop(0.55, '#C9CEE3'); cg.addColorStop(1, '#8F97BC'); ctx.fillStyle = cg;
    ctx.beginPath(); ctx.moveTo(cx - wt, yt); ctx.lineTo(cx + wt, yt); ctx.lineTo(cx + wc, yc); ctx.lineTo(cx - wc, yc); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(1, 0.0028 * H); ctx.stroke();
    ctx.fillStyle = T.gold; ctx.fillRect(cx - wt * 1.05, yt - 0.006 * H, wt * 2.1, 0.011 * H);
    ctx.fillStyle = rgbS(mixRgb([40, 118, 130], [88, 200, 210], cl(lit - 4.2))); ctx.fillRect(cx - wt * 0.5, yt - 0.052 * H, wt * 1.0, 0.026 * H);
    ctx.fillStyle = '#E4E6F4'; ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(0.8, 0.002 * H);
    ctx.beginPath(); ctx.rect(cx - 0.0042 * H, ya, 0.0084 * H, yc - ya); ctx.fill(); ctx.stroke();
    ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(cx, ya, 0.0125 * H, 0, TAU); ctx.fill();
  };
  const wire = () => {
    ctx.strokeStyle = 'rgba(238,240,255,0.92)'; ctx.lineWidth = Math.max(1, 0.0034 * H); ctx.lineJoin = 'round';
    ctx.beginPath(); ctx.rect(cx - slabW / 2, yb, slabW, slabH); ctx.stroke(); ctx.stroke(FL); ctx.stroke(FR);
    ctx.strokeStyle = 'rgba(238,240,255,0.34)'; ctx.lineWidth = Math.max(0.6, 0.002 * H); ctx.beginPath();
    const nf = fin(o.floor_lines, 35); for (let j = 1; j < nf; j++) { const y = yb - (yb - yt) * j / nf, w = hw(y); ctx.moveTo(cx - w, y); ctx.lineTo(cx + w, y); } ctx.stroke();
    ctx.strokeStyle = 'rgba(238,240,255,0.92)'; ctx.lineWidth = Math.max(1, 0.0034 * H); ctx.beginPath(); ctx.moveTo(cx - wt, yt); ctx.lineTo(cx - wc, yc); ctx.lineTo(cx + wc, yc); ctx.lineTo(cx + wt, yt);
    ctx.moveTo(cx, yc); ctx.lineTo(cx, ya); ctx.stroke(); ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(cx, ya, 0.0125 * H, 0, TAU); ctx.fill();
  };
  if (solidY < -1e8) solid();
  else {
    ctx.save(); ctx.beginPath(); ctx.rect(cx - H, solidY, 2 * H, by + 10 - solidY); ctx.clip(); solid(); ctx.restore();
    ctx.save(); ctx.beginPath(); ctx.rect(cx - H, ya - 20, 2 * H, solidY - ya + 20); ctx.clip(); wire(); ctx.restore();
    if (solidY > ya && solidY < by) {                                                  // the construction line: a gold glow across the building
      const w = hw(Math.min(yb, Math.max(yt, solidY))) * 1.5 + 0.03 * H; ctx.save(); shadow(ctx, 'rgba(255,200,70,0.9)', 10, 0, 0); ctx.strokeStyle = T.goldHi; ctx.lineWidth = 2.2;
      ctx.beginPath(); ctx.moveTo(cx - w, solidY); ctx.lineTo(cx + w, solidY); ctx.stroke(); ctx.restore(); }
  }
  ctx.restore();
}
function landmarkY(H, f) { return 0; }

// ── gold title (Anton, vertical gold gradient, soft shadow, travelling shine) ─────────────────────────────────────────────────────────
function fitTitle(lines, size, maxW) { let w = 0; for (const l of lines) w = Math.max(w, measure(FONT.title, size, l, size * 0.004)); return w > maxW ? size * maxW / w : size; }
function drawTitle(ctx, lines, cx, cy, size, o) {
  o = o || {}; const lh = size * fin(o.lead, 1.06), n = lines.length, capH = size * 0.88;
  lines.forEach((l, i) => {
    const y = cy + (i - (n - 1) / 2) * lh + capH / 2 + fin(o.dy && o.dy[i], 0), a = fin(o.a && o.a[i], 1); if (a <= 0.003) return;
    txt(ctx, l, cx, y, { face: FONT.title, size, align: 'center', track: size * 0.004, a, capH: 0.88,
      grad: [[0, T.goldHi], [0.5, T.gold], [1, T.goldLo]], shadow: ['rgba(3,2,34,0.5)', size * 0.06, size * 0.03, size * 0.045] });
    if (o.shine != null && o.shine > -0.3 && o.shine < 1.3) {             // a bright band sweeping over the letters (additive: only inside the glyphs)
      const wd = measure(FONT.title, size, l, size * 0.004), x0 = cx - wd / 2, p = o.shine, bw = wd * 0.16;
      ctx.save(); ctx.globalCompositeOperation = 'lighter'; ctx.globalAlpha *= a; const g = ctx.createLinearGradient(x0 + wd * p - bw, 0, x0 + wd * p + bw, 0);
      g.addColorStop(0, 'rgba(255,230,150,0)'); g.addColorStop(0.5, 'rgba(255,236,170,0.45)'); g.addColorStop(1, 'rgba(255,230,150,0)'); ctx.fillStyle = g;
      ctx.font = fontOf(FONT.title, size); ctx.letterSpacing = size * 0.004 + 'px'; ctx.textAlign = 'center'; ctx.fillText(l, cx, y); ctx.restore();
    }
  });
}
OPS.title = function (n) {
  const t1 = fin(n.t1, 1e9), dd = fin(n.drop_dur, 0.5), shines = n.shines || []; let size = null;                       // the fit is measured on the first draw (the brand face is loaded by then)
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 4), space: 'world', tags: ['title'],
    mv: t => (t < n.t0 + dd ? 500 : 0),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return; if (size == null) size = fitTitle(n.lines, fin(n.size, 215), fin(n.max_w, 870));
      const dy = [], al = []; n.lines.forEach((l, i) => { const p = cl((age - (n.lines.length - 1 - i) * fin(n.lag, 0.3)) / dd), e = EASE.outCubic(p); dy.push(-(1 - e) * 640); al.push(cl(p * 6)); });   // the LAST line falls first, the others follow 0.3 s apart (reference)
      let sh = null; for (const s of shines) { const p = (t - s) / 0.9; if (p > -0.3 && p < 1.3) sh = p; }
      drawTitle(ctx, n.lines, n.x, n.y, size, { dy, a: al, shine: sh, lead: n.lead });
    } };
};
OPS.landmark = function (n) {
  const t1 = fin(n.t1, 1e9), rd = fin(n.rise_dur, 0.8), H = fin(n.H, 440), xk = compileK({ x: n.xk || [[0, n.x]] }).x, hk = n.solid ? normKeys(n.solid) : null, shines = n.shines || [];
  const lk = normKeys(n.lights || [[0, 1]]), ak = normKeys(n.a || [[0, 1]]);
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 6), space: 'world', tags: ['landmark'],
    mv: t => (t < n.t0 + rd ? 400 : 0),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return;
      const e = EASE.outCubic(cl(age / rd)), by = n.by + (1 - e) * (H + 60), x = kv(xk, t, n.x);
      let sh = null; for (const s of shines) { const p = (t - s) / 1.1; if (p > -0.2 && p < 1.2) sh = p; }
      const sy = hk ? kv(hk, t, 1) : null;                                // 0 = all wire … 1 = all solid (fraction of the height built)
      drawLandmark(ctx, x, by, H, { type: n.type, lights: kv(lk, t, 1), shine: sh, a: kv(ak, t, 1) * cl(age * 8),
        solidY: sy == null || sy >= 0.999 ? null : (n.by - H * 0.026) - (H * 0.974) * sy + (by - n.by), floor_lines: n.floor_lines });
    } };
};

// ── waffle grid (floors): rounded squares gold → teal, bottom row first; bracket + progress bar above ─────────────────────────────────────
OPS.waffle = function (n) {
  const cols = fin(n.cols, 15), rows = fin(n.rows, 7), cell = fin(n.cell, 24), gap = fin(n.gap, 6), pitch = cell + gap, W = cols * pitch - gap, Hh = rows * pitch - gap;
  const t1 = fin(n.t1, 1e9), f0 = n.fill_t0, fd = fin(n.fill_dur, 2.2), a0 = fin(n.appear_t0, n.t0), total = cols * rows;
  const prog = t => EASE.smooth(cl((t - f0) / fd));
  const op = { id: n.id, t0: n.t0, t1, z: fin(n.z, 8), space: 'world', tags: ['waffle'], prog,
    mv: () => 0,
    draw(ctx, t, F) {
      const x = n.x, y = n.y, filled = prog(t) * (total + 3), exd = fin(n.exit, 0.3); ctx.globalAlpha *= 1 - cl((t - (t1 - exd)) / exd);        // leaves with a fade; after the fill a light band keeps sweeping the squares (never a static grid)
      const fend = f0 + fd + 0.2;
      // bracket above the grid (dashed gold with end ticks) + teal progress bar
      const bp = EASE.outCubic(cl((t - a0 - 0.1) / 0.55)), by = y - 26;
      if (bp > 0) { ctx.save(); ctx.strokeStyle = T.gold; ctx.fillStyle = T.gold; ctx.lineWidth = 1.8; ctx.setLineDash([7, 5]);
        ctx.beginPath(); ctx.moveTo(x, by); ctx.lineTo(x + W * bp, by); ctx.stroke(); ctx.setLineDash([]);
        ctx.beginPath(); ctx.moveTo(x, by - 8); ctx.lineTo(x, by + 8); ctx.moveTo(x + W * bp, by - 8); ctx.lineTo(x + W * bp, by + 8); ctx.stroke(); ctx.restore(); }
      const pp = prog(t); if (bp > 0.5) { ctx.save(); ctx.fillStyle = T.teal; shadow(ctx, 'rgba(49,162,173,0.7)', 8, 0, 0); ctx.fillRect(x, y - 15, W * pp, 4.5); ctx.restore(); }
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
        const i = (rows - 1 - r) * cols + c, ap = cl((t - a0 - (rows - 1 - r) * 0.05 - c * 0.004) / 0.28); if (ap <= 0) continue;
        const f = cl((filled - i) / 5), pop = 1 + 0.16 * bell(f) * (f > 0 && f < 1 ? 1 : 0), sc = EASE.outBack(ap) * pop;
        let col = mixRgb(hexRgb(T.gold), hexRgb(T.teal), EASE.smooth(f)); const cx = x + c * pitch + cell / 2, cy = y + r * pitch + cell / 2;
        if (t > fend) { const ph = (((t - fend) * 0.55 - (c + (rows - r)) / (cols + rows)) % 1 + 1) % 1, gl = ph < 0.22 ? Math.sin(Math.PI * ph / 0.22) : 0; col = mixRgb(col, [255, 255, 255], 0.38 * gl); }
        ctx.save(); ctx.globalAlpha *= cl(ap * 3); ctx.translate(cx, cy); ctx.scale(sc, sc); ctx.fillStyle = rgbS(col);
        ctx.beginPath(); rrect(ctx, -cell / 2, -cell / 2, cell, cell, cell * 0.24); ctx.fill();
        ctx.fillStyle = 'rgba(255,255,255,0.20)'; ctx.beginPath(); rrect(ctx, -cell / 2 + 2, -cell / 2 + 2, cell - 4, cell * 0.34, cell * 0.16); ctx.fill(); ctx.restore();
      }
    } };
  return op;
};
OPS.groundLine = function (n) {
  const t1 = fin(n.t1, 1e9);
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 3), space: 'world', tags: ['ground_line'],
    draw(ctx, t, F) {
      const p = EASE.outCubic(cl((t - n.t0) / fin(n.dur, 0.9))); if (p <= 0) return;
      const x0 = n.x0, x1 = x0 + (n.x1 - x0) * p;
      ctx.save(); ctx.strokeStyle = n.color || '#7CB4DF'; ctx.lineWidth = fin(n.lw, 3.2); shadow(ctx, 'rgba(124,180,223,0.5)', 6, 0, 0);
      ctx.beginPath(); ctx.moveTo(x0, n.y); ctx.lineTo(x1, n.y); ctx.stroke();
      if (n.seg) { noShadow(ctx); ctx.strokeStyle = T.teal; ctx.lineWidth = fin(n.lw, 3.2) + 2; const a = n.seg[0], b = a + (n.seg[1] - a) * cl((t - n.t0 - 0.3) / 0.7); ctx.beginPath(); ctx.moveTo(a, n.y); ctx.lineTo(b, n.y); ctx.stroke(); }
      ctx.restore();
    } };
};
// vertical (or any) dimension line that measures as it grows; head position = ease(progress). n: {x0,y0 → x1,y1 (world), t0, dur, ease, label (drawn by a number op)}
OPS.dimension = function (n) {
  const t1 = fin(n.t1, 1e9), ez = n.ease || 'outCubic', dur = fin(n.dur, 1.6), tk = fin(n.tick, 10);
  const op = { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 9), space: 'world', tags: ['dimension'],
    prog: t => ease(ez, cl((t - n.t0 - fin(n.delay, 0.1)) / dur)),
    mv: () => 0,
    draw(ctx, t, F) {
      const p = this.prog(t), fade = 1 - cl((t - t1) / 0.35); if (fade <= 0.003 || t < n.t0) return;
      const dx = n.x1 - n.x0, dy = n.y1 - n.y0, L = Math.hypot(dx, dy), ux = dx / L, uy = dy / L, nx = -uy, ny = ux;
      const hx = n.x0 + dx * p, hy = n.y0 + dy * p, ea = cl((t - n.t0) / 0.2);
      ctx.save(); ctx.globalAlpha *= fade * ea; ctx.strokeStyle = n.color || T.gold; ctx.fillStyle = n.color || T.gold; ctx.lineWidth = fin(n.lw, 2);
      shadow(ctx, 'rgba(255,200,70,0.45)', 6, 0, 0);
      ctx.beginPath(); ctx.moveTo(n.x0 + nx * tk, n.y0 + ny * tk); ctx.lineTo(n.x0 - nx * tk, n.y0 - ny * tk); ctx.stroke();           // foot tick
      ctx.setLineDash([8, 6]); ctx.lineDashOffset = -p * 40; ctx.beginPath(); ctx.moveTo(n.x0, n.y0); ctx.lineTo(hx, hy); ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(hx + nx * tk, hy + ny * tk); ctx.lineTo(hx - nx * tk, hy - ny * tk); ctx.stroke();                          // head tick
      arrowHead(ctx, hx, hy, Math.atan2(uy, ux), 8); ctx.restore();
    } };
  return op;
};
// two arrows converging on a point (the reference's "arrows on the spire"); n: {x, y (world target), t0, gap}
OPS.arrows = function (n) {
  const t1 = fin(n.t1, 1e9), gap = fin(n.gap, 14), len = fin(n.len, 64);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 10), space: 'world', tags: ['arrows'],
    draw(ctx, t, F) {
      const p = EASE.outCubic(cl((t - n.t0) / 0.6)), fade = 1 - cl((t - t1) / 0.3); if (p <= 0 || fade <= 0.003) return;
      const away = (1 - p) * 90 + Math.sin((t - n.t0) * 5) * 1.2 * p;
      ctx.save(); ctx.globalAlpha *= fade * cl(p * 3); ctx.strokeStyle = '#FFFFFF'; ctx.fillStyle = '#FFFFFF'; ctx.lineWidth = 2; shadow(ctx, 'rgba(0,0,30,0.6)', 5, 0, 1);
      for (const s of [-1, 1]) { const x1 = n.x + s * (gap + away), x0 = x1 + s * len; ctx.beginPath(); ctx.moveTo(x0, n.y); ctx.lineTo(x1 + (-s) * 0, n.y); ctx.stroke(); arrowHead(ctx, x1, n.y, s > 0 ? Math.PI : 0, 9); }
      ctx.restore();
    } };
};

// ══ part 5 · flat-vector icons (generic missile silhouettes, launcher truck) + icon row + card stack ═══════════════════════════════════
// Generic shapes, no logos / no real insignia. White + light-lavender faces, navy ring lines, gold accents (the same flat language as the tower).
const MISSILE = {                                  // proportions of the four classes (fractions of the height)
  srbm: { w: 0.175, nose: 0.21, fin: 0.13, bands: [0.50], stages: [] },
  mrbm: { w: 0.150, nose: 0.22, fin: 0.12, bands: [0.34, 0.60], stages: [] },
  irbm: { w: 0.132, nose: 0.21, fin: 0.105, bands: [0.28], stages: [0.50] },
  icbm: { w: 0.118, nose: 0.23, fin: 0.09, bands: [0.22], stages: [0.46, 0.68] },
};
// upright missile: (cx, by) = bottom centre of the nozzle, h = height; o.a alpha, o.glow 0..1 exhaust glow, o.build 0..1 (rise-reveal from the base)
function drawMissile(ctx, kind, cx, by, h, o) {
  o = o || {}; const M = MISSILE[kind] || MISSILE.srbm, a = fin(o.a, 1); if (a <= 0.003) return;
  const w = M.w * h, nz = 0.045 * h, y0 = by - nz, yn = by - h * (1 - M.nose), yt = by - h, build = fin(o.build, 1);
  ctx.save(); ctx.globalAlpha *= a;
  if (build < 1) { ctx.beginPath(); ctx.rect(cx - h, by - h * 1.2 * build - 4 + (1 - build) * 0, 2 * h, h * 1.2 * build + 40); ctx.clip(); }
  if (fin(o.glow, 0) > 0.01) { const g = ctx.createRadialGradient(cx, by + 4, 0, cx, by + 4, h * 0.34); g.addColorStop(0, `rgba(255,196,96,${0.36 * o.glow})`); g.addColorStop(1, 'rgba(255,160,40,0)'); ctx.fillStyle = g; ctx.fillRect(cx - h * 0.4, by - 10, h * 0.8, h * 0.5); }
  shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.020);                       // flat-vector sticker: a hard offset shadow, no blur
  // fins (behind the body)
  const fh = M.fin * h, fw = w * 0.78; ctx.fillStyle = '#9AA2C6';
  for (const s of [-1, 1]) { ctx.beginPath(); ctx.moveTo(cx + s * w / 2, y0 - fh * 1.55); ctx.lineTo(cx + s * (w / 2 + fw), by + 2); ctx.lineTo(cx + s * w / 2, by - nz * 0.4); ctx.closePath(); ctx.fill(); }
  // body (stage widths: an upper stage is narrower)
  const bodyW = i => (M.stages.length && i < M.stages.length ? 1 : 1);
  const g = ctx.createLinearGradient(cx - w / 2, 0, cx + w / 2, 0); g.addColorStop(0, '#F6F7FC'); g.addColorStop(0.45, '#E3E6F2'); g.addColorStop(0.78, '#B9BFD9'); g.addColorStop(1, '#9199BD');
  ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(cx - w / 2, y0); ctx.lineTo(cx - w / 2, yn);
  ctx.quadraticCurveTo(cx - w * 0.46, yt + (yn - yt) * 0.34, cx, yt); ctx.quadraticCurveTo(cx + w * 0.46, yt + (yn - yt) * 0.34, cx + w / 2, yn); ctx.lineTo(cx + w / 2, y0); ctx.closePath(); ctx.fill(); noShadow(ctx);
  ctx.lineWidth = Math.max(1.4, h * 0.008); ctx.strokeStyle = T.navy; ctx.stroke();
  // stage rings + gold bands
  ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(1.2, h * 0.007);
  for (const f of M.stages) { const y = by - h * f; ctx.beginPath(); ctx.moveTo(cx - w / 2, y); ctx.lineTo(cx + w / 2, y); ctx.stroke(); }
  for (const f of M.bands) { const y = by - h * f, bh = h * 0.032; ctx.fillStyle = T.gold; ctx.fillRect(cx - w / 2, y - bh / 2, w, bh); ctx.strokeRect(cx - w / 2, y - bh / 2, w, bh); }
  // nose seam + tip dot, nozzle
  ctx.beginPath(); ctx.moveTo(cx - w / 2, yn); ctx.lineTo(cx + w / 2, yn); ctx.stroke();
  ctx.fillStyle = '#232650'; ctx.beginPath(); ctx.moveTo(cx - w * 0.36, y0); ctx.lineTo(cx + w * 0.36, y0); ctx.lineTo(cx + w * 0.26, by); ctx.lineTo(cx - w * 0.26, by); ctx.closePath(); ctx.fill();
  ctx.restore();
}

// launcher truck, side view facing right. (cx, gy) = centre of the truck at ground level, w = overall width. o: {erect 0..1 (missile angle 0..maxAngle), a, glow, wheel (rotation phase)}
function drawLauncher(ctx, cx, gy, w, o) {
  o = o || {}; const a = fin(o.a, 1); if (a <= 0.003) return;
  const s = w / 560, R = 22 * s;
  ctx.save(); ctx.globalAlpha *= a; ctx.translate(cx, gy); ctx.scale(s, s); CUR.s *= s;
  // ground shadow
  ctx.fillStyle = 'rgba(2,2,30,0.38)'; ctx.beginPath(); ctx.ellipse(0, 3, 300, 10, 0, 0, TAU); ctx.fill();
  // wheels: 6 axles
  const ax = [-235, -145, -55, 35, 125, 215], rot = fin(o.wheel, 0);
  for (const x of ax) {
    ctx.fillStyle = '#1A1C47'; ctx.beginPath(); ctx.arc(x, -22, 22, 0, TAU); ctx.fill();
    ctx.fillStyle = '#C7CBE0'; ctx.beginPath(); ctx.arc(x, -22, 12, 0, TAU); ctx.fill();
    ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(x, -22, 4.5, 0, TAU); ctx.fill();
    ctx.strokeStyle = '#2F3270'; ctx.lineWidth = 1.5; ctx.beginPath(); for (let k = 0; k < 5; k++) { const an = rot + k * TAU / 5; ctx.moveTo(x, -22); ctx.lineTo(x + Math.cos(an) * 10, -22 + Math.sin(an) * 10); } ctx.stroke();
  }
  // chassis beam + deck
  ctx.fillStyle = '#1E2050'; ctx.beginPath(); rrect(ctx, -268, -62, 520, 20, 6); ctx.fill();
  const dg = ctx.createLinearGradient(0, -86, 0, -62); dg.addColorStop(0, '#F1F2F9'); dg.addColorStop(1, '#B8BDD6'); ctx.fillStyle = dg; ctx.beginPath(); rrect(ctx, -270, -84, 408, 24, 5); shadow(ctx, 'rgba(8,6,70,0.92)', 0, 5, 7); ctx.fill(); noShadow(ctx);
  ctx.strokeStyle = T.navy; ctx.lineWidth = 1.6; ctx.stroke();
  // cab
  const cg = ctx.createLinearGradient(140, -140, 262, -62); cg.addColorStop(0, '#F4F5FB'); cg.addColorStop(1, '#BCC2DB'); ctx.fillStyle = cg;
  ctx.beginPath(); ctx.moveTo(146, -62); ctx.lineTo(146, -138); ctx.lineTo(206, -138); ctx.lineTo(240, -104); ctx.lineTo(266, -100); ctx.lineTo(266, -62); ctx.closePath(); shadow(ctx, 'rgba(8,6,70,0.92)', 0, 5, 7); ctx.fill(); noShadow(ctx);
  ctx.strokeStyle = T.navy; ctx.lineWidth = 1.8; ctx.stroke();
  ctx.fillStyle = T.teal; ctx.beginPath(); ctx.moveTo(158, -128); ctx.lineTo(204, -128); ctx.lineTo(230, -104); ctx.lineTo(158, -104); ctx.closePath(); ctx.fill(); ctx.stroke();
  ctx.fillStyle = 'rgba(255,255,255,0.32)'; ctx.beginPath(); ctx.moveTo(164, -126); ctx.lineTo(180, -126); ctx.lineTo(166, -106); ctx.lineTo(158, -106); ctx.closePath(); ctx.fill();
  ctx.fillStyle = T.gold; ctx.fillRect(258, -86, 8, 9);
  ctx.fillStyle = '#23265A'; ctx.fillRect(150, -92, 38, 3);
  // erector pivot + missile on the bed (transport position lying along the deck; erect lifts it about the rear pivot)
  const ang = -fin(o.erect, 0) * (o.max_angle || 22) * DEG, px = -250, py = -92, ml = 360, mr = 25;
  ctx.save(); ctx.translate(px, py); ctx.rotate(ang);
  if (fin(o.glow, 0) > 0.01) { const gg = ctx.createRadialGradient(-6, 0, 0, -6, 0, 70); gg.addColorStop(0, `rgba(255,200,90,${0.6 * o.glow})`); gg.addColorStop(1, 'rgba(255,160,40,0)'); ctx.fillStyle = gg; ctx.fillRect(-80, -70, 150, 140); }
  shadow(ctx, 'rgba(8,6,70,0.92)', 0, 4, 6);
  const mg = ctx.createLinearGradient(0, -mr, 0, mr); mg.addColorStop(0, '#F7F8FC'); mg.addColorStop(0.55, '#DDE1F0'); mg.addColorStop(1, '#9AA2C6');
  ctx.fillStyle = mg; ctx.beginPath(); ctx.moveTo(0, -mr); ctx.lineTo(ml - 80, -mr); ctx.quadraticCurveTo(ml - 18, -mr * 0.7, ml, 0); ctx.quadraticCurveTo(ml - 18, mr * 0.7, ml - 80, mr); ctx.lineTo(0, mr); ctx.closePath(); ctx.fill(); noShadow(ctx);
  ctx.strokeStyle = T.navy; ctx.lineWidth = 1.8; ctx.stroke();
  ctx.fillStyle = T.gold; for (const x of [70, 150]) { ctx.fillRect(x, -mr, 12, mr * 2); ctx.strokeRect(x, -mr, 12, mr * 2); }
  ctx.beginPath(); ctx.moveTo(ml - 80, -mr); ctx.lineTo(ml - 80, mr); ctx.moveTo(230, -mr); ctx.lineTo(230, mr); ctx.stroke();
  ctx.fillStyle = '#232650'; ctx.beginPath(); ctx.moveTo(0, -mr * 0.8); ctx.lineTo(-12, -mr * 0.55); ctx.lineTo(-12, mr * 0.55); ctx.lineTo(0, mr * 0.8); ctx.closePath(); ctx.fill();
  ctx.fillStyle = '#9AA2C6'; for (const sgn of [-1, 1]) { ctx.beginPath(); ctx.moveTo(6, sgn * mr); ctx.lineTo(-12, sgn * (mr + 18)); ctx.lineTo(48, sgn * mr); ctx.closePath(); ctx.fill(); ctx.stroke(); }
  ctx.restore();
  // pivot cap + a support strut that follows the erection
  ctx.fillStyle = '#23265A'; ctx.beginPath(); ctx.arc(px, py, 7, 0, TAU); ctx.fill(); ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(px, py, 3, 0, TAU); ctx.fill();
  const sx = 20, sy = py + Math.sin(ang) * 0, tx = px + Math.cos(ang) * 210, ty = py + Math.sin(ang) * 210;
  ctx.strokeStyle = '#2B2E6E'; ctx.lineWidth = 5; ctx.lineCap = 'round'; ctx.beginPath(); ctx.moveTo(-40, -84); ctx.lineTo(tx, ty + 18); ctx.stroke();
  if (o.sweep != null && o.sweep > 0 && o.sweep < 1) {                           // a scan beam passing over the truck (never a still card), faded at both ends
    ctx.save(); ctx.globalCompositeOperation = 'lighter'; const bx = mix(-270, 270, o.sweep), bw = 46, ba = Math.sin(Math.PI * o.sweep) ** 0.7;
    const sg = ctx.createLinearGradient(bx - bw, 0, bx + bw, 0); sg.addColorStop(0, 'rgba(170,200,255,0)'); sg.addColorStop(0.5, `rgba(196,220,255,${0.30 * ba})`); sg.addColorStop(1, 'rgba(170,200,255,0)');
    ctx.fillStyle = sg; ctx.transform(1, 0, -0.32, 1, 0.32 * -62, 0); ctx.fillRect(bx - bw, -150, bw * 2, 158); ctx.restore();
  }
  CUR.s /= s; ctx.restore();
}

// ── icon row: items draw in one by one, labels typed under them, the row re-centres as it grows, then slides out ───────────────────────
// n: {items: [{icon, label}], y (ground y), t0 (first), per (stagger), cx, pitch, exit_t0, exit_dur, scale}
OPS.iconRow = function (n) {
  const items = n.items, per = fin(n.per, 1.5), pitch = fin(n.pitch, 210), cx0 = fin(n.cx, 480), exitT = fin(n.exit_t0, 1e9), ed = fin(n.exit_dur, 0.7);
  const times = n.times || items.map((_, i) => n.t0 + i * per), heights = n.heights || [130, 178, 226, 292];
  return { id: n.id, t0: n.t0, t1: exitT + ed + 0.05, z: fin(n.z, 10), tags: ['icon_row'],
    mv: t => (t > exitT ? 600 : 0),
    draw(ctx, t, F) {
      // visible count m(t) (float) → row centre
      let m = 0; times.forEach(tt => { m += EASE.smooth(cl((t - tt) / 0.8)); });
      const xe = EASE.inCubic(cl((t - exitT) / ed)) * -1100;
      items.forEach((it, i) => {
        const age = t - times[i]; if (age < 0) return;
        const x = cx0 + (i - (m - 1) / 2) * pitch + xe, e = EASE.outCubic(cl(age / 0.75)), h = heights[i] * fin(n.scale, 1), by = n.y + Math.sin(t * 1.3 + i * 1.7) * 2.2;
        ctx.save(); ctx.globalAlpha *= cl(age / 0.18) * (1 - cl((t - exitT - 0.3) / 0.4));
        drawAnyIcon(ctx, it.icon, x, by, h, { build: e, glow: 0.5 + 0.5 * Math.sin(t * 6 + i), a: 1, rot: t * 0.35, min: it.min });
        // label (typed)
        const lab = String(it.label || '').toUpperCase(), shown = Math.min(lab.length, Math.max(0, Math.floor((age - 0.55) / 0.045)));
        if (shown > 0) txt(ctx, lab.slice(0, shown) + (shown < lab.length && ((age * 10) | 0) % 2 ? '|' : ''), x, by + 34, { face: FONT.cap, size: 19, color: '#C3C8E6', align: 'center', track: 1.8 });
        ctx.restore();
      });
    } };
};

// ── card stack: launcher cards drop in one by one into a vertical list, the list scrolls, collapses into one hero launcher that
// slowly erects its missile; year number + leader lines on top ─────────────────────────────────────────────────────────────────────────
OPS.cardStack = function (n) {
  const t1 = fin(n.t1, 1e9), enters = n.enters, N = enters.length, slotY = n.slots || [130, 285, 440], mw = fin(n.card_w, 290), hero = n.hero || { x: 480, y: 372, w: 560 };
  const mt = n.merge_t0, md = fin(n.merge_dur, 1.3), st = fin(n.scroll_t0, mt - 0.5);
  return { id: n.id, t0: enters[0], t1, z: fin(n.z, 10), tags: ['card_stack'],
    mv: t => (t > mt - 0.6 && t < mt + md ? 500 : 0),
    draw(ctx, t, F) {
      const sc = EASE.smooth(cl((t - st) / 0.9)) * -170;                               // the whole list scrolls up before the merge
      for (let i = 0; i < N; i++) {
        const age = t - enters[i]; if (age < 0) continue;
        const fromY = i === 0 ? -140 : 700, fromX = i === 0 ? 700 : 480, pe = EASE.outCubic(cl(age / 0.85));
        let x = mix(fromX, 480, pe), y = mix(fromY, slotY[i], pe) + sc, rot = (1 - pe) * (i === 0 ? 14 : -7) * (i % 2 ? 1 : -1), w = mw, al = 1;
        if (t > mt) {                                                                     // collapse: every card flies to the hero and the last becomes it
          const me = smoother((t - mt - i * 0.06) / md), last = i === N - 1;
          x = mix(x, hero.x, me); y = mix(y, hero.y, me); w = mix(w, hero.w, me); rot += bell(me) * (i % 2 ? 9 : -9) * (1 - me * 0.4) * (i < N - 1 ? 1 : 0.6);
          al = last ? 1 : 1 - sstep((me - 0.55) / 0.4);
        }
        const idle = cl((age - 0.9) / 0.5), fl = Math.sin(t * 1.7 + i * 2.1) * 5.0 * idle, tl = Math.sin(t * 1.2 + i * 1.3) * 1.5 * idle, swp = ((t + i * 0.55) % 1.7) / 1.7 * 1.5 - 0.25;
        ctx.save(); ctx.globalAlpha *= al * cl(age / 0.2); ctx.translate(x, y + fl); ctx.rotate((rot + tl) * DEG); drawLauncher(ctx, 0, hero.gy != null ? hero.gy : 38 * (w / 560), w, { erect: 0, glow: 0, wheel: t * 3.2 + i, sweep: t > mt - 0.2 ? null : swp }); ctx.restore();
      }
    } };
};
// the hero launcher after the merge: erects slowly (never static), exhaust glow pulses; (x, y) centre, w width
OPS.heroLauncher = function (n) {
  const t1 = fin(n.t1, 1e9), ek = normKeys(n.erect || [[0, 0], [4, 1]]);
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 11), tags: ['hero'],
    mv: () => 0,
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return;
      const rock = Math.sin(t * 1.3) * 2.4, wheel = t * 2.4;
      ctx.save(); ctx.globalAlpha *= cl(age / 0.01);
      drawLauncher(ctx, n.x, n.y + rock + 38 * (n.w / 560), n.w, { erect: kv(ek, t, 0), max_angle: fin(n.max_angle, 18), glow: 0.35 + 0.35 * Math.sin(t * 4.2), wheel, sweep: ((t - n.t0) % 2.1) / 2.1 * 1.5 - 0.25 });
      ctx.restore();
    } };
};
// leader lines + small curved arrow from a number down to a target (BR "1993": a vertical line + a tiny arc)
OPS.leaders = function (n) {
  const t1 = fin(n.t1, 1e9);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 13), tags: ['leaders'],
    draw(ctx, t, F) {
      const p = EASE.outCubic(cl((t - n.t0) / 0.55)), fade = 1 - cl((t - t1) / 0.3); if (p <= 0 || fade <= 0.003) return;
      ctx.save(); ctx.globalAlpha *= fade; ctx.strokeStyle = '#F4F5FA'; ctx.lineWidth = 1.6; shadow(ctx, 'rgba(0,0,30,0.5)', 4, 0, 1);
      (n.lines || []).forEach(l => { ctx.beginPath(); ctx.moveTo(l[0], l[1]); ctx.lineTo(mix(l[0], l[2], p), mix(l[1], l[3], p)); ctx.stroke(); });
      if (n.arc) { const [ax, ay, bx, by, bend] = n.arc, ap = cl((t - n.t0 - 0.15) / 0.5); if (ap > 0) { ctx.beginPath(); const cx = (ax + bx) / 2 + bend, cy = (ay + by) / 2;
        for (let i = 0; i <= 20; i++) { const u = i / 20 * EASE.outCubic(ap), qx = (1 - u) * (1 - u) * ax + 2 * (1 - u) * u * cx + u * u * bx, qy = (1 - u) * (1 - u) * ay + 2 * (1 - u) * u * cy + u * u * by; i ? ctx.lineTo(qx, qy) : ctx.moveTo(qx, qy); }
        ctx.stroke(); const u = EASE.outCubic(ap), qx = (1 - u) * (1 - u) * ax + 2 * (1 - u) * u * cx + u * u * bx, qy = (1 - u) * (1 - u) * ay + 2 * (1 - u) * u * cy + u * u * by;
        const dx = 2 * (1 - u) * (cx - ax) + 2 * u * (bx - cx), dy = 2 * (1 - u) * (cy - ay) + 2 * u * (by - cy); ctx.fillStyle = '#F4F5FA'; arrowHead(ctx, qx, qy, Math.atan2(dy, dx), 7); } }
      ctx.restore();
    } };
};
// ══ part 5b · stack layout ops: flash, shock rings, clip card (real footage in the white photo frame), map ring + dimension, zone hatch ═════════════
// white screen flash (the blast): n {t0, dur, a, rgb}
OPS.flash = function (n) {
  const d = fin(n.dur, 0.4);
  return { id: n.id, t0: n.t0, t1: n.t0 + d, z: fin(n.z, 80), tags: ['flash'],
    draw(ctx, t) { const p = cl((t - n.t0) / d), a = fin(n.a, 0.7) * (1 - p) * (1 - p); if (a <= 0.003) return; ctx.fillStyle = `rgba(${n.rgb || '255,248,226'},${a})`; ctx.fillRect(0, 0, 960, 540); } };
};
// expanding shock rings + radial ticks from (x, y) in the panel's world (space 'world') or screen: n {x, y, t0, dur, r1, rings, lw}
OPS.shock = function (n) {
  const d = fin(n.dur, 1.2), rings = fin(n.rings, 2);
  return { id: n.id, t0: n.t0, t1: n.t0 + d + 0.35, z: fin(n.z, 70), space: n.space, tags: ['shock'], mv: () => 400,
    draw(ctx, t) {
      for (let k = 0; k < rings; k++) {
        const p = cl((t - n.t0 - k * 0.14) / d); if (p <= 0 || p >= 1) continue;
        const e = EASE.outCubic(p), r = fin(n.r1, 280) * e, a = (1 - p) * (1 - p) * 0.92;
        ctx.save(); ctx.globalAlpha *= a; ctx.strokeStyle = k % 2 ? T.goldHi : '#FFFFFF'; ctx.lineWidth = fin(n.lw, 4) * (1 - 0.6 * p); shadow(ctx, 'rgba(255,200,70,0.8)', 14, 0, 0);
        ctx.beginPath(); ctx.arc(n.x, n.y, Math.max(1, r), 0, TAU); ctx.stroke(); noShadow(ctx);
        if (k === 0) { ctx.lineWidth = 2.2; ctx.beginPath(); for (let j = 0; j < 22; j++) { const an = j / 22 * TAU + 0.12, r0 = r * 0.62, r1 = r * (0.82 + 0.14 * ((j * 7) % 5) / 4); ctx.moveTo(n.x + Math.cos(an) * r0, n.y + Math.sin(an) * r0); ctx.lineTo(n.x + Math.cos(an) * r1, n.y + Math.sin(an) * r1); } ctx.stroke(); }
        ctx.restore();
      }
    } };
};
// REAL FOOTAGE in the style's own frame: a white-framed card (tilt, ken-burns, typed caption) playing a sprite-sheet clip (S.quad.clips[clip] = {fps, n, w, h, cols, rows, per}; sheets = assets clip_<name>_<k>).
// n {clip, t0, t1, x, y | lon, lat + dx, dy, w, h, rot, enter, enter_dur, kb, play_t0, caption, cap_t0, tag, leader, loop}
OPS.clipCard = function (n) {
  const t1 = fin(n.t1, 1e9), ed = fin(n.enter_dur, 0.55), xd = 0.35, w = fin(n.w, 230), h = fin(n.h, 130), kb = fin(n.kb, 0.06);
  return { id: n.id, t0: n.t0, t1: t1 + xd + 0.05, z: fin(n.z, 14), space: n.space, tags: ['clip'],
    mv: t => (t < n.t0 + ed || t > t1 - 0.05 ? 40 : 6),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return; const cm = S.quad && S.quad.clips && S.quad.clips[n.clip]; if (!cm) return;
      const pe = EASE.outQuint(cl(age / ed)), px = cl((t1 - t) / xd), a = cl(age / (ed * 0.5)) * px; if (a <= 0.003) return;
      const base = n.lon !== undefined ? F.geo(n.lon, n.lat) : [n.x, n.y], cx = base[0] + fin(n.dx, 0), cy = base[1] + fin(n.dy, 0);
      const dir = { right: [1, 0], left: [-1, 0], up: [0, -1], down: [0, 1], pop: [0, 0] }[n.enter || 'right'];
      const ox = dir[0] * 160 * (1 - pe), oy = dir[1] * 130 * (1 - pe) + (1 - px) * 16, sc = (n.enter === 'pop' ? 0.6 + 0.4 * EASE.outBack(cl(age / ed)) : 1) * (1 - 0.1 * (1 - pe)), tilt = fin(n.rot, -3) + (1 - pe) * -5;
      if (n.tag && n.leader !== false && n.lon !== undefined) {
        const lp = cl((t - fin(n.tag_t0, n.t0 + 0.25)) / 0.4);
        if (lp > 0) { const ex = cx + ox - w / 2 + 6, ey = cy + oy - h / 2 + 6, lx = mix(base[0], ex, EASE.outCubic(lp)), ly = mix(base[1], ey, EASE.outCubic(lp));
          ctx.save(); ctx.globalAlpha = a * 0.95; ctx.strokeStyle = '#F2F3F8'; ctx.lineWidth = 1.5; shadow(ctx, 'rgba(0,0,0,0.5)', 4, 0, 1); ctx.beginPath(); ctx.moveTo(base[0], base[1]); ctx.lineTo(lx, ly); ctx.stroke();
          ctx.fillStyle = '#F2F3F8'; ctx.beginPath(); ctx.arc(base[0], base[1], 3.2, 0, TAU); ctx.fill(); ctx.restore(); }
      }
      let k = Math.floor((t - fin(n.play_t0, n.t0)) * cm.fps + 1e-6);
      if (n.loop === 'pingpong') { const m = k % (2 * cm.n - 2); k = m < cm.n ? m : 2 * cm.n - 2 - m; } else k = Math.max(0, Math.min(cm.n - 1, k));
      const si = Math.floor(k / cm.per), j = k % cm.per, img = QA.img[`clip_${n.clip}_${si}`]; if (!img) return;
      const drift = Math.sin(age * 0.9) * 1.6;
      drawPhoto(ctx, img, cx + ox, cy + oy + drift, w, h, { rot: tilt, scale: sc, a, frame: fin(n.frame, 6), zoom: 1 + kb * cl(age / fin(n.kb_dur, 4)), focus: n.focus,
        src: { ox: (j % cm.cols) * cm.w, oy: Math.floor(j / cm.cols) * cm.h, w: cm.w, h: cm.h } });
      if (n.caption) {                                                         // typed Oswald caption under the card (follows the card's position, not its tilt)
        const full = String(n.caption).toUpperCase(), cc = cl((t - fin(n.cap_t0, n.t0 + 0.5)) / Math.max(0.3, full.length * 0.035)), kk = Math.min(full.length, Math.ceil(full.length * cc - 1e-6));
        if (kk > 0) { ctx.save(); ctx.globalAlpha *= a; caption(ctx, full.slice(0, kk), cx + ox, cy + oy + h / 2 + fin(n.cap_dy, 22), fin(n.cap_size, 15), { align: 'center', color: '#C3C8E6' }); ctx.restore(); }
      }
      if (n.tag && n.lon === undefined) { const p = tagPopT(t, fin(n.tag_t0, n.t0 + 0.3), t1); if (p) drawTag(ctx, n.tag, cx + ox + fin(n.tag_dx, -w / 2 + 40), cy + oy + fin(n.tag_dy, -h / 2 + 2), { size: fin(n.tag_size, 17), scale: p.scale, a: p.a, ptr: n.ptr }); }
    } };
};
// a gold dashed RING of r km round a lon/lat (map space), sweeping on clockwise from the top, soft fill, marching dashes, a gold dot on its head: n {lon, lat, km, t0, dur, t1, lw, fill_a}
OPS.geoRing = function (n) {
  const t1 = fin(n.t1, 1e9), dur = fin(n.dur, 1.4);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 5), tags: ['ring'], mv: () => 0,
    draw(ctx, t, F) {
      if (F.kind !== 'map') return; const p = ease('inOutSine', cl((t - n.t0) / dur)), fade = 1 - cl((t - t1) / 0.3); if (p <= 0 || fade <= 0.003) return;
      const c = F.geo(n.lon, n.lat), r = n.km * F.kmPx(n.lat), a0 = -Math.PI / 2, a1 = a0 + TAU * p;
      ctx.save(); ctx.globalAlpha *= fade;
      if (n.fill !== false) { ctx.fillStyle = `rgba(242,193,78,${fin(n.fill_a, 0.07)})`; ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.arc(c[0], c[1], r, a0, a1); ctx.closePath(); ctx.fill(); }
      ctx.strokeStyle = T.goldHi; ctx.lineWidth = fin(n.lw, 2.4); ctx.setLineDash([9, 6]); ctx.lineDashOffset = -((t - n.t0) * 26); shadow(ctx, 'rgba(255,200,70,0.55)', 8, 0, 0);
      ctx.beginPath(); ctx.arc(c[0], c[1], r, a0, a1); ctx.stroke(); ctx.setLineDash([]); noShadow(ctx);
      if (p < 0.999) { ctx.fillStyle = T.goldHi; ctx.beginPath(); ctx.arc(c[0] + Math.cos(a1) * r, c[1] + Math.sin(a1) * r, 4, 0, TAU); ctx.fill(); }
      ctx.restore();
    } };
};
// a dimension line from a lon/lat along a bearing (deg from north) for km: end ticks, dashed shaft that grows, arrow head: n {lon, lat, bearing, km, t0, dur, t1, tick, lw}
OPS.geoDim = function (n) {
  const t1 = fin(n.t1, 1e9), dur = fin(n.dur, 1.2), tk = fin(n.tick, 9);
  return { id: n.id, t0: n.t0, t1: t1 + 0.4, z: fin(n.z, 9), tags: ['dim'], mv: () => 0,
    draw(ctx, t, F) {
      if (F.kind !== 'map') return; const p = ease('outCubic', cl((t - n.t0) / dur)), fade = 1 - cl((t - t1) / 0.3); if (p <= 0 || fade <= 0.003) return;
      const c = F.geo(n.lon, n.lat), r = n.km * F.kmPx(n.lat), b = n.bearing * DEG, ux = Math.sin(b), uy = -Math.cos(b), nx = -uy, ny = ux, hx = c[0] + ux * r * p, hy = c[1] + uy * r * p;
      ctx.save(); ctx.globalAlpha *= fade * cl((t - n.t0) / 0.15); ctx.strokeStyle = n.color || T.white; ctx.fillStyle = n.color || T.white; ctx.lineWidth = fin(n.lw, 2); shadow(ctx, 'rgba(0,0,30,0.6)', 5, 0, 1);
      ctx.beginPath(); ctx.moveTo(c[0] + nx * tk, c[1] + ny * tk); ctx.lineTo(c[0] - nx * tk, c[1] - ny * tk); ctx.stroke();
      ctx.setLineDash([8, 6]); ctx.lineDashOffset = -p * 30; ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(hx, hy); ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(hx + nx * tk, hy + ny * tk); ctx.lineTo(hx - nx * tk, hy - ny * tk); ctx.stroke(); arrowHead(ctx, hx, hy, Math.atan2(uy, ux), 8);
      ctx.restore();
    } };
};
// diagonal gold hatch inside a lon/lat ring (the closed zone): n {key, idx, t0, t1, a}
OPS.hatch = function (n) {
  const t1 = fin(n.t1, 1e9), ak = normKeys(n.a || [[0, 1]]);
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 3), tags: ['hatch'], mv: () => 0,
    draw(ctx, t, F) {
      const G = GEOD(); if (!G || F.kind !== 'map') return; const ring = G[n.key] && G[n.key][fin(n.idx, 0)]; if (!ring) return; const al = kv(ak, t, 1); if (al <= 0.003) return;
      const pts = ring.map(q => F.geo(q[0], q[1])); ctx.save(); ctx.beginPath(); pts.forEach((q, i) => i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1])); ctx.closePath(); ctx.clip();
      ctx.globalAlpha *= al; ctx.strokeStyle = 'rgba(242,193,78,0.5)'; ctx.lineWidth = 1.6; const sp = fin(n.gap, 11), off = ((t - n.t0) * 14) % sp; ctx.beginPath();
      for (let d = -540 - sp + off; d < 960 + sp; d += sp) { ctx.moveTo(d, 540); ctx.lineTo(d + 540, 0); } ctx.stroke(); ctx.restore();
    } };
};
// ══ part 5c · flat-vector RBMK power plant (ventilation stack, reactor block, deaerator, turbine hall) + the steel arch (oblique half-cylinder) ═══════════
// Same flat language as the tower / missiles: white + lavender faces, navy outlines, gold bands, teal windows, a hard offset shadow. Local coordinates: x right, y up is negative, y = 0 the ground.
const PLANT = {
  stack: { x: -262, wb: 12.5, wt: 6.5, h: 330 },
  react: { x0: -200, x1: -50, h1: 128, u0: -178, u1: -72, h2: 214 },
  dea: { x0: -50, x1: -6, h: 212, cap: 228 },
  hall: { x0: -6, x1: 300, h: 92 },
  slab: [-306, 322],
};
const JAG = [[-178, -214], [-168, -196], [-156, -208], [-146, -176], [-132, -200], [-120, -168], [-106, -192], [-96, -160], [-84, -184], [-72, -150]];   // the torn top edge of the reactor block
const HOLE = [[-150, -178], [-136, -192], [-121, -171], [-105, -187], [-97, -151], [-113, -134], [-139, -141]];                                           // the tear in its face
const DEB = [{ x: -126, y: -206, vx: -70, vy: -310, r0: 0.5, w: 7, s: 13 }, { x: -110, y: -210, vx: 24, vy: -350, r0: 1.4, w: -5, s: 10 }, { x: -140, y: -198, vx: -140, vy: -250, r0: 2.1, w: 9, s: 12 },
  { x: -100, y: -202, vx: 118, vy: -300, r0: 0.2, w: -8, s: 14 }, { x: -120, y: -214, vx: 64, vy: -390, r0: 2.8, w: 6, s: 9 }, { x: -150, y: -212, vx: -46, vy: -370, r0: 1.0, w: -7, s: 11 },
  { x: -90, y: -192, vx: 160, vy: -230, r0: 3.4, w: 10, s: 10 }, { x: -132, y: -205, vx: -180, vy: -290, r0: 0.9, w: -6, s: 8 }];
function bodyGrad(ctx, x0, x1, dark) { const g = ctx.createLinearGradient(x0, 0, x1, 0); g.addColorStop(0, dark ? '#CDD2E8' : '#F6F7FC'); g.addColorStop(0.5, dark ? '#B4BBD8' : '#DDE1F0'); g.addColorStop(1, dark ? '#8E96BC' : '#AEB5D3'); return g; }
function plantShapes(ctx, W, o) {
  const P = PLANT, lit = fin(o.lights, 1), dm = fin(o.dmg, 0), lw = W ? 1.7 : 2.4, WC = 'rgba(238,240,255,0.92)', WC2 = 'rgba(238,240,255,0.30)';
  let widx = 0, wN = 0;                                                         // windows light up in sequence (lit 0..1)
  const rect = (x0, y0, x1, y1, grad) => {
    if (!W) { shadow(ctx, 'rgba(8,6,70,0.92)', 0, 5, 7); ctx.fillStyle = grad || bodyGrad(ctx, x0, x1); ctx.fillRect(x0, y0, x1 - x0, y1 - y0); noShadow(ctx); }
    ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw; ctx.lineJoin = 'round'; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
  };
  const win = (x, y, w, h) => {
    const on = cl(lit * 26 - widx++);
    if (W) { ctx.strokeStyle = 'rgba(88,196,206,0.85)'; ctx.lineWidth = 1.2; ctx.strokeRect(x, y, w, h); return; }
    ctx.save(); if (on > 0.05) shadow(ctx, 'rgba(88,200,210,0.85)', 8 * on, 0, 0); ctx.fillStyle = rgbS(mixRgb([40, 118, 130], [88, 200, 210], on)); ctx.fillRect(x, y, w, h); ctx.restore();
  };
  const band = (x0, y0, x1, y1) => { if (W) { ctx.strokeStyle = 'rgba(242,193,78,0.9)'; ctx.lineWidth = 1.6; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0); return; } ctx.fillStyle = T.gold; ctx.fillRect(x0, y0, x1 - x0, y1 - y0); ctx.strokeStyle = T.navy; ctx.lineWidth = 1.6; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0); };
  // ground slab
  { const [a, b] = P.slab; if (!W) { const g = ctx.createLinearGradient(0, 0, 0, 12); g.addColorStop(0, '#E4E7F4'); g.addColorStop(1, '#B0B7D0'); ctx.fillStyle = g; ctx.beginPath(); rrect(ctx, a, 0, b - a, 12, 3); ctx.fill(); }
    ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw; ctx.beginPath(); rrect(ctx, a, 0, b - a, 12, 3); ctx.stroke(); }
  // ventilation stack: tapered, banded gold / white from the top
  { const s = P.stack, wAt = y => s.wb + (s.wt - s.wb) * (-y / s.h), NB = 7;
    for (let i = 0; i < NB; i++) { const y0 = -s.h * (i + 1) / NB, y1 = -s.h * i / NB, w0 = wAt(y0), w1 = wAt(y1), gold = (NB - 1 - i) % 2 === 0;
      ctx.beginPath(); ctx.moveTo(s.x - w1, y1); ctx.lineTo(s.x - w0, y0); ctx.lineTo(s.x + w0, y0); ctx.lineTo(s.x + w1, y1); ctx.closePath();
      if (!W) { if (i === 0) shadow(ctx, 'rgba(8,6,70,0.92)', 0, 4, 6); const g = ctx.createLinearGradient(s.x - w1, 0, s.x + w1, 0); if (gold) { g.addColorStop(0, T.goldHi); g.addColorStop(1, T.goldLo); } else { g.addColorStop(0, '#F6F7FC'); g.addColorStop(1, '#AEB5D3'); } ctx.fillStyle = g; ctx.fill(); noShadow(ctx); }
      ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw; ctx.stroke(); }
    ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw * 0.8; ctx.beginPath(); ctx.moveTo(s.x, -s.h); ctx.lineTo(s.x, -s.h - 22); ctx.stroke();
    ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(s.x, -s.h - 22, 4.2, 0, TAU); ctx.fill(); }
  // reactor block (Unit 4): wide lower part, narrower upper part, crane house, gold band between
  { const r = P.react;
    rect(r.x0, -r.h1, r.x1, 0);
    // upper part: flat top, or the torn top edge (dm 0..1)
    const topY = i => mix(-r.h2, JAG[i][1], dm), up = () => { ctx.beginPath(); ctx.moveTo(r.u0, -r.h1); ctx.lineTo(r.u0, topY(0)); for (let i = 1; i < JAG.length; i++) ctx.lineTo(JAG[i][0], topY(i)); ctx.lineTo(r.u1, -r.h1); ctx.closePath(); };
    up(); if (!W) { shadow(ctx, 'rgba(8,6,70,0.92)', 0, 5, 7); ctx.fillStyle = bodyGrad(ctx, r.u0, r.u1); ctx.fill(); noShadow(ctx); } ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw; ctx.lineJoin = 'round'; ctx.stroke();
    band(r.x0 - 2, -r.h1 - 5, r.x1 + 2, -r.h1 + 3);
    if (dm < 0.5) rect(-152, -r.h2 - 22, -98, -r.h2);                                           // crane house (blown off once the block is torn)
    for (const y of [-108, -82, -56, -30]) for (const x of [-188, -150, -112, -74]) { win(x, y, 22, 15); if (!W) { ctx.fillStyle = 'rgba(255,255,255,0.3)'; ctx.fillRect(x + 2, y + 2, 5, 11); } }
    for (const y of [-196, -168, -142]) for (const x of [-162, -130, -96]) if (!(dm > 0.5 && y < -150)) win(x, y, 20, 14);
    if (W) { ctx.strokeStyle = WC2; ctx.lineWidth = 1; ctx.beginPath(); for (let y = -r.h1 + 16; y < 0; y += 16) { ctx.moveTo(r.x0, y); ctx.lineTo(r.x1, y); } ctx.stroke(); }
    if (dm > 0.02) { ctx.beginPath(); HOLE.forEach((q, i) => { const px = q[0], py = mix(-150, q[1], 1); i ? ctx.lineTo(px, py) : ctx.moveTo(px, py); }); ctx.closePath();
      ctx.save(); ctx.globalAlpha *= cl(dm * 3); ctx.fillStyle = W ? 'rgba(242,193,78,0.16)' : '#12134F'; ctx.fill(); ctx.strokeStyle = T.goldHi; ctx.lineWidth = 2.2; shadow(ctx, 'rgba(255,200,70,0.7)', 9, 0, 0); ctx.stroke(); ctx.restore(); } }
  // deaerator building (slender, vertical slit windows, gold cap)
  { const d = P.dea; rect(d.x0, -d.h, d.x1, 0); band(d.x0 - 4, -d.cap, d.x1 + 4, -d.h + 2);
    for (const x of [-43, -31, -19]) for (const y of [-186, -156, -126, -96, -66, -36]) win(x, y, 8, 18); }
  // turbine hall: long low block, ribbed facade, roof strip, one teal window band
  { const h = P.hall; rect(h.x0, -h.h, h.x1, 0);
    ctx.fillStyle = W ? 'rgba(0,0,0,0)' : '#9AA2C6'; if (!W) { ctx.fillRect(h.x0 - 4, -h.h - 7, h.x1 - h.x0 + 8, 8); } ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw; ctx.strokeRect(h.x0 - 4, -h.h - 7, h.x1 - h.x0 + 8, 8);
    ctx.strokeStyle = W ? WC2 : 'rgba(16,17,58,0.22)'; ctx.lineWidth = 1; ctx.beginPath(); for (let x = h.x0 + 22; x < h.x1; x += 22) { ctx.moveTo(x, -h.h); ctx.lineTo(x, 0); } ctx.stroke();
    for (let x = h.x0 + 10; x < h.x1 - 22; x += 22) win(x, -74, 16, 12);
    band(h.x0, -34, h.x1, -28);
    for (const x of [30, 110, 190, 266]) { ctx.fillStyle = W ? 'rgba(0,0,0,0)' : '#7F88B0'; if (!W) ctx.fillRect(x, -26, 22, 26); ctx.strokeStyle = W ? WC : T.navy; ctx.lineWidth = lw * 0.8; ctx.strokeRect(x, -26, 22, 26); } }
}
// o: {a, lights 0..1, solidY (local y; solid at y >= solidY, wire above; null = all solid, > 1e8 = all wire), hot 0..1 (blast glow), dmg 0..1 (torn reactor block), debris (s since the blast, null = none), shine 0..1|null, shadow}
function drawPlant(ctx, cx, by, S, o) {
  o = o || {}; const al = fin(o.a, 1); if (al <= 0.003) return;
  ctx.save(); ctx.globalAlpha *= al; ctx.translate(cx, by); ctx.scale(S, S); CUR.s *= S;
  const hot = fin(o.hot, 0), sY = o.solidY == null ? -1e9 : o.solidY;
  if (hot > 0.01) { const g = ctx.createRadialGradient(-125, -190, 0, -125, -190, 210); g.addColorStop(0, `rgba(255,236,160,${0.9 * hot})`); g.addColorStop(0.3, `rgba(255,186,70,${0.55 * hot})`); g.addColorStop(1, 'rgba(255,150,40,0)'); ctx.fillStyle = g; ctx.fillRect(-360, -440, 480, 480); }
  ctx.fillStyle = 'rgba(2,2,30,0.40)'; ctx.beginPath(); ctx.ellipse(10, 14, 330, 7, 0, 0, TAU); ctx.fill();
  if (sY < -1e8) plantShapes(ctx, false, o);
  else if (sY > 1e8) plantShapes(ctx, true, o);
  else {
    ctx.save(); ctx.beginPath(); ctx.rect(-420, sY, 840, 440 - sY); ctx.clip(); plantShapes(ctx, false, o); ctx.restore();
    ctx.save(); ctx.beginPath(); ctx.rect(-420, -500, 840, sY + 500); ctx.clip(); plantShapes(ctx, true, o); ctx.restore();
    if (sY > -400 && sY < 14) { ctx.save(); shadow(ctx, 'rgba(255,200,70,0.9)', 10, 0, 0); ctx.strokeStyle = T.goldHi; ctx.lineWidth = 2.4; ctx.beginPath(); ctx.moveTo(-330, sY); ctx.lineTo(340, sY); ctx.stroke(); ctx.restore(); }
  }
  if (o.shine != null && o.shine > -0.2 && o.shine < 1.2 && sY < -1e8) {
    ctx.save(); ctx.beginPath(); const R = PLANT.react, D = PLANT.dea, H = PLANT.hall; ctx.rect(R.x0, -R.h1, R.x1 - R.x0, R.h1); ctx.rect(R.u0, -R.h2, R.u1 - R.u0, R.h2 - R.h1); ctx.rect(D.x0, -D.h, D.x1 - D.x0, D.h); ctx.rect(H.x0, -H.h, H.x1 - H.x0, H.h); ctx.clip();
    const sx = mix(-340, 330, o.shine), bw = 56, g = ctx.createLinearGradient(sx - bw, 0, sx + bw, 0); g.addColorStop(0, 'rgba(255,255,255,0)'); g.addColorStop(0.5, 'rgba(255,255,255,0.55)'); g.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.transform(1, 0, -0.25, 1, 0.25 * -140, 0); ctx.fillStyle = g; ctx.fillRect(sx - bw, -300, bw * 2, 320); ctx.restore(); }
  if (o.debris != null && o.debris >= 0) {                                            // flat shards thrown out of the torn block
    const td = o.debris;
    for (const d of DEB) { const a = 1 - cl((td - 1.0) / 0.9); if (a <= 0.01) continue;
      const x = d.x + d.vx * td, y = d.y + d.vy * td + 0.5 * 420 * td * td, r = d.r0 + d.w * td; ctx.save(); ctx.globalAlpha *= a; ctx.translate(x, y); ctx.rotate(r);
      ctx.beginPath(); ctx.moveTo(-d.s, -d.s * 0.4); ctx.lineTo(d.s * 0.2, -d.s * 0.9); ctx.lineTo(d.s, d.s * 0.2); ctx.lineTo(-d.s * 0.3, d.s * 0.8); ctx.closePath();
      ctx.fillStyle = '#EEF0F8'; shadow(ctx, 'rgba(8,6,70,0.85)', 0, 3, 4); ctx.fill(); noShadow(ctx); ctx.strokeStyle = T.navy; ctx.lineWidth = 2; ctx.stroke(); ctx.restore(); }
  }
  ctx.restore(); CUR.s /= S;
}
// the steel arch: a half-ellipse end face + the barrel receding up-right (oblique extrusion), gold ribs, glazed end wall. (xf, by) = centre of the front face on the ground.
// o: {a, half, h, len, slope, shine 0..1|null, ribs}
function drawArch(ctx, xf, by, o) {
  o = o || {}; const A = fin(o.half, 135), H = fin(o.h, 175), L = fin(o.len, 215), sl = fin(o.slope, 0.30), al = fin(o.a, 1); if (al <= 0.003) return;
  const dx = L, dy = -L * sl, th = Math.atan2(H * dx, A * dy), N = 40;
  const pF = q => [xf + A * Math.cos(q), by - H * Math.sin(q)], pB = q => [xf + dx + A * Math.cos(q), by + dy - H * Math.sin(q)];
  ctx.save(); ctx.globalAlpha *= al;
  ctx.fillStyle = 'rgba(2,2,30,0.42)'; ctx.beginPath(); ctx.moveTo(xf - A, by + 3); ctx.lineTo(xf + A, by + 3); ctx.lineTo(xf + A + dx, by + dy + 3); ctx.lineTo(xf + dx - A, by + dy + 3); ctx.closePath(); ctx.fill();
  const sil = () => { ctx.beginPath(); ctx.moveTo(xf - A, by); for (let i = 0; i <= N; i++) { const q = Math.PI + (th - Math.PI) * i / N, p = pF(q); ctx.lineTo(p[0], p[1]); }
    for (let i = 0; i <= N; i++) { const q = th * (1 - i / N), p = pB(q); ctx.lineTo(p[0], p[1]); } ctx.lineTo(xf + A, by); ctx.closePath(); };
  sil(); const bg = ctx.createLinearGradient(xf - A, by - H, xf + dx + A, by + dy);
  bg.addColorStop(0, '#F4F6FC'); bg.addColorStop(0.55, '#D2D7EA'); bg.addColorStop(1, '#9CA4C8'); shadow(ctx, 'rgba(8,6,70,0.9)', 0, 6, 9); ctx.fillStyle = bg; ctx.fill(); noShadow(ctx);
  ctx.save(); sil(); ctx.clip();
  const NR = fin(o.ribs, 9); ctx.strokeStyle = 'rgba(221,176,62,0.95)'; ctx.lineWidth = 2.6; ctx.lineCap = 'round';
  for (let k = 1; k <= NR; k++) { const s = k / (NR + 1); ctx.beginPath(); for (let i = 0; i <= N; i++) { const q = th * (1 - i / N), p = pF(q); i ? ctx.lineTo(p[0] + dx * s, p[1] + dy * s) : ctx.moveTo(p[0] + dx * s, p[1] + dy * s); } ctx.stroke(); }
  if (o.shine != null && o.shine > -0.3 && o.shine < 1.3) { const sx = mix(xf - A, xf + dx + A, o.shine), bw = 70, g = ctx.createLinearGradient(sx - bw, 0, sx + bw, 0); g.addColorStop(0, 'rgba(255,255,255,0)'); g.addColorStop(0.5, 'rgba(255,255,255,0.6)'); g.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.transform(1, 0, -0.3, 1, 0.3 * by, 0); ctx.fillStyle = g; ctx.fillRect(sx - bw, by - H - 120, bw * 2, H + 160); }
  ctx.restore(); sil(); ctx.strokeStyle = T.navy; ctx.lineWidth = 3; ctx.lineJoin = 'round'; ctx.stroke();
  // end face (front): darker lavender, gold rim, glazed teal wall with a light grid, a door at the foot
  const face = (k) => { ctx.beginPath(); ctx.moveTo(xf - A * k, by); for (let i = 0; i <= N; i++) { const q = Math.PI * (1 - i / N); ctx.lineTo(xf + A * k * Math.cos(q), by - H * k * Math.sin(q)); } ctx.closePath(); };
  face(1); const fg = ctx.createLinearGradient(xf - A, 0, xf + A, 0); fg.addColorStop(0, '#CFD4EA'); fg.addColorStop(1, '#9AA2C6'); ctx.fillStyle = fg; ctx.fill(); ctx.strokeStyle = T.navy; ctx.lineWidth = 3; ctx.stroke();
  face(0.93); ctx.strokeStyle = T.gold; ctx.lineWidth = 4; ctx.stroke();
  ctx.save(); ctx.translate(0, -2); face(0.8); ctx.fillStyle = 'rgba(49,162,173,0.92)'; ctx.fill(); ctx.clip(); ctx.strokeStyle = 'rgba(238,246,255,0.45)'; ctx.lineWidth = 1.3; ctx.beginPath();
  for (let i = -5; i <= 5; i++) { ctx.moveTo(xf + i * A * 0.17, by); ctx.lineTo(xf + i * A * 0.17, by - H); } for (let j = 1; j < 6; j++) { ctx.moveTo(xf - A, by - H * j / 6); ctx.lineTo(xf + A, by - H * j / 6); } ctx.stroke();
  ctx.fillStyle = 'rgba(255,255,255,0.22)'; ctx.beginPath(); ctx.moveTo(xf - A * 0.7, by - 6); ctx.lineTo(xf - A * 0.4, by - 6); ctx.lineTo(xf - A * 0.05, by - H * 0.8); ctx.lineTo(xf - A * 0.34, by - H * 0.8); ctx.closePath(); ctx.fill(); ctx.restore();
  ctx.fillStyle = '#12134F'; ctx.beginPath(); rrect(ctx, xf - A * 0.2, by - H * 0.34, A * 0.4, H * 0.34, 5); ctx.fill(); ctx.strokeStyle = T.navy; ctx.lineWidth = 2; ctx.stroke();
  ctx.fillStyle = T.gold; ctx.fillRect(xf - A * 0.23, by - H * 0.38, A * 0.46, 7); ctx.strokeRect(xf - A * 0.23, by - H * 0.38, A * 0.46, 7);
  ctx.restore();
}
OPS.plant = function (n) {
  const t1 = fin(n.t1, 1e9), rd = fin(n.rise_dur, 0.85), xk = compileK({ x: n.xk || [[0, n.x]] }).x, lk = normKeys(n.lights || [[0, 1]]), ak = normKeys(n.a || [[0, 1]]);
  const hk = normKeys(n.hot || [[0, 0]]), dk = normKeys(n.dmg || [[0, 0]]), sk = n.solid ? normKeys(n.solid) : null, shines = n.shines || [];
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 6), space: 'world', tags: ['plant'],
    mv: t => (t < n.t0 + rd ? 400 : 0) + (n.blast != null && t > n.blast - 0.05 && t < n.blast + 0.9 ? 90 : 0),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return; const e = rd > 0 ? EASE.outCubic(cl(age / rd)) : 1, by = n.by + (1 - e) * (fin(n.rise_from, 460)), x = kv(xk, t, n.x), S0 = fin(n.scale, 1);
      let sh = null; for (const s of shines) { const p = (t - s) / 1.1; if (p > -0.2 && p < 1.2) sh = p; }
      const sf = sk ? kv(sk, t, 1) : 1;                                                // 1 = all solid .. 0 = all wire (fraction of the height built, bottom-up)
      drawPlant(ctx, x, by, S0, { a: kv(ak, t, 1) * cl(age * 8), lights: kv(lk, t, 1), hot: kv(hk, t, 0), dmg: kv(dk, t, 0), shine: sh,
        solidY: sf >= 0.999 ? null : sf <= 0.001 ? 1e9 : -sf * 380, debris: n.blast != null && t >= n.blast ? t - n.blast : null });
    } };
};
OPS.arch = function (n) {
  const t1 = fin(n.t1, 1e9), xk = compileK({ x: n.xk }).x, shines = n.shines || [];
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 9), space: 'world', tags: ['arch'],
    mv: t => { const a = kv(xk, t, 0), b = kv(xk, t + 0.03, 0); return Math.abs(b - a) * 33; },
    draw(ctx, t, F) {
      if (t < n.t0) return; let sh = null; for (const s of shines) { const p = (t - s) / 1.0; if (p > -0.3 && p < 1.3) sh = p; }
      drawArch(ctx, kv(xk, t, 0), n.by, { half: n.half, h: n.h, len: n.len, slope: n.slope, ribs: n.ribs, shine: sh, a: 1 });
    } };
};
// ══ part 5d · more flat-vector icons: apartment block, school, Ferris wheel, house, bus, pine, factory, clock, radiation trefoil ════════════════════════
// (cx, by) = bottom centre, h = height. o: {a, build 0..1 (rises from the ground), rot (Ferris phase, rad), min (clock minutes 0..720)}
const ICON_NAMES = ['block', 'school', 'ferris', 'house', 'bus', 'pine', 'factory', 'clock', 'trefoil'];
function iconBody(ctx, x0, y0, x1, y1, h, dark) {
  const g = ctx.createLinearGradient(x0, 0, x1, 0); g.addColorStop(0, dark ? '#D4D8EC' : '#F6F7FC'); g.addColorStop(0.5, dark ? '#BCC2DC' : '#E3E6F2'); g.addColorStop(1, dark ? '#8F97BD' : '#A9B0D0');
  shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.02); ctx.fillStyle = g; ctx.fillRect(x0, y0, x1 - x0, y1 - y0); noShadow(ctx);
  ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(1.4, h * 0.008); ctx.lineJoin = 'round'; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
}
function iconWin(ctx, x, y, w, h, on) { ctx.fillStyle = on ? T.goldHi : T.teal; ctx.fillRect(x, y, w, h); ctx.fillStyle = 'rgba(255,255,255,0.28)'; ctx.fillRect(x + w * 0.12, y + h * 0.1, w * 0.26, h * 0.8); }
function drawTrefoil(ctx, cx, cy, r, o) {
  o = o || {}; ctx.save(); ctx.translate(cx, cy); ctx.rotate(fin(o.rot, 0));
  ctx.fillStyle = T.gold; ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(1.5, r * 0.06); shadow(ctx, 'rgba(8,6,70,0.92)', 0, r * 0.05, r * 0.07); ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU); ctx.fill(); noShadow(ctx); ctx.stroke();
  ctx.fillStyle = T.navy;
  for (let k = 0; k < 3; k++) { const a0 = k * TAU / 3 - Math.PI / 2 - Math.PI / 6; ctx.beginPath(); ctx.arc(0, 0, r * 0.88, a0, a0 + Math.PI / 3); ctx.arc(0, 0, r * 0.3, a0 + Math.PI / 3, a0, true); ctx.closePath(); ctx.fill(); }
  ctx.beginPath(); ctx.arc(0, 0, r * 0.16, 0, TAU); ctx.fill(); ctx.restore();
}
function drawClock(ctx, cx, cy, r, o) {
  o = o || {}; const min = fin(o.min, 83);
  ctx.save(); ctx.translate(cx, cy); shadow(ctx, 'rgba(8,6,70,0.92)', 0, r * 0.05, r * 0.07);
  const g = ctx.createRadialGradient(-r * 0.3, -r * 0.3, r * 0.1, 0, 0, r); g.addColorStop(0, '#FFFFFF'); g.addColorStop(1, '#C8CDE4'); ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU); ctx.fill(); noShadow(ctx);
  ctx.strokeStyle = T.navy; ctx.lineWidth = Math.max(2, r * 0.08); ctx.stroke(); ctx.strokeStyle = T.gold; ctx.lineWidth = Math.max(1.5, r * 0.05); ctx.beginPath(); ctx.arc(0, 0, r * 0.88, 0, TAU); ctx.stroke();
  ctx.strokeStyle = T.navy; ctx.lineCap = 'round'; for (let k = 0; k < 12; k++) { const a = k * TAU / 12 - Math.PI / 2, r0 = r * (k % 3 === 0 ? 0.68 : 0.76); ctx.lineWidth = Math.max(1.4, r * (k % 3 === 0 ? 0.06 : 0.035)); ctx.beginPath(); ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); ctx.lineTo(Math.cos(a) * r * 0.84, Math.sin(a) * r * 0.84); ctx.stroke(); }
  const ah = (min / 720) * TAU - Math.PI / 2, am = ((min % 60) / 60) * TAU - Math.PI / 2;
  ctx.lineWidth = Math.max(2.4, r * 0.09); ctx.strokeStyle = T.navy; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(ah) * r * 0.46, Math.sin(ah) * r * 0.46); ctx.stroke();
  ctx.lineWidth = Math.max(1.8, r * 0.06); ctx.strokeStyle = T.gold; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(am) * r * 0.68, Math.sin(am) * r * 0.68); ctx.stroke();
  ctx.fillStyle = T.navy; ctx.beginPath(); ctx.arc(0, 0, r * 0.07, 0, TAU); ctx.fill(); ctx.restore();
}
function drawIcon(ctx, kind, cx, by, h, o) {
  o = o || {}; const a = fin(o.a, 1); if (a <= 0.003) return; const build = fin(o.build, 1), lw = Math.max(1.4, h * 0.008);
  ctx.save(); ctx.globalAlpha *= a;
  if (build < 1) { ctx.beginPath(); ctx.rect(cx - h * 1.2, by - h * 1.4 * build - 4, h * 2.4, h * 1.4 * build + 40); ctx.clip(); }
  ctx.fillStyle = 'rgba(2,2,30,0.34)'; ctx.beginPath(); ctx.ellipse(cx, by + 2, h * 0.42, h * 0.025, 0, 0, TAU); ctx.fill();
  ctx.strokeStyle = T.navy; ctx.lineWidth = lw; ctx.lineJoin = 'round';
  if (kind === 'block') {                                           // nine-storey panel apartment block
    const w = 0.64 * h, x0 = cx - w / 2, hh = 0.86 * h; iconBody(ctx, x0, by - hh, x0 + w, by, h);
    ctx.fillStyle = T.gold; ctx.fillRect(x0 - h * 0.012, by - hh - h * 0.03, w + h * 0.024, h * 0.036); ctx.strokeRect(x0 - h * 0.012, by - hh - h * 0.03, w + h * 0.024, h * 0.036);
    const cols = 5, rows = 9, ww = w * 0.1, wh = h * 0.05, px = (w - cols * ww) / (cols + 1), top = by - hh + h * 0.06, pitch = (hh - h * 0.17) / rows;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) iconWin(ctx, x0 + px + c * (ww + px), top + r * pitch, ww, wh, (r * 7 + c * 3) % 11 === 0);
    ctx.fillStyle = '#7F88B0'; ctx.fillRect(cx - w * 0.07, by - h * 0.085, w * 0.14, h * 0.085); ctx.strokeRect(cx - w * 0.07, by - h * 0.085, w * 0.14, h * 0.085);
    ctx.strokeStyle = T.navy; ctx.beginPath(); ctx.moveTo(cx + w * 0.3, by - hh - h * 0.03); ctx.lineTo(cx + w * 0.3, by - hh - h * 0.12); ctx.stroke();
  } else if (kind === 'school') {                                   // a long two-storey school with a central gable and a clock
    const w = 0.96 * h, x0 = cx - w / 2, hh = 0.46 * h; iconBody(ctx, x0, by - hh, x0 + w, by, h);
    ctx.fillStyle = T.gold; ctx.fillRect(x0 - h * 0.01, by - hh - h * 0.026, w + h * 0.02, h * 0.03); ctx.strokeRect(x0 - h * 0.01, by - hh - h * 0.026, w + h * 0.02, h * 0.03);
    const gw = 0.26 * h, gh = 0.66 * h; iconBody(ctx, cx - gw / 2, by - gh, cx + gw / 2, by, h, true);
    ctx.fillStyle = '#9AA2C6'; ctx.beginPath(); ctx.moveTo(cx - gw / 2 - h * 0.02, by - gh); ctx.lineTo(cx, by - gh - h * 0.13); ctx.lineTo(cx + gw / 2 + h * 0.02, by - gh); ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#FFFFFF'; ctx.beginPath(); ctx.arc(cx, by - gh + h * 0.07, h * 0.055, 0, TAU); ctx.fill(); ctx.stroke(); ctx.strokeStyle = T.navy; ctx.beginPath(); ctx.moveTo(cx, by - gh + h * 0.07); ctx.lineTo(cx, by - gh + h * 0.035); ctx.moveTo(cx, by - gh + h * 0.07); ctx.lineTo(cx + h * 0.03, by - gh + h * 0.07); ctx.stroke();
    for (const s of [-1, 1]) for (let c = 0; c < 3; c++) for (let r = 0; r < 2; r++) iconWin(ctx, cx + s * (gw / 2 + h * 0.06 + c * h * 0.105) - (s < 0 ? h * 0.07 : 0), by - hh + h * 0.07 + r * h * 0.17, h * 0.07, h * 0.1, (c + r) % 5 === 4);
    ctx.fillStyle = '#12134F'; ctx.fillRect(cx - h * 0.04, by - h * 0.14, h * 0.08, h * 0.14); ctx.strokeStyle = T.navy; ctx.strokeRect(cx - h * 0.04, by - h * 0.14, h * 0.08, h * 0.14);
    ctx.fillStyle = '#C9CEE5'; ctx.fillRect(cx - h * 0.075, by - h * 0.02, h * 0.15, h * 0.02);
  } else if (kind === 'ferris') {                                   // Ferris wheel with 12 gold gondolas (slowly turning), A-frame legs
    const R = 0.37 * h, hx = cx, hy = by - 0.6 * h, rot = fin(o.rot, 0);
    ctx.strokeStyle = T.navy; ctx.lineWidth = lw * 2.2; ctx.lineCap = 'round'; shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.02);
    ctx.beginPath(); ctx.moveTo(hx - 0.24 * h, by); ctx.lineTo(hx, hy); ctx.lineTo(hx + 0.24 * h, by); ctx.stroke(); noShadow(ctx);
    ctx.strokeStyle = '#E3E6F2'; ctx.lineWidth = lw * 1.1; ctx.beginPath(); ctx.moveTo(hx - 0.24 * h, by); ctx.lineTo(hx, hy); ctx.lineTo(hx + 0.24 * h, by); ctx.stroke();
    ctx.strokeStyle = T.navy; ctx.lineWidth = lw * 1.6; shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.014, h * 0.018); ctx.beginPath(); ctx.arc(hx, hy, R, 0, TAU); ctx.stroke(); noShadow(ctx);
    ctx.strokeStyle = '#E3E6F2'; ctx.lineWidth = lw * 0.8; ctx.beginPath(); ctx.arc(hx, hy, R, 0, TAU); ctx.stroke();
    ctx.strokeStyle = T.navy; ctx.lineWidth = lw * 0.9; ctx.beginPath(); for (let k = 0; k < 12; k++) { const an = rot + k * TAU / 12; ctx.moveTo(hx, hy); ctx.lineTo(hx + Math.cos(an) * R, hy + Math.sin(an) * R); } ctx.stroke();
    ctx.beginPath(); ctx.arc(hx, hy, R * 0.55, 0, TAU); ctx.stroke();
    for (let k = 0; k < 12; k++) { const an = rot + k * TAU / 12, gx = hx + Math.cos(an) * R, gy = hy + Math.sin(an) * R, gw = h * 0.075, gh = h * 0.065;
      ctx.fillStyle = T.gold; ctx.beginPath(); rrect(ctx, gx - gw / 2, gy, gw, gh, gw * 0.25); ctx.fill(); ctx.strokeStyle = T.navy; ctx.lineWidth = lw; ctx.stroke(); ctx.fillStyle = '#9AA2C6'; ctx.fillRect(gx - gw / 2, gy - gh * 0.12, gw, gh * 0.2); }
    ctx.fillStyle = T.gold; ctx.beginPath(); ctx.arc(hx, hy, h * 0.03, 0, TAU); ctx.fill(); ctx.strokeStyle = T.navy; ctx.stroke();
  } else if (kind === 'house') {
    const w = 0.62 * h, x0 = cx - w / 2, hh = 0.42 * h; iconBody(ctx, x0, by - hh, x0 + w, by, h);
    ctx.fillStyle = T.gold; ctx.beginPath(); ctx.moveTo(x0 - h * 0.05, by - hh); ctx.lineTo(cx, by - hh - h * 0.26); ctx.lineTo(x0 + w + h * 0.05, by - hh); ctx.closePath(); shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.02); ctx.fill(); noShadow(ctx); ctx.stroke();
    ctx.fillStyle = '#E3E6F2'; ctx.fillRect(cx + w * 0.22, by - hh - h * 0.2, h * 0.06, h * 0.12); ctx.strokeRect(cx + w * 0.22, by - hh - h * 0.2, h * 0.06, h * 0.12);
    iconWin(ctx, x0 + w * 0.12, by - hh * 0.78, w * 0.22, hh * 0.34, false); iconWin(ctx, x0 + w * 0.66, by - hh * 0.78, w * 0.22, hh * 0.34, true);
    ctx.fillStyle = '#12134F'; ctx.fillRect(cx - w * 0.1, by - hh * 0.62, w * 0.2, hh * 0.62); ctx.strokeRect(cx - w * 0.1, by - hh * 0.62, w * 0.2, hh * 0.62);
  } else if (kind === 'bus') {                                       // side view, facing right
    const w = 1.0 * h, x0 = cx - w / 2, hh = 0.4 * h, y0 = by - hh - h * 0.06; const g = ctx.createLinearGradient(0, y0, 0, y0 + hh); g.addColorStop(0, '#F6F7FC'); g.addColorStop(1, '#B9BFD9');
    shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.02); ctx.fillStyle = g; ctx.beginPath(); rrect(ctx, x0, y0, w, hh, h * 0.05); ctx.fill(); noShadow(ctx); ctx.stroke();
    ctx.fillStyle = T.gold; ctx.fillRect(x0, y0 + hh * 0.66, w, hh * 0.12); ctx.strokeRect(x0, y0 + hh * 0.66, w, hh * 0.12);
    for (let i = 0; i < 6; i++) iconWin(ctx, x0 + w * 0.06 + i * w * 0.145, y0 + hh * 0.12, w * 0.115, hh * 0.38, false);
    for (const wx of [0.22, 0.76]) { ctx.fillStyle = '#1A1C47'; ctx.beginPath(); ctx.arc(x0 + w * wx, by - h * 0.06, h * 0.075, 0, TAU); ctx.fill(); ctx.fillStyle = '#C7CBE0'; ctx.beginPath(); ctx.arc(x0 + w * wx, by - h * 0.06, h * 0.038, 0, TAU); ctx.fill(); }
  } else if (kind === 'pine') {
    shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.02); ctx.fillStyle = '#B9BFD9'; ctx.fillRect(cx - h * 0.035, by - h * 0.16, h * 0.07, h * 0.16); noShadow(ctx); ctx.strokeRect(cx - h * 0.035, by - h * 0.16, h * 0.07, h * 0.16);
    for (let k = 0; k < 3; k++) { const y1 = by - h * 0.12 - k * h * 0.27, w = h * (0.46 - k * 0.1), g = ctx.createLinearGradient(cx - w / 2, 0, cx + w / 2, 0); g.addColorStop(0, '#58C4CE'); g.addColorStop(1, '#2A8C97');
      shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.016, h * 0.02); ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(cx - w / 2, y1); ctx.lineTo(cx, y1 - h * 0.4); ctx.lineTo(cx + w / 2, y1); ctx.closePath(); ctx.fill(); noShadow(ctx); ctx.stroke(); }
  } else if (kind === 'factory') {
    const w = 0.9 * h, x0 = cx - w / 2, hh = 0.38 * h; iconBody(ctx, x0, by - hh, x0 + w, by, h);
    for (let k = 0; k < 4; k++) { ctx.fillStyle = '#9AA2C6'; ctx.beginPath(); ctx.moveTo(x0 + k * w * 0.25, by - hh); ctx.lineTo(x0 + k * w * 0.25, by - hh - h * 0.14); ctx.lineTo(x0 + (k + 1) * w * 0.25, by - hh); ctx.closePath(); ctx.fill(); ctx.stroke(); }
    for (const [sx, sh] of [[0.78, 0.62], [0.9, 0.5]]) { const x = x0 + w * sx; ctx.fillStyle = '#E3E6F2'; ctx.fillRect(x - h * 0.03, by - hh - h * (sh - 0.38), h * 0.06, h * (sh - 0.38)); ctx.strokeRect(x - h * 0.03, by - hh - h * (sh - 0.38), h * 0.06, h * (sh - 0.38)); ctx.fillStyle = T.gold; ctx.fillRect(x - h * 0.03, by - hh - h * (sh - 0.38), h * 0.06, h * 0.03); }
    for (let c = 0; c < 6; c++) iconWin(ctx, x0 + w * 0.06 + c * w * 0.14, by - hh * 0.7, w * 0.09, hh * 0.3, c === 2);
  } else if (kind === 'clock') drawClock(ctx, cx, by - h * 0.5, h * 0.46, { min: o.min });
  else if (kind === 'trefoil') drawTrefoil(ctx, cx, by - h * 0.5, h * 0.46, { rot: o.rot });
  ctx.restore();
}
function drawAnyIcon(ctx, name, cx, by, h, o) { if (MISSILE[name]) return drawMissile(ctx, name, cx, by, h, o); return drawIcon(ctx, name, cx, by, h, o); }
// ══ part 5e · hero icon op + icon cards (a generalised card stack: white cards with an icon drop in, scroll, merge into one hero) ═════════════════════════════
// a flat-vector icon (apartment block, school, Ferris wheel, house, bus, pine, factory, clock, trefoil, missiles) standing on the ground: rises from below, idles (wheel turns, sway); min keys drive a clock
OPS.icon = function (n) {
  const t1 = fin(n.t1, 1e9), rd = fin(n.rise_dur, 0.7), mk = n.min ? normKeys(n.min) : null, ak = normKeys(n.a || [[0, 1]]), xk = compileK({ x: n.xk || [[0, n.x]] }).x;
  return { id: n.id, t0: n.t0, t1, z: fin(n.z, 6), space: n.space === 'screen' ? undefined : (n.space || 'world'), tags: ['icon'],
    mv: t => (t < n.t0 + rd ? 300 : 0) + 4,
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return; const e = rd > 0 ? EASE.outCubic(cl(age / rd)) : 1, sw = fin(n.sway, 0) ? Math.sin(age * 1.3) * n.sway : 0;
      drawAnyIcon(ctx, n.kind, kv(xk, t, n.x), n.by + sw, n.h, { build: e, a: kv(ak, t, 1) * cl(age * 8), rot: age * fin(n.spin, 0.35), min: mk ? kv(mk, t, 0) : undefined, glow: 0.5 + 0.5 * Math.sin(age * 5) });
    } };
};
function drawCardFace(ctx, w, h, item, t) {
  ctx.save(); const g = ctx.createLinearGradient(0, -h / 2, 0, h / 2); g.addColorStop(0, '#F6F7FC'); g.addColorStop(1, '#C3C9E2');
  shadow(ctx, 'rgba(8,6,70,0.92)', 0, h * 0.04, h * 0.055); ctx.fillStyle = g; ctx.beginPath(); rrect(ctx, -w / 2, -h / 2, w, h, h * 0.09); ctx.fill(); noShadow(ctx);
  ctx.strokeStyle = T.navy; ctx.lineWidth = 3; ctx.stroke();
  ctx.fillStyle = T.gold; ctx.beginPath(); rrect(ctx, -w / 2 + 4, -h / 2 + 4, w - 8, h * 0.13, h * 0.06); ctx.fill();
  drawAnyIcon(ctx, item.icon, 0, h * 0.34, h * 0.64, { rot: t * 0.5, glow: 0.5, a: 1 });
  if (item.label) txt(ctx, String(item.label).toUpperCase(), -w / 2 + h * 0.12, -h / 2 + h * 0.105, { face: FONT.cap, size: h * 0.1, color: T.ink, track: h * 0.012 });
  ctx.restore();
}
// cards drop in one by one into a vertical list (the first from the top-right), the list scrolls, every card flies to the hero spot and fades; the LAST card's icon becomes the hero (OPS.icon, drawn by the skill)
OPS.cards = function (n) {
  const t1 = fin(n.t1, 1e9), enters = n.enters, N = enters.length, slotY = n.slots, cw = fin(n.card_w, 300), ch = fin(n.card_h, 140), hero = n.hero || { x: 480, y: 372 };
  const mt = n.merge_t0, md = fin(n.merge_dur, 1.2), st = fin(n.scroll_t0, mt - 0.5);
  return { id: n.id, t0: enters[0], t1, z: fin(n.z, 10), tags: ['cards'], mv: t => (t > mt - 0.6 && t < mt + md ? 500 : 0),
    draw(ctx, t, F) {
      const sc = EASE.smooth(cl((t - st) / 0.9)) * -fin(n.scroll, 120);
      for (let i = 0; i < N; i++) {
        const age = t - enters[i]; if (age < 0) continue;
        const fromY = i === 0 ? -140 : 700, fromX = i === 0 ? 700 : 480, pe = EASE.outCubic(cl(age / 0.8));
        let x = mix(fromX, 480, pe), y = mix(fromY, slotY[i], pe) + sc, rot = (1 - pe) * (i === 0 ? 14 : -7) * (i % 2 ? 1 : -1), s = 1, al = 1;
        if (t > mt) { const me = smoother((t - mt - i * 0.06) / md); x = mix(x, hero.x, me); y = mix(y, hero.y - 20, me); rot += bell(me) * (i % 2 ? 9 : -9); s = mix(1, 1.15, me); al = 1 - sstep((me - 0.5) / 0.5); }
        const idle = cl((age - 0.9) / 0.5), fl = Math.sin(t * 1.7 + i * 2.1) * 4.5 * idle, tl = Math.sin(t * 1.2 + i * 1.3) * 1.4 * idle;
        if (al <= 0.003) continue;
        ctx.save(); ctx.globalAlpha *= al * cl(age / 0.2); ctx.translate(x, y + fl); ctx.rotate((rot + tl) * DEG); ctx.scale(s, s); CUR.s *= s; drawCardFace(ctx, cw, ch, n.items[i], t); ctx.restore();
      }
    } };
};
// ══ part 5f · baked map kits (generated by tools/gen_kits.py): level meta + geo rings — kit 'ukr' = Ukraine / Belarus / the Chernobyl exclusion zone ══
Object.assign(KITMAPS, {"ua_wide":{"z":6,"size":[1365,1208],"proj":{"x0":8920.178,"y0":4934.696},"bbox":[16.0,41.0,46.0,58.0]},"ua_mid":{"z":8,"size":[1547,1163],"proj":{"x0":37501.156,"y0":21287.833},"bbox":[26.0,49.2,34.5,53.2]},"ua_zone":{"z":10,"size":[2039,1629],"proj":{"x0":151897.884,"y0":86649.225},"bbox":[28.6,50.55,31.4,51.95]}});
KITGEO.ukr = {"ukr":[[[31.764,52.1],[31.825,52.104],[31.859,52.1],[31.883,52.086],[31.892,52.036],[31.928,52.031],[31.98,52.047],[32.018,52.05],[32.077,52.04],[32.095,52.04],[32.234,52.081],[32.277,52.103],[32.307,52.141],[32.318,52.202],[32.329,52.219],[32.361,52.236],[32.367,52.247],[32.34,52.287],[32.354,52.322],[32.394,52.327],[32.48,52.307],[32.529,52.316],[32.725,52.252],[32.844,52.263],[32.891,52.243],[32.927,52.247],[33.029,52.303],[33.049,52.309],[33.071,52.304],[33.197,52.368],[33.438,52.339],[33.481,52.358],[33.499,52.341],[33.494,52.303],[33.51,52.288],[33.688,52.355],[33.803,52.355],[33.839,52.314],[33.901,52.286],[33.92,52.27],[33.958,52.224],[34.021,52.197],[34.055,52.171],[34.072,52.149],[34.073,52.128],[34.057,52.105],[34.062,52.05],[34.068,52.031],[34.1,51.993],[34.104,51.975],[34.097,51.952],[34.145,51.952],[34.167,51.942],[34.232,51.895],[34.233,51.878],[34.277,51.882],[34.37,51.827],[34.386,51.818],[34.413,51.777],[34.413,51.736],[34.376,51.709],[34.127,51.681],[34.09,51.667],[34.079,51.643],[34.091,51.633],[34.14,51.621],[34.16,51.576],[34.203,51.546],[34.224,51.515],[34.219,51.427],[34.187,51.394],[34.23,51.367],[34.28,51.361],[34.3,51.368],[34.309,51.334],[34.284,51.301],[34.244,51.274],[34.187,51.249],[34.259,51.23],[34.282,51.226],[34.336,51.251],[34.372,51.257],[34.41,51.253],[34.514,51.23],[34.579,51.236],[34.608,51.234],[34.622,51.225],[34.642,51.181],[34.675,51.168],[34.748,51.164],[34.946,51.215],[34.962,51.216],[35.0,51.202],[35.06,51.212],[35.08,51.208],[35.144,51.058],[35.173,51.04],[35.308,51.047],[35.346,51.037],[35.355,51.026],[35.333,51.0],[35.278,50.992],[35.283,50.961],[35.294,50.938],[35.33,50.929],[35.342,50.916],[35.342,50.876],[35.378,50.834],[35.378,50.797],[35.418,50.779],[35.438,50.762],[35.447,50.735],[35.445,50.688],[35.468,50.669],[35.391,50.646],[35.377,50.635],[35.378,50.622],[35.425,50.5],[35.447,50.476],[35.522,50.459],[35.555,50.433],[35.571,50.376],[35.593,50.36],[35.691,50.344],[35.738,50.381],[35.837,50.423],[35.933,50.43],[36.105,50.421],[36.169,50.384],[36.269,50.281],[36.293,50.274],[36.34,50.281],[36.381,50.304],[36.401,50.307],[36.536,50.267],[36.532,50.228],[36.55,50.212],[36.595,50.204],[36.636,50.214],[36.66,50.244],[36.683,50.261],[36.849,50.324],[36.914,50.339],[36.98,50.342],[37.052,50.335],[37.196,50.362],[37.227,50.377],[37.285,50.415],[37.315,50.423],[37.416,50.432],[37.436,50.425],[37.465,50.367],[37.481,50.34],[37.569,50.313],[37.599,50.291],[37.598,50.197],[37.632,50.174],[37.727,50.078],[37.916,50.004],[38.001,49.899],[38.023,49.909],[38.066,49.927],[38.091,49.928],[38.12,49.919],[38.166,49.94],[38.174,50.06],[38.3,50.061],[38.314,50.05],[38.345,49.992],[38.377,49.975],[38.498,49.948],[38.665,49.963],[38.676,49.927],[38.687,49.914],[38.748,49.886],[38.852,49.866],[38.937,49.803],[39.032,49.807],[39.068,49.821],[39.117,49.865],[39.157,49.873],[39.182,49.859],[39.237,49.765],[39.261,49.745],[39.29,49.732],[39.328,49.727],[39.444,49.749],[39.498,49.728],[39.558,49.724],[39.623,49.614],[39.801,49.543],[39.86,49.545],[39.914,49.563],[39.974,49.602],[40.017,49.608],[40.118,49.589],[40.13,49.58],[40.127,49.559],[40.111,49.545],[40.055,49.52],[40.035,49.487],[40.04,49.456],[40.062,49.425],[40.159,49.333],[40.134,49.236],[39.952,49.124],[39.931,49.101],[39.918,49.048],[39.68,49.02],[39.673,48.971],[39.76,48.896],[39.896,48.88],[39.918,48.872],[39.95,48.852],[39.972,48.86],[40.01,48.888],[40.035,48.885],[40.055,48.869],[40.053,48.85],[40.02,48.813],[39.975,48.79],[39.934,48.786],[39.824,48.816],[39.779,48.808],[39.704,48.746],[39.632,48.587],[39.669,48.589],[39.689,48.594],[39.81,48.584],[39.835,48.574],[39.855,48.556],[39.869,48.51],[39.842,48.499],[39.844,48.483],[39.923,48.376],[39.884,48.346],[39.815,48.308],[39.886,48.279],[39.905,48.28],[39.958,48.293],[39.979,48.29],[39.993,48.273],[39.99,48.253],[39.961,48.222],[39.913,48.198],[39.895,48.183],[39.842,48.12],[39.831,48.1],[39.83,48.077],[39.844,48.046],[39.842,48.036],[39.779,48.029],[39.76,48.015],[39.794,47.971],[39.76,47.833],[39.734,47.816],[39.7,47.812],[39.601,47.83],[39.392,47.823],[39.34,47.844],[39.32,47.846],[39.173,47.837],[39.133,47.83],[39.093,47.832],[39.036,47.857],[38.877,47.861],[38.831,47.848],[38.797,47.82],[38.771,47.781],[38.735,47.677],[38.714,47.676],[38.678,47.686],[38.562,47.627],[38.354,47.607],[38.319,47.591],[38.294,47.563],[38.275,47.528],[38.26,47.493],[38.264,47.422],[38.258,47.393],[38.188,47.301],[38.292,47.287],[38.301,47.276],[38.298,47.256],[38.204,47.193],[38.197,47.162],[38.201,47.131],[38.217,47.103],[38.197,47.089],[38.143,47.038],[38.109,47.027],[38.13,47.059],[38.13,47.074],[38.103,47.081],[38.071,47.1],[38.026,47.081],[37.861,47.101],[37.752,47.075],[37.711,47.074],[37.581,47.09],[37.547,47.081],[37.483,47.036],[37.378,46.934],[37.335,46.883],[37.313,46.876],[37.317,46.901],[37.295,46.92],[37.261,46.933],[37.227,46.937],[37.029,46.876],[36.854,46.801],[36.863,46.777],[36.829,46.731],[36.813,46.68],[36.789,46.672],[36.802,46.707],[36.802,46.724],[36.759,46.759],[36.696,46.78],[36.68,46.773],[36.635,46.78],[36.401,46.724],[36.248,46.62],[36.19,46.669],[35.902,46.653],[35.771,46.601],[35.629,46.499],[35.51,46.457],[35.475,46.435],[35.445,46.406],[35.38,46.369],[35.162,46.128],[35.0,46.073],[34.986,46.087],[35.017,46.112],[35.053,46.128],[35.045,46.142],[35.15,46.164],[35.2,46.183],[35.342,46.336],[35.346,46.361],[35.312,46.337],[35.292,46.336],[35.269,46.351],[35.258,46.374],[35.265,46.4],[35.285,46.437],[35.251,46.443],[35.215,46.462],[35.191,46.494],[35.166,46.494],[35.215,46.412],[35.108,46.297],[35.031,46.251],[34.935,46.236],[34.914,46.238],[34.905,46.256],[34.887,46.243],[34.882,46.222],[34.838,46.208],[34.819,46.186],[34.811,46.166],[34.819,46.142],[34.824,46.078],[34.838,46.047],[34.874,45.926],[35.002,45.729],[34.975,45.717],[34.871,45.773],[34.809,45.785],[34.79,45.803],[34.784,45.829],[34.784,45.9],[34.763,45.932],[34.736,45.953],[34.689,45.974],[34.531,45.981],[34.504,45.951],[34.464,45.955],[34.334,46.07],[34.302,46.07],[34.235,46.098],[34.106,46.095],[33.846,46.196],[33.715,46.196],[33.67,46.218],[33.661,46.148],[33.629,46.125],[33.614,46.145],[33.596,46.156],[33.571,46.15],[33.533,46.121],[33.559,46.087],[33.506,46.08],[33.485,46.053],[33.423,46.053],[33.384,46.087],[33.357,46.104],[33.332,46.107],[33.31,46.087],[33.29,46.095],[33.317,46.119],[33.316,46.131],[33.294,46.136],[33.215,46.128],[33.225,46.154],[33.234,46.224],[33.211,46.206],[33.175,46.153],[33.123,46.136],[33.024,46.17],[33.033,46.141],[33.019,46.128],[32.912,46.115],[32.752,46.133],[32.504,46.076],[32.263,46.128],[32.248,46.171],[32.27,46.205],[32.239,46.195],[32.187,46.197],[32.115,46.215],[32.077,46.25],[32.05,46.266],[32.018,46.257],[31.969,46.276],[31.886,46.32],[31.89,46.283],[31.883,46.279],[31.82,46.281],[31.802,46.285],[31.773,46.303],[31.767,46.318],[31.78,46.332],[31.816,46.348],[31.969,46.351],[32.03,46.389],[32.063,46.394],[32.054,46.406],[32.009,46.449],[31.912,46.456],[31.771,46.496],[31.726,46.501],[31.69,46.479],[31.685,46.462],[31.642,46.482],[31.524,46.564],[31.541,46.57],[31.582,46.545],[31.757,46.554],[31.861,46.52],[32.111,46.513],[32.221,46.495],[32.277,46.471],[32.318,46.464],[32.361,46.467],[32.399,46.478],[32.426,46.499],[32.408,46.517],[32.435,46.543],[32.633,46.633],[32.543,46.622],[32.408,46.569],[32.336,46.562],[32.237,46.605],[32.145,46.56],[32.133,46.57],[32.118,46.607],[32.023,46.629],[31.992,46.658],[31.98,46.677],[31.94,46.759],[31.937,46.8],[32.003,46.895],[32.007,46.93],[31.996,46.941],[31.946,46.947],[31.939,46.968],[31.976,47.009],[31.865,47.027],[31.893,47.068],[31.897,47.093],[31.883,47.119],[31.845,47.134],[31.816,47.197],[31.759,47.216],[31.742,47.259],[31.721,47.231],[31.726,47.22],[31.762,47.2],[31.807,47.193],[31.816,47.181],[31.816,47.123],[31.845,47.113],[31.874,47.093],[31.866,47.077],[31.845,47.054],[31.838,47.008],[31.948,46.999],[31.917,46.976],[31.899,46.944],[31.908,46.927],[31.926,46.923],[31.969,46.937],[31.946,46.86],[31.899,46.843],[31.877,46.829],[31.865,46.807],[31.865,46.78],[31.906,46.738],[31.899,46.694],[31.908,46.663],[31.892,46.644],[31.859,46.629],[31.814,46.623],[31.771,46.627],[31.674,46.653],[31.614,46.65],[31.596,46.643],[31.578,46.618],[31.494,46.629],[31.481,46.646],[31.49,46.664],[31.618,46.813],[31.598,46.821],[31.519,46.747],[31.508,46.745],[31.481,46.759],[31.456,46.796],[31.453,46.776],[31.456,46.755],[31.503,46.728],[31.506,46.72],[31.429,46.638],[31.337,46.601],[31.159,46.629],[30.992,46.601],[30.855,46.553],[30.803,46.56],[30.79,46.553],[30.754,46.516],[30.783,46.457],[30.799,46.447],[30.783,46.431],[30.772,46.396],[30.731,46.359],[30.715,46.348],[30.66,46.351],[30.657,46.339],[30.686,46.32],[30.682,46.3],[30.524,46.134],[30.495,46.08],[30.371,45.998],[30.261,45.895],[30.205,45.855],[30.139,45.82],[30.14,45.833],[30.135,45.889],[30.111,45.875],[30.095,45.815],[30.061,45.814],[30.014,45.84],[29.991,45.847],[29.969,45.839],[29.96,45.819],[29.953,45.772],[29.933,45.792],[29.922,45.77],[29.939,45.751],[29.919,45.741],[29.881,45.763],[29.802,45.737],[29.796,45.717],[29.804,45.704],[29.843,45.691],[29.865,45.672],[29.809,45.649],[29.789,45.655],[29.789,45.636],[29.746,45.623],[29.724,45.667],[29.685,45.704],[29.679,45.751],[29.694,45.782],[29.681,45.798],[29.634,45.822],[29.634,45.807],[29.652,45.789],[29.624,45.751],[29.625,45.728],[29.638,45.71],[29.604,45.691],[29.589,45.559],[29.629,45.546],[29.667,45.548],[29.661,45.526],[29.606,45.487],[29.622,45.454],[29.642,45.442],[29.656,45.452],[29.656,45.474],[29.672,45.477],[29.676,45.45],[29.708,45.453],[29.732,45.476],[29.748,45.463],[29.757,45.322],[29.73,45.258],[29.728,45.236],[29.708,45.223],[29.674,45.214],[29.66,45.216],[29.672,45.273],[29.667,45.312],[29.651,45.346],[29.57,45.395],[29.321,45.444],[29.282,45.422],[29.228,45.424],[29.192,45.406],[29.174,45.389],[28.967,45.32],[28.952,45.285],[28.931,45.279],[28.815,45.326],[28.79,45.322],[28.79,45.292],[28.761,45.282],[28.767,45.258],[28.803,45.244],[28.779,45.231],[28.709,45.227],[28.578,45.248],[28.329,45.323],[28.311,45.348],[28.281,45.401],[28.286,45.421],[28.2,45.462],[28.218,45.493],[28.27,45.521],[28.502,45.509],[28.504,45.566],[28.536,45.579],[28.524,45.593],[28.511,45.635],[28.473,45.657],[28.504,45.694],[28.533,45.711],[28.562,45.717],[28.563,45.736],[28.576,45.762],[28.644,45.767],[28.67,45.777],[28.67,45.812],[28.706,45.821],[28.738,45.837],[28.747,45.87],[28.729,45.922],[28.729,45.939],[28.758,45.961],[28.932,45.993],[28.958,46.001],[28.94,46.089],[29.015,46.183],[29.01,46.205],[28.95,46.243],[28.934,46.259],[28.945,46.321],[28.927,46.368],[28.92,46.405],[28.925,46.433],[28.945,46.455],[29.184,46.538],[29.201,46.524],[29.206,46.502],[29.208,46.418],[29.206,46.406],[29.183,46.377],[29.201,46.357],[29.283,46.397],[29.291,46.419],[29.289,46.452],[29.307,46.472],[29.375,46.416],[29.418,46.462],[29.456,46.484],[29.481,46.482],[29.487,46.462],[29.474,46.432],[29.496,46.421],[29.541,46.413],[29.598,46.363],[29.633,46.366],[29.654,46.422],[29.703,46.428],[29.726,46.455],[29.78,46.422],[29.829,46.339],[29.919,46.374],[30.038,46.369],[30.081,46.374],[30.108,46.392],[30.131,46.423],[30.059,46.437],[30.014,46.462],[30.021,46.471],[29.994,46.499],[29.967,46.494],[29.903,46.531],[29.899,46.553],[29.939,46.557],[29.949,46.579],[29.931,46.62],[29.944,46.663],[29.953,46.724],[29.931,46.803],[29.885,46.813],[29.872,46.837],[29.843,46.854],[29.786,46.855],[29.753,46.858],[29.696,46.905],[29.568,46.935],[29.561,46.962],[29.573,47.012],[29.604,47.046],[29.595,47.074],[29.57,47.092],[29.552,47.09],[29.532,47.066],[29.512,47.066],[29.481,47.106],[29.481,47.118],[29.53,47.124],[29.544,47.135],[29.544,47.234],[29.568,47.243],[29.58,47.26],[29.579,47.284],[29.557,47.324],[29.521,47.339],[29.481,47.338],[29.46,47.293],[29.442,47.282],[29.409,47.28],[29.381,47.293],[29.368,47.308],[29.359,47.353],[29.346,47.366],[29.301,47.378],[29.233,47.446],[29.202,47.447],[29.183,47.429],[29.165,47.439],[29.118,47.534],[29.183,47.614],[29.197,47.718],[29.238,47.756],[29.177,47.801],[29.237,47.87],[29.186,47.883],[29.123,47.976],[29.093,47.98],[29.06,47.969],[29.017,47.931],[28.981,47.926],[28.95,47.935],[28.832,48.025],[28.828,48.057],[28.799,48.112],[28.574,48.155],[28.542,48.156],[28.518,48.149],[28.479,48.065],[28.448,48.082],[28.419,48.122],[28.436,48.134],[28.437,48.15],[28.412,48.171],[28.389,48.168],[28.349,48.13],[28.317,48.135],[28.322,48.163],[28.364,48.191],[28.369,48.231],[28.34,48.24],[28.295,48.237],[28.239,48.212],[28.2,48.212],[28.189,48.223],[28.178,48.259],[28.094,48.238],[28.079,48.245],[28.099,48.284],[28.094,48.302],[28.056,48.321],[27.926,48.339],[27.885,48.378],[27.851,48.41],[27.786,48.442],[27.752,48.452],[27.627,48.451],[27.608,48.457],[27.604,48.484],[27.582,48.486],[27.557,48.475],[27.503,48.472],[27.482,48.451],[27.42,48.417],[27.343,48.436],[27.305,48.423],[27.208,48.361],[27.026,48.398],[27.028,48.358],[26.943,48.352],[26.843,48.394],[26.817,48.371],[26.789,48.376],[26.778,48.366],[26.789,48.326],[26.785,48.294],[26.754,48.286],[26.736,48.292],[26.699,48.325],[26.681,48.33],[26.625,48.283],[26.618,48.259],[26.303,48.212],[26.295,48.179],[26.297,48.156],[26.286,48.125],[26.256,48.072],[26.205,48.037],[26.173,47.993],[26.126,47.978],[25.917,47.968],[25.752,47.935],[25.262,47.898],[25.219,47.878],[25.122,47.771],[25.08,47.743],[24.897,47.71],[24.794,47.804],[24.713,47.826],[24.679,47.84],[24.661,47.854],[24.648,47.895],[24.542,47.943],[24.486,47.943],[24.429,47.952],[24.386,47.943],[24.348,47.921],[24.209,47.897],[24.009,47.961],[23.855,47.934],[23.781,47.988],[23.563,48.006],[23.46,47.971],[23.396,47.993],[23.36,47.993],[23.232,48.08],[23.162,48.096],[23.138,48.098],[23.118,48.092],[23.099,48.071],[23.077,48.024],[23.063,48.008],[23.021,47.985],[22.989,47.986],[22.938,48.006],[22.915,47.993],[22.924,47.973],[22.915,47.959],[22.877,47.947],[22.841,47.967],[22.832,47.979],[22.85,47.993],[22.861,48.029],[22.856,48.048],[22.83,48.073],[22.802,48.091],[22.746,48.116],[22.694,48.101],[22.6,48.101],[22.584,48.125],[22.555,48.177],[22.481,48.243],[22.357,48.243],[22.308,48.293],[22.298,48.314],[22.299,48.349],[22.29,48.358],[22.256,48.358],[22.256,48.373],[22.272,48.404],[22.236,48.416],[22.202,48.418],[22.132,48.404],[22.134,48.477],[22.148,48.509],[22.137,48.549],[22.139,48.569],[22.256,48.657],[22.294,48.667],[22.323,48.7],[22.328,48.721],[22.33,48.756],[22.357,48.776],[22.366,48.794],[22.362,48.845],[22.411,48.888],[22.415,48.911],[22.449,48.971],[22.521,48.993],[22.524,49.033],[22.539,49.072],[22.56,49.086],[22.643,49.043],[22.722,49.041],[22.744,49.045],[22.856,48.994],[22.866,49.01],[22.865,49.016],[22.848,49.034],[22.845,49.056],[22.854,49.085],[22.706,49.168],[22.681,49.161],[22.703,49.195],[22.739,49.275],[22.724,49.367],[22.713,49.391],[22.679,49.419],[22.641,49.529],[22.667,49.568],[22.742,49.634],[22.758,49.666],[22.827,49.697],[22.888,49.77],[22.924,49.786],[22.938,49.798],[22.951,49.827],[22.992,49.854],[23.102,49.957],[23.437,50.194],[23.565,50.258],[23.644,50.313],[23.658,50.327],[23.682,50.368],[23.712,50.382],[23.748,50.389],[23.928,50.391],[23.981,50.405],[24.004,50.438],[24.011,50.492],[24.074,50.514],[24.107,50.538],[24.096,50.557],[24.085,50.604],[24.108,50.63],[24.108,50.63],[24.083,50.669],[24.074,50.69],[24.081,50.713],[24.054,50.717],[24.027,50.728],[24.013,50.743],[24.026,50.767],[23.973,50.776],[23.959,50.789],[23.957,50.808],[23.97,50.825],[23.993,50.836],[24.13,50.839],[24.143,50.856],[23.979,50.938],[23.964,50.953],[23.955,50.984],[23.945,50.994],[23.912,51.007],[23.916,51.021],[23.905,51.063],[23.855,51.122],[23.874,51.136],[23.864,51.148],[23.743,51.217],[23.687,51.292],[23.635,51.305],[23.628,51.326],[23.633,51.339],[23.666,51.366],[23.684,51.37],[23.678,51.394],[23.698,51.405],[23.689,51.416],[23.649,51.454],[23.662,51.48],[23.615,51.497],[23.606,51.518],[23.624,51.516],[23.626,51.541],[23.599,51.589],[23.594,51.605],[23.63,51.629],[23.727,51.645],[23.75,51.645],[23.885,51.62],[23.941,51.582],[23.981,51.586],[24.13,51.67],[24.243,51.718],[24.272,51.743],[24.296,51.809],[24.312,51.828],[24.391,51.88],[24.639,51.892],[24.722,51.882],[25.003,51.91],[25.093,51.94],[25.138,51.949],[25.183,51.95],[25.352,51.921],[25.768,51.928],[26.081,51.901],[26.146,51.865],[26.175,51.856],[26.407,51.85],[26.445,51.806],[26.666,51.802],[26.855,51.749],[26.92,51.743],[27.021,51.764],[27.111,51.763],[27.15,51.757],[27.177,51.747],[27.185,51.731],[27.181,51.684],[27.188,51.664],[27.278,51.651],[27.275,51.634],[27.255,51.595],[27.267,51.587],[27.329,51.597],[27.388,51.591],[27.431,51.598],[27.478,51.624],[27.692,51.589],[27.705,51.568],[27.698,51.543],[27.663,51.492],[27.671,51.485],[27.699,51.467],[27.73,51.465],[27.788,51.511],[27.797,51.531],[27.793,51.565],[27.813,51.602],[27.831,51.613],[27.854,51.615],[27.876,51.608],[27.935,51.567],[27.973,51.558],[28.07,51.558],[28.211,51.652],[28.245,51.641],[28.25,51.613],[28.27,51.594],[28.311,51.574],[28.328,51.536],[28.347,51.526],[28.436,51.566],[28.488,51.572],[28.578,51.56],[28.603,51.553],[28.63,51.464],[28.646,51.439],[28.664,51.434],[28.704,51.443],[28.718,51.412],[28.747,51.414],[28.752,51.429],[28.752,51.484],[28.772,51.512],[28.799,51.532],[28.864,51.559],[28.981,51.57],[29.044,51.626],[29.084,51.631],[29.123,51.625],[29.161,51.604],[29.226,51.519],[29.228,51.455],[29.265,51.433],[29.298,51.374],[29.319,51.366],[29.402,51.396],[29.447,51.385],[29.467,51.385],[29.505,51.438],[29.661,51.493],[29.699,51.484],[29.737,51.44],[29.829,51.43],[29.847,51.433],[29.886,51.465],[30.149,51.485],[30.308,51.409],[30.329,51.388],[30.324,51.33],[30.355,51.305],[30.554,51.242],[30.579,51.303],[30.639,51.336],[30.632,51.384],[30.623,51.412],[30.588,51.427],[30.587,51.452],[30.619,51.467],[30.598,51.474],[30.563,51.522],[30.585,51.542],[30.535,51.553],[30.522,51.569],[30.544,51.583],[30.515,51.604],[30.556,51.624],[30.57,51.7],[30.614,51.703],[30.63,51.716],[30.635,51.74],[30.646,51.755],[30.619,51.762],[30.671,51.79],[30.662,51.82],[30.75,51.9],[30.788,51.901],[30.81,51.919],[30.803,51.939],[30.858,51.958],[30.88,51.974],[30.88,51.988],[30.941,51.993],[30.95,52.007],[30.941,52.02],[30.911,52.023],[30.925,52.042],[30.92,52.059],[30.959,52.075],[31.096,52.079],[31.136,52.077],[31.229,52.039],[31.305,52.098],[31.382,52.118],[31.764,52.1]],[[33.629,46.125],[33.661,46.148],[33.67,46.218],[33.715,46.196],[33.755,46.193],[33.801,46.203],[34.106,46.095],[34.235,46.098],[34.302,46.07],[34.334,46.07],[34.464,45.955],[34.504,45.951],[34.531,45.981],[34.689,45.974],[34.736,45.953],[34.763,45.932],[34.784,45.9],[34.784,45.829],[34.79,45.803],[34.809,45.785],[34.871,45.773],[34.917,45.748],[34.952,45.722],[34.975,45.717],[35.002,45.729],[35.045,45.67],[35.331,45.371],[35.481,45.298],[35.519,45.295],[35.695,45.33],[35.744,45.361],[35.834,45.471],[35.857,45.469],[35.861,45.46],[35.846,45.427],[35.871,45.404],[35.947,45.372],[35.987,45.362],[36.023,45.368],[36.051,45.395],[36.069,45.43],[36.118,45.457],[36.138,45.462],[36.253,45.461],[36.284,45.477],[36.3,45.474],[36.312,45.443],[36.341,45.457],[36.411,45.436],[36.471,45.446],[36.491,45.443],[36.532,45.409],[36.566,45.425],[36.583,45.428],[36.613,45.409],[36.631,45.374],[36.638,45.351],[36.631,45.341],[36.599,45.335],[36.503,45.347],[36.489,45.336],[36.485,45.316],[36.498,45.301],[36.437,45.272],[36.419,45.23],[36.41,45.171],[36.415,45.128],[36.455,45.092],[36.453,45.077],[36.44,45.067],[36.368,45.049],[36.278,45.045],[36.224,45.007],[36.048,45.049],[36.026,45.033],[35.994,44.998],[35.916,45.001],[35.848,44.992],[35.771,45.065],[35.706,45.095],[35.634,45.115],[35.591,45.12],[35.547,45.12],[35.506,45.113],[35.47,45.101],[35.416,45.071],[35.398,45.035],[35.407,45.02],[35.436,45.011],[35.362,44.986],[35.367,44.943],[35.319,44.97],[35.299,44.956],[35.274,44.967],[35.256,44.959],[35.233,44.926],[35.215,44.914],[35.155,44.901],[35.081,44.794],[35.038,44.799],[35.006,44.835],[34.952,44.841],[34.891,44.818],[34.721,44.811],[34.651,44.777],[34.469,44.729],[34.413,44.674],[34.381,44.631],[34.342,44.558],[34.324,44.544],[34.275,44.546],[34.242,44.507],[34.23,44.5],[34.183,44.492],[34.147,44.45],[34.102,44.425],[34.066,44.419],[33.958,44.383],[33.915,44.384],[33.852,44.401],[33.73,44.398],[33.785,44.425],[33.852,44.432],[33.843,44.456],[33.805,44.527],[33.776,44.532],[33.769,44.556],[33.73,44.554],[33.713,44.582],[33.751,44.624],[33.71,44.666],[33.625,44.662],[33.611,44.721],[33.69,44.754],[33.674,44.792],[33.618,44.816],[33.58,44.819],[33.571,44.853],[33.598,44.86],[33.609,44.872],[33.62,44.908],[33.62,44.932],[33.562,45.094],[33.537,45.117],[33.397,45.19],[33.26,45.156],[33.24,45.18],[33.173,45.197],[33.078,45.272],[32.9,45.355],[32.75,45.363],[32.664,45.32],[32.592,45.32],[32.536,45.338],[32.513,45.341],[32.482,45.409],[32.495,45.435],[32.525,45.458],[32.644,45.522],[32.705,45.531],[32.734,45.545],[32.758,45.565],[32.828,45.562],[32.824,45.587],[32.839,45.608],[32.869,45.63],[32.938,45.663],[33.164,45.736],[33.181,45.755],[33.159,45.769],[33.179,45.78],[33.195,45.765],[33.231,45.751],[33.265,45.754],[33.483,45.855],[33.521,45.841],[33.555,45.847],[33.578,45.868],[33.62,45.882],[33.641,45.876],[33.659,45.859],[33.692,45.861],[33.694,45.914],[33.708,45.91],[33.776,45.929],[33.74,45.947],[33.683,45.959],[33.62,45.951],[33.647,45.98],[33.63,45.996],[33.643,46.015],[33.629,46.068],[33.648,46.09],[33.629,46.125]],[[33.73,44.398],[33.721,44.4],[33.645,44.425],[33.578,44.497],[33.517,44.491],[33.486,44.511],[33.38,44.565],[33.375,44.585],[33.559,44.624],[33.524,44.629],[33.515,44.649],[33.544,44.683],[33.546,44.709],[33.517,44.785],[33.56,44.85],[33.571,44.853],[33.58,44.819],[33.618,44.816],[33.674,44.792],[33.69,44.754],[33.611,44.721],[33.625,44.662],[33.71,44.666],[33.751,44.624],[33.713,44.582],[33.73,44.554],[33.769,44.556],[33.776,44.532],[33.805,44.527],[33.843,44.456],[33.852,44.432],[33.785,44.425],[33.73,44.398]]],"zone":[[[29.3065,51.1553],[29.3162,51.1315],[29.3213,51.1278],[29.3282,51.1268],[29.3306,51.1576],[29.335,51.1582],[29.3489,51.16],[29.4275,51.1239],[29.4618,51.1321],[29.4739,51.1276],[29.488,51.1352],[29.4904,51.1318],[29.4919,51.1295],[29.5058,51.1346],[29.5088,51.1315],[29.5126,51.1335],[29.5169,51.1291],[29.5236,51.1226],[29.5395,51.1277],[29.5434,51.1224],[29.5454,51.1231],[29.5415,51.1287],[29.5441,51.1299],[29.5475,51.1279],[29.5563,51.1311],[29.5559,51.1326],[29.5783,51.1349],[29.5774,51.136],[29.5776,51.1372],[29.5809,51.1468],[29.5964,51.1457],[29.5928,51.1491],[29.5932,51.1529],[29.6078,51.1509],[29.6214,51.1525],[29.6112,51.1683],[29.6035,51.1669],[29.5567,51.1735],[29.5363,51.1802],[29.4955,51.1855],[29.4876,51.1876],[29.4148,51.1819],[29.3965,51.1923],[29.3871,51.1966],[29.3812,51.2291],[29.4164,51.2267],[29.4003,51.2342],[29.4004,51.2461],[29.4035,51.2412],[29.4172,51.2335],[29.4183,51.2351],[29.4547,51.2286],[29.4698,51.2265],[29.4667,51.2324],[29.4623,51.2348],[29.4638,51.2374],[29.4714,51.237],[29.4747,51.2379],[29.476,51.2387],[29.4752,51.2418],[29.4782,51.2427],[29.4788,51.2463],[29.4748,51.2492],[29.493,51.2557],[29.4966,51.2622],[29.5335,51.2584],[29.5613,51.2575],[29.58,51.2454],[29.6024,51.2393],[29.6209,51.237],[29.6689,51.2394],[29.6813,51.2455],[29.7085,51.2531],[29.7354,51.2545],[29.7525,51.2533],[29.7583,51.2591],[29.8516,51.2345],[29.8714,51.2047],[29.8745,51.2033],[29.8776,51.2019],[29.8799,51.1864],[29.8797,51.1819],[29.8793,51.1715],[29.8825,51.1702],[29.8861,51.1624],[29.8823,51.1522],[29.8798,51.15],[29.8733,51.1497],[29.8732,51.1471],[29.8878,51.1423],[29.8881,51.1385],[29.8881,51.1384],[29.883,51.1368],[29.8866,51.1334],[29.9091,51.1376],[29.9115,51.1419],[29.9135,51.1418],[29.9168,51.1387],[29.9168,51.1323],[29.9214,51.131],[29.9573,51.1345],[29.9618,51.1305],[29.9734,51.1276],[30.0207,51.1286],[30.021,51.1346],[30.0211,51.1347],[30.0363,51.1298],[30.0593,51.1298],[30.0684,51.1278],[30.0824,51.1287],[30.082,51.1263],[30.0867,51.1251],[30.0974,51.1299],[30.1214,51.1177],[30.1435,51.1183],[30.1454,51.1152],[30.1695,51.1121],[30.1959,51.1117],[30.1969,51.1175],[30.2011,51.1204],[30.2051,51.1201],[30.206,51.1172],[30.2241,51.1162],[30.2554,51.1103],[30.2963,51.1208],[30.3104,51.1205],[30.3191,51.1073],[30.3189,51.1029],[30.3308,51.0948],[30.3483,51.0914],[30.3563,51.0856],[30.3604,51.086],[30.3606,51.089],[30.3608,51.0891],[30.3635,51.0893],[30.3701,51.0882],[30.3702,51.0874],[30.37,51.0862],[30.3746,51.0857],[30.3794,51.0854],[30.3792,51.0837],[30.3793,51.0836],[30.385,51.0834],[30.3895,51.0886],[30.404,51.086],[30.4045,51.0861],[30.4821,51.0917],[30.484,51.0936],[30.4859,51.0956],[30.4932,51.0984],[30.5137,51.1028],[30.5166,51.1134],[30.5121,51.1192],[30.4981,51.129],[30.4917,51.1395],[30.49,51.1452],[30.4905,51.1651],[30.4999,51.1752],[30.5079,51.1763],[30.5288,51.1737],[30.541,51.1797],[30.5364,51.1841],[30.5218,51.1846],[30.5172,51.1872],[30.5298,51.1985],[30.5307,51.2021],[30.5052,51.2268],[30.506,51.2283],[30.5134,51.2328],[30.5259,51.2361],[30.5321,51.2361],[30.5506,51.2297],[30.5539,51.2305],[30.5584,51.2326],[30.5613,51.236],[30.5613,51.2392],[30.5552,51.2504],[30.5427,51.2557],[30.5386,51.2627],[30.5045,51.2798],[30.4636,51.2728],[30.4596,51.2736],[30.4535,51.2734],[30.4516,51.2763],[30.4543,51.2786],[30.4509,51.2827],[30.4525,51.2857],[30.4525,51.2858],[30.4576,51.2857],[30.4641,51.291],[30.4581,51.2986],[30.4638,51.3066],[30.4436,51.3085],[30.424,51.3056],[30.3976,51.3127],[30.3915,51.3215],[30.343,51.3516],[30.3242,51.3605],[30.3431,51.3699],[30.3446,51.3738],[30.3464,51.3759],[30.3575,51.3787],[30.3549,51.3889],[30.3518,51.3901],[30.3481,51.3991],[30.3464,51.4137],[30.3424,51.4204],[30.3517,51.423],[30.3346,51.4262],[30.3224,51.4336],[30.3196,51.4394],[30.3114,51.443],[30.3092,51.447],[30.2885,51.4635],[30.2698,51.4701],[30.2467,51.4855],[30.2124,51.4931],[30.1802,51.5125],[30.1685,51.5093],[30.1639,51.489],[30.1593,51.4895],[30.1479,51.4932],[30.1339,51.5009],[30.1331,51.5048],[30.128,51.5061],[30.121,51.5046],[30.1265,51.4905],[30.1199,51.4877],[30.1174,51.4874],[30.0705,51.499],[30.0597,51.4989],[30.0517,51.4986],[30.0358,51.5039],[30.0142,51.5051],[30.0126,51.5037],[30.017,51.5028],[30.0211,51.4965],[30.0174,51.4956],[30.0149,51.4902],[30.0081,51.4893],[30.004,51.4862],[29.9909,51.4825],[29.9852,51.4864],[29.9771,51.4863],[29.9729,51.4831],[29.9708,51.474],[29.9624,51.4709],[29.9552,51.4717],[29.9493,51.4748],[29.9472,51.4785],[29.949,51.484],[29.9448,51.4865],[29.9366,51.4888],[29.9323,51.4921],[29.9266,51.4921],[29.923,51.4881],[29.9111,51.4876],[29.9084,51.4868],[29.9068,51.4853],[29.8936,51.4853],[29.8939,51.4802],[29.8856,51.4784],[29.8859,51.4775],[29.8863,51.4756],[29.8916,51.4739],[29.8891,51.4627],[29.8836,51.4607],[29.8788,51.4578],[29.8829,51.4499],[29.8814,51.4462],[29.8522,51.4499],[29.8499,51.4554],[29.8465,51.4584],[29.8172,51.4498],[29.8155,51.4552],[29.8135,51.46],[29.7944,51.4581],[29.7978,51.4465],[29.7975,51.4433],[29.7973,51.4417],[29.7912,51.4444],[29.7862,51.4467],[29.7789,51.4484],[29.7705,51.4493],[29.7443,51.4574],[29.7448,51.4594],[29.7463,51.4649],[29.7382,51.4747],[29.7373,51.4764],[29.7347,51.4813],[29.7352,51.4867],[29.7334,51.4899],[29.7318,51.4924],[29.7422,51.4932],[29.7463,51.502],[29.7446,51.5062],[29.7445,51.5063],[29.7395,51.5093],[29.7395,51.512],[29.7443,51.5129],[29.7452,51.5131],[29.7463,51.5153],[29.7404,51.5311],[29.7377,51.5316],[29.7297,51.5292],[29.7167,51.5299],[29.7111,51.5275],[29.7097,51.5231],[29.702,51.519],[29.6949,51.5172],[29.6917,51.5177],[29.6767,51.5122],[29.6742,51.5099],[29.6747,51.5057],[29.6728,51.503],[29.6678,51.5023],[29.6546,51.5063],[29.6464,51.4992],[29.6433,51.499],[29.6389,51.5042],[29.6336,51.5063],[29.6245,51.4944],[29.616,51.4928],[29.6116,51.4937],[29.6088,51.4937],[29.6087,51.4872],[29.6068,51.4832],[29.6097,51.4794],[29.6098,51.4794],[29.6091,51.4747],[29.6059,51.4716],[29.5793,51.4624],[29.5421,51.4827],[29.5388,51.4825],[29.538,51.4793],[29.5348,51.4744],[29.5355,51.4627],[29.5217,51.4524],[29.5191,51.4437],[29.5235,51.4389],[29.5221,51.4299],[29.5233,51.4238],[29.5208,51.4224],[29.5174,51.4245],[29.5151,51.4241],[29.5024,51.4021],[29.4957,51.3968],[29.4643,51.4039],[29.4516,51.4089],[29.4216,51.4151],[29.3958,51.4082],[29.3829,51.4022],[29.3692,51.3894],[29.3633,51.3893],[29.3605,51.3876],[29.3594,51.3759],[29.3934,51.3794],[29.393,51.3405],[29.3964,51.3275],[29.3681,51.2894],[29.3545,51.2744],[29.3413,51.2711],[29.3377,51.2704],[29.3349,51.2697],[29.3341,51.2712],[29.3296,51.271],[29.329,51.2711],[29.3285,51.2724],[29.3332,51.2781],[29.3314,51.2786],[29.3306,51.2775],[29.3293,51.2763],[29.3245,51.2756],[29.3101,51.2757],[29.3086,51.2733],[29.3075,51.2713],[29.3009,51.2739],[29.2675,51.2648],[29.3065,51.1553]]],"cities":{"Chernobyl NPP":[30.0994,51.3892],"Pripyat":[30.0572,51.4061],"Chernobyl":[30.2242,51.2722],"Kyiv":[30.5233,50.45],"Minsk":[27.5586,53.9006],"Gomel":[30.9842,52.4453],"Zhytomyr":[28.6667,50.25],"Yaniv":[30.0564,51.3942]}};

// ══ part 6 · skills (what a director / spec writes). Every skill registers ops on a panel; times are absolute scene seconds ═══════════════
// the big photo card on the blueprint ground with a magnifier lens (BL state 3: the reference's chip photo + circle zoom)
OPS.cardZoom = function (n) {
  const t1 = fin(n.t1, 1e9), w = fin(n.w, 520), h = fin(n.h, 292), cx = fin(n.x, 480), cy = fin(n.y, 262);
  const ent = n.enter || 'left', ed = fin(n.enter_dur, 0.7), xd = fin(n.exit_dur, 0.5), lt0 = fin(n.lens_t0, n.t0 + 1.4), lt1 = fin(n.lens_pop, lt0 + 0.7);
  const tgt = n.target || [0.33, 0.30], lens = n.lens || [0.78, 0.74], lr = fin(n.lens_r, 66), ring = fin(n.ring_r, 20), zoom = fin(n.lens_zoom, 3.4);
  return { id: n.id, t0: n.t0, t1: t1 + xd + 0.05, z: fin(n.z, 30), tags: ['card_zoom'],
    mv: t => (t < n.t0 + ed || t > t1 ? 300 : 0),
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return; const img = QA.img[n.img]; if (!img) return;
      const pe = EASE.outQuint(cl(age / ed)), px = EASE.inCubic(cl((t - t1) / xd));
      const ox = ent === 'left' ? -(1 - pe) * 760 : ent === 'right' ? (1 - pe) * 760 : 0, oy = ent === 'down' ? (1 - pe) * 600 : -px * 700;
      const drift = Math.sin(age * 0.8) * 1.4, zoomK = 1 + 0.05 * cl(age / 5);
      ctx.save(); ctx.translate(ox, oy + drift);
      drawPhoto(ctx, img, cx, cy, w, h, { frame: 5, rot: 0, zoom: zoomK, focus: n.focus });
      // target ring + lens
      const imgW = w - 10, imgH = h - 10, tx = cx - imgW / 2 + tgt[0] * imgW, ty = cy - imgH / 2 + tgt[1] * imgH;
      const rp = EASE.outBack(cl((t - lt0) / 0.35)), lp = EASE.outBack(cl((t - lt1) / 0.45));
      if (rp > 0.002) { ctx.save(); ctx.strokeStyle = '#FFFFFF'; ctx.lineWidth = 2.2; shadow(ctx, 'rgba(0,0,0,0.5)', 5, 0, 1); ctx.beginPath(); ctx.arc(tx, ty, ring * rp, 0, TAU); ctx.stroke(); ctx.restore(); }
      if (lp > 0.002) {
        const lx = cx - imgW / 2 + lens[0] * imgW, ly = cy - imgH / 2 + lens[1] * imgH;
        ctx.save(); ctx.globalAlpha *= cl(lp); ctx.strokeStyle = 'rgba(255,255,255,0.78)'; ctx.lineWidth = 1.5; const fx0 = tx + ring * 0.55, fy0 = ty + ring * 0.55; ctx.strokeRect(fx0, fy0, lx - fx0, ly - fy0);   // the zoom frame: from the ring to the lens (the lens covers its far corner)
        ctx.beginPath(); ctx.arc(lx, ly, lr * lp, 0, TAU); ctx.save(); shadow(ctx, 'rgba(0,0,0,0.6)', 14, 0, 6); ctx.fillStyle = '#fff'; ctx.fill(); ctx.restore(); ctx.clip();
        const s0 = Math.max(imgW / img.width, imgH / img.height), srcR = (lr / (s0 * zoom * (imgW / (img.width * s0)))) ; const iw = imgW, ih = imgH;
        const k = zoom, ex = tx, ey = ty;     // draw the same photo, magnified about the target
        ctx.save(); ctx.translate(lx, ly); ctx.scale(k, k); ctx.translate(-ex, -ey);
        const f = n.focus || [0.5, 0.5], s = Math.max(iw / img.width, ih / img.height), sw = iw / s, sh = ih / s, sx = (img.width - sw) * f[0], sy = (img.height - sh) * f[1];
        ctx.drawImage(img, sx, sy, sw, sh, cx - iw / 2, cy - ih / 2, iw, ih); ctx.restore();
        ctx.restore(); ctx.save(); ctx.strokeStyle = '#FFFFFF'; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(lx, ly, lr * lp, 0, TAU); ctx.stroke(); ctx.restore();
      }
      ctx.restore();
    } };
};

const NOSFX = { layers: [], camera: [], post: {}, sfx: [] };
const sx = (t, sound, db) => ({ t: Math.max(0, +t.toFixed(3)), sound, db });
function reg(panel, ops) { for (const o of [].concat(ops)) addOp(panel, o); }
function span(n, def) { return { t0: n.t, t1: n.t + fin(n.dur, def) }; }

SK.quad_grid = {
  family: 'quad', dur: 24.0, inputs: [],
  doc: 'The 2x2 split-screen: four panels (TL TR BL BR) in 955x535 cells edge to edge with a 10 px warm-grey cross (measured on the reference); or layout "single" = one panel full-screen (the same animation alone); fade_out [t0, dur] = a dip to black at the end. Panels are designed in 960x540 and scaled. Must be the first node.',
  params: { layout: 'grid', panel: 'TL', panels: ['TL', 'TR', 'BL', 'BR'], gap: 10, margin: 0, bg: '#E1DDD6', blur: true, fade_out: null },
  example: { skill: 'quad_grid', t: 0, dur: 24 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX);
    const M = n.margin, G = n.gap, single = n.layout === 'single', rects = {}, ids = single ? [n.panel] : n.panels;
    if (single) rects[n.panel] = { x: 0, y: 0, w: 1920, h: 1080, u: 2, ox: 0, oy: 0 };
    else { const PW = (1920 - 2 * M - G) / 2, PH = (1080 - 2 * M - G) / 2, u = PW / 960;
      const pos = { TL: [M, M], TR: [M + PW + G, M], BL: [M, M + PH + G], BR: [M + PW + G, M + PH + G] };
      for (const id of ids) rects[id] = { x: pos[id][0], y: pos[id][1], w: PW, h: PH, u, ox: 0, oy: (PH - 540 * u) / 2 };
    }
    Q.layout = { order: ids, rects, bg: n.bg, single };
    if (n.fade_out) { const f0 = +n.fade_out[0], fd = Math.max(0.05, +n.fade_out[1]); Q.layout.decor = (ctx, t) => { const a = sstep((t - f0) / fd); if (a <= 0.002) return; ctx.save(); ctx.globalAlpha = a; ctx.fillStyle = '#000'; ctx.fillRect(0, 0, 1920, 1080); ctx.restore(); }; }
    return { layers: [{ id: 'quad_stage', kind: 'procedural', gen: 'quad_stage', w: 1920, h: 1080, dof: false, opaque: true, space: 'screen', in: n.t, out: n.t + n.dur,
      tags: ['quad'], order: 1.5 }], camera: [], post: {}, sfx: [] };
  },
};
SK.panel_camera = {
  family: 'quad', dur: 1, inputs: [],
  doc: 'The camera path of one panel: blueprint keys {t, x, y, z} (world px, zoom) or map keys {t, lon, lat, z} (z = web-mercator zoom level, fractional). Eases: smooth | smoother | linear | inOutSine …',
  params: { panel: 'TL', kind: 'bp', keys: [{ t: 0, x: 480, y: 270, z: 1 }] },
  example: { skill: 'panel_camera', t: 0, panel: 'TL', kind: 'bp', keys: [{ t: 0, x: 480, y: 270, z: 1 }, { t: 5, x: 480, y: 270, z: 1.08 }] },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); setCam(n.panel, n.kind, n.keys); return clone(NOSFX); },
};
SK.blueprint_ground = {
  family: 'quad', dur: 24, inputs: [],
  doc: 'The ultramarine blueprint ground of a panel (radial gradient, weave, grid that moves with the camera, vignette).',
  params: { panel: 'TL', cell: 60, a: [[0, 1]] },
  example: { skill: 'blueprint_ground', t: 0, dur: 24, panel: 'TL' },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); const s = span(n, 24); reg(n.panel, OPS.bpGround({ id: n.id, t0: s.t0, t1: s.t1, a: n.a, cell: n.cell })); return clone(NOSFX); },
};
SK.blueprint_landmark = {
  family: 'quad', dur: 6, inputs: [],
  doc: 'A flat-vector landmark (type "pyramid" = truncated pyramid + crown + antenna, the Ryugyong) rising from below with a falling gold two-line title behind it, travelling shine, lights climbing the tower; x / solid / lights keys let later scenes move it, wire it, light it.',
  params: { panel: 'TL', title: ['BURJ', 'KHALIFA'], type: 'pyramid', x: 480, by: 500, H: 440, tower_t: 0.1, title_t: 0.2, title_x: 480, title_y: 262, title_size: 190,
    title_t1: 6.4, rise_dur: 0.8, drop_dur: 0.5, lag: 0.3, shines: [], tower_shines: [], lights: [[0, 1]], x_keys: null, solid: null, tower_t1: 1e9, floor_lines: 35, tower: true, title_on: true, impact_db: [-19, -16] },
  example: { skill: 'blueprint_landmark', t: 0, dur: 6, panel: 'TL', title: ['RYUGYONG', 'HOTEL'] },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX);
    const ops = [];
    if (n.title_on && n.title) ops.push(OPS.title({ id: n.id + '_title', lines: n.title, x: n.title_x, y: n.title_y, size: n.title_size, t0: n.title_t, t1: n.title_t1, drop_dur: n.drop_dur, lag: n.lag, shines: n.shines }));
    if (n.tower) ops.push(OPS.landmark({ id: n.id + '_tower', type: n.type, x: n.x, xk: n.x_keys, by: n.by, H: n.H, t0: n.tower_t, t1: n.tower_t1, rise_dur: n.rise_dur, shines: n.tower_shines,
      lights: n.lights, solid: n.solid, floor_lines: n.floor_lines }));
    reg(n.panel, ops);
    return { layers: [], camera: [], post: {}, sfx: (n.title_on ? [sx(n.title_t + 0.4, 'impact', n.impact_db[0]), sx(n.title_t + 0.7, 'impact', n.impact_db[1])] : []).concat(n.tower ? [sx(n.tower_t + 0.1, 'swoosh', -22)] : []) };
  },
};
SK.waffle_fill = {
  family: 'quad', dur: 3.5, inputs: [],
  doc: 'A waffle grid of rounded squares (cols x rows) that fills gold -> teal bottom-up with a bracket and a teal progress bar above it (the reference "$1.5B": here the floors).',
  params: { panel: 'TL', cols: 15, rows: 7, cell: 24, gap: 6, x: 1323, y: 228, fill_t0: 0.5, fill_dur: 2.2, appear_t0: 0, ground: null, z: 8 },
  example: { skill: 'waffle_fill', t: 0, dur: 3.5, panel: 'TL' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 3.5);
    const op = OPS.waffle({ id: n.id, t0: s.t0, t1: s.t1, cols: n.cols, rows: n.rows, cell: n.cell, gap: n.gap, x: n.x, y: n.y, fill_t0: s.t0 + n.fill_t0, fill_dur: n.fill_dur, appear_t0: s.t0 + n.appear_t0, z: n.z });
    reg(n.panel, op); Q.waffle = Q.waffle || {}; Q.waffle[n.id] = op;
    if (n.ground) reg(n.panel, OPS.groundLine({ id: n.id + '_ground', t0: s.t0 + fin(n.ground.t, 0), t1: n.ground.t1 != null ? n.ground.t1 : 1e9, x0: n.ground.x0, x1: n.ground.x1, y: n.ground.y, seg: n.ground.seg, dur: n.ground.dur, lw: n.ground.lw }));
    const sfx = []; for (let i = 0; i < 9; i++) sfx.push(sx(s.t0 + n.fill_t0 + n.fill_dur * i / 9, 'click_ui', -30));
    return { layers: [], camera: [], post: {}, sfx };
  },
};
SK.dimension_line = {
  family: 'quad', dur: 3, inputs: [],
  doc: 'A dashed dimension line that measures as it grows (end ticks + arrow head), in the panel world (set space "world") — pair it with count_up_number for the figure.',
  params: { panel: 'TL', x0: 0, y0: 0, x1: 0, y1: -100, dur_draw: 1.6, ease: 'outCubic', color: null, tick: 10, delay: 0.1, arrows: null, arrows_t: 0 },
  example: { skill: 'dimension_line', t: 0, dur: 3, panel: 'TL', x0: 1020, y0: 495, x1: 1020, y1: 55 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 3);
    reg(n.panel, OPS.dimension({ id: n.id, t0: s.t0, t1: s.t1, x0: n.x0, y0: n.y0, x1: n.x1, y1: n.y1, dur: n.dur_draw, ease: n.ease, color: n.color, tick: n.tick, delay: n.delay }));
    if (n.arrows) reg(n.panel, OPS.arrows({ id: n.id + '_arrows', x: n.arrows[0], y: n.arrows[1], t0: s.t0 + n.arrows_t, t1: s.t1 }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0 + 0.1, 'swoosh', -24)].concat(n.arrows ? [sx(s.t0 + n.arrows_t + 0.1, 'swoosh', -26)] : []) };
  },
};
SK.count_up_number = {
  family: 'quad', dur: 3, inputs: [],
  doc: 'A big white number (Montserrat Black, fixed digit advance) with an Oswald caption typed beside it: slides in, counts up (or, mode digits, fades + rises each digit of a year in turn), lands with a tiny pulse, leaves. Screen space of its panel (design 960x540).',
  params: { panel: 'TL', from: 0, to: 100, prefix: '', suffix: '', caption: '', x: 700, y: 300, size: 104, align: 'center', enter: 'left', mode: 'count', ease: 'outCubic', count_dur: 1.1, count_delay: 0.12, enter_dur: 0.5, cap_gap: 0.43, cap_size: 0.27, cap_type: true, cap_align: null, digit_fade: 0.2, group: false, dec: 0 },
  example: { skill: 'count_up_number', t: 1, dur: 3, panel: 'BL', to: 26, suffix: 'M', caption: 'PEOPLE' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 3);
    reg(n.panel, OPS.number({ id: n.id, t0: s.t0, t1: s.t1, from: n.from, to: n.to, prefix: n.prefix, suffix: n.suffix, caption: n.caption, x: n.x, y: n.y, size: n.size, align: n.align, enter: n.enter,
      mode: n.mode, count_dur: n.count_dur, count_delay: n.count_delay, enter_dur: n.enter_dur, cap_gap: n.cap_gap, cap_size: n.cap_size, dec: n.dec, z: n.z, ease: n.ease, enter_dist: n.enter_dist, cap_type: n.cap_type, cap_align: n.cap_align, cap_dx: n.cap_dx, digit_fade: n.digit_fade, group: n.group }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0, 'swoosh', -24), sx(s.t0 + n.count_delay + n.count_dur * 0.6, 'click_ui', -26)] };
  },
};
function mapSkill(n, E, look, levels) {
  const s = span(n, 24), ops = [], sfx = [], id = n.id;
  if (n.cam) setCam(n.panel, 'map', n.cam);
  mapDefsPrep(n.panel, look, levels);
  ops.push(OPS.mapGround({ id, t0: s.t0, t1: s.t1, look, levels, hi: n.hi }));
  ops.push(OPS.vignette({ id: id + '_vig', t0: s.t0, t1: s.t1, a: 0.38 }));
  for (const [j, ol] of [].concat(n.outline || []).entries()) ops.push(OPS.outline({ id: `${id}_outline${j}`, t0: s.t0 + ol.t, dur: ol.dur, t1: ol.t1 != null ? s.t0 + ol.t1 : s.t0 + ol.t + ol.dur + 0.5, key: ol.key, idx: ol.idx, lw: ol.lw, color: ol.color, tail: ol.tail }));
  for (const [i, tg] of (n.tags || []).filter(Boolean).entries()) {
    ops.push(OPS.geoTag({ id: `${id}_tag${i}`, text: tg.text, lon: tg.lon, lat: tg.lat, dx: tg.dx, dy: tg.dy, size: tg.size || n.tag_size, t0: s.t0 + tg.t, t1: tg.t1 != null ? s.t0 + tg.t1 : s.t1, ptr: tg.ptr, below: tg.below }));
    sfx.push(sx(s.t0 + tg.t, 'pop', -20));
  }
  if (n.dots) { const G = GEOD(), pts = (n.dots.names || []).map(nm => G && G.cities && G.cities[nm]).filter(Boolean);
    if (n.dots.pts) n.dots.pts = n.dots.pts.filter(Boolean);
    ops.push(OPS.geoDots({ id: id + '_dots', pts: n.dots.pts || pts, t0: s.t0 + n.dots.t, per: n.dots.per, t1: n.dots.t1 != null ? s.t0 + n.dots.t1 : s.t1 }));
    for (let i = 0; i < (n.dots.names || n.dots.pts || []).length; i++) sfx.push(sx(s.t0 + n.dots.t + i * fin(n.dots.per, 0.16), 'click_ui', -26)); }
  for (const [j, dz] of [].concat(n.dmz || []).entries()) {
    ops.push(OPS.dmz({ id: `${id}_dmz${j}`, t0: s.t0 + dz.t, dur: dz.dur, t1: dz.t1 != null ? s.t0 + dz.t1 : s.t1, band: dz.band, band_km: dz.band_km, band_a: dz.band_a, marker: dz.marker, marker_t0: dz.marker_t0 != null ? s.t0 + dz.marker_t0 : undefined,
      marker_per: dz.marker_per, band_k: dz.band_k, lw: dz.lw }));
    sfx.push(sx(s.t0 + dz.t, 'scan', -24));
    if (dz.dim) ops.push(OPS.bandDim({ id: `${id}_banddim${j}`, t0: s.t0 + dz.dim.t, t1: s.t0 + dz.dim.t1, at: dz.dim.at, band_km: dz.band_km, band_k: dz.band_k, from: dz.dim.from }));
  }
  if (n.routes_extra) for (const o of n.routes_extra) ops.push(o);
  reg(n.panel, ops); return { layers: [], camera: [], post: {}, sfx };
}
SK.relief_map_tags = {
  family: 'quad', dur: 24, inputs: [],
  doc: 'A grey shaded-relief map (levels stack by zoom: close z9 / mid z7 / wide z6) with the highlighted country in ultramarine, gold tags popping on lon/lat points, optional DMZ line (+ to-scale 4 km band, travelling marker) and a keyed lon/lat/zoom camera incl. zoom-out.',
  params: { panel: 'TR', look: 'grey', levels: ['wide', 'mid', 'tr_a'], hi: [[0, 0], [0.5, 1]], tag_size: 23, cam: null, tags: [], dmz: null, dots: null, outline: null },
  example: { skill: 'relief_map_tags', t: 0, dur: 24, panel: 'TR', cam: [{ t: 0, lon: 127.4, lat: 38.2, z: 8.2 }], tags: [{ text: 'DMZ', lon: 127.6, lat: 38.3, t: 1 }] },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); return mapSkill(n, E, n.look, n.levels); },
};
SK.highlight_country_map = {
  family: 'quad', dur: 24, inputs: [],
  doc: 'A dark charcoal relief map (near-black sea) with one country highlighted: white outline traced round it, then the ultramarine fill; yellow city dots pop, a tag names it; keyed camera (zoom/pan between levels).',
  params: { panel: 'BL', look: 'dark', levels: ['nk_a', 'tr_a'], hi: [[0, 0], [0.25, 0], [0.62, 1]], tag_size: 23, cam: null, tags: [], dmz: null, dots: null, outline: { t: 0.05, dur: 0.6 } },
  example: { skill: 'highlight_country_map', t: 0, dur: 24, panel: 'BL', cam: [{ t: 0, lon: 127.3, lat: 40.4, z: 6.9 }], tags: [{ text: 'NORTH KOREA', lon: 127, lat: 40.2, t: 1 }] },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); return mapSkill(n, E, n.look, n.levels); },
};
SK.photo_inset_leader = {
  family: 'quad', dur: 4, inputs: ['photo:P'],
  doc: 'A white-framed real photo inset (tilted, ken-burns) hanging off a gold tag on a map point by a thin white leader line; slides in from a side. pic = the asset id in S.quad.assets.',
  params: { panel: 'BL', pic: 'pyo', lon: 125.75, lat: 39.02, text: 'PYONGYANG', dx: 0, dy: 0, tag_dx: 0, tag_dy: 0, w: 190, h: 128, rot: -3, enter: 'right', enter_dur: 0.55, kb: 0.05, leader: true, tag_t: 0.15, focus: [0.5, 0.5] },
  example: { skill: 'photo_inset_leader', t: 6, dur: 5, panel: 'BL', pic: 'pyo', text: 'PYONGYANG' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 4);
    reg(n.panel, OPS.inset({ id: n.id, img: n.pic, t0: s.t0, t1: s.t1, lon: n.lon == null ? undefined : n.lon, lat: n.lat == null ? undefined : n.lat, x: n.x, y: n.y, dx: n.dx, dy: n.dy, w: n.w, h: n.h, rot: n.rot, enter: n.enter, enter_dur: n.enter_dur, kb: n.kb,
      tag: n.text, tag_dx: n.tag_dx, tag_dy: n.tag_dy, tag_t0: s.t0 + n.tag_t, leader: n.leader, focus: n.focus, tag_size: n.tag_size, z: n.z, zx: n.zx, zy: n.zy }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0 + n.tag_t, 'pop', -20), sx(s.t0 + 0.05, 'paper_whoosh', -24)] };
  },
};
SK.route_leaders = {
  family: 'quad', dur: 6, inputs: [],
  doc: 'Dashed gold route lines radiating from a map point (lon/lat) to off-panel targets (screen px of the panel, design 960x540) with marching dashes, a travelling gold tip and a pulsing dot on the point; rev lines grow INTO the point (the reference lines from HSINCHU to the world).',
  params: { panel: 'BL', lon: 125.74, lat: 39.02, lines: [{ to: [1100, -120], bend: 40 }, { to: [1160, 40], bend: -30 }, { to: [-140, 700], rev: true, bend: 30 }], dot: true },
  example: { skill: 'route_leaders', t: 6.4, dur: 5, panel: 'BL', lon: 125.74, lat: 39.02 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 6);
    reg(n.panel, OPS.routes({ id: n.id, t0: s.t0, t1: s.t1, lon: n.lon, lat: n.lat, x: n.x, y: n.y, lines: n.lines, dot: n.dot, z: n.z }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0, 'scan', -26)].concat((n.lines || []).map((l, i) => sx(s.t0 + fin(l.delay, i * 0.18) + 0.05, 'swoosh', -30))) };
  },
};
SK.photo_card_zoom = {
  family: 'quad', dur: 4, inputs: ['photo:P'],
  doc: 'A big white-framed photo card sliding onto the blueprint ground; a ring marks a detail and a round lens pops with the magnified detail (the reference chip photo). Pair with panel_wash for the blue ground.',
  params: { panel: 'BL', pic: 'ryu', w: 520, h: 292, x: 480, y: 262, enter: 'left', target: [0.33, 0.30], lens: [0.78, 0.74], lens_r: 66, lens_zoom: 3.4, lens_t: 1.3, lens_pop: 2.0, focus: [0.5, 0.5] },
  example: { skill: 'photo_card_zoom', t: 11.5, dur: 4, panel: 'BL', pic: 'ryu' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 4);
    reg(n.panel, OPS.cardZoom({ id: n.id, img: n.pic, t0: s.t0, t1: s.t1, w: n.w, h: n.h, x: n.x, y: n.y, enter: n.enter, target: n.target, lens: n.lens, lens_r: n.lens_r, lens_zoom: n.lens_zoom, lens_t0: s.t0 + n.lens_t, lens_pop: s.t0 + n.lens_pop, focus: n.focus }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0 + 0.05, 'paper_whoosh', -22), sx(s.t0 + n.lens_t, 'pop', -22), sx(s.t0 + n.lens_pop, 'pop', -20)] };
  },
};
SK.panel_wash = {
  family: 'quad', dur: 4, inputs: [],
  doc: 'The blueprint ground over everything below, alpha keyed (a map dissolving into a blue field and back).',
  params: { panel: 'BL', a: [[0, 0], [0.5, 1], [3.5, 1], [4, 0]], z: 20 },
  example: { skill: 'panel_wash', t: 11, dur: 5, panel: 'BL', a: [[11, 0], [11.6, 1], [15, 1], [15.6, 0]] },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); const s = span(n, 4); reg(n.panel, OPS.wash({ id: n.id, t0: s.t0, t1: s.t1, a: n.a, z: n.z })); return clone(NOSFX); },
};
SK.icon_row_reveal = {
  family: 'quad', dur: 8, inputs: [],
  doc: 'A row of flat-vector icons (generic missile silhouettes srbm/mrbm/irbm/icbm) that draw in one by one with typed captions; the row re-centres as it grows and slides out left at exit_t.',
  params: { panel: 'BR', items: [{ icon: 'srbm', label: 'SHORT-RANGE' }, { icon: 'mrbm', label: 'MEDIUM-RANGE' }, { icon: 'irbm', label: 'INTERMEDIATE' }, { icon: 'icbm', label: 'ICBM' }],
    y: 425, pitch: 214, times: null, per: 1.5, exit_t: 7.5, exit_dur: 0.7, scale: 1, heights: [150, 214, 282, 360] },
  example: { skill: 'icon_row_reveal', t: 0.5, dur: 8, panel: 'BR' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 8), times = (n.times || n.items.map((_, i) => i * n.per)).map(v => s.t0 + v);
    reg(n.panel, OPS.iconRow({ id: n.id, items: n.items, t0: s.t0, times, y: n.y, pitch: n.pitch, exit_t0: s.t0 + n.exit_t, exit_dur: n.exit_dur, scale: n.scale, heights: n.heights }));
    const sfx = []; times.forEach((tt, i) => { sfx.push(sx(tt + 0.1, 'pop', -20)); sfx.push(sx(tt + 0.6, 'typing', -28)); }); sfx.push(sx(s.t0 + n.exit_t, 'whoosh_deep', -22));
    return { layers: [], camera: [], post: {}, sfx };
  },
};
SK.card_stack = {
  family: 'quad', dur: 12, inputs: [],
  doc: 'Launcher cards drop into a vertical list one by one, the list scrolls, collapses into one hero launcher that slowly erects its missile; optional year number with leader lines above it.',
  params: { panel: 'BR', enters: [0, 3.4, 5.1], merge_t: 6.9, merge_dur: 1.3, scroll_t: 6.3, card_w: 290, slots: [130, 285, 440], hero: { x: 480, y: 372, w: 560 }, erect: [[0, 0], [5, 1]], max_angle: 18,
    year: null, year_caption: '', year_t: 8.6, year_x: 480, year_y: 138, year_size: 78 },
  example: { skill: 'card_stack', t: 8, dur: 14, panel: 'BR', year: 2017, year_caption: 'FIRST ICBM TEST' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 12), ops = [], sfx = [], en = n.enters.map(v => s.t0 + v);
    ops.push(OPS.cardStack({ id: n.id, enters: en, merge_t0: s.t0 + n.merge_t, merge_dur: n.merge_dur, scroll_t0: s.t0 + n.scroll_t, card_w: n.card_w, slots: n.slots, hero: n.hero, t1: s.t0 + n.merge_t + n.merge_dur + 0.12 }));
    ops.push(OPS.heroLauncher({ id: n.id + '_hero', t0: s.t0 + n.merge_t + n.merge_dur, t1: s.t1, x: n.hero.x, y: n.hero.y, w: n.hero.w, erect: (n.erect || []).map(k => [s.t0 + n.merge_t + n.merge_dur + k[0], k[1]]), max_angle: n.max_angle }));
    if (n.year) {
      const yt = s.t0 + n.year_t;
      ops.push(OPS.number({ id: n.id + '_year', t0: yt, t1: s.t1, to: n.year, mode: 'digits', count_dur: 0.5, count_delay: 0.0, x: n.year_x, y: n.year_y, size: n.year_size, enter: 'pop', enter_dur: 0.4, align: 'center', caption: n.year_caption, cap_gap: 0.42, cap_size: 0.25 }));
      ops.push(OPS.leaders({ id: n.id + '_leaders', t0: yt + 0.5, t1: s.t1, lines: [[n.year_x - 4, n.year_y + n.year_size * 0.74, n.year_x - 4, n.hero.y - 120]], arc: [n.year_x + 30, n.year_y + n.year_size * 0.78, n.year_x + 62, n.hero.y - 150, -22] }));
      sfx.push(sx(yt, 'swoosh', -22), sx(yt + 0.3, 'click_ui', -24));
    }
    reg(n.panel, ops);
    en.forEach(t => sfx.push(sx(t + 0.2, 'swoosh', -22), sx(t + 0.7, 'click_ui', -24))); sfx.push(sx(s.t0 + n.merge_t + 0.1, 'whoosh_deep', -20), sx(s.t0 + n.merge_t + n.merge_dur * 0.85, 'impact', -18));
    return { layers: [], camera: [], post: {}, sfx };
  },
};
// ══ part 7 · BLUEPRINT skills: the composable full-screen stage (worlds + reveal windows), pinned camera, plant / arch / blast / clip / tag / typed text / map scene ═════════
OPS.typed = function (n) {                                                      // typed Oswald caps (blinking cursor while typing), fades out at t1
  const t1 = fin(n.t1, 1e9), xd = 0.3;
  return { id: n.id, t0: n.t0, t1: t1 + xd, z: fin(n.z, 31), space: n.space, tags: ['typed'],
    draw(ctx, t, F) {
      const age = t - n.t0; if (age < 0) return; const full = String(n.text).toUpperCase(), k = Math.min(full.length, Math.floor(age / fin(n.per, 0.04)) + 1), a = 1 - cl((t - t1) / xd); if (a <= 0.003) return;
      const cur = k < full.length && ((age * 10) | 0) % 2 ? '|' : '';
      txt(ctx, full.slice(0, k) + cur, n.x, n.y, { face: FONT.cap, size: fin(n.size, 18), color: n.color || '#C3C8E6', align: n.align || 'left', track: fin(n.track, 1.8), a, shadow: ['rgba(5,4,40,0.5)', 4, 0, 1.5] });
    } };
};
function applyTheme(th) {
  if (th.gridc && /^#/.test(th.gridc)) { const h = th.gridc.replace('#', ''); th = Object.assign({}, th, { gridc: [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)).join(',') }); }
  if (th.fonts) { Object.assign(FONT, th.fonts); }
  for (const k of Object.keys(th)) if (k === 'look') { for (const lk of Object.keys(th.look)) LOOK[lk] = Object.assign(LOOK[lk] || {}, th.look[lk]); } else if (k in T) T[k] = th[k];
}
SK.bp_stage = {
  family: 'quad', dur: 30, inputs: [],
  doc: 'The composable full-screen stage of the blueprint style: ONE 1920x1080 canvas, several "worlds" (panels: a blueprint world BP, a relief map MAP …) composited in order, each with its own camera and ops; bp_reveal opens a world through a circle iris / white-framed window / wipe. theme overrides the tokens (gold, teal, g0/g1/g2 ground gradient, gridc …). Must be the first node.',
  params: { panels: ['BP'], bg: '#0F0C48', theme: null, fonts: null, fade_in: 0, fade_out: null, order_keys: null },
  example: { skill: 'bp_stage', t: 0, dur: 8, panels: ['BP'] },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX);
    if (n.theme) applyTheme(Object.assign({}, n.theme, n.fonts ? { fonts: n.fonts } : {}));
    const rects = {}; for (const id of n.panels) rects[id] = { x: 0, y: 0, w: 1920, h: 1080, u: 2, ox: 0, oy: 0 };
    Q.layout = { order: n.panels.slice(), rects, bg: n.bg, single: n.panels.length === 1, orderKeys: n.order_keys ? n.order_keys.map(k => ({ t: n.t + k[0], order: k[1] })).sort((a, b) => a.t - b.t) : null };
    const fi = fin(n.fade_in, 0), fo = n.fade_out ? [n.t + n.fade_out[0], n.fade_out[1]] : null;
    if (fi > 0 || fo) Q.layout.decor = (ctx, t) => { let a = 0; if (fi > 0) a = Math.max(a, 1 - sstep(t / fi)); if (fo) a = Math.max(a, sstep((t - fo[0]) / Math.max(0.05, fo[1])));
      if (a <= 0.002) return; ctx.save(); ctx.globalAlpha = a; ctx.fillStyle = '#000'; ctx.fillRect(0, 0, 1920, 1080); ctx.restore(); };
    return { layers: [{ id: 'quad_stage', kind: 'procedural', gen: 'quad_stage', w: 1920, h: 1080, dof: false, opaque: true, space: 'screen', in: n.t, out: n.t + n.dur, tags: ['quad'], order: 1.5 }], camera: [], post: {}, sfx: [] };
  },
};
SK.bp_reveal = {
  family: 'quad', dur: 1, inputs: [],
  doc: 'Opens a world (panel) through a keyed shape: {t, shape: circle {cx, cy, r} | rrect {x, y, w, h, rad, rot} | wipe {ang, p} | none | full, ease}. Numbers interpolate between keys of the same shape; before the first key the world is hidden (before "full" = visible). frame {w, color} draws the white photo-frame ring (gold edge for a wipe) on the boundary.',
  params: { panel: 'MAP', keys: [], frame: null, before: 'none' },
  example: { skill: 'bp_reveal', t: 0, panel: 'MAP', keys: [{ t: 1, shape: 'circle', cx: 480, cy: 270, r: 0 }, { t: 2, shape: 'circle', cx: 480, cy: 270, r: 900 }], frame: { w: 5 } },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); const P = panelOf(n.panel); P.reveal = { keys: n.keys.map(k => Object.assign({}, k, { t: n.t + k.t })).sort((a, b) => a.t - b.t), frame: n.frame, before: n.before }; return clone(NOSFX); },
};
SK.bp_camera = {
  family: 'quad', dur: 1, inputs: [],
  doc: 'Camera of a world with PINNED zoom: keys {t, z, x, y | lon, lat, ease} like panel_camera, plus pin {screen: [sx, sy], world: [wx, wy] | geo: [lon, lat]} on a key = "keep this world point at this screen point" - between two keys with the same pin the camera is densified (every 1/30 s) so the point stays put while zooming (the match cut between the blueprint and the map).',
  params: { panel: 'BP', kind: 'bp', keys: [{ t: 0, x: 480, y: 270, z: 1 }], step: 0.0333 },
  example: { skill: 'bp_camera', t: 0, panel: 'BP', kind: 'bp', keys: [{ t: 0, x: 480, y: 270, z: 1 }, { t: 3, z: 0.5, pin: { screen: [480, 270], world: [480, 270] } }] },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX);
    const map = n.kind === 'map', derive = k => {
      if (!k.pin) return Object.assign({}, k); const z = k.z, sx_ = k.pin.screen[0], sy_ = k.pin.screen[1];
      if (map) { const s = 256 * Math.pow(2, z), cux = lonX(k.pin.geo[0]) - (sx_ - 480) / s, cuy = mercY(k.pin.geo[1]) - (sy_ - 270) / s; return Object.assign({}, k, { lon: cux * 360 - 180, lat: Math.atan(Math.sinh(Math.PI * (1 - 2 * cuy))) / DEG }); }
      return Object.assign({}, k, { x: k.pin.world[0] - (sx_ - 480) / z, y: k.pin.world[1] - (sy_ - 270) / z });
    };
    const ks = n.keys.map(k => Object.assign({}, k, { t: n.t + k.t })), out = [], same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    ks.forEach((k, i) => {
      out.push(derive(k)); const b = ks[i + 1];
      if (b && k.pin && b.pin && same(k.pin, b.pin)) { const dur = b.t - k.t, N = Math.max(2, Math.ceil(dur / n.step)); for (let j = 1; j < N; j++) { const p = ease(b.ease || 'smooth', j / N); out.push(derive(Object.assign({}, b, { t: k.t + dur * j / N, z: mix(k.z, b.z, p), ease: 'linear' }))); } }
    });
    setCam(n.panel, n.kind, out); return clone(NOSFX);
  },
};
SK.bp_plant = {
  family: 'quad', dur: 6, inputs: [],
  doc: 'The flat-vector RBMK power plant (ventilation stack, reactor block, deaerator, turbine hall) rising from below with a travelling shine and lights climbing; keys solid (1 solid .. 0 wire-frame, bottom-up gold construction line), hot (blast glow), dmg (the reactor block torn open), blast = absolute time of the blast (shards fly out).',
  params: { panel: 'BP', x: 480, by: 470, scale: 1, rise_dur: 0.85, rise_from: 460, lights: [[0, 1]], solid: null, hot: null, dmg: null, blast: null, shines: [], a: [[0, 1]] },
  example: { skill: 'bp_plant', t: 0.1, dur: 8, panel: 'BP', x: 500, by: 470 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 6);
    reg(n.panel, OPS.plant({ id: n.id, t0: s.t0, t1: s.t1, x: n.x, xk: n.x_keys && n.x_keys.map(k => [s.t0 + k[0]].concat(k.slice(1))), by: n.by, scale: n.scale, rise_dur: n.rise_dur, rise_from: n.rise_from, lights: n.lights, solid: n.solid, hot: n.hot, dmg: n.dmg, blast: n.blast, shines: n.shines, a: n.a }));
    const sf = [sx(s.t0 + 0.1, 'swoosh', -22)]; if (n.blast != null) sf.push(sx(n.blast, 'impact', -17), sx(n.blast + 0.02, 'sub_drop', -20), sx(n.blast + 0.25, 'boom_tail', -26));
    return { layers: [], camera: [], post: {}, sfx: sf };
  },
};
SK.bp_arch = {
  family: 'quad', dur: 6, inputs: [],
  doc: 'The steel arch (half-ellipse end face + receding barrel, gold ribs, glazed end wall) in the blueprint world: x_keys [[t, x, ease]] slides it (e.g. from off-screen over the reactor), shines sweep across it.',
  params: { panel: 'BP', by: 470, x_keys: [[0, 0]], half: 135, h: 175, len: 215, slope: 0.3, ribs: 9, shines: [], land_t: null },
  example: { skill: 'bp_arch', t: 0, dur: 6, panel: 'BP', x_keys: [[0, 0], [4, 300, 'smoother']] },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 6);
    reg(n.panel, OPS.arch({ id: n.id, t0: s.t0, t1: s.t1, xk: n.x_keys.map(k => [s.t0 + k[0]].concat(k.slice(1))), by: n.by, half: n.half, h: n.h, len: n.len, slope: n.slope, ribs: n.ribs, shines: (n.shines || []).map(v => s.t0 + v) }));
    const sf = [sx(s.t0 + 0.05, 'whoosh_deep', -18)]; if (n.land_t != null) sf.push(sx(n.land_t, 'impact', -11), sx(n.land_t + 0.1, 'shimmer', -20)); return { layers: [], camera: [], post: {}, sfx: sf };
  },
};
SK.bp_blast = {
  family: 'quad', dur: 1.4, inputs: [],
  doc: 'A blast on a world: white flash + expanding gold/white shock rings with radial ticks from (x, y) (world coordinates of the panel, or screen with space "screen").',
  params: { panel: 'BP', x: 480, y: 270, space: 'world', flash: 0.55, r1: 300, rings: 2, dur_ring: 1.2, lw: 4 },
  example: { skill: 'bp_blast', t: 3, panel: 'BP', x: 400, y: 200 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 1.4);
    if (n.flash > 0) reg(n.panel, OPS.flash({ id: n.id + '_flash', t0: s.t0, dur: 0.42, a: n.flash }));
    reg(n.panel, OPS.shock({ id: n.id + '_shock', t0: s.t0, dur: n.dur_ring, x: n.x, y: n.y, r1: n.r1, rings: n.rings, lw: n.lw, space: n.space }));
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};
SK.bp_clip = {
  family: 'quad', dur: 3.4, inputs: [],
  doc: 'REAL FOOTAGE in the style\'s own frame: a white-framed card (slight tilt, ken-burns, typed caption, optional gold tag) playing a clip made of sprite sheets (S.quad.clips[clip]; tools/mkclips.py). Anchored on screen (x, y) or on a map point (lon, lat + dx, dy) with a white leader line. Keep dur <= the clip length (30 fps frames) so nothing freezes.',
  params: { panel: 'BP', clip: 'reactor', x: 160, y: 260, w: 230, h: 130, rot: -3, enter: 'left', enter_dur: 0.55, kb: 0.06, frame: 6, caption: '', cap_t: 0.5, cap_dy: 22, cap_size: 15, space: null, lon: null, lat: null, dx: 0, dy: 0, tag: '', tag_dx: null, tag_dy: null, loop: null, focus: null },
  example: { skill: 'bp_clip', t: 1, dur: 3.2, panel: 'BP', clip: 'reactor', caption: 'RBMK REACTOR TOP' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 3.4);
    reg(n.panel, OPS.clipCard({ id: n.id, clip: n.clip, t0: s.t0, t1: s.t1, x: n.x, y: n.y, lon: n.lon == null ? undefined : n.lon, lat: n.lat == null ? undefined : n.lat, dx: n.dx, dy: n.dy, w: n.w, h: n.h, rot: n.rot, enter: n.enter, enter_dur: n.enter_dur,
      kb: n.kb, frame: n.frame, caption: n.caption, cap_t0: s.t0 + n.cap_t, cap_dy: n.cap_dy, cap_size: n.cap_size, space: n.space || undefined, tag: n.tag, tag_dx: n.tag_dx == null ? undefined : n.tag_dx, tag_dy: n.tag_dy == null ? undefined : n.tag_dy, loop: n.loop, focus: n.focus || undefined }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0 + 0.05, 'paper_whoosh', -22)].concat(n.caption ? [sx(s.t0 + n.cap_t + 0.05, 'typing', -28)] : []) };
  },
};
SK.bp_tag = {
  family: 'quad', dur: 3, inputs: [],
  doc: 'One gold tag (the one tag shape of the film) with its pointer on a world point (x, y; space "world" moves with the camera) or a lon/lat of a map world.',
  params: { panel: 'BP', text: 'REACTOR No. 4', x: 480, y: 270, lon: null, lat: null, dx: 0, dy: 0, size: 23, ptr: null, space: null, below: false },
  example: { skill: 'bp_tag', t: 1, dur: 3, panel: 'BP', text: '26 APRIL 1986', x: 480, y: 200 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 3);
    reg(n.panel, OPS.geoTag({ id: n.id, text: n.text, x: n.x, y: n.y, lon: n.lon == null ? undefined : n.lon, lat: n.lat == null ? undefined : n.lat, dx: n.dx, dy: n.dy, size: n.size, ptr: n.ptr == null ? undefined : n.ptr, below: n.below, t0: s.t0, t1: s.t1, space: n.space || undefined }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0, 'pop', -19)] };
  },
};
SK.bp_typed = {
  family: 'quad', dur: 3, inputs: [],
  doc: 'Small typed Oswald caps (blinking cursor) at a point of a world or the screen, fading out at the end.',
  params: { panel: 'BP', text: '', x: 480, y: 480, size: 18, align: 'left', color: '#C3C8E6', per: 0.04, space: null },
  example: { skill: 'bp_typed', t: 2, dur: 3, panel: 'BP', text: '1 SQUARE = 1,000 PEOPLE' },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); const s = span(n, 3); reg(n.panel, OPS.typed({ id: n.id, text: n.text, x: n.x, y: n.y, size: n.size, align: n.align, color: n.color, per: n.per, t0: s.t0, t1: s.t1, space: n.space || undefined }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0 + 0.05, 'typing', -28)] }; },
};
SK.bp_leaders = {
  family: 'quad', dur: 3, inputs: [],
  doc: 'Thin white leader lines (+ an optional small curved arrow) drawn from a number to its target: lines [[x0, y0, x1, y1]…], arc [ax, ay, bx, by, bend].',
  params: { panel: 'BP', lines: [[480, 200, 480, 300]], arc: null, space: null },
  example: { skill: 'bp_leaders', t: 2, dur: 3, panel: 'BP', lines: [[480, 200, 480, 300]] },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); const s = span(n, 3); const op = OPS.leaders({ id: n.id, t0: s.t0, t1: s.t1, lines: n.lines, arc: n.arc }); if (n.space) op.space = n.space; reg(n.panel, op); return { layers: [], camera: [], post: {}, sfx: [sx(s.t0, 'swoosh', -28)] }; },
};
SK.bp_map = {
  family: 'quad', dur: 24, inputs: [],
  doc: 'A relief-map world: grey or dark look, level stack (use "level|variant" to pick a highlight mask), keyed highlight (hi), outline traces of a geo ring (outline [{t, dur, key, idx}]), gold tags + dots on lon/lat, dashed rings (rings) and dimension lines (dims) in km, a zone hatch, DMZ-style lines. Camera: bp_camera (kind map) or cam.',
  params: { panel: 'MAP', look: 'grey', levels: ['wide'], hi: [[0, 1]], tag_size: 23, cam: null, tags: [], dots: null, outline: null, rings: [], dims: [], hatch: null, dmz: null, kit: null },
  example: { skill: 'bp_map', t: 0, dur: 8, panel: 'MAP', levels: ['ua_wide'], cam: [{ t: 0, lon: 31, lat: 49, z: 5.9 }] },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); if (n.kit && KITGEO[n.kit]) Q.kitGeo = KITGEO[n.kit]; const s = span(n, 24), r = mapSkill(Object.assign({}, n, { hi: (n.hi || [[0, 1]]).map(k => [s.t0 + k[0]].concat(k.slice(1))) }), E, n.look, n.levels), ops = [];
    for (const [j, rg] of n.rings.entries()) { ops.push(OPS.geoRing({ id: `${n.id}_ring${j}`, lon: rg.lon, lat: rg.lat, km: rg.km, t0: s.t0 + rg.t, dur: rg.dur, t1: rg.t1 != null ? s.t0 + rg.t1 : s.t1, lw: rg.lw, fill_a: rg.fill_a })); r.sfx.push(sx(s.t0 + rg.t, 'scan', -22)); }
    for (const [j, dm] of n.dims.entries()) { ops.push(OPS.geoDim({ id: `${n.id}_dim${j}`, lon: dm.lon, lat: dm.lat, bearing: dm.bearing, km: dm.km, t0: s.t0 + dm.t, dur: dm.dur, t1: dm.t1 != null ? s.t0 + dm.t1 : s.t1, color: dm.color })); r.sfx.push(sx(s.t0 + dm.t, 'swoosh', -24)); }
    if (n.hatch) ops.push(OPS.hatch({ id: n.id + '_hatch', key: n.hatch.key, idx: n.hatch.idx, t0: s.t0, t1: s.t1, a: n.hatch.a && n.hatch.a.map(k => [s.t0 + k[0], k[1]]) }));
    reg(n.panel, ops); return r;
  },
};
SK.bp_sfx = {
  family: 'quad', dur: 0.1, inputs: [],
  doc: 'Extra sound cues for events that have no skill of their own (transitions): cues [{t (relative to the node), sound, db}].',
  params: { cues: [] },
  example: { skill: 'bp_sfx', t: 6, cues: [{ t: 0, sound: 'whoosh_deep', db: -18 }] },
  expand(n, E) { if (E.sandbox) return clone(NOSFX); return { layers: [], camera: [], post: {}, sfx: (n.cues || []).map(c => sx(n.t + c.t, c.sound, c.db)) }; },
};
// ══ part 8 · library skills of the blueprint family: bp_hero (any hero illustration), bp_cards, bp_clock, bp_year ═══════════════════════════════════════════════
const HERO_KINDS = ['plant', 'arch', 'tower'].concat(ICON_NAMES);
SK.bp_hero = {
  family: 'quad', dur: 4, inputs: [],
  doc: 'ONE hero illustration of the blueprint style standing on the ground of a blueprint world: kind plant (RBMK power plant, wire-frame/solid sweep + blast), arch (steel arch, slides), tower (the pyramid tower of the Ryugyong homage) or an icon (block, school, ferris, house, bus, pine, factory, clock, trefoil, missiles); rises from below, idles; size = height in design px; solid keys [[t, 0..1]] sweep it from wire to solid (gold construction line); blast = absolute time of a blast (plant only).',
  params: { panel: 'BP', kind: 'plant', x: 480, by: 470, size: 300, rise_dur: 0.8, rise_from: null, solid: null, hot: null, dmg: null, blast: null, shines: [], lights: [[0, 1]], min: null, spin: 0.35, a: [[0, 1]], x_keys: null, floor_lines: 28, space: null, z: null },   // all keys / times RELATIVE to the node's t
  example: { skill: 'bp_hero', t: 0, dur: 4, panel: 'BP', kind: 'block', x: 480, by: 470, size: 300 },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 4), sfx = [sx(s.t0 + 0.1, 'swoosh', -22)], ab = ks => ks && ks.map(k => [s.t0 + k[0]].concat(k.slice(1))), sh = (n.shines || []).map(v => s.t0 + v), bl = n.blast != null ? s.t0 + n.blast : null;
    if (n.kind === 'plant') {
      reg(n.panel, OPS.plant({ id: n.id, t0: s.t0, t1: s.t1, x: n.x, xk: n.x_keys && n.x_keys.map(k => [s.t0 + k[0]].concat(k.slice(1))), by: n.by, scale: n.size / 352, rise_dur: n.rise_dur, rise_from: n.rise_from == null ? n.size * 1.35 : n.rise_from, lights: ab(n.lights), solid: ab(n.solid), hot: ab(n.hot), dmg: ab(n.dmg), blast: bl, shines: sh, a: ab(n.a), z: n.z }));
      if (bl != null) sfx.push(sx(bl, 'impact', -17), sx(bl + 0.02, 'sub_drop', -20), sx(bl + 0.25, 'boom_tail', -26));
    } else if (n.kind === 'arch') {
      reg(n.panel, OPS.arch({ id: n.id, t0: s.t0, t1: s.t1, xk: (n.x_keys || [[0, n.x]]).map(k => [s.t0 + k[0]].concat(k.slice(1))), by: n.by, half: n.size * 0.45, h: n.size * 0.62, len: n.size * 0.68, slope: 0.3, ribs: 9, shines: sh, z: n.z }));
    } else if (n.kind === 'tower') {
      reg(n.panel, OPS.landmark({ id: n.id, type: 'pyramid', x: n.x, xk: n.x_keys && n.x_keys.map(k => [s.t0 + k[0]].concat(k.slice(1))), by: n.by, H: n.size, t0: s.t0, t1: s.t1, rise_dur: n.rise_dur, shines: sh, lights: ab(n.lights), solid: ab(n.solid), floor_lines: n.floor_lines, z: n.z }));
    } else {
      reg(n.panel, OPS.icon({ id: n.id, kind: n.kind, x: n.x, xk: n.x_keys && n.x_keys.map(k => [s.t0 + k[0]].concat(k.slice(1))), by: n.by, h: n.size, t0: s.t0, t1: s.t1, rise_dur: n.rise_dur, min: ab(n.min), spin: n.spin, a: ab(n.a), space: n.space || 'world', z: n.z }));
    }
    return { layers: [], camera: [], post: {}, sfx };
  },
};
SK.bp_cards = {
  family: 'quad', dur: 8, inputs: [],
  doc: 'Icon cards (white cards with a flat-vector icon + typed label strip) drop in one by one into a vertical list, the list scrolls, every card flies to the hero spot and the LAST icon becomes the big hero (+ optional year digits and leader lines above it). items [{icon, label}], hero {kind, x, y (ground), size}.',
  params: { panel: 'BP', items: [{ icon: 'block', label: 'HOMES' }, { icon: 'school', label: 'SCHOOLS' }, { icon: 'ferris', label: 'FERRIS WHEEL' }], enters: null, per: 0.9, merge_t: null, merge_dur: 1.2, card_w: 300, card_h: 140, slots: null,
    hero_kind: null, hero_x: 480, hero_by: 440, hero_size: 300, year: null, year_caption: '', year_x: 480, year_y: 120, year_size: 78 },
  example: { skill: 'bp_cards', t: 0, dur: 7, panel: 'BP', year: 1986, year_caption: 'LEFT BEHIND' },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 8), ops = [], sfx = [], N = n.items.length, en = (n.enters || n.items.map((_, i) => i * n.per)).map(v => s.t0 + v);
    const mt = s.t0 + (n.merge_t != null ? n.merge_t : en[N - 1] - s.t0 + 1.2), sl = n.slots || n.items.map((_, i) => 140 + i * 150);
    ops.push(OPS.cards({ id: n.id, items: n.items, enters: en, merge_t0: mt, merge_dur: n.merge_dur, scroll_t0: mt - 0.5, card_w: n.card_w, card_h: n.card_h, slots: sl, hero: { x: n.hero_x, y: n.hero_by - n.hero_size * 0.5 }, t1: mt + n.merge_dur + 0.15 }));
    const hk = n.hero_kind || n.items[N - 1].icon;
    ops.push(OPS.icon({ id: n.id + '_hero', kind: hk, x: n.hero_x, by: n.hero_by, h: n.hero_size, t0: mt + n.merge_dur - 0.25, t1: s.t1, rise_dur: 0.6, space: 'screen', sway: 2.2, z: 11 }));
    if (n.year) { const yt = mt + n.merge_dur + 0.1; ops.push(OPS.number({ id: n.id + '_year', t0: yt, t1: s.t1, to: n.year, mode: 'digits', count_dur: 0.5, count_delay: 0, x: n.year_x, y: n.year_y, size: n.year_size, enter: 'pop', enter_dur: 0.4, align: 'center', caption: n.year_caption, cap_gap: 0.42, cap_size: 0.25 }));
      ops.push(OPS.leaders({ id: n.id + '_ld', t0: yt + 0.5, t1: s.t1, lines: [[n.year_x - 4, n.year_y + n.year_size * 0.74, n.year_x - 4, n.hero_by - n.hero_size - 10]] })); sfx.push(sx(yt, 'swoosh', -22), sx(yt + 0.3, 'click_ui', -24)); }
    reg(n.panel, ops); en.forEach(t => sfx.push(sx(t + 0.2, 'swoosh', -22), sx(t + 0.7, 'click_ui', -24))); sfx.push(sx(mt + 0.1, 'whoosh_deep', -20), sx(mt + n.merge_dur * 0.85, 'impact', -16));
    return { layers: [], camera: [], post: {}, sfx };
  },
};
SK.bp_title = {
  family: 'quad', dur: 4, inputs: [],
  doc: 'The gold Anton title (1-2 lines, vertical gold gradient, soft shadow) that DROPS in line by line (the last line first) behind the heroes of the blueprint world, with travelling shines. Times relative to the node.',
  params: { panel: 'BP', lines: ['TITLE'], x: 480, y: 262, size: 190, max_w: 870, drop_dur: 0.5, lag: 0.3, shines: [], lead: 1.06, z: null, impact_db: [-19, -16] },
  example: { skill: 'bp_title', t: 0.2, dur: 4, panel: 'BP', lines: ['RYUGYONG', 'HOTEL'] },
  expand(n, E) {
    if (E.sandbox) return clone(NOSFX); const s = span(n, 4);
    reg(n.panel, OPS.title({ id: n.id, lines: n.lines, x: n.x, y: n.y, size: n.size, max_w: n.max_w, t0: s.t0, t1: s.t1, drop_dur: n.drop_dur, lag: n.lag, shines: (n.shines || []).map(v => s.t0 + v), lead: n.lead, z: n.z }));
    return { layers: [], camera: [], post: {}, sfx: [sx(s.t0 + n.drop_dur - 0.05, 'impact', n.impact_db[0]), sx(s.t0 + n.drop_dur + 0.25, 'impact', n.impact_db[1])] };
  },
};

// the whole pack as a library handle (for the tests / other packs)
XC.QUAD = { Q, QD, OPS, KITMAPS, KITGEO };
})();
