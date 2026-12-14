// xedit/js/skills_roster.js — ROSTER: the "list documentary" edit learned from r13 (sam__vfx 1946937034658201611,
// "six poor versus privileged rappers, starting with 21 Savage", 46.7 s, ONE hidden hard cut). Study + frame-exact numbers:
// frontier_refs/xedit/study/r13/STUDY.md + skills.json. Replica: frontier_refs/xedit/replicas/r13_dictators.
//
// Six mini-edits, each 2-3 simple devices done cleanly, every device landing on the word it shows:
//   A crowd of cut-outs rises in dark-teal fog under press flashes → the hook title types on during a tilt-up →
//     neon trend arrows (red down / green up) draw beside the group, then burn away into smoke;
//   B polaroids flip up onto a dusty black plate on each name → pull-back, four more slide in → a red neon lightning
//     crack splits the two camps ("versus") → the hero cut-out rises in front → the cards scatter out;
//   C the real name types in a hand-lettered lower third → two UI cards flip in (360° about the horizontal axis) and out;
//   D colour drains to black & white on the beat drop → defocus through black;
//   E a cork board: a red string runs from pin to pin and the camera follows it photo to photo → a torn note types;
//   F a performer cut-out on a red duotone plate, blood drips running down behind him.
//
// What this pack adds (all inside this file; the core is untouched):
//  • rs_dyn — dynamic canvases: a procedural layer whose canvas a HOOK.pre pass redraws (pure function of t) only when its
//    state key changes. Position / scale / opacity stay ordinary layer keys (the core's motion blur sees them).
//  • card3d — a perspective card renderer (rotation about the card's horizontal axis drawn in horizontal bands, the
//    mirrored face shows past 90°, light falls off with the angle, in-canvas temporal supersampling on fast flips).
//  • neon polylines with a draw-on / retract range and a noise "burn away" into smoke (per-pixel on the line's canvas).
//  • photo treatments baked once per texture: under-lit crowd (faces crushed), duotone, spot colour, B&W, toned prints.
//  • procedural grounds: dark-teal fog, dusty black, orange cork; push pins, flares, torn paper strips, UI cards.
//  • a post pass (S.roster_post): fine horizontal scanlines + drifting dust specks over the whole frame.
// The pack decodes S.images itself (the core keeps its sources private) — only when a spec uses a ROSTER skill.
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, PRESET = XC.PRESET, U = XC.U, HOOK = XC.HOOK;
const fin = U.fin, mix = U.mix, cl = U.cl, sg = U.sg;
const TAU = Math.PI * 2, DEG = Math.PI / 180;
const BEFORE = new Set(Object.keys(SK));
const clone = o => JSON.parse(JSON.stringify(o === undefined ? null : o));
const mkc = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const cx2 = c => { const x = c.getContext('2d'); x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; return x; };
const EZ = (name, x) => U.ease(name, cl(x));
const outCub = x => 1 - Math.pow(1 - cl(x), 3), inCub = x => Math.pow(cl(x), 3), smooth = x => { x = cl(x); return x * x * (3 - 2 * x); };
const hh = (i, k = 0, s = 0) => U.hash(i, k, s);
const rgb = U.rgb;
const rgbaS = (c, a) => U.rgba(c, a);

// ── images: decoded by the pack (only for specs that use it) ──────────────────────────────────────────────────────
const IMG = {};
function loadImages() {
  const imgs = (typeof S !== 'undefined' && S && S.images) || {};
  return Promise.all(Object.keys(imgs).map(id => new Promise(res => {
    const im = new Image();
    im.onload = () => { const done = () => { IMG[id] = { el: im, w: im.naturalWidth, h: im.naturalHeight }; res(); };
      (im.decode ? im.decode() : Promise.resolve()).then(done, done); };
    im.onerror = () => res(); im.src = imgs[id]; })));
}
let ON = false;                                                   // true once a spec uses this pack
const MINE = new Set();
const _build = XC.build;
XC.build = function () {
  let uses = false;
  try { uses = !!S.roster || !!S.roster_post || (S.timeline || []).some(n => MINE.has(n.skill)); } catch (e) { uses = false; }
  if (!uses) return _build();
  ON = true;
  window.__wait = loadImages().then(() => { _build(); return window.__wait; });
};

// ── value noise (deterministic) ───────────────────────────────────────────────────────────────────────────────────
function noiseCanvas(w, h, cell, seed, octaves = 3) {        // grey value noise, 0..255, smooth (bilinear upscales)
  const c = mkc(w, h), x = cx2(c); x.fillStyle = '#808080'; x.fillRect(0, 0, w, h);
  let amp = 0.55;
  for (let o = 0; o < octaves; o++) {
    const cw = Math.max(2, Math.ceil(w / cell) + 2), ch = Math.max(2, Math.ceil(h / cell) + 2), s = mkc(cw, ch), sx = s.getContext('2d');
    const d = sx.createImageData(cw, ch);
    for (let i = 0; i < cw * ch; i++) { const v = 128 + (hh(i, o + 1, seed) - 0.5) * 255 * amp * 2; d.data[i * 4] = d.data[i * 4 + 1] = d.data[i * 4 + 2] = cl(v, 0, 255); d.data[i * 4 + 3] = 255; }
    sx.putImageData(d, 0, 0);
    x.globalAlpha = o === 0 ? 1 : 0.5; x.drawImage(s, 0, 0, cw - 1, ch - 1, -cell * 0.5, -cell * 0.5, (cw - 1) * cell, (ch - 1) * cell);
    cell /= 2.3; amp *= 0.6;
  }
  x.globalAlpha = 1; return c;
}
function specks(x, w, h, n, col, a0, a1, s0, s1, seed) {
  for (let i = 0; i < n; i++) { const r = k => hh(i, k, seed);
    x.fillStyle = rgbaS(col, mix(a0, a1, r(1))); const s = mix(s0, s1, r(2) * r(2));
    x.beginPath(); x.arc(r(3) * w, r(4) * h, s / 2, 0, TAU); x.fill(); }
}

// ── grounds ───────────────────────────────────────────────────────────────────────────────────────────────────────
// gen 'rs_ground': style 'teal' (dark-teal fog, r13 A), 'dust' (near-black dusty concrete, B/C), 'cork' (orange cork board, E),
// or 'solid'. Fields: colors [centre, edge], mottle (0..1), specks (count per megapixel), seed.
GEN.rs_ground = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c), st = p.style || 'dust', seed = fin(p.seed, 7), k = pw / Math.max(1, fin(p.w, pw));
  if (st === 'cork') return corkCanvas(p, pw, ph, k, seed);
  const cols = p.colors || (st === 'teal' ? ['#0B232C', '#010506'] : ['#15181B', '#07090A']);
  const g = x.createRadialGradient(pw * 0.5, ph * 0.46, 0, pw * 0.5, ph * 0.46, Math.hypot(pw, ph) * 0.55);
  g.addColorStop(0, cols[0]); g.addColorStop(1, cols[1]); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const mot = fin(p.mottle, st === 'teal' ? 0.5 : 0.65);
  if (mot > 0) {                                                  // low-frequency mottling: fog (teal) or concrete (dust)
    const n = noiseCanvas(Math.ceil(pw / 4), Math.ceil(ph / 4), 70 * k / 4 * (st === 'teal' ? 2.2 : 1), seed, 4);
    x.globalCompositeOperation = 'overlay'; x.globalAlpha = 0.22 * mot; x.drawImage(n, 0, 0, pw, ph);
    x.globalCompositeOperation = 'soft-light'; x.globalAlpha = 0.35 * mot; x.drawImage(n, 0, 0, pw, ph);
    x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
  }
  if (st === 'dust') {                                            // fine grit + faint scratches + white dust specks
    specks(x, pw, ph, Math.round(pw * ph / 1e6 * 900), '#000000', 0.15, 0.4, 1 * k, 2.4 * k, seed + 3);
    specks(x, pw, ph, Math.round(pw * ph / 1e6 * fin(p.specks, 260)), '#FFFFFF', 0.03, 0.11, 1.4 * k, 3.6 * k, seed + 4);
    x.strokeStyle = 'rgba(255,255,255,0.035)'; x.lineWidth = Math.max(1, 1.1 * k);
    for (let i = 0; i < 26; i++) { const r = q => hh(i, q, seed + 9), X = r(1) * pw, Y = r(2) * ph, a = r(3) * TAU, l = (30 + r(4) * 160) * k;
      x.beginPath(); x.moveTo(X, Y); x.quadraticCurveTo(X + Math.cos(a) * l * 0.5 + (r(5) - 0.5) * 20 * k, Y + Math.sin(a) * l * 0.5, X + Math.cos(a) * l, Y + Math.sin(a) * l); x.stroke(); }
  } else if (st === 'teal') {
    specks(x, pw, ph, Math.round(pw * ph / 1e6 * fin(p.specks, 120)), '#BFE6F0', 0.02, 0.07, 1.2 * k, 3 * k, seed + 4);
  }
  return c;
};
function corkCanvas(p, pw, ph, k, seed) {                         // dense granules, three tones, soft mottling
  const c = mkc(pw, ph), x = cx2(c);
  x.fillStyle = p.base || '#C08848'; x.fillRect(0, 0, pw, ph);
  const n = noiseCanvas(Math.ceil(pw / 6), Math.ceil(ph / 6), 40 * k / 6, seed, 3);
  x.globalCompositeOperation = 'soft-light'; x.globalAlpha = 0.55; x.drawImage(n, 0, 0, pw, ph);
  x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
  // granules: per-pixel on a half-res buffer (dark pits, light crumbs, orange chips), then drawn up (soft like the ref)
  const gw = Math.ceil(pw / 2), gh = Math.ceil(ph / 2), gcan = mkc(gw, gh), gx = gcan.getContext('2d'), d = gx.createImageData(gw, gh), a = d.data;
  const dark = rgb(p.dark || '#6E431D'), light = rgb(p.light || '#E6B676'), chip = rgb(p.chip || '#C7863F');
  const dens = fin(p.density, 1);
  let s = (seed * 2654435761) >>> 0 || 1;
  const R = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; };
  for (let i = 0; i < gw * gh; i++) {
    const r = R(); let col = null, al = 0;
    if (r < 0.16 * dens) { col = dark; al = 0.45 + R() * 0.5; }
    else if (r < 0.30 * dens) { col = light; al = 0.4 + R() * 0.5; }
    else if (r < 0.40 * dens) { col = chip; al = 0.45 + R() * 0.45; }
    if (col) { a[i * 4] = col[0]; a[i * 4 + 1] = col[1]; a[i * 4 + 2] = col[2]; a[i * 4 + 3] = al * 255; }
  }
  gx.putImageData(d, 0, 0);
  x.drawImage(gcan, 0, 0, pw, ph);
  // bigger crumbs (2-5 px) for the coarse look
  specks(x, pw, ph, Math.round(pw * ph / 1e6 * 9000), '#5E3512', 0.35, 0.75, 1.8 * k, 5.2 * k, seed + 11);
  specks(x, pw, ph, Math.round(pw * ph / 1e6 * 7500), '#F4CC8C', 0.3, 0.7, 1.6 * k, 4.6 * k, seed + 12);
  specks(x, pw, ph, Math.round(pw * ph / 1e6 * 2500), '#9A5A22', 0.4, 0.8, 3.0 * k, 7.0 * k, seed + 13);
  return c;
}

// ── sprites: push pin, starburst flare, smoke puff ────────────────────────────────────────────────────────────────
GEN.rs_pin = (p, pw, ph) => {                                     // glossy red push pin seen from the front, slightly above
  const c = mkc(pw, ph), x = cx2(c), R = Math.min(pw, ph) * 0.26, cx = pw * 0.5, cy = ph * 0.42;
  const sh = x.createRadialGradient(cx + R * 0.35, cy + R * 0.9, 0, cx + R * 0.35, cy + R * 0.9, R * 1.6);
  sh.addColorStop(0, 'rgba(0,0,0,0.55)'); sh.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = sh;
  x.beginPath(); x.ellipse(cx + R * 0.35, cy + R * 0.95, R * 1.5, R * 0.85, 0, 0, TAU); x.fill();
  x.fillStyle = '#7A0610'; x.beginPath(); x.ellipse(cx, cy + R * 0.62, R * 0.62, R * 0.36, 0, 0, TAU); x.fill();   // collar
  const g = x.createRadialGradient(cx - R * 0.35, cy - R * 0.4, R * 0.08, cx, cy, R * 1.05);
  g.addColorStop(0, '#FF8A8A'); g.addColorStop(0.25, p.color || '#E3141F'); g.addColorStop(0.75, '#9C0711'); g.addColorStop(1, '#4E0207');
  x.fillStyle = g; x.beginPath(); x.arc(cx, cy, R, 0, TAU); x.fill();
  x.fillStyle = 'rgba(255,255,255,0.85)'; x.beginPath(); x.ellipse(cx - R * 0.38, cy - R * 0.45, R * 0.26, R * 0.16, -0.6, 0, TAU); x.fill();
  return c;
};
GEN.rs_flare = (p, pw, ph) => {                                   // press-camera starburst: core + rays + horizontal streak
  const c = mkc(pw, ph), x = cx2(c), cx = pw / 2, cy = ph / 2, R = Math.min(pw, ph) / 2, core = rgb(p.color || '#CFE6FF');
  const C = a => `rgba(${core[0]},${core[1]},${core[2]},${a})`;
  let g = x.createRadialGradient(cx, cy, 0, cx, cy, R); g.addColorStop(0, C(0.55)); g.addColorStop(0.18, C(0.22)); g.addColorStop(0.5, C(0.06)); g.addColorStop(1, C(0));
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  const nr = Math.round(fin(p.rays, 7));
  x.globalCompositeOperation = 'lighter';
  for (let i = 0; i < nr; i++) { const a = (i / nr + hh(i, 1, fin(p.seed, 3)) * 0.08) * TAU, l = R * (0.45 + hh(i, 2, fin(p.seed, 3)) * 0.5), w = R * 0.022;
    x.save(); x.translate(cx, cy); x.rotate(a); const lg = x.createLinearGradient(0, 0, l, 0); lg.addColorStop(0, C(0.9)); lg.addColorStop(1, C(0));
    x.fillStyle = lg; x.beginPath(); x.moveTo(0, -w); x.lineTo(l, 0); x.lineTo(0, w); x.closePath(); x.fill(); x.restore(); }
  x.save(); x.translate(cx, cy); x.scale(1, 0.05); g = x.createRadialGradient(0, 0, 0, 0, 0, R); g.addColorStop(0, C(0.8)); g.addColorStop(0.4, C(0.25)); g.addColorStop(1, C(0));
  x.fillStyle = g; x.beginPath(); x.arc(0, 0, R, 0, TAU); x.fill(); x.restore();
  g = x.createRadialGradient(cx, cy, 0, cx, cy, R * 0.08); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  return c;
};
GEN.rs_eyes = (p, pw, ph) => {                                    // two glowing red eyes at image fractions (same frame as the photo)
  const c = mkc(pw, ph), x = cx2(c), fw = fin(p.face_w, 0.3) * pw, col = rgb(p.color || '#FF2418');
  const C = a => `rgba(${col[0]},${col[1]},${col[2]},${a})`;
  for (const e of p.eyes || []) { const X = e[0] * pw, Y = e[1] * ph, R = fw * fin(p.glow, 0.3), r = fw * fin(p.core, 0.045);
    let g = x.createRadialGradient(X, Y, 0, X, Y, R); g.addColorStop(0, C(0.75)); g.addColorStop(0.25, C(0.32)); g.addColorStop(1, C(0)); x.fillStyle = g; x.fillRect(X - R, Y - R, 2 * R, 2 * R);
    x.save(); x.translate(X, Y); x.scale(1, 0.18); g = x.createRadialGradient(0, 0, 0, 0, 0, R * 1.6); g.addColorStop(0, C(0.5)); g.addColorStop(1, C(0));   // a short horizontal flare
    x.fillStyle = g; x.fillRect(-R * 1.6, -R * 1.6, R * 3.2, R * 3.2); x.restore();
    g = x.createRadialGradient(X, Y, 0, X, Y, r * 1.6); g.addColorStop(0, 'rgba(255,235,220,1)'); g.addColorStop(0.45, C(1)); g.addColorStop(1, C(0)); x.fillStyle = g; x.fillRect(X - r * 2, Y - r * 2, r * 4, r * 4); }
  return c;
};
let SMOKE = null;
function smokeSprite() {                                          // a soft, lumpy dark puff (built once)
  if (SMOKE) return SMOKE;
  const c = mkc(256, 256), x = cx2(c);
  for (let i = 0; i < 26; i++) { const r = k => hh(i, k, 77), X = 128 + (r(1) - 0.5) * 120, Y = 128 + (r(2) - 0.5) * 120, R = 30 + r(3) * 60;
    const g = x.createRadialGradient(X, Y, 0, X, Y, R); g.addColorStop(0, `rgba(30,32,34,${0.16 + r(4) * 0.12})`); g.addColorStop(1, 'rgba(30,32,34,0)');
    x.fillStyle = g; x.fillRect(X - R, Y - R, 2 * R, 2 * R); }
  return (SMOKE = c);
}

// ── photo treatments (baked once into the texture) ────────────────────────────────────────────────────────────────
// treat: {mode: 'none'|'underlit'|'duotone'|'spot'|'bw'|'tone', …}; used by gen 'rs_photo' and by the card faces.
function treatCanvas(src, w, h, tr, crop, focus) {
  const c = mkc(w, h), x = cx2(c);
  if (!src) { x.fillStyle = '#444'; x.fillRect(0, 0, w, h); return c; }
  let sx = 0, sy = 0, sw = src.w, sh = src.h;
  if (Array.isArray(crop)) { sx = crop[0] * src.w; sy = crop[1] * src.h; sw = (crop[2] - crop[0]) * src.w; sh = (crop[3] - crop[1]) * src.h; }
  const s = Math.max(w / sw, h / sh), cw = w / s, ch = h / s, fx = (focus || [0.5, 0.5])[0], fy = (focus || [0.5, 0.5])[1];
  x.drawImage(src.el, sx + cl((sw - cw) * fx, 0, sw - cw), sy + cl((sh - ch) * fy, 0, sh - ch), cw, ch, 0, 0, w, h);
  const m = tr && tr.mode || 'none';
  if (m === 'none') return c;
  if (m === 'underlit') {                                         // faces crushed, clothes lit from below (r13 A)
    if (tr.contrast) { const c2 = mkc(w, h), y2 = cx2(c2); y2.filter = `contrast(${fin(tr.contrast, 1.25)}) saturate(${fin(tr.sat, 0.85)})`; y2.drawImage(c, 0, 0); y2.filter = 'none';
      x.clearRect(0, 0, w, h); x.drawImage(c2, 0, 0); }
    const pre = fin(tr.head_lit, 0) > 0 && tr.face ? (() => { const k = mkc(w, h); cx2(k).drawImage(c, 0, 0); return k; })() : null;
    const g = x.createLinearGradient(0, 0, 0, h), ma = cl(fin(tr.mid_at, 0.42)), la = cl(ma + fin(tr.low_gap, 0.24));
    g.addColorStop(0, rgbaS(tr.tint || '#02090C', fin(tr.top, 0.9))); g.addColorStop(ma, rgbaS(tr.tint || '#02090C', fin(tr.mid, 0.72)));
    if (la < 0.99) g.addColorStop(la, rgbaS(tr.tint || '#02090C', fin(tr.low, 0.28)));
    g.addColorStop(1, rgbaS(tr.tint || '#02090C', fin(tr.bottom, 0.22)));
    x.globalCompositeOperation = 'source-atop'; x.fillStyle = g; x.fillRect(0, 0, w, h);
    x.globalCompositeOperation = 'source-atop'; x.globalAlpha = fin(tr.teal, 0.18); x.fillStyle = tr.wash || '#2A6070'; x.fillRect(0, 0, w, h);
    x.globalAlpha = 1; x.globalCompositeOperation = 'source-over';
    for (const [side, fv] of [['left', fin(tr.fade_left, 0)], ['right', fin(tr.fade_right, 0)]]) { if (fv <= 0) continue;   // a photo-edge cut
      const gs = side === 'left' ? x.createLinearGradient(w * fv, 0, 0, 0) : x.createLinearGradient(w * (1 - fv), 0, w, 0);
      gs.addColorStop(0, 'rgba(0,0,0,0)'); gs.addColorStop(1, 'rgba(0,0,0,1)'); x.globalCompositeOperation = 'destination-out'; x.fillStyle = gs;
      if (side === 'left') x.fillRect(0, 0, w * fv + 1, h); else x.fillRect(w * (1 - fv) - 1, 0, w * fv + 1, h); x.globalCompositeOperation = 'source-over'; }
    if (pre) {                                                      // Robin 10-15: bodies stay dark, the HEADS stay lit (a hard key + red rim)
      const f = tr.face.box, hx = (f[0] + f[2] / 2) * w, hy = (f[1] + f[3] * 0.4) * h, rx = f[2] * w * fin(tr.head_rx, 0.92), ry = f[3] * h * fin(tr.head_ry, 0.95);
      const k = mkc(w, h), kx = cx2(k); kx.drawImage(pre, 0, 0);
      kx.globalCompositeOperation = 'source-atop';                  // a hard cold key with a red edge: lit, but not friendly
      kx.globalAlpha = fin(tr.head_cold, 0.16); kx.fillStyle = '#8FB6C8'; kx.fillRect(0, 0, w, h);
      const rg = kx.createLinearGradient(hx - rx * 1.2, 0, hx + rx * 1.2, 0); rg.addColorStop(0, 'rgba(255,30,20,1)'); rg.addColorStop(0.45, 'rgba(255,30,20,0)');
      rg.addColorStop(0.55, 'rgba(255,30,20,0)'); rg.addColorStop(1, 'rgba(255,30,20,1)');
      kx.globalCompositeOperation = 'source-atop'; kx.globalAlpha = fin(tr.head_red, 0.3); kx.fillStyle = rg; kx.fillRect(0, 0, w, h);
      kx.globalAlpha = 1; kx.globalCompositeOperation = 'destination-in';
      kx.save(); kx.translate(hx, hy); kx.scale(1, ry / rx);
      const mg = kx.createRadialGradient(0, 0, rx * 0.5, 0, 0, rx * 1.12); mg.addColorStop(0, 'rgba(0,0,0,1)'); mg.addColorStop(1, 'rgba(0,0,0,0)');
      kx.fillStyle = mg; kx.fillRect(-rx * 4, -rx * 4, rx * 8, rx * 8); kx.restore();
      x.globalCompositeOperation = 'source-over'; x.globalAlpha = cl(fin(tr.head_lit, 0.85)); x.drawImage(k, 0, 0); x.globalAlpha = 1;
    }
    const fb = fin(tr.fade_bottom, 0);                              // a body cut above the frame edge dissolves into the dark
    if (fb > 0) { const gf = x.createLinearGradient(0, h * (1 - fb), 0, h); gf.addColorStop(0, 'rgba(0,0,0,0)'); gf.addColorStop(1, 'rgba(0,0,0,1)');
      x.globalCompositeOperation = 'destination-out'; x.fillStyle = gf; x.fillRect(0, h * (1 - fb) - 1, w, h * fb + 2); x.globalCompositeOperation = 'source-over'; }
    return c;
  }
  const d = x.getImageData(0, 0, w, h), a = d.data;
  const lum = i => 0.2126 * a[i] + 0.7152 * a[i + 1] + 0.0722 * a[i + 2];
  if (m === 'duotone') {                                          // luminance → dark … light colour (r13 F red plate)
    const lo = rgb(tr.dark || '#3C0204'), hi = rgb(tr.light || '#FF2A2A'), gam = fin(tr.gamma, 1.0), con = fin(tr.contrast, 1.15);
    for (let i = 0; i < a.length; i += 4) { let v = lum(i) / 255; v = cl((v - 0.5) * con + 0.5); v = Math.pow(v, gam);
      a[i] = mix(lo[0], hi[0], v); a[i + 1] = mix(lo[1], hi[1], v); a[i + 2] = mix(lo[2], hi[2], v); }
  } else if (m === 'spot') {                                      // B&W except one hue range (default: reds)
    const h0 = fin(tr.hue, 0), hw = fin(tr.width, 28), smin = fin(tr.sat_min, 0.28);
    for (let i = 0; i < a.length; i += 4) {
      const r = a[i] / 255, g = a[i + 1] / 255, b = a[i + 2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), dl = mx - mn;
      let hu = 0; if (dl > 1e-5) { if (mx === r) hu = 60 * (((g - b) / dl) % 6); else if (mx === g) hu = 60 * ((b - r) / dl + 2); else hu = 60 * ((r - g) / dl + 4); }
      if (hu < 0) hu += 360; const sat = mx > 0 ? dl / mx : 0;
      let dh = Math.abs(hu - h0); dh = Math.min(dh, 360 - dh);
      const keep = cl(1 - (dh - hw) / 14) * cl((sat - smin) / 0.12);
      const v = lum(i) * fin(tr.bw_gain, 1.0);
      a[i] = mix(v, a[i], keep); a[i + 1] = mix(v, a[i + 1], keep); a[i + 2] = mix(v, a[i + 2], keep);
    }
  } else if (m === 'bw' || m === 'tone') {                        // B&W (+ contrast) or a toned print (sepia / warm)
    const con = fin(tr.contrast, 1.08), tint = tr.tint ? rgb(tr.tint) : null, ta = fin(tr.tint_amt, 0.25), br = fin(tr.bright, 1);
    for (let i = 0; i < a.length; i += 4) { let v = cl(((lum(i) / 255 - 0.5) * con + 0.5) * br) * 255;
      if (tint && m === 'tone') { a[i] = mix(v, v * tint[0] / 160, ta); a[i + 1] = mix(v, v * tint[1] / 160, ta); a[i + 2] = mix(v, v * tint[2] / 160, ta); }
      else { a[i] = a[i + 1] = a[i + 2] = v; } }
  }
  x.putImageData(d, 0, 0);
  return c;
}
// gen 'rs_photo': an image with a treatment baked in; {src, treat, crop, focus, border: {px, color}, aspect}
GEN.rs_photo = (p, pw, ph) => {
  const src = IMG[p.src], b = p.border ? Math.round(fin(p.border.px, 14) * pw / Math.max(1, fin(p.w, pw))) : 0;
  if (!b) return treatCanvas(src, pw, ph, p.treat, p.crop, p.focus);
  const c = mkc(pw, ph), x = cx2(c); x.fillStyle = p.border.color || '#F2F2F0'; x.fillRect(0, 0, pw, ph);
  specks(x, pw, ph, Math.round(pw * ph / 4000), '#8A8478', 0.03, 0.09, 1, 2.2, 5);
  x.drawImage(treatCanvas(src, pw - 2 * b, ph - 2 * b, p.treat, p.crop, p.focus), b, b);
  x.strokeStyle = 'rgba(0,0,0,0.22)'; x.lineWidth = 1; x.strokeRect(b + 0.5, b + 0.5, pw - 2 * b - 1, ph - 2 * b - 1);
  return c;
};

// ── dynamic canvases ──────────────────────────────────────────────────────────────────────────────────────────────
// {kind: 'procedural', gen: 'rs_dyn', w, h, draw(t, ctx, pw, ph, k, L), state(t) → key (redraw only when it changes),
//  dyn_t0, dyn_t1}. k = canvas px per layer unit. Keep blur 0 / dof false on these layers (blur levels would be stale).
const DYN = [];
GEN.rs_dyn = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c);
  const d = { L: p, c, x, pw, ph, k: pw / Math.max(1, fin(p.w, pw)), t0: fin(p.dyn_t0, p.in), t1: fin(p.dyn_t1, isFinite(p.out) ? p.out : 1e9),
    draw: p.draw, state: p.state, last: undefined };
  d.run = t => { const key = d.state ? d.state(t) : t; if (key === d.last) return; d.last = key;
    x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.clearRect(0, 0, pw, ph);
    try { if (d.draw) d.draw(t, x, pw, ph, d.k, d.L); } catch (e) { window.__err = window.__err || `rs_dyn ${p.id}: ${e && e.stack || e}`; } };
  DYN.push(d); d.run(Math.max(0, d.t0));
  return c;
};
if (HOOK) HOOK.pre.push(t => { if (!ON) return; for (const d of DYN) if (t >= d.t0 - 0.05 && t <= d.t1 + 0.05) d.run(t); });
const dynLayer = o => Object.assign({ kind: 'procedural', gen: 'rs_dyn', dof: false, blur: 0, tags: ['fx'] }, o);
// a key list evaluator: keys = [[t, v, ease?], …] → f(t)
const keyFn = (keys, def) => { const K = U.normKeys(keys); return t => U.kv(K, t, def); };
const SCR = {};                                                   // scratch canvases per size (supersampling)
function scratchOf(tag, w, h) { const k = `${tag}${w}x${h}`; let s = SCR[k]; if (!s) { const c = mkc(w, h); s = SCR[k] = { c, x: cx2(c) }; }
  s.x.setTransform(1, 0, 0, 1, 0, 0); s.x.globalAlpha = 1; s.x.globalCompositeOperation = 'source-over'; s.x.clearRect(0, 0, w, h); return s; }

// ── card3d: a flat card turning about its horizontal axis, drawn in horizontal bands with perspective ──────────────
// tex = {c: canvas, pad: px of empty margin around the card in that canvas}; fw, fh = card size in tex px (without pad).
// rx (deg): + tips the TOP edge away from the camera; past ±90° the mirrored face (or `back`) shows. rz (deg): in-plane.
// sc = canvas px per tex px. pivot = rotation axis as a fraction of the card height (0.5 centre, 1 bottom edge).
function projBands(x, tex, fw, fh, cx, cy, sc, ca, sa, P, piv, alpha, flipTex) {
  const pad = tex.pad || 0, th = fh + 2 * pad, src = tex.c, srcF = flipTex ? (tex.cf || (tex.cf = flipV(src))) : src;
  const N = Math.max(18, Math.min(90, Math.round(th * sc * Math.abs(ca) / 5) + 12));
  x.globalAlpha = alpha;
  for (let i = 0; i < N; i++) {
    const r0 = i / N * th, r1 = (i + 1) / N * th;                  // texture rows (with pad)
    const y0 = r0 - pad - piv * fh, y1 = r1 - pad - piv * fh;       // card coords relative to the pivot
    const s0 = P / Math.max(P * 0.08, P - y0 * sa), s1 = P / Math.max(P * 0.08, P - y1 * sa);
    let Y0 = y0 * ca * s0 * sc, Y1 = y1 * ca * s1 * sc; const sm = (s0 + s1) / 2, wd = (fw + 2 * pad) * sm * sc;
    let sr0 = r0, sr1 = r1;
    if (Y1 < Y0) { const q = Y0; Y0 = Y1; Y1 = q; if (flipTex) { sr0 = th - r1; sr1 = th - r0; } }
    const hgt = Y1 - Y0; if (hgt < 0.05) continue;
    x.drawImage(srcF, 0, sr0 * src.height / th, src.width, (sr1 - sr0) * src.height / th, cx - wd / 2, cy + Y0 - 0.35, wd, hgt + 0.7);
  }
}
function flipV(c) { const o = mkc(c.width, c.height), x = o.getContext('2d'); x.translate(0, c.height); x.scale(1, -1); x.drawImage(c, 0, 0); return o; }
function shadeBands(x, fw, fh, cx, cy, sc, ca, sa, P, piv, a) {    // darken the turned card (light falls off with the angle)
  if (a <= 0.004) return; x.globalAlpha = a; x.fillStyle = '#000';
  const N = 24;
  for (let i = 0; i < N; i++) { const y0 = i / N * fh - piv * fh, y1 = (i + 1) / N * fh - piv * fh;
    const s0 = P / Math.max(P * 0.08, P - y0 * sa), s1 = P / Math.max(P * 0.08, P - y1 * sa);
    let Y0 = y0 * ca * s0 * sc, Y1 = y1 * ca * s1 * sc; if (Y1 < Y0) { const q = Y0; Y0 = Y1; Y1 = q; }
    const wd = fw * (s0 + s1) / 2 * sc; x.fillRect(cx - wd / 2, cy + Y0 - 0.3, wd, Y1 - Y0 + 0.6); }
}
// one card at one instant into ctx (centre cx, cy in canvas px)
function drawCard(x, C, cx, cy, sc, rx, rz, alpha) {
  const a = rx * DEG, ca = Math.cos(a), sa = Math.sin(a), P = C.persp * C.fh, back = ca < 0;
  x.save(); x.translate(cx, cy); x.rotate(rz * DEG);
  if (C.shadow && C.shadowTex) { x.save(); x.translate(C.shadow.dx * sc, C.shadow.dy * sc * Math.abs(ca));
    projBands(x, C.shadowTex, C.fw, C.fh, 0, 0, sc, ca, sa, P, C.pivot, alpha * C.shadow.alpha * (0.35 + 0.65 * Math.abs(ca)), back); x.restore(); }
  const tex = back && C.back ? C.back : C.face;
  projBands(x, tex, C.fw, C.fh, 0, 0, sc, ca, sa, P, C.pivot, alpha, back);
  if (C.shade) shadeBands(x, C.fw, C.fh, 0, 0, sc, ca, sa, P, C.pivot, alpha * C.shade * (1 - Math.abs(ca)));
  x.restore(); x.globalAlpha = 1;
}
function roundRectPath(x, X, Y, w, h, r) { r = Math.min(r, w / 2, h / 2); x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r);
  x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); }
function shadowTexOf(fw, fh, blur, radius) {                      // a blurred dark card silhouette with a pad
  const pad = Math.ceil(blur * 2.2), c = mkc(fw + 2 * pad, fh + 2 * pad), x = cx2(c);
  x.filter = `blur(${blur.toFixed(1)}px)`; x.fillStyle = '#000'; roundRectPath(x, pad, pad, fw, fh, radius); x.fill(); x.filter = 'none';
  return { c, pad };
}
// a card layer: {id, face(fw, fh) → canvas, back(fw, fh) → canvas | null, w, h (card size in layer units), margin,
// rx keys, rz keys (in-plane, deg, inside the canvas), persp, pivot, shade, shadow {dx, dy, blur, alpha, radius}, + layer fields}
function cardLayer(o) {
  const m = fin(o.margin, 1.55), cw = o.w, ch = o.h, rxF = keyFn(o.rx || 0, 0), rzF = keyFn(o.rz || 0, 0);
  const C = { persp: fin(o.persp, 3.4), pivot: fin(o.pivot, 0.5), shade: fin(o.shade, 0.55), shadow: o.shadow || null, fw: 0, fh: 0 };
  const L = dynLayer(Object.assign({}, o.layer || {}, { id: o.id, w: cw * m, h: ch * m * fin(o.margin_y, 1), tags: ['card'].concat(o.tags || []) }));
  const blurOn = o.motion_blur !== false;
  L.state = t => { const r = rxF(t), z = rzF(t); const v = blurOn ? Math.abs(rxF(t + 1 / 120) - rxF(t - 1 / 120)) : 0;
    return `${r.toFixed(2)}|${z.toFixed(2)}|${v > 2 ? t.toFixed(4) : 's'}`; };
  L.draw = (t, x, pw, ph, k) => {
    if (!C.face) { C.fw = Math.max(8, Math.round(cw * k)); C.fh = Math.max(8, Math.round(ch * k));
      C.face = { c: o.face(C.fw, C.fh), pad: 0 }; const b = o.back ? o.back(C.fw, C.fh) : null; C.back = b ? { c: b, pad: 0 } : null;
      if (C.shadow) C.shadowTex = shadowTexOf(C.fw, C.fh, fin(C.shadow.blur, 18) * k, fin(C.shadow.radius, 4) * k); }
    const cx = pw / 2, cy = ph * fin(o.cy, 0.5);
    const span = Math.abs(rxF(t + 1 / 120) - rxF(t - 1 / 120));
    const n = blurOn ? Math.max(1, Math.min(7, Math.ceil(span / 2.2))) : 1;
    if (n <= 1) { drawCard(x, C, cx, cy, 1, rxF(t), rzF(t), 1); return; }
    const s = scratchOf('card', pw, ph);                          // exact average of n instants (premultiplied 'lighter')
    x.globalCompositeOperation = 'lighter';
    for (let i = 0; i < n; i++) { const ti = t + (i / (n - 1) - 0.5) / 60;
      s.x.setTransform(1, 0, 0, 1, 0, 0); s.x.clearRect(0, 0, pw, ph); drawCard(s.x, C, cx, cy, 1, rxF(ti), rzF(ti), 1);
      x.globalAlpha = 1 / n; x.drawImage(s.c, 0, 0); }
    x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
  };
  return L;
}

// ── neon polylines (trend arrows, lightning) ──────────────────────────────────────────────────────────────────────
// pts in layer units (the canvas maps them with k), drawn from fraction a to b of the length; glow + body + hot core.
function polyLen(pts) { const cum = [0]; let len = 0; for (let i = 1; i < pts.length; i++) { len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); cum.push(len); } return { cum, len }; }
function subPath(x, pts, cum, len, a, b, k) {
  const A = a * len, B = b * len; let started = false;
  const at = d => { let i = 1; while (i < cum.length - 1 && cum[i] < d) i++; const f = cl((d - cum[i - 1]) / Math.max(1e-6, cum[i] - cum[i - 1]));
    return [mix(pts[i - 1][0], pts[i][0], f), mix(pts[i - 1][1], pts[i][1], f)]; };
  x.beginPath();
  const p0 = at(A); x.moveTo(p0[0] * k, p0[1] * k); started = true;
  for (let i = 1; i < pts.length; i++) { if (cum[i] <= A) continue; if (cum[i] >= B) break; x.lineTo(pts[i][0] * k, pts[i][1] * k); }
  const p1 = at(B); x.lineTo(p1[0] * k, p1[1] * k);
  return started;
}
function neonStroke(x, pts, cum, len, a, b, k, o) {
  if (b - a <= 1e-4) return;
  const col = o.color || '#FF2A2A', core = fin(o.core_px, 8) * k, glow = fin(o.glow_px, 26) * k, hot = o.hot || '#FFE0DA';
  x.lineJoin = o.join || 'miter'; x.miterLimit = 6; x.lineCap = o.cap || 'butt';
  x.shadowColor = col; x.shadowBlur = glow; x.strokeStyle = col; x.lineWidth = core * 1.25; x.globalAlpha = fin(o.glow_a, 0.95);
  subPath(x, pts, cum, len, a, b, k); x.stroke(); subPath(x, pts, cum, len, a, b, k); x.stroke();
  x.shadowBlur = glow * 0.35; x.globalAlpha = 1; x.lineWidth = core; subPath(x, pts, cum, len, a, b, k); x.stroke();
  x.shadowBlur = 0; x.strokeStyle = hot; x.lineWidth = Math.max(1, core * fin(o.hot_w, 0.32)); x.globalAlpha = fin(o.hot_a, 0.85); subPath(x, pts, cum, len, a, b, k); x.stroke();
  x.globalAlpha = 1;
}
// burn-away: pixels whose threshold f(x, y) = 0.62·(1 − y/h)·dir + 0.38·noise < p vanish (bottom first); an ember rim
// glows on the front, dark smoke rises from what burned. Works on any rs_dyn canvas content (cached full drawing).
function burnField(w, h, seed, fromTop) {
  const n = noiseCanvas(Math.ceil(w / 3), Math.ceil(h / 3), 14, seed, 3), nx = n.getContext('2d').getImageData(0, 0, n.width, n.height).data;
  const f = new Float32Array(w * h);
  for (let y = 0; y < h; y++) { const yy = Math.min(n.height - 1, Math.floor(y / 3)), base = fromTop ? y / h : 1 - y / h;
    for (let x = 0; x < w; x++) { const v = nx[(yy * n.width + Math.min(n.width - 1, Math.floor(x / 3))) * 4] / 255; f[y * w + x] = 0.62 * base + 0.38 * v; } }
  return f;
}
function burnApply(x, full, field, w, h, p, ember) {
  const img = full.getContext('2d').getImageData(0, 0, w, h), a = img.data, er = rgb(ember || '#FFB050');
  for (let i = 0, j = 0; i < field.length; i++, j += 4) {
    if (a[j + 3] === 0) continue; const f = field[i];
    if (f < p) { a[j + 3] = 0; continue; }
    const e = f - p; if (e < 0.05) { const q = 1 - e / 0.05; a[j] = mix(a[j], er[0], q * 0.8); a[j + 1] = mix(a[j + 1], er[1], q * 0.7); a[j + 2] = mix(a[j + 2], er[2], q * 0.5); }
  }
  x.putImageData(img, 0, 0);
}
function smokePuffs(x, w, h, k, t0, t, n, seed, area, fromTop) { // dark puffs rising from the burned part
  const sp = smokeSprite(), age = t - t0; if (age <= 0) return;
  for (let i = 0; i < n; i++) { const r = q => hh(i, q, seed), born = r(1) * 0.55, a0 = age - born; if (a0 <= 0) continue;
    const life = 0.9 + r(2) * 0.8, f = a0 / life; if (f >= 1) continue;
    const X = (area[0] + r(3) * (area[2] - area[0])) * w + (r(4) - 0.5) * 60 * k * f, Y0 = (area[1] + r(5) * (area[3] - area[1])) * h;
    const Y = Y0 - (fromTop ? -1 : 1) * (30 + r(6) * 90) * k * f, R = (40 + r(7) * 70) * k * (0.6 + f * 1.1);
    x.globalAlpha = Math.sin(Math.PI * f) * (0.55 + r(8) * 0.35); x.drawImage(sp, X - R, Y - R, 2 * R, 2 * R); }
  x.globalAlpha = 1;
}
// a neon layer: {id, pts (layer units, origin top-left), w, h, color, core_px, glow_px, draw: {t0, dur, ease} (draw-on),
// retract: {t0, dur, ease, from: 'end'|'start'}, burn: {t0, dur, seed}, flicker: amount, + layer fields}
function neonLayer(o) {
  const pts = o.pts, { cum, len } = polyLen(pts), dr = o.draw || { t0: 0, dur: 0 }, rt = o.retract, bn = o.burn;
  const prog = t => { let a = 0, b = dr.dur > 0 ? EZ(dr.ease || 'outQuad', (t - dr.t0) / dr.dur) : 1;
    if (rt) { const q = EZ(rt.ease || 'inQuad', (t - rt.t0) / rt.dur); if (rt.from === 'start') a = q; else b = Math.min(b, 1 - q); }
    return [a, b]; };
  let FULL = null, FIELD = null;
  const L = dynLayer(Object.assign({}, o.layer || {}, { id: o.id, w: o.w, h: o.h, tags: ['fx', 'neon'].concat(o.tags || []) }));
  L.state = t => { const [a, b] = prog(t); const bp = bn ? cl((t - bn.t0) / bn.dur) : 0;
    return bn && t >= bn.t0 && t <= bn.t0 + bn.dur + 1.8 ? `b${t.toFixed(4)}` : `${a.toFixed(4)}|${b.toFixed(4)}|${bp.toFixed(3)}`; };
  L.draw = (t, x, pw, ph, k) => {
    const [a, b] = prog(t);
    if (!bn || t < bn.t0) { neonStroke(x, pts, cum, len, a, b, k, o); return; }
    if (!FULL) { FULL = mkc(pw, ph); const fx = cx2(FULL); neonStroke(fx, pts, cum, len, 0, 1, k, o); FIELD = burnField(pw, ph, fin(bn.seed, 5), !!bn.from_top); }
    const p = EZ(bn.ease || 'linear', (t - bn.t0) / bn.dur) * 1.08;
    if (p < 1.06) burnApply(x, FULL, FIELD, pw, ph, p, bn.ember);
    smokePuffs(x, pw, ph, k, bn.t0, t, fin(bn.puffs, 16), fin(bn.seed, 5) + 3, bn.area || [0.1, 0.2, 0.9, 1.0], !!bn.from_top);
  };
  return L;
}

// ── card faces ────────────────────────────────────────────────────────────────────────────────────────────────────
function polaroidFace(src, treat, crop, focus, border) {
  return (fw, fh) => { const c = mkc(fw, fh), x = cx2(c), b = Math.round(fw * fin(border, 0.055));
    x.fillStyle = '#F3F2EE'; x.fillRect(0, 0, fw, fh);
    const g = x.createLinearGradient(0, 0, fw, fh); g.addColorStop(0, 'rgba(255,255,255,0.0)'); g.addColorStop(1, 'rgba(120,110,95,0.10)'); x.fillStyle = g; x.fillRect(0, 0, fw, fh);
    specks(x, fw, fh, Math.round(fw * fh / 900), '#8A8478', 0.03, 0.1, 0.8, 2, 7);
    x.drawImage(treatCanvas(IMG[src], fw - 2 * b, fh - 2 * b, treat, crop, focus), b, b);
    const v = x.createRadialGradient(fw / 2, fh / 2, Math.min(fw, fh) * 0.25, fw / 2, fh / 2, Math.max(fw, fh) * 0.7);
    v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.22)'); x.save(); x.beginPath(); x.rect(b, b, fw - 2 * b, fh - 2 * b); x.clip(); x.fillStyle = v; x.fillRect(0, 0, fw, fh); x.restore();
    x.strokeStyle = 'rgba(0,0,0,0.28)'; x.lineWidth = 1; x.strokeRect(b + 0.5, b + 0.5, fw - 2 * b - 1, fh - 2 * b - 1);
    return c; };
}
function polaroidBack(fw, fh) { const c = mkc(fw, fh), x = cx2(c); x.fillStyle = '#E4E1D8'; x.fillRect(0, 0, fw, fh);
  specks(x, fw, fh, Math.round(fw * fh / 500), '#6F6A60', 0.03, 0.12, 0.8, 2, 9); return c; }
// a music-app-like UI card: {label, title, meta, thumb (image id), avatar (image id), colors [top, bottom], radius}
function uiFace(cd) {
  return (fw, fh) => { const c = mkc(fw, fh), x = cx2(c), r = fh * fin(cd.radius, 0.075);
    const g = x.createLinearGradient(0, 0, 0, fh); const cols = cd.colors || ['#6E2B27', '#4A1C1A'];
    g.addColorStop(0, cols[0]); g.addColorStop(1, cols[1]); roundRectPath(x, 0, 0, fw, fh, r); x.fillStyle = g; x.fill();
    x.save(); roundRectPath(x, 0, 0, fw, fh, r); x.clip();
    const gl = x.createLinearGradient(0, 0, 0, fh * 0.55); gl.addColorStop(0, 'rgba(255,255,255,0.10)'); gl.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = gl; x.fillRect(0, 0, fw, fh * 0.55);
    const m = fh * 0.17, ts = fh - 2 * m;                           // thumbnail
    if (cd.thumb && IMG[cd.thumb]) { x.save(); roundRectPath(x, m, m, ts, ts, fh * 0.035); x.clip();
      x.drawImage(treatCanvas(IMG[cd.thumb], Math.round(ts), Math.round(ts), cd.thumb_treat, cd.thumb_crop, cd.thumb_focus), m, m, ts, ts); x.restore(); }
    else { x.fillStyle = 'rgba(0,0,0,0.25)'; roundRectPath(x, m, m, ts, ts, fh * 0.035); x.fill(); }
    const tx = m * 2 + ts, maxw = fw - tx - m;
    x.textBaseline = 'alphabetic'; x.fillStyle = 'rgba(255,255,255,0.92)';
    x.font = `600 ${(fh * 0.075).toFixed(1)}px "Poppins", "InterVar", Arial, sans-serif`; x.fillText(String(cd.label || 'Song'), tx, fh * 0.30);
    let ts2 = fh * fin(cd.title_size, 0.33); x.font = `800 ${ts2.toFixed(1)}px "Poppins", "InterVar", Arial, sans-serif`;
    while (x.measureText(String(cd.title)).width > maxw && ts2 > 10) { ts2 -= 2; x.font = `800 ${ts2.toFixed(1)}px "Poppins", "InterVar", Arial, sans-serif`; }
    x.shadowColor = 'rgba(0,0,0,0.35)'; x.shadowBlur = fh * 0.03; x.shadowOffsetY = fh * 0.01; x.fillStyle = '#FFFFFF'; x.fillText(String(cd.title), tx - fh * 0.008, fh * 0.64);
    x.shadowColor = 'rgba(0,0,0,0)'; x.shadowBlur = 0; x.shadowOffsetY = 0;
    const ar = fh * 0.042, ay = fh * 0.79;                          // meta row: avatar + text
    let mx = tx;
    if (cd.avatar && IMG[cd.avatar]) { x.save(); x.beginPath(); x.arc(mx + ar, ay - ar * 0.35, ar, 0, TAU); x.clip();
      x.drawImage(treatCanvas(IMG[cd.avatar], Math.round(ar * 2), Math.round(ar * 2), cd.avatar_treat, cd.avatar_crop, cd.avatar_focus), mx, ay - ar * 1.35, ar * 2, ar * 2); x.restore(); mx += ar * 2.6; }
    x.font = `600 ${(fh * 0.062).toFixed(1)}px "Poppins", "InterVar", Arial, sans-serif`; x.fillStyle = 'rgba(255,255,255,0.82)';
    let meta = String(cd.meta || ''); while (x.measureText(meta).width > fw - mx - m && meta.length > 4) meta = meta.slice(0, -2);
    x.fillText(meta, mx, ay);
    x.restore();
    x.strokeStyle = 'rgba(255,255,255,0.10)'; x.lineWidth = Math.max(1, fh * 0.004); roundRectPath(x, 0.5, 0.5, fw - 1, fh - 1, r); x.stroke();
    return c; };
}
// torn paper strip (rough fibrous edges), for a typewritten note
GEN.rs_torn = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c), seed = fin(p.seed, 4), R = q => hh(q, 5, seed);
  const pad = ph * 0.12, path = [];
  const N = 46;
  for (let i = 0; i <= N; i++) path.push([pad + (pw - 2 * pad) * i / N, pad + (R(i) - 0.5) * ph * 0.16 + (i % 2 ? ph * 0.025 : 0)]);
  for (let i = 0; i <= 10; i++) path.push([pw - pad + (R(100 + i) - 0.5) * ph * 0.12, pad + (ph - 2 * pad) * i / 10]);
  for (let i = N; i >= 0; i--) path.push([pad + (pw - 2 * pad) * i / N, ph - pad + (R(200 + i) - 0.5) * ph * 0.2]);
  for (let i = 10; i >= 0; i--) path.push([pad + (R(300 + i) - 0.5) * ph * 0.12, pad + (ph - 2 * pad) * i / 10]);
  x.beginPath(); path.forEach((q, i) => i ? x.lineTo(q[0], q[1]) : x.moveTo(q[0], q[1])); x.closePath();
  x.fillStyle = p.paper || '#F1EFEA'; x.fill();
  x.save(); x.clip(); specks(x, pw, ph, Math.round(pw * ph / 300), '#8C877C', 0.04, 0.12, 0.8, 2.2, seed + 1);
  const g = x.createLinearGradient(0, 0, 0, ph); g.addColorStop(0, 'rgba(0,0,0,0.05)'); g.addColorStop(0.5, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,0.08)'); x.fillStyle = g; x.fillRect(0, 0, pw, ph); x.restore();
  x.strokeStyle = 'rgba(255,255,255,0.9)'; x.lineWidth = Math.max(1, ph * 0.012);   // white fibre on the torn edges
  x.beginPath(); path.forEach((q, i) => i ? x.lineTo(q[0] + (R(400 + i) - 0.5) * 2, q[1] + (R(500 + i) - 0.5) * 2) : x.moveTo(q[0], q[1])); x.closePath(); x.stroke();
  return c;
};
// horizontal gradient (for a two-tone title's light falloff), used with blend 'source-atop' inside an isolated group
GEN.rs_hgrad = (p, pw, ph) => { const c = mkc(pw, ph), x = cx2(c), cols = p.colors || ['#7E7E7E', '#F2F2F2', '#F2F2F2', '#555555'];
  const g = x.createLinearGradient(0, 0, pw, 0); (p.stops || cols.map((_, i) => i / (cols.length - 1))).forEach((s, i) => g.addColorStop(s, cols[i]));
  x.fillStyle = g; x.fillRect(0, 0, pw, ph); return c; };

// ── post: scanlines + drifting dust (S.roster_post = {scan, period, dust, n}) ──────────────────────────────────────
let SCANPAT = null;
if (HOOK) HOOK.post.push((t, X) => {
  if (!ON || !S.roster_post) return; const P = S.roster_post;
  const scanA = typeof P.scan === 'number' ? P.scan : (Array.isArray(P.scan) ? U.kv(U.normKeys(P.scan), t, 0) : 0.05);
  X.setTransform(1, 0, 0, 1, 0, 0); X.globalCompositeOperation = 'source-over';
  if (scanA > 0.002) {
    if (!SCANPAT) { const per = Math.max(2, Math.round(fin(P.period, 3))), c = mkc(8, per), x = c.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, 8, 1); SCANPAT = X.createPattern(c, 'repeat'); }
    X.globalAlpha = cl(scanA); X.fillStyle = SCANPAT; X.fillRect(0, 0, W, H); X.globalAlpha = 1; }
  const dn = Math.round(fin(P.n, 46)), da = fin(P.dust, 0.5);
  if (da > 0.01) { X.globalCompositeOperation = 'screen';
    for (let i = 0; i < dn; i++) { const r = k => hh(i, k, 1313), life = 1.2 + r(1) * 2.4, ph0 = r(2) * life, f = ((t + ph0) % life) / life, gen = Math.floor((t + ph0) / life);
      const X0 = hh(i, gen * 7 + 3, 99) * W + Math.sin(t * 0.3 + i) * 12, Y0 = hh(i, gen * 7 + 4, 99) * H + (f - 0.5) * 30;
      const s = 0.8 + r(5) * 2.6, a = da * Math.sin(Math.PI * f) * (0.05 + r(6) * 0.12);
      X.globalAlpha = cl(a); X.fillStyle = '#FFFFFF'; X.fillRect(X0, Y0, s, s); }
    X.globalAlpha = 1; X.globalCompositeOperation = 'source-over'; }
});
PRESET.rs_bw = { b: 0.97, c: 1.12, gray: 0.97 };
PRESET.rs_teal = { b: 1.0, c: 1.04, s: 0.9, wash: [['#0E3440', 0.14, 'soft-light']] };
PRESET.rs_warm = { b: 1.02, c: 1.05, s: 1.02, wash: [['#ffb070', 0.12, 'soft-light']] };
PRESET.rs_tone = { b: 1.03, c: 1.07, sep: 0.42, s: 1.25, wash: [['#ffb070', 0.10, 'soft-light']] };   // a toned print (drains to B&W)

// ── helpers for skills ────────────────────────────────────────────────────────────────────────────────────────────
const step30 = (t0, vals) => vals.map((v, i) => [t0 + i / 30, v, i ? 'hold' : undefined]);   // stepped @30 fps keys
let _mx = null;
function textW(font, weight, size, text, tracking) { if (!_mx) _mx = cx2(mkc(4, 4)); _mx.font = `normal ${weight} ${size}px "${font}"`; _mx.letterSpacing = `${tracking || 0}px`; return _mx.measureText(String(text)).width; }
function imgAspect(E, id, d = 0.8) { const im = E.img(id); return im ? im.w / im.h : d; }

// ════ skills ═════════════════════════════════════════════════════════════════════════════════════════════════════
const SHAPEK = new Set(['rect', 'line', 'circle', 'path', 'arrow', 'zigzag', 'route', 'redact']);
const outOf = v => (v === null || v === undefined) ? undefined : +v;

SK.rs_ground = {
  family: 'plate', dur: 10, inputs: ['style: teal | dust | cork'],
  doc: 'A procedural backplate covering the frame for its whole life: dark-teal fog (list intro), dusty near-black concrete (cards, profile) or an orange cork board.',
  params: { style: 'dust', colors: null, z: 3, fade_in: 0, out: null, mottle: null, specks: null, seed: 7, aspect: 1.78, x: null, y: null, order: 0, tag: 'ground' },
  example: { skill: 'rs_ground', t: 0, style: 'teal' },
  expand(n, E) {
    const L = { id: n.id, kind: 'procedural', gen: 'rs_ground', style: n.style, colors: n.colors, mottle: n.mottle, specks: n.specks, seed: n.seed,
      fit: 'cover', aspect: n.aspect, z: n.z, cover_from: n.t, in: n.t, out: outOf(n.out), fade_in: n.fade_in, opaque: true, order: n.order,
      tags: ['plate', n.tag], dof: false };
    if (n.x != null) { L.x = n.x; L.y = n.y; } else { L.at = [0.5, 0.5]; L.at_t = n.t; }
    return { layers: [L] };
  },
};

SK.crowd_silhouette_rise = {
  family: 'intro', dur: 1.35, inputs: ['cutouts:5-7 people (or anonymous silhouettes)'],
  doc: 'A group of people cut-outs rises out of the bottom of a dark fog in three rows, back row first; their faces stay almost black, only their clothes catch light from below.',
  params: { people: [], rows_t: [0, 0.2, 0.35], rise: 0.45, rise_dur: 0.7, ease: 'outCubic', z_rows: [1.32, 1.16, 1.0], h: 0.95, bottom: 1.08, fade: 0.12, order: 0,
    heads: null, eyes: null, spread: 'frame',                         // heads {lit, red, cold}; eyes {t, stagger, color, glow, core, pulse}
    treat: { mode: 'underlit', top: 0.985, mid: 0.9, mid_at: 0.4, low: 0.7, low_gap: 0.3, bottom: 0.58, teal: 0.08, contrast: 1.25, sat: 0.85 }, out: null },
  example: { skill: 'crowd_silhouette_rise', t: 0.65, people: [{ src: 'p1', row: 0, u: 0.3 }, { src: 'p2', row: 2, u: 0.5 }] },
  expand(n, E) {
    const layers = [];
    // people: image ids or {src, row, u, face_y, face_h}; missing positions → the r13 arrangement (front pair, middle pair,
    // back row), squeezed into the frame unless spread = 'wide' (a crowd the camera pans across)
    const AUTO = [{ row: 2, u: 0.49, face_y: 0.29, face_h: 0.215 }, { row: 2, u: 0.18, face_y: 0.35, face_h: 0.185 },
      { row: 1, u: 0.78, face_y: 0.25, face_h: 0.155 }, { row: 1, u: -0.04, face_y: 0.25, face_h: 0.15 },
      { row: 0, u: 0.33, face_y: 0.2, face_h: 0.125 }, { row: 0, u: 0.64, face_y: 0.19, face_h: 0.12 }, { row: 0, u: -0.3, face_y: 0.21, face_h: 0.13 }];
    const ppl = (n.people || []).map(p => typeof p === 'string' ? { src: p } : Object.assign({}, p));
    const us = AUTO.slice(0, ppl.length).map(a => a.u), u0 = Math.min(...us, 0.5), u1 = Math.max(...us, 0.5);
    ppl.forEach((p, i) => { if (p.u != null) return; const a = AUTO[i % AUTO.length];
      const u = n.spread === 'wide' || u1 - u0 < 1e-3 ? a.u : 0.2 + (a.u - u0) / (u1 - u0) * 0.6;
      Object.assign(p, { row: fin(p.row, a.row), u, face_y: fin(p.face_y, a.face_y), face_h: fin(p.face_h, a.face_h) }); });
    ppl.forEach((p, i) => {
      const row = cl(Math.round(fin(p.row, 2)), 0, 2), z = fin(p.z, n.z_rows[row]), ts = n.t + fin(p.delay, n.rows_t[row]);
      const im = E.img(p.src), face = im && im.face && p.face_h != null ? im.face : null, asp = imgAspect(E, p.src, 0.72);
      let hgt = fin(p.h, n.h) * H * z, anchor = [0.5, 1], at = [fin(p.u, 0.5), fin(p.bottom, n.bottom)];
      const tr = Object.assign({}, n.treat, p.treat || {});
      if (face) {                                                   // framed by the face: its height on screen + where it lands
        const fb = face.box; hgt = +p.face_h * H * z / fb[3]; anchor = [fb[0] + fb[2] / 2, fb[1] + fb[3] / 2]; at = [fin(p.u, 0.5), fin(p.face_y, 0.3)];
        if ((p.treat || {}).mid_at == null) tr.mid_at = cl(fb[1] + fb[3] * 1.15, 0.12, 0.8);
        const bottom = fin(p.face_y, 0.3) + (1 - (fb[1] + fb[3] / 2)) / fb[3] * +p.face_h;   // where the cut-out ends on screen
        if (bottom < 1.04 && (p.treat || {}).fade_bottom == null) tr.fade_bottom = cl(0.12 + (1.04 - bottom) * 0.6, 0.12, 0.4); }
      const wid = hgt * asp;
      if (face && n.heads) { tr.face = face; tr.head_lit = fin(n.heads.lit, 0.85); tr.head_red = fin(n.heads.red, 0.3); tr.head_cold = fin(n.heads.cold, 0.16); }
      const keys = { shy: [[ts, n.rise * H], [ts + n.rise_dur, 0, n.ease]] };
      layers.push({ id: `${n.id}_p${i}`, kind: 'procedural', gen: 'rs_photo', src: p.src, treat: tr, crop: p.crop,
        w: wid, h: hgt, z, anchor, at, at_t: ts + n.rise_dur, in: ts, out: outOf(n.out), flip: !!p.flip,
        dof_k: fin(p.dof_k, 0.45), tags: ['subject', 'crowd'], order: n.order, fade_in: n.fade, keys });
      if (face && face.lm && n.eyes && p.eyes !== false) {           // glowing red eyes, ignited one by one
        const ey = n.eyes, ti = fin(ey.t, ts + n.rise_dur * 0.7) + fin(p.eye_delay, i * fin(ey.stagger, 0.07)), pu = fin(ey.pulse, 0.12);
        const op = [[ti - 0.001, 0], [ti + 0.06, 1.0, 'outQuad'], [ti + 0.16, 0.7], [ti + 0.24, 1.0]];
        for (let k = 1; k <= 12; k++) op.push([ti + 0.24 + k * 0.35, 1 - pu * hh(i, k, 5), 'inOutSine']);
        const lm = face.lm, eyes = p.flip ? [[1 - lm[0][0], lm[0][1]], [1 - lm[1][0], lm[1][1]]] : [lm[0], lm[1]];
        layers.push({ id: `${n.id}_eyes${i}`, kind: 'procedural', gen: 'rs_eyes', eyes, face_w: face.box[2], color: ey.color, glow: ey.glow, core: ey.core,
          w: wid, h: hgt, z: z - 0.002, anchor, at, at_t: ts + n.rise_dur, in: ts, out: outOf(n.out), blend: 'lighter', dof_k: fin(p.dof_k, 0.45),
          tags: ['fx', 'crowd', 'eyes'], order: n.order, keys: Object.assign({ op }, keys) });
      }
    });
    const sfx = [{ t: n.t, sound: 'whoosh_deep', db: -17 }];
    if (n.eyes && n.eyes.t != null) sfx.push({ t: +n.eyes.t, sound: 'light_flare', db: -16 });
    return { layers, sfx };
  },
};

SK.paparazzi_flash = {
  family: 'atmosphere', dur: 0.2, inputs: [],
  doc: 'Blue-white starburst flashes pop for a split second behind and between the heads, like press cameras going off (stepped at 30 fps).',
  params: { times: [0.55, 0.95, 2.1, 2.4, 3.2, 4.2], area: [0.08, 0.05, 0.92, 0.5], size: [0.14, 0.3], z: 1.6, color: '#CFE6FF', seed: 3, lift: 0.045, rays: 7 },
  example: { skill: 'paparazzi_flash', t: 0.65 },
  expand(n, E) {
    const layers = [], white = [], sfx = [];
    n.times.forEach((dt, i) => {
      const t = n.t + dt, r = k => hh(i, k, n.seed);
      const u = mix(n.area[0], n.area[2], r(1)), v = mix(n.area[1], n.area[3], r(2)), s = mix(n.size[0], n.size[1], r(3)) * H * n.z, pk = 0.75 + r(4) * 0.25;
      layers.push({ id: `${n.id}_f${i}`, kind: 'procedural', gen: 'rs_flare', color: n.color, rays: n.rays, seed: n.seed + i, w: s * 2.4, h: s * 2.4, z: n.z,
        at: [u, v], at_t: t, in: t - 0.002, out: t + 0.24, blend: 'lighter', dof: false, tags: ['fx', 'flash'],
        keys: { op: step30(t, [0, pk, 0.85 * pk, 0.5 * pk, 0.22 * pk, 0.06, 0]) } });
      white.push(...step30(t, [0, n.lift * pk, n.lift * 0.6 * pk, n.lift * 0.25 * pk, 0]));
      sfx.push({ t, sound: 'shutter', db: -19 });
    });
    return { layers, sfx, post: white.length ? { white: white } : {} };
  },
};

SK.two_tone_type_title = {
  family: 'text', dur: 2.0, inputs: ['line1', 'line2'],
  doc: 'A two-line condensed title types itself letter by letter: line 1 in grey-to-white light, line 2 (the punch words) in glowing red.',
  params: { line1: 'NOT ALL OF THEM WERE', line2: 'BORN INTO POWER', at: [0.53, 0.25], at_t: null, t2: null, cps1: 33, cps2: 20, font: 'Bebas Neue',
    size1: 172, size2: 164, gap: 0.006, tracking: 3, grad: ['#6A6A6A', '#E8E8E8', '#F2F2F2', '#4A4A4A'], grad_stops: [0, 0.4, 0.62, 1],
    red: '#E5141B', glow: 0.62, glow_px: 18, z: 1, letter_dur: 0.066, out: null },
  example: { skill: 'two_tone_type_title', t: 3.75 },
  expand(n, E) {
    const t1 = n.t, n1 = String(n.line1).replace(/\s/g, '').length, t2 = n.t2 != null ? n.t2 : t1 + n1 / n.cps1 + 0.05, at_t = n.at_t != null ? n.at_t : t2;
    const z = n.z, lh1 = n.size1 * 0.86, lh2 = n.size2 * 0.86, v1 = n.at[1] - (lh2 / 2 + n.gap * H / 2) / H, v2 = n.at[1] + (lh1 / 2 + n.gap * H / 2) / H;
    const w1 = textW(n.font, 400, n.size1, n.line1, n.tracking), out = outOf(n.out), fo = out != null ? 0.3 : 0;
    const l1 = { id: n.id + '_l1', kind: 'group', isolate: true, in: t1, out, fade_out: fo, tags: ['text', 'title'], children: [
      { id: n.id + '_l1t', kind: 'text', text: n.line1, font: n.font, weight: 400, size: n.size1 * z, color: '#FFFFFF', tracking: n.tracking * z, align: 'center',
        z, at: [n.at[0], v1], at_t, in: t1, out, tags: ['text', 'title'], reveal: { mode: 'letter_fade', t0: t1, per: 1 / n.cps1, dur: n.letter_dur, rise: 0 } },
      { id: n.id + '_l1g', kind: 'procedural', gen: 'rs_hgrad', colors: n.grad, stops: n.grad_stops, w: (w1 + 30) * z, h: n.size1 * 1.5 * z, z,
        at: [n.at[0], v1], at_t, in: t1, out, blend: 'source-atop', dof: false, order: 0.1, tags: ['fx'] }] };
    const l2 = { id: n.id + '_l2', kind: 'text', text: n.line2, font: n.font, weight: 400, size: n.size2 * z, color: n.red, tracking: n.tracking * z, align: 'center',
      glow: { color: n.red, px: n.glow_px, alpha: n.glow }, shadow: { color: '#000', blur: 14, alpha: 0.45, dy: 4 },
      z, at: [n.at[0], v2], at_t, in: t2, out, fade_out: fo, tags: ['text', 'title'], reveal: { mode: 'letter_fade', t0: t2, per: 1 / n.cps2, dur: n.letter_dur, rise: 0 } };
    return { layers: [l1, l2], sfx: [{ t: t1, sound: 'typewriter', db: -22 }, { t: t2, sound: 'typewriter', db: -20 }] };
  },
};

SK.trend_arrow_neon = {
  family: 'graphic', dur: 0.6, inputs: ['dir: down|up'],
  doc: 'A thick glowing neon zig-zag (a falling or rising chart line) draws itself beside a group: red falling = the bad / poor side, green rising = the good / privileged side; it burns away into smoke instead of fading.',
  params: { dir: 'down', box: [-0.02, 0.02, 0.32, 0.66], pts: null, color: null, core_px: 28, glow_px: 22, hot_a: 0.16, hot_w: 0.3, draw_dur: 0.45, ease: 'outQuad', z: 1.4, at_t: null,
    burn_t: null, burn_dur: 0.75, out: null, order: 0 },
  example: { skill: 'trend_arrow_neon', t: 6.4, dir: 'down' },
  expand(n, E) {
    const down = n.dir !== 'up', col = n.color || (down ? '#FF2A2A' : '#5BFF2A'), hot = down ? '#FFD8D2' : '#EEFFDC';
    const P = n.pts || (down ? [[0.03, 0.008], [0.518, 0.172], [0.35, 0.431], [0.779, 0.577], [0.747, 0.866], [0.962, 0.953]]
      : [[0.065, 0.963], [0.289, 0.952], [0.246, 0.626], [0.527, 0.557], [0.543, 0.207], [0.946, 0.024]]);   // r13 staircases
    const z = n.z, bw = (n.box[2] - n.box[0]) * W * z, bh = (n.box[3] - n.box[1]) * H * z, m = 90 * z;
    const pts = P.map(q => [m + q[0] * bw, m + q[1] * bh]);
    const burn = n.burn_t != null ? { t0: n.burn_t, dur: n.burn_dur, seed: 5, area: [0.05, 0.1, 0.95, 1.0] } : null;
    const L = neonLayer({ id: n.id, pts, w: bw + 2 * m, h: bh + 2 * m, color: col, hot, hot_a: n.hot_a, hot_w: n.hot_w, core_px: n.core_px * z, glow_px: n.glow_px * z,
      draw: { t0: n.t, dur: n.draw_dur, ease: n.ease }, burn,
      layer: { z, at: [(n.box[0] + n.box[2]) / 2, (n.box[1] + n.box[3]) / 2], at_t: n.at_t != null ? n.at_t : n.t, in: n.t - 0.01,
        out: n.out != null ? +n.out : (burn ? burn.t0 + burn.dur + 1.7 : undefined), order: n.order } });
    const sfx = [{ t: n.t, sound: down ? 'glitch' : 'riser', db: -15 }];
    if (burn) sfx.push({ t: burn.t0, sound: 'whoosh_deep', db: -18 });
    return { layers: [L], sfx };
  },
};

SK.smoke_dissolve = {
  family: 'transition', dur: 0.75, inputs: ['tags of the world that leaves'],
  doc: 'The current world dissolves into drifting dark smoke while the next plate comes up underneath.',
  params: { tags: ['crowd', 'ground', 'flash', 'title'], area: [0.0, 0.3, 1.0, 1.05], puffs: 28, z: 0.97, fade: 0.55, seed: 9 },
  example: { skill: 'smoke_dissolve', t: 9.95 },
  expand(n, E) {
    const t = n.t, t1 = t + n.dur, area = n.area;
    for (const tag of n.tags) for (const L of E.find(tag, t)) E.end(L, t1, n.fade);
    const z = n.z, L = dynLayer({ id: n.id, w: W * z * 1.2, h: H * z * 1.2, z, at: [0.5, 0.5], at_t: t, in: t, out: t1 + 1.4, order: 0.5, tags: ['fx', 'smoke'] });
    L.state = tt => tt.toFixed(4);
    L.draw = (tt, x, pw, ph, k) => smokePuffs(x, pw, ph, k, t, tt, n.puffs, n.seed, [area[0] / 1.2 + 0.083, area[1] / 1.2 + 0.083, area[2] / 1.2 + 0.083, area[3] / 1.2 + 0.083], false);
    return { layers: [L], sfx: [{ t, sound: 'whoosh_deep', db: -20 }] };
  },
};

// ── B: polaroids, lightning, scatter, hero ────────────────────────────────────────────────────────────────────────
SK.polaroid_flip_toss = {
  family: 'card', dur: 0.34, inputs: ['photo'],
  doc: 'A white-bordered print flips up from lying flat (turning about its horizontal axis) and lands tilted on a dark plate, exactly on the name it shows.',
  params: { src: 'photo', treat: null, crop: null, focus: [0.5, 0.32], at: [0.2, 0.55], w: 0.33, aspect: 1.2, rot: 3, rot_from: -12, rx_from: 85, rise: 0.24, dx: -0.04,
    ease: 'outCubic', overshoot: 0.03, z: 1, shadow: { dx: 0, dy: 12, blur: 22, alpha: 0.62, radius: 3 }, border: 0.055, out: null, tag: 'polaroid', pivot: 0.5, order: 0 },
  example: { skill: 'polaroid_flip_toss', t: 10.11, src: 'photo' },
  expand(n, E) {
    const t = n.t, tl = t + n.dur, z = n.z, cw = n.w * W * z, ch = cw * n.aspect;
    const L = cardLayer({ id: n.id, w: cw, h: ch, face: polaroidFace(n.src, n.treat, n.crop, n.focus, n.border), back: polaroidBack,
      rx: [[t, n.rx_from], [tl, 0, n.ease]], rz: [[t, n.rot_from], [tl, n.rot, n.ease]], shadow: n.shadow, pivot: n.pivot, tags: [n.tag],
      layer: { z, at: n.at, at_t: tl, in: t, out: outOf(n.out), order: n.order,
        keys: { shy: [[t, n.rise * H], [tl, 0, n.ease]], shx: [[t, n.dx * W], [tl, 0, n.ease]], op: [[t, 0], [t + 0.05, 1]],
          scale: [[t, 0.94], [tl - 0.05, 1 + n.overshoot, 'outCubic'], [tl + 0.16, 1, 'smooth']] } } });
    L._u = n.at[0];
    return { layers: [L], sfx: [{ t: t - 0.05, sound: 'paper_whoosh', db: -14 }] };
  },
};

SK.polaroid_slide_in = {
  family: 'card', dur: 0.25, inputs: ['photo'],
  doc: 'A print slides in from the nearest edge with a little turn and a 5 % overshoot (several staggered build a collage around a pull-back).',
  params: { src: 'photo', treat: null, crop: null, focus: [0.5, 0.32], at: [0.1, 0.24], from: 'auto', dist: 0.45, w: 0.19, aspect: 1.2, rot: -8, rot_from: null, rx_from: 22,
    ease: 'outBackSoft', z: 1, shadow: { dx: 0, dy: 10, blur: 18, alpha: 0.6, radius: 3 }, border: 0.055, out: null, tag: 'polaroid', order: 0 },
  example: { skill: 'polaroid_slide_in', t: 12.37, src: 'photo' },
  expand(n, E) {
    const t = n.t, tl = t + n.dur, z = n.z, cw = n.w * W * z, ch = cw * n.aspect, u = n.at[0], v = n.at[1];
    let dx = 0, dy = 0; const fr = n.from === 'auto' ? (Math.abs(u - 0.5) > Math.abs(v - 0.5) * 1.2 ? (u < 0.5 ? 'l' : 'r') : (v < 0.5 ? 't' : 'b')) : n.from;
    if (fr.includes('l')) dx = -n.dist * W; if (fr.includes('r')) dx = n.dist * W; if (fr.includes('t')) dy = -n.dist * H * 1.2; if (fr.includes('b')) dy = n.dist * H * 1.2;
    const rf = n.rot_from != null ? n.rot_from : n.rot + (dx < 0 || dy > 0 ? -14 : 14);
    const L = cardLayer({ id: n.id, w: cw, h: ch, face: polaroidFace(n.src, n.treat, n.crop, n.focus, n.border), back: polaroidBack,
      rx: [[t, n.rx_from], [tl, 0, 'outCubic']], rz: [[t, rf], [tl, n.rot, n.ease]], shadow: n.shadow, tags: [n.tag],
      layer: { z, at: n.at, at_t: tl, in: t, out: outOf(n.out), order: n.order, keys: { shx: [[t, dx], [tl, 0, n.ease]], shy: [[t, dy], [tl, 0, n.ease]] } } });
    L._u = u;
    return { layers: [L], sfx: [{ t, sound: 'swoosh', db: -19 }] };
  },
};

SK.versus_lightning_crack = {
  family: 'graphic', dur: 0.35, inputs: [],
  doc: 'A jagged red neon lightning line cracks top to bottom between two camps ("versus"), flickers, then retracts bottom to top.',
  params: { x: 0.49, y0: -0.07, y1: 1.07, segs: 9, jag: 0.032, seed: 11, color: '#FF1A1A', core_px: 7, glow_px: 30, draw_dur: 0.35, ease: 'outQuad',
    flicker: 0.1, retract_t: null, retract_dur: 0.6, z: 1.03, at_t: null, out: null, order: 0 },
  example: { skill: 'versus_lightning_crack', t: 12.49 },
  expand(n, E) {
    const z = n.z, jw = n.jag * W * z, bh = (n.y1 - n.y0) * H * z, m = 90 * z, bw = jw * 4, pts = [];
    for (let i = 0; i <= n.segs; i++) { const f = i / n.segs, r = hh(i, 1, n.seed);
      const xo = (i === 0 || i === n.segs) ? (hh(i, 3, n.seed) - 0.5) * jw * 0.6 : (i % 2 ? 1 : -1) * (0.45 + r * 0.75) * jw;
      const yo = (i > 0 && i < n.segs) ? (hh(i, 2, n.seed) - 0.5) * bh / n.segs * 0.55 : 0;
      pts.push([m + bw / 2 + xo, m + f * bh + yo]); }
    const t = n.t, tdone = t + n.draw_dur, out = n.out != null ? +n.out : (n.retract_t != null ? n.retract_t + n.retract_dur + 0.05 : undefined);
    const op = [[t, 1]]; const tEnd = out != null ? out : t + 4;
    for (let tt = tdone, i = 0; tt < tEnd; tt += 1 / 30, i++) op.push([tt, 1 - n.flicker * hh(i, 7, n.seed) * (i % 3 === 0 ? 1.6 : 1), 'hold']);
    const L = neonLayer({ id: n.id, pts, w: bw + 2 * m, h: bh + 2 * m, color: n.color, hot: '#FFD6D0', hot_a: 0.5, core_px: n.core_px * z, glow_px: n.glow_px * z, join: 'miter',
      draw: { t0: t, dur: n.draw_dur, ease: n.ease }, retract: n.retract_t != null ? { t0: n.retract_t, dur: n.retract_dur, ease: 'inOutQuad', from: 'end' } : null,
      layer: { z, at: [n.x, (n.y0 + n.y1) / 2], at_t: n.at_t != null ? n.at_t : t, in: t - 0.01, out, order: n.order, keys: { op } } });
    return { layers: [L], sfx: [{ t, sound: 'glitch', db: -13 }, { t: t + 0.05, sound: 'impact', db: -16 }] };
  },
};

SK.cards_scatter_out = {
  family: 'transition', dur: 1.0, inputs: [],
  doc: 'The cards on screen slide out to their own side and off frame, turning 20-30°, staggered — clearing the stage for the subject.',
  params: { tag: 'polaroid', dur_min: 0.6, dur_max: 0.9, stagger: 0.1, rot: [18, 30], dist: 0.75, ease: 'inCubic' },
  example: { skill: 'cards_scatter_out', t: 15.6 },
  expand(n, E) {
    const cards = E.find(n.tag, n.t).slice().sort((a, b) => Math.abs(fin(a._u, 0.5) - 0.5) - Math.abs(fin(b._u, 0.5) - 0.5));
    const sfx = [];
    cards.forEach((L, i) => { const ts = n.t + i * n.stagger, d = mix(n.dur_min, n.dur_max, hh(i, 1, 21)), side = fin(L._u, 0.5) < 0.5 ? -1 : 1;
      E.ramp(L, 'shx', ts, ts + d, side * n.dist * W, n.ease); E.ramp(L, 'rot', ts, ts + d, side * mix(n.rot[0], n.rot[1], hh(i, 2, 21)), n.ease);
      E.end(L, ts + d); if (i % 2 === 0) sfx.push({ t: ts, sound: 'swoosh', db: -19 }); });
    return { sfx };
  },
};

SK.hero_rise = {
  family: 'person', dur: 0.8, inputs: ['cutout_person'],
  doc: 'A big head-and-shoulders cut-out of the subject rises from the bottom centre in front of everything ("starting with …").',
  params: { subject: 'hero', x: 0.5, face_y: 0.405, face_h: 0.355, from: 0.85, ease: 'outExpo', z: 0.95, order: 1, out: null, filter: null, grade: null, push: null },
  example: { skill: 'hero_rise', t: 14.46, subject: 'hero' },
  expand(n, E) {
    const t = n.t, L = E.person(n.subject, { x: n.x, face_y: n.face_y, face_h: n.face_h, z: n.z, shadow: false });
    Object.assign(L, { id: n.id, in: t, at_t: t + n.dur, order: n.order, out: outOf(n.out), tags: ['subject', 'hero'], dof: false,
      keys: { shy: [[t, n.from * H], [t + n.dur, 0, n.ease]] } });
    if (n.filter) L.filter = n.filter; if (n.grade) L.grade = n.grade;
    if (Array.isArray(n.push)) L.keys.scale = n.push;               // [[t, s, ease], …] slow breathing on the holds
    return { layers: [L], sfx: [{ t: t - 0.12, sound: 'whoosh_deep', db: -13 }] };
  },
};

// ── C: lower third, UI cards ──────────────────────────────────────────────────────────────────────────────────────
SK.name_type_lowerthird = {
  family: 'text', dur: 1.6, inputs: ['text:name'],
  doc: "The subject's real name types itself letter by letter in rounded hand-lettered capitals across the lower third, with a soft white glow.",
  params: { text: 'IOSEB JUGHASHVILI', at: [0.485, 0.785], size: 124, max_w: 0.86, cps: 16, color: '#E9E9E9', font: 'Patrick Hand', tracking: 3, glow: 0.62, glow_px: 13,
    shadow: 0.6, z: 0.93, order: 1, out: null, letter_dur: 0.07 },
  example: { skill: 'name_type_lowerthird', t: 16.88 },
  expand(n, E) {
    let size = n.size; const tw = textW(n.font, 400, size, String(n.text).toUpperCase(), n.tracking); if (tw > n.max_w * W) size *= n.max_w * W / tw;
    const L = { id: n.id, kind: 'text', text: n.text, caps: true, font: n.font, weight: 400, size: size * n.z, color: n.color, tracking: n.tracking * n.z, align: 'center',
      glow: { color: '#FFFFFF', px: n.glow_px, alpha: n.glow }, shadow: { color: '#000000', blur: 7, alpha: n.shadow, dy: 3 },
      z: n.z, at: n.at, at_t: n.t, in: n.t, out: outOf(n.out), order: n.order, tags: ['text', 'name'],
      reveal: { mode: 'letter_fade', t0: n.t, per: 1 / n.cps, dur: n.letter_dur, rise: 0 } };
    return { layers: [L], sfx: [{ t: n.t, sound: 'typewriter', db: -21 }] };
  },
};

SK.song_card_flip = {
  family: 'proof', dur: 0.8, inputs: ['card: label, title, meta, thumb'],
  doc: 'A music-app style UI card (thumbnail, small label, big bold title, meta line) flies in making a full flip about its horizontal axis (mirrored back face mid-flip) and lands over the subject; later it flips up and out.',
  params: { card: { label: 'Song', title: 'Title', meta: '', thumb: null, avatar: null, colors: ['#6E2B27', '#4A1C1A'] }, w: 0.61, ratio: 0.3,
    land: [0.345, 0.325], from: [0.18, 1.2], rx_from: -360, dur: 0.8, ease: 'outCubic', creep: 0.02, exit_t: null, exit_dur: 0.62, exit: 'up', exit_ease: 'inCubic',
    z: 0.9, order: 1, rot: 0, shadow: { dx: 0, dy: 12, blur: 26, alpha: 0.5, radius: 22 }, persp: 3.4 },
  example: { skill: 'song_card_flip', t: 19.31 },
  expand(n, E) {
    const t = n.t, tl = t + n.dur, z = n.z, cw = n.w * W * z, ch = cw * n.ratio, te = n.exit_t, ted = te != null ? te + n.exit_dur : null;
    const rx = [[t, n.rx_from], [tl, 0, n.ease]], shx = [[t, (n.from[0] - n.land[0]) * W], [tl, 0, n.ease]], shy = [[t, (n.from[1] - n.land[1]) * H], [tl, 0, n.ease]];
    const sc = [[t, 0.92], [tl, 1, n.ease]];
    if (te != null) { const ce = -n.creep * H * (te - tl); shy.push([te, ce, 'linear']);
      if (n.exit === 'toward') { rx.push([te, 0], [ted, -168, n.exit_ease]); shy.push([ted, ce - (n.land[1] + 0.7) * H, n.exit_ease]); sc.push([te, 1], [ted, 1.32, n.exit_ease]); }
      else { rx.push([te, 0], [ted, 172, n.exit_ease]); shy.push([ted, ce - (n.land[1] + 0.55) * H, n.exit_ease]); } }
    else shy.push([tl + 6, -n.creep * H * 6, 'linear']);
    const sh = Object.assign({}, n.shadow, { radius: fin(n.shadow.radius, 22) * z });
    const L = cardLayer({ id: n.id, w: cw, h: ch, face: uiFace(Object.assign({ radius: 0.075 }, n.card)), back: null, rx, rz: n.rot, shadow: sh, persp: n.persp,
      margin: 1.32, margin_y: 1.9, tags: ['uicard'],
      layer: { z, at: n.land, at_t: tl, in: t, out: ted != null ? ted + 0.02 : undefined, order: n.order, keys: { shx, shy, scale: sc } } });
    const sfx = [{ t: t - 0.08, sound: 'swoosh', db: -14 }];
    if (te != null) sfx.push({ t: te - 0.05, sound: 'swoosh', db: -16 });
    return { layers: [L], sfx };
  },
};

// ── D: colour drain, defocus through black ────────────────────────────────────────────────────────────────────────
SK.bw_drain = {
  family: 'grade', dur: 0.7, inputs: [],
  doc: 'The colour drains out of the frame to black-and-white (a little contrast lift) exactly on the beat drop: "long before the fame".',
  params: { preset: 'rs_bw', amt: 1, ease: 'linear' },
  example: { skill: 'bw_drain', t: 24.4 },
  expand(n) { return { post: { grade: [{ t: n.t, preset: n.preset, amt: n.amt, dur: n.dur, ease: n.ease }] }, sfx: [{ t: n.t + 0.4, sound: 'impact', db: -9 }] }; },
};

SK.defocus_through_black = {
  family: 'transition', dur: 0.35, inputs: [],
  doc: 'Worlds change through a defocus: the frame blurs out and sinks almost to black; the next world blurs in from the dark (a hard cut hides inside).',
  params: { mode: 'out', blur: 40, dark: 0.9, ease: null, grade_reset: false },
  example: { skill: 'defocus_through_black', t: 26.6, mode: 'out' },
  expand(n, E) {
    const t = n.t, t1 = t + n.dur, out = n.mode !== 'in', ease = n.ease || (out ? 'inQuad' : 'outCubic');
    const ls = E.find(null, t).filter(L => L.kind !== 'fill' && L.kind !== 'group' && !L.tags.includes('noblur') && L.in <= t + 1e-6 &&
      (out || L.in >= t - 0.02));                                   // 'in' touches only the world that starts here
    for (const L of ls) {
      const flat = L.gen === 'rs_dyn' || SHAPEK.has(L.kind) || L.kind === 'particles';
      if (out) { if (flat) E.ramp(L, 'op', t, t1, 0, ease); else E.ramp(L, 'blur', t, t1, n.blur, ease); }
      else if (flat) E.keys(L, 'op', [[t, 0], [t1, 1, ease]]); else E.keys(L, 'blur', [[t, n.blur], [t1, 0, ease]]);
    }
    const post = { black: out ? [[t, 0], [t1, n.dark, ease]] : [[t + 0.0005, n.dark], [t1, 0, ease]] };
    if (n.grade_reset) post.grade = [{ t: t - 0.002, preset: 'none', dur: 0.001 }];
    return { post, sfx: [{ t: out ? t - 0.05 : t, sound: out ? 'reverse_whoosh' : 'whoosh_deep', db: out ? -16 : -18 }] };
  },
};

// ── E: cork board, string-follow camera, torn note ────────────────────────────────────────────────────────────────
// photos: [{id, src, x, y (world px, the print's centre), w (px, with border), aspect (h/w), rot (deg), treat, crop, focus, border, pin_dx}]
SK.cork_board = {
  family: 'scene', dur: 16, inputs: ['photos[] (prints)'],
  doc: 'An orange cork board (heavy vignette) with white-bordered prints pinned by glossy red push pins — the world a red string walks the camera through.',
  params: { photos: [], cam: null, z: 1, border: 20, shadow: { blur: 18, dx: 8, dy: 18, alpha: 0.6 }, pin: 118, out: null, vignette: 0.95, seed: 23,
    drift: 0.06 },                                                    // slow push over the board's life: no static frame on the holds
  example: { skill: 'cork_board', t: 26.95, photos: [{ id: 'p1', src: 'photo', x: 0, y: 0, w: 520, rot: -3 }] },
  expand(n, E) {
    const t = n.t, out = outOf(n.out), layers = [], camera = [];
    const ph = n.photos || [];
    let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
    ph.forEach(p => { const hgt = fin(p.w, 500) * fin(p.aspect, 1 / imgAspect(E, p.src, 1.3)); x0 = Math.min(x0, p.x - p.w); x1 = Math.max(x1, p.x + p.w); y0 = Math.min(y0, p.y - hgt); y1 = Math.max(y1, p.y + hgt); });
    if (!ph.length) { x0 = -W; x1 = W; y0 = -H; y1 = H; }
    const cam = n.cam || (ph.length ? [ph[0].x, ph[0].y] : [0, 0]);
    camera.push({ t: t + 0.0005, x: cam[0], y: cam[1], d: 0, zoom: 1, rot: 0, sx: 0, sy: 0, ease: 'hold' });
    layers.push({ id: n.id + '_cork', kind: 'procedural', gen: 'rs_ground', style: 'cork', seed: n.seed, fit: 'cover', aspect: cl((x1 - x0 + W) / Math.max(1, y1 - y0 + H), 1.2, 4),
      x: (x0 + x1) / 2, y: (y0 + y1) / 2, z: n.z, cover_from: t + 0.001, in: t, out, opaque: true, dof: false, order: -0.5, tags: ['plate', 'cork'] });
    ph.forEach((p, i) => {
      const w = fin(p.w, 500), hgt = w * fin(p.aspect, 1 / imgAspect(E, p.src, 1.3)), r = fin(p.rot, 0) * DEG, id = p.id || `${n.id}_ph${i}`;
      const lx = fin(p.pin_dx, 0), ly = -hgt / 2 + hgt * 0.045, px = p.x + lx * Math.cos(r) - ly * Math.sin(r), py = p.y + lx * Math.sin(r) + ly * Math.cos(r);
      layers.push({ id, kind: 'procedural', gen: 'rs_photo', src: p.src, treat: p.treat, crop: p.crop, focus: p.focus, border: { px: fin(p.border, n.border), color: '#F3F2EE' },
        w, h: hgt, x: p.x, y: p.y, z: n.z, rot: fin(p.rot, 0), in: t, out, dof: false, order: 0.1 + i * 0.001, tags: ['board_photo'],
        shadow: { type: 'drop', blur: n.shadow.blur, dx: n.shadow.dx, dy: n.shadow.dy, alpha: n.shadow.alpha }, _pin: [px, py] });
      layers.push({ id: id + '_pin', kind: 'procedural', gen: 'rs_pin', w: n.pin, h: n.pin, anchor: [0.5, 0.42], x: px, y: py, z: n.z, in: t, out, dof: false, order: 0.6 + i * 0.001, tags: ['pin'] });
    });
    const life = (out != null ? out : D) - t;
    if (n.drift > 0 && life > 1) camera.push({ t: t + 0.002, dur: life - 0.004, zmul: 1 + n.drift, ease: 'linear' });
    return { layers, camera, post: { vignette: [[t, n.vignette]] } };
  },
};

SK.string_follow_cam = {
  family: 'camera', dur: 2.0, inputs: ['from photo', 'to photo'],
  doc: "A red string runs from one print's pin across the board to the next print's pin and the camera follows it there — each string is one move in the story.",
  params: { from: null, to: null, draw_dur: 0.6, cam_t: 0.4, cam_dur: 1.6, cam_ease: 'smoother', sag: 0.06, color: '#C3121B', lw: 5, land: [0, 40], order: 0.4, out: null, lead: 0.42 },
  example: { skill: 'string_follow_cam', t: 28.29, from: 'p1', to: 'p2' },
  expand(n, E) {
    const A = n.from && E.find(n.from)[0], B = n.to && E.find(n.to)[0];
    if (!A || !B || !A._pin || !B._pin) return {};
    const a = A._pin, b = B._pin, len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2 + n.sag * len;
    const d = `M ${a[0].toFixed(1)} ${a[1].toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${b[0].toFixed(1)} ${b[1].toFixed(1)}`;
    const t = n.t, tc = t + n.cam_t, te = tc + n.cam_dur, out = n.out != null ? +n.out : A.out;
    const prog = [[t, 0], [t + n.draw_dur, n.lead, 'outQuad'], [te - 0.1, 1, 'smooth']];
    const base = { kind: 'path', d, z: A.z, x: 0, y: 0, anchor: [0, 0], w: 1, h: 1, in: t, out, cap: 'round', tags: ['string'] };
    const S0 = Object.assign({}, base, { id: n.id + '_sh', stroke: '#2A0204', lw: n.lw * 1.25, op: 0.5, shift: [2, 3], order: n.order - 0.01, keys: { progress: prog } });
    const S1 = Object.assign({}, base, { id: n.id, stroke: n.color, lw: n.lw, order: n.order, keys: { progress: prog } });
    const cam = { t: tc, dur: n.cam_dur, x: B.x + n.land[0], y: B.y + n.land[1], ease: n.cam_ease };
    return { layers: [S0, S1], camera: [cam], sfx: [{ t: t, sound: 'swoosh', db: -20 }, { t: tc + 0.1, sound: 'whoosh_deep', db: -19 }] };
  },
};

SK.spot_colour_photo = {
  family: 'photo', dur: 0, inputs: ['colour photo'],
  doc: 'A black-and-white print where one colour (a red shirt, a flag) stays in colour — the eye goes straight to it. (A treatment: use treat {mode: "spot", hue, width} on any print; this node swaps it onto a board print.)',
  params: { photo: null, hue: 0, width: 26, sat_min: 0.28 },
  example: { skill: 'spot_colour_photo', t: 0, photo: 'p3' },
  expand(n, E) { const P = n.photo && E.find(n.photo)[0]; if (P) P.treat = { mode: 'spot', hue: n.hue, width: n.width, sat_min: n.sat_min }; return {}; },
};

SK.torn_note_type = {
  family: 'text', dur: 1.4, inputs: ['lines'],
  doc: 'A torn paper strip pinned under a print; red typewriter letters type a short phrase on it, line by line with the narration.',
  params: { lines: ['dropped out', '1899'], times: null, x: 10, y: 30, w: 760, h: 250, rot: -1.5, strip_t: null, cps: 20, color: '#C8101C', font: 'Courier Prime', weight: 700,
    size: 84, leading: 1.12, order: 0.3, out: null, below: null },
  example: { skill: 'torn_note_type', t: 40.9 },
  expand(n, E) {
    let x = n.x, y = n.y, z = 1; const P = n.below && E.find(n.below)[0];
    if (P) { x = P.x + fin(n.x, 0); y = P.y + P.h / 2 + fin(n.y, 0); z = P.z; }
    const ts = n.strip_t != null ? n.strip_t : (P ? P.in : n.t - 2), out = n.out != null ? +n.out : (P ? P.out : undefined), layers = [];
    layers.push({ id: n.id + '_strip', kind: 'procedural', gen: 'rs_torn', w: n.w, h: n.h, x, y, z, rot: n.rot, in: ts, out, order: n.order, dof: false, seed: 4,
      shadow: { type: 'drop', blur: 10, dx: 3, dy: 8, alpha: 0.45 }, tags: ['strip'] });
    const lines = n.lines || [], lh = n.size * n.leading, y0 = y - (lines.length - 1) * lh / 2, r = n.rot * DEG;
    lines.forEach((s, i) => { const t0 = n.times && n.times[i] != null ? n.times[i] : n.t + lines.slice(0, i).join('').length / n.cps;
      const oy = y0 - y + i * lh; layers.push({ id: `${n.id}_l${i}`, kind: 'text', text: s, font: n.font, weight: n.weight, size: n.size, color: n.color, align: 'center',
        x: x - oy * Math.sin(r), y: y + oy * Math.cos(r), z, rot: n.rot, in: t0, out, order: n.order + 0.05, tags: ['text', 'note'],
        reveal: { mode: 'typewriter', t0, per: 1 / n.cps, cursor: false } }); });
    return { layers, sfx: lines.map((s, i) => ({ t: n.times && n.times[i] != null ? n.times[i] : n.t, sound: 'typewriter', db: -15 })) };
  },
};

// ── F: duotone plate + performer, blood drips ─────────────────────────────────────────────────────────────────────
SK.duotone_performance_plate = {
  family: 'scene', dur: 3.8, inputs: ['plate photo', 'cutout_person'],
  doc: 'A performer cut-out in natural dark tones stands over a huge, blurred red-duotone close-up plate; the camera keeps pushing in.',
  params: { plate: 'plate', plate_crop: null, plate_focus: [0.5, 0.35], plate_blur: 14, dark: '#3C0204', light: '#FF2A2A', contrast: 1.2, subject: 'subject',
    x: 0.42, h_frac: 0.98, bottom: 1.03, z_plate: 2.2, z: 1, push: 0.08, push_from: 0.95, cam_reset: true, out: null, subject_filter: null },
  example: { skill: 'duotone_performance_plate', t: 42.83 },
  expand(n, E) {
    const t = n.t, out = outOf(n.out), layers = [], camera = [];
    if (n.cam_reset) camera.push({ t: t + 0.0005, x: 0, y: 0, d: 0, zoom: 1, rot: 0, sx: 0, sy: 0, ease: 'hold' });
    layers.push({ id: n.id + '_plate', kind: 'procedural', gen: 'rs_photo', src: n.plate, crop: n.plate_crop, focus: n.plate_focus,
      treat: { mode: 'duotone', dark: n.dark, light: n.light, contrast: n.contrast }, fit: 'cover', aspect: 16 / 9, z: n.z_plate, at: [0.5, 0.5], at_t: t + 0.001, cover_from: t + 0.001,
      in: t, out, blur: n.plate_blur, dof: false, opaque: true, order: -0.5, tags: ['plate'] });
    const S = E.person(n.subject, { by: 'height', x: n.x, h_frac: n.h_frac, bottom: n.bottom, z: n.z, shadow: false });
    Object.assign(S, { id: n.id + '_subj', in: t, at_t: t + 0.001, out, dof: false, order: 0.5, tags: ['subject'] });
    if (n.subject_filter) S.filter = n.subject_filter;
    layers.push(S);
    const tEnd = out != null ? out : D;
    if (n.push > 0 && tEnd > t + n.push_from) camera.push({ t: t + 0.002, dur: tEnd - t - 0.002, zmul: 1 + n.push, ease: 'linear' });
    return { layers, camera };
  },
};

SK.blood_drips = {
  family: 'fx', dur: 2.0, inputs: [],
  doc: 'Bright red blood drips run down from the top of the frame behind the subject, staggered, each with a bulb and a wet highlight ("violent").',
  params: { xs: [0.05, 0.15, 0.34, 0.47, 0.55, 0.62, 0.83, 0.87], starts: [0, 0.35, 0.1, 0.5, 0.2, 0.65, 0.3, 0.8], speed: [0.28, 0.6], width: [12, 25],
    color: '#FF1426', dark: '#5A0006', z: 1.5, out: null, seed: 17, order: 0.2 },
  example: { skill: 'blood_drips', t: 44.5 },
  expand(n, E) {
    const t = n.t, z = n.z, M = 1.16, L = dynLayer({ id: n.id, w: W * z * M, h: H * z * M, z, at: [0.5, 0.5], at_t: t, in: t, out: outOf(n.out), order: n.order, tags: ['fx', 'drips'] });
    const col = rgb(n.color), dk = rgb(n.dark);
    L.state = tt => tt.toFixed(4);
    L.draw = (tt, x, pw, ph, k) => {
      const off = (M - 1) / 2;
      n.xs.forEach((u, i) => {
        const t0 = t + fin(n.starts[i], i * 0.1); if (tt <= t0) return;
        const age = tt - t0, v = mix(n.speed[0], n.speed[1], hh(i, 1, n.seed)), wd = mix(n.width[0], n.width[1], hh(i, 2, n.seed)) * z * k;
        const X = (u + off) / M * pw + Math.sin(age * 2.1 + i) * 1.5 * k, Y0 = off / M * ph - 12 * k;
        const len = Math.min(ph * 1.1, v * H * z * k * Math.pow(age, 0.92) * (1 + 0.15 * Math.sin(age * 5 + i)));
        const Yb = Y0 + len, br = wd * 0.95;
        const g = x.createLinearGradient(X - wd, 0, X + wd, 0);
        g.addColorStop(0, `rgba(${dk[0]},${dk[1]},${dk[2]},0.95)`); g.addColorStop(0.35, `rgb(${col[0]},${col[1]},${col[2]})`); g.addColorStop(0.65, `rgb(${col[0]},${col[1]},${col[2]})`); g.addColorStop(1, `rgba(${dk[0]},${dk[1]},${dk[2]},0.95)`);
        x.fillStyle = g; x.beginPath();
        x.moveTo(X - wd / 2, Y0); x.lineTo(X + wd / 2, Y0);
        x.bezierCurveTo(X + wd * 0.42, Y0 + len * 0.5, X + wd * 0.34, Yb - br * 1.6, X + br * 0.92, Yb - br * 0.2);
        x.arc(X, Yb, br, -0.2, Math.PI + 0.2);
        x.bezierCurveTo(X - wd * 0.34, Yb - br * 1.6, X - wd * 0.42, Y0 + len * 0.5, X - wd / 2, Y0);
        x.closePath(); x.fill(); x.strokeStyle = 'rgba(40,0,2,0.55)'; x.lineWidth = Math.max(1, wd * 0.08); x.stroke();
        x.strokeStyle = 'rgba(255,235,235,0.55)'; x.lineWidth = Math.max(1, wd * 0.12); x.lineCap = 'round';
        x.beginPath(); x.moveTo(X - wd * 0.18, Y0 + 4 * k); x.lineTo(X - wd * 0.16, Yb - br * 0.9); x.stroke();
        x.fillStyle = 'rgba(255,240,240,0.7)'; x.beginPath(); x.ellipse(X - br * 0.35, Yb - br * 0.25, br * 0.22, br * 0.32, -0.3, 0, TAU); x.fill();
      });
    };
    return { layers: [L], sfx: [{ t: t + 0.3, sound: 'low_boom_tail', db: -16 }] };
  },
};

// ── camera + post helpers ─────────────────────────────────────────────────────────────────────────────────────────
SK.rs_pullback = {
  family: 'camera', dur: 0.35, inputs: [],
  doc: 'A quick collage pull-back done as a DOLLY: what is on screen shrinks by `scale`, and layers placed afterwards (at + at_t) still land at their own size (a zoom would shrink them too).',
  params: { scale: 1.45, ease: 'smoother' },
  example: { skill: 'rs_pullback', t: 12.02, dur: 0.35 },
  expand(n) { return { camera: [{ t: n.t, dur: n.dur, dd: -1000 * (fin(n.scale, 1.45) - 1), ease: n.ease }], sfx: [{ t: n.t, sound: 'whoosh_deep', db: -18 }] }; },
};
SK.rs_cam = {
  family: 'camera', dur: 1, inputs: [],
  doc: 'One camera move: absolute fields (x, y, d, zoom, rot, sx, sy) or relative ones (dx, dy, dd, drot, dsx, dsy, zmul = push factor) over dur.',
  params: { ease: 'smooth' },
  example: { skill: 'rs_cam', t: 2, dur: 1.6, zmul: 1.06, ease: 'inOutSine' },
  expand(n) { const m = { t: n.t, dur: n.dur, ease: n.ease };
    for (const f of ['x', 'y', 'd', 'zoom', 'rot', 'sx', 'sy', 'dx', 'dy', 'dd', 'drot', 'dsx', 'dsy', 'zmul']) if (n[f] != null) m[f] = n[f];
    return { camera: [m] }; },
};
SK.rs_cam_reset = {
  family: 'camera', dur: 0, inputs: [],
  doc: 'An instant camera reset (under black / at a hidden cut): every field jumps to the given value.',
  params: { x: 0, y: 0, d: 0, zoom: 1, rot: 0, sx: 0, sy: 0 },
  example: { skill: 'rs_cam_reset', t: 26.95 },
  expand(n) { return { camera: [{ t: n.t, x: n.x, y: n.y, d: n.d, zoom: n.zoom, rot: n.rot, sx: n.sx, sy: n.sy, ease: 'hold' }] }; },
};
SK.rs_post = {
  family: 'grade', dur: 0, inputs: [],
  doc: 'Post keys from a node: vignette / grain / bloom / black / white key lists and grade keys.',
  params: {},
  example: { skill: 'rs_post', t: 0, vignette: [[0, 0.5]] },
  expand(n) { const post = {}; for (const ch of ['vignette', 'grain', 'bloom', 'black', 'white', 'letterbox']) if (n[ch] != null) post[ch] = n[ch];
    if (n.grade) post.grade = n.grade; return { post }; },
};

for (const id of Object.keys(SK)) if (!BEFORE.has(id)) MINE.add(id);
})();
