// xedit/library/_harness.js — a browser-less smoke test of an XCOMP spec: the bundle (core + packs) runs in node against a
// fake DOM (every canvas call is a no-op, measureText = 0.5 em per character). It catches what does not need pixels:
// skill exceptions while expanding, unknown skills / images, text layout errors and exceptions while drawing frames.
// Usage: node _harness.js BUNDLE.js SCENE.json t1,t2,t3     (SCENE: images are "fake:<id>", image_info + faces as xcomp.scene makes them)
'use strict';
const fs = require('fs');
const [, , bundlePath, scenePath, timesArg] = process.argv;
const S = JSON.parse(fs.readFileSync(scenePath, 'utf8'));
const INFO = S.image_info || {};
const W = 1920, H = 1080, D = S.duration || 10, P = S.palette || {};

// average advance per character (em) by font family — measured with PIL on the shipped fonts (±8 %): good enough to catch overflow
const EM = { courier: 0.6, garamond: 0.48, inter: 0.56, intervar: 0.56, caveat: 0.41, anton: 0.45, oswald: 0.47, playfair: 0.52, cinzel: 0.62, lora: 0.52, 'dm serif': 0.5, 'special elite': 0.55 };
function emOf(font) {
  const m = /"([^"]+)"/.exec(String(font)) || /\d+(?:\.\d+)?px\s+([A-Za-z ]+)/.exec(String(font)); const fam = (m ? m[1] : '').toLowerCase();
  for (const k in EM) if (fam.includes(k)) return EM[k];
  return 0.5;
}
function fakeCtx(canvas) {
  const store = { canvas, font: '10px sans-serif', letterSpacing: '0px' };
  const grad = () => ({ addColorStop() {} });
  const px = f => { const m = /(\d+(?:\.\d+)?)px/.exec(String(f)); return m ? +m[1] : 10; };
  return new Proxy(store, {
    get(t, p) {
      if (p in t) return t[p];
      if (p === 'measureText') return s => { const k = px(t.font), ls = parseFloat(t.letterSpacing) || 0; const n = String(s).length;
        return { width: n * k * emOf(t.font) + n * ls, fontBoundingBoxAscent: k * 0.95, fontBoundingBoxDescent: k * 0.25, actualBoundingBoxAscent: k * 0.7, actualBoundingBoxDescent: k * 0.2 }; };
      if (p === 'getImageData' || p === 'createImageData') return (x, y, w, h) => { if (p === 'createImageData') { h = w; w = x; }
        w = Math.max(1, Math.min(4096, w | 0)); h = Math.max(1, Math.min(4096, h | 0)); return { data: new Uint8ClampedArray(w * h * 4), width: w, height: h }; };
      if (p === 'createLinearGradient' || p === 'createRadialGradient' || p === 'createConicGradient') return grad;
      if (p === 'createPattern') return () => ({});
      if (p === 'isPointInPath') return () => false;
      return () => undefined;
    },
    set(t, p, v) { t[p] = v; return true; },
  });
}
function fakeCanvas() {
  const c = { width: 300, height: 150, style: {}, className: '', _ctx: null,
    getContext() { return this._ctx || (this._ctx = fakeCtx(this)); }, toDataURL: () => 'data:,', addEventListener() {}, appendChild() {}, remove() {} };
  return c;
}
class FakeImage {
  set src(v) { this._src = v; const id = String(v).startsWith('fake:') ? String(v).slice(5) : null, inf = (id && INFO[id]) || { w: 1000, h: 1000 };
    this.naturalWidth = inf.w; this.naturalHeight = inf.h; this.width = inf.w; this.height = inf.h; setTimeout(() => this.onload && this.onload(), 0); }
  get src() { return this._src; }
  decode() { return Promise.resolve(); }
}
class FakePath2D { constructor() {} }
const doc = {
  createElement: t => (t === 'canvas' ? fakeCanvas() : { style: {}, addEventListener() {}, play() {}, pause() {}, duration: 1, readyState: 4 }),
  createElementNS: () => ({ setAttribute() {}, getTotalLength: () => 1000 }),
  getElementById: () => null, querySelector: () => null,
  documentElement: { style: {} }, body: { style: {} },
  fonts: { add() {}, ready: Promise.resolve(), [Symbol.iterator]: function* () {} },
};
const win = {};
const scene = { appendChild() {} };
const src = fs.readFileSync(bundlePath, 'utf8').replace(/return \{ SKILL, GEN, PRESET,/, 'return { lstate, getALL: () => ALL, SKILL, GEN, PRESET,');
const fn = new Function('S', 'P', 'W', 'H', 'D', 'scene', 'window', 'document', 'Image', 'Path2D', 'FontFace', 'performance', 'fetch', 'URL',
  src + '\n;return {build, frame, XC};');
// text that leaves the frame (or a person cut off at the sides) at 10 sample times: {id, text, t, rect:[x0,y0,x1,y1]}
function geometry(api, dur) {
  const XC = api.XC, res = { overflow: [], offscreen: [], texts: 0 };
  if (!XC.lstate || !XC.getALL) return res;
  const seen = new Set();
  for (let i = 0; i < 12; i++) {
    const t = Math.max(0.05, dur * (0.04 + 0.92 * i / 11)), cam = XC.camAt(t, {});
    for (const L of XC.getALL()) {
      if (L.kind === 'group' || L._dead || !(L._w > 0) || !(L._h > 0)) continue;
      const isText = L.kind === 'text', isPic = (L.kind === 'image' || L.kind === 'procedural') && L.tags && (L.tags.includes('subject') || L.tags.includes('card'));
      if (!isText && !isPic) continue;
      let st; try { st = XC.lstate(L, t, cam, { M: [0, 0, 0, 0, 0, 0] }); } catch (e) { continue; }
      if (!st || st.op < 0.45) continue;
      const M = st.M, a0 = L.anchor[0] * L._w, a1 = L.anchor[1] * L._h, xs = [], ys = [];
      for (const [x, y] of [[0, 0], [L._w, 0], [0, L._h], [L._w, L._h]]) { const lx = x - a0, ly = y - a1; xs.push(M[0] * lx + M[2] * ly + M[4]); ys.push(M[1] * lx + M[3] * ly + M[5]); }
      const r = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
      if (process.env.HARNESS_IDS && new RegExp(process.env.HARNESS_IDS).test(L.id)) (res.trace = res.trace || []).push({ id: L.id, t: +t.toFixed(2), rect: r.map(Math.round), op: +st.op.toFixed(2), s: +st.k.toFixed(3) });
      if (isText && L.reveal && L.reveal.mode === 'count') continue;
      if (isText) { res.texts++;
        const over = Math.max(0 - r[0], r[2] - W, 0 - r[1], r[3] - H);
        if (over > 0.025 * W && !seen.has(L.id)) { seen.add(L.id); res.overflow.push({ id: L.id, text: String(L.text || (L.lines || [])[0] || '').slice(0, 40), t: +t.toFixed(2), rect: r.map(Math.round) }); } }
      else if (isPic && (L.tags.includes('subject')) && (r[0] < -0.25 * (r[2] - r[0]) || r[2] > W + 0.25 * (r[2] - r[0])) && !seen.has(L.id)) {
        seen.add(L.id); res.offscreen.push({ id: L.id, t: +t.toFixed(2), rect: r.map(Math.round) }); }
      if (isPic && L.tags.includes('subject') && L.kind === 'image' && st.k > 0 && t > 0.5 * dur && !(L.src || '').includes('_occ')) {      // how much of the window height a person fills (visible part)
        const vis = Math.max(0, Math.min(H, r[3]) - Math.max(0, r[1])) / H;
        res.people = res.people || {}; res.people[L.id] = Math.max(res.people[L.id] || 0, +vis.toFixed(2)); }
    }
  }
  return res;
}
const out = { err: null, warn: [], layers: 0, sfx: 0, frames: [], load_ms: 0 };
(async () => {
  const t0 = Date.now();
  let api;
  try {
    api = fn(S, P, W, H, D, scene, win, doc, FakeImage, FakePath2D, class { constructor() {} load() { return Promise.resolve(); } }, performance, () => Promise.reject(new Error('no fetch')), { createObjectURL: () => '' });
    api.build();
    await win.__wait;
    out.load_ms = Date.now() - t0;
    out.err = win.__err || null;
    const xc = win.__xc || {};
    out.warn = (xc.warn || (xc.stats && xc.stats.warn) || []).slice(0, 12);
    out.layers = (xc.layers || []).length;
    out.sfx = (xc.sfx || []).length;
    out.sfx_t = (xc.sfx || []).map(c => +(+c.t).toFixed(2)).sort((a, b) => a - b);
    if (!out.err) {
      out.geometry = geometry(api, D);
      const times = String(timesArg || '').split(',').filter(Boolean).map(Number);
      for (const t of times) {
        try { const r = api.frame(t); if (r && r.then) await r; out.frames.push({ t, ok: true }); }
        catch (e) { out.frames.push({ t, ok: false, err: String(e && e.stack || e).split('\n').slice(0, 4).join(' | ') }); }
      }
    }
  } catch (e) { out.err = String(e && e.stack || e).split('\n').slice(0, 6).join(' | '); }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
