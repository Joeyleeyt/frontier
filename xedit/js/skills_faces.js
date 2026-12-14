// xedit/js/skills_faces.js — XFACES: living photos, face masks and the photo-card fan. Learned 2026-10-15 from two
// thevfxcobra references:
//   r12 2105762367703269806 — the end of the "rise & fall" cold open: the cut-out people are a LIVING PHOTO (heads tilt,
//        smiles open, blinks), in front of a defocused aisle tinted red with crash arrows behind them; the sad-clown
//        verdict paints on top → bottom per face and then moves WITH the faces; glint; fade.
//   r15 2098548931005129044 — "3 photos fly out": three square cards (blue / yellow / pink, a cut-out portrait on each,
//        neon glow in the card colour, white rim) rise from BEHIND the subject and fan out while she sinks out of the
//        frame and the camera tilts up; they settle, drift, and a whip-pan carries them out.
// Study: ~/frontier_refs/xfaces/study (+ r15/STUDY.md). The living clip itself (AI image-to-video → key → face masks →
// WebM with alpha) is made in Python: xedit/faces.py (+ faces_worker.py in the MediaPipe venv); the skills here place
// and move it. Every frame is a pure function of t.
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, U = XC.U;
const fin = U.fin, mix = U.mix, cl = U.cl;
const DEG = Math.PI / 180;
const BEFORE = new Set(Object.keys(SK));
const MINE = new Set();
const W = 1920, H = 1080;
const mkc = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const cx2 = c => { const x = c.getContext('2d'); x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; return x; };
const outExp = x => x >= 1 ? 1 : 1 - Math.pow(2, -10 * cl(x));
function dense(t0, t1, f, fps = 60) {
  const n = Math.max(1, Math.ceil((t1 - t0) * fps)), out = [];
  for (let i = 0; i <= n; i++) { const t = t0 + (t1 - t0) * i / n; out.push([+t.toFixed(4), f(t), 'linear']); }
  return out;
}
// damped spring from 0 to 1 (overshoot set by zeta), time in s
const spring = (x, w = 12.5, z = 0.45) => { if (x <= 0) return 0; const wd = w * Math.sqrt(1 - z * z);
  return 1 - Math.exp(-z * w * x) * (Math.cos(wd * x) + (z * w / wd) * Math.sin(wd * x)); };

// ── core patch: video layers ─────────────────────────────────────────────────────────────────────────────────────
// core 1.0 never draws a `video` layer (drawImageLayer returns while the layer has no texture; prep() gives videos only
// an element). Until the core draws them itself (request in CORE_REQUESTS.md), each one gets a stub texture once its
// element exists. E.find reads the live layer list, so the E of the build is kept.
let EREF = null;
function videoStub() {
  if (!EREF) return;
  for (const L of EREF.find(null, undefined, 'video')) if (!L._tex && L._vel) L._tex = { bw: L._vel.videoWidth || 1, bh: L._vel.videoHeight || 1, stub: true };
}
if (XC.HOOK) XC.HOOK.pre.push(videoStub);

// ── 1. the living subject (a WebM with alpha from xedit/faces.py) ────────────────────────────────────────────────
SK.living_subject = {
  family: 'person', dur: 7.5, inputs: ['S.videos[video]: the living clip (faces.living_clip → webm, crop in plate px)'],
  doc: 'A LIVING PHOTO of the subject (AI image-to-video of the cut-out: breathing, blinks, smile, small head tilts; face masks such as the clown verdict and a glint already baked in, tracked to the moving faces) rises a short way while fading in, in front of whatever plate is behind it; it lands exactly where the plate it was made on put it (crop box in 1920×1080 plate px).',
  params: { video: 'live', crop: [560, 60, 1360, 1080], plate: [1920, 1080], z: 1, order: 0.6, rise_h: 0.08, tau: 0.12, fade: 0.3, until: null, vt0: 0, rate: 1, scale: 1, dx: 0, dy: 0, shadow: 0 },
  example: { skill: 'living_subject', t: 14.6, video: 'holmes_live', crop: [560, 60, 1360, 1080] },
  expand(n, E) {
    EREF = E;
    const t = n.t, out = n.until != null ? +n.until : t + n.dur, [x0, y0, x1, y1] = n.crop, pw = n.plate[0], ph = n.plate[1];
    const kx = W / pw, ky = H / ph, w = (x1 - x0) * kx * n.scale, h = (y1 - y0) * ky * n.scale;
    const cxp = ((x0 + x1) / 2) * kx, cyp = ((y0 + y1) / 2) * ky;
    const L = { id: n.id, kind: 'video', src: n.video, w, h, at: [(W / 2 + (cxp - W / 2) * n.scale + n.dx) / W, (H / 2 + (cyp - H / 2) * n.scale + n.dy) / H], at_t: t,
      z: n.z, order: n.order, in: t, out, fade_in: n.fade, vt0: n.vt0, rate: n.rate, dof: false, tags: ['subject', 'living'],
      keys: n.rise_h ? { dy: dense(t, t + 1.0, tt => n.rise_h * H * Math.exp(-(tt - t) / n.tau)) } : undefined };
    return { layers: [L], sfx: [{ t: t - 0.02, sound: 'riser', db: -18, dur: 0.4 }, { t: t + 0.12, sound: 'pop', db: -16 }] };
  },
};

// ── 2. light behind the subject (the red back-glow of r12, the colour wash behind people) ─────────────────────────
GEN.faces_radial = (p, pw, ph) => {
  // an elliptical glow that fades to 0 before every edge of its canvas (no visible box edge)
  const c = mkc(pw, ph), x = cx2(c), q = U.rgb(p.color || '#FF2448'), r = Math.min(pw, ph) / 2;
  x.save(); x.translate(pw / 2, ph / 2); x.scale(pw / (2 * r), ph / (2 * r));
  const g = x.createRadialGradient(0, 0, 0, 0, 0, r * 0.98);
  g.addColorStop(0, `rgba(${q[0]},${q[1]},${q[2]},1)`); g.addColorStop(0.35, `rgba(${q[0]},${q[1]},${q[2]},0.55)`);
  g.addColorStop(0.7, `rgba(${q[0]},${q[1]},${q[2]},0.16)`); g.addColorStop(1, `rgba(${q[0]},${q[1]},${q[2]},0)`);
  x.fillStyle = g; x.fillRect(-r, -r, 2 * r, 2 * r); x.restore(); return c;
};
SK.backlight_glow = {
  family: 'frame', dur: 6, inputs: [],
  doc: 'A big soft coloured light right behind the subject (between plate and subject, screen blend): the red glow behind the people in r12 that makes the cut-outs sit in the scene; fades in with the backdrop, breathes slowly.',
  params: { color: '#FF2448', at: [0.5, 0.42], size: [1.25, 1.1], alpha: 0.55, fade: 0.6, blend: 'screen', order: 0.3, until: null, breathe: 0.06 },
  example: { skill: 'backlight_glow', t: 15.0, color: '#FF2448' },
  expand(n, E) {
    const t = n.t, out = n.until != null ? +n.until : t + n.dur;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'faces_radial', color: n.color, cx: 0.5, cy: 0.5, r: 0.5, space: 'screen', w: W * n.size[0], h: H * n.size[1], at: n.at,
      z: 0.999, order: n.order, blend: n.blend, op: n.alpha, in: t, out, fade_in: n.fade, dof: false, tags: ['fx', 'light'],
      keys: n.breathe ? { op: dense(t + n.fade, out, tt => n.alpha * (1 + n.breathe * Math.sin((tt - t) * 2 * Math.PI * 0.35)), 15) } : undefined }], sfx: [] };
  },
};

// ── 3. the photo-card fan (r15 "3 photos fly out") ────────────────────────────────────────────────────────────────
// one card = one baked texture: neon glow in the card colour, drop shadow, rounded square with a diagonal gradient,
// the cut-out portrait standing on the card's bottom edge (clipped to the card, the head may break the top edge),
// a thin pale rim with a brighter top-left highlight.
const _imgs = {};
function imgEl(id) {
  if (_imgs[id] !== undefined) return _imgs[id];
  const src = (S.images || {})[id]; if (!src) return (_imgs[id] = null);
  const im = new Image(); im.src = src; _imgs[id] = im; return im;
}
function loadCardImages(ids) {
  return Promise.all(ids.map(id => new Promise(res => { const im = imgEl(id); if (!im) return res();
    if (im.complete && im.naturalWidth) return res(); im.onload = () => (im.decode ? im.decode() : Promise.resolve()).then(res, res); im.onerror = () => res(); })));
}
function rrect(x, X, Y, w, h, r) { x.beginPath(); x.moveTo(X + r, Y); x.lineTo(X + w - r, Y); x.quadraticCurveTo(X + w, Y, X + w, Y + r); x.lineTo(X + w, Y + h - r);
  x.quadraticCurveTo(X + w, Y + h, X + w - r, Y + h); x.lineTo(X + r, Y + h); x.quadraticCurveTo(X, Y + h, X, Y + h - r); x.lineTo(X, Y + r); x.quadraticCurveTo(X, Y, X + r, Y); x.closePath(); }
GEN.faces_card = (p, pw, ph) => {
  // texture = card (p.cw × p.ch world px) + padding for the glow on every side; p.pad in world px
  const c = mkc(pw, ph), x = cx2(c), k = pw / p.w, pad = p.pad * k, cw = p.cw * k, ch = p.ch * k, r = fin(p.radius, 0.06) * cw;
  const col = U.rgb(p.color), lite = U.mixCol ? U.mixCol(p.color, '#FFFFFF', 0.28) : p.color, dark = U.mixCol ? U.mixCol(p.color, '#000000', 0.22) : p.color;
  // glow (two passes: wide soft + tight bright)
  x.save(); x.shadowColor = `rgba(${col[0]},${col[1]},${col[2]},0.95)`; x.shadowBlur = fin(p.glow_px, 46) * k; x.fillStyle = `rgba(${col[0]},${col[1]},${col[2]},1)`;
  rrect(x, pad, pad, cw, ch, r); x.fill(); x.shadowBlur = fin(p.glow_px, 46) * k * 0.35; x.fill(); x.restore();
  // body: diagonal gradient + soft inner vignette
  let g;
  if (p.color2) { g = x.createLinearGradient(pad, pad, pad + cw, pad); g.addColorStop(0, p.color); g.addColorStop(1, p.color2); }   // r15: horizontal 2-stop
  else { g = x.createLinearGradient(pad, pad, pad + cw, pad + ch); g.addColorStop(0, U.colStr ? U.colStr(lite) : lite); g.addColorStop(0.55, p.color); g.addColorStop(1, U.colStr ? U.colStr(dark) : dark); }
  x.save(); rrect(x, pad, pad, cw, ch, r); x.clip(); x.fillStyle = g; x.fillRect(pad, pad, cw, ch);
  const v = x.createRadialGradient(pad + cw * 0.45, pad + ch * 0.4, cw * 0.2, pad + cw * 0.5, pad + ch * 0.5, cw * 0.85);
  v.addColorStop(0, 'rgba(255,255,255,0.10)'); v.addColorStop(1, 'rgba(0,0,0,0.22)'); x.fillStyle = v; x.fillRect(pad, pad, cw, ch);
  // portrait: stands on the bottom edge, fills fin(p.fill, 0.92) of the card height
  const im = p.portrait ? imgEl(p.portrait) : null;
  if (im && im.naturalWidth) {
    x.shadowColor = 'rgba(0,0,0,0.35)'; x.shadowBlur = 18 * k; x.shadowOffsetY = 6 * k;
    if (p.face) {
      // r15 framing (study §4.2): face height 0.52 of the card, face centre at (0.53 W, 0.47 H) → hair ~3 % under the top
      // edge, the body clipped by the bottom edge
      const [fx, fy, fw, fh] = p.face, s = fin(p.face_h, 0.52) * ch / Math.max(1, fh * im.naturalHeight);
      const ww = im.naturalWidth * s, hh = im.naturalHeight * s;
      const dx = pad + cw * fin(p.face_x, 0.53) - (fx + fw / 2) * ww, dy = pad + ch * fin(p.face_y, 0.47) - (fy + fh / 2) * hh;
      x.drawImage(im, dx, dy, ww, hh);
    } else {
      const bb = p.bbox || [0, 0, 1, 1], iw = im.naturalWidth * (bb[2] - bb[0]), ih = im.naturalHeight * (bb[3] - bb[1]);
      const hh = ch * fin(p.fill, 0.92), s = hh / ih, ww = iw * s;
      const dx = pad + cw * fin(p.px, 0.5) - ww / 2, dy = pad + ch - hh + ch * fin(p.py, 0.0);
      x.drawImage(im, im.naturalWidth * bb[0], im.naturalHeight * bb[1], iw, ih, dx, dy, ww, hh);
    }
    x.shadowColor = 'transparent';
  }
  x.restore();
  // rim: thin pale line, brighter on the top-left edges (light from the top left)
  x.save(); rrect(x, pad, pad, cw, ch, r); x.lineWidth = Math.max(1, fin(p.rim_px, 3.2) * k);
  const rg = x.createLinearGradient(pad, pad, pad + cw, pad + ch); rg.addColorStop(0, 'rgba(255,255,255,0.95)'); rg.addColorStop(0.5, 'rgba(255,255,255,0.45)'); rg.addColorStop(1, 'rgba(255,255,255,0.25)');
  x.strokeStyle = rg; x.stroke(); x.restore();
  return c;
};
// card tracks: [t_rel, x_frac, y_frac, rot_deg, scale] keys (screen fractions of the card centre at zoom 1) + a spring
const FAN_DEFAULT = [
  // left (blue): starts hidden behind the subject's right shoulder, rises and leans left
  { color: '#116AC8', color2: '#116AC8', from: [0.43, 0.86, -2, 0.55], to: [0.255, 0.50, -13, 1.0], delay: 0.0, depth: 0.95, order: 0.72 },
  // right (pink): behind her left shoulder, leans right, lands a touch higher
  { color: '#E70875', color2: '#CA004B', from: [0.57, 0.86, 3, 0.55], to: [0.735, 0.45, 16, 1.0], delay: 0.03, depth: 0.95, order: 0.73 },
  // centre (yellow): later, behind the other two
  { color: '#E19B12', color2: '#CE7E16', from: [0.50, 0.92, 0, 0.5], to: [0.49, 0.48, -1, 0.92], delay: 0.22, depth: 0.97, order: 0.70 },
];
const CURVE_R15_CARDS = {"blue":[[0.067,0.4891,0.8373,-42.42,1.035],[0.1,0.4891,0.8373,-42.42,1.035],[0.133,0.483,0.8454,-42.14,1.035],[0.167,0.4742,0.8583,-41.73,1.035],[0.2,0.4662,0.8701,-41.26,1.035],[0.234,0.4602,0.8783,-40.78,1.035],[0.267,0.4558,0.8837,-40.34,1.035],[0.3,0.4514,0.8878,-40.32,1.035],[0.334,0.4458,0.8944,-40.13,1.035],[0.367,0.4409,0.9017,-39.79,1.035],[0.4,0.4381,0.9105,-39.4,1.035],[0.434,0.4351,0.9235,-38.56,1.035],[0.467,0.4315,0.9385,-37.73,1.035],[0.5,0.4275,0.9503,-37.3,1.035],[0.534,0.4225,0.9576,-36.54,1.035],[0.567,0.4159,0.9565,-35.73,1.035],[0.601,0.4081,0.9474,-34.8,1.035],[0.634,0.3984,0.9295,-33.69,1.035],[0.667,0.3861,0.9034,-32.38,1.0322],[0.701,0.3723,0.8712,-30.93,1.029],[0.734,0.3585,0.8372,-29.45,1.0262],[0.768,0.3457,0.8055,-28.09,1.0235],[0.801,0.3346,0.7782,-26.88,1.0213],[0.834,0.3251,0.755,-25.86,1.0192],[0.868,0.3168,0.7355,-24.95,1.0171],[0.901,0.3097,0.7188,-24.16,1.0152],[0.934,0.3035,0.7044,-23.5,1.0135],[0.968,0.298,0.6918,-22.86,1.0119],[1.001,0.2931,0.6805,-22.16,1.01],[1.034,0.2886,0.6707,-21.83,1.009],[1.068,0.2845,0.6618,-21.36,1.0077],[1.101,0.2808,0.6537,-20.94,1.0065],[1.135,0.2773,0.6463,-20.55,1.0055],[1.168,0.2742,0.6395,-20.19,1.0043],[1.201,0.2712,0.6333,-19.84,1.0035],[1.235,0.2684,0.6275,-19.53,1.0025],[1.268,0.2659,0.6222,-19.23,1.0017],[1.301,0.2635,0.6171,-18.94,1.0009],[1.335,0.2612,0.6123,-18.7,1.0],[1.368,0.2591,0.608,-18.44,0.9996],[1.401,0.2571,0.6038,-18.19,0.9989],[1.435,0.2552,0.5999,-17.97,0.9982],[1.468,0.2534,0.5962,-17.77,0.9977],[1.502,0.2517,0.5926,-17.56,0.997],[1.535,0.25,0.5893,-17.35,0.9968],[1.568,0.2485,0.5862,-17.15,0.9965],[1.602,0.2473,0.5831,-16.98,0.996],[1.635,0.2466,0.5802,-16.81,0.9957],[1.668,0.246,0.5775,-16.62,0.9956],[1.702,0.2457,0.5748,-16.47,0.9951],[1.735,0.2456,0.5723,-16.31,0.9951],[1.768,0.2457,0.5698,-16.16,0.9945],[1.802,0.2461,0.5675,-16.0,0.9943],[1.835,0.2466,0.5653,-15.85,0.9942],[1.869,0.2475,0.5632,-15.71,0.9941],[1.902,0.2485,0.5612,-15.56,0.9939],[1.935,0.2499,0.5592,-15.42,0.9939],[1.969,0.2515,0.5573,-15.28,0.9936],[2.002,0.2534,0.5554,-15.14,0.9934],[2.035,0.2557,0.5537,-15.02,0.9934],[2.069,0.2582,0.5519,-14.87,0.9931],[2.102,0.2612,0.5504,-14.76,0.9933],[2.135,0.2645,0.5487,-14.63,0.9929],[2.169,0.2682,0.5471,-14.5,0.9927],[2.202,0.2723,0.5456,-14.36,0.9927],[2.236,0.2769,0.5441,-14.25,0.9926],[2.269,0.2821,0.5427,-14.1,0.9925],[2.302,0.2878,0.5414,-13.96,0.9925],[2.336,0.2942,0.5401,-13.83,0.9924],[2.369,0.3012,0.5388,-13.68,0.9923],[2.402,0.309,0.5375,-13.54,0.9922],[2.436,0.3178,0.5365,-13.37,0.9924],[2.469,0.3276,0.5352,-13.22,0.9921],[2.502,0.3385,0.5341,-13.05,0.992],[2.536,0.3508,0.533,-12.87,0.9921],[2.569,0.3648,0.5319,-12.66,0.9921],[2.603,0.3808,0.5309,-12.46,0.9919],[2.636,0.3993,0.5299,-12.25,0.992],[2.669,0.4208,0.5289,-11.99,0.9919],[2.703,0.4463,0.5279,-11.7,0.9918],[2.736,0.4771,0.527,-11.39,0.992],[2.769,0.5147,0.5261,-11.01,0.9919]],"pink":[[0.0,0.4979,0.8191,42.21,1.026],[0.033,0.4979,0.8191,42.21,1.026],[0.067,0.4979,0.8191,42.21,1.026],[0.1,0.4979,0.8191,42.21,1.026],[0.133,0.5085,0.8329,41.69,1.026],[0.167,0.5171,0.8449,41.24,1.026],[0.2,0.5239,0.8549,40.84,1.026],[0.234,0.5293,0.8624,40.49,1.026],[0.267,0.5336,0.8675,40.15,1.026],[0.3,0.537,0.8715,39.82,1.026],[0.334,0.5399,0.8761,39.48,1.026],[0.367,0.5426,0.883,39.12,1.026],[0.4,0.5454,0.8933,38.71,1.026],[0.434,0.5486,0.9057,38.25,1.026],[0.467,0.5525,0.9182,37.71,1.026],[0.5,0.5575,0.9291,37.08,1.026],[0.534,0.5639,0.9365,36.34,1.026],[0.567,0.5749,0.937,35.18,1.026],[0.601,0.5825,0.9308,34.43,1.026],[0.634,0.5964,0.9168,33.33,1.0261],[0.667,0.6114,0.8937,32.02,1.0258],[0.701,0.6267,0.8642,30.55,1.0249],[0.734,0.6415,0.832,29.05,1.0233],[0.768,0.6551,0.8008,27.62,1.0211],[0.801,0.6667,0.7737,26.38,1.0189],[0.834,0.6767,0.7509,25.29,1.017],[0.868,0.6853,0.7316,24.37,1.0151],[0.901,0.6928,0.7151,23.57,1.0131],[0.934,0.6993,0.7008,22.85,1.0113],[0.968,0.7051,0.6884,22.21,1.0097],[1.001,0.71,0.6774,21.45,1.0093],[1.034,0.715,0.6677,21.13,1.0072],[1.068,0.7192,0.6588,20.64,1.0057],[1.101,0.7231,0.6508,20.21,1.0046],[1.135,0.7268,0.6438,19.82,1.0041],[1.168,0.7301,0.6369,19.45,1.0026],[1.201,0.7332,0.6308,19.11,1.0017],[1.235,0.736,0.625,18.78,1.0008],[1.268,0.7387,0.6197,18.48,0.9997],[1.301,0.7412,0.6147,18.18,0.999],[1.335,0.7436,0.6102,17.93,0.9987],[1.368,0.7458,0.6058,17.67,0.9977],[1.401,0.748,0.6017,17.43,0.9972],[1.435,0.75,0.5979,17.21,0.9968],[1.468,0.7519,0.5942,17.0,0.9962],[1.502,0.7537,0.5908,16.8,0.9957],[1.535,0.7554,0.5875,16.58,0.9956],[1.568,0.757,0.5842,16.43,0.9947],[1.602,0.7588,0.5812,16.23,0.9941],[1.635,0.761,0.5785,16.05,0.994],[1.668,0.7633,0.5759,15.91,0.9943],[1.702,0.7656,0.5732,15.77,0.9935],[1.735,0.7681,0.5708,15.61,0.9937],[1.768,0.7706,0.5684,15.49,0.9933],[1.802,0.7733,0.5661,15.36,0.9932],[1.835,0.7761,0.5639,15.23,0.9927],[1.869,0.779,0.5618,15.12,0.9928],[1.902,0.7822,0.5598,14.98,0.9926],[1.935,0.7854,0.5579,14.89,0.9928],[1.969,0.7889,0.556,14.78,0.9925],[2.002,0.7927,0.5542,14.67,0.9925],[2.035,0.7966,0.5524,14.59,0.9922],[2.069,0.8008,0.5507,14.49,0.992],[2.102,0.8053,0.5491,14.4,0.992],[2.135,0.81,0.5475,14.32,0.9918],[2.169,0.8152,0.5461,14.23,0.992],[2.202,0.8206,0.5445,14.17,0.9915],[2.236,0.8265,0.543,14.09,0.9913],[2.269,0.8329,0.5417,14.02,0.9914],[2.302,0.8398,0.5401,13.95,0.9905],[2.336,0.8473,0.5389,13.88,0.9908],[2.369,0.8554,0.5377,13.8,0.9908],[2.402,0.8643,0.5365,13.76,0.9908],[2.436,0.874,0.5354,13.7,0.9908],[2.469,0.8847,0.5342,13.65,0.9908],[2.502,0.8965,0.5331,13.6,0.9908],[2.536,0.9097,0.5321,13.55,0.9908],[2.569,0.9245,0.531,13.49,0.9908],[2.603,0.9413,0.5301,13.48,0.9908],[2.636,0.9604,0.5292,13.44,0.9908],[2.669,0.9826,0.5282,13.4,0.9908],[2.703,1.0087,0.5273,13.38,0.9908],[2.736,1.0401,0.5263,13.31,0.9908]],"yellow":[[0.734,0.4959,0.8796,-1.5,0.9087],[0.768,0.4958,0.8454,-1.5,0.9127],[0.801,0.4958,0.8195,-1.5,0.9165],[0.834,0.4958,0.7964,-1.5,0.9202],[0.868,0.4958,0.7778,-1.5,0.9238],[0.901,0.4958,0.763,-1.5,0.9273],[0.934,0.4958,0.749,-1.5,0.9306],[0.968,0.4957,0.7377,-1.5,0.9338],[1.001,0.4957,0.7274,-1.5,0.9369],[1.034,0.4956,0.7208,-1.39,0.9394],[1.068,0.4957,0.7127,-1.39,0.9434],[1.101,0.4957,0.7054,-1.2,0.9467],[1.135,0.4957,0.6985,-1.06,0.9482],[1.168,0.4956,0.6924,-1.08,0.9503],[1.201,0.4954,0.6869,-1.07,0.9525],[1.235,0.4953,0.6816,-1.01,0.9541],[1.268,0.4953,0.6768,-1.02,0.9575],[1.301,0.4953,0.6724,-1.03,0.9601],[1.335,0.4952,0.6681,-0.95,0.962],[1.368,0.4952,0.6642,-0.93,0.9641],[1.401,0.4951,0.6604,-0.89,0.9663],[1.435,0.4951,0.6569,-0.84,0.9685],[1.468,0.4951,0.6535,-0.8,0.9702],[1.502,0.4951,0.6503,-0.75,0.9717],[1.535,0.4951,0.6471,-0.69,0.9736],[1.568,0.4951,0.6442,-0.64,0.975],[1.602,0.4953,0.6415,-0.6,0.9766],[1.635,0.496,0.6389,-0.55,0.9784],[1.668,0.4969,0.6363,-0.5,0.98],[1.702,0.4978,0.6338,-0.49,0.9815],[1.735,0.499,0.6315,-0.43,0.9833],[1.768,0.5003,0.6292,-0.41,0.9845],[1.802,0.5018,0.627,-0.4,0.9858],[1.835,0.5034,0.6249,-0.34,0.9872],[1.869,0.5053,0.6229,-0.31,0.9881],[1.902,0.5074,0.621,-0.28,0.9896],[1.935,0.5097,0.6191,-0.25,0.9904],[1.969,0.5123,0.6173,-0.23,0.9915],[2.002,0.5152,0.6155,-0.21,0.9925],[2.035,0.5182,0.6139,-0.18,0.9934],[2.069,0.5216,0.6122,-0.15,0.9944],[2.102,0.5252,0.6107,-0.12,0.9952],[2.135,0.5293,0.6091,-0.11,0.996],[2.169,0.5337,0.6076,-0.08,0.9967],[2.202,0.5385,0.6062,-0.07,0.9971],[2.236,0.5438,0.6049,-0.05,0.998],[2.269,0.5495,0.6035,-0.04,0.9987],[2.302,0.5558,0.6021,-0.02,0.9997],[2.336,0.5628,0.6009,0.0,1.0],[2.369,0.5704,0.5997,0.02,1.001],[2.402,0.5787,0.5985,0.03,1.0012],[2.436,0.5879,0.5973,0.05,1.0022],[2.469,0.5981,0.5962,0.07,1.0026],[2.502,0.6095,0.5952,0.08,1.0035],[2.536,0.6222,0.5941,0.09,1.0037],[2.569,0.6365,0.5932,0.11,1.0046],[2.603,0.6529,0.5922,0.12,1.0049],[2.636,0.6717,0.5912,0.12,1.0055],[2.669,0.6935,0.5903,0.12,1.006],[2.703,0.7194,0.5894,0.13,1.0069],[2.736,0.7503,0.5886,0.13,1.0073],[2.769,0.7882,0.5877,0.14,1.0084],[2.803,0.8347,0.5869,0.14,1.0087],[2.836,0.8897,0.5862,0.15,1.0095]]}; // [t from 2.169 s, x, y (screen fractions), rot°, scale] measured at 30 Hz (study/r15/csv, fixed 12:41)
SK.card_fan_reveal = {
  family: 'person', dur: 3.6, inputs: ['portrait cut-outs (RGBA) for the cards', 'the subject layer on screen (sinks out)'],
  doc: 'r15 "3 photos fly out": three glowing square photo cards (blue / pink / yellow, a cut-out portrait standing on each, neon glow in the card colour, pale rim) rise from BEHIND the subject and fan out (left leans −13°, right +16°, the centre one comes 0.2 s later and sits behind) on a springy ease, while the subject sinks out of the bottom and the camera tilts up; they settle and keep drifting until the exit.',
  params: { portraits: ['p1', 'p2', 'p3'], colors: null, subject: 'subject', size_w: 0.297, aspect: 0.976, variant: 'measured', time_scale: 1, zoom_to: 0.8062, tilt_px: 630, sink_px: 390, camera: true, exit_dx: 0, cam_zoom0: 1.0637, cam_x0: 0, cam_y0: 0, order: 0.6, sink_h: 0.62, sink_dur: 0.55, sink_delay: 0.22, tilt_h: 0.10,
    rise: 0.62, wz: 12.5, zeta: 0.55, drift: 0.035, glow_px: 46, until: null, fill: 0.95, cards: null, backdrop: 'plate', sfx: true },
  example: { skill: 'card_fan_reveal', t: 2.4, portraits: ['kissinger_cut', 'shultz_cut', 'mattis_cut'], subject: 'holmes' },
  expand(n, E) {
    EREF = E;
    return n.variant === 'spring' ? fanSpring(n, E) : fanMeasured(n, E);
  },
};

// the r15 fan exactly as measured: the cards live in SCREEN space on the measured curves (camera already inside them),
// while the camera itself pushes/pulls and tilts up and the subject sinks out — both measured on the same shot.
function curveAt(c, tt) {                                          // linear interpolation, extrapolated with the end velocity
  if (tt <= c[0][0]) return c[0].slice(1);
  const n = c.length;
  if (tt >= c[n - 1][0]) { const a = c[n - 2], b = c[n - 1], k = (tt - b[0]) / Math.max(1e-6, b[0] - a[0]);
    return [b[1] + (b[1] - a[1]) * k * 1.6, b[2] + (b[2] - a[2]) * k, b[3] + (b[3] - a[3]) * k * 0.3, b[4]]; }
  let i = 1; while (c[i][0] < tt) i++;
  const a = c[i - 1], b = c[i], u = (tt - a[0]) / Math.max(1e-6, b[0] - a[0]);
  return [mix(a[1], b[1], u), mix(a[2], b[2], u), mix(a[3], b[3], u), mix(a[4], b[4], u)];
}
function fanMeasured(n, E) {
  // The measured curves are SCREEN positions. The cards must stay in the world (behind the subject until it sinks, and
  // leaving with the world on a whip), so every key is inverse-projected through the camera this skill drives:
  // zoom cam0 → zoom_to, tilt (dy), optional exit truck (dx) — the same eases the core applies to these moves.
  const t = n.t, ts = fin(n.time_scale, 1), out = n.until != null ? +n.until : t + n.dur, L = [], EZ = XC.EASE || {};
  const ez = (name, u) => (EZ[name] ? EZ[name](cl(u)) : cl(u));
  const z0 = fin(n.cam_zoom0, 1.0637), x0 = fin(n.cam_x0, 0), y0 = fin(n.cam_y0, 0);
  const mv = { zoom: [t - 0.57 / ts, 2.12 / ts, fin(n.zoom_to, 0.8062), 'inOutSine'], dy: [t - 0.17 / ts, 1.9 / ts, -fin(n.tilt_px, 630), 'inOutCubic'],
    dx: [t + 1.58 / ts, 1.27 / ts, fin(n.exit_dx, 0), 'inCubic'] };
  const camAt = tt => {
    const z = mix(z0, mv.zoom[2], ez(mv.zoom[3], (tt - mv.zoom[0]) / mv.zoom[1]));
    const y = y0 + mv.dy[2] * ez(mv.dy[3], (tt - mv.dy[0]) / mv.dy[1]);
    const x = x0 + mv.dx[2] * ez(mv.dx[3], (tt - mv.dx[0]) / mv.dx[1]);
    return { z, x, y };
  };
  const order = ['blue', 'pink', 'yellow'], cw = n.size_w * W, ch = cw * n.aspect, pad = n.glow_px * 1.6, zc = [1.004, 1.003, 1.006];
  order.forEach((key, i) => {
    const c = CURVE_R15_CARDS[key], pid = n.portraits[i], info = E.img(pid), col = (n.colors && n.colors[i]) || FAN_DEFAULT[i].color, col2 = (n.colors && n.colors[i]) ? null : FAN_DEFAULT[i].color2;
    const tin = t + c[0][0] / ts, tout = Math.min(out, t + (c[c.length - 1][0] + 0.5) / ts);
    const K = { x: [], y: [], rot: [], scale: [] }, nk = Math.max(2, Math.ceil((tout - tin) * 60));
    for (let j = 0; j <= nk; j++) {
      const tt = tin + (tout - tin) * j / nk, v = curveAt(c, (tt - t) * ts), cm = camAt(tt), tk = +tt.toFixed(4), zz = cm.z / zc[i];
      K.x.push([tk, cm.x + (v[0] * W - W / 2) / zz, 'linear']); K.y.push([tk, cm.y + (v[1] * H - H / 2) / zz, 'linear']);
      K.rot.push([tk, v[2], 'linear']); K.scale.push([tk, v[3] / zz, 'linear']);
    }
    L.push({ id: `${n.id}_c${i}`, kind: 'procedural', gen: 'faces_card', portrait: pid, bbox: info ? info.bbox : [0, 0, 1, 1], face: info && info.face ? info.face.box : null, color: col, color2: col2, cw, ch, pad,
      glow_px: n.glow_px, fill: n.fill, w: cw + 2 * pad, h: ch + 2 * pad, x: 0, y: 0, z: zc[i], order: n.order, in: tin, out: tout, dof: false,
      tags: ['card', 'prop'], keys: K });
  });
  const cam = [];
  if (n.camera !== false) {
    cam.push({ t: mv.zoom[0], dur: mv.zoom[1], zoom: mv.zoom[2], ease: mv.zoom[3] });
    cam.push({ t: mv.dy[0], dur: mv.dy[1], dy: mv.dy[2], ease: mv.dy[3] });
    if (mv.dx[2]) cam.push({ t: mv.dx[0], dur: mv.dx[1], dx: mv.dx[2], ease: mv.dx[3] });
  }
  const S0 = E.find(n.subject, t)[0];
  if (S0) {
    const a = t + 0.33 / ts, b = t + 1.05 / ts;
    E.keys(S0, 'dy', dense(t, b + 0.05, tt => { const u = cl((tt - a) / (b - a)); return fin(n.sink_px, 390) * u * u * (3 - 2 * u); }, 60));
    E.end(S0, b + 0.3, 0.2);
  }
  const sfx = n.sfx ? [{ t: t - 0.05, sound: 'whoosh_deep', db: -11 }, { t: t + 0.55, sound: 'swoosh', db: -13 }, { t: t + 0.62, sound: 'pop', db: -15 },
    { t: t + 0.75, sound: 'pop', db: -17 }, { t: t + 0.9, sound: 'shimmer', db: -20 }] : [];
  return { layers: L, camera: cam, sfx };
}
// parametric variant (any positions): springs between `cards[i].from` and `.to`
function fanSpring(n, E) {
    const t = n.t, out = n.until != null ? +n.until : t + n.dur, L = [], defs = (n.cards || FAN_DEFAULT).map((d, i) => Object.assign({}, FAN_DEFAULT[i % 3], d));
    const cw = n.size_w * W, ch = cw * n.aspect, pad = n.glow_px * 1.6;
    defs.forEach((d, i) => {
      const pid = n.portraits[i], info = E.img(pid), col = (n.colors && n.colors[i]) || d.color, t0 = t + d.delay, f = d.from, to = d.to;
      const pos = tt => {
        const s = tt < t0 ? 0 : spring((tt - t0) / n.rise * 0.62, n.wz, n.zeta);
        const dr = n.drift * cl((tt - t0 - n.rise) / Math.max(0.1, out - t0 - n.rise));
        return [mix(f[0], to[0], s), mix(f[1], to[1], s) - dr, mix(f[2], to[2], s), mix(f[3], to[3], s) * (1 + 0.6 * dr)];
      };
      const K = { dx: [], dy: [], rot: [], scale: [] }, nk = Math.max(2, Math.ceil((out - t) * 60));
      for (let j = 0; j <= nk; j++) { const tt = t + (out - t) * j / nk, v = pos(tt), tk = +tt.toFixed(4);
        K.dx.push([tk, (v[0] - to[0]) * W, 'linear']); K.dy.push([tk, (v[1] - to[1]) * H, 'linear']); K.rot.push([tk, v[2], 'linear']); K.scale.push([tk, v[3], 'linear']); }
      L.push({ id: `${n.id}_c${i}`, kind: 'procedural', gen: 'faces_card', portrait: pid, bbox: info ? info.bbox : [0, 0, 1, 1], color: col, cw, ch, pad,
        glow_px: n.glow_px, fill: n.fill, w: cw + 2 * pad, h: ch + 2 * pad, at: [to[0], to[1]], at_t: t, z: d.depth, order: d.order, in: t, out, dof: false,
        tags: ['card', 'prop'], keys: K });
    });
    const ts = t + n.sink_delay, te = ts + n.sink_dur;
    const S0 = E.find(n.subject, t)[0];
    if (S0) {
      E.keys(S0, 'dy', dense(t, te + 0.05, tt => { const u = cl((tt - ts) / n.sink_dur); return n.sink_h * H * u * u; }, 60));
      E.end(S0, te + 0.05, 0);
    }
    if (n.tilt_h) for (const B of E.find(n.backdrop, t)) if (B !== S0) E.keys(B, 'dy', dense(t, te + 0.45, tt => n.tilt_h * H * outExp(cl((tt - ts) / (n.sink_dur + 0.4))), 30));
    const sfx = n.sfx ? [{ t: t, sound: 'whoosh_deep', db: -12 }, { t: t + 0.05, sound: 'swoosh', db: -14 }, { t: t + 0.25, sound: 'pop', db: -15 }, { t: t + 0.32, sound: 'pop', db: -17 }, { t: t + 0.45, sound: 'shimmer', db: -20 }] : [];
    return { layers: L, sfx };
}

// ── 5. whip pan (r15 4.73-5.00: the camera whips sideways to the next subject on the same set) ────────────────────
SK.whip_pan = {
  family: 'transition', dur: 0.32, inputs: ['the next subject placed one frame-width beside (world x)'],
  doc: 'A fast sideways camera whip (0.3 s, slow-fast-slow, the core motion-blurs it) from one subject to the next one placed on the same set a frame-width away; everything on the old side leaves with the world.',
  params: { dx: -1920, ease: 'inOutCubic', sfx: true },
  example: { skill: 'whip_pan', t: 4.73, dx: -1920 },
  expand(n, E) {
    return { camera: [{ t: n.t, dur: n.dur, dx: n.dx, ease: n.ease }],
      sfx: n.sfx ? [{ t: n.t - 0.04, sound: 'swoosh', db: -9 }, { t: n.t + n.dur * 0.5, sound: 'whoosh_deep', db: -14 }] : [] };
  },
};

// card images must be decoded before build() rasterises the card textures
const _build = XC.build;
XC.build = function () {
  let ids = [];
  try { ids = (S.timeline || []).filter(nd => nd.skill === 'card_fan_reveal').flatMap(nd => nd.portraits || []); } catch (e) { ids = []; }
  if (!ids.length) return _build();
  window.__wait = loadCardImages(ids).then(() => { _build(); return window.__wait; });
};

// ── fixes for the cobra2 coin when it is bundled with this pack (S.faces_coin_fix === false turns them off) ─────────
// its glow sprite is wider than the coin's own texture, so the glow ended in hard square edges: give the layer room
// (the coin keeps its world size: the texture scale k = texture px / world px does not change).
if (SK.neon_coin_rise && !SK.neon_coin_rise._faces_fix) {
  const orig = SK.neon_coin_rise.expand;
  SK.neon_coin_rise.expand = function (n, E) {
    const r = orig.call(this, n, E) || {};
    if (!(typeof S !== 'undefined' && S && S.faces_coin_fix === false)) for (const L of r.layers || []) { L.w *= 1.5; L.h *= 1.5; }
    return r;
  };
  SK.neon_coin_rise._faces_fix = true;
}

// the shatter's "black gaps" were 7-37 px black strokes from the centre (a black spider over the coin); in the reference
// the shards only separate and the gaps show what is behind them → thinned to a hairline when bundled with this pack
(function patchGapStroke() {
  if (typeof CanvasRenderingContext2D === 'undefined') return;          // node (registry dump): no canvas
  const P = CanvasRenderingContext2D.prototype; if (P._faces_gap) return; P._faces_gap = true;
  const orig = P.stroke;
  P.stroke = function () {
    if (this.strokeStyle === '#050406' && this.lineWidth > 3 && !(typeof S !== 'undefined' && S && S.faces_coin_fix === false)) {
      this.save(); this.lineWidth = 2.2; this.globalAlpha *= 0.55; const r = orig.apply(this, arguments); this.restore(); return r;
    }
    return orig.apply(this, arguments);
  };
})();

// ── 4. camera framing (absolute zoom + truck), e.g. pushes that keep a face where the reference keeps it ─────────
SK.camera_frame = {
  family: 'camera', dur: 0.6, inputs: [],
  doc: 'A smooth camera move to an absolute zoom and position (x, y in world px at the focal plane): the push-ins of r12 that land ON the faces, not on the frame centre.',
  params: { zoom: 1.2, x: null, y: null, ease: 'inOutSine' },
  example: { skill: 'camera_frame', t: 14.8, dur: 0.6, zoom: 1.22, y: -110 },
  expand(n, E) { const m = { t: n.t, dur: n.dur, zoom: n.zoom, ease: n.ease }; if (n.x != null) m.x = n.x; if (n.y != null) m.y = n.y; return { camera: [m] }; },
};

for (const id of Object.keys(SK)) if (!BEFORE.has(id)) MINE.add(id);
XC.faces = { spring, dense, mine: [...MINE] };
})();
