// xedit/js/skills_r01.js — DOC pack (r01): the Its_Rudrooo "documentary editing practice" cold open (1869718048174948729,
// study frontier_refs/xedit/study/r01): ONE continuous camera journey through painted worlds under a crimson sky — a dolly
// between two near occluders, a number rising from behind a landmark's roofline, a one-frame hit flash, a PORTAL pull-back
// through a gate, a scene-stack TILT down to the next world, a spinning OCCLUDER that carries the wipe edge, a PRINT portal
// out onto a gallery wall, a gallery TRUCK past framed prints with artefacts in front, a push INTO the last print, and hard
// cuts hidden in LIGHT LEAKS; a focus window (soft, darker picture outside an inset rectangle). Sample: replicas/r01_bombs.
//
// Smooth 30 fps (no pose clock). Camera devices emit per-frame camera keys inside their own window (core keeps the spec's
// keys outside it). Every id here is new (no other pack defines it); with another pack's specs every hook is a pass-through.
// Images the generators draw (prints, the holed plate) are decoded before XC.build: S.r1 = {decode: [image ids]}.
// The whole file is guarded: an error at load time is reported in window.__err_r01 and never breaks a page.
(function () {
'use strict';
try {
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U, HOOK = XC.HOOK;
const { cl, mix, fin, hash, rgba } = U;
const ease = U.ease, EASE = XC.EASE;
const TAU = Math.PI * 2, DEG = Math.PI / 180, OFPS = 30;
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const rst = x => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none';
  x.shadowBlur = 0; x.shadowColor = 'rgba(0,0,0,0)'; x.shadowOffsetX = 0; x.shadowOffsetY = 0; x.imageSmoothingEnabled = true; };
const strSeed = s => U.strHash(String(s)) % 100003;
const H3 = (i, k, s) => hash(i | 0, (k | 0) + 13, (s | 0) + 6121);
const fr = t => Math.round(t * OFPS) / OFPS;                        // snap a time to the 30 fps frame grid

// ── per-page registry ────────────────────────────────────────────────────────────────────────────────────────────────────
const newReg = () => ({ passes: [], IMG: {}, seq: 0 });
let RG = newReg();
const IMG = id => RG.IMG[id] || null;
const R = E => (E && E.sandbox) ? newReg() : RG;

// ── decoded images for the generators (S.r1.decode), ready before XC.build ─────────────────────────────────────────────
const _build = XC.build;
XC.build = function () {
  let ids = [];
  try { ids = (typeof S !== 'undefined' && S && S.r1 && S.r1.decode) || []; } catch (e) { ids = []; }
  if (!ids.length || typeof Image === 'undefined') return _build ? _build() : undefined;
  const jobs = ids.map(id => new Promise(res => {
    const uri = (S.images || {})[id]; if (!uri || RG.IMG[id]) { res(); return; }
    const im = new Image();
    im.onload = () => { RG.IMG[id] = im; (im.decode ? im.decode() : Promise.resolve()).then(() => res(), () => res()); };
    im.onerror = () => res(); im.src = uri; }));
  let mine = null;
  mine = Promise.all(jobs).then(() => { if (_build) _build(); const w = window.__wait; return (w && w !== mine) ? w : undefined; });
  window.__wait = mine;
};

// ── screen passes (XC.HOOK.post) ──────────────────────────────────────────────────────────────────────────────────────────
function addPass(E, t0, t1, run) { if (!E.sandbox) R(E).passes.push({ t0, t1, run }); }
HOOK.post.push(function (t, X) {
  if (!RG.passes.length || !X) return;
  for (const p of RG.passes) if (t >= p.t0 - 1e-6 && t < p.t1 - 1e-6) { rst(X); p.run(X, t); rst(X); }
});

// ── camera keys: one key per output frame inside [t0, t1] from fn(t) → {x, y, zoom, d} ──────────────────────────────────
function camKeys(t0, t1, fn) {
  const out = [], f0 = Math.ceil(t0 * OFPS - 1e-6), f1 = Math.floor(t1 * OFPS + 1e-6);
  for (let f = f0; f <= f1; f++) { const t = f / OFPS, c = fn(t);
    out.push({ t: Math.floor(t * 1e6) / 1e6, x: c.x, y: c.y, zoom: c.zoom, d: fin(c.d, 0), rot: 0, sx: 0, sy: 0, ease: f === f0 && c.cut ? 'hold' : 'linear' }); }
  return out;
}
// cover-fit an element into a box (crop = source fractions, focus = [fx, fy])
function drawCover(x, el, dx, dy, dw, dh, crop, focus) {
  const nw = el.naturalWidth || el.width, nh = el.naturalHeight || el.height, c = crop || [0, 0, 1, 1];
  const sx = c[0] * nw, sy = c[1] * nh, sw = (c[2] - c[0]) * nw, sh = (c[3] - c[1]) * nh, k = Math.max(dw / sw, dh / sh), vw = dw / k, vh = dh / k, f = focus || [0.5, 0.5];
  x.drawImage(el, sx + cl((sw - vw) * f[0], 0, sw - vw), sy + cl((sh - vh) * f[1], 0, sh - vh), vw, vh, dx, dy, dw, dh);
}
// 1-D value noise (cosine between knots every `scale` samples)
function vnoise(n, seed, scale) {
  const r = U.rng(strSeed(seed)), knots = []; for (let i = 0; i < n / scale + 3; i++) knots.push(r() * 2 - 1);
  const out = new Float32Array(n); for (let i = 0; i < n; i++) { const f = i / scale, k = Math.floor(f), t = (1 - Math.cos((f - k) * Math.PI)) / 2; out[i] = knots[k] * (1 - t) + knots[k + 1] * t; }
  return out;
}

// ══ generators ══════════════════════════════════════════════════════════════════════════════════════════════════════════
// an image (cover-fit) with transparent rectangular holes (fractions of the layer box) — a world plate the next world is seen through
GEN.r1_img_hole = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, pw), w = fin(p.w, pw), h = fin(p.h, ph), im = p.src ? IMG(p.src) : null;
  x.scale(k, k);
  if (im) drawCover(x, im, 0, 0, w, h, p.crop, p.focus); else { x.fillStyle = '#300'; x.fillRect(0, 0, w, h); }
  x.globalCompositeOperation = 'destination-out'; x.fillStyle = '#000';
  if (p.feather > 0) x.filter = `blur(${(p.feather * k).toFixed(1)}px)`;
  for (const r of p.holes || []) x.fillRect(r[0] * w, r[1] * h, (r[2] - r[0]) * w, (r[3] - r[1]) * h);
  return c;
};
// a soft radial glow (colour, alpha at the centre, falloff exponent)
GEN.r1_glow = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), g = x.createRadialGradient(pw / 2, ph / 2, 0, pw / 2, ph / 2, Math.max(pw, ph) / 2), n = 8;
  for (let i = 0; i <= n; i++) { const u = i / n; g.addColorStop(u, rgba(p.color || '#FF3048', fin(p.alpha, 1) * Math.pow(1 - u, fin(p.falloff, 1.6)))); }
  x.fillStyle = g; x.fillRect(0, 0, pw, ph); return c;
};
// heavy condensed numerals with a vertical gradient and a 2-px bevel (light top-left edge, dark bottom-right edge)
let MC = null;                                                                               // created on first use (no DOM at load in node)
function textBox(text, font, px) { if (!MC) MC = canvas(8, 8).getContext('2d'); MC.font = `${px}px "${font}", "Anton", "Bebas Neue", sans-serif`; const m = MC.measureText(text);
  return { w: m.width, asc: m.actualBoundingBoxAscent || px * 0.72, desc: m.actualBoundingBoxDescent || 0 }; }
GEN.r1_text3d = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, pw), px = fin(p.px, 200), b = fin(p.bevel, 2), pad = fin(p.pad, 0.08) * px;
  x.scale(k, k); x.font = `${px}px "${p.font || 'Anton'}", "Anton", "Bebas Neue", sans-serif`; x.textBaseline = 'alphabetic'; x.textAlign = 'left';
  const bx = pad, by = pad + fin(p.asc, px * 0.72), g = x.createLinearGradient(0, pad, 0, by), gr = p.grad || ['#F4F4F4', '#9A9A9A'];
  g.addColorStop(0, gr[0]); g.addColorStop(1, gr[1]);
  x.fillStyle = 'rgba(20,16,16,0.9)'; x.fillText(p.text, bx + b, by + b);                     // dark bottom-right edge
  x.fillStyle = 'rgba(255,255,255,0.95)'; x.fillText(p.text, bx - b * 0.6, by - b * 0.6);     // light top-left edge
  x.fillStyle = g; x.fillText(p.text, bx, by);
  return c;
};
// the radiation-warning disc: a worn yellow disc, black trefoil, a dark rim (a metal sign seen close to the lens)
GEN.r1_disc = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), r = Math.min(pw, ph) / 2, cx = pw / 2, cy = ph / 2, rr = U.rng(strSeed(p.seed || 'disc'));
  x.fillStyle = '#2A2622'; x.beginPath(); x.arc(cx, cy, r, 0, TAU); x.fill();
  const g = x.createRadialGradient(cx - r * 0.25, cy - r * 0.3, r * 0.1, cx, cy, r * 0.95); g.addColorStop(0, '#F2C93A'); g.addColorStop(1, '#B98A16');
  x.fillStyle = g; x.beginPath(); x.arc(cx, cy, r * 0.93, 0, TAU); x.fill();
  x.fillStyle = '#141210';                                                                   // the trefoil: 3 blades + the hub
  for (let i = 0; i < 3; i++) { const a0 = -Math.PI / 2 + i * TAU / 3 - Math.PI / 6, a1 = a0 + Math.PI / 3;
    x.beginPath(); x.arc(cx, cy, r * 0.72, a0, a1); x.arc(cx, cy, r * 0.2, a1, a0, true); x.closePath(); x.fill(); }
  x.beginPath(); x.arc(cx, cy, r * 0.13, 0, TAU); x.fill();
  x.globalCompositeOperation = 'destination-out';                                            // wear: chipped paint
  for (let i = 0; i < 140; i++) { const a = rr() * TAU, d = r * (0.2 + 0.78 * rr()), s = r * (0.004 + 0.02 * rr()); x.globalAlpha = 0.25 + 0.5 * rr();
    x.beginPath(); x.arc(cx + Math.cos(a) * d, cy + Math.sin(a) * d, s, 0, TAU); x.fill(); }
  x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
  x.strokeStyle = 'rgba(0,0,0,0.55)'; x.lineWidth = r * 0.04; x.beginPath(); x.arc(cx, cy, r * 0.95, 0, TAU); x.stroke();
  return c;
};

// ══ hit_frame_flash ══════════════════════════════════════════════════════════════════════════════════════════════════════
SK.hit_frame_flash = {
  family: 'grade', dur: 0.04, inputs: ['point:behind the hero cut-out'],
  doc: 'For a single frame the sky behind the landmark flares bright red, like a heartbeat on the music: a radial red glow between the sky plate and the hero cut-out, on for `frames` frames, off again.',
  params: { at: [0, 0], r: 1400, color: '#FF3048', alpha: 0.95, falloff: 1.4, frames: 1, z: 1, order: 2, blend: 'screen' },
  example: { skill: 'hit_frame_flash', t: 2.42, at: [0, -100] },
  expand(n, E) {
    const t0 = fr(n.t), t1 = t0 + n.frames / OFPS;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'r1_glow', color: n.color, alpha: 1, falloff: n.falloff, x: n.at[0], y: n.at[1], w: 2 * n.r, h: 1.2 * n.r, z: n.z,
      dof: false, in: t0 - 1e-3, out: t1, order: n.order, blend: n.blend, keys: { op: [[t0 - 1e-3, 0, 'hold'], [t0 - 1e-4, n.alpha, 'hold'], [t1 - 1e-4, 0, 'hold']] }, tags: ['fx', 'flash'] }],
      camera: [], post: {}, sfx: [{ t: t0, sound: 'impact', db: -10 }] };
  },
};

// ══ rise_behind_roofline ═════════════════════════════════════════════════════════════════════════════════════════════════
SK.rise_behind_roofline = {
  family: 'text', dur: 0.8, inputs: ['text:a number / a year', 'layer:the landmark cut-out (order above this text)'],
  doc: 'A huge number rises from behind a landmark\'s roofline (the landmark cut-out masks it): heavy condensed numerals, white → grey gradient, 2-px bevel, soft shadow; it rises ~0.22 H with an ease-out on the spoken number, then rests and moves with the world.',
  params: { text: '1967', font: 'Anton', cap: 270, at: [0, -200], rise: 240, ease: 'outCubic', grad: ['#F4F4F4', '#9A9A9A'], bevel: 2, shadow: [0, 8, 26, 0.55], z: 1.02, order: 3, out: null },
  example: { skill: 'rise_behind_roofline', t: 2.6, text: '6000', at: [0, -180] },
  expand(n, E) {
    const px = n.cap / 0.72, tb = textBox(n.text, n.font, px), pad = 0.08 * px, w = tb.w + 2 * pad, h = tb.asc + tb.desc + 2 * pad, t0 = fr(n.t), t1 = t0 + n.dur, ky = [];
    for (let i = 0; i <= 24; i++) { const u = i / 24, t = t0 + n.dur * u; ky.push([t, n.at[1] + n.rise * (1 - ease(n.ease, u)), 'linear']); }
    const sh = n.shadow;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'r1_text3d', text: n.text, font: n.font, px, asc: tb.asc, pad: 0.08, bevel: n.bevel, grad: n.grad,
      x: n.at[0], y: n.at[1] + n.rise, w, h, anchor: [0.5, 1], z: n.z, dof: false, in: t0 - 0.01, out: n.out != null ? +n.out : Infinity, order: n.order,
      shadow: { dx: sh[0], dy: sh[1], blur: sh[2], alpha: sh[3] }, keys: { y: ky }, tags: ['text', 'number'] }],
      camera: [], post: {}, sfx: [{ t: t0, sound: 'riser', db: -16, dur: n.dur }] };
  },
};

// ══ dolly_between_occluders ══════════════════════════════════════════════════════════════════════════════════════════════
SK.dolly_between_occluders = {
  family: 'camera', dur: 1.4, inputs: ['png:near occluder (left)', 'png:near occluder (right)', 'world: the hero + sky behind'],
  doc: 'Two big defocused near occluders (statues, tree trunks, pillars) frame the hero; the camera DOLLIES forward between them (camera d), so they grow and slide out of the frame while the hero grows a little and the sky barely moves — real parallax, no zoom. The occluders rise/slide in first (entry), then the dolly.',
  params: { left: null, right: null, lx: -620, rx: 640, y: 120, h: 1500, z: 0.5, blur: 6, entry: 0.7, entry_dy: 420, cam: [0, 0, 1], d: [0, 170], dolly_t: 0.7, ease: 'inOutSine', order: 6, out: null },
  example: { skill: 'dolly_between_occluders', t: 0.3, dur: 1.4, left: 'pine', right: 'pine' },
  expand(n, E) {
    const t0 = fr(n.t), te = t0 + n.entry, ta = fr(t0 + n.dolly_t), tb = ta + n.dur, out = n.out != null ? +n.out : tb + 2, L = [];
    const occ = (id, side, x) => { const im = E.img(id), w = n.h * (im ? im.aspect : 0.25);
      return { id: `${n.id}_${side}`, kind: 'image', src: id, x, y: n.y, w, h: n.h, z: n.z, flip: side === 'r', blur: n.blur, dof: false, in: t0, out, order: n.order + (side === 'r' ? 0.01 : 0),
        keys: { dy: [[t0, n.entry_dy], [te, 0, 'outCubic']] }, tags: ['occluder', 'near'] }; };
    if (n.left) L.push(occ(n.left, 'l', n.lx));
    if (n.right) L.push(occ(n.right, 'r', n.rx));
    const cam = camKeys(ta, tb, t => { const u = ease(n.ease, cl((t - ta) / n.dur)); return { x: n.cam[0], y: n.cam[1], zoom: n.cam[2], d: mix(n.d[0], n.d[1], u) }; });
    return { layers: L, camera: cam, post: {}, sfx: [{ t: t0 + 0.05, sound: 'whoosh', db: -16 }, { t: ta + 0.1, sound: 'whoosh_deep', db: -18 }] };
  },
};

// ══ portal_pullback_reveal ═══════════════════════════════════════════════════════════════════════════════════════════════
// geometry: the gate (a cut-out whose doorway is transparent or keyed) sits at gate_rect in the world; the new world plate sits
// around it with a hole exactly at the doorway, drawn ABOVE the old world (so the old world is only seen through the door).
SK.portal_pullback_reveal = {
  family: 'transition', dur: 1.1, inputs: ['png:gate (open doorway)', 'image:new world plate', 'tags:the old world (sinks)'],
  doc: 'PORTAL PULL-BACK: huge defocused pillars come in from both sides and become a monumental gate as the camera pulls back; the previous scene is still visible THROUGH the doorway, then sinks below the threshold and the door shows only sky. The new world (plate) has a hole at the doorway and covers the old world everywhere else; the camera zooms out about the door (zoom from → to) keeping its dolly d.',
  params: { gate: 'gate', gate_rect: [0, 0, 900, 1100], door: [0.32, 0.22, 0.68, 0.96], plate: 'plate', plate_rect: [0, 0, 6000, 3400], center: null, zoom: [1, 0.25], d: 0,
    ease: 'outCubic', blur: [14, 0], old: [], old_shrink: 2.2, sink: 600, sink_t: [0.65, 1.1], sink_ease: 'inCubic', feather: 2, order: 30, out: null },
  example: { skill: 'portal_pullback_reveal', t: 5.0, dur: 1.1, gate: 'gate', plate: 'forest' },
  expand(n, E) {
    const t0 = fr(n.t), t1 = t0 + n.dur, out = n.out != null ? +n.out : Infinity, g = n.gate_rect, p = n.plate_rect;
    const dx0 = g[0] - g[2] / 2 + n.door[0] * g[2], dy0 = g[1] - g[3] / 2 + n.door[1] * g[3], dx1 = g[0] - g[2] / 2 + n.door[2] * g[2], dy1 = g[1] - g[3] / 2 + n.door[3] * g[3];
    const px0 = p[0] - p[2] / 2, py0 = p[1] - p[3] / 2, hole = [(dx0 - px0) / p[2], (dy0 - py0) / p[3], (dx1 - px0) / p[2], (dy1 - py0) / p[3]];
    const c = n.center || [(dx0 + dx1) / 2, (dy0 + dy1) / 2];
    const L = [
      { id: n.id + '_plate', kind: 'procedural', gen: 'r1_img_hole', src: n.plate, holes: [hole], feather: n.feather, x: p[0], y: p[1], w: p[2], h: p[3], z: 1, dof: false, in: t0, out, order: n.order, tags: ['plate', 'portal'] },
      { id: n.id + '_gate', kind: 'image', src: n.gate, x: g[0], y: g[1], w: g[2], h: g[3], z: 1, dof: false, in: t0, out, order: n.order + 0.1,
        keys: { blur: [[t0, n.blur[0]], [t0 + n.dur * 0.75, n.blur[1], 'inOutSine']] }, tags: ['gate', 'portal'] }];
    const cam = camKeys(t0, t1, t => { const u = ease(n.ease, cl((t - t0) / n.dur)); return { x: c[0], y: c[1], zoom: Math.exp(mix(Math.log(n.zoom[0]), Math.log(n.zoom[1]), u)), d: n.d }; });
    // the old world, seen through the door, shrinks only `old_shrink`× while the gate shrinks zoom[0]/zoom[1]× (2.5D): every
    // layer with one of the `old` tags gets scale + dx/dy keys about the door centre, then sinks below the threshold and ends
    const s0 = t0 + n.sink_t[0], s1 = t0 + n.sink_t[1], N = Math.max(8, Math.round(n.dur * OFPS)), seen = new Set();
    const keyAt = (k, t, def) => { if (!Array.isArray(k) || !k.length) return def; let v = k[0][1]; for (const q of k) if (q[0] <= t + 1e-6) v = q[1]; return v; };
    for (const tag of n.old || []) for (const Lo of E.find(tag)) { if (seen.has(Lo) || (Lo.id && Lo.id.startsWith(n.id))) continue; seen.add(Lo);
      if (Lo.space === 'screen') continue;
      const ks = Lo.keys || {}, X0 = keyAt(ks.x, t0, fin(Lo.x, 0)) + keyAt(ks.dx, t0, 0), Y0 = keyAt(ks.y, t0, fin(Lo.y, 0)) + keyAt(ks.dy, t0, 0);
      const sc = [], dx = [], dy = [];
      for (let i = 0; i <= N; i++) { const u = i / N, t = t0 + n.dur * u, e = ease(n.ease, u), zr = Math.exp(mix(0, Math.log(n.zoom[0] / n.zoom[1]), e)), f = Math.exp(mix(0, Math.log(n.old_shrink), e));
        const k = zr / f, sk = t <= s0 ? 0 : n.sink * ease(n.sink_ease, cl((t - s0) / (s1 - s0)));
        sc.push([t, k, 'linear']); dx.push([t, (X0 - c[0]) * (k - 1), 'linear']); dy.push([t, (Y0 - c[1]) * (k - 1) + sk, 'linear']); }
      E.keys(Lo, 'scale', sc); E.keys(Lo, 'dx', dx); E.keys(Lo, 'dy', dy); E.end(Lo, Math.max(s1, t0 + n.dur) + 0.05); }
    return { layers: L, camera: cam, post: {}, sfx: [{ t: t0, sound: 'whoosh_deep', db: -10 }] };
  },
};

// ══ scene_stack_tilt ═════════════════════════════════════════════════════════════════════════════════════════════════════
SK.scene_stack_tilt = {
  family: 'transition', dur: 0.75, inputs: ['world A (above)', 'image:world B plate (below)', 'png:world B hero (rises extra)'],
  doc: 'The whole scene slides UP out of the frame with a straight bottom edge, and the next world rises from below, as if the camera tilted down to a lower level of one tall world: a camera move straight down (y from → to, ease) onto world B placed under world A; B\'s hero rises an extra 0.15 H (parallax).',
  params: { from: [0, 0, 1], to: [0, 1500, 1], d: 0, ease: 'inOutCubic', plate: null, plate_rect: [0, 1500, 4000, 2300], hero: null, hero_rect: [0, 1600, 1600, 900], hero_rise: 160,
    order: 40, out: null },
  example: { skill: 'scene_stack_tilt', t: 8.0, dur: 0.75, plate: 'ruins_plate', hero: 'ruins' },
  expand(n, E) {
    const t0 = fr(n.t), t1 = t0 + n.dur, out = n.out != null ? +n.out : Infinity, L = [];
    if (n.plate) L.push({ id: n.id + '_plate', kind: 'image', src: n.plate, x: n.plate_rect[0], y: n.plate_rect[1], w: n.plate_rect[2], h: n.plate_rect[3], z: 1, dof: false, in: t0 - 0.02, out, order: n.order, tags: ['plate', 'tilt'] });
    if (n.hero) L.push({ id: n.id + '_hero', kind: 'image', src: n.hero, x: n.hero_rect[0], y: n.hero_rect[1], w: n.hero_rect[2], h: n.hero_rect[3], z: 1, dof: false, in: t0 - 0.02, out, order: n.order + 0.1,
      keys: { dy: [[t0, n.hero_rise], [t1 + 0.2, 0, 'outCubic']] }, tags: ['hero', 'tilt'] });
    const cam = camKeys(t0, t1, t => { const u = ease(n.ease, cl((t - t0) / n.dur)); return { x: mix(n.from[0], n.to[0], u), y: mix(n.from[1], n.to[1], u), zoom: mix(n.from[2], n.to[2], u), d: n.d }; });
    return { layers: L, camera: cam, post: {}, sfx: [{ t: t0, sound: 'whoosh', db: -12 }] };
  },
};

// ══ spinning_occluder_wipe ═══════════════════════════════════════════════════════════════════════════════════════════════
SK.spinning_occluder_wipe = {
  family: 'transition', dur: 1.3, inputs: ['png|\'radiation\':occluder', 'image:next world'],
  doc: 'A big round object (a shield, a warning disc), out of focus and spinning, sweeps across the lens; the next world appears exactly behind it — the wipe edge rides the occluder\'s centre (a screen-space occluder, a world-space next plate with a wipe mask that follows it).',
  params: { occluder: 'radiation', size: 0.5, y: 0.52, x: [-0.3, 1.3], spin: 40, blur: 8, ease: 'inOutSine', next: null, next_rect: [0, 0, 2400, 1350], z: 1, order: 45, out: null },
  example: { skill: 'spinning_occluder_wipe', t: 10.3, dur: 1.3, next: 'aerial' },
  expand(n, E) {
    const t0 = fr(n.t), t1 = t0 + n.dur, out = n.out != null ? +n.out : Infinity, D = n.size * W, id = n.id + '_occ', kx = [], kr = [];
    for (let i = 0; i <= 30; i++) { const u = i / 30, t = t0 + n.dur * u; kx.push([t, W * mix(n.x[0], n.x[1], ease(n.ease, u)), 'linear']); kr.push([t, n.spin * n.dur * u, 'linear']); }
    const occ = n.occluder === 'radiation'
      ? { id, kind: 'procedural', gen: 'r1_disc', seed: n.id, w: D, h: D }
      : { id, kind: 'image', src: n.occluder, w: D, h: D * (E.img(n.occluder) ? 1 / E.img(n.occluder).aspect : 1) };
    Object.assign(occ, { space: 'screen', x: kx[0][1], y: n.y * H, anchor: [0.5, 0.5], blur: n.blur, dof: false, in: t0, out: t1 + 0.02, order: 90,
      keys: { x: kx, rot: kr }, shadow: { dx: 0, dy: 14, blur: 40, alpha: 0.5 }, tags: ['occluder', 'fx'] });
    const L = [occ];
    if (n.next) L.push({ id: n.id + '_next', kind: 'image', src: n.next, x: n.next_rect[0], y: n.next_rect[1], w: n.next_rect[2], h: n.next_rect[3], z: n.z, dof: false, in: t0, out,
      order: n.order, mask: { type: 'wipe', dir: 'right', t0, dur: n.dur, ease: n.ease, follow: id, feather: 6, hard: true }, tags: ['plate', 'next'] });
    return { layers: L, camera: [], post: {}, sfx: [{ t: t0 + n.dur * 0.35, sound: 'whoosh', db: -9 }] };
  },
};

// ══ prints, the gallery wall, light leaks, the focus window ═════════════════════════════════════════════════════════════
// a print on the wall: the picture cover-fit, a thin dark edge (a stretched canvas), optional crop / focus / css grade
GEN.r1_print = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), k = pw / fin(p.w, pw), w = fin(p.w, pw), h = fin(p.h, ph), e = fin(p.edge, 3), im = p.src ? IMG(p.src) : null;
  x.scale(k, k); x.fillStyle = p.edge_color || '#151311'; x.fillRect(0, 0, w, h);
  if (im) { x.save(); if (p.css) x.filter = p.css; drawCover(x, im, e, e, w - 2 * e, h - 2 * e, p.crop, p.focus); x.restore(); }
  const g = x.createLinearGradient(0, 0, w, h); g.addColorStop(0, 'rgba(255,255,255,0.05)'); g.addColorStop(1, 'rgba(0,0,0,0.12)'); x.fillStyle = g; x.fillRect(e, e, w - 2 * e, h - 2 * e);
  return c;
};
// an elongated warm flare (film burn): white-hot core → yellow → orange → transparent
GEN.r1_leak = (p, pw, ph) => {
  const c = canvas(pw, ph), x = c.getContext('2d'), cols = p.colors || ['#FFF2C0', '#FFB347', '#FF7A30'];
  x.translate(pw / 2, ph / 2); x.scale(1, ph / pw);
  const g = x.createRadialGradient(0, 0, 0, 0, 0, pw / 2);
  g.addColorStop(0, rgba(cols[0], 1)); g.addColorStop(0.25, rgba(cols[1], 0.85)); g.addColorStop(0.6, rgba(cols[2], 0.35)); g.addColorStop(1, rgba(cols[2], 0));
  x.fillStyle = g; x.beginPath(); x.arc(0, 0, pw / 2, 0, TAU); x.fill(); return c;
};

SK.print_portal = {
  family: 'transition', dur: 0.25, inputs: ['image:the world that becomes a print', 'image:wall'],
  doc: 'A full-frame painted world shrinks into a framed print hanging on a concrete gallery wall (mode out: the camera zooms out from 1.15× to 0.82× of the print-filling zoom, the wall appears around it); at the end of the wall the camera pushes into the last print until it becomes the full-frame world again (mode in: from the current framing to 1.35× the start, onto the print\'s centre).',
  params: { mode: 'out', print: null, rect: [0, 0, 1600, 900], edge: 3, css: null, focus: null, wall: null, wall_rect: null, from: null, target: null, scale: [1.15, 0.82], ease: 'outCubic',
    shadow: [0, 12, 30, 0.6], d: 0, z: 1, order: 50, out: null },
  example: { skill: 'print_portal', t: 12.3, dur: 0.25, print: 'aerial', wall: 'wall' },
  expand(n, E) {
    const t0 = fr(n.t), t1 = t0 + n.dur, r = n.rect, out = n.out != null ? +n.out : Infinity, sdf = 1000 / (1000 * n.z - n.d), zf = Math.max(W / r[2], H / r[3]) / sdf, L = [], sh = n.shadow;
    if (n.print) L.push({ id: n.id + '_print', kind: 'procedural', gen: 'r1_print', src: n.print, edge: n.edge, css: n.css, focus: n.focus, x: r[0], y: r[1], w: r[2], h: r[3], z: n.z, dof: false,
      in: t0, out, order: n.order + 0.2, shadow: { dx: sh[0], dy: sh[1], blur: sh[2], alpha: sh[3] }, tags: ['print', 'gallery'] });
    if (n.wall && n.wall_rect) L.push({ id: n.id + '_wall', kind: 'image', src: n.wall, x: n.wall_rect[0], y: n.wall_rect[1], w: n.wall_rect[2], h: n.wall_rect[3], z: n.z, dof: false,
      in: t0, out, order: n.order, tags: ['wall', 'gallery'] });
    const tg = n.target || [r[0], r[1]], f = n.from || [r[0], r[1], zf * n.scale[0]], to = n.mode === 'in' ? [tg[0], tg[1], f[2] * n.scale[1]] : [tg[0], tg[1], zf * n.scale[1]];
    const cam = camKeys(t0, t1, t => { const u = ease(n.ease, cl((t - t0) / n.dur)); return { x: mix(f[0], to[0], u), y: mix(f[1], to[1], u), zoom: Math.exp(mix(Math.log(f[2]), Math.log(to[2]), u)), d: n.d }; });
    return { layers: L, camera: cam, post: {}, sfx: [{ t: t0, sound: n.mode === 'in' ? 'whoosh_deep' : 'swoosh', db: -14 }] };
  },
};

SK.gallery_wall_truck = {
  family: 'collage', dur: 8.5, inputs: ['image:wall', 'images:prints[]', 'pngs:artefacts[] (nearer)'],
  doc: 'The camera glides sideways along a concrete wall hung with large prints (0.55-0.65 W, partly overlapping, drop shadows, warm spot pools), while artefacts on plinths pass ~1.25× faster in front of them (a nearer depth): a 0.5 s ease-in, then a constant truck; the spoken list runs over it, not word-locked.',
  params: { wall: 'wall', wall_rect: [3000, 0, 9000, 3000], prints: [], props: [], spots: [], speed: 0.45, ease_in: 0.5, y: 0, zoom: 1, x0: 0, d: 0, cam_t: null, order: 50, out: null },
  example: { skill: 'gallery_wall_truck', t: 12.5, dur: 8.5, prints: [{ src: 'p1', rect: [0, -40, 1150, 760] }] },
  expand(n, E) {
    const t0 = fr(n.t), t1 = t0 + n.dur, out = n.out != null ? +n.out : Infinity, L = [], v = n.speed * W / (n.zoom * 1000 / (1000 - n.d));     // world px / s
    if (n.wall) { const wr = n.wall_rect, im = E.img(n.wall), tw = wr[3] * (im ? im.aspect : 1), nt = Math.max(1, Math.ceil(wr[2] / tw));   // mirrored tiles side by side
      for (let i = 0; i < nt; i++) L.push({ id: `${n.id}_wall${i}`, kind: 'image', src: n.wall, x: wr[0] - wr[2] / 2 + tw * (i + 0.5), y: wr[1], w: tw + 2, h: wr[3], z: 1, flip: i % 2 === 1,
        dof: false, in: t0 - 0.02, out, order: n.order, tags: ['wall'] }); }
    n.spots.forEach((s, i) => L.push({ id: `${n.id}_spot${i}`, kind: 'procedural', gen: 'r1_glow', color: s.color || '#FFE7C2', alpha: fin(s.a, 0.32), falloff: 1.8, x: s.x, y: s.y,
      w: fin(s.w, 1500), h: fin(s.h, 1300), z: 1, dof: false, in: t0 - 0.02, out, order: n.order + 0.05, blend: 'screen', tags: ['fx', 'spot'] }));
    n.prints.forEach((p, i) => { const sh = p.shadow || [0, 14, 34, 0.62];
      L.push({ id: `${n.id}_p${i}`, kind: 'procedural', gen: 'r1_print', src: p.src, css: p.css, crop: p.crop, focus: p.focus, edge: fin(p.edge, 3), x: p.rect[0], y: p.rect[1], w: p.rect[2], h: p.rect[3],
        rot: fin(p.rot, 0), z: 1, dof: false, in: t0 - 0.02, out, order: n.order + 0.2 + i * 0.01, shadow: { dx: sh[0], dy: sh[1], blur: sh[2], alpha: sh[3] }, tags: ['print', 'gallery'] }); });
    n.props.forEach((p, i) => { const im = E.img(p.src), h = p.h, w = h * (im ? im.aspect : 1), z = fin(p.z, 0.8);
      if (p.plinth) L.push({ id: `${n.id}_plinth${i}`, kind: 'rect', x: p.x, y: p.y + h / 2 + p.plinth[1] / 2 - 6, w: p.plinth[0], h: p.plinth[1], fill: '#0E0D0C', z, dof: false, in: t0 - 0.02, out,
        order: n.order + 1 + i * 0.01, shadow: { dx: 0, dy: 16, blur: 30, alpha: 0.6 }, tags: ['plinth'] });
      L.push({ id: `${n.id}_prop${i}`, kind: 'image', src: p.src, x: p.x, y: p.y, w, h, z, rot: fin(p.rot, 0), flip: !!p.flip, dof: false, blur: fin(p.blur, 0), in: t0 - 0.02, out,
        order: n.order + 1.005 + i * 0.01, shadow: { dx: 6, dy: 14, blur: 26, alpha: 0.65 }, tags: ['prop', 'artefact'] }); });
    const ct = n.cam_t != null ? fr(+n.cam_t) : t0, ei = n.ease_in, xAt = t => { const s = Math.max(0, t - ct); return n.x0 + (s < ei ? v * s * s / (2 * ei) : v * (ei / 2 + (s - ei))); };
    const cam = camKeys(ct, t1, t => ({ x: xAt(t), y: n.y, zoom: n.zoom, d: n.d }));         // the camera may start later than the layers (cam_t)
    return { layers: L, camera: cam, post: {}, sfx: [] };
  },
};

SK.light_leak_cut = {
  family: 'transition', dur: 0.3, inputs: ['the two shots (the cut sits at t)'],
  doc: 'An orange film burn flares across the picture from left to right, the frame goes almost white, and on the brightest frame the picture has changed: a screen-space flare (white-hot core, yellow, orange) sweeping L→R with a warm full-frame wash; peak at t (the hard cut hides in it). `pink` colours for the second kind.',
  params: { pre: 0.2, post: 0.13, colors: ['#FFF2C0', '#FFB347', '#FF7A30'], peak: 0.92, wash: 0.55, width: 1.1, y: 0.5, x: [-0.35, 1.25], order: 95 },
  example: { skill: 'light_leak_cut', t: 22.9 },
  expand(n, E) {
    const tc = fr(n.t), t0 = tc - n.pre, t1 = tc + n.post, w = n.width * W, id = n.id;
    const kx = [[t0, W * n.x[0]], [t1, W * n.x[1], 'inOutSine']];
    const op = [[t0, 0], [tc - 1 / OFPS, n.peak, 'inQuad'], [tc + 1 / OFPS, n.peak], [t1, 0, 'outQuad']];
    return { layers: [
      { id: id + '_flare', kind: 'procedural', gen: 'r1_leak', colors: n.colors, space: 'screen', x: kx[0][1], y: n.y * H, w, h: H * 1.6, rot: 12, dof: false, in: t0, out: t1 + 0.01,
        order: n.order, blend: 'screen', keys: { x: kx, op }, tags: ['fx', 'leak'] },
      { id: id + '_wash', kind: 'fill', color: n.colors[1], alpha: 1, space: 'screen', in: t0, out: t1 + 0.01, order: n.order - 0.1, blend: 'screen',
        keys: { op: [[t0, 0], [tc, n.wash, 'inQuad'], [t1, 0, 'outQuad']] }, tags: ['fx', 'leak'] }],
      camera: [], post: {}, sfx: [{ t: t0, sound: 'whoosh', db: -14 }, { t: tc - 0.03, sound: 'glitch', db: -20 }] };
  },
};

let FW1 = null, FW2 = null, FW3 = null;
SK.focus_window = {
  family: 'grade', dur: 10, inputs: [],
  doc: 'A focus window: inside an inset rectangle the picture is sharp, outside it the image is blurred and darker (a soft lens edge, the frame without the creator\'s white line and handle). Screen pass.',
  params: { rect: [0.096, 0.093, 0.904, 0.9], blur: 10, darken: 0.4, feather: 34 },
  example: { skill: 'focus_window', t: 0, dur: 25 },
  expand(n, E) {
    addPass(E, n.t, n.t + n.dur, X => {
      const hw = W / 2, hh = H / 2; if (!FW1) { FW1 = canvas(hw, hh); FW2 = canvas(W, H); FW3 = canvas(W, H); }
      const a = FW1.getContext('2d'), s = FW2.getContext('2d'), m = FW3.getContext('2d');
      rst(s); s.globalCompositeOperation = 'copy'; s.drawImage(X.canvas, 0, 0); rst(s);              // the sharp frame
      rst(a); a.globalCompositeOperation = 'copy'; a.filter = `blur(${(n.blur / 2).toFixed(1)}px)`; a.drawImage(X.canvas, 0, 0, hw, hh); rst(a);
      a.fillStyle = `rgba(0,0,0,${n.darken})`; a.fillRect(0, 0, hw, hh);
      rst(X); X.globalCompositeOperation = 'copy'; X.drawImage(FW1, 0, 0, W, H); rst(X);              // blurred + darker everywhere
      rst(m); m.clearRect(0, 0, W, H); m.filter = `blur(${n.feather}px)`; m.fillStyle = '#000';         // the sharp window, feathered
      const r = n.rect; m.fillRect(r[0] * W, r[1] * H, (r[2] - r[0]) * W, (r[3] - r[1]) * H); rst(m);
      m.globalCompositeOperation = 'source-in'; m.drawImage(FW2, 0, 0); rst(m);
      X.drawImage(FW3, 0, 0); rst(X);
    });
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};

// ══ ember_drift — glowing sparks drifting up through the red-sky worlds, in SCREEN space (they keep their size through
//    any camera zoom: the core's world particles shrink with a 7× portal pull-back) ═══════════════════════════════════════
let EMB = null;
function emberSprite() { if (EMB) return EMB; EMB = canvas(32, 32); const x = EMB.getContext('2d'), g = x.createRadialGradient(16, 16, 0, 16, 16, 16);
  g.addColorStop(0, 'rgba(255,240,200,1)'); g.addColorStop(0.25, 'rgba(255,190,80,0.9)'); g.addColorStop(0.6, 'rgba(255,110,30,0.35)'); g.addColorStop(1, 'rgba(255,80,20,0)');
  x.fillStyle = g; x.fillRect(0, 0, 32, 32); return EMB; }
SK.ember_drift = {
  family: 'atmosphere', dur: 12, inputs: [],
  doc: 'Small glowing orange embers drift up and sideways through the whole red-sky sequence, flickering, a few big soft ones out of focus — a screen-space pass, so they keep their size through dollies, zooms and portals.',
  params: { n: 46, size: [3, 7], soft: 6, soft_size: [12, 22], speed: [40, 110], dir: -62, spread: 30, alpha: [0.45, 1], seed: 7, fade: 0.4 },
  example: { skill: 'ember_drift', t: 0, dur: 12.4 },
  expand(n, E) {
    const r = U.rng(strSeed(n.seed + 'emb')), P = [];
    for (let i = 0; i < n.n + n.soft; i++) { const soft = i >= n.n, a = (n.dir + (r() - 0.5) * n.spread) * DEG, v = mix(n.speed[0], n.speed[1], r()) * (soft ? 0.6 : 1);
      P.push({ x0: r() * (W + 200), y0: r() * (H + 200), vx: Math.cos(a) * v, vy: Math.sin(a) * v, s: soft ? mix(n.soft_size[0], n.soft_size[1], r()) : mix(n.size[0], n.size[1], r()),
        al: mix(n.alpha[0], n.alpha[1], r()) * (soft ? 0.45 : 1), hz: 2 + 4 * r(), ph: r() * TAU }); }
    const t0 = n.t, t1 = n.t + n.dur;
    addPass(E, t0, t1, (X, t) => { const sp = emberSprite(), env = cl((t - t0) / n.fade) * cl((t1 - t) / n.fade); if (env <= 0) return;
      X.globalCompositeOperation = 'lighter';
      for (const p of P) { const px = ((p.x0 + p.vx * t) % (W + 200) + (W + 200)) % (W + 200) - 100, py = ((p.y0 + p.vy * t) % (H + 200) + (H + 200)) % (H + 200) - 100;
        const a = env * p.al * (0.62 + 0.38 * Math.sin(TAU * p.hz * t + p.ph)); if (a < 0.01) continue;
        X.globalAlpha = a; X.drawImage(sp, px - p.s, py - p.s, 2 * p.s, 2 * p.s); }
      X.globalAlpha = 1; X.globalCompositeOperation = 'source-over'; });
    return { layers: [], camera: [], post: {}, sfx: [] };
  },
};

XC.r01 = { get RG() { return RG; }, camKeys, addPass, drawCover, version: '1.0' };
} catch (e) { if (typeof window !== 'undefined') window.__err_r01 = String(e && e.stack || e); }
})();
