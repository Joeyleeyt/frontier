// TERRA lib/flagchar.js — the googly-eye boxing FLAG CHARACTER (DEVICE_LIBRARY 46-53, STYLE_BIBLE §9,
// specialists/characters.md). Procedural from ANY flag SVG: the flag is stretched to a 1.53:1 rounded card (white
// sticker border, lip, gloss, soft shadow), two big googly eyes with black outline + pupil + one highlight ON TOP of
// the art, thick black brows / straight lids carry the emotion, NO mouth (smile/frown only for gags), floating red
// glossy boxing gloves (library icon char_glove_front, mirrored for the left hand) that translate with the card but
// never rotate/squash with it. Units: H = outer card height (incl. the white border), W = 1.53 H.
//   FlagFace  — draws the card canvas (redrawn only when the face key changes) + its shadow; gloves/symbols quads.
//   CHAR      — mood table, glove poses, keyframes (drop, hop, jab, ...) measured at 30 fps.
import * as THREE from 'three';
import { Quad, canvas, texture, silhouette, trim, fitImage, loadImage, ASSETS, iconUrl, FPS } from './sticker.js';

export const RATIO = 1.53;
export const GEOM = {
  // eye = OUTER size of the black ring (USA 248.6: ring 36x42 px, white 29x33 on a 143x93 card); pupil r 0.075 H
  r: 0.08, border: 0.048, eyeX: 0.16 * RATIO, eyeY: -0.18, rx: 0.126 * RATIO, ry: 0.226, eyeStroke: 0.042,
  pupil: 0.075, hi: 0.28, browW: 0.085, browLen: 1.1, browUp: 0.02, browOut: 0.035, browSag: 0.03,
  gloveH: 0.70, gloveSX: 1.1, sweatH: 0.25, tearH: 0.12, symH: 0.82,
};
export const COL = {
  eye: '#fefdff', line: '#111315', pupil: '#141414', brow: '#0c100a', sweat: '#9dd0ef', sweatEdge: '#5c9fd0',
  tear: '#b0ede8', tearEdge: '#6cbcc0', sym: '#ffd343', symShadow: '#4e412a', symRed: '#f2401c', mouth: '#7a1010',
};

// flag SVG -> Image that STRETCHES (preserveAspectRatio none) — flag-icons set (MIT) copied to assets/flags
const FLAGS = new Map();
export function loadFlag(ctx, iso2) {
  const p = /[/.]/.test(iso2) ? iso2 : `${ASSETS(ctx)}/flags/${String(iso2).toLowerCase()}.svg`;
  if (!FLAGS.has(p)) FLAGS.set(p, (async () => {
    const txt = await (await fetch(ctx.resolve(p))).text();
    const svg = txt.replace(/<svg\b([^>]*)>/, (m, a) => '<svg' + a.replace(/\s(preserveAspectRatio|width|height)="[^"]*"/g, '') +
      ' preserveAspectRatio="none" width="640" height="480">');
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
    const im = new Image(); im.src = url; await im.decode(); return im;
  })());
  return FLAGS.get(p);
}
// mean luminance of a flag near its edge (light flags get the grey card-thickness rim, STYLE_BIBLE 9a)
function edgeLum(img) {
  const c = canvas(64, 42), g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, 64, 42);
  const d = g.getImageData(0, 0, 64, 42).data; let s = 0, n = 0;
  for (let y = 0; y < 42; y++) for (let x = 0; x < 64; x++) if (x < 3 || x > 60 || y < 3 || y > 38) { const i = (y * 64 + x) * 4; s += (.3 * d[i] + .59 * d[i + 1] + .11 * d[i + 2]) / 255; n++; }
  return s / n;
}
const rr = (g, x, y, w, h, r) => { g.beginPath(); g.roundRect(x, y, w, h, r); };

// ---- face drawing ------------------------------------------------------------------------------------------------
// face: {gaze:[[gx,gy],[gx,gy]] (per eye, |g| <= 1, 1 = pupil touches the rim), lids 0..1, lidTilt deg,
//        brows:{type:'angry'|'worried'|'flat'|null, grow 0..1}, blink 0..1 (eye scaleY), wide (scale), mouth
//        'smile'|'frown'|null, tears 0..1, beads 0..1}
function drawEye(g, S, ex, ey, side, face) {
  const G = GEOM, lw = G.eyeStroke * S, rx = G.rx * S * (face.wide || 1) - lw / 2, ry = G.ry * S * (face.wide || 1) - lw / 2;   // stroke centre line
  const k = face.blink ?? 1, gz = face.gaze[side < 0 ? 0 : 1] || [0, 0];
  g.save(); g.translate(ex, ey); g.scale(1, k);
  const L = face.lids || 0, tilt = (face.lidTilt || 0) * Math.PI / 180, m = Math.tan(tilt) * -side;   // inner end down
  const y0 = -ry + L * 2 * ry;
  if (L > 0.001) {                                    // keep only what is below the lid line
    g.beginPath(); g.moveTo(-rx * 2, y0 + m * -rx * 2); g.lineTo(rx * 2, y0 + m * rx * 2); g.lineTo(rx * 2, ry * 3); g.lineTo(-rx * 2, ry * 3); g.closePath(); g.clip();
  }
  g.beginPath(); g.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2); g.fillStyle = COL.eye; g.fill();
  g.save(); g.clip();
  const pr = G.pupil * S, ix = rx - pr - lw * .5, iy = ry - pr - lw * .5;
  let px = gz[0] * ix, py = gz[1] * iy;
  const e = (px / ix) ** 2 + (py / iy) ** 2; if (e > 1) { px /= Math.sqrt(e); py /= Math.sqrt(e); }
  g.beginPath(); g.arc(px, py, pr, 0, Math.PI * 2); g.fillStyle = COL.pupil; g.fill();
  g.beginPath(); g.arc(px + .35 * pr, py - .35 * pr, G.hi * pr, 0, Math.PI * 2); g.fillStyle = '#ffffff'; g.fill();
  g.restore();
  g.lineWidth = lw; g.strokeStyle = COL.line;
  g.beginPath(); g.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2); g.stroke();
  g.restore();
  if (L > 0.001) {                                    // the lid edge = a straight black line across the eye
    const A = 1 / rx ** 2 + m * m / ry ** 2, B = 2 * m * y0 / ry ** 2, C = y0 * y0 / ry ** 2 - 1, D = B * B - 4 * A * C;
    if (D > 0) {
      const x1 = (-B - Math.sqrt(D)) / (2 * A), x2 = (-B + Math.sqrt(D)) / (2 * A);
      g.save(); g.translate(ex, ey); g.scale(1, k); g.lineWidth = lw * 1.15; g.lineCap = 'round'; g.strokeStyle = COL.line;
      g.beginPath(); g.moveTo(x1, y0 + m * x1); g.lineTo(x2, y0 + m * x2); g.stroke(); g.restore();
    }
  }
}
function drawBrow(g, S, ex, side, b) {
  if (!b || !b.type || !(b.grow > 0)) return;
  const G = GEOM, len = G.browLen * 2 * G.rx * S * (b.type === 'worried' ? .9 : 1) * (0.3 + 0.7 * b.grow), w = G.browW * S * (0.5 + 0.5 * b.grow), cy = b.cy;
  const ang = { angry: 22, worried: -18, flat: 15, up: -8 }[b.type] ?? 0;
  const y = (G.eyeY - G.ry - G.browUp - (b.type === 'worried' ? .025 : 0)) * S, a = ang * Math.PI / 180 * -side;      // inner end (toward the centre)
  g.save(); g.translate(ex + side * G.browOut * S, cy + y + (b.type === 'angry' ? .02 * S : 0)); g.rotate(a);   // a gap between the brows
  g.lineCap = 'round'; g.lineWidth = w; g.strokeStyle = COL.brow;
  g.beginPath(); g.moveTo(-len / 2, 0); g.quadraticCurveTo(0, -2 * G.browSag * S * (b.type === 'worried' ? 1.0 : .7), len / 2, 0); g.stroke();
  g.restore();
}
export function drop(g, x, y, h, fill, edge) {           // teardrop, point up, h = full height
  const r = h * .36;
  g.save(); g.translate(x, y);
  g.beginPath(); g.moveTo(0, -h / 2); g.bezierCurveTo(r * .35, -h * .2, r, 0, r, h / 2 - r);
  g.arc(0, h / 2 - r, r, 0, Math.PI); g.bezierCurveTo(-r, 0, -r * .35, -h * .2, 0, -h / 2); g.closePath();
  g.fillStyle = fill; g.fill(); g.lineWidth = Math.max(1, h * .07); g.strokeStyle = edge; g.stroke();
  g.beginPath(); g.ellipse(-r * .38, h / 2 - r * 1.1, r * .2, r * .32, -.4, 0, Math.PI * 2); g.fillStyle = 'rgba(255,255,255,.85)'; g.fill();
  g.restore();
}

// ---- the card canvas ----------------------------------------------------------------------------------------------
const M = 0.22;                                          // canvas margin around the card (H units)
export function cardLayout(S) {
  const w = (RATIO + 2 * M) * S, h = (1 + 2 * M) * S;
  return { S, w: Math.ceil(w), h: Math.ceil(h), cx: w / 2, cy: h / 2 };
}
function drawCard(g, L, flag, opt) {
  const S = L.S, W = RATIO * S, H = S, x = L.cx - W / 2, y = L.cy - H / 2, r = GEOM.r * S, b = GEOM.border * S;
  g.clearRect(0, 0, L.w, L.h);
  // card thickness (paper lip) bottom-right: grey for light flags, a faint one for all
  rr(g, x + .03 * S, y + .035 * S, W, H, r); g.fillStyle = opt.light ? '#c4c4c6' : '#d3d1d4'; g.fill();
  rr(g, x + .014 * S, y + .018 * S, W, H, r); g.fillStyle = '#e9e7ec'; g.fill();
  rr(g, x, y, W, H, r); g.fillStyle = '#ffffff'; g.fill();
  g.save(); rr(g, x + b, y + b, W - 2 * b, H - 2 * b, Math.max(1, r - b * .5)); g.clip();
  g.drawImage(flag, x + b, y + b, W - 2 * b, H - 2 * b);
  const gr = g.createLinearGradient(0, y, 0, y + H);       // gloss: top ~8 % lighter, bottom a touch darker
  gr.addColorStop(0, 'rgba(255,255,255,.24)'); gr.addColorStop(.45, 'rgba(255,255,255,0)'); gr.addColorStop(1, 'rgba(0,0,0,.11)');
  g.fillStyle = gr; g.fillRect(x, y, W, H);
  g.beginPath(); g.moveTo(x + .25 * W, y); g.lineTo(x + .45 * W, y); g.lineTo(x + .33 * W, y + H); g.lineTo(x + .13 * W, y + H); g.closePath();
  g.fillStyle = 'rgba(255,255,255,.08)'; g.fill();                             // faint diagonal specular band
  g.restore();
  rr(g, x - .5, y - .5, W + 1, H + 1, r + .5); g.lineWidth = Math.max(1, S / 95); g.strokeStyle = 'rgba(0,0,0,.18)'; g.stroke();
}
function drawFace(g, L, face) {
  const S = L.S, G = GEOM, ex = G.eyeX * S, ey = L.cy + G.eyeY * S;
  if (face.tears > 0 || face.beads > 0) {                // drops sitting on the bottom border under the eyes
    const a = Math.max(face.tears || 0, face.beads || 0), col = face.tears > 0 ? [COL.tear, COL.tearEdge] : [COL.sweat, COL.sweatEdge];
    g.save(); g.globalAlpha = Math.min(1, a);
    for (const s of [-1, 1]) drop(g, L.cx + s * (ex + .02 * S), L.cy + .42 * S - G.tearH * S * .5 * a, G.tearH * S * (.6 + .4 * Math.min(1, a)), col[0], col[1]);
    g.restore();
  }
  if (face.mouth) {
    g.save(); g.translate(L.cx, L.cy); g.lineCap = 'round'; g.lineJoin = 'round'; g.strokeStyle = COL.line;
    if (face.mouth === 'smile') {
      const w = .45 * RATIO * S / 2, h = .2 * S;
      g.beginPath(); g.moveTo(-w, .1 * S); g.quadraticCurveTo(0, .1 * S + h * 2, w, .1 * S); g.closePath();
      g.fillStyle = COL.mouth; g.fill(); g.lineWidth = .045 * S; g.stroke();
    } else {
      const w = .30 * RATIO * S / 2;
      g.beginPath(); g.moveTo(-w, .33 * S); g.quadraticCurveTo(0, .17 * S, w, .33 * S); g.lineWidth = .045 * S; g.stroke();
    }
    g.restore();
  }
  for (const s of [-1, 1]) drawEye(g, S, L.cx + s * ex, ey, s, face);
  for (const s of [-1, 1]) drawBrow(g, S, L.cx + s * ex, s, face.brows && Object.assign({ cy: L.cy }, face.brows));
}
const q = (v, n = 40) => Math.round(v * n);
export function faceKey(f) {
  const gz = f.gaze.map(v => q(v[0]) + ',' + q(v[1])).join(';');
  return [gz, q(f.lids || 0), q(f.lidTilt || 0, 1), f.brows && f.brows.type, q(f.brows ? f.brows.grow || 0 : 0, 8), q(f.blink ?? 1, 20),
    q(f.wide || 1, 50), f.mouth || '', q(f.tears || 0, 10), q(f.beads || 0, 10)].join('|');
}

// ---- glove + symbol art (once) ------------------------------------------------------------------------------------
const ART = new Map();
export function gloveArt(ctx, Hpx) {
  const key = 'glove' + Math.round(Hpx);
  if (!ART.has(key)) ART.set(key, (async () => {
    const img = trim(await loadImage(ctx, iconUrl(ctx, 'char_glove_front', 'outline')));
    const disp = GEOM.gloveH * Hpx, long = disp * Math.max(1, img.width / img.height);    // display px of the long side
    const fit = fitImage(img, long * 2.6, 0.18), k = fit.h / disp;                     // texture px per display px
    return { tex: texture(fit.c), shadow: texture(silhouette(fit.c, 4 * k)), aspect: fit.c.width / fit.c.height, hk: fit.c.height / fit.h };
  })());
  return ART.get(key);
}
// '?' / '!' glyph sprites: Montserrat Black, yellow #FFD343 (or red), hard shadow #4E412A, thin light edge
export async function symbolArt(ctx, ch, S, red = false) {
  const key = `sym${ch}${red}${S}`;
  if (!ART.has(key)) ART.set(key, (async () => {
    await ensureFont(ctx);
    const c = canvas(S * 1.1, S * 1.2), g = c.getContext('2d'), fs = S * 1.0;
    g.font = `900 ${fs}px TerraMontserratBlack, 'Montserrat', 'Arial Black', sans-serif`; g.textAlign = 'center'; g.textBaseline = 'alphabetic';
    const x = c.width / 2 - .03 * S, y = c.height * .86, d = [.045 * S / GEOM.symH, .055 * S / GEOM.symH];
    g.lineJoin = 'round';
    // hard shadow #4E412A (no blur), then a THIN WHITE EDGE (~2-2.5 px on screen) under the yellow face: the mark
    // stays readable on busy ochre relief (STYLE_BIBLE 9a "thin white edge")
    g.fillStyle = COL.symShadow; g.fillText(ch, x + d[0], y + d[1]);
    g.strokeStyle = COL.symShadow; g.lineWidth = .05 * S; g.strokeText(ch, x + d[0], y + d[1]);
    g.strokeStyle = '#ffffff'; g.lineWidth = .036 * S; g.strokeText(ch, x, y);
    g.fillStyle = red ? COL.symRed : COL.sym; g.fillText(ch, x, y);
    return { tex: texture(c), aspect: c.width / c.height };
  })());
  return ART.get(key);
}
export function sweatArt(S) {
  const key = 'sweat' + S;
  if (!ART.has(key)) { const c = canvas(S * .7, S); drop(c.getContext('2d'), c.width / 2, c.height / 2, S * .92, COL.sweat, COL.sweatEdge); ART.set(key, { tex: texture(c), aspect: c.width / c.height }); }
  return ART.get(key);
}
let FONT = null;
export function ensureFont(ctx) {
  if (!FONT) FONT = (async () => {
    try { const f = new FontFace('TerraMontserratBlack', `url(${ctx.resolve(ASSETS(ctx) + '/fonts/Montserrat-Black.ttf')})`, { weight: '900' }); await f.load(); document.fonts.add(f); }
    catch (e) { console.warn('flagchar font: ' + e); }
  })();
  return FONT;
}

// ---- poses, moods, keyframes (characters.md §1-3, measured at 30 fps) --------------------------------------------
const R_ = RATIO;
// glove centre relative to the card centre in H units (x already in H), rotation deg (cw); STYLE_BIBLE 9a
export const POSES = {
  rest: { L: [-0.59 * R_, 0.31, 0], R: [0.59 * R_, 0.26, 0] },        // USA 248.6 measured
  cheer: { L: [-0.44 * R_, -0.33, -14], R: [0.45 * R_, -0.38, 14] },   // Spain 83.2 (gloves on the top corners)
  guardTop: { L: [-0.55 * R_, -0.30, -8], R: [0.55 * R_, -0.30, 8] },
  guardBottom: { L: [-0.56 * R_, 0.42, 0], R: [0.56 * R_, 0.42, 0] },
  scratch: { R: [0.45 * R_, -0.50, -30] },
  fist: { R: [0.20 * R_, -0.05, -12] },
  jab: { R: [0.97 * R_, 0.20, 90] },
  rub: { R: [0.21 * R_, -0.16, -38] },
  guardUp: { L: [-0.14 * R_, -0.10, -10], R: [0.14 * R_, -0.10, 10] },
};
export const MOODS = {
  neutral: { gaze: 'center' },
  curious: { gaze: 'R' },
  happy: { gaze: 'up', pose: 'cheer' },
  idea: { gaze: 'UR', pose: 'cheer', sym: ['!'] },
  hmm: { gaze: 'UR', poseR: 'scratch' },
  // no bottom-edge drops by default: on the card they read as TEARS (= sad grammar, review 10-10); `beads:true` per act
  confused: { gaze: 'UR', wide: 1.07, poseR: 'scratch', wiggle: true, sweat: 'glove', sym: ['?', '?'] },
  angry: { brows: 'angry', lids: .33, lidTilt: 13, gaze: 'side' },
  annoyed: { brows: 'flat', lids: .14, lidTilt: 10, gaze: 'side', sweat: 'corner' },        // Peru 183.97
  worried: { brows: 'worried', gaze: 'down', sweat: 'corner' },
  sad: { brows: 'worried', gaze: 'down' },
  envy: { gaze: 'upTarget' },
};
export const DIRS = { center: [0, 0], up: [0, -1], down: [0, 1], L: [-1, 0], R: [1, 0], UR: [.72, -.7], UL: [-.72, -.7],
  DR: [.75, .66], DL: [-.75, .66], side: [.92, .38] };
// drop-in, measured on Spain 82.62-82.92 (strip dev/chars/cmp_drop.jpg): the ghost fades in over 4 frames while
// it sinks (yellow band 538 -> 553 -> 578 -> 598 px), lands on f5, squash f6 (1.11,.84) f7 (1.08,.90) f8 (1.02,.98)
// f9 1 — STYLE_BIBLE 9c's 3-frame table is the fast Bolivia variant (enter 'drop_fast')
export const DROP = [[0, -60, .25, 1.12, 1.12], [1, -58, .45, 1.09, 1.09], [2, -54, .65, 1.06, 1.06], [3, -45, .85, 1.03, 1.03],
  [4, -20, 1, 1, 1], [5, 0, 1, 1, 1], [6, 0, 1, 1.11, .84], [7, 0, 1, 1.08, .90], [8, 0, 1, 1.02, .98], [9, 0, 1, 1, 1]];
export const DROP_FAST = [[0, -50, .35, 1.05, 1.05], [1, -35, .7, 1.02, 1.02], [2, -15, 1, 1, 1], [3, 0, 1, 1, 1],
  [4, 0, 1, 1.11, .84], [5, 0, 1, 1.08, .90], [6, 0, 1, 1.02, .98], [7, 0, 1, 1, 1]];
export const BLINK = [[0, 1], [1, .6], [2, .15], [3, .6], [4, 1]];
export const SYMPOP = [[0, 0], [1, .62], [2, 1.15], [3, 1]];
// '?' marks sit AT THE HEAD's top-right corner (review 10-10: the ref's far-flung marks, 1.1-1.9 W away at 12.43-12.70,
// read as part of the slam headline / got lost on busy relief in our frames). #1 pops right of the scratching glove,
// touching the card's top-right corner, and rises a little while it grows; #2 (smaller, opposite tilt) 0.14-0.16 s later
// just right-below it (+1.12W, -0.44H); then both drift up 5 px/s. [from x,y] -> [to x,y] in W/H units (centre of the glyph), rot, scale
export const SYMPOS = { '?': [[[0.75, -0.70], [0.78, -0.84], 14, 1], [[1.12, -0.44], [1.15, -0.56], -12, .8]],
  '!': [[[0.62, -0.72], [0.66, -0.90], 10, 1]] };

const kf = (tab, f) => {
  if (f <= tab[0][0]) return tab[0].slice(1);
  for (let i = 1; i < tab.length; i++) if (f <= tab[i][0]) { const a = tab[i - 1], b = tab[i], p = (f - a[0]) / (b[0] - a[0]); return a.slice(1).map((v, j) => v + (b[j + 1] - v) * p); }
  return tab[tab.length - 1].slice(1);
};
const sg = (t, a, b) => !(t >= a) ? 0 : t >= b ? 1 : (t - a) / Math.max(1e-6, b - a);      // safe for a = Infinity
const eo3 = x => 1 - Math.pow(1 - x, 3), eio = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
const F = 1 / FPS;

// ---- the per-character timeline: built once from the beat, evaluated purely in t ---------------------------------
// beat: {t, enter:'drop'|'pop'|'none', mood, tilt, guard:'rest'|'top'|'bottom', gloves, blinks, acts:[{t, mood, gaze,
//        do, n, target, symbols, sweat, tears, mouth, deg, dur, dx, dy}], exit}
export function buildTimeline(beat, rnd, tExit) {
  const t0 = beat.t, acts = (beat.acts || []).slice().sort((a, b) => a.t - b.t);
  const land = t0 + (beat.enter === 'drop' || !beat.enter ? 9 * F : beat.enter === 'drop_fast' ? 7 * F : beat.enter === 'pop' ? 4 * F : 0);
  const base = beat.guard === 'top' ? 'guardTop' : beat.guard === 'bottom' ? 'guardBottom' : 'rest';
  const T = { t0, land, tExit, base, moods: [{ t: t0, m: beat.mood || 'neutral', a: {} }], gaze: [], pose: { L: [], R: [] },
    tilt: [], fx: [], sym: [], sweat: [], tears: null, mouth: [{ t: t0, v: beat.mouth || null }], blinks: [] };
  const P = (name, side) => (POSES[name] && POSES[name][side]) || null;
  const setPose = (t, side, p, dur = 3 * F) => { if (p) T.pose[side].push({ t, p, dur }); };
  setPose(t0, 'L', P(base, 'L'), 0); setPose(t0, 'R', P(base, 'R'), 0);
  if (beat.tilt) T.tilt.push({ t: land, deg: beat.tilt, dur: 3 * F });
  const moodPose = (t, m) => {
    const M = MOODS[m] || {};
    setPose(t, 'L', M.pose ? P(M.pose, 'L') : P(base, 'L'));
    setPose(t, 'R', M.pose ? P(M.pose, 'R') : M.poseR ? P(M.poseR, 'R') : P(base, 'R'), M.poseR === 'scratch' ? 4 * F : 3 * F);
  };
  let curMood = beat.mood || 'neutral';
  if (beat.mood) moodPose(t0, beat.mood);
  const addMoodExtras = (t, m, a, until) => {
    const M = MOODS[m] || {};
    const syms = a.symbols ?? M.sym;
    if (syms) syms.forEach((ch, i) => T.sym.push({ t: t + (a.sym_delay ?? .1) + i * (a.sym_gap ?? .14), ch, i, until }));
    if (a.sweat ?? M.sweat) T.sweat.push({ t: t + (a.sweat_delay ?? .12), where: typeof a.sweat === 'string' ? a.sweat : M.sweat || 'corner', until });
    if (M.wiggle) T.fx.push({ k: 'wiggle', t: t + 4 * F, t1: until });
    if (a.beads ?? M.beads) T.fx.push({ k: 'beads', t: t + .2, t1: until });
  };
  const moodActs = [{ t: t0, mood: curMood }].concat(acts.filter(a => a.mood));
  const nextMoodT = t => { const n = moodActs.find(a => a.t > t + 1e-6); return n ? n.t : tExit; };
  if (beat.mood) addMoodExtras(t0, beat.mood, beat, nextMoodT(t0));
  for (const a of acts) {
    if (a.mood) {
      curMood = a.mood; T.moods.push({ t: a.t, m: a.mood, a }); moodPose(a.t, a.mood); addMoodExtras(a.t, a.mood, a, nextMoodT(a.t));
      T.gaze.push({ t: a.t, g: a.gaze ?? (MOODS[a.mood] || {}).gaze ?? 'center', target: a.target ?? a.lookAt ?? beat.target });
    } else if (a.gaze != null) T.gaze.push({ t: a.t, g: a.gaze, target: a.target ?? a.lookAt ?? beat.target });
    if (a.symbols && !a.mood) a.symbols.forEach((ch, i) => T.sym.push({ t: a.t + i * (a.sym_gap ?? .14), ch, i, until: nextMoodT(a.t) }));
    if (a.sweat && !a.mood) T.sweat.push({ t: a.t, where: typeof a.sweat === 'string' ? a.sweat : 'corner', until: nextMoodT(a.t) });
    if (a.tears) T.tears = T.tears ?? a.t;
    if (a.mouth !== undefined) T.mouth.push({ t: a.t, v: a.mouth });
    if (a.do) addAction(T, a, curMood, setPose, P, base, beat);
  }
  T.moods.sort((a, b) => a.t - b.t);
  // pupil darts in the first ~1 s after landing (every 0.15-0.3 s), until the first explicit gaze
  const firstGaze = T.gaze.length ? T.gaze[0].t : Infinity, darts = [[.72, -.7], [-.75, .62], [.78, .6], [-.8, -.4], [.9, .1], [0, 0]];
  if (beat.darts !== false) { let t = land + .05 + rnd() * .1, i = Math.floor(rnd() * 3); while (t < Math.min(land + 1.0, firstGaze - .1)) { T.gaze.push({ t, g: darts[i++ % darts.length], dart: true }); t += .15 + rnd() * .15; } }
  T.gaze.push({ t: t0 - 1, g: beat.gaze ?? (MOODS[beat.mood] || {}).gaze ?? 'center', target: beat.target });
  T.gaze.sort((a, b) => a.t - b.t); T.pose.L.sort((a, b) => a.t - b.t); T.pose.R.sort((a, b) => a.t - b.t); T.tilt.sort((a, b) => a.t - b.t);
  // deterministic blinks: rare (<= 1 per 4-6 s), never during the entry
  const tEnd = Math.min(tExit, beat._end ?? 3600);
  if (beat.blinks !== false) for (let t = land + 2.2 + rnd() * 2.0; t < tEnd - .2; t += 4 + rnd() * 2) T.blinks.push(t);
  for (const a of acts) if (a.do === 'blink') T.blinks.push(a.t);
  return T;
}
function addAction(T, a, mood, setPose, P, base, beat) {
  const t = a.t, M = MOODS[mood] || {};
  const restore = (tt, dur = 3 * F) => {
    setPose(tt, 'L', M.pose ? P(M.pose, 'L') : P(base, 'L'), dur);
    setPose(tt, 'R', M.pose ? P(M.pose, 'R') : M.poseR ? P(M.poseR, 'R') : P(base, 'R'), dur);
  };
  const moodGaze = tt => T.gaze.push({ t: tt, g: M.gaze ?? 'center', target: beat.target });
  switch (a.do) {
    case 'cheer': case 'hop': {                // gloves above the top corners in 3 f, then sine hops (0.37 s period)
      const n = a.n ?? 2, per = a.period ?? .37, h0 = a.do === 'cheer' ? t + 3 * F : t, end = h0 + n * per;
      T.fx.push({ k: 'hop', t: h0, t1: end, per, amp: 12.5 * (a.amp ?? 1) });
      if (a.do === 'cheer') { setPose(t, 'L', P('cheer', 'L')); setPose(t, 'R', P('cheer', 'R')); T.gaze.push({ t, g: a.gaze ?? 'up', target: a.target }); }
      if (a.do === 'cheer' && !a.hold && mood !== 'happy') { restore(end + .05, 2 * F); moodGaze(end + .05); }
      break;
    }
    case 'jab': {                              // un-tilt + stretch 3 f, R glove out 6 f, hold 9 f, back 6 f into the face
      T.tilt.push({ t, deg: 0, dur: 3 * F }); T.fx.push({ k: 'jab', t });
      T.fx.push({ k: 'guardL', t, t1: t + 21 * F });
      setPose(t, 'R', P('jab', 'R'), 6 * F); setPose(t + 15 * F, 'R', P('fist', 'R'), 6 * F);
      if (a.hold !== true) restore(t + 21 * F + (a.hold ?? .7), 4 * F);
      break;
    }
    case 'punch': {                            // one glove detaches, flies ~1 card width in 3 f, hangs 0.4 s, returns
      T.fx.push({ k: 'punch', t, t1: t + 3 * F + (a.hang ?? .4), target: a.target, side: a.side || 'R', dx: a.dx ?? 1.5 * RATIO, dy: a.dy ?? -.1 });
      break;
    }
    case 'shake': {                            // raised glove in front of the face, ±9 px at 5 Hz, 2-3 cycles
      const n = a.n ?? 2.5; setPose(t, 'R', P('fist', 'R'));
      T.fx.push({ k: 'shake', t: t + 3 * F, t1: t + 3 * F + n / 5 }); if (a.hold !== true) restore(t + 3 * F + n / 5 + (a.hold ?? .25));
      break;
    }
    case 'scratch': {                          // R glove to the top-right corner in 4 f + ±5° wiggle
      setPose(t, 'R', P('scratch', 'R'), 4 * F); const t1 = t + (a.dur ?? 1.0);
      T.fx.push({ k: 'wiggle', t: t + 4 * F, t1 }); if (a.hold !== true) restore(t1);
      break;
    }
    case 'rub': case 'cry': {                  // one glove rubs an eye in small circles, then 2 tears stay
      setPose(t, 'R', P('rub', 'R')); T.fx.push({ k: 'rub', t: t + 3 * F, t1: t + (a.dur ?? .75) });
      T.tears = T.tears ?? (t + (a.dur ?? .75) - .15); restore(t + (a.dur ?? .75), 4 * F);
      break;
    }
    case 'rock': T.fx.push({ k: 'rock', t, t1: t + (a.dur ?? 1.5), deg: a.deg ?? -10 }); break;
    case 'bounce': T.fx.push({ k: 'bounce', t, t1: t + (a.dur ?? .9), dx: a.dx ?? 0 }); break;
    case 'tilt': T.tilt.push({ t, deg: a.deg ?? -16, dur: (a.frames ?? 3) * F }); break;
    case 'guardup': {                          // flinch: both gloves jump in front of the face in 1 f and rise 60 px
      setPose(t, 'L', P('guardUp', 'L'), F); setPose(t, 'R', P('guardUp', 'R'), F);
      T.fx.push({ k: 'rise', t, t1: t + (a.dur ?? .6), amp: 60 }); restore(t + (a.dur ?? .6), 4 * F); break;
    }
    case 'uppercut': T.fx.push({ k: 'uppercut', t, t1: t + .83 }); break;
    case 'launch': {                           // knocked off: parabola dx 280, peak -180 px, 19 f, spin +255°, worried
      const fr = a.frames ?? 19;
      T.fx.push({ k: 'launch', t, t1: t + fr * F, dx: a.dx ?? 280, dy: a.dy ?? 0, peak: a.peak ?? 180, spin: a.spin ?? 255 });
      T.moods.push({ t: t + fr * F, m: 'worried', a: {} }); T.gaze.push({ t: t + fr * F, g: 'down' });
      break;
    }
    case 'wiggle': T.fx.push({ k: 'wiggle', t, t1: t + (a.dur ?? .8) }); break;
  }
}

// ---- evaluation at t (pure). env: {k (px scale = card H / 98), dirTo(target, side) -> [x,y] unit | null,
//      toLocal(target) -> [x,y] in H units relative to the card centre | null}
const lastIdx = (arr, t) => { let k = -1; for (let i = 0; i < arr.length; i++) if (arr[i].t <= t + 1e-9) k = i; return k; };
const lerp2 = (a, b, p) => a.map((v, i) => v + (b[i] - v) * p);
function trackAt(keys, t) {
  const i = lastIdx(keys, t); if (i < 0) return null;
  const to = keys[i].p, from = i > 0 ? keys[i - 1].p : to;
  return lerp2(from, to, eo3(sg(t, keys[i].t, keys[i].t + (keys[i].dur || 1e-6))));
}
export function evalTimeline(T, t, env) {
  const k = env.k, f = (t - T.t0) * FPS + 1e-4;
  const B = { dx: 0, dy: 0, sx: 1, sy: 1, rot: 0, alpha: 1 };
  const enter = env.enter || 'drop';
  if (enter === 'drop' || enter === 'drop_fast') { const [y, a, sx, sy] = kf(enter === 'drop' ? DROP : DROP_FAST, f); B.dy += y * k; B.alpha = a; B.sx = sx; B.sy = sy; }
  else if (enter === 'pop') { const [s, a] = kf([[0, .58, .4], [1, .88, 1], [2, 1.07, 1], [3, 1.02, 1], [4, 1, 1]], f); B.sx = B.sy = s; B.alpha = a; }
  const ti = lastIdx(T.tilt, t);
  if (ti >= 0) { const K = T.tilt[ti], from = ti > 0 ? T.tilt[ti - 1].deg : 0; B.rot += from + (K.deg - from) * eo3(sg(t, K.t, K.t + K.dur)); }
  const G = { L: trackAt(T.pose.L, t) || [0, 0, 0], R: trackAt(T.pose.R, t) || [0, 0, 0] };
  const gl = { L: [0, 0, 0], R: [0, 0, 0] };              // additive glove offsets (px for x/y, deg)
  let beads = 0;
  for (const X of T.fx) {
    if (t < X.t) continue;
    const u = t - X.t, on = t <= (X.t1 ?? Infinity);
    switch (X.k) {
      case 'hop': if (on) B.dy -= X.amp * k * (1 - Math.cos(2 * Math.PI * u / X.per)); break;
      case 'bounce': if (on) B.dy += 9.5 * k * Math.sin(2 * Math.PI * u / .23); B.dx += X.dx * k * eo3(sg(u, 0, .8)); break;
      case 'rock': if (on) B.rot += X.deg * Math.sin(Math.PI * eio(sg(t, X.t, X.t1))); break;
      case 'jab': { const ff = u * FPS; if (ff < 6) { const p = ff < 3 ? ff / 3 : 1 - (ff - 3) / 3; B.sx *= 1 + .17 * p; B.sy *= 1 - .1 * p; } break; }
      case 'guardL': gl.L[1] -= 30 * k * eo3(sg(u, 0, 3 * F)) * (1 - sg(t, X.t1, X.t1 + 4 * F)); break;
      case 'shake': if (on) gl.R[1] += 9 * k * Math.sin(2 * Math.PI * 5 * u); break;
      case 'wiggle': if (on) gl.R[2] += 5 * Math.sin(2 * Math.PI * 4 * u); break;
      case 'rub': if (on) { const r = .05 * RATIO * env.H, a = 2 * Math.PI * 3 * u; gl.R[0] += r * Math.cos(a); gl.R[1] += r * Math.sin(a); } break;
      case 'rise': { const p = eo3(sg(u, 0, 6 * F)) * (1 - sg(t, X.t1, X.t1 + 4 * F)); gl.L[1] -= X.amp * k * p; gl.R[1] -= X.amp * k * p; break; }
      case 'uppercut': { const p = u < .17 ? eo3(u / .17) : u < .62 ? 1 : 1 - Math.pow(sg(u, .62, .85), 2); gl.R[1] -= 70 * k * p; break; }
      case 'beads': beads = Math.max(beads, sg(u, 0, 2 * F) * (1 - sg(t, X.t1, X.t1 + 3 * F))); break;
      case 'punch': {
        const p = eo3(sg(u, 0, 3 * F)) * (1 - eo3(sg(t, X.t1, X.t1 + 4 * F))), side = X.side;
        const tgt = X.target && env.toLocal ? env.toLocal(X.target) : null, cur = G[side];
        const to = tgt ? [tgt[0] - .3 * RATIO * Math.sign(tgt[0] || 1), tgt[1]] : [cur[0] + X.dx, cur[1] + X.dy];
        G[side] = [cur[0] + (to[0] - cur[0]) * p, cur[1] + (to[1] - cur[1]) * p, cur[2] + (side === 'R' ? 90 : -90) * p]; break;
      }
      case 'launch': {
        const p = sg(t, X.t, X.t1); B.dx += X.dx * k * p; B.dy += (-X.peak * 4 * p * (1 - p) + X.dy * p) * k;
        if (on) B.rot += 360 * (1 - (1 - p) * (1 - p)); break;
      }
    }
  }
  B.alpha *= 1 - sg(t, T.tExit, T.tExit + 4 * F);
  // face
  const mi = lastIdx(T.moods, t), mood = T.moods[Math.max(0, mi)].m, M = MOODS[mood] || {};
  const prevM = mi > 0 ? (MOODS[T.moods[mi - 1].m] || {}) : M, mt = T.moods[Math.max(0, mi)].t;
  const browType = T.moods[Math.max(0, mi)].a.brows ?? M.brows ?? null;
  let bs = mt; for (let j = mi - 1; j >= 0; j--) { const bt = T.moods[j].a.brows ?? (MOODS[T.moods[j].m] || {}).brows ?? null; if (bt !== browType) break; bs = T.moods[j].t; }
  const lp = sg(t, mt, mt + 3 * F);
  const face = { brows: { type: browType, grow: sg(t, bs, bs + 4 * F) }, lids: lerp(prevM.lids || 0, M.lids || 0, lp),
    lidTilt: lerp(prevM.lidTilt || 0, M.lidTilt || 0, lp), wide: lerp(prevM.wide || 1, M.wide || 1, lp), blink: 1, beads,
    tears: T.tears != null ? sg(t, T.tears, T.tears + 2 * F) : 0, mouth: T.mouth[Math.max(0, lastIdx(T.mouth, t))].v };
  for (const b of T.blinks) if (t >= b && t <= b + 4 * F) face.blink = kf(BLINK, (t - b) * FPS)[0];
  const gi = lastIdx(T.gaze, t);
  face.gaze = [-1, 1].map(side => {
    if (gi < 0) return [0, 0];
    const cur = gazeDir(T.gaze[gi], side, env), prev = gi > 0 ? gazeDir(T.gaze[gi - 1], side, env) : cur;
    return lerp2(prev, cur, eo3(sg(t, T.gaze[gi].t, T.gaze[gi].t + 2 * F)));
  });
  // symbols + sweat
  const syms = [];
  for (const s of T.sym) {
    if (t < s.t || t > s.until + 3 * F + (T.tExit < s.until ? 0 : 0)) continue;
    const u = t - s.t, P = (SYMPOS[s.ch] || SYMPOS['!'])[Math.min(s.i, (SYMPOS[s.ch] || SYMPOS['!']).length - 1)];
    const p = eo3(sg(u, 0, 6 * F)), pos = lerp2(P[0], P[1], p);
    syms.push({ ch: s.ch, x: pos[0] * RATIO, y: pos[1] - u * 5 / (env.H || 98), s: kf(SYMPOP, u * FPS)[0] * P[3], rot: P[2] + 10 * (1 - p),
      a: (1 - sg(t, s.until, s.until + 3 * F)) * (1 - sg(t, T.tExit, T.tExit + 4 * F)) });
  }
  let sweat = null;
  for (const s of T.sweat) {
    if (t < s.t || t > s.until + 2 * F) continue;
    const u = t - s.t, pos = s.where === 'glove' ? [G.R[0] + .13 * RATIO, G.R[1] + .12] : [.55 * RATIO, -.55];
    sweat = { x: pos[0], y: pos[1], s: kf([[0, 0], [1, 1.12], [2, 1]], u * FPS)[0], a: 1 - sg(t, s.until, s.until + 2 * F) };
  }
  return { body: B, gloves: { L: G.L, R: G.R, add: gl }, face, syms, sweat, mood };
}
const lerp = (a, b, p) => a + (b - a) * p;
function gazeDir(K, side, env) {
  const g = K.g;
  if (g && typeof g === 'object' && !Array.isArray(g) && (g.lookAt || g.at || g.lon != null || g.id)) {
    const d = env.dirTo(g.lookAt || g.at || g, side); return d || [0, 0];
  }
  if (g === 'upTarget' || g === 'side') {
    const d = K.target ? env.dirTo(K.target, side) : null;
    if (g === 'side') return d ? [d[0] * .95, Math.max(-.3, d[1]) * .95 + .2] : DIRS.side;
    if (!d) return [0, -1];
    const v = [d[0] * .65, -0.95 + Math.min(0, d[1]) * .3], n = Math.hypot(v[0], v[1]); return [v[0] / n, v[1] / n];
  }
  if (Array.isArray(g)) return g;
  if (typeof g === 'number') return [Math.cos(g * Math.PI / 180), Math.sin(g * Math.PI / 180)];
  return DIRS[g] || [0, 0];
}

// ---- the renderer: card quad (face canvas, redrawn on change) + shadow, gloves + shadows, sweat, symbols ---------
export class FlagChar {
  static async create(ctx, iso2, Hmax, order, opts = {}) {
    const [flag] = await Promise.all([loadFlag(ctx, iso2), ensureFont(ctx)]);
    const c = new FlagChar(ctx, flag, Hmax, order, opts);
    if (opts.gloves !== false) c.glove = await gloveArt(ctx, Hmax);
    c.qm = await symbolArt(ctx, '?', c.S); c.ex = await symbolArt(ctx, '!', c.S); c.exr = await symbolArt(ctx, '!', c.S, true);
    c.sw = sweatArt(Math.round(c.S * .5));
    c.build();
    return c;
  }
  constructor(ctx, flag, Hmax, order, opts) {
    this.ctx = ctx; this.flag = flag; this.order = order; this.opts = opts;
    this.S = Math.max(64, Math.ceil(Hmax * 1.6));          // texture px per card H (crisp up to 1.6x Hmax)
    this.L = cardLayout(this.S); this.light = edgeLum(flag) > .8;
    this.base = canvas(this.L.w, this.L.h); drawCard(this.base.getContext('2d'), this.L, flag, { light: this.light });
    this.face = canvas(this.L.w, this.L.h); this.key = null;
  }
  build() {
    const ctx = this.ctx, o = this.order, L = this.L;
    const sh = canvas(L.w, L.h), g = sh.getContext('2d');
    rr(g, L.cx - RATIO * L.S / 2, L.cy - L.S / 2, RATIO * L.S, L.S, GEOM.r * L.S); g.fillStyle = '#fff'; g.fill();
    this.texFace = texture(this.face);
    this.qShadow = new Quad(ctx, texture(silhouette(sh, .11 * L.S * .5)), o - 0.0004, { solid: '#000000' });
    this.qCard = new Quad(ctx, this.texFace, o);
    if (this.glove) {
      this.qGS = ['L', 'R'].map(s => new Quad(ctx, this.glove.shadow, o + 0.0001, { solid: '#000000', flipX: s === 'L' }));
      this.qG = ['L', 'R'].map(s => new Quad(ctx, this.glove.tex, o + 0.0002, { flipX: s === 'L' }));
    }
    this.qSweat = new Quad(ctx, this.sw.tex, o + 0.0003);
    this.qSym = [0, 1, 2].map(() => new Quad(ctx, this.qm.tex, o + 0.0004));
  }
  redraw(face) {
    const k = faceKey(face); if (k === this.key) return;
    this.key = k; const g = this.face.getContext('2d');
    g.clearRect(0, 0, this.L.w, this.L.h); g.drawImage(this.base, 0, 0); drawFace(g, this.L, face);
    this.texFace.needsUpdate = true;
  }
  // x, y = card centre at rest (screen px), Hpx = card height px, st = evalTimeline(...)
  draw(x, y, Hpx, st) {
    const B = st.body, L = this.L, sc = Hpx / L.S, a = B.alpha;
    if (!(a > 0.003)) { this.hide(); return; }
    this.redraw(st.face);
    const piv = [0.5, (L.cy + L.S / 2) / L.h], bx = x + B.dx, by = y + Hpx / 2 + B.dy;
    const card = { x: bx, y: by, w: L.w * sc * B.sx, h: L.h * sc * B.sy, pivot: piv, rot: B.rot, alpha: a };
    this.qCard.place(card);
    this.qShadow.place(Object.assign({}, card, { x: bx + .03 * Hpx, y: by + .065 * Hpx, alpha: a * .35 }));
    const cx = x + B.dx, cy = y + B.dy;                       // gloves translate with the card, never rotate/squash
    if (this.qG) ['L', 'R'].forEach((s, i) => {
      if (this.opts.gloves === false) { this.qG[i].hide(); this.qGS[i].hide(); return; }
      const p = st.gloves[s], ad = st.gloves.add[s], h = GEOM.gloveH * Hpx * this.glove.hk, w = h * this.glove.aspect * GEOM.gloveSX;
      const o = { x: cx + p[0] * Hpx + ad[0], y: cy + p[1] * Hpx + ad[1], w, h, rot: p[2] + ad[2], alpha: a };
      this.qG[i].place(o); this.qGS[i].place(Object.assign({}, o, { x: o.x + .025 * Hpx, y: o.y + .045 * Hpx, alpha: a * .35 }));
    });
    if (st.sweat && st.sweat.s > 0.01) {
      const h = GEOM.sweatH * Hpx / .92 * st.sweat.s;
      this.qSweat.place({ x: cx + st.sweat.x * Hpx, y: cy + st.sweat.y * Hpx, w: h * this.sw.aspect, h, alpha: a * st.sweat.a });
    } else this.qSweat.hide();
    this.qSym.forEach((q, i) => {
      const s = st.syms[i]; if (!s || s.s < 0.01) { q.hide(); return; }
      const art = s.ch === '?' ? this.qm : s.red ? this.exr : this.ex; q.setTex(art.tex);
      const h = GEOM.symH * Hpx / .72 * 1.2 * s.s;
      q.place({ x: cx + s.x * Hpx, y: cy + s.y * Hpx, w: h * art.aspect, h, rot: s.rot, alpha: s.a });
    });
  }
  hide() { [this.qCard, this.qShadow, this.qSweat, ...(this.qG || []), ...(this.qGS || []), ...this.qSym].forEach(q => q.hide()); }
  dispose() { [this.qCard, this.qShadow, this.qSweat, ...(this.qG || []), ...(this.qGS || []), ...this.qSym].forEach(q => q.dispose()); }
}
