// device 'amb_clouds' (DEVICE_LIBRARY 98, STYLE_BIBLE 5e): puffy white cumulus billboards anchored to lon/lat with a
// NEAR-CONSTANT screen size (scale ∝ zoom^0.1, measured 167.2-169.2), own drift 0.3-1 %W/s, and a SEPARATE soft shadow
// on the map at a constant screen offset (+70, +90 px @1080, blur 22 px, map x0.80) drawn under every sticker.
// The clouds are procedural (union of lit spheres: top-left key light, AO creases, blue-grey underside), seeded, so
// every video gets its own shapes. Storm variant = charcoal cloud whose shadow arrives first. README_chars.md.
import { Quad, canvas, texture, silhouette, anchor, zoomK, exitTime, seg, ORDER } from '../lib/sticker.js';
import { makeRnd } from '../util.js';

const CACHE = new Map();
const hh = (i, j) => { const v = Math.sin(i * 127.1 + j * 311.7) * 43758.5453; return v - Math.floor(v); };
const vn = (x, y) => { const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j, u = fx * fx * (3 - 2 * fx), w = fy * fy * (3 - 2 * fy);
  return mix(mix(hh(i, j), hh(i + 1, j), u), mix(hh(i, j + 1), hh(i + 1, j + 1), u), w); };
const mix = (a, b, p) => a + (b - a) * p, sst = (a, b, x) => { const y = Math.max(0, Math.min(1, (x - a) / (b - a))); return y * y * (3 - 2 * y); };
// one cloud: W x H canvas px, lobes from `seed`; returns {tex, shadow (blurred silhouette), aspect}
export function cloudTex(seed, W = 512, storm = false) {
  const key = `${seed}|${W}|${storm}`; if (CACHE.has(key)) return CACHE.get(key);
  const r = makeRnd(seed * 7919 + 13), asp = 1.5 + r() * 0.8;
  const AW = W * .66, AH = AW / asp, P = W * .17, CH = Math.round(AH + 2 * P), base = P + AH * .78;
  // ~30 ellipsoid lobes sitting on a base line: big in the middle, small at the ends -> cauliflower edge
  const L = [], n = 38 + Math.floor(r() * 12);
  for (let i = 0; i < n; i++) {
    const u = r(), edge = 1 - Math.abs(u - .5) * 2, rad = AH * (.09 + .24 * Math.pow(edge, .8)) * (.6 + .6 * r());
    L.push([P + AW * (.05 + .9 * u), base - rad * (.3 + .6 * r()) - AH * .3 * edge * r(), rad]);
  }
  const big = L.length;                                    // cauliflower knobs on the upper surface of the lobes
  for (let i = 0; i < 26; i++) { const [cx, cy, rr] = L[Math.floor(r() * big)], a = -Math.PI * (.05 + .9 * r()), kr = rr * (.3 + .22 * r());
    L.push([cx + Math.cos(a) * rr * .9, cy + Math.sin(a) * rr * .9 * .88, kr]); }
  for (let i = 0; i < 2; i++) { const side = r() < .5 ? -1 : 1, rad = AH * (.05 + .04 * r()); L.push([P + AW * (.5 + side * (.5 + .05 * r())), base - AH * (.15 + .3 * r()), rad]); }
  const c = canvas(W, CH), g = c.getContext('2d'), img = g.createImageData(W, CH), d = img.data;
  const lx = -.45, ly = -.6, lz = .66;                     // key light upper-left, toward the viewer
  const top = storm ? [78, 75, 74] : [251, 252, 253], mid = storm ? [62, 60, 60] : [233, 238, 244], low = storm ? [46, 45, 46] : [176, 190, 207];
  for (let y = 0; y < CH; y++) for (let x = 0; x < W; x++) {
    let best = -1e9, bi = -1, bd = 0;
    for (let i = 0; i < L.length; i++) { const [cx, cy, rr] = L[i], dy = (y - cy) / .88, dd = rr * rr - (x - cx) ** 2 - dy * dy;
      if (dd > 0) { const h = Math.sqrt(dd) + (cy - base) * .25 + rr * .4 + (i >= big ? rr * 1.2 : 0); if (h > best) { best = h; bi = i; bd = dd; } } }
    const o = (y * W + x) * 4; if (bi < 0) { d[o + 3] = 0; continue; }
    const [cx, cy, rr] = L[bi], nx = (x - cx) / rr, ny = (y - cy) / .88 / rr, nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny));
    const lam = Math.max(0, nx * lx + ny * ly + nz * lz), v = sst(base - AH * .9, base + AH * .2, y);
    const k = .52 + .6 * lam - .2 * (1 - nz) * (1 - lam) + .07 * (vn(x / 9, y / 9) - .5) + .04 * (vn(x / 3.5 + 50, y / 3.5) - .5);   // fluffy texture
    const col = [0, 1, 2].map(j => { const a = mix(mid[j], top[j], sst(.62, .95, k)); return mix(mix(low[j], a, sst(.3, .72, k)), low[j], v * .35); });
    d[o] = col[0]; d[o + 1] = col[1]; d[o + 2] = col[2]; d[o + 3] = 255 * sst(0, 3, Math.sqrt(bd));
  }
  g.putImageData(img, 0, 0);
  const soft = canvas(W, CH), sg = soft.getContext('2d'); sg.filter = 'blur(2.2px)'; sg.drawImage(c, 0, 0);
  const res = { tex: texture(soft), sil: soft, aspect: W / CH, artW: AW / W };
  CACHE.set(key, res); return res;
}

export function create(beat, ctx) {
  const fade = beat.fade ?? 0.35, tx = exitTime(ctx, beat), storm = !!beat.storm;
  let list = beat.clouds;
  if (!list) {                                             // auto: `count` clouds spread over `area` [lon0, lat0, lon1, lat1]
    const a = beat.area || [beat.at.lon - 3, beat.at.lat - 2, beat.at.lon + 3, beat.at.lat + 2];
    list = Array.from({ length: beat.count ?? 2 }, (_, i) => ({ at: { lon: mix(a[0], a[2], (i + .2 + ctx.rnd() * .6) / (beat.count ?? 2)), lat: mix(a[1], a[3], ctx.rnd()) } }));
  }
  const sh = Object.assign({ dx: 70, dy: 90, blur: 22, alpha: 0.2 }, beat.shadow || {});
  const C = list.map((c, i) => {
    const size = c.size ?? beat.size ?? 200, seed = c.seed ?? Math.floor(ctx.rnd() * 1e6), T = cloudTex(seed, 512, storm);
    const k = 512 * T.artW / size;                         // canvas px per display px (size = the cloud's own width)
    const shadowTex = texture(silhouette(T.sil, sh.blur * k));
    const ang = ctx.rnd() * Math.PI * 2, v = (c.speed ?? beat.speed ?? (0.3 + ctx.rnd() * 0.7)) * 19.2;
    return { c, size, T, drift: c.drift || [Math.cos(ang) * v, Math.sin(ang) * v * .35], flip: c.flip ?? ctx.rnd() < .5,
      q: new Quad(ctx, T.tex, (beat.order ?? ORDER.cloud) + i * 0.01, { flipX: false }), s: new Quad(ctx, shadowTex, ORDER.cloudShadow + i * 0.01, { solid: '#000000' }) };
  });
  return {
    update(t, f) {
      const u = t - beat.t, zk = Math.pow(zoomK(ctx, beat.t, f), beat.law ?? 0.1);
      for (const K of C) {
        if (u < 0 || t > tx + fade) { K.q.hide(); K.s.hide(); continue; }
        const p = anchor(ctx, K.c.at, t, f); if (!p.ok) { K.q.hide(); K.s.hide(); continue; }
        const aIn = storm ? seg(u, fade * .6, fade * 1.6) : seg(u, 0, fade), aOut = 1 - seg(t, tx, tx + fade);
        const sIn = seg(u, 0, fade);                        // storm: the SHADOW arrives first, then the cloud
        const w = K.size * zk / K.T.artW, h = w / K.T.aspect, x = p.x + K.drift[0] * u, y = p.y + K.drift[1] * u;
        K.q.place({ x, y, w, h, alpha: aIn * aOut * (K.c.alpha ?? 1), flipX: K.flip });
        K.s.place({ x: x + sh.dx, y: y + sh.dy, w, h, alpha: sh.alpha * (storm ? 1.6 : 1) * sIn * aOut * (K.c.alpha ?? 1), flipX: K.flip });
      }
    },
    dispose() { C.forEach(K => { K.q.dispose(); K.s.dispose(); }); },
  };
}
