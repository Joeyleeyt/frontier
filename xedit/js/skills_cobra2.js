// xedit/js/skills_cobra2.js — COBRA 2.5D, second family. Skills learned from two X references:
//   r12  thevfxcobra 2105762367703269806 — "RISE & FALL" commentary cold open (22.3 s, ZERO cuts): YouTube cards on an
//        icon wall, whip-tilt + carousel pan, cracked object in the rain, dip → iris on the origin photo, neon coin that
//        springs, flips, cracks and shatters while the grade swings amber → green → red, the cut-out of the photo rises
//        in front of a new backdrop, crash arrows behind it, a verdict transform, glint, fade.
//   r09  heyiamlloyd 1928038465507127449 — 5 s "who is …" intro filmed off screens: tilted perspective planes, razor-thin
//        depth of field (tilt-shift band / iris), RGB split, whip-in headlines with ONE boxed word, rack-focus dive.
// Study + frame-exact numbers: frontier_refs/xedit/study/r12, study/r09 (STUDY.md + skills.json). Replicas (samples):
// frontier_refs/xedit/replicas/r12_liner, r09_ruby. Registry text: skills.json of those studies.
//
// What this pack adds to the core, all inside this file (requests for core: frontier_refs/xedit/CORE_REQUESTS.md):
//  • images: the pack decodes S.images itself (S.cobra_images = [ids] limits it) before the core builds — the core keeps
//    its own SRC private. Used by the generators below (coin back face, duotone grades, region slicing, cracks).
//  • dynamic canvases: GEN.cobra_dyn is a texture a pre-frame hook redraws from `draw(t, ctx, pw, ph, L)` (a pure function
//    of t, only while the layer is alive). The layer's POSITION / scale / opacity stay normal layer keys so the core's
//    adaptive motion blur still sees the motion (only in-canvas motion such as a coin flip supersamples itself).
//  • measured curves (CURVE_R12_CAM): the whip-tilt + pan of r12 tracked at 60 fps — exact, not fitted.
//  • particle type `coins` (translucent neon coin sprites that spin: PDEF.coins).
(function () {
'use strict';
const SK = XC.SKILL, GEN = XC.GEN, PDEF = XC.PDEF, U = XC.U, EASE = XC.EASE;
const fin = U.fin, mix = U.mix, cl = U.cl, sg = U.sg;
const TAU = Math.PI * 2, DEG = Math.PI / 180;
const BEFORE = new Set(Object.keys(SK));                       // ids that existed before this file (MINE = the new ones)
const MINE = new Set();
const clone = o => JSON.parse(JSON.stringify(o === undefined ? null : o));
const last = a => (a && a.length) ? a[a.length - 1] : null;
const mkc = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
const cx2 = c => { const x = c.getContext('2d'); x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; return x; };
const sstep = (a, b, x) => { const t = cl((x - a) / Math.max(1e-6, b - a)); return t * t * (3 - 2 * t); };
const outExp = x => x >= 1 ? 1 : 1 - Math.pow(2, -10 * cl(x));
const outCub = x => 1 - Math.pow(1 - cl(x), 3);
const inOutCub = x => { x = cl(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const inOutSine = x => -(Math.cos(Math.PI * cl(x)) - 1) / 2;
const hsh = (i, k = 0, s = 0) => U.hash(i, k, s);
const fontCss = (font, w, size, style) => `${style || 'normal'} ${w || 500} ${size}px "${font || 'InterVar'}", "InterVar", "Inter", Helvetica, Arial, sans-serif`;

// dense keys of a function on [t0, t1] (value or array), linear between them: an exact analytic curve at 60 Hz
function dense(t0, t1, f, fps = 60) {
  const n = Math.max(1, Math.ceil((t1 - t0) * fps)), out = [];
  for (let i = 0; i <= n; i++) { const t = t0 + (t1 - t0) * i / n; out.push([+t.toFixed(4), f(t), 'linear']); }
  return out;
}
// monotone cubic (Fritsch-Carlson) through points [[t, v], …] → f(t)
function pchip(pts) {
  const n = pts.length, h = [], d = [], m = new Array(n);
  for (let i = 0; i < n - 1; i++) { h[i] = pts[i + 1][0] - pts[i][0]; d[i] = (pts[i + 1][1] - pts[i][1]) / h[i]; }
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : 2 / (1 / d[i - 1] + 1 / d[i]);
  return t => {
    if (t <= pts[0][0]) return pts[0][1]; if (t >= pts[n - 1][0]) return pts[n - 1][1];
    let i = 0; while (i < n - 2 && t > pts[i + 1][0]) i++;
    const s = (t - pts[i][0]) / h[i], s2 = s * s, s3 = s2 * s;
    return (2 * s3 - 3 * s2 + 1) * pts[i][1] + (s3 - 2 * s2 + s) * h[i] * m[i] + (-2 * s3 + 3 * s2) * pts[i + 1][1] + (s3 - s2) * h[i] * m[i + 1];
  };
}
let _mx = null;
function measure(font, size, weight, text, style, tracking) {
  if (!_mx) _mx = cx2(mkc(4, 4));
  _mx.font = fontCss(font, weight, size, style); _mx.letterSpacing = `${tracking || 0}px`;
  return _mx.measureText(String(text)).width;
}
// shrink a text size until it fits maxW
function fitSize(font, size, weight, text, maxW, style) { let s = size; while (s > 12 && measure(font, s, weight, text, style) > maxW) s -= 1; return s; }

// ── images (the pack decodes S.images itself) ───────────────────────────────────────────────────────────────────────
const IMG = {};                                                   // id → {el, w, h}
const imgEl = id => (IMG[id] ? IMG[id].el : null);
function loadImages() {
  const imgs = (typeof S !== 'undefined' && S && S.images) || {};
  const ids = Array.isArray(S.cobra_images) ? S.cobra_images : Object.keys(imgs);
  return Promise.all(ids.filter(id => imgs[id]).map(id => new Promise(res => {
    const im = new Image();
    im.onload = () => { const done = () => { IMG[id] = { el: im, w: im.naturalWidth, h: im.naturalHeight }; res(); };
      (im.decode ? im.decode() : Promise.resolve()).then(done, done); };
    im.onerror = () => res(); im.src = imgs[id]; })));
}
const _build = XC.build;
XC.build = function () {
  let uses = false;
  try { uses = (S.timeline || []).some(n => MINE.has(n.skill)); } catch (e) { uses = false; }
  if (!uses) return _build();
  window.__wait = loadImages().then(() => { _build(); return window.__wait; });
};

// ── dynamic canvases ────────────────────────────────────────────────────────────────────────────────────────────────
// a layer {kind: 'procedural', gen: 'cobra_dyn', w, h, draw(t, ctx, pw, ph, L), dyn_t0, dyn_t1 (default in/out)}; its canvas is
// redrawn before every frame while t is inside [dyn_t0 - 0.05, dyn_t1 + 0.05]. Keep blur 0 / dof false on such layers.
const DYN = [];
GEN.cobra_dyn = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c);
  const d = { L: p, c, x, pw, ph, t0: fin(p.dyn_t0, p.in), t1: fin(p.dyn_t1, isFinite(p.out) ? p.out : 1e9), draw: p.draw, k: pw / Math.max(1, p.w), last: -1 };
  d.run = t => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.clearRect(0, 0, pw, ph);
    if (d.draw) d.draw(t, x, pw, ph, d.L, d.k); d.last = t; };
  DYN.push(d); d.run(d.t0);
  return c;
};
function dynPre(t) { for (const d of DYN) if (t >= d.t0 - 0.05 && t <= d.t1 + 0.05 && d.last !== t) d.run(t); }
if (XC.HOOK) XC.HOOK.pre.push(dynPre);

// a dynamic layer's common fields (full-frame screen-space unless w/h/at given)
function dynLayer(o) {
  return Object.assign({ kind: 'procedural', gen: 'cobra_dyn', dof: false, blur: 0, tags: ['fx'] }, o);
}
const ICON_D = {"discord": "M20.317 4.3698a19.7913 19.7913 0 00-4.8851-1.5152.0741.0741 0 00-.0785.0371c-.211.3753-.4447.8648-.6083 1.2495-1.8447-.2762-3.68-.2762-5.4868 0-.1636-.3933-.4058-.8742-.6177-1.2495a.077.077 0 00-.0785-.037 19.7363 19.7363 0 00-4.8852 1.515.0699.0699 0 00-.0321.0277C.5334 9.0458-.319 13.5799.0992 18.0578a.0824.0824 0 00.0312.0561c2.0528 1.5076 4.0413 2.4228 5.9929 3.0294a.0777.0777 0 00.0842-.0276c.4616-.6304.8731-1.2952 1.226-1.9942a.076.076 0 00-.0416-.1057c-.6528-.2476-1.2743-.5495-1.8722-.8923a.077.077 0 01-.0076-.1277c.1258-.0943.2517-.1923.3718-.2914a.0743.0743 0 01.0776-.0105c3.9278 1.7933 8.18 1.7933 12.0614 0a.0739.0739 0 01.0785.0095c.1202.099.246.1981.3728.2924a.077.077 0 01-.0066.1276 12.2986 12.2986 0 01-1.873.8914.0766.0766 0 00-.0407.1067c.3604.698.7719 1.3628 1.225 1.9932a.076.076 0 00.0842.0286c1.961-.6067 3.9495-1.5219 6.0023-3.0294a.077.077 0 00.0313-.0552c.5004-5.177-.8382-9.6739-3.5485-13.6604a.061.061 0 00-.0312-.0286zM8.02 15.3312c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9555-2.4189 2.157-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.9555 2.4189-2.1569 2.4189zm7.9748 0c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9554-2.4189 2.1569-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.946 2.4189-2.1568 2.4189Z", "facebook": "M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z", "instagram": "M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077", "reddit": "M12 0C5.373 0 0 5.373 0 12c0 3.314 1.343 6.314 3.515 8.485l-2.286 2.286C.775 23.225 1.097 24 1.738 24H12c6.627 0 12-5.373 12-12S18.627 0 12 0Zm4.388 3.199c1.104 0 1.999.895 1.999 1.999 0 1.105-.895 2-1.999 2-.946 0-1.739-.657-1.947-1.539v.002c-1.147.162-2.032 1.15-2.032 2.341v.007c1.776.067 3.4.567 4.686 1.363.473-.363 1.064-.58 1.707-.58 1.547 0 2.802 1.254 2.802 2.802 0 1.117-.655 2.081-1.601 2.531-.088 3.256-3.637 5.876-7.997 5.876-4.361 0-7.905-2.617-7.998-5.87-.954-.447-1.614-1.415-1.614-2.538 0-1.548 1.255-2.802 2.803-2.802.645 0 1.239.218 1.712.585 1.275-.79 2.881-1.291 4.64-1.365v-.01c0-1.663 1.263-3.034 2.88-3.207.188-.911.993-1.595 1.959-1.595Zm-8.085 8.376c-.784 0-1.459.78-1.506 1.797-.047 1.016.64 1.429 1.426 1.429.786 0 1.371-.369 1.418-1.385.047-1.017-.553-1.841-1.338-1.841Zm7.406 0c-.786 0-1.385.824-1.338 1.841.047 1.017.634 1.385 1.418 1.385.785 0 1.473-.413 1.426-1.429-.046-1.017-.721-1.797-1.506-1.797Zm-3.703 4.013c-.974 0-1.907.048-2.77.135-.147.015-.241.168-.183.305.483 1.154 1.622 1.964 2.953 1.964 1.33 0 2.47-.81 2.953-1.964.057-.137-.037-.29-.184-.305-.863-.087-1.795-.135-2.769-.135Z", "snapchat": "M12.206.793c.99 0 4.347.276 5.93 3.821.529 1.193.403 3.219.299 4.847l-.003.06c-.012.18-.022.345-.03.51.075.045.203.09.401.09.3-.016.659-.12 1.033-.301.165-.088.344-.104.464-.104.182 0 .359.029.509.09.45.149.734.479.734.838.015.449-.39.839-1.213 1.168-.089.029-.209.075-.344.119-.45.135-1.139.36-1.333.81-.09.224-.061.524.12.868l.015.015c.06.136 1.526 3.475 4.791 4.014.255.044.435.27.42.509 0 .075-.015.149-.045.225-.24.569-1.273.988-3.146 1.271-.059.091-.12.375-.164.57-.029.179-.074.36-.134.553-.076.271-.27.405-.555.405h-.03c-.135 0-.313-.031-.538-.074-.36-.075-.765-.135-1.273-.135-.3 0-.599.015-.913.074-.6.104-1.123.464-1.723.884-.853.599-1.826 1.288-3.294 1.288-.06 0-.119-.015-.18-.015h-.149c-1.468 0-2.427-.675-3.279-1.288-.599-.42-1.107-.779-1.707-.884-.314-.045-.629-.074-.928-.074-.54 0-.958.089-1.272.149-.211.043-.391.074-.54.074-.374 0-.523-.224-.583-.42-.061-.192-.09-.389-.135-.567-.046-.181-.105-.494-.166-.57-1.918-.222-2.95-.642-3.189-1.226-.031-.063-.052-.15-.055-.225-.015-.243.165-.465.42-.509 3.264-.54 4.73-3.879 4.791-4.02l.016-.029c.18-.345.224-.645.119-.869-.195-.434-.884-.658-1.332-.809-.121-.029-.24-.074-.346-.119-1.107-.435-1.257-.93-1.197-1.273.09-.479.674-.793 1.168-.793.146 0 .27.029.383.074.42.194.789.3 1.104.3.234 0 .384-.06.465-.105l-.046-.569c-.098-1.626-.225-3.651.307-4.837C7.392 1.077 10.739.807 11.727.807l.419-.015h.06z", "spotify": "M12 0C5.4 0 0 5.4 0 12s5.4 12 12 12 12-5.4 12-12S18.66 0 12 0zm5.521 17.34c-.24.359-.66.48-1.021.24-2.82-1.74-6.36-2.101-10.561-1.141-.418.122-.779-.179-.899-.539-.12-.421.18-.78.54-.9 4.56-1.021 8.52-.6 11.64 1.32.42.18.479.659.301 1.02zm1.44-3.3c-.301.42-.841.6-1.262.3-3.239-1.98-8.159-2.58-11.939-1.38-.479.12-1.02-.12-1.14-.6-.12-.48.12-1.021.6-1.141C9.6 9.9 15 10.561 18.72 12.84c.361.181.54.78.241 1.2zm.12-3.36C15.24 8.4 8.82 8.16 5.16 9.301c-.6.179-1.2-.181-1.38-.721-.18-.601.18-1.2.72-1.381 4.26-1.26 11.28-1.02 15.721 1.621.539.3.719 1.02.419 1.56-.299.421-1.02.599-1.559.3z", "tiktok": "M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z", "twitch": "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z", "x": "M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z", "youtube": "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"};
const CURVE_R12_CAM = [[0.0,-615.4,102.8,-31.9],[0.017,-613.3,101.9,-32.0],[0.033,-610.8,101.2,-32.0],[0.05,-608.0,100.4,-31.9],[0.067,-604.5,99.7,-31.6],[0.083,-600.6,99.0,-30.9],[0.1,-596.5,98.3,-30.4],[0.117,-592.2,97.7,-30.0],[0.133,-587.7,97.7,-29.6],[0.15,-582.6,97.3,-29.4],[0.167,-577.1,96.5,-28.7],[0.183,-570.9,95.6,-28.1],[0.2,-564.3,95.3,-27.5],[0.217,-557.3,94.5,-26.9],[0.233,-549.4,93.9,-26.3],[0.25,-540.4,92.8,-25.5],[0.267,-530.2,91.8,-24.4],[0.283,-519.0,89.0,-23.3],[0.3,-506.4,86.9,-22.0],[0.317,-492.2,84.1,-20.9],[0.333,-476.0,80.5,-19.6],[0.35,-456.7,77.0,-18.3],[0.367,-433.9,72.2,-16.7],[0.383,-408.2,67.9,-14.9],[0.4,-380.6,63.2,-13.0],[0.417,-352.5,58.6,-11.3],[0.433,-325.4,54.6,-9.9],[0.45,-300.8,51.0,-8.8],[0.467,-278.7,47.9,-7.6],[0.483,-259.2,44.4,-6.7],[0.5,-241.8,41.6,-5.9],[0.517,-226.7,38.6,-5.2],[0.533,-213.4,37.1,-4.5],[0.55,-201.5,35.0,-3.9],[0.567,-190.4,33.1,-3.5],[0.583,-180.3,30.6,-3.0],[0.6,-171.1,28.5,-2.4],[0.617,-162.5,26.8,-2.0],[0.633,-154.4,24.7,-1.9],[0.65,-147.0,22.9,-2.1],[0.667,-140.2,21.6,-2.3],[0.683,-133.7,21.0,-2.4],[0.7,-127.3,19.9,-2.5],[0.717,-121.3,19.9,-2.5],[0.733,-115.7,19.6,-2.2],[0.75,-110.1,19.4,-1.7],[0.767,-104.8,19.3,-1.3],[0.783,-99.9,18.2,-1.1],[0.8,-95.5,16.9,-0.9],[0.817,-91.3,15.5,-0.9],[0.833,-87.5,14.0,-1.3],[0.85,-83.9,12.6,-1.5],[0.867,-80.3,11.3,-1.6],[0.883,-76.6,10.2,-1.4],[0.9,-73.0,9.5,-1.1],[0.917,-69.7,9.1,-0.8],[0.933,-66.5,9.1,-0.6],[0.95,-63.3,9.1,-0.5],[0.967,-60.5,9.1,-0.6],[0.983,-57.9,9.1,-0.6],[1.0,-55.3,9.1,-0.6],[1.017,-52.7,9.1,-0.6],[1.033,-50.3,9.1,-0.6],[1.05,-47.9,9.1,-0.5],[1.067,-45.4,9.1,-0.5],[1.083,-43.0,9.1,-0.5],[1.1,-40.9,8.8,-0.5],[1.117,-39.0,8.0,-0.6],[1.133,-37.1,6.8,-0.7],[1.15,-35.2,5.5,-0.8],[1.167,-33.6,4.2,-0.7],[1.183,-31.8,3.0,-0.5],[1.2,-29.9,1.8,-0.3],[1.217,-28.0,0.9,-0.2],[1.233,-26.4,0.3,-0.0],[1.25,-24.8,0.1,0.0],[1.267,-23.2,0.1,0.0],[1.283,-21.9,0.0,0.0],[1.3,-20.7,0.0,0.0],[1.317,-19.5,0.0,0.0],[1.333,-18.4,0.0,0.0],[1.35,-17.5,0.0,0.0],[1.367,-16.5,0.0,0.0],[1.383,-15.5,0.0,0.0],[1.4,-14.5,0.0,0.0],[1.417,-13.5,0.0,0.0],[1.433,-12.4,0.0,0.0],[1.45,-11.5,0.0,0.0],[1.467,-10.7,0.0,0.0],[1.483,-9.9,0.0,0.0],[1.5,-9.3,0.0,0.0],[1.517,-8.7,0.0,0.0],[1.533,-7.9,0.0,-0.0],[1.55,-7.3,0.0,-0.0],[1.567,-6.7,0.0,-0.0],[1.583,-6.3,0.0,-0.0],[1.6,-5.7,0.0,-0.0],[1.617,-5.1,0.0,-0.0],[1.633,-4.7,0.0,-0.0],[1.65,-4.3,0.0,-0.0],[1.667,-4.1,0.0,-0.1],[1.683,-3.9,0.0,-0.7],[1.7,-3.7,0.0,-1.3],[1.717,-3.3,0.0,-1.9],[1.733,-2.7,0.0,-2.2],[1.75,-2.3,0.0,-2.2],[1.767,-2.0,0.0,-2.2],[1.783,-1.8,0.0,-2.7],[1.8,-1.6,0.0,-3.3],[1.817,-1.7,0.0,-3.7],[1.833,-1.5,0.0,-4.3],[1.85,-1.3,0.0,-4.7],[1.867,-0.9,0.0,-5.1],[1.883,-0.7,0.0,-6.0],[1.9,-0.4,0.0,-6.9],[1.917,-0.0,0.0,-7.1],[1.933,0.2,0.0,-8.0],[1.95,0.2,0.0,-8.7],[1.967,0.2,0.0,-9.4],[1.983,0.2,0.0,-10.4],[2.0,0.1,0.0,-11.6],[2.017,0.0,0.0,-12.4],[2.033,-0.0,0.0,-13.6],[2.05,0.0,0.0,-14.4],[2.067,0.0,0.0,-15.6],[2.083,0.0,0.0,-16.4],[2.1,0.0,0.0,-17.4],[2.117,0.0,0.0,-18.5],[2.133,0.0,0.0,-20.3],[2.15,0.0,0.0,-21.7],[2.167,0.0,0.0,-23.3],[2.183,0.0,0.0,-24.7],[2.2,0.0,0.0,-26.1],[2.217,0.0,0.0,-27.8],[2.233,0.0,0.0,-30.0],[2.25,0.0,0.0,-32.0],[2.267,0.0,0.0,-34.0],[2.283,0.0,0.0,-36.0],[2.3,0.0,0.0,-38.0],[2.317,0.0,0.0,-39.8],[2.333,0.0,0.0,-42.1],[2.35,0.0,0.0,-44.7],[2.367,0.0,0.0,-47.1],[2.383,0.0,0.0,-50.0],[2.4,0.0,0.0,-52.7],[2.417,0.0,0.0,-55.2],[2.433,0.0,0.0,-58.7],[2.45,0.0,0.0,-62.0],[2.467,0.0,0.0,-65.1],[2.483,0.0,0.0,-68.7],[2.5,0.0,0.0,-72.1],[2.517,0.0,0.0,-75.8],[2.533,0.0,0.0,-80.0],[2.55,0.0,0.0,-83.8],[2.567,0.0,0.0,-88.1],[2.583,0.0,0.0,-92.5],[2.6,0.0,0.0,-97.2],[2.617,0.0,0.0,-102.5],[2.633,0.0,0.0,-108.1],[2.65,0.0,0.0,-113.8],[2.667,0.0,0.0,-119.8],[2.683,0.0,0.0,-125.9],[2.7,0.0,0.0,-132.6],[2.717,0.0,0.0,-139.9],[2.733,0.0,0.0,-147.8],[2.75,0.0,0.0,-155.8],[2.767,0.0,0.0,-163.7],[2.783,0.0,0.0,-172.7],[2.8,0.0,0.0,-182.4],[2.817,0.0,0.0,-192.9],[2.833,0.0,0.0,-204.4],[2.85,0.0,0.0,-216.5],[2.867,0.0,0.0,-229.4],[2.883,0.0,0.0,-244.3],[2.9,0.0,0.0,-260.1],[2.917,0.0,0.0,-277.5],[2.933,0.0,0.0,-296.8],[2.95,0.0,0.0,-317.3],[2.967,0.0,0.0,-340.2],[2.983,0.0,0.0,-364.9],[3.0,0.0,0.0,-390.9],[3.017,0.0,0.0,-418.5],[3.033,0.0,0.0,-446.4],[3.05,0.0,0.0,-473.3],[3.067,0.0,0.0,-499.7],[3.083,0.0,0.0,-524.8],[3.1,0.0,0.0,-547.6],[3.117,0.0,0.0,-569.2],[3.133,0.0,0.0,-589.1],[3.15,0.0,0.0,-607.3],[3.167,0.0,0.0,-624.1],[3.183,0.0,0.0,-640.0],[3.2,0.0,0.0,-654.2],[3.217,0.0,0.0,-667.6],[3.233,0.0,0.0,-680.3],[3.25,0.0,0.0,-692.3],[3.267,0.0,0.0,-703.4],[3.283,0.0,0.0,-714.1],[3.3,0.0,0.0,-724.4],[3.317,0.0,0.0,-734.1],[3.333,0.0,0.0,-743.4],[3.35,0.0,0.0,-752.1],[3.367,0.0,0.0,-760.2],[3.383,0.0,0.0,-768.2],[3.4,0.0,0.0,-776.1],[3.417,0.0,0.0,-783.2],[3.433,0.0,0.0,-790.2],[3.45,0.0,0.0,-796.9],[3.467,0.0,0.0,-803.3],[3.483,0.0,0.0,-810.1],[3.5,0.0,0.0,-816.1],[3.517,0.0,0.0,-821.3],[3.533,0.0,0.0,-826.9],[3.55,0.0,0.0,-832.0],[3.567,0.0,0.0,-837.3],[3.583,0.0,0.0,-842.8],[3.6,0.0,0.0,-847.3],[3.617,0.0,0.0,-852.0],[3.633,0.0,0.0,-856.9],[3.65,0.0,0.0,-861.3],[3.667,0.0,0.0,-865.9],[3.683,0.0,0.0,-870.2],[3.7,0.0,0.0,-874.0],[3.717,0.0,0.0,-878.2],[3.733,0.0,0.0,-881.9],[3.75,0.0,0.0,-885.3],[3.767,0.0,0.0,-888.7],[3.783,0.0,0.0,-892.3],[3.8,0.0,0.0,-895.7],[3.817,0.0,0.0,-899.5],[3.833,0.0,0.0,-902.6],[3.85,0.0,0.0,-905.6],[3.867,0.0,0.0,-908.4],[3.883,0.0,0.0,-911.6],[3.9,0.0,0.0,-914.6],[3.917,0.0,0.0,-917.3],[3.933,0.0,0.0,-920.0],[3.95,0.0,0.0,-922.9],[3.967,0.0,0.0,-925.1],[3.983,0.0,0.0,-928.0],[4.0,0.0,0.0,-930.9],[4.017,0.0,0.0,-933.3],[4.033,0.0,0.0,-935.9],[4.05,0.0,0.0,-938.2],[4.067,0.0,0.0,-940.0],[4.083,0.0,0.0,-942.0],[4.1,0.0,0.0,-944.0],[4.117,0.0,0.0,-946.0],[4.133,0.0,0.0,-948.0],[4.15,0.0,0.0,-950.0],[4.167,0.0,0.0,-952.0],[4.183,0.0,0.0,-954.0],[4.2,0.0,0.0,-956.0],[4.217,0.0,0.0,-958.0],[4.233,0.0,0.0,-960.0],[4.25,0.0,0.0,-962.0],[4.267,0.0,0.0,-964.2],[4.283,0.0,0.0,-965.9],[4.3,0.0,0.0,-967.3],[4.317,0.0,0.0,-968.7],[4.333,0.0,0.0,-970.3],[4.35,0.0,0.0,-971.7],[4.367,0.0,0.0,-973.3],[4.383,0.0,0.0,-974.9],[4.4,0.0,0.0,-976.0],[4.417,0.0,0.0,-977.1],[4.433,0.0,0.0,-978.9],[4.45,0.0,0.0,-980.0],[4.467,0.0,0.0,-981.3],[4.483,0.0,0.0,-982.6],[4.5,0.0,0.0,-983.6],[4.517,0.0,0.0,-984.4],[4.533,0.0,0.0,-985.6],[4.55,0.0,0.0,-986.4],[4.567,0.0,0.0,-987.6],[4.583,0.0,0.0,-988.4],[4.6,0.0,0.0,-989.6],[4.617,0.0,0.0,-990.4],[4.633,0.0,0.0,-991.6],[4.65,0.0,0.0,-992.4],[4.667,0.0,0.0,-993.6],[4.683,0.0,0.0,-994.6],[4.7,0.0,0.0,-995.5],[4.717,0.0,0.0,-995.7],[4.733,0.0,0.0,-996.3],[4.75,0.0,0.0,-996.7],[4.767,0.0,0.0,-997.3],[4.783,0.0,0.0,-997.7],[4.8,0.0,0.0,-998.3],[4.817,0.0,0.0,-998.7],[4.833,0.0,0.0,-999.3],[4.85,0.0,0.0,-999.7],[4.867,0.0,0.0,-1000.3],[4.883,0.0,0.0,-1000.7],[4.9,0.0,0.0,-1001.3],[4.917,0.0,0.0,-1001.9],[4.933,0.0,0.0,-1002.2],[4.95,0.0,0.0,-1002.2],[4.967,0.0,0.0,-1002.2],[4.983,0.0,0.0,-1002.7],[5.0,0.0,0.0,-1003.3],[5.017,0.0,0.0,-1003.9],[5.033,0.0,0.0,-1004.2],[5.05,0.0,0.0,-1004.2],[5.067,0.0,0.0,-1004.2],[5.083,0.0,0.0,-1004.2],[5.1,0.0,0.0,-1004.2],[5.117,0.0,0.0,-1004.2],[5.133,0.0,0.0,-1004.2],[5.15,0.0,0.0,-1004.2],[5.167,0.0,0.0,-1004.2],[5.183,0.0,0.0,-1004.2]]; // [t, cam.y, cam.d, cam.x] measured from r12 at 60 fps (card + face template tracking)

// ── 1. icon sprites + the wall ───────────────────────────────────────────────────────────────────────────────────────
const CIRCLE = 'M12 0a12 12 0 1 0 0 24a12 12 0 1 0 0-24z';
const RRECT = 'M5.5 0h13A5.5 5.5 0 0 1 24 5.5v13a5.5 5.5 0 0 1-5.5 5.5h-13A5.5 5.5 0 0 1 0 18.5v-13A5.5 5.5 0 0 1 5.5 0z';
const ICONS = {
  youtube:   { c: ['#FF6E8A', '#E3123C'], back: 'M9.545 15.568V8.432L15.818 12l-6.273 3.568z' },
  discord:   { c: ['#A9B3FF', '#5967F0'] },
  facebook:  { c: ['#55CCFF', '#1B86E3'], back: CIRCLE },
  twitch:    { c: ['#CBA0FF', '#7B33EA'], back: 'M6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0z' },
  snapchat:  { c: ['#FFFC8E', '#F2DF14'] },
  reddit:    { c: ['#FFB65A', '#FF5A0A'], back: CIRCLE },
  spotify:   { c: ['#67F090', '#19B152'], back: CIRCLE },
  tiktok:    { c: ['#4A4A4A', '#0A0A0A'], ghost: ['#25F4EE', '#FE2C55'] },
  x:         { c: ['#404040', '#000000'], plate: RRECT },
  instagram: { c: ['#FFD776', '#F5873A', '#D62976', '#7A38C9'], back: RRECT },
};
const SPR = {};
function iconSprite(id, sz) {
  const key = id + '|' + sz; if (SPR[key]) return SPR[key];
  const def = ICONS[id] || ICONS.youtube, d = ICON_D[id] || ICON_D.youtube, m = Math.ceil(sz * 0.17), N = sz + 2 * m, u = sz / 24;
  const c = mkc(N, N), x = cx2(c), P = new Path2D(d), Q = def.plate ? new Path2D(def.plate) : P;
  x.translate(m, m); x.scale(u, u); x.lineJoin = 'round'; x.lineCap = 'round';
  const rim = 1.25;
  // 1. white rim + soft white glow (the stickers glow on the board), holes behind the glyph stay white
  x.save(); x.shadowColor = 'rgba(255,255,255,0.95)'; x.shadowBlur = 6; x.strokeStyle = '#FFFFFF'; x.lineWidth = rim * 2; x.stroke(Q);
  x.restore();
  x.fillStyle = '#FFFFFF'; x.fill(Q); if (def.back) x.fill(new Path2D(def.back));
  // 2. brand colour with a vertical (or diagonal) gradient
  const g = def.c.length > 2 ? x.createLinearGradient(0, 24, 24, 0) : x.createLinearGradient(0, 0, 0, 24);
  def.c.forEach((col, i) => g.addColorStop(i / (def.c.length - 1), col));
  if (def.ghost) { x.save(); x.translate(-0.55, -0.35); x.fillStyle = def.ghost[0]; x.fill(P); x.translate(1.1, 0.7); x.fillStyle = def.ghost[1]; x.fill(P); x.restore(); }
  x.fillStyle = g; x.fill(def.plate ? Q : P);
  if (def.plate) { x.fillStyle = '#FFFFFF'; x.fill(P); }
  // 3. gloss: a pale cap on the upper half, a dark foot
  x.save(); x.clip(def.plate ? Q : P);
  const gl = x.createLinearGradient(0, 0, 0, 14); gl.addColorStop(0, 'rgba(255,255,255,0.62)'); gl.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = gl; x.fillRect(-2, -2, 28, 16);
  const ft = x.createLinearGradient(0, 14, 0, 24); ft.addColorStop(0, 'rgba(0,0,0,0)'); ft.addColorStop(1, 'rgba(0,0,0,0.28)'); x.fillStyle = ft; x.fillRect(-2, 14, 28, 12);
  x.strokeStyle = 'rgba(255,255,255,0.5)'; x.lineWidth = 0.8; x.stroke(def.plate ? Q : P);
  x.restore();
  return (SPR[key] = c);
}
// GEN.cobra_wall: the ochre board covered with glossy social-app stickers (world box p.w × p.h, texture at pw × ph)
GEN.cobra_wall = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c), k = pw / p.w, rr = U.rng('wall' + fin(p.seed, 5));
  const bd = p.board || ['#9A7226', '#6A4813', '#3B2508'];
  const g = x.createLinearGradient(0, 0, 0, ph); g.addColorStop(0, bd[1]); g.addColorStop(0.45, bd[0]); g.addColorStop(1, bd[1]);
  x.fillStyle = g; x.fillRect(0, 0, pw, ph);
  for (let i = 0; i < 26; i++) {                                    // uneven cardboard: big soft blotches
    const X = rr() * pw, Y = rr() * ph, R = (200 + rr() * 520) * k, gg = x.createRadialGradient(X, Y, 0, X, Y, R);
    gg.addColorStop(0, rr() < 0.5 ? 'rgba(255,214,120,0.10)' : 'rgba(40,20,0,0.12)'); gg.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = gg; x.fillRect(X - R, Y - R, 2 * R, 2 * R); }
  x.globalAlpha = 0.05; x.fillStyle = '#2A1600'; for (let X = 0; X < pw; X += 7 * k) x.fillRect(X, 0, 1.4 * k, ph); x.globalAlpha = 1;   // corrugation
  const n = Math.round(pw * ph / 2600);                              // fibres
  for (let i = 0; i < n; i++) { const X = rr() * pw, Y = rr() * ph, L = (3 + rr() * 9) * k, a = rr() * TAU;
    x.strokeStyle = rr() < 0.5 ? 'rgba(255,230,160,0.09)' : 'rgba(30,14,0,0.10)'; x.lineWidth = Math.max(1, 1.2 * k); x.beginPath(); x.moveTo(X, Y); x.lineTo(X + Math.cos(a) * L, Y + Math.sin(a) * L); x.stroke(); }
  const ids = p.icons || Object.keys(ICONS), gx = fin(p.grid && p.grid[0], 340), gy = fin(p.grid && p.grid[1], 292);
  const rows = Math.ceil(p.h / gy) + 1, cols = Math.ceil(p.w / gx) + 1, szr = p.icon_h || [150, 250], rot = fin(p.rot_deg, 14);
  const order = []; for (let r = 0; r < rows; r++) for (let q = 0; q < cols; q++) order.push([r, q]);
  let ic = 0; const sprites = {};
  for (const [r, q] of order) {
    const j = (a, kk) => (hsh(r * 131 + q, kk, fin(p.seed, 5)) - 0.5);
    const X = ((q + 0.5 + (r % 2) * 0.5) * gx + j(0, 1) * gx * 0.3) * k, Y = ((r + 0.5) * gy + j(0, 2) * gy * 0.3) * k;
    const id = ids[Math.floor(hsh(r * 977 + q * 13, 3, fin(p.seed, 5)) * ids.length * 7.31) % ids.length];
    const sz = mix(szr[0], szr[1], hsh(r, q, 9)) * k;
    if (!sprites[id]) sprites[id] = iconSprite(id, 300);
    const sp = sprites[id], s = sz / 300;
    x.save(); x.translate(X, Y); x.rotate(j(0, 4) * 2 * rot * DEG);
    x.shadowColor = 'rgba(0,0,0,0.55)'; x.shadowBlur = 32 * k; x.shadowOffsetY = 14 * k; x.shadowOffsetX = 5 * k;
    x.drawImage(sp, -sp.width * s / 2, -sp.height * s / 2, sp.width * s, sp.height * s);
    x.restore(); ic++;
  }
  return c;
};

SK.icon_wall_backdrop = {
  family: 'atmosphere', dur: 5.2, inputs: ['icon set (kit/icons)', 'board colour'],
  doc: 'A warm ochre board covered with big glossy social-app stickers (white glowing rims, soft shadows), slightly defocused; the world plane the camera whip-tilts and pans over (a farther plane than the cards: parallax 1.16).',
  params: { box: [-2160, -680, 3320, 2000], z: 1.16, board: ['#9A7226', '#6A4813', '#3B2508'], icons: null, grid: [340, 292], icon_h: [150, 250], rot_deg: 14, seed: 5, out: null },
  example: { skill: 'icon_wall_backdrop', t: 0, out: 7.0 },
  expand(n, E) {
    const b = n.box;
    return { layers: [{ id: n.id, kind: 'procedural', gen: 'cobra_wall', x: b[0] + b[2] / 2, y: b[1] + b[3] / 2, w: b[2], h: b[3], z: n.z, in: n.t, out: n.out == null ? undefined : n.out,
      board: n.board, icons: n.icons || undefined, grid: n.grid, icon_h: n.icon_h, rot_deg: n.rot_deg, seed: n.seed, opaque: true, tags: ['plate', 'wall'] }] };
  },
};

// ── 2. YouTube card (+ whip-tilt, + the card B rise) ────────────────────────────────────────────────────────────────
// measured r12 camera table rows [t, cam.y, cam.d, cam.x] → camera entries (absolute keys); fields: any of 'y d x'
function camRows(t0, from, to, fields) {
  const out = [];
  for (const r of CURVE_R12_CAM) { if (r[0] < from - 1e-6 || r[0] > to + 1e-6) continue;
    const e = { t: +(t0 + r[0]).toFixed(4), ease: 'linear' }; if (fields.includes('y')) e.y = r[1]; if (fields.includes('d')) e.d = r[2]; if (fields.includes('x')) e.x = r[3]; out.push(e); }
  return out;
}
SK.yt_card_rise = {
  family: 'intro', dur: 2.2, inputs: ['thumbnail image (16:9)', 'text:title', 'text:views', 'text:meta'],
  doc: 'A real YouTube video card (rounded thumbnail, white title, the view count in an orange box, "• channel", 3-dot menu) that sits in the world below the frame; the camera whip-tilts down the wall to it (r12 tracked curve, no overshoot, the dolly settles 1.12 → 1.0). Card B instead rises on its own (exp ease-out) while the carousel pan brings it in.',
  params: { src: 'card_a', title: 'What Made the SS United States SO Fast?', views: '1.1M views', meta: 'Oceanliner Designs', x: -30, y: -122, w: 996, aspect: 1.694,
    z: 1.0, corner: 22, title_size: 44, chip_size: 40, title_dy: 76, row_dy: 178, chip: '#F59E2B', whip: true, rise: null, out: null, tilt_deg: 0 },
  example: { skill: 'yt_card_rise', t: 0, src: 'card_a', title: 'What Made the SS United States SO Fast?', views: '1.1M views', meta: 'Oceanliner Designs' },
  expand(n, E) {
    const t = n.t, w = n.w, h = w / n.aspect, left = n.x - w / 2, top = n.y - h / 2, z = n.z, out = n.out == null ? undefined : n.out;
    const R = n.rise, tin = R ? t + R.t0 : t, L = [];
    let dyk = null;
    if (R) { const tref = t + R.ref_t, tend = tref + fin(R.until, 3.0);
      dyk = { dy: dense(tin, tend, tt => R.v0 * Math.exp(-(tt - tref) / R.tau)).concat([[tend + 0.02, 0, 'linear']]) }; }
    const ky = () => (dyk ? clone(dyk) : undefined);
    const base = { z, in: tin, out, tags: ['card'], rot: n.tilt_deg };
    const ts = fitSize('InterVar', n.title_size, 500, n.title, w * 0.97);
    const cy1 = top + h + n.title_dy, cy2 = top + h + n.row_dy, cs = n.chip_size;
    const vw = measure('InterVar', cs, 600, n.views) + 34, vh = cs * 1.72;
    L.push(Object.assign({}, base, { id: n.id + '_thumb', kind: 'image', src: n.src, x: n.x, y: n.y, w, h, border: { px: 1.4, color: 'rgba(255,255,255,0.30)', radius: n.corner },
      shadow: { blur: 46, dx: 0, dy: 24, alpha: 0.62 }, keys: ky() }));
    L.push(Object.assign({}, base, { id: n.id + '_title', kind: 'text', text: n.title, font: 'InterVar', weight: 500, size: ts, color: '#FFFFFF', align: 'left', anchor: [0, 0.5],
      x: left + 6, y: cy1, shadow: { alpha: 0.62, blur: 10, dy: 3 }, glow: { color: '#FFFFFF', px: 8, alpha: 0.16 }, dof: false, keys: ky(), order: 0 }));
    L.push(Object.assign({}, base, { id: n.id + '_chip', kind: 'rect', w: vw, h: vh, fill: n.chip, radius: 7, x: left + vw / 2, y: cy2, keys: ky() }));
    L.push(Object.assign({}, base, { id: n.id + '_views', kind: 'text', text: n.views, font: 'InterVar', weight: 600, size: cs, color: '#FFFFFF', align: 'left', anchor: [0, 0.5],
      x: left + 17, y: cy2, shadow: { alpha: 0.35, blur: 6, dy: 2 }, dof: false, keys: ky() }));
    L.push(Object.assign({}, base, { id: n.id + '_meta', kind: 'text', text: '•  ' + n.meta, font: 'InterVar', weight: 400, size: cs * 0.94, color: 'rgba(255,255,255,0.88)', align: 'left', anchor: [0, 0.5],
      x: left + vw + 22, y: cy2, shadow: { alpha: 0.5, blur: 8, dy: 3 }, dof: false, keys: ky() }));
    for (let i = 0; i < 3; i++) L.push(Object.assign({}, base, { id: `${n.id}_dot${i}`, kind: 'circle', w: 13, h: 13, fill: '#FFFFFF', x: left + w - 6, y: cy1 - 26 + i * 26, keys: ky() }));
    const camera = n.whip ? camRows(t, 0, 2.05, ['y', 'd', 'x']) : [];
    return { layers: L, camera, sfx: [{ t: +(t + 0.1).toFixed(3), sound: 'swoosh', db: -14 }] };
  },
};

SK.title_marker_box = {
  family: 'text', dur: 0.3, inputs: ['a card (yt_card_rise node id)'],
  doc: 'A solid red box wipes in left to right behind part of a card title (a word range) — white text stays on top; flags the controversial words.',
  params: { target: 'card_b', from_word: 0, to_word: 3, color: '#E0182D', pad: [12, 6], dur: 0.3, ease: 'outCubic', height: 1.5 },
  example: { skill: 'title_marker_box', t: 4.0, target: 'card_b', from_word: 0, to_word: 3 },
  expand(n, E) {
    const T = E.find(n.target + '_title')[0]; if (!T) return {};
    const words = String(T.text).split(' '), i0 = n.from_word, i1 = Math.min(words.length - 1, n.to_word);
    const pre = words.slice(0, i0).join(' ') + (i0 ? ' ' : ''), sel = words.slice(i0, i1 + 1).join(' ');
    const x0 = T.x + measure('InterVar', T.size, T.weight, pre), bw = measure('InterVar', T.size, T.weight, sel) + 2 * n.pad[0], bh = T.size * n.height;
    return { layers: [{ id: n.id, kind: 'redact', fill: n.color, w: bw, h: bh, x: x0 - n.pad[0] + bw / 2, y: T.y, z: T.z + 0.0005, in: n.t, out: T.out === Infinity ? undefined : T.out,
      draw: { t0: n.t, dur: n.dur, ease: n.ease }, keys: clone(T.keys) || undefined, tags: ['card', 'fx'] }], sfx: [{ t: n.t, sound: 'marker', db: -15 }] };
  },
};

SK.carousel_pan = {
  family: 'camera', dur: 3.5, inputs: ['card A on screen', 'card B (a second yt_card_rise with a rise)'],
  doc: 'The camera pans left along the wall (r12 tracked curve: slow exponential build from 1.8 s, peak 0.81 W/s at 3.05 s, 0.52 W in all, long ease-out): card A slides off right, the wall (a farther plane) moves less.',
  params: { from: 1.5, to: 5.2 },
  example: { skill: 'carousel_pan', t: 0 },
  expand(n, E) { return { camera: camRows(n.t, n.from, n.to, ['x']), sfx: [{ t: +(n.t + 2.62).toFixed(3), sound: 'whoosh_deep', db: -12 }] }; },
};

// ── 3. dim + rain ────────────────────────────────────────────────────────────────────────────────────────────────────
SK.cobra_dim = {
  family: 'grade', dur: 0.8, inputs: [],
  doc: 'The world (wall + cards) darkens, loses colour and goes soft in 0.8 s — two fills (black, then a grey "saturation" fill) plus a blur ramp on the tagged plates; later objects (z < the fill) stay undimmed. r12 variant of mood_dim: luma −50 %, sat 0.33, blur 2.5 → 8 px.',
  params: { to_brightness: 0.5, to_saturation: 0.33, blur_to: 8, targets: ['wall', 'card'], z: 0.97, curve: 'linear', out: null },
  example: { skill: 'cobra_dim', t: 5.2 },
  expand(n, E) {
    const t = n.t, t1 = t + n.dur, L = [], out = n.out == null ? undefined : n.out;
    L.push({ id: n.id + '_dim', kind: 'fill', color: '#000000', z: n.z, in: t, out, tags: ['grade'], keys: { op: [[t, 0], [t1, 1 - n.to_brightness, n.curve]] } });
    if (n.to_saturation < 1) L.push({ id: n.id + '_desat', kind: 'fill', color: '#808080', blend: 'saturation', z: n.z + 0.0004, in: t, out, tags: ['grade'], keys: { op: [[t, 0], [t1, 1 - n.to_saturation, n.curve]] } });
    if (n.blur_to > 0) for (const tag of n.targets) for (const T of E.find(tag, t)) if (T.kind === 'image' || T.kind === 'procedural') {
      const b0 = 0; E.keys(T, 'blur', [[t, b0], [t1, n.blur_to, n.curve]]); }
    return { layers: L, sfx: [{ t, sound: 'sub_drop', db: -16 }] };
  },
};

SK.rain_streaks = {
  family: 'atmosphere', dur: 1.4, inputs: [],
  doc: 'Thin pale diagonal rain lines fall fast over a darkened scene (a screen-space canvas drawn from a per-drop hash: pure function of t).',
  params: { n: 120, len: [40, 90], width: [1, 2], angle_deg: 15, speed_h: 1.8, alpha: [0.1, 0.16], fade: 0.3, seed: 3, until: null, z: 0.9 },
  example: { skill: 'rain_streaks', t: 5.5, until: 6.9 },
  expand(n, E) {
    const t0 = n.t, t1 = n.until != null ? +n.until : t0 + n.dur, tan = Math.tan(n.angle_deg * DEG), sn = Math.sin(n.angle_deg * DEG), cs = Math.cos(n.angle_deg * DEG);
    const drops = []; for (let i = 0; i < n.n; i++) drops.push({ u: hsh(i, 1, n.seed), ph: hsh(i, 2, n.seed), len: mix(n.len[0], n.len[1], hsh(i, 3, n.seed)), wd: mix(n.width[0], n.width[1], hsh(i, 4, n.seed)),
      a: mix(n.alpha[0], n.alpha[1], hsh(i, 5, n.seed)), sp: 0.85 + 0.3 * hsh(i, 6, n.seed) });
    const draw = (t, x, pw, ph, L, k) => {
      x.scale(k, k); x.lineCap = 'round'; x.strokeStyle = '#FFFFFF';
      for (const d of drops) {
        const y = (((d.ph + (t - t0) * n.speed_h * d.sp / 1.2) % 1 + 1) % 1) * 1.2 * H - 0.1 * H, X = d.u * (W + H * tan) - H * tan * 0.5 + tan * y;
        x.globalAlpha = d.a; x.lineWidth = d.wd; x.beginPath(); x.moveTo(X, y); x.lineTo(X - sn * d.len, y - cs * d.len); x.stroke();
      }
    };
    return { layers: [dynLayer({ id: n.id, space: 'screen', w: W, h: H, z: n.z, in: t0, out: t1, fade_in: n.fade, fade_out: n.fade, blend: 'screen', draw, tags: ['fx', 'rain'] })],
      sfx: [{ t: t0, sound: 'wind', db: -18, dur: +(t1 - t0).toFixed(2) }] };
  },
};

// ── 4. the cracked object ────────────────────────────────────────────────────────────────────────────────────────────
// GEN.cobra_cracked: the cut-out (RGBA picture p.src), a pink rim glow around its alpha and black lightning cracks with a light
// edge clipped to it. The canvas is the picture plus p.pad (world px) on every side.
GEN.cobra_cracked = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c), k = pw / p.w, pad = p.pad * k, iw = pw - 2 * pad, ih = ph - 2 * pad, el = imgEl(p.src), rr = U.rng('crack' + (p.seed || 1));
  if (!el) { x.fillStyle = '#7a7a7a'; x.fillRect(pad, pad, iw, ih); return c; }
  x.save(); x.shadowColor = p.rim || '#FF4FA0'; x.shadowBlur = fin(p.rim_px, 7) * 2.2 * k; x.drawImage(el, pad, pad, iw, ih); x.drawImage(el, pad, pad, iw, ih); x.restore();
  x.drawImage(el, pad, pad, iw, ih);
  const cr = mkc(pw, ph), cx_ = cx2(cr), N = Math.round(fin(p.crack_count, 6)), bb = (S.image_info && S.image_info[p.src] && S.image_info[p.src].bbox) || [0, 0, 1, 1];
  const bx0 = pad + bb[0] * iw, by0 = pad + bb[1] * ih, bw = (bb[2] - bb[0]) * iw, bh = (bb[3] - bb[1]) * ih;
  cx_.lineCap = 'round'; cx_.lineJoin = 'round';
  for (let i = 0; i < N; i++) {
    let X = bx0 + bw * (0.1 + 0.8 * rr()), Y = by0 + bh * (0.05 + 0.55 * rr()), a = Math.PI / 2 + (rr() - 0.5) * 1.6;
    const pts = [[X, Y]], segs = 8 + Math.floor(rr() * 7), step = bh * (0.9 / segs);
    for (let s = 0; s < segs; s++) { a += (rr() - 0.5) * 0.9; X += Math.cos(a) * step * (0.6 + rr() * 0.8); Y += Math.sin(a) * step * (0.6 + rr() * 0.8); pts.push([X, Y]); }
    for (const [col, w, off] of [['rgba(255,255,255,0.55)', 1.3 * k, 0.8 * k], ['rgba(8,6,10,0.95)', 3.2 * k, 0]]) {
      cx_.strokeStyle = col; cx_.lineWidth = w; cx_.beginPath(); pts.forEach((q, j) => j ? cx_.lineTo(q[0] + off, q[1] + off) : cx_.moveTo(q[0] + off, q[1] + off)); cx_.stroke(); }
  }
  cx_.globalCompositeOperation = 'destination-in'; cx_.drawImage(el, pad, pad, iw, ih);          // only on the object
  x.drawImage(cr, 0, 0);
  return c;
};
SK.cracked_object_rise = {
  family: 'photo', dur: 1.4, inputs: ['cut-out object (RGBA, cropped to its bbox)'],
  doc: 'The story\'s object (a ship, a product, a logo) rises from below into the darkened rainy world, already covered with dark crack lines and outlined by a thin pink glow — an expo ease-out then a slow creep up.',
  params: { src: 'ship_color', x: 0, y: -40, w: 1280, rise: 760, tau: 0.25, creep_h: 0.03, rot_deg: -4, z: 0.95, rim: '#FF4FA0', rim_px: 7, crack_count: 6, pad: 26, until: null, seed: 4, dim_rim: 1 },
  example: { skill: 'cracked_object_rise', t: 5.45, src: 'ship_color' },
  expand(n, E) {
    const t = n.t, im = E.img(n.src), asp = im ? im.aspect : 2.5, w = n.w, h = w / asp, out = n.until != null ? +n.until : undefined;
    const L = { id: n.id, kind: 'procedural', gen: 'cobra_cracked', src: n.src, x: n.x, y: n.y, w: w + 2 * n.pad, h: h + 2 * n.pad, pad: n.pad, z: n.z, rot: n.rot_deg, in: t, out,
      rim: n.rim, rim_px: n.rim_px, crack_count: n.crack_count, seed: n.seed, dof: false, tags: ['subject', 'cracked'],
      keys: { dy: dense(t, t + 2.6, tt => n.rise * Math.exp(-(tt - t) / n.tau) - n.creep_h * H * Math.max(0, tt - t - 0.3)) } };
    return { layers: [L], sfx: [{ t: +(t + 0.05).toFixed(3), sound: 'boom_tail', db: -10 }, { t: +(t + 0.05).toFixed(3), sound: 'whoosh_deep', db: -14 }] };
  },
};

// ── 5. black dip + iris reveal + pull-back ───────────────────────────────────────────────────────────────────────────
SK.cobra_dip = {
  family: 'transition', dur: 0.9, inputs: [],
  doc: 'The dark rainy scene sinks to full black (0.8 s, smooth), holds a beat and SNAPS off when the iris starts; ends every layer made earlier (they are hidden) and resets the camera to the origin on the black frame.',
  params: { fade_s: 0.8, hold_s: 0.1, end_layers: true, reset_camera: true },
  example: { skill: 'cobra_dip', t: 6.2 },
  expand(n, E) {
    const a = n.t + n.fade_s, b = a + n.hold_s;
    if (n.end_layers) E.endAll(b - 0.01, 0);
    const post = { black: [[n.t, null], [a, 1, 'smooth'], [b, 1, 'linear'], [b + 0.001, 0, 'hold']] };
    const camera = n.reset_camera ? [{ t: b - 0.02, x: 0, y: 0, d: 0, zoom: 1, ease: 'hold' }] : [];
    return { post, camera, sfx: [] };
  },
};

SK.iris_photo_reveal = {
  family: 'transition', dur: 1.2, inputs: ['photo (cover-fitted, explicit size)'],
  doc: 'From black a soft circular spotlight opens on a real photo (radius keys, ease-out), its edge briefly glowing warm yellow, while the photo pulls back from 1.52× to its full frame (exp decay τ 0.3 s).',
  params: { src: 'photo', focus: [0.5, 0.2], iris: [0.5, 0.5], r_h: [[0, 0], [0.07, 0.2], [0.23, 0.5], [0.32, 0.65], [0.5, 1.75]], feather_h: 0.12, rim: '#FFC94A', rim_alpha: 0.5, rim_t: [0.2, 0.35],
    scale_from: 1.52, scale_to: 1.0, pull_t0: 0.2, pull_tau: 0.3, until: null, margin: 1.06 },
  example: { skill: 'iris_photo_reveal', t: 7.1, src: 'photo' },
  expand(n, E) {
    const t = n.t, im = E.img(n.src), asp = im ? im.aspect : 1.5, w = Math.max(W, H * asp) * n.margin, h = w / asp;
    const sx = w - W, sy = h - H, X = sx * (0.5 - n.focus[0]), Y = sy * (0.5 - n.focus[1]), out = n.until != null ? +n.until : undefined;
    const half = Math.hypot(W, H) / 2, rk = pchip(n.r_h.map(a => [a[0], a[1] * H / half]));
    const rkeys = dense(t, t + n.r_h[n.r_h.length - 1][0], tt => rk(tt - t));
    const photo = { id: n.id, kind: 'image', src: n.src, x: X, y: Y, w, h, z: 1, in: t, out, dof: false, tags: ['photo', 'bg'],
      mask: { type: 'iris', cx: n.iris[0], cy: n.iris[1], r: rkeys, feather: n.feather_h * H } };
    const ring = dynLayer({ id: n.id + '_rim', space: 'screen', w: W, h: H, z: 0.99, in: t, out: t + n.dur, blend: 'lighter', tags: ['fx'],
      draw: (tt, x, pw, ph, L, k) => {
        const u = sg(tt, t + n.rim_t[0], t + n.rim_t[1]); if (u <= 0 || u >= 1) return;
        const a = n.rim_alpha * Math.sin(Math.PI * u), r = rk(tt - t) * half, cxp = n.iris[0] * W, cyp = n.iris[1] * H, g = 0.05 * H;
        x.scale(k, k); const gr = x.createRadialGradient(cxp, cyp, Math.max(0, r - g * 1.4), cxp, cyp, r + g * 1.4);
        const q = U.rgb(n.rim); gr.addColorStop(0, `rgba(${q[0]},${q[1]},${q[2]},0)`); gr.addColorStop(0.5, `rgba(${q[0]},${q[1]},${q[2]},${a})`); gr.addColorStop(1, `rgba(${q[0]},${q[1]},${q[2]},0)`);
        x.fillStyle = gr; x.fillRect(cxp - r - g * 2, cyp - r - g * 2, 2 * (r + g * 2), 2 * (r + g * 2)); } });
    const t1 = t + n.pull_t0;
    const camera = [{ t, zoom: n.scale_from, ease: 'hold' }].concat(dense(t1, t1 + 1.6, tt => n.scale_to + (n.scale_from - n.scale_to) * Math.exp(-(tt - t1) / n.pull_tau)).map(a => ({ t: a[0], zoom: a[1], ease: 'linear' })));
    return { layers: [photo, ring], camera, sfx: [{ t: +(t + 0.18).toFixed(3), sound: 'swoosh', db: -16 }, { t: +(t + 0.62).toFixed(3), sound: 'impact', db: -16 }] };
  },
};

// ── 6. grade swing: duotone variants of a photo layer, cross-faded on the beat ──────────────────────────────────────
// GEN.cobra_duo: the picture mapped luminance → shadow..high colour, blended `mix` with the original (a per-layer grade, so
// cut-outs drawn above it stay in natural colour)
GEN.cobra_duo = (p, pw, ph) => {
  const el = imgEl(p.src), c = mkc(pw, ph), x = cx2(c);
  if (!el) { x.fillStyle = '#333'; x.fillRect(0, 0, pw, ph); return c; }
  x.drawImage(el, 0, 0, pw, ph);
  const d = x.getImageData(0, 0, pw, ph), a = d.data, s = U.rgb(p.shadow), h = U.rgb(p.high), g = fin(p.gamma, 0.9), m = fin(p.mix, 0.85), ct = fin(p.contrast, 1.0), sat = fin(p.sat, 1.0);
  for (let i = 0; i < a.length; i += 4) {
    let L = (0.299 * a[i] + 0.587 * a[i + 1] + 0.114 * a[i + 2]) / 255; L = cl((L - 0.5) * ct + 0.5); const q = Math.pow(L, g);
    let r = s[0] + (h[0] - s[0]) * q, gg = s[1] + (h[1] - s[1]) * q, b = s[2] + (h[2] - s[2]) * q;
    const mu = (r + gg + b) / 3; r = mu + (r - mu) * sat; gg = mu + (gg - mu) * sat; b = mu + (b - mu) * sat;
    a[i] = a[i] * (1 - m) + r * m; a[i + 1] = a[i + 1] * (1 - m) + gg * m; a[i + 2] = a[i + 2] * (1 - m) + b * m;
  }
  x.putImageData(d, 0, 0);
  return c;
};
SK.grade_swing = {
  family: 'grade', dur: 0.4, inputs: ['the photo layer to grade (explicit w/h, e.g. made by iris_photo_reveal)'],
  doc: 'The whole picture swings to a new colour world in a third of a second on a beat: warm photo → acid-green money duotone (shadow #062A22 → #C8FF6A); later → magenta-red loss duotone (#3A0614 → #FF9AB0). A per-layer duotone (variants of the photo cross-faded), so cut-outs above stay in natural colour.',
  params: { target: 'photo', to: 'green', shadow: null, high: null, sat: 1.3, gamma: 0.9, mix: 0.85, contrast: 1.0, dur: 0.3 },
  example: { skill: 'grade_swing', t: 8.4, target: 'photo', to: 'green' },
  expand(n, E) {
    const T = E.find(n.target)[0]; if (!T || !T.src) return {};
    const P = { green: ['#062A22', '#C8FF6A'], red: ['#3A0614', '#FF9AB0'], sepia: ['#1E1208', '#F2D9A8'], blue: ['#04102A', '#9CC8FF'] }[n.to] || ['#101010', '#F0F0F0'];
    const L = { id: n.id, kind: 'procedural', gen: 'cobra_duo', src: T.src, shadow: n.shadow || P[0], high: n.high || P[1], sat: n.sat, gamma: n.gamma, mix: n.mix, contrast: n.contrast,
      x: T.x, y: T.y, w: T.w, h: T.h, z: T.z, in: n.t, out: isFinite(T.out) ? T.out : undefined, fade_in: n.dur, fade_ease: 'smooth', opaque: true, dof: false, tags: ['photo', 'bg', 'duo'] };
    return { layers: [L], sfx: [{ t: n.t, sound: 'impact', db: -14 }] };
  },
};

// ── 7. the neon coin: front (ridged rim, ring text, embossed glyph), back (the story's object inside the translucent coin),
//       spring rise, flip about the vertical axis, lightning cracks, shards that separate a little and HOLD, green → pink ─────
const SCHEMES = {
  green: { hi: '#E8FFB0', mid: '#5BD43A', lo: '#0E5A1A', glow: '#7DFF6A', rimhi: '#F4FFC8', rimlo: '#2E9B2A' },
  pink:  { hi: '#FFE9EE', mid: '#FF9AB0', lo: '#6E1428', glow: '#FF7A9C', rimhi: '#FFF0F3', rimlo: '#C45A78' },
};
function ringText(x, text, cx, cy, r, size, col, shCol) {
  x.save(); x.translate(cx, cy); x.font = `700 ${size}px "InterVar", "Inter", sans-serif`; x.textAlign = 'center'; x.textBaseline = 'middle';
  const chars = [...text], w = chars.map(ch => Math.max(size * 0.28, x.measureText(ch).width)), tot = w.reduce((a, b) => a + b, 0); let a0 = -Math.PI / 2;
  chars.forEach((ch, i) => { const da = w[i] / tot * TAU, a = a0 + da / 2; a0 += da;
    x.save(); x.rotate(a + Math.PI / 2); x.translate(0, -r); x.fillStyle = shCol; x.fillText(ch, size * 0.03, size * 0.045); x.fillStyle = col; x.fillText(ch, 0, 0); x.restore(); });
  x.restore();
}
function drawFace(x, cx, cy, R, sc, side, o) {
  x.save(); x.beginPath(); x.arc(cx, cy, R * 0.985, 0, TAU); x.clip();
  const g = x.createRadialGradient(cx - R * 0.25, cy - R * 0.3, R * 0.05, cx, cy, R); g.addColorStop(0, sc.hi); g.addColorStop(0.55, sc.mid); g.addColorStop(1, sc.lo);
  x.globalAlpha = 0.38; x.fillStyle = g; x.fillRect(cx - R, cy - R, 2 * R, 2 * R); x.globalAlpha = 1;
  x.strokeStyle = sc.hi; x.globalAlpha = 0.28; for (const f of [0.6, 0.5, 0.4]) { x.lineWidth = R * 0.006; x.beginPath(); x.arc(cx, cy, R * f, 0, TAU); x.stroke(); }
  for (let i = 0; i < 24; i++) { const a = i / 24 * TAU; x.lineWidth = R * 0.005; x.beginPath(); x.moveTo(cx + Math.cos(a) * R * 0.4, cy + Math.sin(a) * R * 0.4); x.lineTo(cx + Math.cos(a) * R * 0.6, cy + Math.sin(a) * R * 0.6); x.stroke(); }
  x.globalAlpha = 1; x.restore();
  const N = 72, rr = R * 0.955, pl = R * 0.075, ph = TAU * rr / N * 0.6;                               // ridged rim: 72 pills
  const rg = x.createLinearGradient(0, -R, 0, R); rg.addColorStop(0, sc.rimhi); rg.addColorStop(1, sc.rimlo);
  for (let i = 0; i < N; i++) { const a = i / N * TAU; x.save(); x.translate(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr); x.rotate(a);
    x.globalAlpha = 0.93; x.fillStyle = rg; x.beginPath(); x.roundRect(-pl / 2, -ph / 2, pl, ph, ph * 0.4); x.fill(); x.globalAlpha = 0.7; x.strokeStyle = sc.rimhi; x.lineWidth = R * 0.004; x.stroke(); x.restore(); }
  x.globalAlpha = 1; x.lineWidth = R * 0.02; x.strokeStyle = sc.rimhi; x.beginPath(); x.arc(cx, cy, R * 0.99, 0, TAU); x.stroke();
  x.lineWidth = R * 0.011; x.strokeStyle = sc.rimlo; x.beginPath(); x.arc(cx, cy, R * 0.9, 0, TAU); x.stroke();
  if (o.ring) ringText(x, o.ring, cx, cy, R * 0.8, R * 0.074, sc.hi, sc.lo);
  x.globalAlpha = 0.85; x.lineWidth = R * 0.012; x.strokeStyle = sc.hi; x.beginPath(); x.arc(cx, cy, R * 0.695, 0, TAU); x.stroke(); x.globalAlpha = 1;
  if (side === 'front') {                                                                                // embossed glyph
    x.font = `800 ${R * 1.08}px "InterVar", "Inter", sans-serif`; x.textAlign = 'center'; x.textBaseline = 'middle'; const gy = cy + R * 0.045;
    x.fillStyle = sc.lo; x.globalAlpha = 0.9; x.fillText(o.glyph || '$', cx + R * 0.02, gy + R * 0.03); x.fillStyle = sc.hi; x.globalAlpha = 0.95; x.fillText(o.glyph || '$', cx - R * 0.015, gy - R * 0.02);
    const gg = x.createLinearGradient(0, cy - R * 0.5, 0, cy + R * 0.5); gg.addColorStop(0, sc.hi); gg.addColorStop(1, sc.mid); x.globalAlpha = 1; x.fillStyle = gg; x.fillText(o.glyph || '$', cx, gy);
  } else if (o.back) {                                                                                   // the object inside the coin
    // CONTAIN-fit inside the coin + clip to its face (2026-10-15, Robin: a tall picture was width-fitted, overflowed the coin and
    // got chopped flat by the face canvas — "nikdy"): the longer side is 1.24 R, everything stays inside the rim
    const im = o.back, a = im.width / im.height, S = R * 1.24, w = a >= 1 ? S : S * a, h = a >= 1 ? S / a : S;
    x.save(); x.beginPath(); x.arc(cx, cy, R * 0.9, 0, TAU); x.clip(); x.translate(cx, cy + R * 0.02); x.rotate(-9 * DEG);
    x.shadowColor = 'rgba(0,0,0,0.45)'; x.shadowBlur = R * 0.05; x.shadowOffsetY = R * 0.02; x.drawImage(im, -w / 2, -h / 2, w, h); x.restore();
  }
  x.save(); x.beginPath(); x.arc(cx, cy, R * 0.985, 0, TAU); x.clip();                                  // gloss
  const gl = x.createLinearGradient(cx - R, cy - R, cx + R * 0.2, cy + R * 0.3); gl.addColorStop(0, 'rgba(255,255,255,0.30)'); gl.addColorStop(0.5, 'rgba(255,255,255,0.06)'); gl.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = gl; x.fillRect(cx - R, cy - R, 2 * R, 2 * R); x.restore();
}
function glowSprite(R, col) {
  const q = U.rgb(col), N = Math.ceil(R * 3.2), c = mkc(N, N), x = cx2(c), m = N / 2, g = x.createRadialGradient(m, m, 0, m, m, m);
  const st = (r, a) => g.addColorStop(cl(r * R / m), `rgba(${q[0]},${q[1]},${q[2]},${a})`);
  st(0, 0); st(0.86, 0.1); st(0.97, 0.45); st(1.04, 0.62); st(1.25, 0.2); st(1.55, 0.0); g.addColorStop(1, `rgba(${q[0]},${q[1]},${q[2]},0)`);
  x.fillStyle = g; x.fillRect(0, 0, N, N); return c;
}
// small spinning background coins (particle type 'coins'): the translucent face only
function coinSprite(name) {
  const sc = SCHEMES[name] || SCHEMES.green, c = mkc(256, 256), x = cx2(c); drawFace(x, 128, 128, 118, sc, 'front', { ring: 'UNITED STATES · WEALTH · PROSPERITY · ', glyph: '$' }); return c;
}
PDEF.coins = { speed: [30, 80], dir: -90, sway: 18, hz: [0.08, 0.3], spin: [0, 0], flip: true, size: [70, 260], colors: ['green'], alpha: [0.25, 0.65], blend: 'source-over', z: [0.4, 1.6], sprite: (c, i) => coinSprite(c) };

// crack network + shards, in coin-local px (origin = the centre), built once per coin
function buildShards(R, seed, n) {
  const rr = U.rng('shards' + seed), P = [-0.08 * R, -0.05 * R], cracks = [], base = [];
  for (let k = 0; k < n; k++) base.push(k / n * TAU + (rr() - 0.5) * 0.45 - Math.PI * 0.62);
  for (let k = 0; k < n; k++) {
    let a = base[k], X = P[0], Y = P[1]; const pts = [[X, Y]];
    while (Math.hypot(X, Y) < R * 1.04) { const st = R * (0.12 + rr() * 0.1); a += (rr() - 0.5) * 0.5; X += Math.cos(a) * st; Y += Math.sin(a) * st; pts.push([X, Y]); }
    const e = pts[pts.length - 1], f = R * 1.02 / Math.hypot(e[0], e[1]); pts[pts.length - 1] = [e[0] * f, e[1] * f];
    cracks.push(pts);
  }
  const shards = [], splits = [];
  const arc = (p0, p1) => { let a0 = Math.atan2(p0[1], p0[0]), a1 = Math.atan2(p1[1], p1[0]); while (a1 < a0) a1 += TAU; const out = [], m = Math.max(2, Math.ceil((a1 - a0) / 0.25)); for (let i = 1; i < m; i++) { const a = a0 + (a1 - a0) * i / m; out.push([Math.cos(a) * R * 1.02, Math.sin(a) * R * 1.02]); } return out; };
  for (let k = 0; k < n; k++) {
    const A = cracks[k], B = cracks[(k + 1) % n], ra = R * (0.45 + rr() * 0.2), ia = A.findIndex((p, i) => i > 0 && Math.hypot(p[0], p[1]) >= ra) , ib = B.findIndex((p, i) => i > 0 && Math.hypot(p[0], p[1]) >= ra * (0.9 + rr() * 0.2));
    if (rr() < 0.55 && ia > 0 && ib > 0 && ia < A.length - 1 && ib < B.length - 1) {                     // inner + outer
      shards.push(A.slice(0, ia + 1).concat(B.slice(0, ib + 1).reverse()));
      shards.push(A.slice(ia).concat(arc(A[A.length - 1], B[B.length - 1])).concat(B.slice(ib).reverse()));
      splits.push([A[ia], B[ib]]);
    } else shards.push(A.concat(arc(A[A.length - 1], B[B.length - 1])).concat(B.slice().reverse()));
  }
  const info = shards.map(poly => { let gx = 0, gy = 0; for (const p of poly) { gx += p[0]; gy += p[1]; } gx /= poly.length; gy /= poly.length;
    const dx = gx - P[0], dy = gy - P[1], dl = Math.hypot(dx, dy) || 1; return { poly, g: [gx, gy], dir: [dx / dl, dy / dl], d: rr(), r: rr() * 2 - 1 }; });
  let top = 0; info.forEach((s, i) => { if (s.g[1] < info[top].g[1]) top = i; }); info[top].top = true;
  return { P, cracks, shards: info, splits };
}
function partialStroke(x, pts, frac) {
  let tot = 0; for (let i = 1; i < pts.length; i++) tot += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  let want = tot * cl(frac), acc = 0; x.beginPath(); x.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length && want > 0; i++) { const l = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    if (l <= want) { x.lineTo(pts[i][0], pts[i][1]); want -= l; } else { const f = want / l; x.lineTo(pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * f, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * f); want = 0; } }
  x.stroke();
}
function coinPose(t, C) {
  let th = 0; for (const f of C.flips) th += Math.PI * inOutCub((t - f.t0) / f.dur);
  const c = Math.cos(th);
  return { th, sx: Math.abs(c), side: c >= 0 ? 'front' : 'back', pink: C.pink ? sstep(C.pink.t0, C.pink.t0 + C.pink.dur, t) : 0,
    crack: C.crack ? cl((t - C.crack.t0) / C.crack.dur) : 0, shat: C.shatter ? cl((t - C.shatter.t0) / C.shatter.dur) : -1, since: C.shatter ? t - C.shatter.t0 - C.shatter.dur : -1,
    flipping: C.flips.some(f => t > f.t0 && t < f.t0 + f.dur) };
}
function drawCoin(t, x, pw, ph, L, k) {
  const C = L.coin, R = C.R * k, cx = pw / 2, cy = ph / 2;
  if (!C.cache) {                                                                                         // faces, glows, shards: built once at the texture's size
    const F = Math.ceil(R * 2.1), mk = (sc, side) => { const c = mkc(F, F), q = cx2(c); drawFace(q, F / 2, F / 2, R, SCHEMES[sc], side, { ring: C.ring, glyph: C.glyph, back: C.back ? imgEl(C.back) : null }); return c; };
    C.cache = { F, green: { front: mk('green', 'front'), back: mk('green', 'back') }, pink: { front: mk('pink', 'front'), back: mk('pink', 'back') },
      glowG: glowSprite(R, SCHEMES.green.glow), glowP: glowSprite(R, SCHEMES.pink.glow), geo: buildShards(R, C.seed || 1, C.shards || 7) };
  }
  const K = C.cache, F = K.F, pose = coinPose(t, C), sy = C.sy || 1;
  const sxE = Math.max(pose.sx, Math.min(1, (C.edge_px || 10) * k / (2 * R)));
  const glowA = 0.85 * (pose.shat >= 0 ? 0.75 : 1);
  x.save(); x.translate(cx, cy); x.scale(1, sy);
  x.globalCompositeOperation = 'lighter';
  for (const [sp, a] of [[K.glowG, 1 - pose.pink], [K.glowP, pose.pink]]) if (a > 0.01) { x.globalAlpha = glowA * a * (0.55 + 0.45 * sxE); const gw = sp.width * (0.35 + 0.65 * sxE); x.drawImage(sp, -gw / 2, -sp.height / 2, gw, sp.height); }
  x.globalCompositeOperation = 'source-over'; x.globalAlpha = 1;
  if (pose.shat < 0 || pose.crack < 1) {
    // intact: the (possibly flipping) face; supersampled while it turns fast
    const ns = pose.flipping ? 5 : 1;
    for (let s = 0; s < ns; s++) {
      const tt = ns > 1 ? t + (s - (ns - 1) / 2) * 0.0042 : t, ps = ns > 1 ? coinPose(tt, C) : pose, sw = Math.max(ps.sx, Math.min(1, (C.edge_px || 10) * k / (2 * R)));
      x.save(); x.scale(sw, 1); x.globalAlpha = ns > 1 ? 1 / ns : 1;
      for (const [sc, a] of [['green', 1 - ps.pink], ['pink', ps.pink]]) if (a > 0.01) { x.globalAlpha = (ns > 1 ? 1 / ns : 1) * a; x.drawImage(K[sc][ps.side], -F / 2, -F / 2); }
      x.restore();
    }
    x.globalAlpha = 1;
    if (pose.sx < 0.05) { x.fillStyle = 'rgba(190,255,150,0.9)'; x.shadowColor = SCHEMES.green.glow; x.shadowBlur = 24 * k; x.fillRect(-(C.edge_px || 10) * k / 2, -R * 0.99, (C.edge_px || 10) * k, 1.98 * R); x.shadowBlur = 0; }
    if (pose.crack > 0 && pose.crack < 1.0001 && pose.shat < 0.001) {                                      // cracks race over the face
      x.save(); x.beginPath(); x.arc(0, 0, R * 0.99, 0, TAU); x.clip(); x.lineCap = 'round'; x.lineJoin = 'round';
      K.geo.cracks.forEach((pts, i) => { const f = cl((pose.crack * (1 + 0.0) - i * 0.04) / 0.75);
        for (const [col, w, o] of [['rgba(255,255,255,0.7)', 1.6 * k, 1.1 * k], ['rgba(6,6,8,0.96)', 5.2 * k, 0]]) { x.strokeStyle = col; x.lineWidth = w; x.save(); x.translate(o, o); partialStroke(x, pts, f); x.restore(); } });
      x.restore();
    }
  }
  if (pose.shat >= 0 && (pose.crack >= 1 || pose.shat > 0)) {
    const u = outCub(Math.max(0, pose.shat)), cr = C.creep == null ? 9.6 : C.creep, wk = Math.max(0, pose.since), side = pose.side;
    x.save(); x.beginPath(); x.arc(0, 0, R * 0.995, 0, TAU); x.clip(); x.lineCap = 'round'; x.lineJoin = 'round'; x.strokeStyle = '#050406';           // the black gaps where the shards left
    x.lineWidth = (7 + 30 * u) * k; for (const pts of K.geo.cracks) partialStroke(x, pts, 1); for (const [a, b] of K.geo.splits) { x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); x.stroke(); } x.restore();
    for (const s of K.geo.shards) {
      const dist = (C.shard_off ? C.shard_off[0] + (C.shard_off[1] - C.shard_off[0]) * s.d : 60) * k * u + cr * k * wk * (0.5 + s.d), rot = s.r * (C.shard_rot || 4) * DEG * u;
      const ox = s.dir[0] * dist, oy = s.dir[1] * dist - (s.top ? (C.top_lift || 54) * k * u : 0);
      x.save(); x.translate(ox, oy); x.translate(s.g[0], s.g[1]); x.rotate(rot); x.translate(-s.g[0], -s.g[1]);
      x.beginPath(); s.poly.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.closePath(); x.save(); x.clip();
      for (const [sc, a] of [['green', 1 - pose.pink], ['pink', pose.pink]]) if (a > 0.01) { x.globalAlpha = a; x.drawImage(K[sc][side], -F / 2, -F / 2); }
      x.restore(); x.globalAlpha = 1; x.strokeStyle = 'rgba(255,255,255,0.5)'; x.lineWidth = 1.5 * k; x.stroke(); x.restore();
    }
  }
  x.restore();
}
// the coin layer: a dynamic canvas at the rest position; spring / drift live in layer keys (so the core's motion blur sees them)
const COIN_RISE = [[0, 1.2], [0.10, 1.0], [0.17, 0.78], [0.23, 0.56], [0.27, 0.46], [0.32, 0.40], [0.37, 0.37], [0.45, 0.40], [0.53, 0.46], [0.60, 0.49], [0.70, 0.485], [0.85, 0.456], [0.97, 0.46], [1.10, 0.469]];
SK.neon_coin_rise = {
  family: 'number', dur: 1.1, inputs: ['ring text', 'glyph', 'back image (cut-out RGBA)'],
  doc: 'A huge translucent neon-green coin (ridged rim, ring text, embossed glyph) springs up from the bottom centre on a damped spring (overshoots to y 0.37, undershoots to 0.49, settles by +1.1 s — r12 key points through a monotone cubic), glows over the photo, bobs ±0.01 H at 0.6 Hz and sways ±3°; spinning translucent coins drift behind/in front (bokeh_coins).',
  params: { x: 19, y: -32, diam: 702, ring: "ALMOST $78 MILLION · BY THE GOVERNMENT'S 1952 COUNT · ", glyph: '$', back: 'ship_color', rise: COIN_RISE, rest_frac: 0.469, tilt_deg: -8, sy: 0.96, bob: 11, sway: 3, hz: 0.6, z: 1.0, until: null, edge_px: 10, seed: 3 },
  example: { skill: 'neon_coin_rise', t: 8.35 },
  expand(n, E) {
    const t = n.t, R = n.diam / 2, S_ = 2 * R * 1.34, f = pchip(n.rise), out = n.until != null ? +n.until : undefined;
    const coin = { R, ring: n.ring, glyph: n.glyph, back: n.back, flips: [], crack: null, shatter: null, pink: null, sy: n.sy, edge_px: n.edge_px, seed: n.seed, shards: 7, shard_off: [38, 96], shard_rot: 4, top_lift: 54, creep: 9.6 };
    const L = dynLayer({ id: n.id, x: n.x, y: n.y, w: S_, h: S_, z: n.z, rot: n.tilt_deg, in: t, out, draw: drawCoin, coin, wobble: { y: n.bob, rot: n.sway, hz: n.hz }, tags: ['coin', 'hero'],
      keys: { dy: dense(t, t + 1.4, tt => (f(tt - t) - n.rest_frac) * H) } });
    return { layers: [L], sfx: [{ t: +(t + 0.08).toFixed(3), sound: 'cash', db: -12 }, { t: +(t + 0.08).toFixed(3), sound: 'light_flare', db: -16 }] };
  },
};
SK.coin_flip_reveal = {
  family: 'action', dur: 0.5, inputs: ['the coin (neon_coin_rise)'],
  doc: 'The coin turns edge-on (a thin glowing sliver, the photo shows through) and comes round showing the back: the story\'s object inside the translucent coin. θ 0→π, inOutCubic 0.5 s; the coin drifts 4 % of W to the left and back.',
  params: { target: 'coin', dur: 0.5, drift_w: -0.04, drift_back: 1.2 },
  example: { skill: 'coin_flip_reveal', t: 11.1 },
  expand(n, E) {
    const T = E.find(n.target)[0]; if (!T || !T.coin) return {};
    T.coin.flips.push({ t0: n.t, dur: n.dur });
    E.keys(T, 'dx', dense(n.t, n.t + n.drift_back, tt => n.drift_w * W * Math.pow(Math.sin(Math.PI * cl((tt - n.t) / n.drift_back)), 2)));
    return { sfx: [{ t: +(n.t - 0.3).toFixed(3), sound: 'whoosh_deep', db: -11 }] };
  },
};
SK.crack_shatter = {
  family: 'action', dur: 0.75, inputs: ['the coin (neon_coin_rise)'],
  doc: 'Black lightning cracks race over the coin (draw-on 0.25 s), widen into ~10 big shards that separate a little (0.02-0.05 W, ±4°, the top shard lifts 0.05 H) and HOLD while the coin turns pale pink and a 2-frame white-pink flash lands on the beat; no flying debris.',
  params: { target: 'coin', crack_dur: 0.25, shatter_t: 0.3, shatter_dur: 0.35, pink_t: 0.42, pink_dur: 0.3, flash_t: 0.54, flash: 0.28, shards: 7, shard_off: [38, 96], shard_rot: 4, top_lift_h: 0.05, creep: 9.6 },
  example: { skill: 'crack_shatter', t: 12.2 },
  expand(n, E) {
    const T = E.find(n.target)[0]; if (!T || !T.coin) return {};
    Object.assign(T.coin, { crack: { t0: n.t, dur: n.crack_dur }, shatter: { t0: n.t + n.shatter_t, dur: n.shatter_dur }, pink: { t0: n.t + n.pink_t, dur: n.pink_dur }, shards: n.shards,
      shard_off: n.shard_off, shard_rot: n.shard_rot, top_lift: n.top_lift_h * H, creep: n.creep });
    const f0 = n.t + n.flash_t;
    return { post: { white: [[f0 - 0.04, null], [f0, n.flash, 'linear'], [f0 + 0.07, 0, 'linear']] },
      sfx: [{ t: n.t, sound: 'glitch', db: -20 }, { t: +(f0 + 0.02).toFixed(3), sound: 'shatter', db: -6 }, { t: +(f0 + 0.02).toFixed(3), sound: 'boom_tail', db: -8 }, { t: +(f0 + 0.02).toFixed(3), sound: 'sub_drop', db: -10 }] };
  },
};

SK.bokeh_coins = {
  family: 'atmosphere', dur: 6.2, inputs: ['neon_coin_rise (shares its look)'],
  doc: 'Many smaller translucent coins float at different depths: big blurred ones at the left/right edges in front of the hero coin, small sharp-ish ones behind, drifting up and spinning (particle type "coins"); can cross-fade to a pink set (to_pink {t, dur}).',
  params: { n: 14, depth: [0.4, 1.6], size: [70, 260], speed: [30, 80], alpha: [0.25, 0.65], dof_k: 2.0, seed: 11, until: null, fade: 0.4, to_pink: null },
  example: { skill: 'bokeh_coins', t: 8.4, until: 14.6, to_pink: { t: 12.62, dur: 0.3 } },
  expand(n, E) {
    const out = n.until != null ? +n.until : undefined, mk = (id, col, tin, fin_, tout, fout) => ({ id, kind: 'particles', type: 'coins', n: n.n, colors: [col], zr: n.depth, size: n.size, speed: n.speed, alpha_range: n.alpha,
      dof_k: n.dof_k, seed: n.seed, in: tin, out: tout, fade_in: fin_, fade_out: fout, tags: ['fx', 'coins'] });
    const P = n.to_pink;
    if (!P) return { layers: [mk(n.id, 'green', n.t, n.fade, out, out === undefined ? 0 : n.fade)] };
    return { layers: [mk(n.id, 'green', n.t, n.fade, P.t + P.dur, P.dur), mk(n.id + '_pink', 'pink', P.t, P.dur, out, out === undefined ? 0 : n.fade)] };
  },
};

// ── 8. the photo's cut-out rises in front of a new backdrop ───────────────────────────────────────────────────────────
SK.cobra_subject_rise = {
  family: 'person', dur: 0.35, inputs: ['cut-out RGBA in the SAME pixel frame as the photo layer'],
  doc: 'The cut-out of the photo just shown separates from it: it rises a short way (exp ease-out, +0.08 H) while fading in, drawn above the coin shards and undimmed by the grade; the photo behind keeps its (red) duotone. r12 variant of rise_in_subject.',
  params: { src: 'ship_cut', like: 'photo', rise_h: 0.08, tau: 0.12, fade: 0.3, order: 0.5, until: null, shadow: null },
  example: { skill: 'cobra_subject_rise', t: 14.6, src: 'ship_cut', like: 'photo' },
  expand(n, E) {
    const P = E.find(n.like)[0]; if (!P) return {};
    const t = n.t, out = n.until != null ? +n.until : undefined;
    const L = { id: n.id, kind: 'image', src: n.src, x: P.x, y: P.y, w: P.w, h: P.h, z: P.z, order: n.order, in: t, out, fade_in: n.fade, dof: false, tags: ['subject'],
      shadow: n.shadow ? { type: 'drop', blur: 24, dx: 0, dy: 14, alpha: n.shadow } : undefined,
      keys: { dy: dense(t, t + 1.0, tt => n.rise_h * H * Math.exp(-(tt - t) / n.tau)) } };
    return { layers: [L], sfx: [{ t: t - 0.02, sound: 'riser', db: -18, dur: 0.4 }, { t: t + 0.12, sound: 'pop', db: -16 }] };
  },
};

// ── 9. backdrop dissolve (the old photo + shards → a defocused plate) ───────────────────────────────────────────────
SK.cobra_bg_dissolve = {
  family: 'transition', dur: 0.65, inputs: ['backdrop plate image'],
  doc: 'Behind the unchanged subject the old backdrop (red photo + shards) cross-dissolves into a defocused new plate (blur 16 px), optionally tinted magenta at the top (soft-light).',
  params: { src: 'bg', x: 0, y: 0, scale: 1.12, blur: 16, dur: 0.6, end_tags: ['bg', 'coins', 'coin'], tint: { color: '#FF2A55', alpha: 0.4, h: 0.5 }, order: -0.9, focus: [0.5, 0.5], z: 1 },
  example: { skill: 'cobra_bg_dissolve', t: 14.95, src: 'bg' },
  expand(n, E) {
    const t = n.t, im = E.img(n.src), asp = im ? im.aspect : 1.78, w = Math.max(W, H * asp) * n.scale, h = w / asp, L = [];
    L.push({ id: n.id, kind: 'image', src: n.src, x: n.x + (w - W) * (0.5 - n.focus[0]), y: n.y + (h - H) * (0.5 - n.focus[1]), w, h, z: n.z, order: n.order, in: t, fade_in: n.dur, blur: n.blur, dof: false, tags: ['bg', 'plate'] });
    if (n.tint) L.push({ id: n.id + '_tint', kind: 'procedural', gen: 'gradient', colors: [n.tint.color, n.tint.color + '00'], speck: false, space: 'screen', w: W, h: H * n.tint.h, at: [0.5, n.tint.h / 2], z: 0.999, order: n.order + 0.05,
      blend: 'soft-light', op: n.tint.alpha, in: t, fade_in: n.dur, dof: false, tags: ['fx'] });
    for (const tag of n.end_tags) for (const T of E.find(tag, t)) if (T.id !== n.id && T.kind !== 'text') E.end(T, t + n.dur, n.dur);
    return { layers: L, sfx: [] };
  },
};

// ── 10. crash arrows behind the subject ─────────────────────────────────────────────────────────────────────────────
GEN.cobra_arrow = (p, pw, ph) => {
  const c = mkc(pw, ph), x = cx2(c), k = pw / p.w, pts = p.pts.map(a => [a[0] * p.w * k, a[1] * p.h * k]), lw = p.width * k, col = p.color;
  x.lineJoin = 'miter'; x.miterLimit = 6; x.lineCap = 'butt'; x.shadowColor = col; x.shadowBlur = fin(p.glow_px, 20) * k; x.strokeStyle = col; x.fillStyle = col; x.lineWidth = lw;
  const n = pts.length, e = pts[n - 1], f = pts[n - 2], a = Math.atan2(e[1] - f[1], e[0] - f[0]), hs = lw * 2.0;
  const back = [e[0] - Math.cos(a) * hs * 0.9, e[1] - Math.sin(a) * hs * 0.9];
  x.beginPath(); x.moveTo(pts[0][0], pts[0][1]); for (let i = 1; i < n - 1; i++) x.lineTo(pts[i][0], pts[i][1]); x.lineTo(back[0], back[1]); x.stroke();
  x.beginPath(); x.moveTo(e[0] + Math.cos(a) * hs * 0.5, e[1] + Math.sin(a) * hs * 0.5); x.lineTo(back[0] + Math.cos(a + Math.PI / 2) * hs * 0.95, back[1] + Math.sin(a + Math.PI / 2) * hs * 0.95);
  x.lineTo(back[0] + Math.cos(a - Math.PI / 2) * hs * 0.95, back[1] + Math.sin(a - Math.PI / 2) * hs * 0.95); x.closePath(); x.fill();
  return c;
};
SK.crash_arrows_behind = {
  family: 'number', dur: 0.6, inputs: ['(the subject stays in front)'],
  doc: 'Big red zig-zag stock-chart arrows pointing down draw themselves left → right behind the subject (0.4 s, staggered 0.2 s), 75 % opacity with a 20 px red glow, then a slow pulse; the top of the backdrop is tinted magenta.',
  params: { color: '#D91A3C', alpha: 0.75, width_h: 0.07, glow_px: 20, paths: [[[0.02, 0.0], [0.3, 0.3], [0.42, 0.18], [0.66, 0.52], [0.76, 0.4], [0.98, 0.78]], [[0.0, 0.08], [0.1, 0.02], [0.2, 0.1]]], stagger: 0.2, draw: 0.4, zoom_at: 1.06, order: 0.2, until: null, pulse: 0.05 },
  example: { skill: 'crash_arrows_behind', t: 15.8 },
  expand(n, E) {
    const t = n.t, out = n.until != null ? +n.until : undefined, w = W / n.zoom_at, h = H / n.zoom_at, L = [];
    n.paths.forEach((pts, i) => { const t0 = t + i * n.stagger;
      L.push({ id: `${n.id}_${i}`, kind: 'procedural', gen: 'cobra_arrow', pts, w: w * 1.0, h: h * 1.0, width: n.width_h * H / n.zoom_at, color: n.color, glow_px: n.glow_px, at: [0.5, 0.5], at_t: t0, z: 1, order: n.order, in: t0, out, op: n.alpha, dof: false, tags: ['fx', 'arrow'],
        mask: { type: 'wipe', dir: 'right', t0, dur: n.draw, ease: 'outCubic', feather: 8, hard: true },
        keys: n.pulse && out ? { op: dense(t0 + n.draw, out, tt => n.alpha + n.pulse * Math.sin((tt - t0) * TAU * 1.0), 30) } : undefined }); });
    return { layers: L, sfx: [{ t: t, sound: 'whoosh_deep', db: -10 }, { t: +(t + 0.1).toFixed(3), sound: 'light_flare', db: -16 }] };
  },
};

// ── 11. the verdict transform (object version: a real later photo revealed region by region) ───────────────────────────
GEN.cobra_region = (p, pw, ph) => {
  const el = imgEl(p.src), c = mkc(pw, ph), x = cx2(c);
  if (!el) { x.fillStyle = '#444'; x.fillRect(0, 0, pw, ph); return c; }
  x.drawImage(el, 0, 0, pw, ph);
  const m = mkc(pw, ph), q = cx2(m); q.fillStyle = '#FFFFFF';
  for (const poly of p.polys) { q.beginPath(); poly.forEach((a, i) => i ? q.lineTo(a[0] * pw, a[1] * ph) : q.moveTo(a[0] * pw, a[1] * ph)); q.closePath(); q.fill(); }
  x.globalCompositeOperation = 'destination-in'; if (p.feather) x.filter = `blur(${p.feather * pw / p.w}px)`; x.drawImage(m, 0, 0); x.filter = 'none'; x.globalCompositeOperation = 'source-over';
  return c;
};
// bands along an axis (image fractions): band i covers a_i..a_{i+1} (0 = axis start), a quad perpendicular to the axis
function bandQuads(axis, edges, asp) {
  const [p0, p1] = axis, dx = (p1[0] - p0[0]) * asp, dy = p1[1] - p0[1], L = Math.hypot(dx, dy), ux = dx / L, uy = dy / L, nx = -uy, ny = ux, big = 3;
  const P = (s, o) => [(p0[0] * asp + ux * L * s + nx * o) / asp, p0[1] + uy * L * s + ny * o];
  const out = []; for (let i = 0; i < edges.length - 1; i++) { const a = edges[i] - (i ? 0.002 : 0.2), b = edges[i + 1] + (i < edges.length - 2 ? 0.002 : 0.2);
    out.push([P(a, -big), P(b, -big), P(b, big), P(a, big)]); }
  return out;
}
SK.verdict_paint_on = {
  family: 'person', dur: 0.25, inputs: ['before cut-out (the layer on screen)', 'after image aligned to it (same pixel frame)'],
  doc: 'Object version of the verdict: four region steps (bow → superstructure → funnels → stern, 2-4 frames apart, each popping with a 1-frame fade and a hit) replace the 1952 cut-out by a REAL later photo of the same object, aligned to it; the old pixels of a band vanish with its step. (For people: reveal an AI face edit through four face-region masks.)',
  params: { before: 'ship_cut', after: 'ship_after', like: 'subject', axis: [[0.86, 0.74], [0.2, 0.12]], edges: [0, 0.28, 0.55, 0.82, 1.0], steps: [0, 0.067, 0.133, 0.233], feather: 3, fade: 0.034, flash: 0.15, aspect: null },
  example: { skill: 'verdict_paint_on', t: 19.25 },
  expand(n, E) {
    const P = E.find(n.like)[0]; if (!P) return {};
    const t = n.t, asp = n.aspect || P.w / P.h, quads = bandQuads(n.axis, n.edges, asp), L = [];
    const geo = { x: P.x, y: P.y, w: P.w, h: P.h, z: P.z, order: P.order, dof: false, kind: 'procedural', gen: 'cobra_region', feather: n.feather };
    quads.forEach((q, i) => { const ti = t + n.steps[Math.min(i, n.steps.length - 1)];
      L.push(Object.assign({}, geo, { id: `${n.id}_b${i}`, src: n.before, polys: [q], in: t - 0.5, out: ti, tags: ['subject', 'band'] }));
      L.push(Object.assign({}, geo, { id: `${n.id}_a${i}`, src: n.after, polys: [q], in: ti, fade_in: n.fade, tags: ['subject', 'band', 'after'] })); });
    E.end(P, t - 0.0005, 0);
    const sfx = [{ t: t, sound: 'impact', db: -6 }, { t: t, sound: 'sub_drop', db: -10 }, { t: +(t + 0.067).toFixed(3), sound: 'pop', db: -14 }, { t: +(t + 0.2).toFixed(3), sound: 'scan', db: -18 }];
    return { layers: L, post: n.flash ? { white: [[t - 0.034, null], [t, n.flash, 'linear'], [t + 0.034, 0, 'linear']] } : undefined, sfx };
  },
};

// ── 12. glint sweep across the subject only ─────────────────────────────────────────────────────────────────────────
SK.glint_sweep = {
  family: 'frame', dur: 0.5, inputs: ['the subject layer (its picture gives the alpha)'],
  doc: 'A diagonal band of light sweeps left → right across the subject cut-out only (clipped to its alpha), additive 35 %, 0.5 s inOutSine — the sheen on a glossy print before the fade.',
  params: { like: 'subject', src: 'ship_after', band_w: 0.12, tilt_deg: 20, alpha: 0.35, dur: 0.5, color: '#FFFAEB', order: 0.6 },
  example: { skill: 'glint_sweep', t: 21.2 },
  expand(n, E) {
    const P = E.find(n.like)[0]; if (!P) return {};
    const t = n.t, q = U.rgb(n.color);
    const draw = (tt, x, pw, ph, L, k) => {
      const u = sg(tt, t, t + n.dur); if (u <= 0 || u >= 1) return; const el = imgEl(n.src); if (!el) return;
      x.drawImage(el, 0, 0, pw, ph); x.globalCompositeOperation = 'source-in';
      const bw = n.band_w * W * k, cxp = mix(-0.2, 1.25, inOutSine(u)) * pw, sk = Math.tan(n.tilt_deg * DEG);
      x.setTransform(1, 0, -sk, 1, sk * ph / 2, 0); const g = x.createLinearGradient(cxp - bw, 0, cxp + bw, 0);
      g.addColorStop(0, `rgba(${q[0]},${q[1]},${q[2]},0)`); g.addColorStop(0.5, `rgba(${q[0]},${q[1]},${q[2]},${n.alpha})`); g.addColorStop(1, `rgba(${q[0]},${q[1]},${q[2]},0)`);
      x.fillStyle = g; x.fillRect(-pw, 0, pw * 3, ph); x.setTransform(1, 0, 0, 1, 0, 0); };
    return { layers: [dynLayer({ id: n.id, x: P.x, y: P.y, w: P.w, h: P.h, z: P.z, order: n.order, in: t, out: t + n.dur + 0.05, blend: 'lighter', draw, tags: ['fx', 'glint'] })],
      sfx: [{ t: t, sound: 'shimmer', db: -12 }, { t: +(t + 0.05).toFixed(3), sound: 'boom_tail', db: -8 }] };
  },
};

// ── 13. camera: a smooth beat-keyed push / pull ─────────────────────────────────────────────────────────────────────
SK.cobra_push = {
  family: 'camera', dur: 0.6, inputs: [],
  doc: 'Between events the camera keeps breathing: a smooth optical push or pull to an absolute zoom (inOutSine by default); key the starts to the music grid t = 0.20 + 0.2797·n.',
  params: { zoom: 1.06, ease: 'inOutSine' },
  example: { skill: 'cobra_push', t: 10.3, dur: 0.5, zoom: 1.06 },
  expand(n, E) { return { camera: [{ t: n.t, dur: n.dur, zoom: n.zoom, ease: n.ease }] }; },
};

for (const id of Object.keys(SK)) if (!BEFORE.has(id)) MINE.add(id);
XC.cobra2 = { icons: ICONS, schemes: SCHEMES, curves: { r12_cam: CURVE_R12_CAM }, dense, pchip, drawFace };
})();
