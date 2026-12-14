// xedit/js/core.js — XCOMP, the 2.5D documentary compositor (Frontier, 2026-10-15). Spec: frontier_refs/xedit/ENGINE.md
//
// Page contract (kits.py PAGE): this file is pasted inside the page's <script> next to S, P, W, H, D, clamp, seg, lerp,
// grain(), lines(), fit() … so EVERYTHING lives in the XC namespace; the bundle footer (xcomp.py) defines the only two
// globals the page calls: build() and frame(t).
//
// Rules: every frame is a pure function of t (no Math.random, no frame state; caches are built in build() from a
// pre-scan of the whole timeline, or lazily — a lazily built cache is the same pixels whenever it is built).
// No per-frame allocation of big canvases: textures, blur levels, shadow/glow sprites and mask scratch canvases are
// made once and reused. Blur is never applied to a big image at frame time (cached levels, crossfaded).
//
// World: units are px on the focal plane; a layer at depth z projects with scale = zoom*F/(F*z - d), F = 1000.
// Camera fields: x, y (truck, parallax), d (dolly, + = forward), zoom (optical), rot (roll, deg), sx, sy (pan/tilt in
// screen px: every depth moves together, no parallax).
const XC = (function () {
'use strict';
const FOC = 1000, TAU = Math.PI * 2, DEG = Math.PI / 180, FPS = 30;
const SKILL = {}, GEN = {}, PART = {}, REVEAL = {}, SHAPE = {}, PRESET = {};
const U = {};                                    // helpers handed to skills (E.U)
const STATS = { layers: 0, textures: 0, tex_px: 0, build_ms: 0, warn: [] };

// ── numbers, hashing, colour ───────────────────────────────────────────────────────────────────────────────────
const cl = (x, a = 0, b = 1) => x < a ? a : x > b ? b : x;
const mix = (a, b, p) => a + (b - a) * p;
const sg = (t, a, b) => cl((t - a) / Math.max(1e-6, b - a));
const fin = (v, d) => (v === undefined || v === null || !isFinite(+v)) ? d : +v;
function hash(i, k = 0, s = 0) {
  let h = (Math.imul(i | 0, 374761393) + Math.imul(k | 0, 668265263) + Math.imul(s | 0, 1274126177) + 1442695041) >>> 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177) >>> 0; h = Math.imul(h ^ (h >>> 16), 2246822519) >>> 0;
  return ((h ^ (h >>> 13)) >>> 0) / 4294967296;
}
function strHash(s) { let h = 2166136261; s = String(s); for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
function rng(seed) { let s = ((typeof seed === 'number' ? seed : strHash(seed)) >>> 0) || 1;
  return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; }; }
const _rgb = {};
function rgb(c) {                                // '#rgb' '#rrggbb' '#rrggbbaa' 'rgb(a)(…)' [r,g,b,a] → [r,g,b,a]
  if (Array.isArray(c)) return c.length > 3 ? c : [c[0], c[1], c[2], 1];
  const key = String(c); if (_rgb[key]) return _rgb[key];
  let r = 0, g = 0, b = 0, a = 1; const s = key.trim();
  if (s[0] === '#') { let h = s.slice(1); if (h.length <= 4) h = h.split('').map(x => x + x).join('');
    const n = parseInt(h.slice(0, 6), 16); r = n >> 16; g = (n >> 8) & 255; b = n & 255; if (h.length >= 8) a = parseInt(h.slice(6, 8), 16) / 255; }
  else { const m = s.match(/[\d.]+/g) || []; r = +m[0] || 0; g = +m[1] || 0; b = +m[2] || 0; a = m[3] != null ? +m[3] : 1; }
  return (_rgb[key] = [r, g, b, a]);
}
function rgba(c, a = 1) { const q = rgb(c); return `rgba(${Math.round(q[0])},${Math.round(q[1])},${Math.round(q[2])},${cl(q[3] * a).toFixed(4)})`; }
function mixCol(c1, c2, p) { const a = rgb(c1), b = rgb(c2); return [mix(a[0], b[0], p), mix(a[1], b[1], p), mix(a[2], b[2], p), mix(a[3], b[3], p)]; }
function mkCanvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }
function ctx2(c) { const x = c.getContext('2d'); x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; return x; }
function warn(m) { if (STATS.warn.length < 60) STATS.warn.push(String(m)); }

// ── easing ─────────────────────────────────────────────────────────────────────────────────────────────────────
// smooth = smoothstep (peak 1.5x average speed: the default for whole-frame moves), smoother = smootherstep.
// inOutCubic peaks at 3x the average speed and reads as a jump on a whole-frame move (camera-move-easing rule).
const EASE = {
  linear: x => x, smooth: x => x * x * (3 - 2 * x), smoother: x => x * x * x * (x * (x * 6 - 15) + 10),
  inQuad: x => x * x, outQuad: x => 1 - (1 - x) * (1 - x), inOutQuad: x => x < .5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2,
  inCubic: x => x * x * x, outCubic: x => 1 - Math.pow(1 - x, 3), inOutCubic: x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2,
  inQuart: x => x * x * x * x, outQuart: x => 1 - Math.pow(1 - x, 4), outQuint: x => 1 - Math.pow(1 - x, 5),
  inExpo: x => x <= 0 ? 0 : Math.pow(2, 10 * x - 10), outExpo: x => x >= 1 ? 1 : 1 - Math.pow(2, -10 * x),
  inOutExpo: x => x <= 0 ? 0 : x >= 1 ? 1 : x < .5 ? Math.pow(2, 20 * x - 10) / 2 : (2 - Math.pow(2, -20 * x + 10)) / 2,
  inSine: x => 1 - Math.cos(x * Math.PI / 2), outSine: x => Math.sin(x * Math.PI / 2), inOutSine: x => -(Math.cos(Math.PI * x) - 1) / 2,
  outBack: x => { const c = 1.70158; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); },
  outBackSoft: x => { const c = 0.9; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); },
  hold: x => x >= 1 ? 1 : 0, bell: x => Math.sin(Math.PI * x),
};
function ease(name, x, dur = 1) {
  x = cl(x);
  if (typeof name === 'function') return name(x);
  if (!name) return EASE.smooth(x);
  if (name.startsWith && name.startsWith('step:')) {              // held frames at N fps (stop-motion feel)
    const n = Math.max(1, Math.round(dur * (+name.slice(5) || 12))); return Math.floor(x * n + 1e-6) / n; }
  const f = EASE[name]; return f ? f(x) : EASE.smooth(x);
}

// ── keys ───────────────────────────────────────────────────────────────────────────────────────────────────────
// A key list is [[t, v, ease?], …] or [{t, v, ease}, …]; the ease of a key shapes the segment that ENDS on it.
// Values: numbers, arrays (lerped per item) or colours ('#hex' → [r,g,b,a]). Before the first key = its value;
// after the last = its value. splice(): a skill's keys replace the existing ones inside their span (later wins);
// a value null means "the value there before", {rel: d} means "that value + d", {mul: k} means "that value * k".
function normKeys(arr, def) {
  if (arr === undefined || arr === null) return null;
  if (!Array.isArray(arr)) return [{ t: 0, v: arr, e: null }];
  const out = []; arr.forEach((k, i) => {
    if (Array.isArray(k)) out.push({ t: +k[0] || 0, v: k[1], e: k[2] || null, i });
    else if (k && typeof k === 'object') out.push({ t: +k.t || 0, v: k.v, e: k.ease || k.e || null, i });
  });
  out.sort((a, b) => a.t - b.t || a.i - b.i); return out;
}
function lerpVal(a, b, p) {
  if (typeof a === 'number' && typeof b === 'number') return a + (b - a) * p;
  if (Array.isArray(a) && Array.isArray(b)) return a.map((x, i) => lerpVal(x, b[i], p));
  if (typeof a === 'string' && typeof b === 'string' && (a[0] === '#' || a.startsWith('rgb'))) return mixCol(a, b, p);
  return p < 1 ? a : b;
}
function kv(keys, t, def) {
  if (!keys || !keys.length) return def;
  const n = keys.length;
  if (t <= keys[0].t) return keys[0].v;
  if (t >= keys[n - 1].t) return keys[n - 1].v;
  let lo = 0, hi = n - 1;                                         // keys[lo].t < t <= keys[hi].t
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (keys[m].t < t) lo = m; else hi = m; }
  const a = keys[lo], b = keys[hi], dur = b.t - a.t;
  return lerpVal(a.v, b.v, dur <= 1e-9 ? 1 : ease(b.e, (t - a.t) / dur, dur));
}
function resolveVal(v, base) {
  if (v === null || v === undefined) return base;
  if (typeof v === 'object' && !Array.isArray(v)) {
    if (v.rel !== undefined) return (typeof base === 'number' ? base : 0) + (+v.rel || 0);
    if (v.mul !== undefined) return (typeof base === 'number' ? base : 1) * (+v.mul);
  }
  return v;
}
function splice(existing, add, def) {                              // → new sorted key list (see above)
  const nk = normKeys(add); if (!nk || !nk.length) return existing || null;
  const ex = existing ? existing.slice() : [];
  const t0 = nk[0].t, t1 = nk[nk.length - 1].t;
  const base0 = kv(ex, t0, def);
  const kept = ex.filter(k => k.t < t0 - 1e-7 || k.t > t1 + 1e-7);
  const same = t => ex.find(k => Math.abs(k.t - t) <= 1e-7);
  const out = kept.concat(nk.map(k => ({ t: k.t, v: resolveVal(k.v, k.v === null ? kv(ex, k.t, def) : base0),
    e: k.v === null && !k.e && same(k.t) ? same(k.t).e : k.e })));
  out.sort((a, b) => a.t - b.t); return out;
}
const colStr = (v, a = 1) => Array.isArray(v) ? `rgba(${Math.round(v[0])},${Math.round(v[1])},${Math.round(v[2])},${cl((v[3] == null ? 1 : v[3]) * a).toFixed(4)})` : rgba(v, a);

// ── camera ─────────────────────────────────────────────────────────────────────────────────────────────────────
// S.camera = absolute keys [{t, x?, y?, d?, zoom?, rot?, sx?, sy?, ease?}]. Skills return keys too, or MOVES
// {t, dur, ease, x|y|…: value | null | {rel}|{mul}, dx/dy/dd/drot/dsx/dsy: relative, zmul: zoom factor}: a move is
// spliced per field (the field holds its value at t, then travels to the target by t+dur). Later skills win.
const CAMF = ['x', 'y', 'd', 'zoom', 'rot', 'sx', 'sy'];
const CAMDEF = { x: 0, y: 0, d: 0, zoom: 1, rot: 0, sx: 0, sy: 0 };
const REL = { dx: 'x', dy: 'y', dd: 'd', drot: 'rot', dsx: 'sx', dsy: 'sy' };
let CAMK = {}, DRIFT = null;
function compileCamera(entries) {
  const K = {}; for (const f of CAMF) K[f] = [];
  for (const e of entries) {
    if (!e || typeof e !== 'object') continue;
    const t = fin(e.t, 0), dur = fin(e.dur, 0);
    for (const f of CAMF) {
      let v = e[f];
      for (const r in REL) if (REL[r] === f && e[r] !== undefined && e[r] !== null) v = { rel: +e[r] };
      if (f === 'zoom' && e.zmul !== undefined) v = { mul: +e.zmul };
      if (v === undefined) continue;
      if (dur > 0) K[f] = splice(K[f], [[t, null], [t + dur, v, e.ease || 'smooth']], CAMDEF[f]);
      else K[f] = splice(K[f], [[t, v, e.ease || 'smooth']], CAMDEF[f]);
    }
  }
  CAMK = K;
}
function camAt(t, out) {
  const c = out || {};
  for (const f of CAMF) c[f] = kv(CAMK[f], t, CAMDEF[f]);
  if (DRIFT) { c.x += (DRIFT.x || 0) * t; c.y += (DRIFT.y || 0) * t; c.d += (DRIFT.d || 0) * t; }
  c.cr = Math.cos(c.rot * DEG); c.sr = Math.sin(c.rot * DEG); c.t = t;
  return c;
}
const scaleAt = (cam, z) => cam.zoom * FOC / Math.max(60, FOC * z - cam.d);
function project(cam, X, Y, z, o) {
  const s = scaleAt(cam, z), dx = (X - cam.x) * s, dy = (Y - cam.y) * s;
  o.x = W / 2 + cam.sx + cam.cr * dx - cam.sr * dy; o.y = H / 2 + cam.sy + cam.sr * dx + cam.cr * dy; o.s = s; return o;
}
function unproject(cam, px, py, z) {                // screen point → world point on depth z
  const s = scaleAt(cam, z), qx = px - W / 2 - cam.sx, qy = py - H / 2 - cam.sy;
  return [cam.x + (cam.cr * qx + cam.sr * qy) / s, cam.y + (-cam.sr * qx + cam.cr * qy) / s];
}

// ── layers: normalise, compile keys, resolve positions and sizes ─────────────────────────────────────────────────
// Shared fields: id, kind, z, in, out, fade_in, fade_out, x, y | at [u,v] (+ at_t), anchor, scale, rot, op, blend,
// keys{field: keys}, mask, blur, dof, shadow, glow, border, filter{bright, sat, contrast, hue, sepia, gray},
// grade (static preset baked into the texture), shift [sx, sy] (screen px), wobble {x, y, rot, hz, ph}, tags[],
// space ('world' | 'screen'), order. Keyable fields: x y dx dy z scale rot op blur shx shy glow_a shadow_a bright sat
// contrast hue sepia gray (+ kind fields: progress, r, …).
const KIND_ALIAS = { photo: 'image', plate: 'image', cutout: 'image', proc: 'procedural', gen: 'procedural' };
const IMAGEY = new Set(['image', 'procedural', 'video']);
let UID = 0;
function norm(L, parent) {
  L = Object.assign({}, L);
  if (L.kind === 'stamp' || L.kind === 'tape') { L.gen = L.kind; L.kind = 'procedural'; }   // vector-ish props drawn once
  if (L.kind === 'bokeh') { L.kind = 'particles'; L.type = 'bokeh'; }
  L.kind = KIND_ALIAS[L.kind] || L.kind || 'image';
  L.id = String(L.id || `${L.kind}_${++UID}`);
  L._zset = L.z !== undefined && L.z !== null; L.z = fin(L.z, 1); L.in = fin(L.in, 0); L.out = (L.out === undefined || L.out === null) ? Infinity : +L.out;
  L.fade_in = fin(L.fade_in, 0); L.fade_out = fin(L.fade_out, 0);
  L.op = fin(L.op, 1); L.scale = fin(L.scale, 1); L.rot = fin(L.rot, 0); L.blur = fin(L.blur, 0);
  L.anchor = Array.isArray(L.anchor) ? L.anchor : (L.anchor === 'bottom' ? [0.5, 1] : [0.5, 0.5]);
  L.shift = Array.isArray(L.shift) ? L.shift : [0, 0];
  L.tags = Array.isArray(L.tags) ? L.tags.slice() : (L.tags ? [String(L.tags)] : []);
  L.keys = Object.assign({}, L.keys || {}); L.ramps = (L.ramps || []).slice();
  L.space = L.space === 'screen' ? 'screen' : 'world';
  if (parent) { L._grp = parent; if (L._node === undefined) { L._node = parent._node; L._skill = parent._skill; } }   // legibility
  if (L.kind === 'group') L.children = (L.children || []).map(c => norm(c, L));
  L._ord = ++UID;
  return L;
}
const KDEF = { dx: 0, dy: 0, scale: 1, rot: 0, op: 1, blur: 0, glow_a: 1, shadow_a: 1, bright: 1, sat: 1, contrast: 1,
  hue: 0, sepia: 0, gray: 0, progress: 1 };
function kdef(L, f) {
  if (f === 'z') return L.z; if (f === 'x') return L.X; if (f === 'y') return L.Y;
  if (f === 'shx') return L.shift[0]; if (f === 'shy') return L.shift[1];
  if (f in KDEF) { const fl = L.filter || {}; if (f in fl) return +fl[f]; return KDEF[f]; }
  return 0;
}
function compileKeys(L) {
  const K = {};
  for (const f in L.keys) K[f] = normKeys(L.keys[f]);
  for (const r of L.ramps) K[r.f] = splice(K[r.f], r.keys, kdef(L, r.f));
  L.K = K;
  const fl = L.filter || {};
  L.hasFilter = ['bright', 'sat', 'contrast', 'hue', 'sepia', 'gray'].some(f => K[f] || (fl[f] !== undefined && +fl[f] !== KDEF[f]));
}
const kz = (L, t) => L.K.z ? kv(L.K.z, t, L.z) : L.z;
function each(list, fn) { for (const L of list) { fn(L); if (L.children) each(L.children, fn); } }

// ── sources and textures ───────────────────────────────────────────────────────────────────────────────────────
// SRC[id] = {el, w, h, alpha, face}: the decoded S.images (data URIs). A texture = one base canvas at the size the
// layer needs on screen (pre-scan) + blur levels: level b (base px) lives at 1/(b/4) resolution when b ≥ 8 (a blurred
// image has no fine detail), built from a halving mip chain, so a 16 px plate blur costs a quarter-res canvas once
// and one upscaled draw per frame. A layer whose blur is constant gets one exact level (a single draw).
const SRC = {}, TEX = {};
const STD = [0, 2, 4, 8, 16, 32, 64];
const flush = c => { try { c.getContext('2d').getImageData(0, 0, 1, 1); } catch (e) { /* tainted or 0-size */ } return c; };
function texFromCanvas(key, c, opaque) {
  if (TEX[key]) return TEX[key];
  flush(c);
  const t = TEX[key] = { key, base: c, bw: c.width, bh: c.height, opaque: !!opaque, lv: {}, sh: {}, mips: [c] };
  STATS.textures++; STATS.tex_px += c.width * c.height; return t;
}
function mip(tex, k) {
  while (tex.mips.length <= k) { const p = tex.mips[tex.mips.length - 1]; const c = mkCanvas(p.width / 2, p.height / 2);
    ctx2(c).drawImage(p, 0, 0, c.width, c.height); tex.mips.push(flush(c)); STATS.tex_px += c.width * c.height; }
  return tex.mips[k];
}
function level(tex, b) {                         // b = blur radius in base px → {c, pad (base px), f}
  const key = b < 0.75 ? 0 : Math.round(b);
  if (key === 0) return tex.lv0 || (tex.lv0 = { c: tex.base, pad: 0, f: 1 });
  let lv = tex.lv[key]; if (lv) return lv;
  const f = key >= 8 ? key / 4 : 1, k = Math.max(0, Math.floor(Math.log2(f) + 1e-9)), src = mip(tex, k);
  const r = key / f, padB = tex.opaque ? 0 : Math.ceil(key * 2.3);
  const cw = Math.ceil((tex.bw + 2 * padB) / f), ch = Math.ceil((tex.bh + 2 * padB) / f);
  const c = mkCanvas(cw, ch), x = ctx2(c);
  x.filter = `blur(${r.toFixed(2)}px)`;
  if (tex.opaque) x.drawImage(src, -r * 3, -r * 3, cw + r * 6, ch + r * 6);   // clamp the edges: no dark rim
  x.drawImage(src, padB / f, padB / f, tex.bw / f, tex.bh / f);
  x.filter = 'none';
  STATS.tex_px += cw * ch; flush(c);
  return (tex.lv[key] = { c, pad: padB, f });
}
function drawLevel(ctx, tex, lv, x, y, w, h) {
  if (!lv.pad) { ctx.drawImage(lv.c, x, y, w, h); return; }
  const px = lv.pad * w / tex.bw, py = lv.pad * h / tex.bh;
  ctx.drawImage(lv.c, x - px, y - py, w + 2 * px, h + 2 * py);
}
function drawTex(ctx, tex, b, x, y, w, h, a) {   // b = blur in base px; crossfade of the two nearest levels
  if (a <= 0.001) return;
  if (tex.exact !== undefined && Math.abs(b - tex.exact) < 0.6) { ctx.globalAlpha = a; drawLevel(ctx, tex, level(tex, tex.exact), x, y, w, h); return; }
  if (b < 0.6) { ctx.globalAlpha = a; ctx.drawImage(tex.base, x, y, w, h); return; }
  let j = 0; while (j < STD.length - 2 && STD[j + 1] <= b) j++;
  const f = cl((b - STD[j]) / (STD[j + 1] - STD[j]));
  if (f < 0.04) { ctx.globalAlpha = a; drawLevel(ctx, tex, level(tex, STD[j]), x, y, w, h); return; }
  if (f > 0.96) { ctx.globalAlpha = a; drawLevel(ctx, tex, level(tex, STD[j + 1]), x, y, w, h); return; }
  const a2 = a * f, a1 = a * (1 - f) / Math.max(1e-4, 1 - a2);   // exact crossfade for opaque textures
  ctx.globalAlpha = cl(a1); drawLevel(ctx, tex, level(tex, STD[j]), x, y, w, h);
  ctx.globalAlpha = cl(a2); drawLevel(ctx, tex, level(tex, STD[j + 1]), x, y, w, h);
}
// a coloured, blurred silhouette of a texture (drop shadow, outer glow), at reduced resolution, cached
function silhouette(tex, color, blur, spread = 0) {
  const key = `${color}|${Math.round(blur)}|${spread}`;
  if (tex.sh[key]) return tex.sh[key];
  const f = Math.max(1, blur / 3), pad = Math.ceil(blur * 2.6 + spread);
  const src = mip(tex, Math.max(0, Math.floor(Math.log2(f) + 1e-9)));
  const cw = Math.ceil((tex.bw + 2 * pad) / f), ch = Math.ceil((tex.bh + 2 * pad) / f);
  const tmp = mkCanvas(cw, ch), tx = ctx2(tmp);
  const sw = (tex.bw + 2 * spread) / f, shh = (tex.bh + 2 * spread) / f;
  tx.drawImage(src, (pad - spread) / f, (pad - spread) / f, sw, shh);
  tx.globalCompositeOperation = 'source-in'; tx.fillStyle = color; tx.fillRect(0, 0, cw, ch);
  const c = mkCanvas(cw, ch), x = ctx2(c); x.filter = `blur(${(blur / f).toFixed(2)}px)`; x.drawImage(tmp, 0, 0); x.filter = 'none';
  STATS.tex_px += cw * ch; flush(c);
  return (tex.sh[key] = { c, pad, f });
}
function drawSil(ctx, tex, sil, x, y, w, h) {
  const px = sil.pad * w / tex.bw, py = sil.pad * h / tex.bh;
  ctx.drawImage(sil.c, x - px, y - py, w + 2 * px, h + 2 * py);
}
function coverRect(sw, sh, tw, th, fx = 0.5, fy = 0.5) {    // source rect that covers a tw×th box
  const s = Math.max(tw / sw, th / sh), w = tw / s, h = th / s;
  return [cl((sw - w) * fx, 0, sw - w), cl((sh - h) * fy, 0, sh - h), w, h];
}
function roundRect(x, X, Y, w, h, r) {
  r = Math.min(r, w / 2, h / 2); x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r);
  x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath();
}
// the base canvas of an image layer: crop, card border (photo cover-fit inside), static grade baked in
function imageBase(L, pw, ph) {
  const s = SRC[L.src]; const c = mkCanvas(pw, ph), x = ctx2(c);
  if (!s) { x.fillStyle = '#555'; x.fillRect(0, 0, c.width, c.height); warn(`missing image ${L.src}`); return c; }
  let [sx, sy, sw, sh] = [0, 0, s.w, s.h];
  if (Array.isArray(L.crop)) { sx = L.crop[0] * s.w; sy = L.crop[1] * s.h; sw = (L.crop[2] - L.crop[0]) * s.w; sh = (L.crop[3] - L.crop[1]) * s.h; }
  const fx = (L.focus || [0.5, 0.5])[0], fy = (L.focus || [0.5, 0.5])[1];
  if (L.border) {
    const k = c.width / L._w, b = fin(L.border.px, 14) * k, rad = fin(L.border.radius, 5) * k;
    roundRect(x, 0, 0, c.width, c.height, rad); x.fillStyle = L.border.color || '#FFF4DC'; x.fill();
    const iw = c.width - 2 * b, ih = c.height - 2 * b, [cx, cy, cw, ch] = coverRect(sw, sh, iw, ih, fx, fy);
    x.drawImage(s.el, sx + cx, sy + cy, cw, ch, b, b, iw, ih);
    x.strokeStyle = 'rgba(0,0,0,0.25)'; x.lineWidth = Math.max(1, k * 1.2); x.strokeRect(b, b, iw, ih);
  } else {
    const [cx, cy, cw, ch] = coverRect(sw, sh, c.width, c.height, fx, fy);
    x.drawImage(s.el, sx + cx, sy + cy, cw, ch, 0, 0, c.width, c.height);
  }
  // soft edges baked into the texture: the image's own default (spec images {fade: {left, right, top, bottom}}) ⊕ the layer's
  const fd = Object.assign({}, ((S.image_info || {})[L.src] || {}).fade || {}, L.fade || {});
  if (L.fade_bottom !== undefined) fd.bottom = +L.fade_bottom;
  const cw = c.width, ch = c.height;
  for (const side of ['left', 'right', 'top', 'bottom']) { const f = fin(fd[side], 0); if (f <= 0) continue;
    const g = side === 'left' ? x.createLinearGradient(cw * f, 0, 0, 0) : side === 'right' ? x.createLinearGradient(cw * (1 - f), 0, cw, 0)
      : side === 'top' ? x.createLinearGradient(0, ch * f, 0, 0) : x.createLinearGradient(0, ch * (1 - f), 0, ch);
    g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,1)'); x.globalCompositeOperation = 'destination-out'; x.fillStyle = g;
    if (side === 'left') x.fillRect(0, 0, cw * f + 1, ch); else if (side === 'right') x.fillRect(cw * (1 - f) - 1, 0, cw * f + 1, ch);
    else if (side === 'top') x.fillRect(0, 0, cw, ch * f + 1); else x.fillRect(0, ch * (1 - f) - 1, cw, ch * f + 1);
    x.globalCompositeOperation = 'source-over'; }
  return L.grade ? bakeGrade(c, L.grade, L.grade_amt) : c;
}
function bakeGrade(c, preset, amt = 1) {
  const g = gradeMix([[preset, fin(amt, 1)]]);
  if (isIdentity(g)) return c;
  const o = mkCanvas(c.width, c.height), x = ctx2(o);
  x.filter = filterStr(g); x.drawImage(c, 0, 0); x.filter = 'none';
  for (const [col, a, mode] of g.wash) { x.globalCompositeOperation = mode; x.globalAlpha = a; x.fillStyle = col; x.fillRect(0, 0, o.width, o.height); }
  x.globalAlpha = 1; x.globalCompositeOperation = 'destination-in'; x.drawImage(c, 0, 0); x.globalCompositeOperation = 'source-over';
  return o;
}

// ── text ───────────────────────────────────────────────────────────────────────────────────────────────────────
// text | lines[], font, weight, style, size (world px), color, align, tracking (px), leading, indent[] (per-line x
// offset: a diagonal stack), caps, glow (alpha | {color, px, alpha}), shadow (alpha | {color, blur, alpha, dx, dy}),
// stroke {color, px}, reveal {mode: word_blur | letter_fade | letter_cascade | typewriter | slam | stamp | count |
// none, t0, per, dur, blur, rise, dx, scale, streak, line_per}, exit {mode: fade | blur | up | letters, t0, dur, per},
// highlight {color, t0, dur, from, to, alpha} (marker swipe behind a unit range), glint {pos, alpha, w}.
// Each unit (word / glyph / line) is a sprite drawn once with its glow + shadow baked in; reveal blur = sprite levels.
let MX = null;
const fontStr = (L, px) => `${L.style || 'normal'} ${L.weight || 500} ${px}px "${L.font || 'EB Garamond'}", "EB Garamond", Georgia, serif`;
const UNIT_OF = { word_blur: 'word', word_fade: 'word', word_rise: 'word', letter_fade: 'glyph', letter_cascade: 'glyph',
  typewriter: 'glyph', slam: 'line', stamp: 'block', count: 'count', none: 'line' };
function glowSpec(g, def) {
  if (g === undefined || g === null || g === false) return null;
  if (typeof g === 'number') return { color: def || '#FFFFFF', px: 26, alpha: g };
  return { color: g.color || def || '#FFFFFF', px: fin(g.px, 26), alpha: fin(g.alpha, 0.6) };
}
function shadowSpec(s) {
  if (s === undefined || s === null || s === false) return null;
  if (typeof s === 'number') return { color: '#000000', blur: 12, alpha: s, dx: 0, dy: 3 };
  return { color: s.color || '#000000', blur: fin(s.blur, 12), alpha: fin(s.alpha, 0.5), dx: fin(s.dx, 0), dy: fin(s.dy, 3) };
}
function layoutText(L) {
  if (!MX) MX = ctx2(mkCanvas(4, 4));
  const rv = L.reveal || {}; const mode = rv.mode || 'none'; const unit = UNIT_OF[mode] || 'line';
  let lines = Array.isArray(L.lines) ? L.lines.map(String) : String(L.text == null ? '' : L.text).split('\n');
  if (L.caps) lines = lines.map(s => s.toUpperCase());
  const size = fin(L.size, 90), lead = fin(L.leading, 1.08), track = fin(L.tracking, 0), ind = L.indent || [];
  MX.font = fontStr(L, size); MX.letterSpacing = `${track}px`;
  const m = MX.measureText('Hg'), asc = m.fontBoundingBoxAscent || size * 0.8, desc = m.fontBoundingBoxDescent || size * 0.25;
  const widths = lines.map(s => MX.measureText(s).width);
  const bw = Math.max(1, ...widths.map((w, i) => w + fin(ind[i], 0))), lh = size * lead, bh = lh * (lines.length - 1) + asc + desc;
  const units = []; let gi = 0;
  lines.forEach((s, li) => {
    const lw = widths[li]; const al = L.align || 'left';
    const x0 = (al === 'center' ? (bw - lw) / 2 : al === 'right' ? bw - lw : 0) + fin(ind[li], 0), y0 = li * lh;   // y0 = line top
    const push = (str, start, j) => { const ux = x0 + MX.measureText(s.slice(0, start)).width, uw = MX.measureText(str).width;
      units.push({ str, line: li, j, idx: units.length, x: ux, y: y0, w: uw, h: asc + desc, gi: gi }); };
    if (unit === 'word') { const re = /\S+/g; let mm, j = 0; while ((mm = re.exec(s))) push(mm[0], mm.index, j++); }
    else if (unit === 'glyph') { let j = 0; for (let i = 0; i < s.length; i++) { if (s[i] !== ' ') { push(s[i], i, j++); gi++; } } }
    else if (unit === 'line' || unit === 'count') push(s, 0, 0);
    else if (li === 0) units.push({ str: lines.join('\n'), line: 0, j: 0, idx: 0, x: 0, y: 0, w: bw, h: bh, block: true });
  });
  L._text = { lines, size, lead, asc, desc, bw, bh, units, mode, unit, track };
  L._w = bw; L._h = bh;
  let ix0 = 1e9, iy0 = 1e9, ix1 = -1e9, iy1 = -1e9;                // the ink box (legibility: fit + contrast)
  lines.forEach((s, li) => { if (!s.trim()) return; const mm = MX.measureText(s), al = L.align || 'left';
    const x0 = (al === 'center' ? (bw - widths[li]) / 2 : al === 'right' ? bw - widths[li] : 0) + fin(ind[li], 0), base = li * lh + asc;
    ix0 = Math.min(ix0, x0 - fin(mm.actualBoundingBoxLeft, 0)); ix1 = Math.max(ix1, x0 + fin(mm.actualBoundingBoxRight, widths[li]));
    iy0 = Math.min(iy0, base - fin(mm.actualBoundingBoxAscent, asc)); iy1 = Math.max(iy1, base + fin(mm.actualBoundingBoxDescent, desc)); });
  L._text.ink = ix1 > ix0 && iy1 > iy0 ? [ix0, iy0, ix1, iy1] : [0, 0, bw, bh];
}
function prepText(L) {
  const T = L._text, R = cl(fin(L.kmax, 1) * 1.05, 0.25, 3), sh = shadowSpec(L.shadow);
  // legibility (see "legibility" below): _glowK dims the glow and darkens it (a white glow lights the ring around the
  // letters and melts them into a bright picture); _halo = a soft halo hugging the letters (dark under light letters)
  const g0 = glowSpec(L.glow, L.color), gk = fin(L._glowK, 1);
  const g = g0 && gk < 1 ? { color: colStr(mixCol(g0.color, '#000000', cl(1 - gk) * 0.85)), px: g0.px, alpha: g0.alpha * gk } : g0;
  const hl = fin(L._halo, 0) > 0.004 ? { a: cl(L._halo), px: cl(T.size * 0.1, 5, 32), color: L._haloCol || '#000000' } : null;
  const st = L.stroke ? { color: L.stroke.color || '#000', px: fin(L.stroke.px, 2) } : null;
  const P = Math.ceil(Math.max(g ? g.px * 2.2 : 0, sh ? sh.blur * 2 + Math.abs(sh.dx) + Math.abs(sh.dy) : 0, st ? st.px : 0, hl ? hl.px * 2.4 : 0) + 6);
  T.pad = P; T.R = R;
  const draw = (str, w, h, multi) => {
    const c = mkCanvas((w + 2 * P) * R, (h + 2 * P) * R), x = ctx2(c);
    x.scale(R, R); x.font = fontStr(L, T.size); x.letterSpacing = `${T.track}px`; x.textBaseline = 'alphabetic';
    const rows = (multi ? T.lines.map((s, i) => [s, i]) : [[str, 0]]).map(([s, i]) => {
      const lw = x.measureText(s).width, al = L.align || 'left';
      const ox = multi ? ((al === 'center' ? (T.bw - lw) / 2 : al === 'right' ? T.bw - lw : 0) + fin((L.indent || [])[i], 0)) : 0;
      return [s, ox, i]; });
    const pass = () => rows.forEach(([s, ox, i]) => x.fillText(s, P + ox, P + T.asc + i * T.size * T.lead));
    x.fillStyle = colStr(L.color || '#FFFFFF');
    if (sh) { x.shadowColor = rgba(sh.color, sh.alpha); x.shadowBlur = sh.blur * R; x.shadowOffsetX = sh.dx * R; x.shadowOffsetY = sh.dy * R; pass(); }
    x.shadowOffsetX = 0; x.shadowOffsetY = 0;
    if (hl) { x.shadowColor = rgba(hl.color, hl.a); x.shadowBlur = hl.px * R; pass();               // wide + tight soft halo
      x.shadowColor = rgba(hl.color, hl.a * 0.85); x.shadowBlur = hl.px * 0.45 * R; pass(); }
    if (g && g.alpha > 0) { x.shadowColor = rgba(g.color, cl(g.alpha)); x.shadowBlur = g.px * R; pass(); if (g.alpha > 0.5) pass(); }
    x.shadowColor = 'rgba(0,0,0,0)'; x.shadowBlur = 0;
    if (st) { x.lineJoin = 'round'; x.strokeStyle = colStr(st.color); x.lineWidth = st.px * 2; rows.forEach(([s, ox, i]) => x.strokeText(s, P + ox, P + T.asc + i * T.size * T.lead)); }
    pass();
    return c;
  };
  if (T.unit === 'count') {                                       // a glyph atlas: the number changes every frame
    const r = L.reveal || {}; const chars = new Set((String(r.prefix || '') + '0123456789,.-+%' + String(r.suffix || '')).split(''));
    MX.font = fontStr(L, T.size); MX.letterSpacing = `${T.track}px`;
    T.atlas = {}; let dmax = 0;
    for (const ch of chars) { const w = MX.measureText(ch).width; if (/\d/.test(ch)) dmax = Math.max(dmax, w);
      T.atlas[ch] = { w, tex: texFromCanvas(`txt:${L.id}:${ch}`, draw(ch, w, T.asc + T.desc, false), false) }; }
    T.dmax = dmax;
  } else {
    for (const u of T.units) { const c = draw(u.str, u.w, u.block ? T.bh : T.asc + T.desc, !!u.block);
      u.tex = texFromCanvas(`txt:${L.id}:${u.idx}`, c, false); }
  }
}
// reveal state of unit u at t → writes into o {op, blur (local px), dx, dy, sc, rot}
function unitState(L, u, t, o) {
  const r = L.reveal || {}, T = L._text, mode = T.mode; o.op = 1; o.blur = 0; o.dx = 0; o.dy = 0; o.sc = 1; o.rot = 0;
  const t0 = fin(r.t0, L.in), per = fin(r.per, 0.05);
  const order = r.order === 'rtl' ? T.units.length - 1 - u.idx : u.idx;
  if (mode === 'word_blur' || mode === 'word_fade' || mode === 'word_rise') {
    const ts = t0 + order * per, p = sg(t, ts, ts + fin(r.dur, 0.33));
    o.op = EASE.outQuad(p);
    if (mode === 'word_blur') { o.blur = fin(r.blur, 18) * (1 - EASE.outCubic(p)); o.dx = fin(r.dx, 40) * (1 - EASE.outExpo(p)); }
    if (mode === 'word_rise') o.dy = fin(r.rise, 30) * (1 - EASE.outCubic(p));
  } else if (mode === 'letter_fade') {
    const ts = t0 + order * per, p = sg(t, ts, ts + fin(r.dur, 0.13));
    o.op = EASE.outQuad(p); o.dy = fin(r.rise, 8) * (1 - EASE.outCubic(p)); o.blur = fin(r.blur, 0) * (1 - p);
  } else if (mode === 'letter_cascade') {
    const ts = t0 + u.line * fin(r.line_per, 0.12) + u.j * per, p = sg(t, ts, ts + fin(r.dur, 0.2));
    o.op = EASE.outQuad(p); o.blur = fin(r.blur, 10) * (1 - EASE.outCubic(p)); o.sc = 1 + (fin(r.scale, 1.08) - 1) * (1 - EASE.outCubic(p));
    o.dy = fin(r.rise, 0) * (1 - EASE.outCubic(p));
  } else if (mode === 'typewriter') {
    o.op = t >= t0 + order * per ? 1 : 0;
  } else if (mode === 'slam') {
    const ts = t0 + u.line * per, p = sg(t, ts, ts + fin(r.dur, 0.22));
    o.op = sg(t, ts, ts + 0.05); o.sc = mix(fin(r.scale, 1.6), 1, EASE.outExpo(p)); o.blur = fin(r.blur, 8) * (1 - p);
  } else if (mode === 'stamp') {
    const p = sg(t, t0, t0 + fin(r.dur, 0.18));
    o.op = sg(t, t0, t0 + 0.04); o.sc = mix(fin(r.scale, 2.2), 1, EASE.outQuart(p)); o.rot = fin(r.rot, -8) * (1 - p); o.blur = 3 * (1 - p);
  }
  const ex = L.exit;
  if (ex) { const es = fin(ex.t0, L.out - fin(ex.dur, 0.3)) + (ex.mode === 'letters' ? order * fin(ex.per, 0.02) : 0);
    const p = sg(t, es, es + fin(ex.dur, 0.3));
    if (p > 0) { o.op *= 1 - EASE.inQuad(p); if (ex.mode === 'blur') o.blur += 14 * p; if (ex.mode === 'up') o.dy -= 40 * EASE.inCubic(p);
      if (ex.mode === 'down') o.dy += 40 * EASE.inCubic(p); } }
  return o;
}
const _us = {};
function drawText(ctx, L, st, t, cam) {
  const T = L._text; if (!T) return;
  const ax = L.anchor[0] * T.bw, ay = L.anchor[1] * T.bh, P = T.pad, M = st.M;
  if (L._scrimB) drawScrim(ctx, L, st, t, cam);                   // legibility: a feathered oval darkening under it
  // highlight (marker swipe behind a unit range)
  const hl = L.highlight;
  if (hl && T.units.length) {
    const p = EASE.outCubic(sg(t, fin(hl.t0, L.in), fin(hl.t0, L.in) + fin(hl.dur, 0.4)));
    if (p > 0) { const us = T.units.slice(fin(hl.from, 0), fin(hl.to, T.units.length - 1) + 1);
      const x0 = Math.min(...us.map(u => u.x)) - 10, x1 = Math.max(...us.map(u => u.x + u.w)) + 10, y0 = us[0].y + T.asc * 0.05;
      ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); ctx.globalAlpha = st.op * fin(hl.alpha, 0.85);
      ctx.globalCompositeOperation = hl.mode || 'source-over'; ctx.fillStyle = colStr(hl.color || '#E3262B');
      ctx.fillRect(x0 - ax, y0 - ay, (x1 - x0) * p, T.asc + T.desc * 0.6); ctx.globalCompositeOperation = 'source-over'; } }
  if (T.unit === 'count') { drawCount(ctx, L, st, t); return; }
  const kk = Math.hypot(M[0], M[1]) || 1;
  const rv = L.reveal || {}; let lastOn = null;
  for (const u of T.units) {
    const o = unitState(L, u, t, _us); const a = st.op * o.op; if (a <= 0.003) continue; lastOn = u;
    const cx = u.x + u.w / 2 - ax + o.dx, cy = u.y + u.h / 2 - ay + o.dy;
    const s = o.sc, r = o.rot * DEG, cs = Math.cos(r) * s, sn = Math.sin(r) * s;
    // local matrix: M · T(cx,cy) · R·S · T(-w/2-P, -h/2-P)
    const a0 = M[0] * cs + M[2] * sn, b0 = M[1] * cs + M[3] * sn, c0 = -M[0] * sn + M[2] * cs, d0 = -M[1] * sn + M[3] * cs;
    const e0 = M[4] + M[0] * cx + M[2] * cy, f0 = M[5] + M[1] * cx + M[3] * cy;
    ctx.setTransform(a0, b0, c0, d0, e0, f0);
    const bw = u.w + 2 * P, bh = u.h + 2 * P;
    drawTex(ctx, u.tex, (o.blur + st.blur) * T.R, -bw / 2, -bh / 2, bw, bh, a);
    if (rv.streak && (T.mode === 'word_blur')) streakFor(ctx, L, u, t, st, M, ax, ay);
  }
  if (T.mode === 'typewriter' && lastOn && rv.cursor !== false && Math.floor(t * 2.2) % 2 === 0) {
    ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); ctx.globalAlpha = st.op; ctx.fillStyle = colStr(L.color || '#fff');
    ctx.fillRect(lastOn.x + lastOn.w + 4 - ax, lastOn.y - ay + T.asc * 0.1, T.size * 0.06, T.asc * 0.95); }
  if (L.glint) glintFor(ctx, L, t, st, M, ax, ay);
}
function streakFor(ctx, L, u, t, st, M, ax, ay) {
  const r = L.reveal || {}, T = L._text, ts = fin(r.t0, L.in) + u.idx * fin(r.per, 0.33) - 0.04, sd = fin(r.streak_dur, 0.34);
  const p = sg(t, ts, ts + sd); if (p <= 0 || p >= 1) return;
  const a = st.op * EASE.bell(p) * fin(r.streak_alpha, 0.95), cx = u.x - 0.35 * u.w + p * u.w * 1.7 - ax, cy = u.y + T.asc * 0.62 - ay;
  drawStreak(ctx, M, cx, cy, u.w * fin(r.streak_w, 2.6), T.size * 0.55, a, r.streak_color || '#FFFFFF');
}
function glintFor(ctx, L, t, st, M, ax, ay) {
  const g = L.glint, T = L._text, rv = L.reveal || {};
  const on = sg(t, fin(g.t0, fin(rv.t0, L.in) + fin(rv.per, 0.3) * T.units.length), fin(g.t0, fin(rv.t0, L.in) + fin(rv.per, 0.3) * T.units.length) + 0.4);
  if (on <= 0) return;
  const x = T.bw * fin(g.pos, 0.5) - ax + Math.sin(t * 0.9) * T.size * 0.15, y = T.asc * 0.6 - ay;
  const dim = fin(L._glowK, 1) < 1 ? Math.max(0.3, L._glowK) : 1;   // legibility: a dimmed glow dims its glint too
  drawStreak(ctx, M, x, y, T.bw * fin(g.w, 0.9), T.size * 0.5, st.op * on * fin(g.alpha, 0.45) * dim * (0.8 + 0.2 * Math.sin(t * 3.1)), g.color || '#FFFFFF');
}
function drawCount(ctx, L, st, t) {
  const T = L._text, r = L.reveal || {}, M = st.M;
  const p = ease(r.ease || 'outCubic', sg(t, fin(r.t0, L.in), fin(r.t0, L.in) + fin(r.dur, 1.2)));
  const v = mix(fin(r.from, 0), fin(r.to, 100), p), dec = fin(r.decimals, 0);
  let s = v.toFixed(dec); if (r.commas !== false) { const q = s.split('.'); q[0] = q[0].replace(/\B(?=(\d{3})+(?!\d))/g, ','); s = q.join('.'); }
  s = String(r.prefix || '') + s + String(r.suffix || '');
  const adv = ch => /\d/.test(ch) ? T.dmax : (T.atlas[ch] ? T.atlas[ch].w : T.size * 0.3);
  const total = s.split('').reduce((a, ch) => a + adv(ch), 0), al = L.align || 'left';
  let x = (al === 'center' ? (T.bw - total) / 2 : al === 'right' ? T.bw - total : 0) - L.anchor[0] * T.bw;
  const y = -L.anchor[1] * T.bh, P = T.pad, a = st.op * sg(t, fin(r.t0, L.in) - 0.01, fin(r.t0, L.in) + 0.12);
  ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]);
  for (const ch of s) { const g = T.atlas[ch]; const w = adv(ch);
    if (g) drawTex(ctx, g.tex, st.blur * T.R, x + (w - g.w) / 2 - P, y - P, g.w + 2 * P, T.asc + T.desc + 2 * P, a); x += w; }
}

// ── light: streak / leak / bokeh sprites (built once) ────────────────────────────────────────────────────────────
const SPR = {};
function streakSprite(color) {
  const key = 'streak' + color; if (SPR[key]) return SPR[key];
  const c = mkCanvas(512, 96), x = ctx2(c), q = rgb(color);
  const g = x.createRadialGradient(256, 48, 0, 256, 48, 48);   // soft elliptical body (stretched circle)
  g.addColorStop(0, `rgba(${q[0]},${q[1]},${q[2]},0.55)`); g.addColorStop(0.35, `rgba(${q[0]},${q[1]},${q[2]},0.18)`); g.addColorStop(1, `rgba(${q[0]},${q[1]},${q[2]},0)`);
  x.save(); x.translate(256, 48); x.scale(5.3, 1); x.translate(-256, -48); x.fillStyle = g; x.fillRect(0, 0, 512, 96); x.restore();
  const l = x.createLinearGradient(0, 0, 512, 0);                 // the hot core line
  l.addColorStop(0, 'rgba(255,255,255,0)'); l.addColorStop(0.3, 'rgba(255,255,255,0.55)'); l.addColorStop(0.5, 'rgba(255,255,255,1)');
  l.addColorStop(0.7, 'rgba(255,255,255,0.55)'); l.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = l; x.fillRect(0, 45, 512, 6); x.globalAlpha = 0.5; x.fillRect(0, 43, 512, 10);
  return (SPR[key] = c);
}
function drawStreak(ctx, M, cx, cy, w, h, a, color) {
  if (a <= 0.003) return;
  ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]);
  const op = ctx.globalCompositeOperation; ctx.globalCompositeOperation = 'lighter'; ctx.globalAlpha = cl(a);
  ctx.drawImage(streakSprite(color || '#FFFFFF'), cx - w / 2, cy - h / 2, w, h); ctx.globalCompositeOperation = op;
}
function radialSprite(color, rim = 0, soft = 1) {               // bokeh disc (rim > 0) / soft light (rim 0)
  const key = `rad${color}${rim}${soft}`; if (SPR[key]) return SPR[key];
  const c = mkCanvas(256, 256), x = ctx2(c), q = rgb(color), C = a => `rgba(${q[0]},${q[1]},${q[2]},${a})`;
  const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
  if (rim > 0) { g.addColorStop(0, C(0.42)); g.addColorStop(0.72, C(0.5)); g.addColorStop(0.86, C(0.5 + 0.5 * rim)); g.addColorStop(0.93, C(0.35)); g.addColorStop(1, C(0)); }
  else if (soft > 1) { g.addColorStop(0, C(1)); g.addColorStop(0.2, C(0.55)); g.addColorStop(0.5, C(0.16)); g.addColorStop(1, C(0)); }
  else { g.addColorStop(0, C(1)); g.addColorStop(0.45, C(0.45)); g.addColorStop(1, C(0)); }
  x.fillStyle = g; x.fillRect(0, 0, 256, 256);
  return (SPR[key] = c);
}

// ── vector shapes: rect | line | circle | path | arrow | zigzag | route | redact (+ stamp/tape via procedural) ──────
// w, h (box), pts [[x, y], …] (box px, from the top-left), d (SVG path), fill, stroke, lw, radius, dash, rough
// (jitter amount), marker (soft multiply ink), draw {t0, dur, ease} = draw-on (or 'progress' keys), head (arrow px).
const SHAPES = new Set(['rect', 'line', 'circle', 'path', 'arrow', 'zigzag', 'route', 'redact']);
function prepShape(L) {
  const w = fin(L.w, 400), h = fin(L.h, L.kind === 'line' || L.kind === 'arrow' || L.kind === 'zigzag' || L.kind === 'route' ? 0 : 300);
  L._w = w; L._h = h; let pts = null;
  if (L.kind === 'rect' || L.kind === 'redact') pts = [[0, 0], [w, 0], [w, h], [0, h], [0, 0]];
  else if (L.kind === 'circle') { pts = []; const n = 72; for (let i = 0; i <= n; i++) { const a = -Math.PI / 2 + i / n * TAU; pts.push([w / 2 + Math.cos(a) * w / 2, h / 2 + Math.sin(a) * h / 2]); } }
  else if (L.kind === 'zigzag') { pts = []; const n = Math.max(2, fin(L.teeth, 12)), A = fin(L.amp, 18); for (let i = 0; i <= n; i++) pts.push([w * i / n, (i % 2 ? -A : A)]); }
  else if (L.pts) pts = L.pts.map(p => [+p[0], +p[1]]);
  else if (L.kind === 'line' || L.kind === 'arrow' || L.kind === 'route') pts = [[0, 0], [w, 0]];
  if (pts && L.rough) { const R = fin(L.rough, 1) * 2.2, rr = rng(L.id); const dense = [];
    for (let i = 0; i < pts.length - 1; i++) { const [a, b] = [pts[i], pts[i + 1]], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 60));
      for (let j = 0; j < n; j++) dense.push([mix(a[0], b[0], j / n) + (rr() - .5) * R, mix(a[1], b[1], j / n) + (rr() - .5) * R]); }
    dense.push(pts[pts.length - 1]); pts = dense; }
  if (pts) { let len = 0; const cum = [0]; for (let i = 1; i < pts.length; i++) { len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); cum.push(len); }
    L._pts = pts; L._len = len; L._cum = cum; }
  if (L.d) { try { L._path = new Path2D(L.d); const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', L.d); L._len = p.getTotalLength(); } catch (e) { warn(`path ${L.id}: ${e}`); } }
}
function shapeProgress(L, t) {
  if (L.K.progress) return cl(kv(L.K.progress, t, 1));
  if (!L.draw) return 1; const t0 = fin(L.draw.t0, L.in);
  return ease(L.draw.ease || 'inOutSine', sg(t, t0, t0 + fin(L.draw.dur, 0.6)), fin(L.draw.dur, 0.6));
}
function tipAt(L, p) {                                           // point + direction at fraction p of the polyline
  const want = L._len * p, c = L._cum, P = L._pts; let i = 1; while (i < c.length - 1 && c[i] < want) i++;
  const a = P[i - 1], b = P[i], f = cl((want - c[i - 1]) / Math.max(1e-6, c[i] - c[i - 1]));
  return [mix(a[0], b[0], f), mix(a[1], b[1], f), Math.atan2(b[1] - a[1], b[0] - a[0])];
}
function drawShape(ctx, L, st, t) {
  const M = st.M, ox = -L.anchor[0] * L._w, oy = -L.anchor[1] * L._h, p = shapeProgress(L, t);
  ctx.setTransform(M[0], M[1], M[2], M[3], M[4] + M[0] * ox + M[2] * oy, M[5] + M[1] * ox + M[3] * oy);
  ctx.globalAlpha = st.op; if (p <= 0) return;
  if (L.kind === 'redact') { ctx.fillStyle = colStr(L.fill || '#0B0B0B'); ctx.fillRect(0, 0, L._w * p, L._h); return; }
  const path = () => { ctx.beginPath(); if (L._path) return L._path; const P = L._pts; ctx.moveTo(P[0][0], P[0][1]); for (let i = 1; i < P.length; i++) ctx.lineTo(P[i][0], P[i][1]); return null; };
  if (L.fill && (L.kind === 'rect' || L.kind === 'circle' || L.kind === 'path')) {
    ctx.globalAlpha = st.op * (L.draw ? cl(p * 1.5 - 0.5) : 1) * fin(L.fill_alpha, 1); ctx.fillStyle = colStr(L.fill);
    if (L.kind === 'rect' && L.radius) { roundRect(ctx, 0, 0, L._w, L._h, L.radius); ctx.fill(); }
    else { const pp = path(); pp ? ctx.fill(pp) : ctx.fill(); } }
  if (L.stroke) {
    ctx.globalAlpha = st.op; ctx.strokeStyle = colStr(L.stroke); ctx.lineWidth = fin(L.lw, 4); ctx.lineCap = L.cap || 'round'; ctx.lineJoin = 'round';
    if (L.marker) { ctx.globalCompositeOperation = 'multiply'; ctx.globalAlpha = st.op * 0.8; }
    const len = L._len || 1e5;
    if (L.dash) ctx.setLineDash(L.dash); else if (p < 1) ctx.setLineDash([len * p, len + 10]);
    if (L.kind === 'route' && L.dash && p < 1) { ctx.setLineDash(L.dash); }
    if (L.kind === 'route' && p < 1 && L._pts) {                    // a dashed route only up to its tip
      ctx.save(); ctx.beginPath(); const [tx, ty] = tipAt(L, p); const P = L._pts, c = L._cum; ctx.moveTo(P[0][0], P[0][1]);
      for (let i = 1; i < P.length && c[i] < L._len * p; i++) ctx.lineTo(P[i][0], P[i][1]); ctx.lineTo(tx, ty); ctx.stroke(); ctx.restore(); }
    else { const pp = path(); pp ? ctx.stroke(pp) : ctx.stroke(); }
    ctx.setLineDash([]); ctx.globalCompositeOperation = 'source-over';
    if ((L.kind === 'arrow' || L.kind === 'route') && L._pts && p > 0.02) {
      const [tx, ty, an] = tipAt(L, p), hs = fin(L.head, fin(L.lw, 4) * 4.5);
      ctx.save(); ctx.translate(tx, ty); ctx.rotate(an); ctx.fillStyle = colStr(L.stroke); ctx.globalAlpha = st.op;
      if (L.kind === 'arrow') { ctx.beginPath(); ctx.moveTo(hs * 0.35, 0); ctx.lineTo(-hs * 0.8, -hs * 0.62); ctx.lineTo(-hs * 0.8, hs * 0.62); ctx.closePath(); ctx.fill(); }
      else { ctx.beginPath(); ctx.arc(0, 0, fin(L.lw, 4) * 1.6, 0, TAU); ctx.fill(); }
      ctx.restore(); }
  }
}

// ── dots: tracking dots on a followed layer (face_scan_dots) ─────────────────────────────────────────────────────
// {kind:'dots', follow: layer id, pts: [[fx, fy], …] in the followed image's fractions, color, size (px), t0, per
// (stagger), life (s), pop}
function drawDots(ctx, L, st, t, cam) {
  const T = LBYID[L.follow]; if (!T) return; const ts = lstate(T, t, cam, _fs); if (!ts) return;
  const M = ts.M, ax = T.anchor[0] * T._w, ay = T.anchor[1] * T._h, sz = fin(L.size, 5);
  const t0 = fin(L.t0, L.in), per = fin(L.per, 1 / 30), life = fin(L.life, 0.4), glowS = radialSprite(L.color || '#3CFF7A', 0, 2);
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  (L.pts || []).forEach((p, i) => {
    const ti = t0 + i * per, age = t - ti; if (age < 0 || age > life + (L.pts.length - 1 - i) * per) return;
    const pop = age < 0.13 ? (age < 0.07 ? 1.3 * age / 0.07 : mix(1.3, 1, (age - 0.07) / 0.06)) : 1;
    const lx = p[0] * T._w - ax, ly = p[1] * T._h - ay, X = M[0] * lx + M[2] * ly + M[4], Y = M[1] * lx + M[3] * ly + M[5];
    const r = sz * pop, a = st.op * (1 - sg(t, t0 + life + (L.pts.length - 1) * per - 0.05, t0 + life + (L.pts.length - 1) * per + 0.05));
    ctx.globalCompositeOperation = 'lighter'; ctx.globalAlpha = a * 0.9; ctx.drawImage(glowS, X - r * 4, Y - r * 4, r * 8, r * 8);
    ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = a; ctx.fillStyle = colStr(L.color || '#3CFF7A');
    ctx.beginPath(); ctx.arc(X, Y, r * 0.55, 0, TAU); ctx.fill();
    ctx.strokeStyle = 'rgba(255,255,255,0.85)'; ctx.lineWidth = 1; ctx.stroke();
  });
}

// ── particles: leaves | dust | embers | snow | ash | sparks | paper | bokeh — deterministic f(t) ─────────────────────
// {kind:'particles', type, n, z: [z0, z1], speed: [min, max] world px/s, dir (deg, 90 = down; null = any), sway (px),
// hz: [min, max], spin: [min, max] rad/s, size: [min, max] screen px at rest, colors[] | color, alpha (×), area
// ('all' | 'edges' | 'bottom' | 'top'), blend, seed, dof (default on)}. The field wraps around the camera (it never runs
// empty); each particle has its own depth, so a dolly or a truck gives real parallax. A layer is split into depth
// bands (in front of / around / behind the focal plane) so leaves fall both in front of and behind the subject.
function leafSprite(color) {
  const c = mkCanvas(96, 64), x = ctx2(c), q = rgb(color);
  const g = x.createLinearGradient(0, 8, 0, 56); g.addColorStop(0, `rgb(${Math.min(255, q[0] + 40)},${Math.min(255, q[1] + 40)},${Math.min(255, q[2] + 30)})`); g.addColorStop(1, `rgb(${q[0] * 0.62 | 0},${q[1] * 0.62 | 0},${q[2] * 0.6 | 0})`);
  x.beginPath(); x.moveTo(8, 32); x.quadraticCurveTo(44, -4, 88, 30); x.quadraticCurveTo(46, 66, 8, 32); x.fillStyle = g; x.fill();
  x.strokeStyle = `rgba(${q[0] * 0.45 | 0},${q[1] * 0.45 | 0},${q[2] * 0.4 | 0},0.8)`; x.lineWidth = 2; x.beginPath(); x.moveTo(2, 33); x.quadraticCurveTo(46, 30, 86, 30); x.stroke();
  return c;
}
function flakeSprite(color, seed) {
  const c = mkCanvas(64, 64), x = ctx2(c), r = rng(seed); x.beginPath();
  for (let i = 0; i < 7; i++) { const a = i / 7 * TAU, d = 14 + r() * 16; i ? x.lineTo(32 + Math.cos(a) * d, 32 + Math.sin(a) * d) : x.moveTo(32 + Math.cos(a) * d, 32 + Math.sin(a) * d); }
  x.closePath(); x.fillStyle = color; x.fill(); return c;
}
function scrapSprite(color) {
  const c = mkCanvas(80, 56), x = ctx2(c); x.fillStyle = color; x.beginPath(); x.moveTo(6, 8); x.lineTo(74, 4); x.lineTo(70, 50); x.lineTo(10, 52); x.closePath(); x.fill();
  x.strokeStyle = 'rgba(0,0,0,0.18)'; x.lineWidth = 1.5; x.stroke(); x.fillStyle = 'rgba(40,40,40,0.25)'; for (let i = 0; i < 4; i++) x.fillRect(16, 16 + i * 8, 40 - i * 6, 2); return c;
}
function sparkSprite(color) {
  const c = mkCanvas(128, 16), x = ctx2(c), q = rgb(color), l = x.createLinearGradient(0, 0, 128, 0);
  l.addColorStop(0, `rgba(${q[0]},${q[1]},${q[2]},0)`); l.addColorStop(0.8, `rgba(${q[0]},${q[1]},${q[2]},0.9)`); l.addColorStop(1, 'rgba(255,255,255,1)');
  x.fillStyle = l; x.beginPath(); x.ellipse(64, 8, 64, 3.5, 0, 0, TAU); x.fill(); return c;
}
const PDEF = {
  leaves: { speed: [50, 110], dir: 96, sway: 46, hz: [0.3, 0.8], spin: [-2.0, 2.0], flip: true, size: [30, 58], colors: ['#D8A84A', '#B07A32', '#9DBF5A'], alpha: [0.85, 1], z: [0.5, 2.2], sprite: leafSprite },
  paper: { speed: [40, 90], dir: 95, sway: 50, hz: [0.25, 0.6], spin: [-2, 2], flip: true, size: [16, 36], colors: ['#EDE6D6', '#D9CFB8', '#F5F1E6'], alpha: [0.85, 1], z: [0.5, 2.2], sprite: scrapSprite },
  dust: { speed: [4, 16], dir: null, sway: 12, hz: [0.08, 0.25], spin: [0, 0], size: [2, 6], colors: ['#FFF2DC'], alpha: [0.2, 0.7], blend: 'screen', twinkle: true, z: [0.6, 2.5], sprite: c => radialSprite(c, 0, 1) },
  embers: { speed: [40, 110], dir: -94, sway: 26, hz: [0.4, 1.4], spin: [0, 0], size: [2.5, 7], colors: ['#FFB347', '#FF7A2A', '#FFD27A'], alpha: [0.5, 1], blend: 'lighter', flicker: true, z: [0.5, 2.5], sprite: c => radialSprite(c, 0, 2) },
  snow: { speed: [25, 60], dir: 92, sway: 28, hz: [0.15, 0.5], spin: [0, 0], size: [3, 9], colors: ['#FFFFFF'], alpha: [0.6, 0.95], blend: 'screen', z: [0.5, 2.5], sprite: c => radialSprite(c, 0, 1) },
  ash: { speed: [12, 35], dir: 84, sway: 30, hz: [0.15, 0.45], spin: [-1, 1], size: [3, 9], colors: ['#8A8580', '#5E5A56', '#B0AAA2'], alpha: [0.5, 0.9], z: [0.5, 2.5], sprite: (c, i) => flakeSprite(c, i) },
  sparks: { speed: [260, 620], dir: -70, spread: 40, sway: 0, hz: [1, 1], spin: [0, 0], size: [14, 34], colors: ['#FFC46B', '#FFE2A8'], alpha: [0.6, 1], blend: 'lighter', stretch: true, z: [0.6, 2], sprite: sparkSprite },
  bokeh: { speed: [5, 15], dir: null, sway: 10, hz: [0.04, 0.12], spin: [0, 0], size: [60, 180], colors: ['#FFC86B'], alpha: [0.55, 1], blend: 'lighter', pulse: true, z: [0.32, 0.42], dof: false, area: 'edges', sprite: c => radialSprite(c, 0.8, 1) },
};
const rangeOf = (v, d) => Array.isArray(v) ? [+v[0], +(v[1] == null ? v[0] : v[1])] : (v === undefined || v === null ? d : [+v, +v]);
function prepParticles(L) {
  const ty = PDEF[L.type] ? L.type : 'dust', D0 = PDEF[ty];
  const cfg = { speed: rangeOf(L.speed, D0.speed), size: rangeOf(L.size, D0.size), hz: rangeOf(L.hz, D0.hz), spin: rangeOf(L.spin, D0.spin),
    z: rangeOf(L.zr || L.depth, D0.z), alpha: rangeOf(L.alpha_range, D0.alpha), sway: fin(L.sway, D0.sway),
    dir: L.dir === undefined ? D0.dir : L.dir, spread: fin(L.spread, D0.spread || 0), colors: L.colors || (L.color ? (Array.isArray(L.color) ? L.color : [L.color]) : D0.colors),
    blend: L.blend || D0.blend || 'source-over', area: L.area || D0.area || 'all' };
  const seed = fin(L.seed, strHash(L.id) % 9973), n = Math.round(fin(L.n, 14)), dz = L.zrel === false ? 0 : camAt(cl(Math.max(0, L.in), 0, D)).d / FOC;
  cfg.z = [cfg.z[0] + dz, cfg.z[1] + dz];
  const tex = cfg.colors.map((c, i) => texFromCanvas(`part:${ty}:${c}:${i % 3}`, D0.sprite(c, i), false));
  const t0 = Math.max(0, L.in), t1 = Math.min(D, L.out), ns = Math.max(2, Math.ceil((t1 - t0) * 6));
  const cams = []; for (let i = 0; i <= ns; i++) cams.push(camAt(t0 + (t1 - t0) * i / ns));
  const P = [];
  for (let i = 0; i < n; i++) {
    const h = k => hash(i, k, seed), z = mix(cfg.z[0], cfg.z[1], h(1));
    let smin = 1e9, s0 = scaleAt(cams[0], z); for (const c of cams) smin = Math.min(smin, scaleAt(c, z));
    const sizeS = mix(cfg.size[0], cfg.size[1], h(2)), ws = sizeS / s0;
    const m = sizeS * 3 + 60, Px = (W + 2 * m) / smin, Py = (H + 2 * m) / smin;
    let u = h(3), v = h(4);
    if (cfg.area === 'edges') u = u < 0.5 ? u * 0.42 : 0.58 + (u - 0.5) * 0.84;
    if (cfg.area === 'bottom') v = 0.55 + v * 0.45; if (cfg.area === 'top') v = v * 0.45;
    const dir = (cfg.dir === null ? h(5) * 360 : cfg.dir + (h(5) - 0.5) * 2 * (cfg.spread || 18)) * DEG, sp = mix(cfg.speed[0], cfg.speed[1], h(6));
    P.push({ z, ws, Px, Py, x0: cams[0].x + (u - 0.5) * (W / s0) - Math.cos(dir) * sp * t0, y0: cams[0].y + (v - 0.5) * (H / s0) - Math.sin(dir) * sp * t0,
      vx: Math.cos(dir) * sp, vy: Math.sin(dir) * sp, dir,
      sway: cfg.sway * (0.5 + h(7)), hz: mix(cfg.hz[0], cfg.hz[1], h(8)), ph: h(9) * TAU, spin: mix(cfg.spin[0], cfg.spin[1], h(10)), r0: h(11) * TAU,
      fhz: 0.3 + h(12) * 0.9, a: mix(cfg.alpha[0], cfg.alpha[1], h(13)), tex: tex[Math.floor(h(14) * tex.length) % tex.length] });
  }
  P.sort((a, b) => b.z - a.z);
  L._P = P; L._cfg = cfg; L._ty = ty; L._D0 = D0;
  // pre-build the blur levels the depths will ask for (no first-use cost inside a frame)
  if (L.dof !== false && D0.dof !== false) for (const q of P) { const b = DOF.strength * Math.abs(q.z - DOF.focus) * fin(L.dof_k, 1) * Math.max(q.tex.bw, q.tex.bh) / Math.max(1, q.ws);
    for (const v of STD) if (v > 0 && v <= b * 1.6 + 2) level(q.tex, v); }
}
const wrapc = (v, p) => { const r = v % p; return (r < 0 ? r + p : r) - p / 2; };
function drawParticles(ctx, L, st, t, cam) {
  const P = (L._parent || L)._P, cfg = (L._parent || L)._cfg, D0 = (L._parent || L)._D0; if (!P) return;
  const band = L._band, useDof = L.dof !== false && D0.dof !== false;
  ctx.globalCompositeOperation = cfg.blend;
  for (const p of P) {
    if (band && (p.z < band[0] || p.z >= band[1])) continue;
    const s = scaleAt(cam, p.z), tt = t;
    const sw = p.sway * Math.sin(TAU * p.hz * tt + p.ph);
    const wx = p.x0 + p.vx * tt + sw * Math.cos(p.dir + Math.PI / 2), wy = p.y0 + p.vy * tt + sw * Math.sin(p.dir + Math.PI / 2) * 0.35;
    const rx = wrapc(wx - cam.x + p.Px / 2, p.Px), ry = wrapc(wy - cam.y + p.Py / 2, p.Py);
    const X = W / 2 + cam.sx + (cam.cr * rx - cam.sr * ry) * s, Y = H / 2 + cam.sy + (cam.sr * rx + cam.cr * ry) * s;
    const size = p.ws * s; if (X < -size * 2 || X > W + size * 2 || Y < -size * 2 || Y > H + size * 2) continue;
    let a = st.op * p.a;
    if (cfg.twinkle || D0.twinkle) a *= 0.55 + 0.45 * Math.sin(tt * (1.3 + p.fhz * 2) + p.ph);
    if (D0.flicker) a *= 0.65 + 0.35 * Math.sin(tt * 17 * p.fhz + p.ph * 3);
    if (D0.pulse) a *= 0.75 + 0.25 * Math.sin(tt * 0.9 * p.fhz + p.ph);
    if (a <= 0.004) continue;
    const tx = p.tex, k = size / Math.max(tx.bw, tx.bh);
    let rot = p.r0 + p.spin * tt, fx = 1;
    if (D0.flip) fx = Math.cos(TAU * p.fhz * 0.5 * tt + p.ph);
    if (D0.stretch) { rot = Math.atan2(p.vy, p.vx); fx = 1; }
    const cs = Math.cos(rot), sn = Math.sin(rot);
    ctx.setTransform(cs * k * fx, sn * k * fx, -sn * k, cs * k, X, Y);
    const blur = (st.blur + (useDof ? dofBlur(p.z, cam) * fin(L.dof_k, 1) : 0)) / Math.max(1e-3, k);
    drawTex(ctx, tx, blur, -tx.bw / 2, -tx.bh / 2, tx.bw, tx.bh, a);
  }
  ctx.globalCompositeOperation = 'source-over';
}

// ── procedural generators: GEN[name](p, pw, ph) → canvas (drawn once, then a texture like any image) ──────────────
// p = the layer (w, h in world px + the generator's own fields). Registered generators: bars, strip, document, globe_icon,
// paper (map: true = old map), tree (style 'tree' | 'trunk'), stamp, tape, gradient. Skills may add their own.
function noiseSpeck(x, w, h, n, col, a0, a1, seed, sz = 2) {
  const r = rng(seed); for (let i = 0; i < n; i++) { x.fillStyle = rgba(col, mix(a0, a1, r())); const s = sz * (0.5 + r()); x.fillRect(r() * w, r() * h, s, s); } }
GEN.gradient = (p, pw, ph) => {
  const c = mkCanvas(pw, ph), x = ctx2(c), cols = p.colors || ['#20242c', '#08090c'];
  const g = p.radial ? x.createRadialGradient(pw / 2, ph * 0.45, 0, pw / 2, ph * 0.45, Math.max(pw, ph) * 0.7) : x.createLinearGradient(0, 0, 0, ph);
  cols.forEach((col, i) => g.addColorStop(i / Math.max(1, cols.length - 1), col)); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  if (p.speck !== false) noiseSpeck(x, pw, ph, (pw * ph) / 900, '#ffffff', 0, 0.035, 11, 2);
  return c;
};
GEN.bars = (p, pw, ph) => {                                       // a prison cell door panel
  const c = mkCanvas(pw, ph), x = ctx2(c), R = pw / fin(p.w, 900), col = rgb(p.color || '#1C1A18'), hi = rgb(p.highlight || '#9A8566');
  const C = (q, k, a = 1) => `rgba(${q[0] * k | 0},${q[1] * k | 0},${q[2] * k | 0},${a})`, CH = (a) => `rgba(${hi[0]},${hi[1]},${hi[2]},${a})`;
  const n = Math.round(fin(p.bars, 6)), rail = 34 * R, bw = fin(p.bar_w, 26) * R;
  const crosses = p.cross || [0.05, 0.36, 0.64, 0.95];
  const bar = (X, Y, w, h, vertical) => {
    const g = vertical ? x.createLinearGradient(X, 0, X + w, 0) : x.createLinearGradient(0, Y, 0, Y + h);
    g.addColorStop(0, C(col, 0.55)); g.addColorStop(0.32, CH(0.9)); g.addColorStop(0.5, C(col, 1.6)); g.addColorStop(0.85, C(col, 0.7)); g.addColorStop(1, C(col, 0.4));
    x.fillStyle = g; x.fillRect(X, Y, w, h); };
  // rails (left/right) and the bars behind the crossbars
  for (let i = 0; i < n; i++) { const X = rail + (pw - 2 * rail - bw) * (i + 0.5) / n; bar(X, 0, bw, ph, true); }
  bar(0, 0, rail, ph, true); bar(pw - rail, 0, rail, ph, true);
  for (const f of crosses) { const Y = f * ph - 22 * R; bar(0, Y, pw, 44 * R, false);
    x.fillStyle = C(col, 0.35); for (let i = 0; i <= n; i++) { const X = rail * 0.5 + (pw - rail) * i / n; x.beginPath(); x.arc(X, Y + 22 * R, 5 * R, 0, TAU); x.fill();
      x.fillStyle = CH(0.5); x.beginPath(); x.arc(X - 1.5 * R, Y + 20.5 * R, 2 * R, 0, TAU); x.fill(); x.fillStyle = C(col, 0.35); } }
  if (p.lock !== false) {                                          // the lock box on the latch side
    const lw = pw * 0.36, lh = ph * 0.17, LX = p.lock === 'left' ? rail * 0.6 : pw - lw - rail * 0.6, LY = ph * 0.5 - lh / 2;
    const g = x.createLinearGradient(LX, LY, LX + lw, LY + lh); g.addColorStop(0, C(col, 1.9)); g.addColorStop(0.5, C(col, 1.1)); g.addColorStop(1, C(col, 0.5));
    x.fillStyle = g; x.fillRect(LX, LY, lw, lh); x.strokeStyle = CH(0.55); x.lineWidth = 3 * R; x.strokeRect(LX + 6 * R, LY + 6 * R, lw - 12 * R, lh - 12 * R);
    x.fillStyle = 'rgba(0,0,0,0.85)'; x.beginPath(); x.arc(LX + lw * 0.5, LY + lh * 0.42, 9 * R, 0, TAU); x.fill(); x.fillRect(LX + lw * 0.5 - 4 * R, LY + lh * 0.42, 8 * R, 26 * R);
  }
  x.globalCompositeOperation = 'source-atop';                     // grit + rust on the iron only
  noiseSpeck(x, pw, ph, (pw * ph) / 260, '#000000', 0.05, 0.25, 7, 2 * R);
  noiseSpeck(x, pw, ph, (pw * ph) / 900, '#7a4a2a', 0.04, 0.18, 8, 3 * R);
  x.globalCompositeOperation = 'source-over';
  return c;
};
GEN.strip = (p, pw, ph) => {                                      // a paper strip: charge line + seal
  const c = mkCanvas(pw, ph), x = ctx2(c), w = fin(p.w, 600), R = pw / w, h = ph / R, r = rng(p.seed || p.text || 'strip');
  const paper = p.paper || '#ECEBE6', ink = p.ink || '#1A1A1A', acc = p.accent || '#B11';
  const g = x.createLinearGradient(0, 0, 0, ph); g.addColorStop(0, paper); g.addColorStop(1, colStr(mixCol(paper, '#9a968c', 0.12)));
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  noiseSpeck(x, pw, ph, (pw * ph) / 140, '#6b675e', 0.02, 0.08, 3, 1.5 * R);
  x.scale(R, R);
  const sealSide = p.seal === true ? (r() < 0.5 ? 'right' : 'left') : p.seal;
  const sx = sealSide === 'left' ? h * 0.62 : w - h * 0.62, tx = sealSide === 'left' ? h * 1.3 : h * 0.4;
  if (sealSide) { x.save(); x.translate(sx, h / 2); const rr = h * 0.36;
    x.strokeStyle = 'rgba(40,40,60,0.75)'; x.lineWidth = 1.4; x.beginPath(); x.arc(0, 0, rr, 0, TAU); x.stroke(); x.beginPath(); x.arc(0, 0, rr * 0.78, 0, TAU); x.stroke();
    x.fillStyle = 'rgba(40,40,60,0.6)'; for (let i = 0; i < 24; i++) { const a = i / 24 * TAU; x.fillRect(Math.cos(a) * rr * 0.89 - 0.6, Math.sin(a) * rr * 0.89 - 0.6, 1.2, 1.2); }
    x.beginPath(); x.moveTo(0, -rr * 0.5); for (let i = 1; i < 10; i++) { const a = -Math.PI / 2 + i / 10 * TAU, d = i % 2 ? rr * 0.22 : rr * 0.5; x.lineTo(Math.cos(a) * d, Math.sin(a) * d); } x.closePath(); x.fill();
    x.restore(); }
  const fs = fin(p.font_size, h * 0.34);
  x.fillStyle = ink; x.font = `${p.weight || 700} ${fs}px "${p.font || 'EB Garamond'}", Georgia, serif`; x.letterSpacing = `${fs * 0.12}px`; x.textBaseline = 'middle';
  const txt = String(p.text || 'DEFAMATION').toUpperCase(), maxw = w - tx - (sealSide === 'right' ? h * 1.3 : h * 0.4);
  const tw = Math.min(maxw, x.measureText(txt).width), cx = p.align === 'left' ? tx : tx + (maxw - tw) / 2;
  x.fillText(txt, cx, h * 0.42, maxw);
  x.fillStyle = acc; x.fillRect(cx, h * 0.66, Math.min(tw, maxw) * 0.55, Math.max(1, h * 0.025));
  x.fillStyle = 'rgba(30,30,40,0.35)';                              // illegible small print
  for (let i = 0; i < 3; i++) x.fillRect(cx + (i ? 0 : tw * 0.6), h * (0.74 + i * 0.07), (tw * (0.3 + r() * 0.5)) * (i ? 1 : 0.4), Math.max(0.8, h * 0.018));
  x.fillStyle = 'rgba(30,60,140,0.45)'; x.fillRect(tx, h * 0.12, w * 0.12, Math.max(0.8, h * 0.02));
  return c;
};
GEN.document = (p, pw, ph) => {                                   // certificate / dossier page from fields
  const c = mkCanvas(pw, ph), x = ctx2(c), w = fin(p.w, 600), R = pw / w, h = ph / R, r = rng(p.seed || p.name || 'doc');
  const paper = p.paper || '#F3ECD8', ink = p.ink || '#26302A', acc = p.accent || '#2F6B4F';
  const g = x.createRadialGradient(pw / 2, ph / 2, 0, pw / 2, ph / 2, Math.max(pw, ph) * 0.7);
  g.addColorStop(0, paper); g.addColorStop(1, colStr(mixCol(paper, '#a89a78', 0.3))); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  noiseSpeck(x, pw, ph, (pw * ph) / 120, '#7a6a48', 0.02, 0.07, 5, 1.6 * R);
  x.scale(R, R);
  const m = w * 0.045;                                             // ornate border: double rule + guilloche band + corners
  x.strokeStyle = colStr(acc, 0.9); x.lineWidth = w * 0.006; x.strokeRect(m, m, w - 2 * m, h - 2 * m);
  x.lineWidth = w * 0.002; x.strokeRect(m * 1.7, m * 1.7, w - 3.4 * m, h - 3.4 * m);
  x.strokeStyle = colStr(acc, 0.45); x.lineWidth = w * 0.0015;
  const band = (x0, y0, x1, y1) => { const L2 = Math.hypot(x1 - x0, y1 - y0), n = Math.floor(L2 / (w * 0.018));
    for (let i = 0; i < n; i++) { const f = i / n, X = mix(x0, x1, f), Y = mix(y0, y1, f); x.beginPath(); x.arc(X, Y, w * 0.012, 0, TAU); x.stroke(); } };
  band(m * 1.35, m * 1.35, w - m * 1.35, m * 1.35); band(m * 1.35, h - m * 1.35, w - m * 1.35, h - m * 1.35);
  band(m * 1.35, m * 1.35, m * 1.35, h - m * 1.35); band(w - m * 1.35, m * 1.35, w - m * 1.35, h - m * 1.35);
  x.textAlign = 'center'; x.textBaseline = 'alphabetic'; x.fillStyle = ink;
  const title = String(p.title || 'CERTIFICATE OF BIRTH').toUpperCase();
  x.font = `700 ${w * 0.052}px "EB Garamond", Georgia, serif`; x.letterSpacing = `${w * 0.006}px`; x.fillText(title, w / 2, h * 0.17);
  x.font = `500 ${w * 0.024}px "EB Garamond", Georgia, serif`; x.letterSpacing = `${w * 0.004}px`;
  x.fillStyle = colStr(ink, 0.75); x.fillText(String(p.subtitle || 'DEPARTMENT OF HEALTH · VITAL RECORDS').toUpperCase(), w / 2, h * 0.225);
  x.letterSpacing = '0px'; x.fillStyle = ink; x.font = `600 ${w * 0.072}px "EB Garamond", Georgia, serif`;
  x.fillText(String(p.name || 'Name Surname'), w / 2, h * 0.36);
  x.strokeStyle = colStr(ink, 0.35); x.lineWidth = w * 0.0018; x.beginPath(); x.moveTo(w * 0.2, h * 0.38); x.lineTo(w * 0.8, h * 0.38); x.stroke();
  const fields = p.fields || [['Date of birth', p.date || '1 December 1986'], ['Place', p.place || 'Washington, D.C.'], ['Sex', p.sex || 'Male'], ['Registered', p.registered || '4 December 1986']];
  x.textAlign = 'left'; fields.slice(0, 6).forEach(([k, v], i) => { const col = i % 2, row = Math.floor(i / 2), X = w * (0.14 + col * 0.38), Y = h * (0.5 + row * 0.1);
    x.font = `500 ${w * 0.022}px "EB Garamond", Georgia, serif`; x.fillStyle = colStr(ink, 0.6); x.fillText(String(k).toUpperCase(), X, Y);
    x.font = `600 ${w * 0.032}px "EB Garamond", Georgia, serif`; x.fillStyle = ink; x.fillText(String(v), X, Y + h * 0.045);
    x.strokeStyle = colStr(ink, 0.25); x.beginPath(); x.moveTo(X, Y + h * 0.055); x.lineTo(X + w * 0.32, Y + h * 0.055); x.stroke(); });
  x.save(); x.translate(w * 0.2, h * 0.82); const sr = w * 0.075;            // the seal: a rosette
  x.fillStyle = colStr(acc, 0.85); x.beginPath(); for (let i = 0; i <= 48; i++) { const a = i / 48 * TAU, d = sr * (i % 2 ? 0.86 : 1); i ? x.lineTo(Math.cos(a) * d, Math.sin(a) * d) : x.moveTo(Math.cos(a) * d, Math.sin(a) * d); } x.fill();
  x.strokeStyle = 'rgba(255,255,240,0.7)'; x.lineWidth = w * 0.002; x.beginPath(); x.arc(0, 0, sr * 0.7, 0, TAU); x.stroke(); x.beginPath(); x.arc(0, 0, sr * 0.5, 0, TAU); x.stroke();
  x.restore();
  x.strokeStyle = colStr('#1b2a4a', 0.8); x.lineWidth = w * 0.003; x.beginPath();   // a signature
  let sx0 = w * 0.6, sy0 = h * 0.83; x.moveTo(sx0, sy0); for (let i = 0; i < 7; i++) { x.bezierCurveTo(sx0 + w * 0.02, sy0 - h * (0.03 + r() * 0.04), sx0 + w * 0.035, sy0 + h * 0.03, sx0 + w * 0.045, sy0 - h * 0.005); sx0 += w * 0.032; } x.stroke();
  x.strokeStyle = colStr(ink, 0.4); x.lineWidth = w * 0.0015; x.beginPath(); x.moveTo(w * 0.56, h * 0.86); x.lineTo(w * 0.86, h * 0.86); x.stroke();
  x.globalAlpha = 0.08; x.fillStyle = '#000'; x.fillRect(0, h * 0.495, w, h * 0.008);                         // a fold
  return c;
};
GEN.globe_icon = (p, pw, ph) => {
  const c = mkCanvas(pw, ph), x = ctx2(c), r = Math.min(pw, ph) / 2 * 0.94, cx = pw / 2, cy = ph / 2, rr = rng(p.seed || 'globe');
  const g = x.createRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.1, cx, cy, r); g.addColorStop(0, p.sea2 || '#4fa3d9'); g.addColorStop(1, p.sea || '#123a6b');
  x.save(); x.beginPath(); x.arc(cx, cy, r, 0, TAU); x.fillStyle = g; x.fill(); x.clip();
  x.fillStyle = p.land || '#5c9a4a';
  for (let i = 0; i < 9; i++) { const X = cx + (rr() - 0.5) * r * 1.6, Y = cy + (rr() - 0.5) * r * 1.4; x.beginPath();
    for (let k = 0; k < 9; k++) { const a = k / 9 * TAU, d = r * (0.12 + rr() * 0.22); k ? x.lineTo(X + Math.cos(a) * d, Y + Math.sin(a) * d * 0.8) : x.moveTo(X + Math.cos(a) * d, Y + Math.sin(a) * d * 0.8); } x.fill(); }
  x.strokeStyle = 'rgba(255,255,255,0.35)'; x.lineWidth = Math.max(1, r * 0.02);
  for (let k = -2; k <= 2; k++) { x.beginPath(); x.ellipse(cx, cy, Math.abs(r * Math.cos(k * 0.6)), r, 0, 0, TAU); x.stroke(); x.beginPath(); x.ellipse(cx, cy + k * r * 0.38, r * Math.sqrt(Math.max(0, 1 - (k * 0.38) ** 2)), r * 0.08, 0, 0, TAU); x.stroke(); }
  const hl = x.createRadialGradient(cx - r * 0.4, cy - r * 0.45, 0, cx - r * 0.4, cy - r * 0.45, r * 0.9); hl.addColorStop(0, 'rgba(255,255,255,0.45)'); hl.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = hl; x.fillRect(0, 0, pw, ph); x.restore();
  return c;
};
GEN.paper = (p, pw, ph) => {                                      // paper texture; map: true → an old map sheet
  const c = mkCanvas(pw, ph), x = ctx2(c), R = pw / fin(p.w, 1920), rr = rng(p.seed || 'paper'), base = p.color || '#DCCFAE';
  x.fillStyle = base; x.fillRect(0, 0, pw, ph);
  for (let i = 0; i < 14; i++) { const X = rr() * pw, Y = rr() * ph, rad = (120 + rr() * 420) * R, g = x.createRadialGradient(X, Y, 0, X, Y, rad);
    g.addColorStop(0, rgba(rr() < 0.5 ? '#8a7448' : '#f4ead2', 0.12 + rr() * 0.1)); g.addColorStop(1, rgba('#8a7448', 0)); x.fillStyle = g; x.fillRect(X - rad, Y - rad, rad * 2, rad * 2); }
  noiseSpeck(x, pw, ph, (pw * ph) / 60, '#5a4a30', 0.02, 0.08, 9, 1.4 * R);
  x.strokeStyle = 'rgba(90,70,40,0.07)'; x.lineWidth = 1 * R;
  for (let i = 0; i < 220; i++) { const X = rr() * pw, Y = rr() * ph, a = rr() * TAU, l = (10 + rr() * 40) * R; x.beginPath(); x.moveTo(X, Y); x.lineTo(X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke(); }
  if (p.map) {
    x.strokeStyle = 'rgba(120,80,60,0.28)'; x.lineWidth = 1.2 * R;
    for (let gx = 0; gx < pw; gx += 240 * R) { x.beginPath(); x.moveTo(gx, 0); x.lineTo(gx, ph); x.stroke(); }
    for (let gy = 0; gy < ph; gy += 240 * R) { x.beginPath(); x.moveTo(0, gy); x.lineTo(pw, gy); x.stroke(); }
    x.strokeStyle = 'rgba(70,60,50,0.5)'; x.lineWidth = 2.2 * R;
    for (let k = 0; k < 5; k++) { let X = rr() * pw, Y = rr() * ph, a = rr() * TAU; x.beginPath(); x.moveTo(X, Y);
      for (let i = 0; i < 160; i++) { a += (rr() - 0.5) * 0.9; X += Math.cos(a) * 14 * R; Y += Math.sin(a) * 14 * R; x.lineTo(X, Y); } x.stroke(); }
    x.strokeStyle = 'rgba(160,40,40,0.35)'; x.setLineDash([10 * R, 8 * R]); x.lineWidth = 3 * R;
    for (let k = 0; k < 3; k++) { x.beginPath(); x.moveTo(rr() * pw, rr() * ph); x.quadraticCurveTo(rr() * pw, rr() * ph, rr() * pw, rr() * ph); x.stroke(); }
    x.setLineDash([]); x.fillStyle = 'rgba(60,40,30,0.55)'; x.font = `italic 500 ${26 * R}px "EB Garamond", Georgia, serif`;
    for (let k = 0; k < 14; k++) x.fillText(['North Sea', 'Channel', 'Atlantic', 'Ridge', 'Harbour', 'Bay', 'Plains', 'Forest'][k % 8], rr() * pw, rr() * ph);
  }
  if (p.folds !== false) { x.lineWidth = 2 * R;
    for (const f of [0.33, 0.66]) { x.strokeStyle = 'rgba(255,250,235,0.35)'; x.beginPath(); x.moveTo(pw * f, 0); x.lineTo(pw * f, ph); x.stroke();
      x.strokeStyle = 'rgba(60,45,25,0.18)'; x.beginPath(); x.moveTo(pw * f + 3 * R, 0); x.lineTo(pw * f + 3 * R, ph); x.stroke(); }
    x.strokeStyle = 'rgba(60,45,25,0.15)'; x.beginPath(); x.moveTo(0, ph / 2); x.lineTo(pw, ph / 2); x.stroke(); }
  const v = x.createRadialGradient(pw / 2, ph / 2, Math.min(pw, ph) * 0.3, pw / 2, ph / 2, Math.max(pw, ph) * 0.75);
  v.addColorStop(0, 'rgba(60,40,20,0)'); v.addColorStop(1, 'rgba(60,40,20,0.35)'); x.fillStyle = v; x.fillRect(0, 0, pw, ph);
  return c;
};
GEN.tree = (p, pw, ph) => {                                       // a gnarled tree / a wide trunk (foreground occluder)
  const c = mkCanvas(pw, ph), x = ctx2(c), w = fin(p.w, 900), R = pw / w, h = ph / R, rr = rng(p.seed || 'tree');
  const trunk = p.style === 'trunk', bark = rgb(p.bark || '#2C2533'), bark2 = rgb(p.bark2 || '#6E5F7C');
  const maxD = trunk ? 4 : fin(p.depth, 6), segs = [], tips = [];
  const branch = (X, Y, ang, len, wid, d) => {
    const X2 = X + Math.cos(ang) * len, Y2 = Y + Math.sin(ang) * len;
    segs.push({ X, Y, X2, Y2, ang, len, w0: wid, w1: wid * 0.68, d, k1: (rr() - 0.5) * 0.5, k2: (rr() - 0.5) * 0.5, ph: rr() * 9 });
    if (d >= maxD || wid < 3) { tips.push([X2, Y2, d, ang]); return; }
    const kids = d < 1 ? 2 : (rr() < 0.4 ? 3 : 2);
    for (let k = 0; k < kids; k++) {
      const sp = (0.3 + rr() * 0.55) * (k % 2 ? 1 : -1) * (k === 2 ? 0.25 : 1);
      branch(X2, Y2, ang + sp + (rr() - 0.5) * 0.3 + fin(p.lean, 0) * 0.12, len * (0.62 + rr() * 0.2), wid * (0.56 + rr() * 0.12), d + 1);
    }
    if (d >= 2) tips.push([X2, Y2, d, ang]);
  };
  const rootX = w * fin(p.root_x, 0.5);
  branch(rootX, h + 30, -Math.PI / 2 + fin(p.lean, 0.08), h * (trunk ? 0.58 : 0.36), w * fin(p.trunk_w, trunk ? 0.36 : 0.14), 0);
  segs.sort((a, b) => a.d - b.d);
  // fit the grown tree into the canvas: keep the root at the bottom, shrink (never grow) so no branch or leaf is cut
  const lr = fin(p.leaves, 0) > 0 ? 110 : 60; let bx0 = 1e9, bx1 = -1e9, by0 = 1e9;
  for (const q of segs) { for (const [X, Y] of [[q.X, q.Y], [q.X2, q.Y2]]) { bx0 = Math.min(bx0, X - q.w0 - lr); bx1 = Math.max(bx1, X + q.w0 + lr); by0 = Math.min(by0, Y - q.w0 - lr); } }
  const fitk = Math.min(1, w / Math.max(1, bx1 - bx0), (h + 30) / Math.max(1, h + 30 - by0));
  const cx0 = (bx0 + bx1) / 2;
  x.setTransform(R * fitk, 0, 0, R * fitk, R * (w / 2 - cx0 * fitk), R * ((h + 30) * (1 - fitk)));
  const N = 14;
  for (const s of segs) {
    const Lp = [], Rp = [], mid = [];
    const nx0 = -Math.sin(s.ang), ny0 = Math.cos(s.ang);
    for (let i = 0; i <= N; i++) { const u = i / N;
      const bend = Math.sin(u * Math.PI) * s.k1 * s.len * 0.25 + Math.sin(u * Math.PI * 2) * s.k2 * s.len * 0.08;
      const px = mix(s.X, s.X2, u) + nx0 * bend, py = mix(s.Y, s.Y2, u) + ny0 * bend;
      const wd = mix(s.w0, s.w1, u) / 2 * (1 + 0.12 * Math.sin(u * 11 + s.ph) + 0.06 * Math.sin(u * 29 + s.ph * 2));
      mid.push([px, py]); Lp.push([px + nx0 * wd, py + ny0 * wd]); Rp.push([px - nx0 * wd, py - ny0 * wd]); }
    if (s.d === 0) { Lp[0][0] -= s.w0 * 0.45; Rp[0][0] += s.w0 * 0.45; Lp[1][0] -= s.w0 * 0.15; Rp[1][0] += s.w0 * 0.15; }   // root flare
    x.beginPath(); Lp.forEach((q, i) => i ? x.lineTo(q[0], q[1]) : x.moveTo(q[0], q[1])); for (let i = Rp.length - 1; i >= 0; i--) x.lineTo(Rp[i][0], Rp[i][1]); x.closePath();
    const mx = (s.X + s.X2) / 2, my = (s.Y + s.Y2) / 2, g = x.createLinearGradient(mx + nx0 * s.w0 / 2, my + ny0 * s.w0 / 2, mx - nx0 * s.w0 / 2, my - ny0 * s.w0 / 2);
    g.addColorStop(0, colStr(bark2)); g.addColorStop(0.28, colStr(mixCol(bark2, bark, 0.45))); g.addColorStop(0.7, colStr(bark)); g.addColorStop(1, colStr(mixCol(bark, '#000000', 0.55)));
    x.fillStyle = g; x.fill();
    if (s.w0 > 10) {                                                 // bark: dark furrows + lit ridges along the branch
      x.save(); x.clip();
      const nf = Math.min(16, Math.ceil(s.w0 / 7));
      for (let k = 0; k < nf; k++) { const off = (rr() - 0.5) * 0.95, dark = rr() < 0.65;
        x.strokeStyle = dark ? colStr(mixCol(bark, '#000000', 0.6), 0.55) : colStr(mixCol(bark2, '#ffffff', 0.15), 0.35);
        x.lineWidth = Math.max(0.8, s.w0 * (dark ? 0.035 : 0.02)); x.beginPath();
        const a0 = Math.floor(rr() * N * 0.5), a1 = Math.min(N, a0 + 3 + Math.floor(rr() * N));
        for (let i = a0; i <= a1; i++) { const q = Lp[i], r2 = Rp[i], f = 0.5 + off + Math.sin(i * 0.9 + k) * 0.04; const X = mix(q[0], r2[0], f), Y = mix(q[1], r2[1], f);
          i > a0 ? x.lineTo(X, Y) : x.moveTo(X, Y); } x.stroke(); }
      for (let k = 0; k < s.w0 * 1.2; k++) { const i = Math.floor(rr() * N), f = rr(), q = Lp[i], r2 = Rp[i];
        x.fillStyle = colStr(mixCol(bark, '#000000', 0.5), 0.35); x.fillRect(mix(q[0], r2[0], f), mix(q[1], r2[1], f), 1 + rr() * s.w0 * 0.08, 1 + rr() * s.w0 * 0.12); }
      x.restore();
    }
  }
  x.lineCap = 'round';                                               // twigs
  for (const [X, Y, d, ang] of tips) { if (d < 2) continue; const n = 2 + Math.floor(rr() * 3);
    for (let k = 0; k < n; k++) { const a = ang + (rr() - 0.5) * 1.6, l = 18 + rr() * 50; x.strokeStyle = colStr(mixCol(bark, bark2, 0.3), 0.9); x.lineWidth = 1.2 + rr() * 1.6;
      x.beginPath(); x.moveTo(X, Y); x.quadraticCurveTo(X + Math.cos(a) * l * 0.5 + (rr() - 0.5) * 10, Y + Math.sin(a) * l * 0.5, X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke(); } }
  const dens = fin(p.leaves, 0);
  if (dens > 0) { const pal = (p.leaf_colors || ['#4F7F32', '#6E9B3E', '#8DB654', '#355E24']).map(rgb);
    for (const [X, Y] of tips) { if (rr() > dens) continue; const n = 12 + Math.floor(rr() * 22 * dens), rad = 30 + rr() * 70;
      for (let i = 0; i < n; i++) { const a = rr() * TAU, dd = Math.sqrt(rr()) * rad, q = pal[Math.floor(rr() * pal.length)], lit = (Math.cos(a + 2.3) * 0.5 + 0.5) * 0.35;
        x.save(); x.translate(X + Math.cos(a) * dd, Y + Math.sin(a) * dd * 0.8); x.rotate(rr() * TAU);
        x.fillStyle = colStr(mixCol(q, '#E8F0B0', lit), 0.94); x.beginPath(); x.moveTo(-11, 0); x.quadraticCurveTo(0, -7 - rr() * 3, 11, 0); x.quadraticCurveTo(0, 7 + rr() * 3, -11, 0); x.fill();
        x.strokeStyle = colStr(mixCol(q, '#000000', 0.4), 0.5); x.lineWidth = 0.8; x.beginPath(); x.moveTo(-10, 0); x.lineTo(10, 0); x.stroke(); x.restore(); } } }
  return c;
};
GEN.stamp = (p, pw, ph) => {
  const c = mkCanvas(pw, ph), x = ctx2(c), w = fin(p.w, 420), R = pw / w, h = ph / R, col = p.color || '#B3261E', rr = rng(p.text || 'stamp');
  x.scale(R, R); x.strokeStyle = col; x.fillStyle = col;
  x.lineWidth = h * 0.06; roundRect(x, h * 0.06, h * 0.06, w - h * 0.12, h * 0.88, h * 0.1); x.stroke();
  x.lineWidth = h * 0.02; roundRect(x, h * 0.14, h * 0.14, w - h * 0.28, h * 0.72, h * 0.06); x.stroke();
  x.font = `700 ${h * 0.42}px "${p.font || 'Courier Prime'}", "Courier New", monospace`; x.textAlign = 'center'; x.textBaseline = 'middle'; x.letterSpacing = `${h * 0.04}px`;
  x.fillText(String(p.text || 'CLASSIFIED').toUpperCase(), w / 2, h * 0.53, w - h * 0.45);
  x.globalCompositeOperation = 'destination-out';                   // worn ink
  for (let i = 0; i < (w * h) / 60; i++) { x.globalAlpha = 0.3 + rr() * 0.7; x.fillRect(rr() * w, rr() * h, 1 + rr() * 3, 1 + rr() * 2); }
  x.globalAlpha = 1; x.globalCompositeOperation = 'source-over';
  return c;
};
GEN.tape = (p, pw, ph) => {
  const c = mkCanvas(pw, ph), x = ctx2(c), n = 9; x.fillStyle = rgba(p.color || '#E9DFC2', fin(p.alpha, 0.82)); x.beginPath();
  for (let i = 0; i <= n; i++) x.lineTo(i % 2 ? pw * 0.03 : 0, ph * i / n); for (let i = n; i >= 0; i--) x.lineTo(pw - (i % 2 ? pw * 0.03 : 0), ph * i / n);
  x.closePath(); x.fill(); noiseSpeck(x, pw, ph, (pw * ph) / 300, '#ffffff', 0.02, 0.1, 4, 2); return c;
};

// ── per-frame layer state ────────────────────────────────────────────────────────────────────────────────────────
// lstate(L, t, cam) → {op, z, M (screen matrix of the layer's anchor), k (world→screen), blur (screen px), filter,
// glowA, shadowA} or null when the layer is not on screen at t. A pure function of t.
let DOF = { focus: 1, strength: 10, max: 32 }, DOFK = null, OPMUL = 1;
const _pp = {}, _fs = { M: [0, 0, 0, 0, 0, 0] };
const dofBlur = (z, cam) => Math.min(DOF.max, DOF.strength * Math.abs(z - (cam ? cam.d / FOC : 0) - DOF.focus));
const dofOn = L => L.dof === true || (L.dof !== false && L.dof === undefined && (IMAGEY.has(L.kind)));
function filterOf(L, t) {
  const K = L.K, fl = L.filter || {}, g = f => K[f] ? kv(K[f], t, KDEF[f]) : (fl[f] !== undefined ? +fl[f] : KDEF[f]);
  const b = g('bright'), s = g('sat'), c = g('contrast'), h = g('hue'), sp = g('sepia'), gr = g('gray');
  let f = '';
  if (Math.abs(b - 1) > 0.004) f += `brightness(${b.toFixed(3)}) `; if (Math.abs(c - 1) > 0.004) f += `contrast(${c.toFixed(3)}) `;
  if (Math.abs(s - 1) > 0.004) f += `saturate(${s.toFixed(3)}) `; if (sp > 0.004) f += `sepia(${sp.toFixed(3)}) `;
  if (gr > 0.004) f += `grayscale(${gr.toFixed(3)}) `; if (Math.abs(h) > 0.2) f += `hue-rotate(${h.toFixed(1)}deg)`;
  return f.trim();
}
function lstate(L, t, cam, o) {
  if (!NOCULL && (t < L.in - 1e-6 || (S.out_exclusive ? t >= L.out - 1e-9 : t > L.out + 1e-6))) return null;
  let env = 1;
  if (L.fade_in > 0) env *= ease(L.fade_ease || 'smooth', (t - L.in) / L.fade_in);
  if (L.fade_out > 0 && isFinite(L.out)) env *= ease(L.fade_ease || 'smooth', (L.out - t) / L.fade_out);
  const K = L.K || {};
  const op = L.op * env * (K.op ? kv(K.op, t, 1) : 1);
  if (op <= 0.002 && !NOCULL) return null;
  o = o || L._st || (L._st = { M: [0, 0, 0, 0, 0, 0] });
  o.op = op;
  const z = K.z ? kv(K.z, t, L.z) : L.z;
  let X = (K.x ? kv(K.x, t, L.X) : L.X) + (K.dx ? kv(K.dx, t, 0) : 0);
  let Y = (K.y ? kv(K.y, t, L.Y) : L.Y) + (K.dy ? kv(K.dy, t, 0) : 0);
  let rot = L.rot + (K.rot ? kv(K.rot, t, 0) : 0);
  const sc = L.scale * (K.scale ? kv(K.scale, t, 1) : 1);
  if (L.wobble) { const wb = L.wobble, ph = fin(wb.ph, 0), hz = fin(wb.hz, 0.3);
    X += fin(wb.x, 0) * Math.cos(TAU * hz * 0.71 * t + ph * 1.3); Y += fin(wb.y, 0) * Math.sin(TAU * hz * t + ph);
    rot += fin(wb.rot, 0) * Math.sin(TAU * hz * 0.83 * t + ph + 1); }
  const shx = K.shx ? kv(K.shx, t, L.shift[0]) : L.shift[0], shy = K.shy ? kv(K.shy, t, L.shift[1]) : L.shift[1];
  let px, py, s;
  if (L.space === 'screen') { px = X + shx; py = Y + shy; s = 1; }
  else { project(cam, X, Y, z, _pp); px = _pp.x + shx; py = _pp.y + shy; s = _pp.s; rot += cam.rot; }
  const k = s * sc, r = rot * DEG, c = Math.cos(r) * k, sn = Math.sin(r) * k, M = o.M;
  M[0] = c; M[1] = sn; M[2] = -sn; M[3] = c; M[4] = px; M[5] = py;
  if (L.flip) { M[0] = -M[0]; M[1] = -M[1]; }
  o.z = z; o.k = k; o.s = s;
  o.blur = L.blur + (K.blur ? kv(K.blur, t, 0) : 0) + (dofOn(L) && L.space !== 'screen' ? dofBlur(z, cam) * fin(L.dof_k, 1) : 0);
  o.glowA = K.glow_a ? kv(K.glow_a, t, 1) : 1; o.shadowA = K.shadow_a ? kv(K.shadow_a, t, 1) : 1;
  o.filter = L.hasFilter ? filterOf(L, t) : '';
  return o;
}

// ── masks: wipe (feathered, glowing edge) | iris | rect | alpha ; invert ───────────────────────────────────────────
// wipe {dir: up|down|left|right|angle (deg of travel), t0, dur, ease, feather, from, to (px along the axis), edge:
// {px, color, alpha, glow}} reveals the layer behind a travelling edge (up = the new world rises from the bottom).
// iris {cx, cy, r (fractions of the frame; keys), feather}, rect {x, y, w, h (fractions; keys)}, alpha {src, luma}.
const DIRV = { up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0] };
const _wf = { M: [0, 0, 0, 0, 0, 0] }, _wc = {};
function wipeGeom(m, t) {
  const dur = fin(m.dur, 0.4), t0 = fin(m.t0, 0), p = ease(m.ease || 'smooth', sg(t, t0, t0 + dur), dur);
  const u = DIRV[m.dir] || [Math.cos(fin(m.angle, -90) * DEG), Math.sin(fin(m.angle, -90) * DEG)];
  if (m.follow && LBYID[m.follow] && p > 0 && p < 1) {          // the edge sits on the followed layer's anchor (+ offset)
    const F_ = LBYID[m.follow], was = NOCULL; NOCULL = true; const st = lstate(F_, t, camAt(t, _wc), _wf); NOCULL = was;
    if (st) { const ax = st.M[4] + fin(m.offset, 0), ay = st.M[5] + fin(m.offset, 0);
      const e = (m.dir === 'left' || m.dir === 'right') ? (m.dir === 'left' ? -ax : ax) : (m.dir === 'up' ? -ay : ay);
      return { p, u, f: fin(m.feather, 6), e }; }
  }
  const f = fin(m.feather, 6), pr = [[0, 0], [W, 0], [0, H], [W, H]].map(q => q[0] * u[0] + q[1] * u[1]);
  let a = Math.min(...pr) - f, b = Math.max(...pr) + f;
  if (m.from !== undefined) a = (m.dir === 'left' || m.dir === 'up') ? -m.from : +m.from;
  if (m.to !== undefined) b = (m.dir === 'left' || m.dir === 'up') ? -m.to : +m.to;
  return { p, u, f, e: mix(a, b, p) };
}
function maskPhase(m, t) {
  const inv = !!m.invert;
  if (m.type === 'wipe') { const g = wipeGeom(m, t); if (g.p <= 0) return { hidden: !inv, open: inv, g }; if (g.p >= 1) return { hidden: inv, open: !inv, g }; return { g }; }
  if (m.type === 'iris') { const r = kv(normKeys(m.r), t, 1); if (r >= 1.5 && !inv) return { open: true }; if (r <= 0 && !inv) return { hidden: true }; return { r }; }
  return {};
}
function applyMask(x, m, ph, t) {
  x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.filter = 'none';
  x.globalCompositeOperation = m.invert ? 'destination-out' : 'destination-in';
  if (m.type === 'wipe') { const { u, f, e } = ph.g, g = x.createLinearGradient(u[0] * (e - f / 2), u[1] * (e - f / 2), u[0] * (e + f / 2), u[1] * (e + f / 2));
    g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(0, 0, W, H); }
  else if (m.type === 'iris') { const cx = kv(normKeys(m.cx), t, 0.5) * W, cy = kv(normKeys(m.cy), t, 0.5) * H, R = ph.r * Math.hypot(W, H) / 2, f = fin(m.feather, 40);
    const g = x.createRadialGradient(cx, cy, Math.max(0, R - f / 2), cx, cy, R + f / 2 + 0.5); g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(0, 0, W, H); }
  else if (m.type === 'rect') { const X0 = kv(normKeys(m.x), t, 0) * W, Y0 = kv(normKeys(m.y), t, 0) * H, w = kv(normKeys(m.w), t, 1) * W, h = kv(normKeys(m.h), t, 1) * H;
    x.fillStyle = '#000'; if (m.invert) x.fillRect(X0, Y0, w, h); else { x.beginPath(); x.rect(X0, Y0, w, h); x.fill(); } }
  else if (m.type === 'alpha' && SRC[m.src]) { const s = SRC[m.src]; if (!s.matte) s.matte = matteOf(s, m.luma); x.drawImage(s.matte, 0, 0, W, H); }
  x.globalCompositeOperation = 'source-over';
}
function matteOf(s, luma) {
  const c = mkCanvas(Math.min(s.w, 960), Math.min(s.h, 540)), x = ctx2(c); x.drawImage(s.el, 0, 0, c.width, c.height);
  if (!luma) return c; const d = x.getImageData(0, 0, c.width, c.height), a = d.data;
  for (let i = 0; i < a.length; i += 4) { const v = 0.2126 * a[i] + 0.7152 * a[i + 1] + 0.0722 * a[i + 2]; a[i] = a[i + 1] = a[i + 2] = 0; a[i + 3] = v; }
  x.putImageData(d, 0, 0); return c;
}
function drawEdge(x, m, ph, op) {                                // the glowing line on a travelling wipe edge
  const ed = m.edge; if (!ed || !ph.g) return; const { u, e } = ph.g, a = fin(ed.alpha, 0.6) * op * EASE.bell(cl(ph.g.p * 1.0));
  if (a <= 0.01) return;
  const px = fin(ed.px, 3), glow = fin(ed.glow, 30), col = ed.color || '#FFFFFF';
  x.setTransform(u[1], -u[0], u[0], u[1], u[0] * e, u[1] * e);   // local x along the edge, local y across it
  x.globalCompositeOperation = 'lighter';
  const g = x.createLinearGradient(0, -glow, 0, glow); g.addColorStop(0, rgba(col, 0)); g.addColorStop(0.5, rgba(col, 0.55 * a)); g.addColorStop(1, rgba(col, 0));
  x.globalAlpha = 1; x.fillStyle = g; x.fillRect(-4000, -glow, 8000, glow * 2);
  x.fillStyle = rgba(col, a); x.fillRect(-4000, -px / 2, 8000, px);
  x.globalCompositeOperation = 'source-over'; x.setTransform(1, 0, 0, 1, 0, 0);
}

// ── grade presets (also usable as a layer's static `grade`, baked into its texture) ──────────────────────────────
// {b: brightness, c: contrast, s: saturate, sep: sepia, gray: grayscale, hue: deg, wash: [[colour, alpha, blend]]}
Object.assign(PRESET, {
  none: {},
  red_alert: { b: 1.02, c: 1.2, s: 0.3, wash: [['#ff2418', 0.92, 'multiply'], ['#520406', 0.5, 'screen'], ['#ff5040', 0.2, 'soft-light']] },
  dusk_gold: { b: 1.04, c: 1.06, s: 1.12, wash: [['#ff8a5c', 0.34, 'soft-light'], ['#ffb37a', 0.16, 'overlay'], ['#2a0a30', 0.16, 'screen']] },
  teal_past: { b: 0.96, c: 1.04, s: 0.6, wash: [['#1d7a78', 0.62, 'soft-light'], ['#0d3438', 0.34, 'screen'], ['#2a4a52', 0.14, 'screen'], ['#cfa96a', 0.08, 'soft-light']] },
  dim: { b: 0.55, c: 0.96, s: 0.5 },
  cold_blue: { b: 0.92, c: 1.08, s: 0.72, wash: [['#2a5aa0', 0.45, 'soft-light'], ['#06122a', 0.2, 'screen']] },
  green_money: { b: 0.95, c: 1.12, s: 0.85, wash: [['#2fa04a', 0.45, 'soft-light'], ['#0a2a12', 0.25, 'multiply']] },
  sepia_archive: { b: 0.98, c: 1.12, s: 0.6, sep: 0.75, wash: [['#3a2a12', 0.14, 'screen']] },
  bw_contrast: { b: 0.98, c: 1.35, gray: 1 },
  night_blue: { b: 0.62, c: 1.05, s: 0.55, wash: [['#3050a0', 0.4, 'multiply'], ['#0a1430', 0.25, 'screen']] },
  warm_film: { b: 1.02, c: 1.06, s: 1.04, wash: [['#ffb070', 0.24, 'soft-light'], ['#2a1a10', 0.1, 'screen']] },
});
function gradeMix(list) {                                         // [[preset | params, weight], …] → params
  const g = { b: 1, c: 1, s: 1, sep: 0, gray: 0, hue: 0, wash: [] };
  for (const [pr, w0] of list) {
    const p = typeof pr === 'string' ? (PRESET[pr] || (warn(`grade preset ${pr}?`), {})) : (pr || {}), w = fin(w0, 1);
    if (w <= 0) continue;
    g.b *= 1 + (fin(p.b, 1) - 1) * w; g.c *= 1 + (fin(p.c, 1) - 1) * w; g.s *= 1 + (fin(p.s, 1) - 1) * w;
    g.sep += fin(p.sep, 0) * w; g.gray += fin(p.gray, 0) * w; g.hue += fin(p.hue, 0) * w;
    for (const [col, a, mode] of p.wash || []) g.wash.push([col, cl(a * w), mode || 'soft-light']);
  }
  g.sep = cl(g.sep); g.gray = cl(g.gray); return g;
}
const isIdentity = g => Math.abs(g.b - 1) < 0.003 && Math.abs(g.c - 1) < 0.003 && Math.abs(g.s - 1) < 0.003 && g.sep < 0.003 && g.gray < 0.003 && Math.abs(g.hue) < 0.2 && !g.wash.some(w => w[1] > 0.003);
function filterStr(g) {
  let f = '';
  if (Math.abs(g.b - 1) > 0.003) f += `brightness(${g.b.toFixed(3)}) `; if (Math.abs(g.c - 1) > 0.003) f += `contrast(${g.c.toFixed(3)}) `;
  if (Math.abs(g.s - 1) > 0.003) f += `saturate(${g.s.toFixed(3)}) `; if (g.sep > 0.003) f += `sepia(${g.sep.toFixed(3)}) `;
  if (g.gray > 0.003) f += `grayscale(${g.gray.toFixed(3)}) `; if (Math.abs(g.hue) > 0.2) f += `hue-rotate(${g.hue.toFixed(1)}deg)`;
  return f.trim() || 'none';
}

// ── post: grade keys (crossfaded presets), bloom (1/8 canvas), vignette, grain, letterbox, black/white dips ─────────
// S.post = {grade: [{t, preset, amt, dur}], bloom, vignette, grain, letterbox, black, white (numbers or keys)}.
// A grade key starts a crossfade at t (dur, default 0.5 s) from whatever was showing to (preset, amt).
let GRADEK = [], POSTK = {}, BL1 = null, BL2 = null, VG = null, GRN = null, GRNP = null;
function gradeAt(t) {
  let state = [];
  for (const k of GRADEK) { if (t < k.t) break;
    const p = ease(k.ease || 'smooth', sg(t, k.t, k.t + k.dur), k.dur);
    state = p >= 1 ? [[k.preset, k.amt]] : state.map(([pr, w]) => [pr, w * (1 - p)]).concat([[k.preset, k.amt * p]]); }
  return gradeMix(state);
}
const pv = (ch, t, d = 0) => POSTK[ch] ? cl(+kv(POSTK[ch], t, d) || 0, 0, 4) : d;
function postFX(X, A, t) {
  if (PROF) PROF._t = performance.now();
  const g = gradeAt(t);
  X.setTransform(1, 0, 0, 1, 0, 0); X.globalAlpha = 1; X.globalCompositeOperation = 'source-over';
  X.filter = isIdentity(g) ? 'none' : filterStr(g); X.drawImage(A, 0, 0); X.filter = 'none';
  for (const [col, a, mode] of g.wash) { if (a <= 0.003) continue; X.globalCompositeOperation = mode; X.globalAlpha = a; X.fillStyle = col; X.fillRect(0, 0, W, H); }
  X.globalCompositeOperation = 'source-over'; X.globalAlpha = 1;
  if (PROF) { X.getImageData(0, 0, 1, 1); PROF.push(['post:grade', +(performance.now() - PROF._t).toFixed(2)]); PROF._t = performance.now(); }
  const bl = pv('bloom', t); if (bl > 0.004) {
    if (!BL1) { BL1 = mkCanvas(W / 8, H / 8); BL2 = mkCanvas(W / 8, H / 8); }
    const x1 = BL1.getContext('2d'), x2 = BL2.getContext('2d');
    x1.globalCompositeOperation = 'copy'; x1.filter = `brightness(${fin(POSTK._gain, 0.66)}) contrast(${fin(POSTK._contrast, 3)})`; x1.drawImage(X.canvas, 0, 0, W / 8, H / 8); x1.filter = 'none';
    x2.globalCompositeOperation = 'copy'; x2.filter = 'blur(5px)'; x2.drawImage(BL1, 0, 0); x2.filter = 'none';
    X.globalCompositeOperation = 'screen'; X.globalAlpha = cl(bl); X.drawImage(BL2, 0, 0, W, H); X.globalCompositeOperation = 'source-over'; X.globalAlpha = 1; }
  if (PROF) { X.getImageData(0, 0, 1, 1); PROF.push(['post:bloom', +(performance.now() - PROF._t).toFixed(2)]); PROF._t = performance.now(); }
  postPart(X, 'vignette', t);
  if (PROF) { X.getImageData(0, 0, 1, 1); PROF.push(['post:vignette', +(performance.now() - PROF._t).toFixed(2)]); PROF._t = performance.now(); }
  postPart(X, 'grain', t);
  const lb = pv('letterbox', t); if (lb > 0.001) { X.fillStyle = '#000'; X.fillRect(0, 0, W, lb * H / 2); X.fillRect(0, H - lb * H / 2, W, lb * H / 2); }
  const wh = pv('white', t); if (wh > 0.002) { X.fillStyle = `rgba(255,255,255,${cl(wh)})`; X.fillRect(0, 0, W, H); }
  const bk = pv('black', t); if (bk > 0.002) { X.fillStyle = `rgba(0,0,0,${cl(bk)})`; X.fillRect(0, 0, W, H); }
}
function postPart(X, which, t) {                                 // vignette | grain (also used by the layer kinds)
  if (which === 'vignette') { const vg = pv('vignette', t); if (vg <= 0.004) return;
    if (!VG) { VG = mkCanvas(256, 256); const x = ctx2(VG), r = 181, gg = x.createRadialGradient(128, 128, 0, 128, 128, r);
      gg.addColorStop(0, 'rgba(0,0,0,0)'); gg.addColorStop(0.5, 'rgba(0,0,0,0)'); gg.addColorStop(0.78, 'rgba(0,0,0,0.38)'); gg.addColorStop(1, 'rgba(0,0,0,0.9)'); x.fillStyle = gg; x.fillRect(0, 0, 256, 256); }
    X.setTransform(1, 0, 0, 1, 0, 0); X.globalCompositeOperation = 'source-over'; X.globalAlpha = cl(vg); X.drawImage(VG, 0, 0, W, H); X.globalAlpha = 1; return; }
  if (which === 'grain') { const gr = pv('grain', t); if (gr <= 0.003) return;
    if (!GRN) { GRN = mkCanvas(256, 256); const x = GRN.getContext('2d'), d = x.createImageData(256, 256); let s = ((S.seed || 7) * 7919) >>> 0 || 1;
      for (let i = 0; i < d.data.length; i += 4) { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; const v = 128 + ((s >>> 24) - 128) * 0.9; d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 255; }
      x.putImageData(d, 0, 0); }
    const fi = Math.floor(t * FPS + 1e-4), ox = Math.floor(hash(fi, 1) * 256), oy = Math.floor(hash(fi, 2) * 256);
    X.setTransform(1, 0, 0, 1, 0, 0); X.globalCompositeOperation = 'overlay'; X.globalAlpha = cl(gr * 2.2); X.fillStyle = X.createPattern(GRN, 'repeat');
    X.translate(-ox, -oy); X.fillRect(ox, oy, W, H);
    X.setTransform(1, 0, 0, 1, 0, 0); X.globalCompositeOperation = 'source-over'; X.globalAlpha = 1; }
}
GEN.silhouette = (p, pw, ph) => {                                 // a placeholder person (tests / missing cut-outs)
  const c = mkCanvas(pw, ph), x = ctx2(c), w = pw, h = ph; x.fillStyle = p.color || '#2a2d33';
  x.beginPath(); x.ellipse(w / 2, h * 0.2, w * 0.17, h * 0.13, 0, 0, TAU); x.fill();
  x.beginPath(); x.moveTo(w * 0.08, h); x.quadraticCurveTo(w * 0.1, h * 0.42, w / 2, h * 0.38); x.quadraticCurveTo(w * 0.9, h * 0.42, w * 0.92, h); x.closePath(); x.fill();
  return c;
};

// ── drawing ────────────────────────────────────────────────────────────────────────────────────────────────────
const SCR = [];
function scratch(d) { if (!SCR[d]) { const c = mkCanvas(W, H); SCR[d] = { c, x: c.getContext('2d') }; } return SCR[d]; }
function resetCtx(x) { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; }
const byDepth = (a, b) => (a._bucket - b._bucket) || (fin(a.order, 0) - fin(b.order, 0)) || (b._st.z - a._st.z) || (a._ord - b._ord);
function drawList(ctx, list, t, cam, depth, opmul) {
  const vis = [];
  for (const L of list) { const st = lstate(L, t, cam); if (!st) continue; if (L.kind === 'group') st.z = L._sortz; st.op *= opmul; vis.push(L); }
  vis.sort(byDepth);
  let start = 0;                                                  // nothing behind an opaque full-frame plate is drawn
  for (let i = vis.length - 1; i >= 0; i--) { const L = vis[i];
    if (L._cover && L._st.op >= 0.999 && !L.mask && !L.blend && !L._st.filter && L._bucket === 0) { start = i; break; } }
  for (let i = start; i < vis.length; i++) {
    if (!PROF) { drawLayer(ctx, vis[i], t, cam, depth); continue; }
    const t0 = performance.now(); drawLayer(ctx, vis[i], t, cam, depth); ctx.getImageData(0, 0, 1, 1);
    PROF.push([vis[i].id, +(performance.now() - t0).toFixed(2)]);
  }
}
let PROF = null;
function clipWipe(ctx, ph, inv) {                                // the revealed half-plane (proj < e; inverted: proj > e)
  const { u, e } = ph.g, v = [-u[1], u[0]], B = 1e5, pts = inv ? [[e, -B], [B, -B], [B, B], [e, B]] : [[-B, -B], [e, -B], [e, B], [-B, B]];
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.beginPath();
  pts.forEach(([a, b], i) => { const X0 = u[0] * a + v[0] * b, Y0 = u[1] * a + v[1] * b; i ? ctx.lineTo(X0, Y0) : ctx.moveTo(X0, Y0); });
  ctx.closePath(); ctx.clip();
}
function drawLayer(ctx, L, t, cam, depth) {
  const st = L._st, m = L.mask ? maskPhase(L.mask, t) : null;
  if (m && m.hidden) return;
  if (m && !m.open && L.mask.type === 'wipe' && m.g && (L.mask.hard || fin(L.mask.feather, 6) <= 12)) {
    ctx.save(); clipWipe(ctx, m, !!L.mask.invert);
    if (L.kind === 'group') drawList(ctx, L.children, t, cam, depth, st.op); else drawContent(ctx, L, st, t, cam);
    ctx.restore(); resetCtx(ctx);
    if (L.mask.edge) drawEdge(ctx, L.mask, m, st.op);
    return;
  }
  const iso = (m && !m.open) || (L.kind === 'group' && (L.isolate || L.blend));
  if (iso) {
    const sc = scratch(depth + 1); resetCtx(sc.x); sc.x.clearRect(0, 0, W, H);
    if (L.kind === 'group') drawList(sc.x, L.children, t, cam, depth + 1, 1); else drawContent(sc.x, L, st, t, cam);
    if (m && !m.open) applyMask(sc.x, L.mask, m, t);
    resetCtx(ctx); ctx.globalAlpha = L.kind === 'group' ? cl(st.op) : 1; ctx.globalCompositeOperation = L.blend || 'source-over';
    ctx.drawImage(sc.c, 0, 0); resetCtx(ctx);
    if (m && !m.open && L.mask.edge) drawEdge(ctx, L.mask, m, L.kind === 'group' ? st.op : st.op);
  } else if (L.kind === 'group') drawList(ctx, L.children, t, cam, depth, st.op);
  else drawContent(ctx, L, st, t, cam);
  resetCtx(ctx);
}
function drawContent(ctx, L, st, t, cam) {
  if (L.blend && L.kind !== 'particles') ctx.globalCompositeOperation = L.blend;
  switch (L.kind) {
    case 'image': case 'procedural': case 'video': drawImageLayer(ctx, L, st, t); break;
    case 'text': drawText(ctx, L, st, t, cam); break;
    case 'particles': drawParticles(ctx, L, st, t, cam); break;
    case 'dots': drawDots(ctx, L, st, t, cam); break;
    case 'leak': { const r = fin(L.r, 600) * st.k, spr = radialSprite(L.color || '#FFB070', 0, 2); ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.globalCompositeOperation = L.blend || 'lighter'; ctx.globalAlpha = cl(st.op * fin(L.alpha, 0.5)); ctx.drawImage(spr, st.M[4] - r, st.M[5] - r * fin(L.squash, 0.8), 2 * r, 2 * r * fin(L.squash, 0.8)); break; }
    case 'streak': drawStreak(ctx, st.M, 0, 0, fin(L.w, 900), fin(L.h, 90), st.op * fin(L.alpha, 0.8), L.color || '#FFFFFF'); break;
    case 'vignette': case 'grain': {                             // the post effects as layers (at their place in the depth order)
      const save = POSTK[L.kind]; POSTK[L.kind] = [{ t: 0, v: st.op * fin(L.amount, L.kind === 'grain' ? 0.06 : 0.4), e: null }];
      postPart(ctx, L.kind, t); POSTK[L.kind] = save; break; }
    case 'fill': ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = cl(st.op * fin(L.alpha, 1)); ctx.globalCompositeOperation = L.blend || 'source-over';
      ctx.fillStyle = colStr(L.color || '#000'); ctx.fillRect(0, 0, W, H); break;
    default: if (SHAPES.has(L.kind)) drawShape(ctx, L, st, t);
  }
}
function drawImageLayer(ctx, L, st, t) {
  const tex = L._tex; if (!tex) return;
  const w = L._w, h = L._h, x0 = -L.anchor[0] * w, y0 = -L.anchor[1] * h, M = st.M, op = st.op;
  const sh = L.shadow;
  if (sh && st.shadowA > 0.01) {
    if (sh.type === 'contact') {
      const cx = x0 + w * fin(sh.x, 0.5), cy = y0 + h * fin(sh.y, 0.985), rw = w * fin(sh.w, 0.36), rh = w * fin(sh.h, 0.045);
      ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); ctx.translate(cx, cy); ctx.scale(1, rh / rw);
      const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rw); g.addColorStop(0, `rgba(0,0,0,${cl(fin(sh.alpha, 0.35) * st.shadowA)})`); g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.globalAlpha = op; ctx.fillStyle = g; ctx.fillRect(-rw, -rw, rw * 2, rw * 2);
    } else if (L._shSil) {
      ctx.setTransform(M[0], M[1], M[2], M[3], M[4] + fin(sh.dx, 10), M[5] + fin(sh.dy, 16)); ctx.globalAlpha = cl(op * fin(sh.alpha, 0.45) * st.shadowA);
      drawSil(ctx, tex, L._shSil, x0, y0, w, h);
    }
  }
  if (L.glow && L._glSil && st.glowA > 0.01) {
    ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); ctx.globalCompositeOperation = L.glow.mode || 'lighter';
    const a = op * fin(L.glow.alpha, 0.8) * st.glowA; ctx.globalAlpha = cl(a); drawSil(ctx, tex, L._glSil, x0, y0, w, h);
    if (a > 1) { ctx.globalAlpha = cl(a - 1); drawSil(ctx, tex, L._glSil, x0, y0, w, h); }
    ctx.globalCompositeOperation = L.blend || 'source-over';
  }
  ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]);
  if (st.filter) ctx.filter = st.filter;
  if (L.kind === 'video' && L._vel) { ctx.globalAlpha = op; ctx.drawImage(L._vel, x0, y0, w, h); }
  else { const b = st.blur * tex.bw / (w * L._kref); drawTexX(ctx, tex, b, x0, y0, w, h, op, L._exact); }
  ctx.filter = 'none';
}
function drawTexX(ctx, tex, b, x, y, w, h, a, exact) {
  if (exact !== undefined) { ctx.globalAlpha = a; drawLevel(ctx, tex, level(tex, exact), x, y, w, h); return; }   // a constant blur: one draw
  drawTex(ctx, tex, b, x, y, w, h, a);
}

// ── build: load → expand skills → compile camera/post/keys → resolve positions & sizes → pre-scan → caches ─────────
let C = null, X = null, A = null, AX = null, ROOT = [], ALL = [], LBYID = {}, SFX = [], VIDS = [];
const CAM = {};
function add(spec, list) {                                        // normalise + register (children too)
  const L = norm(spec); (list || ROOT).push(L);
  each([L], q => { ALL.push(q); LBYID[q.id] = q; });
  return L;
}
function imgInfo(id) {
  const s = SRC[id], inf = (S.image_info || {})[id] || {};
  if (!s && !inf.w) return null;
  const w = s ? s.w : +inf.w, h = s ? s.h : +inf.h;
  return { id, w, h, aspect: w / h, alpha: s ? s.alpha : !!inf.alpha, face: (S.faces || {})[id] || inf.face || null, bbox: inf.bbox || [0, 0, 1, 1] };
}
function makeE() {
  const E = {
    W, H, D, S, P: S.palette || {}, U, EASE, PRESET, GEN, FOC,
    img: imgInfo, has: id => !!imgInfo(id),
    rng: key => rng(((S.seed || 7) * 7919 + strHash(key)) >>> 0), hash, strHash,
    uid: p => `${p || 'l'}_${++UID}`,
    font: f => f || 'EB Garamond',
    find: (tag, t, kind) => ALL.filter(L => (!tag || L.tags.includes(tag) || L.id === tag) && (!kind || L.kind === kind) &&
      (t === undefined || (t >= L.in - 1e-6 && t <= L.out + 1e-6))),
    ramp: (L, f, t0, t1, v1, e) => { L.ramps.push({ f, keys: [[t0, null], [t1, v1, e || 'smooth']] }); return L; },
    keys: (L, f, keys) => { L.ramps.push({ f, keys }); return L; },
    end: (L, t, fade = 0) => { if (L.out > t) { L.out = t; L.fade_out = fade; } return L; },
    endAll: (t, fade = 0, except) => { for (const L of ALL) if (L.in < t && L.out > t && !L.keep && !(except && except(L))) { L.out = t + fade; L.fade_out = fade; } },
    // a person cut-out framed by its face (anchor = the face centre) or, without a face box, by its bottom edge
    person(id, o = {}) {
      const im = imgInfo(id), z = fin(o.z, 1), face = im && im.face && o.by !== 'height' ? im.face : null;
      const base = { kind: im ? 'image' : 'procedural', gen: im ? undefined : 'silhouette', src: im ? id : undefined, z, tags: ['subject'].concat(o.tags || []),
        shadow: o.shadow === false ? undefined : { type: 'contact', alpha: fin(o.shadow, 0.35) }, dof: o.dof, flip: !!o.flip };
      if (face) { const fb = face.box, h = fin(o.face_h, 0.13) * H / fb[3] * z;
        return Object.assign(base, { h, w: im ? undefined : h * 0.7, anchor: [fb[0] + fb[2] / 2, fb[1] + fb[3] / 2], at: [fin(o.x, 0.5), fin(o.face_y, 0.36)] }); }
      const bb = im ? im.bbox : [0, 0, 1, 1], h = fin(o.h_frac, 0.92) * H * z / Math.max(0.05, bb[3] - bb[1]);
      return Object.assign(base, { h, w: im ? undefined : h * 0.7, anchor: [(bb[0] + bb[2]) / 2, bb[3]], at: [fin(o.x, 0.5), fin(o.bottom, 1.02)] });
    },
    plate(id, o = {}) {                                         // a backplate that covers the frame for its whole life
      const im = imgInfo(id);
      return Object.assign({ kind: im ? 'image' : 'procedural', src: im ? id : undefined, gen: im ? undefined : 'gradient',
        colors: o.colors || ['#3a3f4a', '#14161b'], fit: 'cover', z: fin(o.z, 2.5), at: [0.5, 0.5], tags: ['plate'], grade: o.grade }, o.extra || {});
    },
  };
  return E;
}
const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
function mergeParams(params, n) {                                // defaults ⊕ node, nested objects merged one level deep
  const nd = JSON.parse(JSON.stringify(params || {}));
  for (const k in n) nd[k] = isObj(nd[k]) && isObj(n[k]) ? Object.assign({}, nd[k], n[k]) : n[k];
  return nd;
}
function expandAll() {
  const E = makeE(), camQ = [], gradeQ = [], postQ = [];
  for (const L of S.layers || []) add(L);
  const nodes = (S.timeline || []).map((n, i) => Object.assign({ _i: i }, n)).sort((a, b) => fin(a.t, 0) - fin(b.t, 0) || a._i - b._i);
  for (const n of nodes) {
    const sk = SKILL[n.skill];
    if (!sk) { warn(`unknown skill ${n.skill}`); continue; }
    const nd = mergeParams(sk.params, n); nd.t = fin(n.t, 0); nd.dur = fin(n.dur, sk.dur || 1);
    nd.id = n.id || `${n.skill}_${n._i}`;
    let r;
    try { r = sk.expand(nd, E) || {}; }
    catch (e) { window.__err = window.__err || `skill ${n.skill} (${nd.id}): ${e && e.stack || e}`; continue; }
    for (const L of r.layers || []) { if (L && typeof L === 'object' && L._node === undefined) { L._node = nd.id; L._skill = n.skill; } add(L); }
    for (const c of r.camera || []) camQ.push(c);
    const po = r.post || {};
    for (const ch in po) { if (ch === 'grade') gradeQ.push(...po.grade); else postQ.push([ch, po[ch]]); }
    for (const s of r.sfx || []) SFX.push(Object.assign({ skill: n.skill, node: nd.id }, s));
  }
  compileCamera((S.camera || []).concat(camQ));
  DRIFT = S.camera_drift || null;
  const P0 = S.post || {};
  for (const ch of ['bloom', 'vignette', 'grain', 'letterbox', 'black', 'white']) {
    const v = P0[ch]; POSTK[ch] = Array.isArray(v) ? normKeys(v) : (v !== undefined ? [{ t: 0, v: +v, e: null }] : null); }
  POSTK._gain = P0.bloom_gain; POSTK._contrast = P0.bloom_contrast;
  for (const [ch, keys] of postQ) POSTK[ch] = splice(POSTK[ch], keys, 0);
  GRADEK = (P0.grade || []).concat(gradeQ).map((k, i) => ({ t: fin(k.t, 0), preset: k.preset || k.params || 'none', amt: fin(k.amt, 1),
    dur: fin(k.dur, 0.5), ease: k.ease, i })).sort((a, b) => a.t - b.t || a.i - b.i);
  const dof = S.dof || P0.dof || {};
  DOF = { focus: fin(dof.focus_z, 1), strength: fin(dof.strength, 10), max: fin(dof.max, 32) };
  DOFK = dof.focus_keys ? normKeys(dof.focus_keys) : null; DOF.focus0 = DOF.focus;
}
let NOCULL = false;
function coverSize(L, asp) {
  const t0 = cl(fin(L.cover_from, Math.max(0, L.in)), 0, D), t1 = Math.min(D, L.out), n = Math.max(2, Math.ceil((t1 - t0) * 12));
  let hx = 1, hy = 1; const cam = {};
  for (let i = 0; i <= n; i++) {
    const t = t0 + (t1 - t0) * i / n; camAt(t, cam); cam.sx = 0; cam.sy = 0; const z = kz(L, t);
    const X = L.X + (L.K.dx ? kv(L.K.dx, t, 0) : 0), Y = L.Y + (L.K.dy ? kv(L.K.dy, t, 0) : 0), sc = L.scale * (L.K.scale ? kv(L.K.scale, t, 1) : 1);
    const shx = 0, shy = 0;                                       // (screen shifts are entrances/exits too)
    for (const [px, py] of [[0, 0], [W, 0], [0, H], [W, H]]) { const [wx, wy] = unproject(cam, px - shx, py - shy, z);
      hx = Math.max(hx, Math.abs(wx - X) / sc); hy = Math.max(hy, Math.abs(wy - Y) / sc); }
  }
  const m = 1 + fin(L.margin, 0.04), w = Math.max(2 * hx, 2 * hy * asp) * m;
  L.anchor = [0.5, 0.5];
  return [w, w / asp];
}
function sizeOf(L) {
  if (L.kind === 'image' || L.kind === 'video') {
    const s = SRC[L.src] || imgInfo(L.src) || { w: 1000, h: 1000 };
    let aw = s.w, ah = s.h; if (Array.isArray(L.crop)) { aw *= L.crop[2] - L.crop[0]; ah *= L.crop[3] - L.crop[1]; }
    const asp = aw / ah, b = L.border ? fin(L.border.px, 14) : 0;
    if (L.fit === 'cover') [L._w, L._h] = coverSize(L, asp);
    else if (L.fit === 'contain') { const cam = camAt(cl(fin(L.at_t, L.in), 0, D)), s0 = scaleAt(cam, L.z), f = fin(L.fit_scale, 0.9);
      const w = Math.min(W * f, H * f * asp) / s0; L._w = w; L._h = w / asp; }
    else if (L.w !== undefined && L.h !== undefined) { L._w = +L.w; L._h = +L.h; }
    else if (L.w !== undefined) { L._w = +L.w; L._h = (L._w - 2 * b) / asp + 2 * b; }
    else if (L.h !== undefined) { L._h = +L.h; L._w = (L._h - 2 * b) * asp + 2 * b; }
    else { L._w = aw; L._h = ah; }
  } else if (L.kind === 'procedural') {
    const asp = fin(L.aspect, L.w && L.h ? L.w / L.h : 16 / 9);
    if (L.fit === 'cover') [L._w, L._h] = coverSize(L, asp);
    else if (L.w !== undefined && L.h !== undefined) { L._w = +L.w; L._h = +L.h; }
    else if (L.h !== undefined) { L._h = +L.h; L._w = L._h * asp; }
    else { L._w = fin(L.w, 600); L._h = L._w / asp; }
    L.w = L._w; L.h = L._h;
  } else if (L.kind === 'text') layoutText(L);
  else if (SHAPES.has(L.kind)) prepShape(L);
  else { L._w = fin(L.w, W); L._h = fin(L.h, H); }
}
function eyeOf(face) {                                           // eye midpoint (image fractions) + face width
  if (face.lm && face.lm.length >= 2) return [(face.lm[0][0] + face.lm[1][0]) / 2, (face.lm[0][1] + face.lm[1][1]) / 2];
  return [face.box[0] + face.box[2] / 2, face.box[1] + face.box[3] * 0.42];
}
function alignTo(L) {                                            // swap alignment: B's eyes onto A's eyes, same face width
  const T = LBYID[typeof L.align_to === 'string' ? L.align_to : L.align_to.layer]; if (!T) return;
  L.z = T.z; const ia = imgInfo(T.src), ib = imgInfo(L.src);
  if (!ia || !ib || !ia.face || !ib.face) { L.X = T.X; L.Y = T.Y; L.anchor = T.anchor.slice(); if (ib) { L._h = T._h; L._w = T._h * ib.aspect; } return; }
  const ea = eyeOf(ia.face), eb = eyeOf(ib.face), fw = ia.face.box[2] * T._w;
  const ex = T.X + (ea[0] - T.anchor[0]) * T._w, ey = T.Y + (ea[1] - T.anchor[1]) * T._h;
  L._w = fw / ib.face.box[2] * fin((L.align_to || {}).scale, 1); L._h = L._w / ib.aspect;
  const al = L.align_to || {};
  if (al.anchor_bottom) {                                          // r06 busts: bottom edge off-frame, face x on A's face x
    const bb = ib.bbox || [0, 0, 1, 1], tr = cl(fin(al.at_t, fin(L.in, fin(T.at_t, T.in))), 0, D), cam = camAt(tr), s = scaleAt(cam, L.z);
    L.anchor = [eb[0], bb[3]];
    L.X = ex; L.Y = cam.y + (fin(al.bottom, 1.03) * H - H / 2 - cam.sy) / s;
    L.fade_bottom = 0;
    return;
  }
  if (ib.bbox && ib.bbox[3] > 0.97) {
    // a bust cut off at the bottom of its photo that ends inside the frame: cover_bottom grows it around the eyes (the
    // faces no longer match); by default the faces stay matched and the cut edge dissolves (fade_bottom)
    const cam = camAt(cl(fin(T.at_t, T.in), 0, D)), s = scaleAt(cam, L.z);
    const eyS = H / 2 + cam.sy + (ey - cam.y) * s, botS = eyS + (1 - eb[1]) * L._h * s, want = H * 1.04;
    if (botS < want && botS > eyS + 1) {
      if ((L.align_to || {}).cover_bottom) { const f = (want - eyS) / (botS - eyS); L._w *= f; L._h *= f; }
      else if (L.fade_bottom === undefined) L.fade_bottom = 0.24;
    }
  }
  L.X = ex - (eb[0] - L.anchor[0]) * L._w; L.Y = ey - (eb[1] - L.anchor[1]) * L._h;
}
function splitBands(list) {
  for (let i = 0; i < list.length; i++) { const L = list[i];
    if (L.kind === 'group') { splitBands(L.children); continue; }
    if (L.kind !== 'particles' || L._band || L.bands === false) continue;
    const D0 = PDEF[L.type] || PDEF.dust, zr = rangeOf(L.zr || L.depth, D0.z), cuts = [zr[0], 0.97, 1.6, zr[1] + 1e-3].filter((v, k, a) => k === 0 || k === a.length - 1 || (v > zr[0] && v < zr[1]));
    const bands = [];
    for (let k = 0; k < cuts.length - 1; k++) { const B = Object.assign(Object.create(Object.getPrototypeOf(L)), L);
      B._band = [cuts[k], cuts[k + 1]]; B._parent = L; B.z = (cuts[k] + cuts[k + 1]) / 2; B.id = `${L.id}#${k}`; B._ord = L._ord + k * 1e-3; B._st = null; bands.push(B); LBYID[B.id] = B; }
    list.splice(i, 1, ...bands); i += bands.length - 1;
    L._isParent = true;
  }
}
function resolve() {
  for (const L of ALL) compileKeys(L);
  for (const L of ALL) {
    L._bucket = L.space === 'screen' ? 1 : 0;
    // depth_of: sort right in front of (dz < 0) / behind another layer; depth_out: also end with it (a dimming fill)
    if (L.depth_of && LBYID[L.depth_of]) { const T = LBYID[L.depth_of]; L.z = T.z + fin(L.dz, -0.01); L.zrel = false; L._zset = true;
      if (L.K.z) L.K.z = null; if (L.depth_out) L.out = Math.min(L.out, T.out); }
    if (L.same_pos && LBYID[L.same_pos]) { const T = LBYID[L.same_pos]; L.X = T.X; L.Y = T.Y; L.z = T.z; if (T.K.z) L.K.z = T.K.z; }
    else if (L.x !== undefined || L.y !== undefined) { L.X = fin(L.x, L.space === 'screen' ? W / 2 : 0); L.Y = fin(L.y, L.space === 'screen' ? H / 2 : 0); }
    else if (Array.isArray(L.at)) { const at_t = cl(fin(L.at_t, Math.max(0, L.in)), 0, D);
      if (L.space === 'screen') { L.X = L.at[0] * W; L.Y = L.at[1] * H; }
      else { const cm = camAt(at_t), dz = L.zrel === false ? 0 : cm.d / FOC;
        if (dz) { L.z += dz; if (L.K.z) L.K.z = L.K.z.map(k => ({ t: k.t, v: typeof k.v === 'number' ? k.v + dz : k.v, e: k.e })); }
        const [X0, Y0] = unproject(cm, L.at[0] * W, L.at[1] * H, kz(L, at_t)); L.X = X0; L.Y = Y0; } }
    else { L.X = L.space === 'screen' ? W / 2 : 0; L.Y = L.space === 'screen' ? H / 2 : 0; }
  }
  for (const L of ALL) if (L.kind !== 'group' && L.kind !== 'particles') sizeOf(L);
  for (const L of ALL) if (L.align_to) alignTo(L);
  const sortz = L => { if (L.kind !== 'group') return L.z; const zs = L.children.map(sortz); L._sortz = L._zset ? L.z : Math.max(...zs, 0.0); return L._sortz; };
  ROOT.forEach(sortz);
  splitBands(ROOT);
}
function prescan(list) {
  const cam = {}; NOCULL = true;
  for (const L of list || ALL) {
    if (L.kind === 'group' || L._isParent && false) continue;
    const t0 = Math.max(0, L.in), t1 = Math.min(D, L.out); if (t1 < t0) { L._dead = true; continue; }
    const n = Math.max(2, Math.ceil((t1 - t0) * 10)), tref = cl(fin(L.at_t, t0), t0, t1);
    let kmax = 0, bmin = 1e9, bmax = -1e9, kref = 0;
    for (let i = 0; i <= n + 1; i++) { const t = i <= n ? t0 + (t1 - t0) * i / n : tref; camAt(t, cam);
      const st = lstate(L, t, cam, _fs); if (!st) continue; kmax = Math.max(kmax, st.k); if (i === n + 1) kref = st.k;
      bmin = Math.min(bmin, st.blur); bmax = Math.max(bmax, st.blur); }
    L.kmax = kmax || 1; L._kref = kref || kmax || 1; L._bmin = bmin; L._bmax = bmax;
    if (bmax - bmin < (L.kind === 'text' ? 0.5 : 2.5) && bmax >= 0) L._blurConst = (bmin + bmax) / 2;
  }
  NOCULL = false;
}
function prepImage(L) {
  const s = SRC[L.src], isImg = L.kind === 'image';
  let pw = Math.max(16, L._w * L.kmax * 1.03), cap = 4096;
  if (isImg && s) { const natW = s.w * (Array.isArray(L.crop) ? L.crop[2] - L.crop[0] : 1) * (L.border ? L._w / Math.max(1, L._w - 2 * fin(L.border.px, 14)) : 1); pw = Math.min(pw, Math.max(64, natW)); }
  if (isImg && !s) warn(`image layer ${L.id}: no source ${L.src}`);
  pw = Math.min(pw, cap); let ph = pw * L._h / L._w; if (ph > cap) { ph = cap; pw = ph * L._w / L._h; }
  pw = Math.ceil(pw / 8) * 8; ph = Math.max(8, Math.round(pw * L._h / L._w));
  const key = isImg ? `img:${L.src}|${JSON.stringify(L.crop || 0)}|${JSON.stringify(L.border || 0)}|${JSON.stringify(L.grade || '')}|${L.grade_amt || ''}|${L.focus || ''}|${JSON.stringify(L.fade || 0)}|${L.fade_bottom || 0}|${pw}x${ph}` : `gen:${L.id}:${pw}`;
  let tex = TEX[key];
  if (!tex) {
    let c;
    if (isImg) c = imageBase(L, pw, ph);
    else { const g = GEN[L.gen]; if (!g) { warn(`unknown generator ${L.gen}`); c = GEN.gradient({}, pw, ph); } else c = g(L, pw, ph); if (L.grade) c = bakeGrade(c, L.grade, L.grade_amt); }
    const opaque = isImg ? (!!s && !s.alpha && !(L.border && fin(L.border.radius, 5) > 0)) : !!(L.opaque || L.gen === 'gradient' || L.gen === 'paper');
    tex = texFromCanvas(key, c, opaque);
  }
  L._tex = tex;
  L._cover = L.fit === 'cover' && tex.opaque && !L.rot && !L.K.rot && !L.K.shx && !L.K.shy;
  if (L._blurConst !== undefined) { const b = L._blurConst * tex.bw / (L._w * L._kref); if (b >= 0.75) { L._exact = Math.round(b); level(tex, L._exact); } }
  else { const lo = L._bmin * tex.bw / (L._w * L._kref), hi = L._bmax * tex.bw / (L._w * L._kref);
    for (let j = 0; j < STD.length; j++) if (STD[j] > 0 && STD[j] >= lo - STD[j] && STD[j] <= hi * 2 + 2) level(tex, STD[j]); }
  if (L.shadow && L.shadow.type !== 'contact') L._shSil = silhouette(tex, '#000000', Math.max(1, fin(L.shadow.blur, 14) * tex.bw / (L._w * L._kref)), 0);
  if (L.glow) { const g = L.glow; L._glSil = silhouette(tex, g.color || '#FFD27A', Math.max(1, fin(g.px, 40) * tex.bw / (L._w * L._kref)), fin(g.spread, 0) * tex.bw / L._w); }
}
function prepVideo(L) {
  const src = (S.videos || {})[L.src] || L.src_uri; if (!src) { warn(`video ${L.id}: no source`); return; }
  const v = document.createElement('video'); v.muted = true; v.preload = 'auto'; v.playsInline = true;
  v._ready = fetch(src).then(r => r.blob()).then(b => { v.src = URL.createObjectURL(b); return new Promise(res => {
    v.addEventListener('loadeddata', () => res(), { once: true }); v.addEventListener('error', () => res(), { once: true }); }); });
  L._vel = v; VIDS.push({ L, v });
}
function seekVid(o, t) {
  const L = o.L, v = o.v; if (t < L.in - 0.1 || t > L.out + 0.1 || !v.duration) return null;
  const want = cl((t - L.in) * fin(L.rate, 1) + fin(L.vt0, 0), 0, Math.max(0, v.duration - 0.04));
  if (Math.abs(v.currentTime - want) < 0.004 && v.readyState >= 2) return null;
  return new Promise(res => { const done = () => res(); v.addEventListener('seeked', done, { once: true }); setTimeout(done, 1500); v.currentTime = want; });
}
function prep() {
  for (const L of ALL) {
    if (L._dead) continue;
    try {
      if (L.kind === 'image' || L.kind === 'procedural') prepImage(L);
      else if (L.kind === 'text') prepText(L);
      else if (L.kind === 'particles' && !L._parent) prepParticles(L);
      else if (L.kind === 'video') prepVideo(L);
    } catch (e) { warn(`prep ${L.id}: ${e}`); }
  }
}

// ── legibility: every free text fits the title-safe area and reads on its picture (2026-10-22) ──────────────────────
// Robin on "Why Concorde Really Died": the title "ONE SHAPE" and the dateline "TOULOUSE, FRANCE. 1962" melted into a
// bright hangar photo ("there must be contrast, like light"); the dateline — a world layer under a 0.035/s camera push —
// grew ×1.25 and ran off BOTH frame edges; "THE DROOP NOSE" was white on a white fuselage. The rule, for every FREE text
// (a title, a dateline, a name, a caption over the picture — not the print of a card / page / document its own skill
// drew behind it, not masked, blended, decorative (op < 0.6) or small body copy (< 36 px on screen)):
//  1. FIT — its screen box over its whole visible life (camera pushes, drifts, parallax and its fade-out included; its
//     own position keys are held at their settled value, whip moves and off-screen moments left out) stays inside the
//     90 % title-safe area: shrunk (not below LEG.min_scale) and nudged (a constant screen shift); one line of words
//     is at most 84 % (title, name) or 70 % (anything else) of the frame wide.
//  2. CONTRAST — WCAG contrast measured on the RENDERED frame (grade, bloom, grain and the layers in front included) at
//     the start and near the end of its full visibility: its letters vs their ring (edge ≥ 4.5:1) and vs the picture
//     around them (field ≥ 3:1). Below that it gets a soft halo hugging the letters, a dimmed dark (not white) glow and
//     a feathered oval local darkening (a blurred superellipse — never a box, a rectangle or a plate), stepped up and
//     measured again until it passes (dark letters: the same in a light paper tone).
//  3. REPORT — window.__xc.legible [{id, text, box_before, box, size, shift, safe, inside, edge [before, after], field
//     [before, after], fix {scrim, halo, glow_k}, pass, why}]: xedit/prestill.py writes it next to a composition's
//     stills and xedit/framegate.py fails a composition whose text still does not pass (re-planned or dropped before
//     its full render — first-try quality).
// S.legible: true (default) | 'measure' (report only: nothing is changed) | false (off). A layer, its group or its
// skill object opts out with legible: false; a layer with legible: true is always treated as free text.
const LEG = { safe: 0.05, edge: 4.5, field: 3.0, min_px: 36, min_scale: 0.45, w_title: 0.84, w_line: 0.7, halo_max: 0.95,
  scrim_max: 0.6, whip: 900, tol: 0.97 };
const NOFREE = new Set(['fx', 'wiki', 'typed', 'wallpaper', 'page', 'doc', 'ui', 'label', 'tag', 'note', 'prop', 'neon', 'handwriting', 'ribbon']);
const NOSURF = new Set(['text', 'particles', 'leak', 'streak', 'vignette', 'grain', 'fill', 'dots', 'group']);
const DECOR = new Set(['line', 'arrow', 'zigzag', 'route', 'rect', 'circle', 'path', 'redact']);
let LEGB = [], LEGREP = [], LEGSKIP = [], MK = null, MKX = null;
const _lgs = { M: [0, 0, 0, 0, 0, 0] }, _lgv = { M: [0, 0, 0, 0, 0, 0] }, _lgw = { M: [0, 0, 0, 0, 0, 0] }, _lgu = {}, _lgc = {}, _lgc2 = {};
const legMode = () => S.legible === false ? 'off' : S.legible === 'measure' ? 'measure' : 'on';
const r2 = v => Math.round(v * 100) / 100;
const rootOf = L => { while (L._grp) L = L._grp; return L; };
const LIN = (() => { const a = new Float32Array(256);
  for (let i = 0; i < 256; i++) { const c = i / 255; a[i] = c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); } return a; })();
function legCand(L) {
  if (L.kind !== 'text' || L._dead || !L._text || L.legible === false) return false;
  if (L.legible === true) return true;
  const sk = SKILL[L._skill]; if (sk && sk.legible === false) return false;
  if (L._text.unit === 'count' || L.mask || (L.blend && L.blend !== 'source-over')) return false;
  for (let g = L._grp; g; g = g._grp) if (g.mask || (g.blend && g.blend !== 'source-over') || g.legible === false) return false;
  if (L.tags.some(x => NOFREE.has(x))) return false;
  if (fin(L.op, 1) < 0.6 || rgb(colStr(L.color || '#FFFFFF'))[3] < 0.6) return false;
  return L._text.lines.join(' ').replace(/[^\p{L}\p{N}]/gu, '').length >= 2;
}
function unitVis(L, t) {                                           // [mean, min] reveal opacity of its units at t
  const T = L._text; if (!T || !T.units.length) return [1, 1]; let s = 0, mn = 1;
  for (const u of T.units) { const o = unitState(L, u, t, _lgu); s += o.op; if (o.op < mn) mn = o.op; }
  return [s / T.units.length, mn];
}
function legWindow(L) {                                            // a..b: every letter shown, ≥ 90 % of its peak opacity
  const t0 = Math.max(0, L.in), t1 = Math.min(D, L.out); if (!(t1 > t0)) return null;
  const n = Math.max(4, Math.ceil((t1 - t0) * 30)), cam = {}, v = []; let peak = 0;
  NOCULL = true;
  try { for (let i = 0; i <= n; i++) { const t = t0 + (t1 - t0) * i / n, st = lstate(L, t, camAt(t, cam), _lgs);
    const x = st ? st.op * unitVis(L, t)[1] : 0; v.push([t, x]); if (x > peak) peak = x; } }
  finally { NOCULL = false; }
  if (peak < 0.05) return null;
  const full = v.filter(q => q[1] >= 0.9 * peak);
  return { t0, t1, a: full[0][0], b: full[full.length - 1][0] };
}
// a layer's screen box at t: anchor point + extents around it (so a scale about the anchor is ext * f)
function boxParts(L, t, cam, o) {
  const st = lstate(L, t, cam, o); if (!st) return null;
  const ax = L.anchor[0] * L._w, ay = L.anchor[1] * L._h, ink = L.kind === 'text' && L._text && L._text.ink;
  const M = st.M, x0 = ink ? ink[0] - ax : -ax, y0 = ink ? ink[1] - ay : -ay, x1 = ink ? ink[2] - ax : x0 + L._w, y1 = ink ? ink[3] - ay : y0 + L._h;
  let ex0 = 1e9, ex1 = -1e9, ey0 = 1e9, ey1 = -1e9;
  for (const [x, y] of [[x0, y0], [x1, y0], [x0, y1], [x1, y1]]) { const dx = M[0] * x + M[2] * y, dy = M[1] * x + M[3] * y;
    if (dx < ex0) ex0 = dx; if (dx > ex1) ex1 = dx; if (dy < ey0) ey0 = dy; if (dy > ey1) ey1 = dy; }
  return { ax: M[4], ay: M[5], ex0, ex1, ey0, ey1, op: st.op, k: st.k, z: st.z, M: M.slice() };
}
const boxOf = p => [p.ax + p.ex0, p.ay + p.ey0, p.ax + p.ex1, p.ay + p.ey1];
const uni = (u, b) => { u[0] = Math.min(u[0], b[0]); u[1] = Math.min(u[1], b[1]); u[2] = Math.max(u[2], b[2]); u[3] = Math.max(u[3], b[3]); return u; };
const overlap = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
const FROZEN = ['x', 'y', 'dx', 'dy', 'shx', 'shy', 'rot'];
function frozen(L, ta, fn) {                                       // its own position keys held at ta (entrances / exits are design)
  const K = L.K, saved = {};
  for (const f of FROZEN) if (K[f]) { saved[f] = K[f]; K[f] = [{ t: 0, v: kv(K[f], ta, kdef(L, f)), e: null }]; }
  try { return fn(); } finally { Object.assign(K, saved); }
}
function legBlocks() {                                             // free-text candidates, one block per skill node
  const by = new Map(), out = [];
  for (const L of ALL) { if (!legCand(L)) continue; const w = legWindow(L); if (!w) continue; L._lw = w;
    const k = L._node || L.id; if (!by.has(k)) by.set(k, []); by.get(k).push(L); }
  const mk = Ls => { const a = Math.max(...Ls.map(L => L._lw.a)), b = Math.min(...Ls.map(L => L._lw.b));
    return { L: Ls, a, b: Math.max(a, b), t1: Math.max(...Ls.map(L => L._lw.t1)), rec: null }; };
  for (const Ls of by.values()) {
    if (Ls.length > 1 && Math.max(...Ls.map(L => L._lw.a)) > Math.min(...Ls.map(L => L._lw.b))) Ls.forEach(L => out.push(mk([L])));   // never on together
    else out.push(mk(Ls));
  }
  return out;
}
// raw spec layers (a library template's expand.layers) come with no skill node: they share one ('__spec'), so the rule,
// pin line or card a template draws next to its name is seen as decor / print like a skill's own
const nodeOf = L => L._node || '__spec';
function visRoots(t, cam) {                                        // the root layers drawn at t, back to front
  const vis = [];
  for (const L of ROOT) { if (L._dead) continue; const st = lstate(L, t, cam); if (!st) continue; if (L.kind === 'group') st.z = L._sortz; vis.push(L); }
  return vis.sort(byDepth);
}
// '' = free text; else why not (too small = body copy; print on a card / page / panel its own skill drew behind it)
function legFree(B) {
  const t = B.a, cam = camAt(t, _lgc), boxes = []; let px = 0;
  for (const L of B.L) { const p = boxParts(L, t, cam, _lgs); if (!p) continue; px = Math.max(px, L._text.size * p.k); boxes.push(boxOf(p)); }
  if (!boxes.length) return 'not drawn';
  if (px < LEG.min_px) return `body copy (${Math.round(px)} px)`;
  const ub = boxes.reduce((u, b) => uni(u, b), [1e9, 1e9, -1e9, -1e9]);
  if (ub[2] - ub[0] > 1.1 * W || ub[3] - ub[1] > 1.1 * H) return 'full-bleed texture (bigger than the frame by design)';
  const nodes = new Set(B.L.map(nodeOf)), mine = new Set(B.L), grps = new Set(B.L.map(L => L._grp).filter(Boolean));
  const vis = visRoots(t, cam), dt = Math.max(...B.L.map(L => vis.indexOf(rootOf(L))));
  B.decor = []; B.paint = '';
  for (const Q of ALL) {
    if (mine.has(Q) || Q._dead || NOSURF.has(Q.kind) || Q._isParent || !nodes.has(nodeOf(Q)) || t < Q.in || t > Q.out) continue;
    if (Q.fit === 'cover' || Q.tags.includes('plate') || Q.tags.includes('subject') || Q.tags.includes('occluder')) continue;
    if (Q._w === undefined || Q._h === undefined) continue;
    if (Q.blend && Q.blend !== 'source-over') {                    // a matte / flare / stamp is no card; in the text's own
      if (Q._grp && grps.has(Q._grp) && !B.paint) B.paint = Q.id;  // group it paints the letters (a source-atop gradient)
      continue; }
    const p = boxParts(Q, t, cam, _lgv); if (!p || p.op < 0.5) continue;
    const qb = boxOf(p), line = DECOR.has(Q.kind) && !(Q.fill && (Q.kind === 'rect' || Q.kind === 'circle' || Q.kind === 'path'));
    const qi = vis.indexOf(rootOf(Q)), front = qi >= 0 && dt >= 0 && qi > dt;   // drawn over the text: not its card
    for (const tb of boxes) {
      const ar = (tb[2] - tb[0]) * (tb[3] - tb[1]);
      if (!line && !front && overlap(qb, tb) >= 0.5 * ar) return `print on its own ${Q.kind} ${Q.id}`;
      const pad = 0.6 * px, tx = [tb[0] - pad, tb[1] - pad, tb[2] + pad, tb[3] + pad];
      if (overlap(qb, tx) > 0) { B.decor.push(Q.id); break; }
    }
  }
  B.picture = legPicture(B, t, cam, ub);
  return '';
}
// is a PICTURE (a photo, a cut-out, footage) behind the text? On a ground the skill generates itself (a gambit poster
// field, an ink card, a gradient) its colours are designed and fixed: it is fitted but its contrast is not changed
function legPicture(B, t, cam, ub) {
  const vis = visRoots(t, cam);
  const i0 = Math.min(...B.L.map(L => { const i = vis.indexOf(rootOf(L)); return i < 0 ? 1e9 : i; })), area = Math.max(1, (ub[2] - ub[0]) * (ub[3] - ub[1]));
  let pic = false;
  const look = L => { if (pic) return;
    if (L.kind === 'group') { for (const c of L.children) if (!c._dead && lstate(c, t, cam)) look(c); return; }
    if (!(L.kind === 'image' || L.kind === 'video') || !L._st || L._st.op < 0.3 || L._w === undefined) return;
    const p = boxParts(L, t, cam, _lgv); if (p && overlap(boxOf(p), ub) >= 0.15 * area) pic = true; };
  for (let i = 0; i < Math.min(i0, vis.length); i++) look(vis[i]);
  if (i0 >= vis.length) for (const L of vis) look(L);                // not sortable: anything on screen counts
  return pic;
}
// 1. FIT: the block's union box over its life inside the title-safe area — one scale (about the anchor; several layers:
// about the block's anchor point) + one constant screen shift
function legFit(B, mode, rec, changed) {
  const s = LEG.safe, SX0 = s * W, SX1 = (1 - s) * W, SY0 = s * H, SY1 = (1 - s) * H, multi = B.L.length > 1, cam = {}, cam2 = {};
  let piv = null;
  NOCULL = true;
  try {
    if (multi) { camAt(B.a, cam); const u = [1e9, 1e9, -1e9, -1e9];
      for (const L of B.L) { const p = frozen(L, B.a, () => boxParts(L, B.a, cam, _lgs)); if (p) uni(u, boxOf(p)); }
      const an = B.L[0].anchor, ps = [mix(u[0], u[2], an[0]), mix(u[1], u[3], an[1])];
      piv = new Map(B.L.map(L => [L, L.space === 'screen' ? ps : unproject(cam, ps[0], ps[1], kz(L, B.a))])); }
    const SM = [], n = Math.max(3, Math.ceil((B.t1 - B.a) * 15)), ua = [1e9, 1e9, -1e9, -1e9]; let pxa = 0;
    for (let i = 0; i <= n; i++) {
      const t = B.a + (B.t1 - B.a) * i / n, t2 = Math.min(D, t + 1 / 30); camAt(t, cam); camAt(t2, cam2);
      for (const L of B.L) {
        if (t < L.in - 1e-6 || t > L.out + 1e-6) continue;
        const p = frozen(L, B.a, () => boxParts(L, t, cam, _lgs)); if (!p || p.op < 0.03) continue;
        const b = boxOf(p); if (b[2] < 0 || b[0] > W || b[3] < 0 || b[1] > H) continue;          // off screen: not seen
        const q = frozen(L, B.a, () => boxParts(L, t2, cam2, _lgv));
        if (q && Math.hypot(q.ax - p.ax, q.ay - p.ay) / Math.max(1e-3, t2 - t) > LEG.whip) continue;   // a whip / transition
        let P = [p.ax, p.ay];
        if (piv) { const w = piv.get(L), sh = [L.K.shx ? kv(L.K.shx, B.a, L.shift[0]) : L.shift[0], L.K.shy ? kv(L.K.shy, B.a, L.shift[1]) : L.shift[1]];
          if (L.space === 'screen') P = [w[0] + sh[0], w[1] + sh[1]];
          else { const o = project(cam, w[0], w[1], p.z, {}); P = [o.x + sh[0], o.y + sh[1]]; } }
        SM.push({ p, P });
        if (i === 0) { uni(ua, b); pxa = Math.max(pxa, L._text.size * p.k); }
      }
    }
    if (!SM.length) { rec.fit = 'never on screen'; return; }
    const U = f => { const u = [1e9, 1e9, -1e9, -1e9];
      for (const { p, P } of SM) { const cx = P[0] + f * (p.ax - P[0]), cy = P[1] + f * (p.ay - P[1]);
        uni(u, [cx + f * p.ex0, cy + f * p.ey0, cx + f * p.ex1, cy + f * p.ey1]); }
      return u; };
    const inS = u => u[0] >= SX0 - 0.5 && u[2] <= SX1 + 0.5 && u[1] >= SY0 - 0.5 && u[3] <= SY1 + 0.5;
    const inF = u => u[0] >= 0.01 * W - 0.5 && u[2] <= 0.99 * W + 0.5 && u[1] >= 0.01 * H - 0.5 && u[3] <= 0.99 * H + 0.5;   // 1 %: not chopped
    const L0 = B.L[0], u1 = U(1), title = B.L.some(L => L.tags.includes('title') || L.tags.includes('name'));
    const oneLine = multi ? (ua[3] - ua[1] < 1.7 * pxa) : L0._text.lines.length === 1;
    const maxW = (oneLine ? (title ? LEG.w_title : LEG.w_line) : 1 - 2 * s) * W, maxH = (1 - 2 * s) * H;
    const fits = f => { const u = U(f); return u[2] - u[0] <= maxW + 0.5 && u[3] - u[1] <= maxH + 0.5; };
    rec.box_before = u1.map(Math.round); rec.safe_before = inS(u1); rec.inside_before = inF(u1);
    rec.size = [r2(fin(L0.size, 90)), r2(fin(L0.size, 90))]; rec.scale = 1; rec.shift = [0, 0];
    rec.box = rec.box_before; rec.safe = rec.safe_before; rec.inside = rec.inside_before;
    if (mode !== 'on') return;
    if (B.decor && B.decor.length && !(fits(1) && inS(u1))) { rec.fit = `kept: drawn with ${B.decor.slice(0, 3).join(', ')}`; return; }
    if (B.paint && !(fits(1) && inS(u1))) { rec.fit = `kept: painted by ${B.paint}`; return; }
    let f = 1;
    if (!fits(1)) {
      if (!fits(LEG.min_scale)) { f = LEG.min_scale; rec.too_big = true; }
      else { let lo = LEG.min_scale, hi = 1; for (let i = 0; i < 22; i++) { const m = (lo + hi) / 2; if (fits(m)) lo = m; else hi = m; } f = lo; }
    }
    const uf = U(f), mv = (a0, a1, lo, hi) => a1 - a0 > hi - lo ? (lo + hi) / 2 - (a0 + a1) / 2 : a0 < lo ? lo - a0 : a1 > hi ? hi - a1 : 0;
    const dx = mv(uf[0], uf[2], SX0, SX1), dy = mv(uf[1], uf[3], SY0, SY1);
    const ub = [uf[0] + dx, uf[1] + dy, uf[2] + dx, uf[3] + dy];
    rec.box = ub.map(Math.round); rec.safe = inS(ub); rec.inside = inF(ub);
    rec.size[1] = r2(fin(L0.size, 90) * f); rec.scale = r2(f); rec.shift = [Math.round(dx), Math.round(dy)];
    if (f >= 0.9999 && Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) return;
    for (const L of B.L) {
      L.scale *= f;
      if (piv && f < 0.9999 && !L.K.x && !L.K.y) { const w = piv.get(L); L.X = w[0] + f * (L.X - w[0]); L.Y = w[1] + f * (L.Y - w[1]); }
      const add = (keys, d) => keys.map(k => ({ t: k.t, v: typeof k.v === 'number' ? k.v + d : k.v, e: k.e }));
      if (L.K.shx) L.K.shx = add(L.K.shx, dx); if (L.K.shy) L.K.shy = add(L.K.shy, dy);
      L.shift = [L.shift[0] + (L.K.shx ? 0 : dx), L.shift[1] + (L.K.shy ? 0 : dy)];
      changed.push(L);
    }
  } finally { NOCULL = false; }
}
function legPrep() {                                               // before prep(): the free texts, fitted (geometry only)
  LEGB = []; LEGREP = []; LEGSKIP = [];
  const mode = legMode(); if (mode === 'off') return;
  const changed = [];
  for (const B of legBlocks()) {
    try {
      const why = legFree(B);
      if (why) { LEGSKIP.push({ id: B.L[0].id, why }); continue; }
      const txt = B.L.map(L => L._text.lines.join(' ')).join(' ');
      B.rec = { id: B.L[0].id, skill: B.L[0]._skill || '', text: txt.length > 64 ? txt.slice(0, 63) + '…' : txt };
      if (B.L.length > 1) B.rec.layers = B.L.map(L => L.id);
      legFit(B, mode, B.rec, changed); LEGB.push(B);
    } catch (e) { warn(`legible ${B.L[0].id}: ${e}`); }
  }
  if (changed.length) prescan(changed);
}
// 2. CONTRAST — measured on the rendered frame
function pct(h, n, q) { const want = q * n; let c = 0; for (let i = 0; i < h.length; i++) { c += h[i]; if (c >= want) return (i + 0.5) / h.length; } return 1; }
function dilate(src, w, h, r) {                                    // binary box dilation (separable prefix sums)
  const tmp = new Uint8Array(w * h), out = new Uint8Array(w * h), acc = new Int32Array(Math.max(w, h) + 1);
  for (let y = 0; y < h; y++) { const o = y * w; acc[0] = 0; for (let x = 0; x < w; x++) acc[x + 1] = acc[x] + src[o + x];
    for (let x = 0; x < w; x++) tmp[o + x] = acc[Math.min(w, x + r + 1)] - acc[Math.max(0, x - r)] > 0 ? 1 : 0; }
  for (let x = 0; x < w; x++) { acc[0] = 0; for (let y = 0; y < h; y++) acc[y + 1] = acc[y] + tmp[y * w + x];
    for (let y = 0; y < h; y++) out[y * w + x] = acc[Math.min(h, y + r + 1)] - acc[Math.max(0, y - r)] > 0 ? 1 : 0; }
  return out;
}
function glyphFill(x, L, M) {                                      // its letters, plain white, exactly where drawText puts them
  const T = L._text, ax = L.anchor[0] * T.bw, ay = L.anchor[1] * T.bh;
  x.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); x.font = fontStr(L, T.size); x.letterSpacing = `${T.track}px`;
  x.textBaseline = 'alphabetic'; x.fillStyle = '#FFFFFF'; x.globalAlpha = 1;
  T.lines.forEach((s, i) => { const lw = x.measureText(s).width, al = L.align || 'left';
    const ox = (al === 'center' ? (T.bw - lw) / 2 : al === 'right' ? T.bw - lw : 0) + fin((L.indent || [])[i], 0);
    x.fillText(s, ox - ax, T.asc + i * T.size * T.lead - ay); });
}
function cutFront(x, B, t, cam) {                                  // what is drawn IN FRONT of the text hides its letters
  const vis = visRoots(t, cam);
  const i0 = Math.max(...B.L.map(L => vis.indexOf(rootOf(L)))); if (i0 < 0) return;
  const cut = L => {
    if (L.kind === 'group') { for (const c of L.children) if (!c._dead && lstate(c, t, cam)) cut(c); return; }
    if (!(L.kind === 'image' || L.kind === 'procedural') || !L._tex || !L._st || L._st.op < 0.3) return;
    const M = L._st.M; x.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); x.globalAlpha = cl(L._st.op);
    x.drawImage(L._tex.base, -L.anchor[0] * L._w, -L.anchor[1] * L._h, L._w, L._h); };
  x.globalCompositeOperation = 'destination-out';
  for (let i = i0 + 1; i < vis.length; i++) cut(vis[i]);
  x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
}
function legGrab(B, tm) {                                         // the text's region of the frame just drawn (core time tm)
  const cam = camAt(tm, _lgc), u = [1e9, 1e9, -1e9, -1e9], sts = []; let px = 0;
  for (const L of B.L) { const p = boxParts(L, tm, cam, _lgs); if (!p || p.op < 0.05) continue; sts.push([L, p.M]); uni(u, boxOf(p)); px = Math.max(px, L._text.size * p.k); }
  if (!sts.length) return null;
  const pad = Math.round(0.35 * px), rx = cl(Math.floor(u[0] - pad), 0, W), ry = cl(Math.floor(u[1] - pad), 0, H);   // field: ⅓ em
  const rw = cl(Math.ceil(u[2] + pad), 0, W) - rx, rh = cl(Math.ceil(u[3] + pad), 0, H) - ry; if (rw < 8 || rh < 8) return null;
  X.setTransform(1, 0, 0, 1, 0, 0);
  return { tm, cam, sts, px, rx, ry, rw, rh, F: X.getImageData(rx, ry, rw, rh).data };
}
async function legMeasure(B, t) {
  // on the frame as shipped: a pack that wraps XC.frame (the GAMBIT / INTEL-C finish, SHOWCASE pre-passes) draws its look
  // over the core frame and its pose clock may move the time — the letters are masked where the core last drew (LASTT).
  // When the wrapped frame dims or lights the LETTERS themselves (a black dip, an iris closing over them, a flash: a
  // transition, not the look) the core frame is measured instead
  let r = frame(t); if (r && r.then) await r;
  const gc = legGrab(B, LASTT); let m = gc && legStats(B, gc, t);
  if (frameWrapped()) {
    r = XC.frame(t); if (r && r.then) await r;
    const gw = legGrab(B, LASTT), mw = gw && legStats(B, gw, t), k = mw && m ? (mw.gY + 0.05) / (m.gY + 0.05) : 1;
    if (mw && k > 0.7 && k < 1.43) m = mw;
  }
  return m || null;
}
function legStats(B, g, t) {                                       // letters / ring / field luminance → contrast
  const { tm, cam, sts, px, rx, ry, rw, rh, F } = g;
  if (!MK) { MK = mkCanvas(W, H); MKX = MK.getContext('2d', { willReadFrequently: true }); }
  MKX.setTransform(1, 0, 0, 1, 0, 0); MKX.globalCompositeOperation = 'source-over'; MKX.globalAlpha = 1; MKX.clearRect(0, 0, W, H);
  for (const [L, M] of sts) glyphFill(MKX, L, M);
  cutFront(MKX, B, tm, cam); MKX.setTransform(1, 0, 0, 1, 0, 0);
  const A = MKX.getImageData(rx, ry, rw, rh).data, n = rw * rh, G = new Uint8Array(n);
  for (let i = 0; i < n; i++) G[i] = A[i * 4 + 3] >= 128 ? 1 : 0;
  const rr = Math.round(cl(px * 0.06, 3, 12)), e = Math.max(1, Math.round(px * 0.02));
  const D1 = dilate(G, rw, rh, 1), Dr = dilate(G, rw, rh, rr + 1), NB = 1024;
  const hg = new Float64Array(NB), hr = new Float64Array(NB), hf = new Float64Array(NB); let ng = 0, nr = 0, nf = 0;
  for (let y = 0; y < rh; y++) for (let x = 0; x < rw; x++) {
    const i = y * rw + x, j = i * 4, Y = 0.2126 * LIN[F[j]] + 0.7152 * LIN[F[j + 1]] + 0.0722 * LIN[F[j + 2]], b = Math.min(NB - 1, Math.floor(Y * NB));
    if (G[i]) { if (A[j + 3] >= 235 && x >= e && x < rw - e && y >= e && y < rh - e && G[i - e] && G[i + e] && G[i - e * rw] && G[i + e * rw]) { hg[b]++; ng++; } }
    else if (!D1[i] && Dr[i]) { hr[b]++; nr++; }
    else if (!Dr[i]) { hf[b]++; nf++; }
  }
  if (ng < 30 || nr < 30) return null;
  if (!B.pol) B.pol = pct(hg, ng, 0.5) >= pct(nf ? hf : hr, nf || nr, 0.5) ? 'light' : 'dark';
  let gY, rY, fY;
  if (B.pol === 'light') { gY = pct(hg, ng, 0.2); rY = pct(hr, nr, 0.6); fY = nf ? pct(hf, nf, 0.75) : rY; }   // a glow fades out: ring P60
  else { gY = pct(hg, ng, 0.8); rY = pct(hr, nr, 0.5); fY = nf ? pct(hf, nf, 0.25) : rY; }
  const C = (a, b) => B.pol === 'light' ? (a + 0.05) / (b + 0.05) : (b + 0.05) / (a + 0.05);
  return { t, edge: C(gY, rY), field: C(gY, fY), gY, rY, fY, px };
}
function legScrim(m, pol, cur, y = m.fY, target = LEG.field) {    // the darkening (lightening) that brings y (field / ring) to target
  if (pol === 'light') { const want = (m.gY + 0.05) / target - 0.05, y0 = y / Math.pow(Math.max(0.05, 1 - cur), 2.2);
    if (want <= 0.002) return LEG.scrim_max; return cl(1 - Math.pow(Math.min(1, want / Math.max(1e-4, y0)), 1 / 2.2) + 0.06, 0, LEG.scrim_max); }
  const want = target * (m.gY + 0.05) - 0.05; if (want >= 0.85) return LEG.scrim_max;
  return cl((want - y) / Math.max(0.05, 0.85 - y) + cur + 0.06, 0, LEG.scrim_max);
}
function legSprite(B) {                                            // the feathered oval: a blurred superellipse, built once
  const t = B.a, cam = camAt(t, _lgc2), u = [1e9, 1e9, -1e9, -1e9];
  const on = B.L.filter(L => lstate(L, t, cam)), host = on.slice().sort(byDepth)[0] || B.L[0]; B.host = host;   // drawn first
  for (const L of on) { const p = boxParts(L, t, cam, _lgw); if (p) uni(u, boxOf(p)); }
  const st = lstate(host, t, cam, _lgw); if (!st || u[0] > u[2]) return;
  const loc = [[u[0], u[1]], [u[2], u[1]], [u[0], u[3]], [u[2], u[3]]].map(p => invM(st.M, p)).filter(Boolean); if (loc.length < 4) return;
  const lx0 = Math.min(...loc.map(p => p[0])), lx1 = Math.max(...loc.map(p => p[0])), ly0 = Math.min(...loc.map(p => p[1])), ly1 = Math.max(...loc.map(p => p[1]));
  const sz = fin(host._text.size, 90), A = (lx1 - lx0) / 2 + 0.4 * sz, Bv = (ly1 - ly0) / 2 + 0.42 * sz, sig = 0.36 * sz, pad = 2.6 * sig;
  const wl = 2 * (A + pad), hl = 2 * (Bv + pad), q = Math.min(1, 720 / wl, 400 / hl);
  const c0 = mkCanvas(wl * q, hl * q), x0 = ctx2(c0), cx = c0.width / 2, cy = c0.height / 2, N = 2.6;
  x0.beginPath();
  for (let i = 0; i <= 120; i++) { const a = i / 120 * TAU, co = Math.cos(a), si = Math.sin(a);
    const px = cx + A * q * Math.sign(co) * Math.pow(Math.abs(co), 2 / N), py = cy + Bv * q * Math.sign(si) * Math.pow(Math.abs(si), 2 / N);
    i ? x0.lineTo(px, py) : x0.moveTo(px, py); }
  x0.closePath(); x0.fillStyle = B.pol === 'dark' ? '#F3EEE4' : '#000000'; x0.fill();
  const c = mkCanvas(c0.width, c0.height), x = ctx2(c); x.filter = `blur(${(sig * q).toFixed(2)}px)`; x.drawImage(c0, 0, 0); x.filter = 'none';
  flush(c); STATS.tex_px += c.width * c.height;
  B.spr = c; B.sbox = [(lx0 + lx1) / 2 - wl / 2, (ly0 + ly1) / 2 - hl / 2, wl, hl];
}
function drawScrim(ctx, L, st, t, cam) {                           // under the host's letters, following it; fades in with them
  const B = L._scrimB; if (!B || !B.spr || !(B.scrim > 0.004)) return;
  let vis = 0;
  for (const Q of B.L) { const s2 = Q === L ? st : lstate(Q, t, cam || CAM, _lgw); if (!s2) continue;
    vis = Math.max(vis, s2.op * Math.pow(cl(unitVis(Q, t)[0]), 0.6)); }
  const a = cl(B.scrim * vis); if (a <= 0.003) return;
  const M = st.M, b = B.sbox, op = ctx.globalCompositeOperation;
  ctx.setTransform(M[0], M[1], M[2], M[3], M[4], M[5]); ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = a;
  ctx.drawImage(B.spr, b[0], b[1], b[2], b[3]); ctx.globalAlpha = 1; ctx.globalCompositeOperation = op;
}
function legApply(B, fix) {
  const col = B.pol === 'dark' ? '#F3EEE4' : '#000000';
  for (const L of B.L) {
    if (fin(L._halo, 0) === fix.halo && fin(L._glowK, 1) === fix.glow_k && (L._haloCol || col) === col) continue;
    L._halo = fix.halo; L._glowK = fix.glow_k; L._haloCol = col;
    for (const k of Object.keys(TEX)) if (k.startsWith(`txt:${L.id}:`)) { delete TEX[k]; STATS.textures--; }
    prepText(L);
  }
  B.scrim = fix.scrim;
  if (fix.scrim > 0.004 && !B.spr) legSprite(B);
  if (B.host) B.host._scrimB = fix.scrim > 0.004 && B.spr ? B : null;
}
async function legContrast(B, mode, rec) {
  const a = B.a, b = Math.min(B.b, D - 1 / 60), fr = t => Math.round(cl(t, 0, Math.max(0, D - 1 / 60)) * FPS) / FPS;
  const ts = b - a < 0.6 ? [fr((a + b) / 2)] : [fr(a + 0.12 * (b - a)), fr(b - 0.04 * (b - a))];
  const meas = async () => { let w = null;
    for (const t of ts) { const m = await legMeasure(B, t); if (!m) continue;
      if (!w) w = Object.assign({}, m); else { if (m.edge < w.edge) Object.assign(w, { edge: m.edge, gY: m.gY, rY: m.rY });
        if (m.field < w.field) Object.assign(w, { field: m.field, fY: m.fY }); w.px = Math.max(w.px, m.px); } }
    return w; };
  rec.t = ts; rec.target = [LEG.edge, LEG.field];
  const m0 = await meas();
  if (!m0) { rec.edge = rec.field = null; return; }
  rec.polarity = B.pol; rec.px = Math.round(m0.px);
  rec.edge = [r2(m0.edge), r2(m0.edge)]; rec.field = [r2(m0.field), r2(m0.field)];
  const fix = { scrim: 0, halo: 0, glow_k: 1 }, tol = LEG.tol, ok = m => m.edge >= LEG.edge * tol && m.field >= LEG.field * tol;
  rec.fix = fix;
  if (!B.picture) { rec.ground = 'designed'; return; }              // its own designed ground: measured, never changed
  if (B.paint) { rec.ground = 'painted'; return; }                 // painted letters (a halo would take the paint): measured
  if (mode !== 'on' || ok(m0)) return;
  if (m0.edge < LEG.edge * tol) { fix.halo = m0.edge < 2.2 ? 0.7 : 0.5; fix.glow_k = 0.35; }
  if (m0.field < LEG.field * tol) fix.scrim = r2(legScrim(m0, B.pol, 0));
  const glow = B.L.some(L => glowSpec(L.glow, L.color)), low = m => m.edge < LEG.edge * tol, same = (a, b) => a && a.scrim === b.scrim && a.halo === b.halo && a.glow_k === b.glow_k;
  let m = m0, applied = null;
  for (let i = 0; i < 12; i++) {                                   // halo ≤ 3 steps, glow ≤ 2, scrim ≤ 6: it always ends
    legApply(B, fix); applied = Object.assign({}, fix); m = (await meas()) || m;
    if (ok(m)) break;
    let more = false;
    if (low(m)) {
      if (fix.halo < LEG.halo_max) { fix.halo = r2(Math.min(LEG.halo_max, Math.max(0.5, fix.halo + 0.2))); more = true; }
      if (glow && fix.glow_k > 0.13) { fix.glow_k = r2(Math.max(0.12, fix.glow_k * 0.45)); more = true; } }
    if ((m.field < LEG.field * tol || (low(m) && !more)) && fix.scrim < LEG.scrim_max) {
      const want = Math.max(legScrim(m, B.pol, fix.scrim), low(m) ? legScrim(m, B.pol, fix.scrim, m.rY, LEG.edge) : 0);   // edge: the ring too
      fix.scrim = r2(Math.min(LEG.scrim_max, Math.max(fix.scrim + 0.1, want))); more = true; }
    if (!more) break;
  }
  if (!same(applied, fix)) { legApply(B, fix); m = (await meas()) || m; }   // the last step is measured too
  if (ok(m) && fix.scrim > 0.1 && m.field > LEG.field * 1.1) {     // stepped past the target: as little darkening as reads
    const keep = Object.assign({}, fix); fix.scrim = r2(fix.scrim * 0.75); legApply(B, fix);
    const m2 = await meas(); if (m2 && ok(m2)) m = m2; else { Object.assign(fix, keep); legApply(B, fix); }
  }
  rec.edge[1] = r2(m.edge); rec.field[1] = r2(m.field); rec.px = Math.round(m.px);
  rec.fix = { scrim: r2(fix.scrim), halo: r2(fix.halo), glow_k: r2(fix.glow_k) };
}
async function legPass() {                                         // after prep(): measure, fix, report
  const mode = legMode(); if (mode === 'off') return;
  for (const B of LEGB) {
    const rec = B.rec;
    try { await legContrast(B, mode, rec); } catch (e) { rec.err = String(e && e.message || e).slice(0, 160); }
    const why = [], fixed = rec.fix && (rec.fix.scrim > 0 || rec.fix.halo > 0);
    if (rec.inside === false) why.push('runs off the frame (its letters are cut by the frame edge)');
    else if (rec.safe === false) rec.warn = 'inside the 5 % title-safe margin';
    if (rec.too_big) why.push(`too big for the frame even at ${Math.round(LEG.min_scale * 100)} % of its size`);
    if (rec.edge && rec.ground !== 'designed' && rec.edge[1] < LEG.edge * LEG.tol) why.push(`letters melt into the picture (${rec.edge[1]}:1 at their edges, needs ${LEG.edge}:1${fixed ? ' even with a halo and a soft local shadow' : ''})`);
    if (rec.field && rec.ground !== 'designed' && rec.field[1] < LEG.field * LEG.tol) why.push(`the picture behind it is too ${rec.polarity === 'dark' ? 'dark' : 'bright'} (${rec.field[1]}:1, needs ${LEG.field}:1)`);
    rec.pass = !why.length; if (why.length) rec.why = why.join('; ');
    LEGREP.push(rec);
  }
}

// ── page entry points ──────────────────────────────────────────────────────────────────────────────────────────
function build() {
  const t0 = performance.now();
  C = mkCanvas(W, H); C.className = 'full'; scene.appendChild(C); X = C.getContext('2d');
  A = mkCanvas(W, H); AX = A.getContext('2d');
  for (const id of ['ground', 'vig', 'grain']) { const e = document.getElementById(id); if (e) e.style.display = 'none'; }
  document.documentElement.style.background = '#000'; document.body.style.background = '#000';
  const imgs = S.images || {}, info = S.image_info || {};
  window.__wait = Promise.all(Object.keys(imgs).map(k => new Promise(res => {
    const im = new Image();
    im.onload = () => { const done = () => { SRC[k] = { el: im, w: im.naturalWidth, h: im.naturalHeight,
      alpha: info[k] && info[k].alpha !== undefined ? !!info[k].alpha : /^data:image\/(png|webp)/.test(String(imgs[k]).slice(0, 20)) }; res(); };
      (im.decode ? im.decode() : Promise.resolve()).then(done, done); };
    im.onerror = () => { warn(`image ${k} did not load`); res(); }; im.src = imgs[k]; })))
    .then(() => { expandAll(); resolve(); prescan(); legPrep(); prep();
      return Promise.all(VIDS.map(o => o.v._ready.catch(() => null))); })
    .then(() => legPass().catch(e => warn(`legible: ${e}`)))
    .then(() => { STATS.layers = ALL.length; STATS.build_ms = Math.round(performance.now() - t0);
      window.__xc = { stats: STATS, sfx: SFX, warn: STATS.warn, legible: LEGREP, legible_skipped: LEGSKIP,
        layers: ALL.map(L => ({ id: L.id, kind: L.kind, in: L.in, out: isFinite(L.out) ? L.out : null, z: L.z, tags: L.tags })) }; })
    .catch(e => { window.__err = window.__err || String(e && e.stack || e); });
}
// adaptive motion blur INSIDE one kits sub-frame: kits.render averages SHUTTER (3) sub-frames 1/180 s apart; a fast
// move (an occluder pan, a tilt, a slide-in) would show 3 sharp copies. When something on screen travels more than
// ~2.5 px in that 1/180 s, the frame is drawn k times across it and averaged (running mean, exact for opaque frames).
const SUBDT = 1 / (FPS * 3 * 2), _m0 = { M: [0, 0, 0, 0, 0, 0] }, _m1 = { M: [0, 0, 0, 0, 0, 0] }, _c1 = {};
let ACC = null, ACX = null;
function motionSamples(t) {
  if (S.motion_blur === false) return 1;
  const c0 = camAt(t, {}), c1 = camAt(t + SUBDT, _c1); let disp = 0;
  const scan = list => { for (const L of list) {
    if (L.kind === 'group') { scan(L.children); continue; }
    if (L.kind === 'particles' || L.kind === 'fill' || L.kind === 'dots' || L._dead) continue;
    const a = lstate(L, t, c0, _m0); if (!a || a.op < 0.05) continue; const b = lstate(L, t + SUBDT, c1, _m1); if (!b) continue;
    const ext = Math.max(L._w || 0, L._h || 0) * 0.5;
    let d = Math.hypot(b.M[4] - a.M[4], b.M[5] - a.M[5]) + Math.abs(b.k - a.k) * ext;
    if (L.mask && L.mask.type === 'wipe') { const g0 = wipeGeom(L.mask, t), g1 = wipeGeom(L.mask, t + SUBDT); if (g0.p > 0 && g0.p < 1) d = Math.max(d, Math.abs(g1.e - g0.e)); }
    if (d > disp) disp = d; } };
  scan(ROOT);
  return Math.max(1, Math.min(fin(S.motion_blur_max, 6), Math.ceil(disp / fin(S.motion_blur_px, 3))));
}
function drawWorld(ctx, t) {
  const cam = camAt(t, CAM);
  if (DOFK) DOF.focus = kv(DOFK, t, DOF.focus0);
  resetCtx(ctx); ctx.fillStyle = S.background || '#000'; ctx.fillRect(0, 0, W, H);
  drawList(ctx, ROOT, t, cam, 0, 1);
}
function render(t) {
  const k = motionSamples(t);
  if (k <= 1) { drawWorld(AX, t); postFX(X, A, t); return; }
  if (!ACC) { ACC = mkCanvas(W, H); ACX = ACC.getContext('2d'); }
  for (let i = 0; i < k; i++) {
    drawWorld(AX, t + SUBDT * i / k);
    ACX.setTransform(1, 0, 0, 1, 0, 0); ACX.globalCompositeOperation = 'source-over'; ACX.globalAlpha = 1 / (i + 1); ACX.drawImage(A, 0, 0);
  }
  ACX.globalAlpha = 1;
  postFX(X, ACC, t);
}
const HOOK = { time: [], pre: [], post: [] };                    // packs: t → t' (stepping), per-frame work, extra post passes
let LASTT = 0;                                                     // the core time the last frame() drew (legibility masks)
function frame(t) {
  t = Math.max(0, +t || 0);
  if (S.step_fps > 0) t = Math.floor(Math.floor(t * FPS + 1e-3) * S.step_fps / FPS + 1e-6) / S.step_fps;   // on twos / threes
  for (const f of HOOK.time) t = f(t);
  LASTT = t;
  for (const f of HOOK.pre) f(t);
  const done = () => { for (const f of HOOK.post) f(t, X); };
  if (VIDS.length) { const ps = VIDS.map(o => seekVid(o, t)).filter(Boolean); if (ps.length) return Promise.all(ps).then(() => { render(t); done(); }); }
  render(t); done();
}
// stills: the real cost of a frame (the canvas is flushed: Chromium records 2D calls and rasterises lazily)
function measure(t) {
  const t0 = performance.now(), r = frame(t);
  const fin_ = () => { X.getImageData(0, 0, 1, 1); return performance.now() - t0; };
  return r && r.then ? r.then(fin_) : fin_();
}
Object.assign(U, { cl, mix, sg, fin, hash, rng, strHash, rgb, rgba, mixCol, colStr, ease, EASE, kv, normKeys, splice });
// debugging: a layer's resolved fields (no canvases)
function inspect(id) { const L = LBYID[id]; if (!L) return null; const o = {};
  for (const k of ['id', 'kind', 'src', 'z', 'X', 'Y', '_w', '_h', 'kmax', '_kref', 'in', 'out', 'anchor', 'at', 'at_t', 'order', 'tags', '_exact', '_blurConst'])
    o[k] = L[k] === Infinity ? 'inf' : L[k];
  o.info = L.src ? imgInfo(L.src) : null; o.tex = L._tex ? [L._tex.bw, L._tex.bh] : null; return o; }
// profiling: ms per drawn layer (each one flushed) + the post pass, for one frame
function profile(t) {
  PROF = []; const cam = camAt(t, CAM); resetCtx(AX); AX.fillStyle = S.background || '#000'; AX.fillRect(0, 0, W, H); AX.getImageData(0, 0, 1, 1);
  drawList(AX, ROOT, t, cam, 0, 1); const t0 = performance.now(); postFX(X, A, t); X.getImageData(0, 0, 1, 1);
  PROF.push(['post', +(performance.now() - t0).toFixed(2)]); const r = PROF; PROF = null; return r;
}
// tests: every skill expanded with its defaults in a sandbox (the scene is not touched) → {id: {ok, layers, camera, err}}
function selftest() {
  const out = {}, saved = ALL; ALL = [];
  try {
    const E = makeE(); E.sandbox = true;
    for (const id of Object.keys(SKILL)) {
      const sk = SKILL[id];
      try { const nd = Object.assign(JSON.parse(JSON.stringify(sk.params || {})), { skill: id, t: 0.5, dur: sk.dur || 1, id: 'selftest_' + id });
        const r = sk.expand(nd, E) || {};
        out[id] = { ok: true, layers: (r.layers || []).length, camera: (r.camera || []).length, post: Object.keys(r.post || {}), sfx: (r.sfx || []).length,
          family: sk.family || '', has_params: !!sk.params, dur: sk.dur };
      } catch (e) { out[id] = { ok: false, err: String(e && e.stack || e).slice(0, 400) }; }
    }
  } finally { ALL = saved; }
  return out;
}
// ── shutter need: how far the picture moves while kits' shutter is open (2026-10-15, speed) ─────────────────────────
// kits.py draws every XCOMP frame as SHUTTER sub-frames (k/30 + j/180) and averages them for motion blur. Where the
// content moves less than ~0.75 px from one sub-frame to the next, the average looks the same as the middle sub-frame
// alone (xedit/fastshutter.py, FRONTIER_XCOMP_FAST_SHUTTER). Nothing here draws or changes a frame.
// shutterNeed(times) → {px, seg, cut, cutseg, opaque, n} for the sub-frame times of one output frame:
//   seg[i]    the longest screen travel (px) from sample i to i+1 of any visible point of a visible core layer: its
//             quad clipped to the frame, a wipe / iris / rect mask edge, a text unit's reveal motion + streak /
//             glint, a draw-on tip, particles (parallax + spin), a leak;  px = the longest path over all samples
//   cutseg[i] something pops in or out between sample i and i+1 (a layer's in / out — a cut): the sub-frame average
//             is a dissolve there, so that side needs its sub-frame;  cut = why. Changes IN PLACE are blur-free (the
//             average would only cross-fade them): a typed glyph, a counting number, a marker swipe behind words.
//   opaque    what the transform math cannot see (a pixel check or the full shutter decides): 'pack:frame' (a pack
//             wraps XC.frame: its clock is unknown here, seg / cut are then only hints), 'pack:pre' / 'pack:post'
//             (pack frame passes: dynamic canvases, screen passes), 'video', 'dots'
//   n         visible layers looked at
// The times go through the core's own clock (S.step_fps + HOOK.time) like frame() does (a pack time hook run here is
// run again by the next frame()). frameKey(t) → that clock's time when the core alone decides the picture (no pack
// wraps XC.frame), else null: equal keys ⇒ identical frames, so a held pose is drawn once.
// XC.MOTION: a pack that draws outside the core's layers (a HOOK.pre / HOOK.post pass, a dynamic canvas, an XC.frame
// wrapper) may account for it: XC.MOTION.push({name, covers: [the hook / wrapper functions it accounts for],
// need(ts, raw) → {seg: [px per segment], cutseg: [bool per segment], opaque: bool}}) — ts = the sub-frame times on the
// core clock (what its hooks are called with), raw = as asked. Covered functions no longer make the frame opaque;
// the pack's numbers join the core's. Nothing registers today (2026-10-15): every pack pass reads as opaque.
const MOTION = [];
function mapTime(t) {
  t = Math.max(0, +t || 0);
  if (S.step_fps > 0) t = Math.floor(Math.floor(t * FPS + 1e-3) * S.step_fps / FPS + 1e-6) / S.step_fps;
  for (const f of HOOK.time) t = f(t);
  return t;
}
const frameWrapped = () => { try { return XC.frame !== frame; } catch (e) { return true; } };
function frameKey(t) { return frameWrapped() ? null : mapTime(t); }
// XC.clock(t) = the core's own clock (step_fps + HOOK.time), for a pack whose XC.frame wrapper answers XC.frameKey itself
const SNM = 3;                                                     // px kept around the frame when clipping
function clipToFrame(poly) {                                       // a screen polygon ∩ [-m, W+m] × [-m, H+m]
  for (const [ax, v, s] of [[0, -SNM, 1], [0, W + SNM, -1], [1, -SNM, 1], [1, H + SNM, -1]]) {
    const out = [];
    for (let i = 0; i < poly.length; i++) {
      const a = poly[i], b = poly[(i + 1) % poly.length], da = s * (a[ax] - v), db = s * (b[ax] - v);
      if (da >= 0) out.push(a);
      if ((da >= 0) !== (db >= 0)) { const f = da / (da - db); out.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]); }
    }
    poly = out; if (!poly.length) break;
  }
  return poly;
}
const apM = (M, x, y) => [M[0] * x + M[2] * y + M[4], M[1] * x + M[3] * y + M[5]];
function invM(M, p) {                                              // screen point → local point under M (null: degenerate)
  const det = M[0] * M[3] - M[1] * M[2]; if (Math.abs(det) < 1e-12) return null;
  const x = p[0] - M[4], y = p[1] - M[5];
  return [(M[3] * x - M[2] * y) / det, (-M[1] * x + M[0] * y) / det];
}
const zeros = n => new Array(Math.max(0, n)).fill(0);
// per segment: the longest travel of a visible point of the local rect [x0, y0, w, h] under the sample matrices Ms
function rectSeg(Ms, x0, y0, w, h) {
  const n = Ms.length, out = zeros(n - 1), loc = [];
  for (const M of Ms) {                                            // the rect's visible part at each sample, in local px
    if (!M) continue;
    const q = clipToFrame([apM(M, x0, y0), apM(M, x0 + w, y0), apM(M, x0 + w, y0 + h), apM(M, x0, y0 + h)]);
    for (const p of q) { const l = invM(M, p); if (l) loc.push(l); }
  }
  for (const l of loc) for (let i = 0; i < n - 1; i++) {
    const A_ = Ms[i], B_ = Ms[i + 1]; if (!A_ || !B_) continue;
    const a = apM(A_, l[0], l[1]), b = apM(B_, l[0], l[1]), d = Math.hypot(b[0] - a[0], b[1] - a[1]); if (d > out[i]) out[i] = d;
  }
  return out;
}
const segOf = v => { const o = zeros(v.length - 1); for (let i = 1; i < v.length; i++) if (v[i] !== null && v[i - 1] !== null) o[i - 1] = Math.abs(v[i] - v[i - 1]); return o; };
const segMax = (a, b) => a.map((x, i) => Math.max(x, b[i] || 0));
const segAdd = (a, b) => a.map((x, i) => x + (b[i] || 0));
const segMul = (a, k) => a.map(x => x * k);
const scaleOfM = M => Math.max(Math.hypot(M[0], M[1]), Math.hypot(M[2], M[3]));
function maskSeg(m, ts) {
  const n = ts.length; if (!m) return zeros(n - 1);
  if (m.type === 'wipe') { const g = ts.map(t => wipeGeom(m, t)); if (!g.some(q => q.p > 0 && q.p < 1)) return zeros(n - 1); return segOf(g.map(q => q.e)); }
  if (m.type === 'iris') {
    const R = ts.map(t => kv(normKeys(m.r), t, 1) * Math.hypot(W, H) / 2), cx = segOf(ts.map(t => kv(normKeys(m.cx), t, 0.5) * W)), cy = segOf(ts.map(t => kv(normKeys(m.cy), t, 0.5) * H));
    return segAdd(segOf(R), cx.map((v, i) => Math.hypot(v, cy[i]))); }
  if (m.type === 'rect') {
    const f = (k, d, S_) => ts.map(t => kv(normKeys(m[k]), t, d) * S_), x = f('x', 0, W), y = f('y', 0, H), w = f('w', 1, W), h = f('h', 1, H);
    return [segOf(x), segOf(y), segOf(x.map((v, i) => v + w[i])), segOf(y.map((v, i) => v + h[i]))].reduce(segMax); }
  return zeros(n - 1);
}
const _snSt = [], _snCam = [], _snUs = [];
function snState(i) { return _snSt[i] || (_snSt[i] = { M: [0, 0, 0, 0, 0, 0] }); }
function snCam(i) { return _snCam[i] || (_snCam[i] = {}); }
function snUs(i) { return _snUs[i] || (_snUs[i] = {}); }
function textSeg(L, sts, ts, cutAt) {
  const T = L._text, n = ts.length; let out = zeros(n - 1); if (!T) return out;
  const ax = L.anchor[0] * T.bw, ay = L.anchor[1] * T.bh;
  if (T.unit === 'count') return out;                              // a counting number changes in place: blur-free
  for (const u of T.units) {
    const pts = [], ops = [];
    for (let i = 0; i < n; i++) {
      const st = sts[i]; if (!st) { pts.push(null); ops.push(0); continue; }
      const o = unitState(L, u, ts[i], snUs(i)), a = st.op * o.op; ops.push(a);
      if (a <= 0.003) { pts.push(null); continue; }
      const cx = u.x + u.w / 2 - ax + o.dx, cy = u.y + u.h / 2 - ay + o.dy, r = o.rot * DEG, cs = Math.cos(r) * o.sc, sn = Math.sin(r) * o.sc;
      pts.push([[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => { const lx = sx * u.w / 2, ly = sy * u.h / 2;
        return apM(st.M, cx + cs * lx - sn * ly, cy + sn * lx + cs * ly); }));
    }
    const on = pts.some(q => q && q.some(p => p[0] > -SNM && p[0] < W + SNM && p[1] > -SNM && p[1] < H + SNM)); if (!on) continue;
    for (let i = 0; i < n - 1; i++) {
      if (Math.abs(ops[i + 1] - ops[i]) > 0.25 && T.mode !== 'typewriter') cutAt(i, `glyph:${L.id}`);   // typing: in place
      if (pts[i] && pts[i + 1]) for (let c = 0; c < 4; c++) out[i] = Math.max(out[i], Math.hypot(pts[i + 1][c][0] - pts[i][c][0], pts[i + 1][c][1] - pts[i][c][1]));
    }
  }
  const s0 = sts.find(s => s), k = s0 ? scaleOfM(s0.M) : 1, rv = L.reveal || {};
  if (rv.streak && T.mode === 'word_blur') for (const u of T.units) { const a = fin(rv.t0, L.in) + u.idx * fin(rv.per, 0.33) - 0.04, d = fin(rv.streak_dur, 0.34);
    out = segMax(out, segMul(segOf(ts.map(t => sg(t, a, a + d))), u.w * 1.7 * k)); }
  if (L.glint) out = segMax(out, segMul(segOf(ts.map(t => Math.sin(t * 0.9))), T.size * 0.15 * k));
  return out;
}
function particleSeg(L, sts, ts, cams) {
  const par = L._parent || L, P = par._P, D0 = par._D0, n = ts.length, out = zeros(n - 1); if (!P) return out;
  const band = L._band;
  for (const p of P) {
    if (band && (p.z < band[0] || p.z >= band[1])) continue;
    let prev = null, r0 = null, on = false; const seg = zeros(n - 1);
    for (let i = 0; i < n; i++) {
      if (!sts[i]) { prev = null; continue; }
      const cam = cams[i], s = scaleAt(cam, p.z), tt = ts[i], sw = p.sway * Math.sin(TAU * p.hz * tt + p.ph);
      const wx = p.x0 + p.vx * tt + sw * Math.cos(p.dir + Math.PI / 2), wy = p.y0 + p.vy * tt + sw * Math.sin(p.dir + Math.PI / 2) * 0.35;
      if (!r0) r0 = [wrapc(wx - cam.x + p.Px / 2, p.Px) - (wx - cam.x), wrapc(wy - cam.y + p.Py / 2, p.Py) - (wy - cam.y)];   // the 1st sample's wrap, kept
      const rx = wx - cam.x + r0[0], ry = wy - cam.y + r0[1];
      const X_ = W / 2 + cam.sx + (cam.cr * rx - cam.sr * ry) * s, Y_ = H / 2 + cam.sy + (cam.sr * rx + cam.cr * ry) * s, size = p.ws * s;
      if (X_ > -size * 2 && X_ < W + size * 2 && Y_ > -size * 2 && Y_ < H + size * 2) on = true;
      let rot = p.r0 + p.spin * tt, fx = 1; if (D0.flip) fx = Math.cos(TAU * p.fhz * 0.5 * tt + p.ph); if (D0.stretch) { rot = Math.atan2(p.vy, p.vx); fx = 1; }
      const q = [X_, Y_, rot, fx, size];
      if (prev) seg[i - 1] = Math.hypot(q[0] - prev[0], q[1] - prev[1]) + q[4] / 2 * (Math.abs(q[2] - prev[2]) + Math.abs(q[3] - prev[3])) + Math.abs(q[4] - prev[4]) / 2;
      prev = q;
    }
    if (on) for (let i = 0; i < n - 1; i++) if (seg[i] > out[i]) out[i] = seg[i];
  }
  return out;
}
function shutterNeed(times) {
  const ts = (Array.isArray(times) ? times : [times]).map(mapTime), n = ts.length;
  const res = { px: 0, seg: zeros(n - 1), cut: '', cutseg: new Array(Math.max(0, n - 1)).fill(false), opaque: [], n: 0 };
  const covered = new Set(); for (const m of MOTION) for (const f of (m && m.covers) || []) covered.add(f);
  if (frameWrapped() && !covered.has(XC.frame)) res.opaque.push('pack:frame');
  if (HOOK.pre.some(f => !covered.has(f))) res.opaque.push('pack:pre');
  if (HOOK.post.some(f => !covered.has(f))) res.opaque.push('pack:post');
  if (n < 2 || ts.every(t => t === ts[0])) return res;               // one picture under the whole shutter (a held pose)
  const cams = ts.map((t, i) => camAt(t, snCam(i)));
  const cutAt = (i, why) => { res.cutseg[i] = true; if (!res.cut) res.cut = why; };
  const take = seg => { let tot = 0; for (let i = 0; i < n - 1; i++) { if (seg[i] > res.seg[i]) res.seg[i] = seg[i]; tot += seg[i]; } if (tot > res.px) res.px = tot; };
  const opq = new Set();
  const visit = (list, opmul) => {
    for (const L of list) {
      if (L._dead) continue;
      const sts = [], ops = [];
      for (let i = 0; i < n; i++) {
        const st = lstate(L, ts[i], cams[i], snState(i)); const a = st ? st.op * opmul : 0;
        ops.push(a); sts.push(st ? { M: st.M.slice(), op: a, k: st.k } : null);
      }
      const amax = Math.max(...ops); if (amax <= 0.03) continue;
      res.n++;
      if (L.kind !== 'group') for (let i = 0; i < n - 1; i++) if (Math.abs(ops[i + 1] - ops[i]) > 0.25) cutAt(i, `pop:${L.id}`);
      take(maskSeg(L.mask, ts));
      if (L.kind === 'group') { visit(L.children, amax); continue; }
      const Ms = sts.map(s => s && s.M), s0 = sts.find(s => s);
      switch (L.kind) {
        case 'image': case 'procedural': case 'video':
          if (L.kind === 'video') opq.add('video');
          if (L._tex || L._vel) take(rectSeg(Ms, -L.anchor[0] * L._w, -L.anchor[1] * L._h, L._w, L._h)); break;
        case 'text': take(textSeg(L, sts, ts, cutAt)); break;
        case 'particles': take(particleSeg(L, sts, ts, cams)); break;
        case 'dots': opq.add('dots'); break;
        case 'streak': take(rectSeg(Ms, -fin(L.w, 900) / 2, -fin(L.h, 90) / 2, fin(L.w, 900), fin(L.h, 90))); break;
        case 'leak': { const r = sts.map(s => s ? fin(L.r, 600) * s.k : null), cx = segOf(sts.map(s => s ? s.M[4] : null)), cy = segOf(sts.map(s => s ? s.M[5] : null));
          take(segAdd(cx.map((v, i) => Math.hypot(v, cy[i])), segOf(r))); break; }
        case 'fill': case 'vignette': case 'grain': break;
        default:
          if (SHAPES.has(L.kind)) {
            take(rectSeg(Ms, -L.anchor[0] * L._w, -L.anchor[1] * L._h, Math.max(1, L._w), Math.max(1, L._h)));
            take(segMul(segOf(ts.map(t => shapeProgress(L, t))), (L.kind === 'redact' ? L._w : (L._len || 0)) * (s0 ? scaleOfM(s0.M) : 1)));
          }
      }
    }
  };
  visit(ROOT, 1);
  for (const m of MOTION) {                                         // the packs' own accounts of what they draw
    let r = null; try { r = m && m.need ? m.need(ts.slice(), (Array.isArray(times) ? times : [times]).slice()) : null; } catch (e) { r = { opaque: true }; }
    if (!r) continue;
    if (r.opaque) opq.add(`pack:${(m && m.name) || '?'}`);
    if (Array.isArray(r.seg)) take(r.seg.map(v => +v || 0).concat(zeros(n - 1)).slice(0, n - 1));
    if (Array.isArray(r.cutseg)) r.cutseg.forEach((c, i) => { if (c && i < n - 1) cutAt(i, `pack:${(m && m.name) || '?'}`); });
  }
  for (const o of opq) res.opaque.push(o);
  res.px = Math.round(res.px * 100) / 100; res.seg = res.seg.map(v => Math.round(v * 100) / 100);
  return res;
}
return { SKILL, GEN, PRESET, PDEF, EASE, U, HOOK, build, legible: () => LEGREP, LEG, frame, measure, camAt, inspect, selftest, profile, motionSamples, shutterNeed, frameKey, clock: mapTime, coreFrame: frame, MOTION, ids: () => ALL.map(L => L.id), stats: () => STATS, version: '1.0' };
})();
