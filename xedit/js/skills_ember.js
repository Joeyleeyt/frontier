// xedit/js/skills_ember.js — EMBER, the candle-lit painted-history style learned from r08 (createwadnan
// 2048268679310377316). Study + style bible: frontier_refs/xedit/study/r08/STUDY.md (§9), skills.json; look tokens:
// xedit/styles/ember.json. Sample: frontier_refs/xedit/replicas/r08_ember (The Atomic Spies).
//
// EMBER = painterly stills (AI sets, real archival people toned amber) moved by a 2.5D camera that never stops (crane
// pull-backs, pans through a foreground occluder with a long ease-out tail, decaying pushes, a hard cut only on the
// music drop + punch in/out), glowing grey-white Inter captions that build word by word INSIDE the set, and ink that
// judges: red ink floods the guilty (colour blend, luminance kept), black hairy ink swallows the scene before a death
// and tears open onto the ending, whose one word is orange.
//
// What this pack adds to the core, all inside this file (requests for core: frontier_refs/xedit/CORE_REQUESTS.md):
//  • EM, an EMBER camera model: every shot is a "world" laid out in world space with a base path (framing + moves +
//    a decaying push about a pivot); crane / pan / punch / settle are modifiers stacked by later nodes. Each camera
//    node emits keys over its own span only (a clearing move + RDP-thinned 30 Hz samples), so later nodes win where
//    they overlap. Shots sit in draw buckets (`order` = shot index + sub-order), so an incoming shot is drawn above
//    the outgoing one and is revealed by a hard wipe whose ease is a FUNCTION that follows the occluder's real
//    screen path (the seam always hides behind the column / the man's back / the table edge).
//  • dynamic canvases: GEN.ember_ink is a procedural texture redrawn before every frame (a pure function of t) from
//    arrival-time fields built once at build(): red tint mattes, black hairy ink with a white rim, reveal mattes,
//    tear-open holes. They run in the core's XC.HOOK.pre (and the EMBER post passes — edge chroma, shadow-only grain —
//    in XC.HOOK.post); with an older core the pack wraps XC.frame / XC.measure instead (no-op without EMBER layers).
//  • scene fonts: S.fonts = {family: data-URI} is registered with FontFace before build() (kits.py waits for every
//    face in document.fonts). EMBER captions ask for "InterVar" (Inter variable 100-900, in kit.json since 04:30) and
//    fall back to "Inter".
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, PRESET = XC.PRESET, U = XC.U, EASE = XC.EASE;
const fin = U.fin, mix = U.mix, cl = U.cl, sg = U.sg;
const TAU = Math.PI * 2, FPS = 30, GRID = 1 / 30;
// core's fontStr writes `"${font}", "EB Garamond", …`: this value becomes the stack "InterVar", "Inter", …
const FONT = 'InterVar", "Inter';
const COL = { caption: '#E2E4E2', orange: '#D47E31', blood: '#C00010', blood_deep: '#7A0008', ink: '#0D0C0C',
  shadow: '#170C08', umber: '#321B12', bronze: '#6B4230', sand: '#B28F71', flame: '#F7E4C4', rust: '#9C5435', steel: '#1F2A30' };
const smooth = (a, b, x) => { const t = cl((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const frameT = t => Math.round(t * FPS) / FPS;                      // cuts land on frame boundaries (no blended frame)
const clone = o => JSON.parse(JSON.stringify(o || {}));
const lerpCam = (a, b, p) => ({ x: mix(a.x, b.x, p), y: mix(a.y, b.y, p), zoom: mix(a.zoom, b.zoom, p) });

// ── 0. scene fonts ────────────────────────────────────────────────────────────────────────────────────────────────
(function sceneFonts() {
  try {
    if (typeof S === 'undefined' || !S || !S.fonts || typeof FontFace === 'undefined') return;
    for (const fam of Object.keys(S.fonts)) {
      const f = new FontFace(fam, `url(${S.fonts[fam]})`, { weight: '100 900', style: 'normal' });
      document.fonts.add(f); f.load().catch(() => null);
    }
  } catch (e) { /* a missing face falls back to Inter */ }
})();

// ── 1. pre-frame / post-frame hooks ─────────────────────────────────────────────────────────────────────────────
// EM is the pack's build state (one build per page). selftest() expands skills in a sandbox: it only adds shots.
const EM = { shots: [], byId: {}, mods: [], cuts: [], dyn: [], fields: {}, look: null, nextX: 0, uid: 0, cards: 0 };
function preFrame(t) { for (const d of EM.dyn) { if (t >= d.t0 && t <= d.t1) d.draw(t); else if (!d.blank) d.clear(); } }
let VIS = null, VX = null;
function postFrame(t, X) {
  if (!EM.look) return 0;
  if (X) VX = X;
  else if (!VX) { VIS = document.querySelector('#scene canvas.full'); if (!VIS) return 0; VX = VIS.getContext('2d'); }
  const a = performance.now();
  if (EM.look.chroma_px > 0.2) edgeChroma(VX, EM.look.chroma_px);
  if (EM.look.grain > 0.5) shadowGrain(VX, t, EM.look.grain);
  return performance.now() - a;
}
if (XC.HOOK) {                                          // core ≥ 04:30: per-frame hooks (CORE_REQUESTS.md) — measure() includes them
  XC.HOOK.pre.push(preFrame);
  XC.HOOK.post.push((t, X) => { postFrame(t, X); });
} else {                                                 // older core: wrap the two entry points (no-op without EMBER layers)
  const _frame = XC.frame, _measure = XC.measure;
  XC.frame = function (t) {
    t = Math.max(0, +t || 0); preFrame(t);
    const r = _frame(t);
    if (r && r.then) return r.then(() => { postFrame(t); });
    postFrame(t); return r;
  };
  XC.measure = function (t) {
    t = Math.max(0, +t || 0);
    const a = performance.now(); preFrame(t); const pre = performance.now() - a;
    const r = _measure(t);
    const done = ms => { const b = performance.now(); postFrame(t); if (VX) VX.getImageData(0, 0, 1, 1); return ms + pre + (performance.now() - b); };
    return r && r.then ? r.then(done) : done(r);
  };
}
// post: chromatic fringe that grows toward the frame edges (R scaled out, B scaled in), outside a central ellipse
let CA_R = null, CA_B = null;
function edgeChroma(X, px) {
  const W_ = X.canvas.width, H_ = X.canvas.height;
  if (!CA_R) { CA_R = document.createElement('canvas'); CA_R.width = W_; CA_R.height = H_; CA_B = document.createElement('canvas'); CA_B.width = W_; CA_B.height = H_; }
  const k = px / Math.hypot(W_ / 2, H_ / 2), r = CA_R.getContext('2d'), b = CA_B.getContext('2d');
  const ring = x => { x.beginPath(); x.rect(0, 0, W_, H_); x.ellipse(W_ / 2, H_ / 2, W_ * 0.36, H_ * 0.36, 0, 0, TAU, true); x.clip('evenodd'); };
  for (const [x, s, col] of [[r, 1 + k, '#FF0000'], [b, 1 - k, '#0000FF']]) {
    x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = 'copy'; x.globalAlpha = 1;
    x.drawImage(X.canvas, 0, 0); x.globalCompositeOperation = 'source-over';
    x.drawImage(X.canvas, W_ * (1 - s) / 2, H_ * (1 - s) / 2, W_ * s, H_ * s);
    x.globalCompositeOperation = 'multiply'; x.fillStyle = col; x.fillRect(0, 0, W_, H_);
  }
  X.save(); X.setTransform(1, 0, 0, 1, 0, 0); ring(X); X.globalAlpha = 1;
  X.globalCompositeOperation = 'multiply'; X.fillStyle = '#00FF00'; X.fillRect(0, 0, W_, H_);
  X.globalCompositeOperation = 'lighter'; X.drawImage(CA_R, 0, 0); X.drawImage(CA_B, 0, 0);
  X.restore(); X.globalCompositeOperation = 'source-over';
}
// post: grain that lives in the shadows (screen-blended warm noise: adds ~levels/2 in the blacks, ~0 in highlights)
let GR = null, GRP = null;
function shadowGrain(X, t, levels) {
  if (!GR) {
    GR = document.createElement('canvas'); GR.width = GR.height = 256; const g = GR.getContext('2d'), d = g.createImageData(256, 256);
    let s = 2463534242;
    for (let i = 0; i < d.data.length; i += 4) { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0;
      const v = (s & 1023) / 1023, q = v * v * levels;
      d.data[i] = q * 1.08; d.data[i + 1] = q * 0.96; d.data[i + 2] = q * 0.82; d.data[i + 3] = 255; }
    g.putImageData(d, 0, 0); GRP = X.createPattern(GR, 'repeat');
  }
  const fi = Math.floor(t * FPS + 1e-4), ox = (U.hash(fi, 11) * 256) | 0, oy = (U.hash(fi, 12) * 256) | 0;
  X.save(); X.setTransform(1, 0, 0, 1, -ox, -oy); X.globalCompositeOperation = 'screen'; X.globalAlpha = 1;
  X.fillStyle = GRP; X.fillRect(ox, oy, X.canvas.width, X.canvas.height); X.restore();
}

// ── 2. noise (value noise, seeded) ──────────────────────────────────────────────────────────────────────────────
function makeNoise(seed) {
  const P = new Uint8Array(512), G = new Float32Array(256), r = U.rng(seed);
  for (let i = 0; i < 256; i++) { P[i] = i; G[i] = r() * 2 - 1; }
  for (let i = 255; i > 0; i--) { const j = Math.floor(r() * (i + 1)), q = P[i]; P[i] = P[j]; P[j] = q; }
  for (let i = 0; i < 256; i++) P[i + 256] = P[i];
  const n2 = (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, X0 = xi & 255, Y0 = yi & 255, X1 = (X0 + 1) & 255, Y1 = (Y0 + 1) & 255;
    const a = G[P[P[X0] + Y0]], b = G[P[P[X1] + Y0]], c = G[P[P[X0] + Y1]], d = G[P[P[X1] + Y1]];
    const u = xf * xf * xf * (xf * (xf * 6 - 15) + 10), v = yf * yf * yf * (yf * (yf * 6 - 15) + 10);
    const ab = a + (b - a) * u; return ab + (c + (d - c) * u - ab) * v;
  };
  const fbm = (x, y, oct) => { let s = 0, amp = 0.5, f = 1, nm = 0; for (let i = 0; i < oct; i++) { s += amp * n2(x * f + i * 17.31, y * f - i * 9.13); nm += amp; amp *= 0.5; f *= 2.03; } return s / nm; };
  return { n2, fbm };
}

// ── 3. the EMBER camera model ───────────────────────────────────────────────────────────────────────────────────
// A shot = a world: its plate occupies [x ± w/2, y ± h/2] at depth z = 1 (world px = screen px at zoom 1).
// framing {u, v, s}: the camera looks at plate fraction (u, v) with zoom s (s = 1: the plate just covers the frame).
function shotAt(t) { let b = null; for (const s of EM.shots) if (s.t0 <= t + 1e-9 && (!b || s.t0 >= b.t0)) b = s; return b; }
function framingCam(sh, f) {                             // the view never leaves the plate
  const s = Math.max(1, f.s), hu = 0.5 * W / (s * sh.w), hv = 0.5 * H / (s * sh.h);
  return { x: sh.x + (cl(f.u, hu, 1 - hu) - 0.5) * sh.w, y: sh.y + (cl(f.v, hv, 1 - hv) - 0.5) * sh.h, zoom: s };
}
function shotFraming(sh, t) {
  let f = { u: sh.f0.u, v: sh.f0.v, s: sh.f0.s };
  for (const m of sh.moves) {
    if (t <= m.t) break;
    const p = U.ease(m.ease || 'smoother', (t - m.t) / Math.max(1e-6, m.dur), m.dur);
    f = { u: mix(f.u, m.to.u, p), v: mix(f.v, m.to.v, p), s: mix(f.s, m.to.s, p) };
  }
  return f;
}
// the base camera of a shot at t: framing (+ moves) and a decaying push about a pivot (the pivot keeps its screen spot)
function shotCam(sh, t) {
  const f = shotFraming(sh, t), c = framingCam(sh, f), P = sh.push;
  if (!P || !P.rate) return c;
  const dt = Math.max(0, t - (sh.t0 + fin(P.delay, 0)));
  const k = 1 + P.rate * P.tau * (1 - Math.exp(-dt / P.tau));
  const q = P.pivot ? { x: sh.x + (P.pivot[0] - 0.5) * sh.w, y: sh.y + (P.pivot[1] - 0.5) * sh.h } : { x: c.x, y: c.y };
  return { x: q.x + (c.x - q.x) / k, y: q.y + (c.y - q.y) / k, zoom: c.zoom * k };
}
// a modifier belongs to a shot (crane, settle, punch: active only while that shot is the base shot) or is global
// (pans: they blend two shots' own cameras)
function camOf(sh, t) { let c = shotCam(sh, t); for (const m of EM.mods) if (m.shot === sh.id && t >= m.t0 - 1e-9 && t < m.t1 - 1e-9) c = m.fn(t, c); return c; }
function camAt(t) {
  const sh = shotAt(t); let c = sh ? camOf(sh, t) : { x: 0, y: 0, zoom: 1 };
  for (const m of EM.mods) if (!m.shot && t >= m.t0 - 1e-9 && t < m.t1 - 1e-9) c = m.fn(t, c);
  return c;
}
// screen point (px) ↔ world point on depth z under camera c (the EMBER camera never dollies: d = 0)
const toWorld = (c, sx, sy, z) => ({ x: c.x + (sx - W / 2) * z / c.zoom, y: c.y + (sy - H / 2) * z / c.zoom });
const toScreen = (c, X, Y, z) => ({ x: W / 2 + (X - c.x) * c.zoom / z, y: H / 2 + (Y - c.y) * c.zoom / z });
// RDP thinning of one field's samples (tolerance in that field's units)
function thin(ts, vs, tol) {
  const keep = new Uint8Array(ts.length); keep[0] = keep[ts.length - 1] = 1;
  const st = [[0, ts.length - 1]];
  while (st.length) {
    const [a, b] = st.pop(); let iM = -1, dM = tol;
    for (let i = a + 1; i < b; i++) { const p = (ts[i] - ts[a]) / (ts[b] - ts[a]), d = Math.abs(vs[i] - (vs[a] + (vs[b] - vs[a]) * p)); if (d > dM) { dM = d; iM = i; } }
    if (iM >= 0) { keep[iM] = 1; st.push([a, iM], [iM, b]); }
  }
  const out = []; for (let i = 0; i < ts.length; i++) if (keep[i]) out.push(i); return out;
}
// camera entries for [t0, t1]: a clearing move per field (removes older keys inside), then thinned 30 Hz samples;
// a cut inside the span gets a key 0.1 ms before it (old value) and one on it (new value)
function emitCam(t0, t1) {
  const out = [], cuts = EM.cuts.filter(c => c > t0 + 1e-6 && c < t1 - 1e-6).sort((a, b) => a - b);
  const segs = []; let a = t0;
  for (const c of cuts) { segs.push([a, c - 1e-4]); a = c; }
  segs.push([a, t1]);
  const end = camAt(t1);
  for (const f of ['x', 'y', 'zoom']) out.push({ t: t0, dur: t1 - t0, [f]: end[f], ease: 'linear' });
  out.push({ t: t0, d: 0 });
  for (const [s0, s1] of segs) {
    const ts = [s0]; for (let g = Math.ceil(s0 / GRID + 1e-6); g * GRID < s1 - 1e-6; g++) ts.push(+(g * GRID).toFixed(5)); ts.push(s1);
    const cs = ts.map(camAt);
    for (const [f, tol] of [['x', 0.04], ['y', 0.04], ['zoom', 2e-5]]) {
      const vs = cs.map(c => c[f]);
      for (const i of thin(ts, vs, tol)) out.push({ t: ts[i], [f]: vs[i], ease: 'linear' });
    }
  }
  return out;
}

// ── 4. layer helpers ────────────────────────────────────────────────────────────────────────────────────────────
// sub-orders inside a shot's draw bucket
const SUB = { plate: 0.0, light_bg: 0.05, behind: 0.1, people: 0.2, tint: 0.3, strip: 0.4, light: 0.45, dust: 0.5, front: 0.6, ink: 0.7 };
function newShot(n, E, t, place) {
  const id = n.id || ('shot' + (++EM.uid)), img = E.img(n.plate) || { w: 2752, h: 1536, aspect: 1.7917 };
  const asp = img.w / img.h, m = 1 + fin(n.margin, 0.03), w = Math.max(W, H * asp) * m, h = w / asp;
  const sh = { id, t0: t, t1: t + fin(n.dur, 4), x: 0, y: 0, z: 1, w, h, asp, plate: n.plate, order: EM.shots.length,
    f0: { u: fin((n.frame || [])[0], 0.5), v: fin((n.frame || [])[1], 0.5), s: Math.max(1, fin((n.frame || [])[2], 1)) },
    push: { rate: fin(n.push, 0.02), tau: fin(n.push_tau, 1.2), delay: fin(n.push_delay, 0), pivot: n.pivot || null }, moves: [] };
  for (const mv of n.moves || []) sh.moves.push({ t: fin(mv.t, t), dur: fin(mv.dur, 1), ease: mv.ease || 'smoother',
    to: { u: fin((mv.to || [])[0], 0.5), v: fin((mv.to || [])[1], 0.5), s: Math.max(1, fin((mv.to || [])[2], sh.f0.s)) } });
  sh.moves.sort((a, b) => a.t - b.t);
  if (place) { const p = place(sh); sh.x = p.x; sh.y = p.y; }
  else { sh.x = EM.nextX; sh.y = 0; }
  EM.nextX = Math.max(EM.nextX, sh.x + sh.w * 2 + 4000);
  EM.shots.push(sh); EM.byId[id] = sh;
  return sh;
}
// a layer spec in shot sh at screen point (sx, sy) [px] under the shot's base camera at t_ref, depth z
function placeAt(sh, sx, sy, z, tref) { return toWorld(shotCam(sh, fin(tref, sh.t0)), sx, sy, z); }
// the plate, the table strip, the people, lights and dust of a shot → layer specs (all tagged with the shot id)
function shotLayers(sh, n, E) {
  const L = [], t = sh.t0, ord = sh.order, tags = s => [s, sh.id, 'ember'];
  L.push({ id: sh.id + '_plate', kind: 'image', src: n.plate, x: sh.x, y: sh.y, z: 1, w: sh.w, h: sh.h, anchor: [0.5, 0.5], in: t,
    grade: n.grade === null ? undefined : (n.grade || 'ember'), grade_amt: fin(n.grade_amt, 1), dof: false, order: ord + SUB.plate, tags: tags('plate') });
  const c0 = shotCam(sh, fin(sh.tref, t));
  if (n.strip) {                                         // a strip of the plate (the table) that sits in front of the people
    const zs = fin(n.strip_z, 0.9), p = toWorld(c0, W / 2 + (sh.x - c0.x) * c0.zoom, H / 2 + (sh.y - c0.y) * c0.zoom, zs);
    L.push({ id: sh.id + '_strip', kind: 'image', src: n.strip, x: p.x, y: p.y, z: zs, w: sh.w * zs, h: sh.h * zs, anchor: [0.5, 0.5], in: t,
      grade: n.grade === null ? undefined : (n.grade || 'ember'), grade_amt: fin(n.grade_amt, 1), dof: false, order: ord + SUB.strip, tags: tags('strip') });
    sh.strip = { z: zs, x: p.x, y: p.y, w: sh.w * zs, h: sh.h * zs };
  }
  (n.people || []).forEach((q, i) => {
    const im = E.img(q.src); if (!im) return;
    const z = fin(q.z, 0.95), f = im.face && q.by !== 'height' ? im.face : null;
    let hs, anchor, sx, sy;
    if (f && q.face_h) { hs = q.face_h * H / f.box[3]; anchor = [f.box[0] + f.box[2] / 2, f.box[1] + f.box[3] / 2]; sx = fin(q.x, 0.5) * W; sy = fin(q.face_y, 0.4) * H; }
    else { hs = fin(q.h, 0.7) * H; anchor = [fin((q.anchor || [])[0], 0.5), fin((q.anchor || [])[1], 1)]; sx = fin(q.x, 0.5) * W; sy = fin(q.y, 1.0) * H; }
    const p = toWorld(c0, sx, sy, z);
    L.push({ id: `${sh.id}_p${i}`, kind: 'image', src: q.src, x: p.x, y: p.y, z, h: hs * z / c0.zoom, anchor, in: t, flip: !!q.flip, dof: false,
      shadow: q.shadow ? { type: 'drop', dx: fin(q.shadow_dx, 26) * z / c0.zoom, dy: fin(q.shadow_dy, 18) * z / c0.zoom, blur: fin(q.shadow_blur, 34), alpha: fin(q.shadow, 0.45) } : undefined,
      glow: q.wrap ? { color: q.wrap_color || '#E9B677', px: fin(q.wrap_px, 26), alpha: fin(q.wrap, 0.22), mode: 'screen' } : undefined,
      filter: q.bright ? { bright: q.bright } : undefined, order: ord + SUB.people + i * 0.001, tags: tags('subject') });
  });
  (n.lights || []).forEach((g, i) => {                  // lamp / flame glows: additive light, a slow organic flicker
    const p = { x: sh.x + (g.u - 0.5) * sh.w, y: sh.y + (g.v - 0.5) * sh.h }, r = E.rng(sh.id + 'fl' + i), fl = fin(g.flicker, 0.12);
    const keys = []; const t1 = sh.t1 + 8;
    for (let tt = t; tt <= t1; tt += 1 / 15) keys.push([+tt.toFixed(4), 1 - fl * (0.5 + 0.5 * Math.sin(tt * (5.1 + r() * 0.01) + i) * Math.sin(tt * 2.3 + i * 1.7) + 0.3 * (r() - 0.5)), 'smooth']);
    L.push({ id: `${sh.id}_light${i}`, kind: 'leak', x: p.x, y: p.y, z: 1, r: fin(g.r, 0.12) * H, color: g.color || '#FFB45C', alpha: fin(g.alpha, 0.35),
      squash: fin(g.squash, 0.85), blend: 'lighter', in: t, keys: { op: keys }, order: ord + (g.back ? SUB.light_bg : SUB.light) + i * 0.001, tags: tags('fx') });
  });
  if (n.dust) L.push({ id: sh.id + '_dust', kind: 'particles', type: 'dust', n: fin(n.dust, 24), in: t, depth: [0.85, 1.5], alpha_range: [0.15, 0.55],
    colors: ['#FFE6C0'], order: ord + SUB.dust, tags: tags('fx'), zrel: false });
  for (const x of n.extra || []) L.push(Object.assign({ in: t, order: ord + fin(x.sub, SUB.front), tags: tags('extra') }, x));
  return L;
}
const shotIds = sh => sh ? [sh.id] : [];
function endShot(E, sh, t, fade) { if (!sh) return; for (const L of E.find(sh.id)) E.end(L, t, fade || 0); sh.t1 = Math.min(sh.t1, t); }

// ── 5. ink: arrival-time fields ─────────────────────────────────────────────────────────────────────────────────
// A field F is built once (lazily, at the first texture that needs it): T[i] = the time the ink reaches cell i.
// Spread: for every seed the ink front grows r(t) = R·(1 − e^(−(t−t0)/τ)) (a burst that slows down: the reel's long
// ease-out), measured on domain-warped coordinates (organic outline), its radius modulated by low-frequency noise
// (lobes) and by an angular "hair" table (narrow spikes that shoot ahead = tendrils); fine noise jitters the arrival
// so the threshold edge is dry-brushed, and satellite specks are stamped just ahead of the front.
// sweep fields (tear-open): T = t0 + dur·(projection on a direction + noise) — a ragged front crossing the frame.
// Spec units: u, v ∈ [0, 1] of the layer; radii R in layer HEIGHTS (so circles stay round).
function buildField(F) {
  if (F.T) return F;
  const fw = F.fw, fh = F.fh, asp = F.asp, N = fw * fh, T = new Float32Array(N), nz = makeNoise(F.seed || 1);
  const seeds = (F.seeds || []).map((s, i) => {
    const r = U.rng((F.seed || 1) * 31 + i * 977), K = Math.round(fin(s.hair_n, 48)), LUT = new Float32Array(1024);
    if (fin(s.hair, 0) > 0) for (let k = 0; k < K; k++) {
      const a0 = r() * 1024, w = 4 + r() * 22, A = 0.35 + r() * 0.9;
      for (let b = Math.floor(a0 - w * 3); b <= a0 + w * 3; b++) { const d = (b - a0) / w; LUT[(b + 1024) & 1023] += A * Math.exp(-d * d); }
    }
    return { u: s.u * asp, v: s.v, t0: s.t0, R: Math.max(0.01, fin(s.R, 0.4)), tau: Math.max(0.05, fin(s.tau, 0.5)), rough: fin(s.rough, 0.3),
      rf: fin(s.rf, 4.5), hair: fin(s.hair, 0), h0: fin(s.hair_r0, 0.015), h1: fin(s.hair_r1, 0.12), LUT, i, dir: s.dir === undefined ? null : s.dir * Math.PI / 180, stretch: fin(s.stretch, 1) };
  });
  const sw = F.sweep, warp = fin(F.warp, 0.035), hf = fin(F.hf, 0.035), hff = fin(F.hff, 70), reg = F.region || null, regSoft = fin(F.region_soft, 0.02);
  let i = 0;
  for (let iy = 0; iy < fh; iy++) {
    const v = (iy + 0.5) / fh;
    for (let ix = 0; ix < fw; ix++, i++) {
      const u = (ix + 0.5) / fw;
      const px = u * asp + warp * nz.fbm(u * asp * 2.7 + 11.3, v * 2.7 + 7.1, 3), py = v + warp * nz.fbm(u * asp * 2.7 - 5.7, v * 2.7 + 13.9, 3);
      let best = 1e9;
      for (const s of seeds) {
        let dx = px - s.u, dy = py - s.v;
        if (s.dir !== null) { const c = Math.cos(s.dir), sn = Math.sin(s.dir), a = dx * c + dy * sn, b = -dx * sn + dy * c; dx = a / s.stretch; dy = b; }
        const r = Math.sqrt(dx * dx + dy * dy);
        let re = r * (1 + s.rough * nz.fbm(px * s.rf + s.i * 3.1, py * s.rf - s.i * 1.7, 2));
        if (s.hair > 0) { const ang = Math.atan2(dy, dx), bi = ((ang / TAU + 1) * 1024) & 1023, ramp = r < s.h0 ? 0 : r > s.h1 ? 1 : (r - s.h0) / (s.h1 - s.h0);
          re /= 1 + s.hair * s.LUT[bi] * ramp; }
        if (re < s.R * 0.9995) { const tt = s.t0 - s.tau * Math.log(1 - re / s.R); if (tt < best) best = tt; }
      }
      if (sw) {
        const c = Math.cos(sw.angle * Math.PI / 180), sn = Math.sin(sw.angle * Math.PI / 180);
        let p = ((u - 0.5) * asp * c + (v - 0.5) * sn) / (Math.abs(asp * c) + Math.abs(sn)) + 0.5;
        p += fin(sw.wobble, 0.08) * nz.fbm(px * 2.2 + 3.3, py * 2.2 - 8.1, 3) + fin(sw.bias_v, 0) * (v - 0.5);
        const tt = sw.t0 + sw.dur * cl(p, -0.2, 1.3);
        if (tt < best) best = tt;
      }
      if (reg) {                                          // a soft union of shapes (in u, v): outside = never inked
        let m = 0;
        for (const g of reg) {
          let q;
          if (g.type === 'rect') { const d = Math.max(g.u0 - u, u - g.u1, g.v0 - v, v - g.v1); q = 1 - smooth(-regSoft, regSoft, d + 0.03 * nz.fbm(px * 6, py * 6, 2)); }
          else { const dx = (px / asp - g.u) / g.ru, dy = (py - g.v) / g.rv, d = Math.sqrt(dx * dx + dy * dy) - 1 + 0.18 * nz.fbm(px * 5 + g.u * 9, py * 5, 2);
            q = 1 - smooth(-0.08, 0.08, d); }
          if (q > m) m = q;
        }
        if (m <= 0.02) best = 1e9; else best += (1 - m) * fin(F.region_delay, 0.6);
      }
      if (best < 1e8) best += hf * nz.n2(u * asp * hff, v * hff) + hf * 0.6 * nz.n2(u * asp * hff * 2.7 + 5, v * hff * 2.7);
      T[i] = best;
    }
  }
  // satellite specks: small discs that land just before the front reaches them
  const r = U.rng((F.seed || 1) * 7 + 3), ns = Math.round(fin(F.specks, 0));
  for (let k = 0; k < ns * 4 && k < 6000; k++) {
    const cx = Math.floor(r() * fw), cy = Math.floor(r() * fh), t0 = T[cy * fw + cx];
    if (t0 > 1e8 || r() > 0.25) continue;
    const rad = 0.6 + r() * fin(F.speck_px, 2.2), lead = 0.04 + r() * fin(F.speck_lead, 0.25);
    for (let y = Math.max(0, Math.floor(cy - rad)); y <= Math.min(fh - 1, Math.ceil(cy + rad)); y++)
      for (let x = Math.max(0, Math.floor(cx - rad)); x <= Math.min(fw - 1, Math.ceil(cx + rad)); x++)
        if ((x - cx) * (x - cx) + (y - cy) * (y - cy) <= rad * rad) { const j = y * fw + x; T[j] = Math.min(T[j], t0 - lead); }
  }
  F.T = T;
  const SP = new Float32Array(N);                         // local front speed (field px per second)
  for (let y = 1; y < fh - 1; y++) for (let x = 1; x < fw - 1; x++) {
    const j = y * fw + x; if (T[j] > 1e8) continue;
    const a = T[j + 1] < 1e8 && T[j - 1] < 1e8 ? (T[j + 1] - T[j - 1]) * 0.5 : 0, b = T[j + fw] < 1e8 && T[j - fw] < 1e8 ? (T[j + fw] - T[j - fw]) * 0.5 : 0;
    const g = Math.hypot(a, b); SP[j] = g > 1e-6 ? Math.min(4000, 1 / g) : 4000;
  }
  F.S = SP;
  // hair strokes: born where the front passes, pointing along the front's motion (−∇T is backwards: use +∇T)
  const nh = Math.round(fin(F.hairs, 0)), H_ = [], rr = U.rng((F.seed || 1) * 13 + 5);
  for (let k = 0, tries = 0; k < nh && tries < nh * 60; tries++) {
    const x = 2 + Math.floor(rr() * (fw - 4)), y = 2 + Math.floor(rr() * (fh - 4)), j = y * fw + x, tb = T[j];
    if (tb > 1e8 || (F.hair_from !== undefined && tb < F.hair_from) || (F.hair_to !== undefined && tb > F.hair_to)) continue;
    const gx = (T[j + 1] - T[j - 1]) * 0.5, gy = (T[j + fw] - T[j - fw]) * 0.5, gl = Math.hypot(gx, gy);
    if (!(gl > 1e-5) || gl > 1) continue;
    H_.push({ u: x / fw, v: y / fh, tb, dx: gx / gl, dy: gy / gl, len: fin(F.hair_len, 0.035) * (0.35 + rr() * 1.1), w: 0.6 + rr() * fin(F.hair_w, 2.2),
      bend: (rr() - 0.5) * 0.7, white: rr() < fin(F.hair_white, 0.12) }); k++;
  }
  F.H = H_;
  return F;
}
function fieldOf(id) { const F = EM.fields[id]; if (!F) throw new Error(`ember: no ink field ${id}`); return buildField(F); }

// GEN.ember_ink: a procedural texture redrawn before every frame.  L.ink = {mode, fields[], tear, lag, soft, color,
// rim, rim_alpha, gate: [u0, u1] (alpha 0 left of u0 → 1 right of u1), keep: [u0, u1] (alpha forced 1 left of u0 …),
// full (texture at the layer's on-screen size, for crisp hair; else the field resolution), hair (draw hair strokes)}.
//   mode 'tint'  → RGB = color, alpha = coverage (blend 'color' in the layer: luminance kept)
//   mode 'ink'   → black ink with a white rim on the front and hair strokes; alpha = coverage
//   mode 'matte' → alpha only (for 'destination-in' inside an isolated group): reveal lagging the front
function cover(T, i, t, soft, lag) { const d = t - lag - T[i]; return d <= 0 ? 0 : d >= soft ? 1 : d / soft; }
GEN.ember_ink = (L, pw, ph) => {
  const k = L.ink || {}, fs = (k.fields || []).map(fieldOf), tear = k.tear ? fieldOf(k.tear) : null, F0 = fs[0] || tear;
  if (!F0) { const c = document.createElement('canvas'); c.width = c.height = 4; return c; }
  const fw = F0.fw, fh = F0.fh, small = document.createElement('canvas'); small.width = fw; small.height = fh;
  const sx = small.getContext('2d'), img = sx.createImageData(fw, fh), D8 = img.data, N = fw * fh;
  const full = !!k.full, c = full ? document.createElement('canvas') : small;
  if (full) { c.width = Math.max(8, Math.round(pw)); c.height = Math.max(8, Math.round(ph)); }
  const cx = c.getContext('2d');
  const col = U.rgb(k.color || (k.mode === 'tint' ? COL.blood : COL.ink)), soft = fin(k.soft, 0.035), lag = fin(k.lag, 0);
  const rimPx = fin(k.rim_px, 2.2), rimA = fin(k.rim_alpha, 0.42), mode = k.mode || 'ink', rimW = rimPx, rimT = fin(k.rim_t, 0.12);
  const gate = k.gate ? new Float32Array(fw) : null, keep = k.keep ? new Float32Array(fw) : null;
  let gateRow = null;
  if (gate) { const nz = makeNoise(U.strHash(String(L.id)) % 997 + 3); gateRow = new Float32Array(fh);
    for (let y = 0; y < fh; y++) gateRow[y] = 0.045 * nz.fbm(y / fh * 3.1, 0.37, 3) + 0.018 * nz.n2(y / fh * 41, 5.3);
    for (let x = 0; x < fw; x++) gate[x] = (x + 0.5) / fw; }
  if (keep) for (let x = 0; x < fw; x++) keep[x] = 1 - smooth(k.keep[0], k.keep[1], (x + 0.5) / fw);
  const tIn = fin(L.in, 0), tOut = isFinite(L.out) ? L.out : 1e9;
  const d = { t0: tIn - 0.05, t1: tOut + 0.05, blank: true,
    clear() { cx.setTransform(1, 0, 0, 1, 0, 0); cx.clearRect(0, 0, c.width, c.height); this.blank = true; },
    draw(t) {
      this.blank = false;
      for (let y = 0, i = 0; y < fh; y++) for (let x = 0; x < fw; x++, i++) {
        let a = 0, rim = 0;
        for (const F of fs) { const q = cover(F.T, i, t, soft, lag); if (q > a) a = q;
          if (rimPx > 0 && mode === 'ink') { const dt = t - F.T[i], dd = dt * F.S[i]; if (dt > 0 && dt < rimT && dd < rimPx) { const b = Math.sin(Math.PI * dd / rimPx) * (1 - dt / rimT); if (b > rim) rim = b; } } }
        if (keep && keep[x] > a) a = keep[x];
        if (gate) a *= smooth(k.gate[0] + gateRow[y], k.gate[1] + gateRow[y], gate[x]);
        if (tear) { const o = cover(tear.T, i, t, soft, 0); a *= 1 - o;
          if (mode === 'ink' && rimPx > 0) { const dt = tear.T[i] - t, dd = dt * tear.S[i]; if (dt > 0 && dt < rimT && dd < rimPx) { const b = Math.sin(Math.PI * dd / rimPx) * a; if (b > rim) rim = b; } } }
        const j = i * 4;
        if (mode === 'matte') { D8[j] = D8[j + 1] = D8[j + 2] = 0; D8[j + 3] = a * 255; continue; }
        if (mode === 'tint') { D8[j] = col[0]; D8[j + 1] = col[1]; D8[j + 2] = col[2]; D8[j + 3] = a * 255; continue; }
        const w = rim * rimA; D8[j] = col[0] + (255 - col[0]) * w; D8[j + 1] = col[1] + (255 - col[1]) * w; D8[j + 2] = col[2] + (255 - col[2]) * w;
        D8[j + 3] = Math.max(a, w) * 255;
      }
      sx.putImageData(img, 0, 0);
      if (!full) return;
      cx.setTransform(1, 0, 0, 1, 0, 0); cx.globalCompositeOperation = 'copy'; cx.imageSmoothingEnabled = true; cx.imageSmoothingQuality = 'high';
      cx.drawImage(small, 0, 0, c.width, c.height); cx.globalCompositeOperation = 'source-over';
      if (k.hair === false || mode !== 'ink') return;
      // hair strokes (crisp, full resolution): grow out of the front for ~0.2 s, gone where a tear has opened
      const S_ = c.height, lw = S_ / 1080;
      for (const F of fs.concat(tear ? [tear] : [])) {
        const isTear = F === tear;
        for (const h of F.H || []) {
          const age = t - h.tb; if (age < 0 || age > 1.6) continue;
          const j = Math.min(N - 1, Math.floor(h.v * fh) * fw + Math.floor(h.u * fw));
          if (!isTear && tear && cover(tear.T, j, t, soft, 0) > 0.5) continue;
          if (isTear && (age > 0.9)) continue;
          if (gate && smooth(k.gate[0], k.gate[1], h.u) < 0.5 && !isTear) continue;
          const g = EASE.outCubic(cl(age / 0.22)), sgn = isTear ? -1 : 1, len = h.len * S_ * g;
          const x0 = h.u * c.width, y0 = h.v * c.height, dx = h.dx * sgn, dy = h.dy * sgn;
          const x1 = x0 + dx * len, y1 = y0 + dy * len, mx = (x0 + x1) / 2 - dy * len * h.bend, my = (y0 + y1) / 2 + dx * len * h.bend;
          cx.beginPath(); cx.moveTo(x0, y0); cx.quadraticCurveTo(mx, my, x1, y1);
          cx.lineCap = 'round'; cx.lineWidth = h.w * lw * (1.2 - 0.5 * g);
          if (h.white && age > 0.3) continue;
          cx.strokeStyle = h.white ? `rgba(255,248,236,${0.3 * (1 - cl((age - 0.1) / 0.2))})` : `rgba(${col[0]},${col[1]},${col[2]},0.92)`;
          cx.stroke();
        }
      }
    } };
  EM.dyn.push(d);
  d.clear();
  return c;
};
// a soft radial dark scrim (behind captions on busy plates / the portrait card's title field)
GEN.ember_scrim = (L, pw, ph) => {
  const c = document.createElement('canvas'); c.width = Math.max(8, Math.round(pw)); c.height = Math.max(8, Math.round(ph));
  const x = c.getContext('2d'), r = c.width / 2, g = x.createRadialGradient(r, r, 0, r, r, r);
  const a = fin(L.strength, 0.6), q = U.rgb(L.color || '#000000'), C = v => `rgba(${q[0]},${q[1]},${q[2]},${v})`;
  g.addColorStop(0, C(a)); g.addColorStop(0.5, C(a * 0.62)); g.addColorStop(0.78, C(a * 0.22)); g.addColorStop(1, C(0));
  x.setTransform(1, 0, 0, c.height / c.width, 0, 0); x.fillStyle = g; x.fillRect(0, 0, c.width, c.width);
  return c;
};
// an ink field spec registered under an id (built lazily by the first texture that uses it)
function defField(id, spec, w, h, maxw) {
  const asp = w / h, fw = Math.max(64, Math.min(fin(maxw, 960), Math.round(w))), fh = Math.max(36, Math.round(fw / asp));
  EM.fields[id] = Object.assign({ fw, fh, asp, seed: U.strHash(id) % 9973 + 1 }, spec);
  return id;
}

// ── 6. camera modifiers per shot (crane, settle, punch) + the shot-owned camera ───────────────────────────────────
// a curve 0→1 over [0,1]: starts at v0 of the peak speed, peaks at sp, then decays exponentially (τ in curve units)
function tailCurve(sp, tau, v0) {
  const N = 400, q = new Float32Array(N + 1); let acc = 0; q[0] = 0;
  const vel = s => s < sp ? v0 + (1 - v0) * (s / sp) * (s / sp) : Math.exp(-(s - sp) / tau);
  for (let i = 1; i <= N; i++) { acc += (vel((i - 0.5) / N)) / N; q[i] = acc; }
  for (let i = 0; i <= N; i++) q[i] /= acc;
  return s => { s = cl(s) * N; const i = Math.min(N - 1, Math.floor(s)), f = s - i; return q[i] + (q[i + 1] - q[i]) * f; };
}
const logZoom = (a, b, p) => Math.exp(mix(Math.log(a), Math.log(b), p));

// ── 7. captions: Inter, word by word (opacity, blur 8 → 0, rise from lower right), riding with the plate ─────────
let MXC = null;
function measure(font, px, s) { if (!MXC) MXC = document.createElement('canvas').getContext('2d'); MXC.font = font(px); return MXC.measureText(s); }
// n: {lines:[{text, cap, weight, color}] | text, cap, weight, at:[x,y] (block anchor, screen fraction: x = left/centre/right
// edge by align, y = CAP TOP of the first line), align, words:[t…], per, word_in, blur, from:[dx,dy] (fractions of W,H),
// depth: front|behind|screen, exit:{t, per, dur}, out, ref_t, color, glow, glow_px, tracking (em), gap (line gap / cap)}
function captionLayers(n, sh, E, ordBase) {
  const useText = typeof n.text === 'string' && n.text.length > 0;
  const lines = (!useText && n.lines && n.lines.length ? n.lines : [{ text: n.text || '', cap: n.cap, weight: n.weight, color: n.color }])
    .map(l => ({ text: String(l.text || ''), cap: fin(l.cap, fin(n.cap, 0.065)), weight: fin(l.weight, fin(n.weight, 500)), color: l.color || n.color || COL.caption,
      glow: l.glow, tracking: fin(l.tracking, fin(n.tracking, -0.01)) }));
  const depth = n.depth || 'front', screen = depth === 'screen' || !sh;
  const tref = fin(n.ref_t, n.t + 0.3), c = screen ? { x: W / 2, y: H / 2, zoom: 1 } : camAt(tref);
  const z = screen ? 1 : (depth === 'behind' ? 0.999 : 0.998);
  const ord = fin(ordBase, sh ? sh.order + (depth === 'behind' ? SUB.behind : SUB.front) : 2);
  const fontOf = l => px => `normal ${l.weight} ${px}px "InterVar", "Inter", sans-serif`;
  // layout in screen px
  const capR = 0.727, out = [], words = [];
  let capTop = fin((n.at || [])[1], 0.2) * H;
  lines.forEach((l, li) => {
    const px = l.cap * H / capR, f = fontOf(l), m = measure(f, px, 'Hg'), asc = m.fontBoundingBoxAscent || px * 0.97;
    MXC.letterSpacing = `${l.tracking * px}px`;
    const full = MXC.measureText(l.text).width, al = n.align || 'left', ax = fin((n.at || [])[0], 0.5) * W;
    const x0 = al === 'center' ? ax - full / 2 : al === 'right' ? ax - full : ax;
    const baseline = capTop + l.cap * H, top = baseline - asc;
    const re = /\S+/g; let mm;
    while ((mm = re.exec(l.text))) { const wx = x0 + MXC.measureText(l.text.slice(0, mm.index)).width;
      words.push({ s: mm[0], x: wx, y: top, px, l, li, w: MXC.measureText(mm[0]).width }); }
    MXC.letterSpacing = '0px';
    capTop = baseline + l.cap * H * fin(n.gap, 0.34) + (lines[li + 1] ? 0 : 0);
  });
  if (words.length && n.fit !== false) {                // no text overflow: shift the block inside, shrink if wider than 93 %
    let x0 = Math.min(...words.map(w => w.x)), x1 = Math.max(...words.map(w => w.x + w.w));
    const lim0 = 0.035 * W, lim1 = 0.965 * W, wid = x1 - x0;
    if (wid > lim1 - lim0) { const k = (lim1 - lim0) / wid, ax = (x0 + x1) / 2, ay = words[0].y;
      for (const w of words) { w.x = ax + (w.x - ax) * k; w.y = ay + (w.y - ay) * k; w.px *= k; w.w *= k; }
      x0 = Math.min(...words.map(w => w.x)); x1 = Math.max(...words.map(w => w.x + w.w)); }
    const dx = x1 > lim1 ? lim1 - x1 : x0 < lim0 ? lim0 - x0 : 0;
    if (dx) for (const w of words) w.x += dx;
  }
  const N = words.length, per = fin(n.per, 0.22), din = fin(n.word_in, 0.25), times = (n.words || []).slice();
  const ex = n.exit || null, tOut = fin(n.out, ex ? fin(ex.t, n.t + 3) + fin(ex.per, 0.08) * N + fin(ex.dur, 0.25) + 0.02 : (sh ? sh.t1 + 30 : D));
  const fr = n.from || [0.01, 0.03], blur = fin(n.blur, 8), sfx = [], kw = new Set(n.key_words || []);
  words.forEach((w, i) => {
    const ts = fin(times[i], n.t + i * per), te = ex ? fin(ex.t, tOut) + (N - 1 - i) * fin(ex.per, 0.08) : null;
    const p = screen ? { x: w.x, y: w.y } : toWorld(c, w.x, w.y, z), k = screen ? 1 : z / c.zoom;
    const keys = { op: [[ts, 0], [ts + din, 1, 'outQuad']], blur: [[ts, blur], [ts + din, 0, 'outCubic']],
      dx: [[ts, fr[0] * W * k], [ts + din, 0, 'outCubic']], dy: [[ts, fr[1] * H * k], [ts + din, 0, 'outCubic']] };
    if (te !== null) { const ed = fin(ex.dur, 0.25); keys.op.push([te, 1], [te + ed, 0, 'inQuad']); keys.blur.push([te, 0], [te + ed, blur, 'inQuad']); }
    const g = w.l.glow || {}, wc = kw.has(w.s.replace(/[.,!?;:]+$/, '')) ? COL.orange : w.l.color;
    out.push({ id: `${n.id}_w${i}`, kind: 'text', text: w.s, font: FONT, weight: w.l.weight, size: w.px * k, color: wc, tracking: w.l.tracking * w.px * k,
      glow: { color: g.color || (wc === COL.orange ? '#E08A3C' : wc), px: fin(g.px, fin(n.glow_px, 14)) * k, alpha: fin(g.alpha, fin(n.glow, 0.42)) },
      anchor: [0, 0], x: p.x, y: p.y, z, space: screen ? 'screen' : 'world', dof: false, in: ts, out: te !== null ? te + fin(ex.dur, 0.25) + 0.02 : tOut,
      keys, order: ord + i * 1e-4, tags: ['text', 'caption', 'ember'].concat(sh && !screen ? [sh.id] : []),
      mask: !screen && sh && sh.mask && ts < sh.mask.t0 + sh.mask.dur ? sh.mask : undefined });
    if (n.sfx !== false && n.sfx !== null) sfx.push({ t: +ts.toFixed(3), sound: n.sfx || 'shimmer', db: fin(n.sfx_db, -21) - (i % 2) * 1.5 });
  });
  if (n.scrim) {                                          // a soft dark pool behind the block (busy plates)
    const xs = words.map(w => w.x), ys = words.map(w => w.y), x0 = Math.min(...xs), x1 = Math.max(...words.map(w => w.x + measure(fontOf(w.l), w.px, w.s).width));
    const y0 = Math.min(...ys), y1 = Math.max(...words.map(w => w.y + w.px * 1.2)), cxs = (x0 + x1) / 2, cys = (y0 + y1) / 2;
    const ww = (x1 - x0) * 1.7 + 200, hh = (y1 - y0) * 2.2 + 160, p = screen ? { x: cxs, y: cys } : toWorld(c, cxs, cys, z + 0.0005), k = screen ? 1 : (z + 0.0005) / c.zoom;
    const ts = fin(times[0], n.t), te = tOut;
    out.push({ id: n.id + '_scrim', kind: 'procedural', gen: 'ember_scrim', strength: fin(n.scrim, 0.5), w: ww * k, h: hh * k, x: p.x, y: p.y, z: z + 0.0005, anchor: [0.5, 0.5],
      space: screen ? 'screen' : 'world', in: ts - 0.1, out: te, fade_in: 0.4, fade_out: 0.3, dof: false, order: ord - 0.001, tags: ['fx', 'ember'].concat(sh && !screen ? [sh.id] : []),
      mask: !screen && sh && sh.mask && ts < sh.mask.t0 + sh.mask.dur ? sh.mask : undefined });
  }
  return { layers: out, sfx };
}

// ── 8. skills ──────────────────────────────────────────────────────────────────────────────────────────────────
PRESET.ember = { b: 0.97, c: 1.1, s: 0.82, wash: [['#8E5B3A', 0.36, 'color'], ['#1C0F09', 0.5, 'lighten']] };
PRESET.ember_night = { b: 0.97, c: 1.08, s: 0.92, wash: [['#8E5B3A', 0.16, 'color'], ['#12171A', 0.45, 'lighten']] };
PRESET.ember_dusk = { b: 1.0, c: 1.08, s: 0.95, wash: [['#9C5435', 0.2, 'color'], ['#1C0F09', 0.45, 'lighten']] };

SK.amber_candle_grade = {
  family: 'grade', dur: 0, inputs: ['composition'],
  doc: 'The EMBER finish on the whole film: plates and cut-outs baked with the amber preset, bloom on flames/windows/text, a strong oval vignette, a 2-3 px chromatic fringe that grows toward the frame edges and grain that lives in the shadows.',
  params: { bloom: 0.24, vignette: 0.62, grain: 22, chroma_px: 2.6 },
  example: { skill: 'amber_candle_grade', t: 0 },
  expand(n) {
    EM.look = { chroma_px: fin(n.chroma_px, 2.6), grain: fin(n.grain, 22) };
    return { post: { bloom: [[0, fin(n.bloom, 0.24)]], vignette: [[0, fin(n.vignette, 0.62)]], grain: [[0, 0]] } };
  },
};

SK.ember_scene = {
  family: 'scene', dur: 4, inputs: ['ai_plate (painted set)', 'cutouts (real people, toned) optional', 'strip (the table in front) optional'],
  doc: 'One EMBER beat: a painted plate in real depth (plate · caption-behind · people · table strip · flame glows · dust) with a camera that never stops (framing, moves, a decaying 2 %/s push about a pivot). Starting a scene cuts hard; use the transitions for everything else.',
  params: { plate: 'plate', frame: [0.5, 0.5, 1], push: 0.02, push_tau: 1.4, pivot: null, moves: [], strip: null, strip_z: 0.9, people: [],
    lights: [], dust: 0, grade: 'ember', grade_amt: 1, title: null, sfx: null },
  example: { skill: 'ember_scene', t: 0, dur: 4, plate: 'lab', strip: 'lab_fg', people: [{ src: 'og', x: 0.5, y: 1.05, h: 0.75, z: 0.94 }] },
  expand(n, E) {
    const t = n.t, prev = shotAt(t - 1e-6), sh = newShot(n, E, t);
    if (prev) { endShot(E, prev, t - 2e-4); EM.cuts.push(t); }
    const L = shotLayers(sh, n, E), sfx = [];
    if (n.title) { const c = captionLayers(Object.assign({ id: n.id + '_title', t: t + 0.3 }, n.title), sh, E); L.push(...c.layers); sfx.push(...c.sfx); }
    if (n.sfx) sfx.push({ t, sound: n.sfx, db: -12 });
    return { layers: L, camera: emitCam(Math.max(0, t - 0.1), t + n.dur), sfx };
  },
};

SK.crane_pullback_reveal = {
  family: 'intro', dur: 3.6, inputs: ['the shot made by ember_scene (plate + strip + people in depth)'],
  doc: 'The film opens tight on an empty upper wall; the camera cranes down and pulls back until the people at the table fill the frame — the nearer layers rise faster (parallax), a fast start and a long ease-out tail.',
  params: { from: [0.5, 0.26, 2.0], peak_at: 1.0, tau: 0.7, start_speed: 0.5, sfx: 'boom' },
  example: { skill: 'crane_pullback_reveal', t: 0, dur: 3.6, from: [0.5, 0.26, 2.0] },
  expand(n, E) {
    const sh = shotAt(n.t + 1e-6) || newShot({ plate: null }, E, n.t), t0 = n.t, t1 = n.t + n.dur;
    const F = { u: fin(n.from[0], 0.5), v: fin(n.from[1], 0.26), s: Math.max(1.01, fin(n.from[2], 2)) };
    const q = tailCurve(cl(n.peak_at / n.dur, 0.05, 0.9), n.tau / n.dur, cl(n.start_speed, 0, 1));
    EM.mods.push({ shot: sh.id, t0, t1, fn: (t, c) => { const a = framingCam(sh, F), p = q((t - t0) / (t1 - t0));
      return { x: mix(a.x, c.x, p), y: mix(a.y, c.y, p), zoom: logZoom(a.zoom, c.zoom, p) }; } });
    return { camera: emitCam(t0, t1 + 0.05), sfx: n.sfx ? [{ t: t0, sound: n.sfx, db: -9 }] : [] };
  },
};

SK.ember_caption = {
  family: 'text', dur: 3, inputs: ['text:caption (2-4 words a line, from the narration)'],
  doc: 'EMBER captions: grey-white Inter with a soft glow, word by word (opacity, blur 8 → 0, a small rise from lower right), placed in the set and riding with the plate; kicker + payoff pairs; orange for the verdict word; exit = reverse blur-out.',
  params: { lines: [{ text: 'The Plan', cap: 0.06, weight: 500 }, { text: 'Of Betraying', cap: 0.085, weight: 700 }], at: [0.575, 0.2], align: 'left',
    words: null, per: 0.22, word_in: 0.25, blur: 8, from: [0.01, 0.03], depth: 'front', exit: null, out: null, ref_t: null, glow: 0.42, glow_px: 14,
    scrim: 0, sfx: 'shimmer', sfx_db: -21 },
  example: { skill: 'ember_caption', t: 1.0, lines: [{ text: 'The Plan', cap: 0.06 }, { text: 'Of Betraying', cap: 0.085, weight: 700 }] },
  expand(n, E) { const sh = n.depth === 'screen' ? null : shotAt(n.t + 1e-6); return captionLayers(n, sh, E); },
};

SK.text_behind_subject = {
  family: 'text', dur: 3, inputs: ['the shot (plate + people cut-outs)', 'text:title'],
  doc: 'The title hangs in the room between the back wall and the people: heads overlap the letters (≤ 30 % of a word), the title moves with the wall.',
  params: { text: 'The Islamic Scholars', cap: 0.07, weight: 500, at: [0.5, 0.27], align: 'center', words: null, per: 0.3, word_in: 0.25, blur: 8,
    from: [0.01, 0.03], exit: null, out: null, ref_t: null, glow: 0.42, glow_px: 14, sfx: 'shimmer', sfx_db: -18 },
  example: { skill: 'text_behind_subject', t: 1.25, text: 'The Manhattan Project' },
  expand(n, E) { const sh = shotAt(n.t + 1e-6); return captionLayers(Object.assign({}, n, { depth: sh ? 'behind' : 'screen' }), sh, E); },
};

// the wipe that reveals an incoming world exactly behind a moving occluder edge (a hard clip: free)
function followWipe(dir, t0, dur, edge, feather) {
  const N = 240, tab = new Float32Array(N + 1);
  for (let i = 0; i <= N; i++) tab[i] = edge(t0 + dur * i / N);
  const from = tab[0], to = tab[N], span = (to - from) || 1e-6;
  const fn = x => { x = cl(x) * N; const i = Math.min(N - 1, Math.floor(x)), f = x - i; return (tab[i] + (tab[i + 1] - tab[i]) * f - from) / span; };
  return { type: 'wipe', dir, t0, dur, from, to, ease: fn, feather: fin(feather, 4), hard: fin(feather, 4) <= 12 };
}

SK.ember_occluder_pan = {
  family: 'transition', dur: 3.6, inputs: ['the current shot', 'next: ember_scene params', 'occluder: a column / a person\'s back cut-out, or "strip" (tilt down past the table)'],
  doc: 'The camera pans (or tilts) through a foreground occluder moving ~1.4× faster than the room; the next painted world appears exactly behind it; ease-in to a fast peak, then a long exponential tail. The person variant stays as an over-the-shoulder foreground.',
  params: { dir: 'right', occluder: 'occluder', occluder_z: 0.7, occluder_h: 1.3, occluder_y: 0.5, occluder_blur: 0, person: false, rest_x: 0.22, rest_y: 0.62,
    peak_at: 0.75, tail_tau: 0.75, edge_shift: 0, feather: 4, next: { plate: 'plate_b' }, sfx: 'whoosh' },
  example: { skill: 'ember_occluder_pan', t: 3.65, dur: 3.6, occluder: 'column', next: { plate: 'plotters', dur: 4 } },
  expand(n, E) {
    const t0 = n.t, dur = n.dur, t1 = t0 + dur, layers = [], sfx = [];
    const A = shotAt(t0 - 1e-6) || newShot({ id: n.id + '_from', plate: null, dur: 1 }, E, Math.max(0, t0 - 1));   // a pan needs a world to leave
    const cA = camAt(t0), s = cA.zoom;
    const zo = fin(n.occluder_z, 0.7), q = tailCurve(cl(n.peak_at / dur, 0.05, 0.9), n.tail_tau / dur, 0.0);
    const nx = Object.assign({ dur: dur + 4 }, clone(n.next || {}), { id: (n.next && n.next.id) || n.id + '_next' });
    let occ = null, oW = 0, edgeFn, B;
    if (n.dir === 'down') {                              // tilt down past the current shot's table strip
      const st = (A && A.strip) || { y: A.y, h: A.h, z: 1 };     // no strip: the plate's own bottom edge is the line
      const Ysb = st.y + st.h / 2, zs = st.z, D_ = Ysb + (H / 2) * zs / s - cA.y;
      B = newShot(nx, E, t0, sh => { const f = sh.f0; return { x: cA.x - (f.u - 0.5) * sh.w, y: cA.y + D_ - (f.v - 0.5) * sh.h }; });
      edgeFn = t => { const c = camAtTmp(t); return H / 2 + (Ysb - c.y) * c.zoom / zs; };
    } else {
      const im = E.img(n.occluder), oh = fin(n.occluder_h, 1.3) * H; oW = im ? oh * im.aspect : oh * 0.25;
      const D_ = n.person ? zo * (W + oW / 2 - n.rest_x * W) / s : zo * (1.015 * W + oW) / s;
      B = newShot(nx, E, t0, sh => { const f = sh.f0; return { x: cA.x + D_ - (f.u - 0.5) * sh.w, y: cA.y - (f.v - 0.5) * sh.h }; });
      const Xo = cA.x + zo * (W / 2 + oW / 2) / s, Yo = cA.y + (fin(n.occluder_y, 0.5) - 0.5) * H * zo / s;
      occ = { id: n.id + '_occ', kind: 'image', src: n.occluder, x: Xo, y: Yo, z: zo, h: oh * zo / s, anchor: [0.5, 0.5], in: t0, out: n.person ? B.t1 + 30 : t1 + 0.05,
        blur: fin(n.occluder_blur, 0), dof: false, order: B.order + (n.person ? 0.55 : 0.58), tags: ['occluder', 'ember', B.id], grade: n.occluder_grade || undefined };
      if (!E.img(n.occluder)) Object.assign(occ, { kind: 'procedural', gen: 'gradient', src: undefined, colors: ['#3a2a20', '#120c08'], w: oh * 0.25 * zo / s, h: oh * zo / s });
      layers.push(occ);
      const shiftE = fin(n.edge_shift, n.person ? -0.12 : 0) * oW;
      edgeFn = t => { const c = camAtTmp(t), x = W / 2 + (Xo - c.x) * c.zoom / zo + shiftE;
        if (!n.person) return x;
        const g = smooth(0.45, 1.0, (t - t0) / dur);  // the person settles: finish the reveal to the left edge behind him
        return x - g * (x + W * 0.12); };
    }
    // the camera: blend the two shots' own cameras along the tail curve
    const mod = { t0, t1, fn: (t, c) => { const a = camOf(A, t), b = camOf(B, t), p = q((t - t0) / dur);
      return { x: mix(a.x, b.x, p), y: mix(a.y, b.y, p), zoom: logZoom(a.zoom, b.zoom, p) }; } };
    function camAtTmp(t) { return t >= t1 ? camOf(B, t) : mod.fn(t, null); }
    const fe = n.person ? Math.max(fin(n.feather, 4), 0.12 * W) : fin(n.feather, 4);
    const mask = followWipe(n.dir === 'down' ? 'up' : 'left', t0, dur, edgeFn, fe);
    B.mask = mask;
    const BL = shotLayers(B, nx, E);
    for (const L of BL) L.mask = mask;
    layers.push(...BL);
    if (n.person && occ) { occ.tags.push('subject'); }
    if (nx.title) { const c = captionLayers(Object.assign({ id: nx.id + '_title', t: t0 + 0.5 }, nx.title), B, E); layers.push(...c.layers); sfx.push(...c.sfx); }
    EM.mods.push(mod);
    if (A) endShot(E, A, t1 + 0.02);
    if (n.sfx) sfx.push({ t: +(t0 + Math.max(0.05, n.peak_at - 0.25)).toFixed(3), sound: n.sfx, db: -11 });
    return { layers, camera: emitCam(t0, t1 + 0.1), sfx };
  },
};

SK.cut_on_drop = {
  family: 'transition', dur: 0, inputs: ['next: ember_scene params', 'the music drop time'],
  doc: 'After long continuous moves the film hard-cuts exactly on the music drop into the action scene, which settles with a short fast push (+3 % in 0.5 s).',
  params: { next: { plate: 'plate_b' }, settle: 0.03, settle_dur: 0.5, sfx: 'impact' },
  example: { skill: 'cut_on_drop', t: 7.7, next: { plate: 'alley', dur: 2.2 } },
  expand(n, E) {
    const tc = frameT(n.t), A = shotAt(tc - 1e-6), nx = Object.assign({ dur: 3 }, clone(n.next || {}), { id: (n.next && n.next.id) || n.id + '_next' });
    const B = newShot(nx, E, tc); if (A) endShot(E, A, tc - 2e-4);
    EM.cuts.push(tc);
    const layers = shotLayers(B, nx, E), sfx = [];
    if (nx.title) { const c = captionLayers(Object.assign({ id: nx.id + '_title', t: tc + 0.4 }, nx.title), B, E); layers.push(...c.layers); sfx.push(...c.sfx); }
    const sd = fin(n.settle_dur, 0.5), a = fin(n.settle, 0.03);
    EM.mods.push({ shot: B.id, t0: tc, t1: tc + 1e4, fn: (t, c) => ({ x: c.x, y: c.y, zoom: c.zoom * (1 + a * EASE.outCubic(cl((t - tc) / sd))) }) });
    if (n.sfx) sfx.push({ t: tc, sound: n.sfx, db: -6 });
    return { layers, camera: emitCam(Math.max(0, tc - 0.2), tc + nx.dur), sfx };
  },
};

SK.punch_in_cut = {
  family: 'transition', dur: 1.4, inputs: ['the current shot'],
  doc: 'On the beat the shot jumps 1.25× closer (recentred on the action) and keeps pushing while the caption builds, then jumps back to the wide framing on a later beat.',
  params: { k: 1.25, push: 0.08, pivot: [0.55, 0.45], recentre: 0.35, punch_out: true, sfx: 'punch' },
  example: { skill: 'punch_in_cut', t: 8.3, dur: 1.42 },
  expand(n, E) {
    const t1 = frameT(n.t), t2 = frameT(n.t + n.dur), sh = shotAt(t1 + 1e-6); if (!sh) return {};
    const c0 = camOf(sh, t1), Q = toWorld(c0, fin(n.pivot[0], 0.5) * W, fin(n.pivot[1], 0.5) * H, 1), k0 = fin(n.k, 1.25), pu = fin(n.push, 0.08), rc = fin(n.recentre, 0.35);
    EM.mods.push({ shot: sh.id, t0: t1, t1: n.punch_out === false ? t1 + 1e4 : t2, fn: (t, c) => {
      const k = k0 * (1 + pu * EASE.outCubic(cl((t - t1) / Math.max(0.05, t2 - t1))));
      let x = Q.x + (c.x - Q.x) / k, y = Q.y + (c.y - Q.y) / k; x += (Q.x - x) * rc; y += (Q.y - y) * rc;
      return { x, y, zoom: c.zoom * k }; } });
    EM.cuts.push(t1); if (n.punch_out !== false) EM.cuts.push(t2);
    const sfx = n.sfx ? [{ t: t1, sound: n.sfx, db: -9 }].concat(n.punch_out !== false ? [{ t: t2, sound: n.sfx, db: -15 }] : []) : [];
    return { camera: emitCam(Math.max(0, t1 - 0.1), (n.punch_out === false ? sh.t1 : t2) + 0.1), sfx };
  },
};

SK.ink_spread_tint = {
  family: 'grade', dur: 2.3, inputs: ['the current shot', 'seeds on the guilty (plate fractions)', 'region (where the ink may go)'],
  doc: 'A red ink stain blooms on one figure and spreads organically over the guilty around it (dry-brush edges, satellite specks), dyeing them blood-red in colour blend (luminance kept) while the others stay untouched.',
  params: { seeds: [[0.5, 0.55, 0], [0.32, 0.2, 0.67]], R: 0.24, tau: 0.5, rough: 0.35, hair: 0.18, region: null, color: '#C00010', alpha: 0.92, deep: 0.25,
    specks: 220, hf: 0.03, res: 900, sfx: 'ink_swell' },
  example: { skill: 'ink_spread_tint', t: 5.34, seeds: [[0.56, 0.55, 0], [0.3, 0.15, 0.67]] },
  expand(n, E) {
    const sh = shotAt(n.t + 1e-6); if (!sh) return {};
    const fid = defField(n.id + '_f', { seeds: n.seeds.map(s => ({ u: s[0], v: s[1], t0: n.t + fin(s[2], 0), R: fin(s[3], n.R), tau: fin(s[4], n.tau), rough: n.rough, hair: n.hair,
        dir: s[5] === undefined || s[5] === null ? undefined : s[5], stretch: fin(s[6], 1) })),
      region: n.region, specks: n.specks, hf: n.hf, speck_px: 2.4, speck_lead: 0.3 }, sh.w, sh.h, n.res);
    const L = { id: n.id, kind: 'procedural', gen: 'ember_ink', ink: { mode: 'tint', fields: [fid], color: n.color, soft: 0.05 },
      x: sh.x, y: sh.y, z: 1, w: sh.w, h: sh.h, anchor: [0.5, 0.5], in: n.t, blend: 'color', op: n.alpha, dof: false,
      order: sh.order + SUB.tint, tags: ['ink', 'ember', sh.id], mask: sh.mask && n.t < sh.mask.t0 + sh.mask.dur ? sh.mask : undefined };
    const out = [L];
    if (fin(n.deep, 0) > 0) out.push(Object.assign({}, L, { id: n.id + '_deep', ink: { mode: 'tint', fields: [fid], color: '#7A0008', soft: 0.05 },
      blend: 'multiply', op: fin(n.deep, 0.25), order: L.order + 0.001 }));
    return { layers: out, sfx: n.sfx ? [{ t: n.t, sound: n.sfx, db: -14 }] : [] };
  },
};

// the black ink: a screen-space ink layer that grows from an origin (hairy, white-rimmed); the next world appears
// INSIDE it (isolated group: the world + a lagging reveal matte, gated so a title field stays black)
function blackField(id, t, origin, spec, reveal) {
  const o = origin || [0.62, 0.64];
  if (reveal) {                                          // the image inside the ink: the same growth, round and soft (no tendrils)
    return defField(id, { seeds: [{ u: o[0], v: o[1], t0: t, R: 1.95, tau: 0.85, rough: 0.3, rf: 3.2, hair: 0 },
      { u: cl(o[0] + 0.2, 0, 1), v: cl(o[1] - 0.3, 0, 1), t0: t + 0.16, R: 0.9, tau: 0.6, rough: 0.3, hair: 0 },
      { u: cl(o[0] - 0.28, 0, 1), v: cl(o[1] + 0.12, 0, 1), t0: t + 0.26, R: 0.9, tau: 0.6, rough: 0.3, hair: 0 }],
      warp: 0.05, hf: 0.003, hff: 50, specks: 0, hairs: 0 }, W, H, 480);
  }
  return defField(id, Object.assign({
    seeds: [{ u: o[0], v: o[1], t0: t, R: 1.95, tau: 0.85, rough: 0.42, rf: 3.2, hair: 0.55, hair_n: 44, hair_r0: 0.07, hair_r1: 0.3 },
            { u: cl(o[0] + 0.2, 0, 1), v: cl(o[1] - 0.3, 0, 1), t0: t + 0.16, R: 0.9, tau: 0.6, rough: 0.4, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 },
            { u: cl(o[0] - 0.28, 0, 1), v: cl(o[1] + 0.12, 0, 1), t0: t + 0.26, R: 0.9, tau: 0.6, rough: 0.4, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 }],
    warp: 0.055, hf: 0.007, hff: 70, specks: 36, speck_px: 4, speck_lead: 0.14, hairs: 280, hair_len: 0.07, hair_w: 3.2, hair_white: 0.12 }, spec || {}), W, H, 960);
}
SK.ink_bleed_matte_transition = {
  family: 'transition', dur: 0.9, inputs: ['the current shot', 'next: ember_scene params (mode in / tear)'],
  doc: 'Black ink with feathery, hairy, white-rimmed tendrils bursts into the frame and spreads; the next image appears out of the ink (in); later ink swallows the frame (out) and tears open from left to right onto the final scene (tear) with a hard cut to the clean frame.',
  params: { mode: 'in', origin: [0.62, 0.64], gate: null, lag: 0.18, scale_from: 1.25, blur_from: 10, next: null, tear_dur: 0.55, clean_at: 0.85,
    tear_angle: 8, sfx: 'whoosh_deep' },
  example: { skill: 'ink_bleed_matte_transition', t: 13.39, mode: 'in', next: { plate: 'portrait', dur: 3.5 } },
  expand(n, E) {
    const t = n.t, layers = [], sfx = [], A = shotAt(t - 1e-6);
    if (n.mode === 'out') {                               // ink regrows over everything (top/right) → black at t + dur
      const fid = blackField(n.id + '_f', t, n.origin || [0.9, 0.1], { seeds: [
        { u: fin((n.origin || [])[0], 0.92), v: fin((n.origin || [])[1], 0.08), t0: t, R: 2.2, tau: n.dur * 0.38, rough: 0.4, hair: 0.6, hair_r0: 0.07, hair_r1: 0.3 },
        { u: 0.98, v: 0.72, t0: t + n.dur * 0.1, R: 1.6, tau: n.dur * 0.36, rough: 0.4, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 },
        { u: 0.45, v: -0.02, t0: t + n.dur * 0.14, R: 1.5, tau: n.dur * 0.36, rough: 0.4, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 },
        { u: 0.6, v: 1.02, t0: t + n.dur * 0.16, R: 1.5, tau: n.dur * 0.34, rough: 0.42, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 },
        { u: 0.02, v: 0.98, t0: t + n.dur * 0.22, R: 1.4, tau: n.dur * 0.34, rough: 0.45, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 },
        { u: 0.05, v: 0.3, t0: t + n.dur * 0.26, R: 1.3, tau: n.dur * 0.34, rough: 0.45, hair: 0.5, hair_r0: 0.05, hair_r1: 0.2 }] });
      layers.push({ id: n.id, kind: 'procedural', gen: 'ember_ink', ink: { mode: 'ink', fields: [fid], full: true, rim_alpha: 0.38 }, space: 'screen',
        x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t, out: t + n.dur + 8, order: 100 + 10 * EM.cards + 8, dof: false, tags: ['ink', 'ink_cover', 'ember'] });
      sfx.push({ t: t - 0.9, sound: 'riser', db: -13 });
      return { layers, sfx };
    }
    if (n.mode === 'tear') {                              // holes open left → right onto the next world; clean frame at clean_at
      const hr = E.rng(n.id + 'holes'), holes = [];
      for (let k = 0; k < 7; k++) { const u = 0.12 + 0.8 * k / 6 + (hr() - 0.5) * 0.08, v = 0.15 + hr() * 0.7;
        holes.push({ u, v, t0: t + n.tear_dur * (u * 0.92 + 0.12 * (v - 0.5)) - 0.06, R: 0.12 + hr() * 0.1, tau: 0.16, rough: 0.5, rf: 4, hair: 0.35 }); }
      const fid = defField(n.id + '_tear', { sweep: { t0: t, dur: n.tear_dur, angle: fin(n.tear_angle, 8), wobble: 0.15, bias_v: 0.12 }, seeds: holes,
        warp: 0.07, hf: 0.01, hff: 60, specks: 24, speck_px: 5, speck_lead: 0.06, hairs: 130, hair_len: 0.035, hair_w: 2.2, hair_white: 0.1 }, W, H, 960);
      const tc = frameT(t + n.tear_dur * fin(n.clean_at, 0.85));
      for (const L of E.find('ink', t)) { if (L.ink && L.space === 'screen') { L.ink.tear = fid; E.end(L, tc - 2e-4); } }
      for (const L of E.find('ink_world', t)) E.end(L, t);
      for (const L of E.find('card', t)) E.end(L, t);
      if (A) endShot(E, A, t);                            // the old world is fully under ink now
      const nx = Object.assign({ dur: 4 }, clone(n.next || {}), { id: (n.next && n.next.id) || n.id + '_next' });
      const B = newShot(nx, E, t); EM.cuts.push(t);
      layers.push(...shotLayers(B, nx, E));
      if (nx.title) { const c = captionLayers(Object.assign({ id: nx.id + '_title', t: t + 0.3 }, nx.title), B, E); layers.push(...c.layers); sfx.push(...c.sfx); }
      sfx.push({ t, sound: n.sfx || 'whoosh_deep', db: -10 }, { t: t + 0.05, sound: 'shimmer', db: -16 });
      return { layers, camera: emitCam(t - 0.05, t + nx.dur), sfx };
    }
    // mode 'in'
    const fid = blackField(n.id + '_f', t, n.origin);
    const ob = 100 + 10 * (EM.cards++); EM.card = { ob, tEnd: t + 60 };
    layers.push({ id: n.id + '_ink', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'ink', fields: [fid], full: true, rim_alpha: 0.42 }, space: 'screen',
      x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t, out: t + 60, order: ob, dof: false, tags: ['ink', 'ember'] });
    if (n.next) {
      const nx = Object.assign({ dur: 4 }, clone(n.next), { id: n.next.id || n.id + '_next' });
      const B = newShot(nx, E, t), BL = shotLayers(B, nx, E);
      const sF = fin(n.scale_from, 1.25), bF = fin(n.blur_from, 10);
      for (const L of BL) { L.keys = Object.assign({}, L.keys || {}, { scale: [[t, sF], [t + n.dur, 1, 'outCubic']], blur: [[t, bF], [t + n.dur, 0, 'outCubic']] }); }
      const rid = blackField(n.id + '_rv', t, n.origin, null, true);
      const matte = { id: n.id + '_matte', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'matte', fields: [rid], lag: fin(n.lag, 0.22), gate: n.gate || undefined, soft: 0.16 },
        space: 'screen', x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t, blend: 'destination-in', dof: false, order: 99 };
      layers.push({ id: n.id + '_world', kind: 'group', isolate: true, space: 'screen', children: BL.concat([matte]), in: t, order: ob + 1, z: 1, tags: ['ink_world', 'ember', B.id] });
      EM.cuts.push(t);
    }
    sfx.push({ t: t - 1.0, sound: 'riser', db: -14 }, { t, sound: n.sfx || 'whoosh_deep', db: -10 });
    return { layers, camera: n.next ? emitCam(t - 0.05, t + 4) : [], sfx };
  },
};

SK.portrait_ink_title_card = {
  family: 'person', dur: 3.4, inputs: ['photo (a real portrait, B&W ok)', 'text: 1-3 lines (+ a kicker)'],
  doc: 'Black ink bursts over the scene; a huge close-up portrait appears inside it on the right 60 % (scale 1.25 → 1, blur 10 → 0), the left third stays black ink with a dark radial pool and a 3-line glowing title built word by word.',
  params: { photo: 'portrait', focus: [0.5, 0.4], photo_x: 0.7, photo_h: 1.0, origin: [0.62, 0.64], gate: [0.36, 0.47], kicker: null, kicker_cap: 0.05,
    lines: ['The Best', 'Scholar Of', 'All Time'], cap: 0.1, title_x: 0.11, title_y: 0.3, gap: 0.62, words: null, per: 0.17, push: 0.02, photo_tone: 'ember',
    exit: null, lag: 0.18, sfx: 'whoosh_deep' },
  example: { skill: 'portrait_ink_title_card', t: 13.4, dur: 3.4, photo: 'rosenbergs', lines: ['Julius &', 'Ethel', 'Rosenberg'] },
  expand(n, E) {
    const t = n.t, layers = [], sfx = [], ob = 100 + 10 * (EM.cards++), tEnd = t + Math.max(0.5, n.dur) + fin(n.overlap, 1.2);
    const fid = blackField(n.id + '_f', t, n.origin);
    layers.push({ id: n.id + '_ink', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'ink', fields: [fid], full: true, rim_alpha: 0.42 }, space: 'screen',
      x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t, out: tEnd, order: ob, dof: false, tags: ['ink', 'card', 'ember'] });
    const im = E.img(n.photo), ph = fin(n.photo_h, 1.0) * H, pwid = im ? ph * im.aspect : ph * 0.8;
    const dur = Math.max(0.5, n.dur), push = fin(n.push, 0.02);
    const pk = [[t, 1.25], [t + 0.9, 1.0, 'outCubic']]; for (let k = 1; k <= 8; k++) { const tt = t + 0.9 + k * 0.4; pk.push([tt, 1 + push * 1.3 * (1 - Math.exp(-(tt - t - 0.9) / 1.3)), 'linear']); }
    const photo = { id: n.id + '_photo', kind: 'image', src: n.photo, space: 'screen', x: fin(n.photo_x, 0.7) * W, y: H / 2, h: ph, anchor: [0.5, 0.5],
      focus: n.focus, grade: n.photo_tone || undefined, in: t, out: tEnd, dof: false, keys: { scale: pk, blur: [[t, 10], [t + 0.9, 0, 'outCubic']] }, order: 0 };
    const rid = blackField(n.id + '_rv', t, n.origin, null, true);
    const matte = { id: n.id + '_matte', kind: 'procedural', gen: 'ember_ink', ink: { mode: 'matte', fields: [rid], lag: fin(n.lag, 0.22), gate: n.gate, soft: 0.16 },
      space: 'screen', x: W / 2, y: H / 2, w: W, h: H, anchor: [0.5, 0.5], in: t, blend: 'destination-in', dof: false, order: 1 };
    layers.push({ id: n.id + '_portrait', kind: 'group', isolate: true, space: 'screen', children: [photo, matte], in: t, out: tEnd, order: ob + 1, z: 1, tags: ['card', 'ember'] });
    layers.push({ id: n.id + '_pool', kind: 'procedural', gen: 'ember_scrim', strength: 0.62, space: 'screen', x: 0.27 * W, y: 0.5 * H, w: 1.05 * W, h: 1.25 * H,
      anchor: [0.5, 0.5], in: t + 0.3, out: tEnd, fade_in: 0.6, dof: false, order: ob + 1.5, tags: ['card', 'ember'] });
    // kicker + 3 lines, screen-fixed, on the black field
    const lines = (n.lines || []).map((s, i) => ({ text: s, cap: fin(n.cap, 0.1), weight: i === 0 ? 600 : 600 }));
    let y = fin(n.title_y, 0.3);
    if (n.kicker) {
      const ck = captionLayers({ id: n.id + '_kick', t: fin((n.kicker_words || [])[0], t + 0.5), words: n.kicker_words, text: n.kicker, cap: fin(n.kicker_cap, 0.05), weight: 500,
        at: [fin(n.title_x, 0.11), y - fin(n.kicker_cap, 0.05) - 0.05], align: 'left', depth: 'screen', exit: n.exit, out: tEnd, glow: 0.36, sfx_db: -24 }, null, E, ob + 2);
      for (const L of ck.layers) L.tags.push('card');
      layers.push(...ck.layers); sfx.push(...ck.sfx);
    }
    const c = captionLayers({ id: n.id + '_title', t: t + 0.12, words: n.words, per: n.per, lines, at: [fin(n.title_x, 0.11), y], gap: fin(n.gap, 0.62), align: 'left', depth: 'screen',
      exit: n.exit, out: tEnd, glow: 0.48, glow_px: 18, sfx_db: -19 }, null, E, ob + 2);
    for (const L of c.layers) L.tags.push('card');
    layers.push(...c.layers); sfx.push(...c.sfx, { t: t - 1.0, sound: 'riser', db: -14 }, { t, sound: n.sfx || 'whoosh_deep', db: -10 });
    const A = shotAt(t - 1e-6); if (A) endShot(E, A, t + 1.4);
    EM.card = { ob, tEnd };
    return { layers, sfx };
  },
};

// ── 9. EMBER compositions beyond the reel (style bible §9.9) — built from the same parts ────────────────────────────
SK.ember_date_card = {
  family: 'text', dur: 3.5, inputs: ['plate: a desk with a candle (AI)', 'fg: the candle cut out of the plate (same registration)', 'text: the year'],
  doc: 'Date card: a ledger and a candle on a desk; the year glows big on the dark wall BEHIND the flame (the candle cut-out sits in front of the digits), slow push-in.',
  params: { plate: 'desk', fg: null, year: '1943', kicker: null, at: [0.5, 0.2], cap: 0.2, weight: 300, push: 0.03, pivot: [0.5, 0.45], per: 0.14, lights: [{ u: 0.5, v: 0.38, r: 0.22, alpha: 0.4 }] },
  example: { skill: 'ember_date_card', t: 0, dur: 3.5, plate: 'desk', year: '1950' },
  expand(n, E) {
    const r = SK.ember_scene.expand(Object.assign({}, n, { strip: n.fg, strip_z: 0.999, title: null, people: [], push: n.push, pivot: n.pivot }), E);
    const sh = shotAt(n.t + 1e-6), out = r.layers, sfx = r.sfx || [];
    const lines = (n.kicker ? [{ text: n.kicker, cap: 0.045, weight: 500 }] : []).concat([{ text: n.year, cap: n.cap, weight: n.weight, tracking: 0.02 }]);
    const c = captionLayers({ id: n.id + '_year', t: n.t + 0.35, per: n.per, lines, at: n.at, align: 'center', depth: 'behind', glow: 0.5, glow_px: 20, gap: 0.25 }, sh, E);
    out.push(...c.layers); sfx.push(...c.sfx);
    return { layers: out, camera: r.camera, sfx };
  },
};

SK.ember_person_intro = {
  family: 'person', dur: 3.5, inputs: ['plate: a painted doorway / corridor (AI)', 'person: a real cut-out (toned, rim-lit)', 'kicker + name'],
  doc: 'Person intro: a real portrait cut-out stands in a backlit painted doorway (rim light, contact shadow), kicker ("Los Alamos, 1944") over the payoff name built word by word beside him; slow push.',
  params: { plate: 'doorway', person: 'person', x: 0.36, face_y: 0.36, face_h: 0.2, z: 0.93, kicker: 'The Judge', name: 'Irving Kaufman', at: [0.56, 0.3], push: 0.025,
    lights: [{ u: 0.5, v: 0.45, r: 0.3, alpha: 0.32, back: true }] },
  example: { skill: 'ember_person_intro', t: 0, dur: 3.5, plate: 'doorway', person: 'fuchs', kicker: 'Los Alamos, 1944', name: 'Klaus Fuchs' },
  expand(n, E) {
    const r = SK.ember_scene.expand(Object.assign({}, n, { people: [{ src: n.person, x: n.x, face_y: n.face_y, face_h: n.face_h, z: n.z, shadow: 0.5 }], title: null,
      pivot: [n.x, n.face_y] }), E);
    const sh = shotAt(n.t + 1e-6);
    const c = captionLayers({ id: n.id + '_name', t: n.t + 0.45, per: 0.24, lines: [{ text: n.kicker, cap: 0.05, weight: 500 }, { text: n.name, cap: 0.085, weight: 700 }],
      at: n.at, align: 'left', depth: 'front', gap: 0.42 }, sh, E);
    return { layers: r.layers.concat(c.layers), camera: r.camera, sfx: (r.sfx || []).concat(c.sfx) };
  },
};

SK.ember_number_card = {
  family: 'number', dur: 3.4, inputs: ['photo (real portrait)', 'number + 1-2 label lines'],
  doc: 'The number: black ink field on the left with a huge glowing figure (orange when it counts deaths) and its label, a real portrait on the right revealed through the ink.',
  params: { photo: 'portrait', number: '5', label: ['Arrests', 'In 1950'], orange: false, photo_x: 0.7, focus: [0.5, 0.35], origin: [0.62, 0.6], gate: [0.4, 0.5] },
  example: { skill: 'ember_number_card', t: 0, dur: 3.4, photo: 'julius', number: '5', label: ['Arrests', 'In 1950'] },
  expand(n, E) {
    const r = SK.portrait_ink_title_card.expand(Object.assign({}, SK.portrait_ink_title_card.params, n, { lines: [], kicker: null }), E);
    const col = n.orange ? COL.orange : COL.caption, ob = EM.card.ob + 2, tEnd = EM.card.tEnd;
    const c1 = captionLayers({ id: n.id + '_num', t: n.t + 0.35, lines: [{ text: String(n.number), cap: 0.34, weight: 300, color: col,
      glow: { color: n.orange ? '#E08A3C' : '#FFFFFF', px: 30, alpha: 0.5 } }], at: [0.21, 0.22], align: 'center', depth: 'screen', blur: 14, sfx_db: -16, out: tEnd }, null, E, ob);
    const c2 = captionLayers({ id: n.id + '_lab', t: n.t + 0.8, per: 0.2, lines: (n.label || []).map(s => ({ text: s, cap: 0.055, weight: 500 })),
      at: [0.21, 0.66], align: 'center', depth: 'screen', gap: 0.5, sfx_db: -23, out: tEnd }, null, E, ob);
    return { layers: r.layers.concat(c1.layers, c2.layers), sfx: (r.sfx || []).concat(c1.sfx, c2.sfx) };
  },
};

SK.ember_quote_card = {
  family: 'quote', dur: 4, inputs: ['speaker: a real portrait or a faceless painted figure (crop)', 'the quote (the speaker\'s own documented words)', 'attribution'],
  doc: 'Quote card: a 3-line quote built word by word on the black ink field, the key word orange, the speaker on the right through the ink, a small attribution line; words exit in reverse.',
  params: { photo: 'speaker', focus: [0.5, 0.4], photo_x: 0.72, lines: ['I Consider', 'Your Crime', 'Worse Than Murder'], key: ['Murder'], cap: 0.075,
    attribution: 'Judge Irving Kaufman, 5 April 1951', per: 0.16, origin: [0.62, 0.6], gate: [0.42, 0.52] },
  example: { skill: 'ember_quote_card', t: 0, dur: 4, photo: 'bench' },
  expand(n, E) {
    const r = SK.portrait_ink_title_card.expand(Object.assign({}, SK.portrait_ink_title_card.params, n, { lines: [], kicker: null }), E);
    const keys = new Set(n.key || []), ob = EM.card.ob + 2, tEnd = EM.card.tEnd;
    const c = captionLayers({ id: n.id + '_q', t: n.t + 0.4, per: n.per, key_words: [...keys], lines: n.lines.map(s => ({ text: s, cap: n.cap, weight: 600 })),
      at: [0.08, 0.3], align: 'left', depth: 'screen', gap: 0.55, glow: 0.45, glow_px: 16, sfx_db: -22, out: tEnd }, null, E, ob);
    const a = captionLayers({ id: n.id + '_attr', t: n.t + 0.4 + n.per * 7 + 0.3, text: '— ' + n.attribution, cap: 0.026, weight: 500, at: [0.08, 0.72], align: 'left',
      depth: 'screen', per: 0.05, color: '#C9C2B8', glow: 0.2, sfx: null, out: tEnd }, null, E, ob);
    return { layers: r.layers.concat(c.layers, a.layers), sfx: (r.sfx || []).concat(c.sfx) };
  },
};

SK.ember_three_suspects = {
  family: 'person', dur: 4.5, inputs: ['plate: three wall niches between pillars (AI)', 'three real bust cut-outs', 'names'],
  doc: 'Three suspects: real busts set into three candle-lit wall niches; the camera trucks from one niche to the next (the pillars pass in front with parallax) while each name builds under its niche.',
  params: { plate: 'niches', strip: null, people: ['a', 'b', 'c'], names: ['A', 'B', 'C'], niche_x: [0.235, 0.5, 0.765], face_y: 0.47, face_h: 0.15, from: [0.3, 0.52, 1.35], to: [0.7, 0.52, 1.35] },
  example: { skill: 'ember_three_suspects', t: 0, dur: 4.5, plate: 'niches', people: ['fuchs', 'greenglass', 'julius'], names: ['Klaus Fuchs', 'David Greenglass', 'Julius Rosenberg'] },
  expand(n, E) {
    const ppl = n.people.map((s, i) => ({ src: s, x: n.niche_x[i], face_y: n.face_y, face_h: n.face_h, z: 0.96 }));
    const r = SK.ember_scene.expand(Object.assign({}, n, { people: ppl, frame: n.from, push: 0, moves: [{ t: n.t + 0.2, dur: n.dur - 0.4, to: n.to, ease: 'smoother' }], title: null,
      lights: n.niche_x.map(x => ({ u: x, v: 0.66, r: 0.07, alpha: 0.4 })) }), E);
    const sh = shotAt(n.t + 1e-6), out = r.layers, sfx = r.sfx || [];
    n.names.forEach((nm, i) => {
      const c = captionLayers({ id: `${n.id}_n${i}`, t: n.t + 0.3 + i * (n.dur - 0.8) / 3, ref_t: n.t + 0.01, per: 0.18, text: nm, cap: 0.034, weight: 600,
        at: [n.niche_x[i], 0.79], align: 'center', depth: 'front', sfx_db: -24 }, sh, E);
      out.push(...c.layers); sfx.push(...c.sfx);
    });
    return { layers: out, camera: r.camera, sfx };
  },
};

SK.ember_chapter_break = {
  family: 'transition', dur: 3.2, inputs: ['the current shot (swallowed by ink)', 'kicker + chapter title', 'next: ember_scene params (optional tear-open)'],
  doc: 'Chapter break: black ink fills the frame from the centre, the chapter title builds in white inside the ink, then the ink tears open onto the next chapter.',
  params: { kicker: 'Part Two', title: 'The Trial', origin: [0.5, 0.55], next: null },
  example: { skill: 'ember_chapter_break', t: 0, dur: 3.2, kicker: 'Part Two', title: 'The Trial' },
  expand(n, E) {
    const r = SK.ink_bleed_matte_transition.expand(Object.assign({}, SK.ink_bleed_matte_transition.params, { id: n.id, t: n.t, dur: 0.9, mode: 'in', origin: n.origin, next: null }), E);
    const ex = { t: n.t + n.dur - 0.55, per: 0.08, dur: 0.25 };
    const c = captionLayers({ id: n.id + '_t', t: n.t + 0.75, per: 0.22, lines: [{ text: n.kicker, cap: 0.04, weight: 500, tracking: 0.12 }, { text: n.title, cap: 0.1, weight: 600 }],
      at: [0.5, 0.36], align: 'center', depth: 'screen', gap: 0.8, exit: ex, glow: 0.5, glow_px: 18 }, null, E, EM.card.ob + 3);
    const layers = r.layers.concat(c.layers), sfx = (r.sfx || []).concat(c.sfx);
    if (n.next) { const tt = n.t + n.dur - 0.3, td = 0.55;
      const tr = SK.ink_bleed_matte_transition.expand(Object.assign({}, SK.ink_bleed_matte_transition.params, { id: n.id + '_tear', t: tt, dur: 0.6, tear_dur: td, mode: 'tear', next: n.next }), E);
      // this node's own ink is not in the scene yet (E.find cannot see it): give it the tear here
      for (const L of r.layers) if (L.ink && L.space === 'screen') { L.ink.tear = n.id + '_tear_tear'; L.out = frameT(tt + td * 0.85) - 2e-4; }
      layers.push(...tr.layers); sfx.push(...(tr.sfx || [])); return { layers, camera: tr.camera, sfx }; }
    return { layers, sfx };
  },
};

XC.EMBER = { EM, camAt, buildField, version: '1.0' };       // for debugging from the page (XC.EMBER.EM.shots …)
})();
